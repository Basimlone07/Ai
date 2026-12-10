"""
Flask Application for BASIM'S AI.
Provides REST and SSE endpoints for chatbot interaction, conversation management,
and AI gateway settings.
"""

import os
import json
import logging
import time
import secrets
from datetime import timedelta
from typing import Generator
from flask import Flask, render_template, request, jsonify, Response, stream_with_context, redirect, url_for, session
from dotenv import load_dotenv

import database
import ai_service
import provider_service
from rate_limit import RequestLimits

request_limits = RequestLimits()

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

# Load environment configuration
load_dotenv(dotenv_path=ENV_PATH)

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("basims_ai")

# Initialize Flask app
app = Flask(__name__, static_folder="static", template_folder="templates")


def _resolve_session_secret(configured_secret: str, production: bool) -> str:
    """Reject known placeholders and weak session secrets before signing cookies."""
    if (
        configured_secret
        and configured_secret != "generate_a_random_secret_key_here"
        and len(configured_secret) >= 32
    ):
        return configured_secret
    if production:
        raise RuntimeError("A strong, stable SECRET_KEY must be configured in production.")
    return secrets.token_hex(32)


app.config["SECRET_KEY"] = _resolve_session_secret(
    os.getenv("SECRET_KEY", ""),
    bool(os.getenv("RENDER") or os.getenv("FLASK_ENV") == "production"),
)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
if os.getenv("RENDER") or os.getenv("FLASK_ENV") == "production":
    app.config["SESSION_COOKIE_SECURE"] = True


@app.context_processor
def react_asset_manifest():
    """Expose built Vite entry assets when a frontend build is present."""
    manifest_path = os.path.join(app.static_folder, "react-build", ".vite", "manifest.json")
    try:
        with open(manifest_path, encoding="utf-8") as manifest_file:
            manifest = json.load(manifest_file)
        entry = manifest.get("static/react-src/main.jsx", {})
        return {
            "react_assets": {
                "js": f"react-build/{entry['file']}" if entry.get("file") else None,
                "css": [f"react-build/{path}" for path in entry.get("css", [])]
            }
        }
    except (OSError, ValueError, TypeError):
        return {"react_assets": {"js": None, "css": []}}


def _close_sse_source(iterator) -> None:
    """Closes the source generator so request-owned SDK resources are released."""
    close = getattr(iterator, "close", None)
    if close:
        try:
            close()
        except Exception as error:
            logger.warning("SSE source cleanup failed (error_type=%s).", type(error).__name__)


def _timed_sse_event(event: dict, started_at: float, event_number: int) -> str:
    """Serializes an SSE event and logs only its type and elapsed timing."""
    logger.info(
        "Flask SSE event emitted (type=%s, event_count=%d, elapsed_ms=%.1f).",
        event.get("type", "unknown"),
        event_number,
        (time.monotonic() - started_at) * 1000,
    )
    return f"data: {json.dumps(event)}\n\n"

# Initialize SQLite database on startup
with app.app_context():
    if database.migrate_legacy_database():
        logger.info("Copied legacy SQLite database to configured persistent storage.")
    database.init_db()
    logger.info("Database initialized successfully.")


@app.after_request
def apply_security_headers(response):
    """Adds security headers to all HTTP responses."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
        "form-action 'self'; connect-src 'self'; img-src 'self' data:; "
        "script-src 'self' https://unpkg.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
        "script-src-attr 'none'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com"
    )
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.path == "/" or request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    if os.getenv("RENDER") or os.getenv("FLASK_ENV") == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def _configured_access_password():
    password = os.getenv("BASIMS_AI_ACCESS_PASSWORD", "")
    return password if len(password) >= 32 else ""


@app.before_request
def require_workspace_access():
    """Protect the shared workspace and its conversation APIs with one server-side password."""
    if request.endpoint in {"static", "health_check", "login"}:
        return None
    if app.config.get("TESTING") and app.config.get("ALLOW_UNAUTHENTICATED_TESTS"):
        return None

    if not _configured_access_password():
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "error": "Workspace access is not configured."}), 503
        return render_template("access_unavailable.html"), 503

    if not session.get("authenticated"):
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "error": "Authentication required."}), 401
        return redirect(url_for("login"))

    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        expected = session.get("csrf_token", "")
        supplied = request.headers.get("X-CSRF-Token", "") or request.form.get("csrf_token", "")
        if not expected or not supplied or not secrets.compare_digest(expected, supplied):
            return jsonify({"success": False, "error": "Invalid request token. Refresh and try again."}), 403
    return None


@app.before_request
def limit_expensive_requests():
    """Bound attempts without trusting forwarded IP headers or storing client data."""
    if request.method != "POST":
        return None
    group = "login" if request.endpoint == "login" else (
        "ai" if request.path in {"/api/chat", "/api/chat/regenerate", "/api/test-connection"} else None
    )
    if group:
        retry_after = request_limits.check(group)
        if retry_after:
            if group == "login":
                response = app.make_response((render_template(
                    "login.html", csrf_token=session.get("csrf_token", ""),
                    error="Too many attempts. Please wait a minute and try again."
                ), 429))
            else:
                response = jsonify({"success": False, "error": "Too many AI requests. Please wait a minute and try again."})
                response.status_code = 429
            response.headers["Retry-After"] = str(retry_after)
            return response
    return None


@app.route("/login", methods=["GET", "POST"])
def login():
    """Authenticates the single shared workspace without storing its password in the app."""
    password = _configured_access_password()
    if not password:
        return render_template("access_unavailable.html"), 503
    if session.get("authenticated") and request.method == "GET":
        return redirect(url_for("index"))
    if request.method == "GET":
        token = session.setdefault("csrf_token", secrets.token_urlsafe(32))
        return render_template("login.html", csrf_token=token)

    expected = session.get("csrf_token", "")
    supplied = request.form.get("csrf_token", "")
    if not expected or not supplied or not secrets.compare_digest(expected, supplied):
        return render_template("login.html", csrf_token=expected, error="Refresh this page and try again."), 403

    submitted = request.form.get("password", "")
    if not secrets.compare_digest(submitted.encode("utf-8"), password.encode("utf-8")):
        return render_template("login.html", csrf_token=expected, error="The access password was not accepted."), 401

    session.clear()
    session.permanent = True
    session["authenticated"] = True
    session["csrf_token"] = secrets.token_urlsafe(32)
    return redirect(url_for("index"))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/health", methods=["GET"])
def health_check():
    """Health check endpoint for Render and uptime monitors."""
    db_healthy = True
    try:
        with database.get_db_connection() as conn:
            conn.execute("SELECT 1;").fetchone()
    except Exception:
        logger.exception("Health check database probe failed")
        db_healthy = False

    config = ai_service.get_ai_config()
    status_code = 200 if db_healthy else 503
    return jsonify({
        "status": "healthy" if db_healthy else "degraded",
        "database": "connected" if db_healthy else "unavailable",
        "ai_gateway_configured": config.get("is_configured", False),
        "model": config.get("model") or "unconfigured",
        "providers": provider_service.provider_status()
    }), status_code


def _request_json_object():
    """Returns a JSON object body, or None for malformed/non-object input."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


@app.route("/")
def index():
    """Renders the main single-page application interface."""
    token = session.setdefault("csrf_token", secrets.token_urlsafe(32))
    return render_template("index.html", csrf_token=token)


# =====================================================================
# Configuration Endpoints
# =====================================================================

@app.route("/api/config", methods=["GET"])
def get_config():
    """Returns current AI gateway status without exposing credentials."""
    config = ai_service.get_ai_config()
    return jsonify({
        "success": True,
        "config": config,
        "providers": provider_service.provider_status()
    })


@app.route("/api/config", methods=["POST"])
def update_config():
    """Reject worker-local settings writes; configure through server environment."""
    return jsonify({
        "success": False,
        "error": "Settings are managed by the server environment. Update NVIDIA_API_KEY and NVIDIA_MODEL in the server environment, then restart the service."
    }), 405


@app.route("/api/test-connection", methods=["POST"])
def test_connection():
    """Tests the configured NVIDIA NIM connection without exposing credentials."""
    data = _request_json_object()
    if data is None:
        return jsonify({"success": False, "error": "Request body must be a JSON object."}), 400
    try:
        model = provider_service.provider_status()["providers"][provider_service.NVIDIA]["model"]
        response_text = provider_service.get_provider(provider_service.NVIDIA).generate(
            [{"role": "user", "content": "ping"}]
        )

        if response_text:
            return jsonify({
                "success": True,
                "message": f"Connection successful! NVIDIA NIM responded for model '{model}'."
            })
        else:
            return jsonify({
                "success": False,
                "error": f"NVIDIA NIM returned an empty response for model '{model}'."
            }), 400
    except Exception as e:
        logger.warning("NVIDIA connection test failed (error_type=%s).", type(e).__name__)
        return jsonify({
            "success": False,
            "error": str(e) if isinstance(e, (ai_service.AIConfigurationError, ai_service.AIServiceError)) else "NVIDIA NIM connection test failed."
        }), 502


# =====================================================================
# Conversation Management Endpoints
# =====================================================================

@app.route("/api/conversations", methods=["GET"])
def list_conversations():
    """Returns a list of all conversations ordered by recent activity."""
    try:
        conversations = database.get_conversations()
        return jsonify({"success": True, "conversations": conversations})
    except Exception as err:
        logger.error(f"Error fetching conversations: {err}")
        return jsonify({"success": False, "error": str(err)}), 500


@app.route("/api/conversations", methods=["POST"])
def new_conversation():
    """Creates a new empty conversation."""
    data = _request_json_object()
    if data is None:
        return jsonify({"success": False, "error": "Request body must be a JSON object."}), 400
    title = (data.get("title") or "New Chat").strip()
    try:
        conv = database.create_conversation(title=title)
        return jsonify({"success": True, "conversation": conv}), 201
    except Exception as err:
        logger.error(f"Error creating conversation: {err}")
        return jsonify({"success": False, "error": str(err)}), 500


@app.route("/api/conversations/<conv_id>", methods=["GET"])
def get_conversation_details(conv_id: str):
    """Retrieves full message history for a conversation."""
    try:
        conv = database.get_conversation(conv_id)
        if not conv:
            return jsonify({"success": False, "error": "Conversation not found"}), 404
        return jsonify({"success": True, "conversation": conv})
    except Exception as err:
        logger.error(f"Error fetching conversation {conv_id}: {err}")
        return jsonify({"success": False, "error": str(err)}), 500


@app.route("/api/conversations/<conv_id>", methods=["PATCH"])
def rename_conversation(conv_id: str):
    """Renames an existing conversation."""
    data = _request_json_object()
    if data is None:
        return jsonify({"success": False, "error": "Request body must be a JSON object."}), 400
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"success": False, "error": "Title cannot be empty"}), 400

    try:
        success = database.update_conversation_title(conv_id, title)
        if not success:
            return jsonify({"success": False, "error": "Conversation not found"}), 404
        return jsonify({"success": True, "title": title})
    except Exception as err:
        logger.error(f"Error renaming conversation {conv_id}: {err}")
        return jsonify({"success": False, "error": str(err)}), 500


@app.route("/api/conversations/<conv_id>", methods=["DELETE"])
def delete_conversation_route(conv_id: str):
    """Deletes a conversation and its messages."""
    try:
        success = database.delete_conversation(conv_id)
        if not success:
            return jsonify({"success": False, "error": "Conversation not found"}), 404
        return jsonify({"success": True, "message": "Conversation deleted"})
    except Exception as err:
        logger.error(f"Error deleting conversation {conv_id}: {err}")
        return jsonify({"success": False, "error": str(err)}), 500


@app.route("/api/messages/<msg_id>", methods=["DELETE"])
def delete_message_route(msg_id: str):
    """Deletes a single message by ID and verifies existence."""
    try:
        msg = database.get_message(msg_id)
        if not msg:
            return jsonify({"success": False, "error": "Message not found"}), 404

        conv_id = msg["conversation_id"]
        success = database.delete_message(msg_id)
        if not success:
            return jsonify({"success": False, "error": "Failed to delete message"}), 500

        return jsonify({
            "success": True,
            "message": "Message deleted",
            "conversation_id": conv_id,
            "message_id": msg_id
        })
    except Exception as err:
        logger.error(f"Error deleting message {msg_id}: {err}")
        return jsonify({"success": False, "error": str(err)}), 500


# =====================================================================
# Chat Completion & Regeneration Endpoints (SSE Streaming & Non-Streaming)
# =====================================================================

@app.route("/api/chat", methods=["POST"])
def chat():
    """
    Main chat endpoint.
    Receives user message, manages conversation context, and streams
    or returns completion response using NVIDIA NIM.
    """
    data = _request_json_object()
    if data is None:
        return jsonify({"success": False, "error": "Request body must be a JSON object."}), 400
    user_prompt = (data.get("message") or "").strip()
    conv_id = (data.get("conversation_id") or "").strip()
    stream_requested = bool(data.get("stream", True))
    try:
        selected_provider = provider_service.normalize_provider(data.get("provider") or provider_service.get_default_provider())
    except ValueError as error:
        return jsonify({"success": False, "error": str(error)}), 400
    except ai_service.AIConfigurationError as error:
        return jsonify({"success": False, "error": str(error), "is_config_error": True}), 503

    if not user_prompt:
        return jsonify({"success": False, "error": "Message content cannot be empty."}), 400
    try:
        provider = provider_service.get_provider(selected_provider)
    except ai_service.AIConfigurationError as error:
        return jsonify({"success": False, "error": str(error), "is_config_error": True}), 503

    # Ensure conversation exists or create one
    is_new_conversation = False
    if not conv_id:
        title = ai_service.generate_title_from_prompt(user_prompt)
        conv = database.create_conversation(title=title)
        conv_id = conv["id"]
        is_new_conversation = True
    else:
        existing = database.get_conversation(conv_id)
        if not existing:
            title = ai_service.generate_title_from_prompt(user_prompt)
            conv = database.create_conversation(title=title, conv_id=conv_id)
            is_new_conversation = True
        else:
            # If conversation exists and has no messages, update title based on first prompt
            if existing.get("message_count", 0) == 0:
                new_title = ai_service.generate_title_from_prompt(user_prompt)
                database.update_conversation_title(conv_id, new_title)

    # Persist the user message to database
    user_msg = database.add_message(conv_id, "user", user_prompt)

    # Fetch context messages
    history_messages = database.get_messages(conv_id, limit=20)
    formatted_payload_messages = ai_service.prepare_messages(history_messages)

    # Handle streaming response via SSE
    if stream_requested:
        def generate_sse() -> Generator[str, None, None]:
            accumulated_chunks = []
            completed_response_saved = False
            sse_started = time.monotonic()
            event_count = 0

            # Send initial handshake event with conversation metadata
            init_event = {
                "type": "start",
                "conversation_id": conv_id,
                "user_message_id": user_msg["id"],
                "is_new": is_new_conversation
            }
            event_count += 1
            yield _timed_sse_event(init_event, sse_started, event_count)

            try:
                stream_source = provider.stream(formatted_payload_messages)
                try:
                    for chunk in stream_source:
                        accumulated_chunks.append(chunk)
                        chunk_event = {
                            "type": "chunk",
                            "delta": chunk
                        }
                        event_count += 1
                        yield _timed_sse_event(chunk_event, sse_started, event_count)
                finally:
                    _close_sse_source(stream_source)

                logger.info("Flask SSE stream completed (event_count=%d, elapsed_ms=%.1f).", event_count, (time.monotonic() - sse_started) * 1000)
                # Stream complete - save assistant message
                full_reply = "".join(accumulated_chunks)
                if full_reply.strip():
                    asst_msg = database.add_message(conv_id, "assistant", full_reply)
                    completed_response_saved = True

                    # Fetch fresh conversation title
                    conv_info = database.get_conversation(conv_id)
                    current_title = conv_info["title"] if conv_info else "Conversation"

                    done_event = {
                        "type": "done",
                        "conversation_id": conv_id,
                        "message_id": asst_msg["id"],
                        "title": current_title,
                        "full_text": full_reply
                    }
                    event_count += 1
                    yield _timed_sse_event(done_event, sse_started, event_count)
                else:
                    raise ai_service.AIServiceError(f"{selected_provider.title()} returned an empty response. Please try again.")

            except (GeneratorExit, BrokenPipeError, ConnectionResetError):
                # Client disconnected or cancelled generation
                logger.info("Flask SSE stream cancelled (event_count=%d, elapsed_ms=%.1f).", event_count, (time.monotonic() - sse_started) * 1000)
                full_reply = "".join(accumulated_chunks).strip()
                if full_reply and not completed_response_saved:
                    database.add_message(conv_id, "assistant", full_reply + "\n\n*(Generation stopped)*")
                return
            except (ai_service.AIConfigurationError, ai_service.AIServiceError) as err:
                logger.warning("Flask SSE stream failed (error_type=%s, event_count=%d, elapsed_ms=%.1f).", type(err).__name__, event_count, (time.monotonic() - sse_started) * 1000)
                error_event = {
                    "type": "error",
                    "error": str(err),
                    "is_config_error": isinstance(err, ai_service.AIConfigurationError)
                }
                try:
                    event_count += 1
                    yield _timed_sse_event(error_event, sse_started, event_count)
                except (BrokenPipeError, ConnectionResetError):
                    return
            except Exception:
                logger.warning("Flask SSE stream failed (error_type=unexpected, event_count=%d, elapsed_ms=%.1f).", event_count, (time.monotonic() - sse_started) * 1000)
                error_event = {
                    "type": "error",
                    "error": "An unexpected server error occurred. Please try again.",
                    "is_config_error": False
                }
                try:
                    event_count += 1
                    yield _timed_sse_event(error_event, sse_started, event_count)
                except (BrokenPipeError, ConnectionResetError):
                    return

        sse_response = Response(stream_with_context(generate_sse()), mimetype="text/event-stream")
        sse_response.headers["Cache-Control"] = "no-cache, no-transform"
        sse_response.headers["X-Accel-Buffering"] = "no"
        sse_response.headers["Connection"] = "keep-alive"
        return sse_response

    # Non-streaming fallback
    else:
        try:
            full_reply = provider.generate(formatted_payload_messages)
            asst_msg = database.add_message(conv_id, "assistant", full_reply)
            conv_info = database.get_conversation(conv_id)
            current_title = conv_info["title"] if conv_info else "Conversation"

            return jsonify({
                "success": True,
                "conversation_id": conv_id,
                "title": current_title,
                "message": asst_msg
            })
        except Exception as err:
            logger.warning("NVIDIA chat completion failed (error_type=%s).", type(err).__name__)
            status = 503 if isinstance(err, ai_service.AIConfigurationError) else 502 if isinstance(err, ai_service.AIServiceError) else 500
            return jsonify({
                "success": False,
                "error": str(err) if isinstance(err, (ai_service.AIConfigurationError, ai_service.AIServiceError)) else "An unexpected server error occurred. Please try again.",
                "is_config_error": isinstance(err, ai_service.AIConfigurationError)
            }), status


@app.route("/api/chat/regenerate", methods=["POST"])
def regenerate():
    """
    Regenerates the last assistant response for a given conversation safely.
    Preserves the existing response if regeneration fails. Replaces the prior
    response only once the replacement completes successfully.
    """
    data = _request_json_object()
    if data is None:
        return jsonify({"success": False, "error": "Request body must be a JSON object."}), 400
    conv_id = (data.get("conversation_id") or "").strip()
    stream_requested = bool(data.get("stream", True))
    try:
        selected_provider = provider_service.normalize_provider(data.get("provider") or provider_service.get_default_provider())
    except ValueError as error:
        return jsonify({"success": False, "error": str(error)}), 400
    except ai_service.AIConfigurationError as error:
        return jsonify({"success": False, "error": str(error), "is_config_error": True}), 503

    if not conv_id:
        return jsonify({"success": False, "error": "Conversation ID is required for regeneration."}), 400

    conv = database.get_conversation(conv_id)
    if not conv or not conv.get("messages"):
        return jsonify({"success": False, "error": "No messages found in conversation to regenerate."}), 404

    history_messages = database.get_messages(conv_id, limit=20)
    if not history_messages:
        return jsonify({"success": False, "error": "No messages found to regenerate."}), 400

    last_msg = history_messages[-1]
    prior_asst_msg_id = None

    if last_msg.get("role") == "assistant":
        prior_asst_msg_id = last_msg["id"]
        # History excluding the last assistant response
        trimmed_history = history_messages[:-1]
        if not trimmed_history or trimmed_history[-1].get("role") != "user":
            return jsonify({"success": False, "error": "No preceding user prompt found to regenerate."}), 400
        target_user_msg = trimmed_history[-1]
        payload_messages = trimmed_history
    elif last_msg.get("role") == "user":
        target_user_msg = last_msg
        payload_messages = history_messages
    else:
        return jsonify({"success": False, "error": "The last message cannot be regenerated."}), 400

    formatted_payload_messages = ai_service.prepare_messages(payload_messages)
    try:
        provider = provider_service.get_provider(selected_provider)
    except ai_service.AIConfigurationError as error:
        return jsonify({"success": False, "error": str(error), "is_config_error": True}), 503

    if stream_requested:
        def generate_sse() -> Generator[str, None, None]:
            accumulated_chunks = []
            sse_started = time.monotonic()
            event_count = 0
            init_event = {
                "type": "start",
                "conversation_id": conv_id,
                "user_message_id": target_user_msg["id"],
                "is_new": False,
                "is_regeneration": True
            }
            event_count += 1
            yield _timed_sse_event(init_event, sse_started, event_count)

            try:
                stream_source = provider.stream(formatted_payload_messages)
                try:
                    for chunk in stream_source:
                        accumulated_chunks.append(chunk)
                        event_count += 1
                        yield _timed_sse_event({'type': 'chunk', 'delta': chunk}, sse_started, event_count)
                finally:
                    _close_sse_source(stream_source)

                logger.info("Flask SSE regeneration completed (event_count=%d, elapsed_ms=%.1f).", event_count, (time.monotonic() - sse_started) * 1000)
                full_reply = "".join(accumulated_chunks)
                if full_reply.strip():
                    asst_msg = database.replace_assistant_message(conv_id, prior_asst_msg_id, full_reply)
                    conv_info = database.get_conversation(conv_id)
                    current_title = conv_info["title"] if conv_info else "Conversation"

                    event_count += 1
                    yield _timed_sse_event({'type': 'done', 'conversation_id': conv_id, 'message_id': asst_msg['id'], 'title': current_title, 'full_text': full_reply}, sse_started, event_count)
                else:
                    raise ai_service.AIServiceError(f"{selected_provider.title()} returned an empty response. Please try again.")

            except (GeneratorExit, BrokenPipeError, ConnectionResetError):
                logger.info("Flask SSE regeneration cancelled (event_count=%d, elapsed_ms=%.1f).", event_count, (time.monotonic() - sse_started) * 1000)
                # Cancellation must not replace the saved response with partial output.
                return
            except (ai_service.AIConfigurationError, ai_service.AIServiceError) as err:
                # Do NOT delete prior_asst_msg_id: preserve existing response on failure
                logger.warning("Flask SSE regeneration failed (error_type=%s, event_count=%d, elapsed_ms=%.1f).", type(err).__name__, event_count, (time.monotonic() - sse_started) * 1000)
                try:
                    event_count += 1
                    yield _timed_sse_event({'type': 'error', 'error': str(err), 'is_config_error': isinstance(err, ai_service.AIConfigurationError)}, sse_started, event_count)
                except (BrokenPipeError, ConnectionResetError):
                    return
            except Exception:
                logger.warning("Flask SSE regeneration failed (error_type=unexpected, event_count=%d, elapsed_ms=%.1f).", event_count, (time.monotonic() - sse_started) * 1000)
                try:
                    event_count += 1
                    yield _timed_sse_event({'type': 'error', 'error': 'An unexpected server error occurred. Please try again.', 'is_config_error': False}, sse_started, event_count)
                except (BrokenPipeError, ConnectionResetError):
                    return

        sse_response = Response(stream_with_context(generate_sse()), mimetype="text/event-stream")
        sse_response.headers["Cache-Control"] = "no-cache, no-transform"
        sse_response.headers["X-Accel-Buffering"] = "no"
        sse_response.headers["Connection"] = "keep-alive"
        return sse_response
    else:
        try:
            full_reply = provider.generate(formatted_payload_messages)
            asst_msg = database.replace_assistant_message(conv_id, prior_asst_msg_id, full_reply)
            conv_info = database.get_conversation(conv_id)
            current_title = conv_info["title"] if conv_info else "Conversation"

            return jsonify({
                "success": True,
                "conversation_id": conv_id,
                "title": current_title,
                "message": asst_msg
            })
        except Exception as err:
            logger.warning("NVIDIA regeneration failed (error_type=%s).", type(err).__name__)
            status = 503 if isinstance(err, ai_service.AIConfigurationError) else 502 if isinstance(err, ai_service.AIServiceError) else 500
            return jsonify({
                "success": False,
                "error": str(err) if isinstance(err, (ai_service.AIConfigurationError, ai_service.AIServiceError)) else "An unexpected server error occurred. Please try again.",
                "is_config_error": isinstance(err, ai_service.AIConfigurationError)
            }), status


if __name__ == "__main__":
    is_production = bool(os.getenv("RENDER") or os.getenv("FLASK_ENV") == "production" or os.getenv("PRODUCTION"))
    host = os.getenv("FLASK_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", os.getenv("FLASK_PORT", "5001")))
    default_debug = "False" if is_production else "True"
    debug = os.getenv("FLASK_DEBUG", default_debug).lower() in ("true", "1", "t")

    logger.info(f"Starting BASIM'S AI on http://{host}:{port} (debug={debug}, production={is_production})")
    app.run(host=host, port=port, debug=debug)
