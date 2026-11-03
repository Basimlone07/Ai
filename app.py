"""
Flask Application for BASIM'S AI.
Provides REST and SSE endpoints for chatbot interaction, conversation management,
and AI gateway settings.
"""

import os
import json
import logging
from typing import Generator
from flask import Flask, render_template, request, jsonify, Response, stream_with_context
from dotenv import load_dotenv

import database
import ai_service

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

# Load environment configuration
load_dotenv(dotenv_path=ENV_PATH)

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("basims_ai")

# Initialize Flask app
app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", os.urandom(24).hex())
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
if os.getenv("RENDER") or os.getenv("FLASK_ENV") == "production":
    app.config["SESSION_COOKIE_SECURE"] = True

# Initialize SQLite database on startup
with app.app_context():
    database.init_db()
    logger.info("Database initialized successfully.")


@app.after_request
def apply_security_headers(response):
    """Adds security headers to all HTTP responses."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.route("/health", methods=["GET"])
def health_check():
    """Health check endpoint for Render and uptime monitors."""
    db_healthy = True
    db_detail = "connected"
    try:
        with database.get_db_connection() as conn:
            conn.execute("SELECT 1;").fetchone()
    except Exception as err:
        db_healthy = False
        db_detail = str(err)

    config = ai_service.get_ai_config()
    status_code = 200 if db_healthy else 503
    return jsonify({
        "status": "healthy" if db_healthy else "degraded",
        "database": db_detail,
        "database_path": database.get_database_path(),
        "ai_gateway_configured": config.get("is_configured", False),
        "model": config.get("model") or "unconfigured"
    }), status_code


@app.route("/")
def index():
    """Renders the main single-page application interface."""
    return render_template("index.html")


# =====================================================================
# Configuration Endpoints
# =====================================================================

@app.route("/api/config", methods=["GET"])
def get_config():
    """Returns current AI gateway status with masked sensitive values."""
    config = ai_service.get_ai_config()
    return jsonify({
        "success": True,
        "config": config
    })


@app.route("/api/config", methods=["POST"])
def update_config():
    """Updates AI gateway settings in .env and runtime memory."""
    data = request.get_json() or {}
    base_url = (data.get("base_url") or "").strip()
    api_key = (data.get("api_key") or "").strip()
    model = (data.get("model") or "").strip()
    system_prompt = data.get("system_prompt", None)
    if system_prompt is not None:
        system_prompt = str(system_prompt).strip()

    # If the user did not provide a new API key, retain the existing one
    existing_key = os.getenv("FREE_LLM_API_KEY", "").strip()
    if not api_key and existing_key:
        api_key = existing_key

    try:
        ai_service.update_env_config(
            base_url=base_url,
            api_key=api_key,
            model=model,
            system_prompt=system_prompt
        )
        return jsonify({
            "success": True,
            "message": "Configuration updated successfully.",
            "config": ai_service.get_ai_config()
        })
    except Exception as err:
        logger.error(f"Failed to update configuration: {err}")
        return jsonify({"success": False, "error": str(err)}), 500


@app.route("/api/test-connection", methods=["POST"])
def test_connection():
    """Tests connection to the configured OpenAI-compatible gateway."""
    data = request.get_json() or {}
    base_url = (data.get("base_url") or "").strip() or os.getenv("FREE_LLM_API_BASE_URL", "").strip()
    api_key = (data.get("api_key") or "").strip() or os.getenv("FREE_LLM_API_KEY", "").strip()
    model = (data.get("model") or "").strip() or os.getenv("FREE_LLM_MODEL", "").strip()

    if not base_url or not api_key or not model:
        return jsonify({
            "success": False,
            "error": "Please provide Base URL, API Key, and Model name to test connection."
        }), 400

    endpoint = ai_service.build_endpoint_url(base_url)
    try:
        import requests
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        test_payload = {
            "model": model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 5
        }
        resp = requests.post(endpoint, headers=headers, json=test_payload, timeout=12)
        if resp.status_code == 200:
            return jsonify({
                "success": True,
                "message": f"Connection successful! Gateway responded (HTTP 200) for model '{model}'."
            })
        else:
            diagnostic_error = ai_service.diagnose_http_error(resp, endpoint, model)
            return jsonify({
                "success": False,
                "error": diagnostic_error
            }), 400
    except Exception as e:
        diagnostic_error = ai_service.diagnose_request_exception(e, endpoint, timeout=12)
        return jsonify({
            "success": False,
            "error": diagnostic_error
        }), 400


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
    data = request.get_json() or {}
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
    data = request.get_json() or {}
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


# =====================================================================
# Chat Completion Endpoint (SSE Streaming & Non-Streaming)
# =====================================================================

@app.route("/api/chat", methods=["POST"])
def chat():
    """
    Main chat endpoint.
    Receives user message, manages conversation context, and streams
    or returns completion response.
    """
    data = request.get_json() or {}
    user_prompt = (data.get("message") or "").strip()
    conv_id = (data.get("conversation_id") or "").strip()
    stream_requested = bool(data.get("stream", True))

    if not user_prompt:
        return jsonify({"success": False, "error": "Message content cannot be empty."}), 400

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
            
            # Send initial handshake event with conversation metadata
            init_event = {
                "type": "start",
                "conversation_id": conv_id,
                "user_message_id": user_msg["id"],
                "is_new": is_new_conversation
            }
            yield f"data: {json.dumps(init_event)}\n\n"

            try:
                for chunk in ai_service.stream_chat_completion(formatted_payload_messages):
                    accumulated_chunks.append(chunk)
                    chunk_event = {
                        "type": "chunk",
                        "delta": chunk
                    }
                    yield f"data: {json.dumps(chunk_event)}\n\n"

                # Stream complete - save assistant message
                full_reply = "".join(accumulated_chunks)
                asst_msg = database.add_message(conv_id, "assistant", full_reply)
                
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
                yield f"data: {json.dumps(done_event)}\n\n"

            except (ai_service.AIConfigurationError, ai_service.AIServiceError) as err:
                logger.error(f"AI Service error during stream: {err}")
                error_event = {
                    "type": "error",
                    "error": str(err),
                    "is_config_error": isinstance(err, ai_service.AIConfigurationError)
                }
                yield f"data: {json.dumps(error_event)}\n\n"
            except Exception as err:
                logger.error(f"Unexpected error during stream: {err}")
                error_event = {
                    "type": "error",
                    "error": f"An unexpected server error occurred: {str(err)}",
                    "is_config_error": False
                }
                yield f"data: {json.dumps(error_event)}\n\n"

        sse_response = Response(stream_with_context(generate_sse()), mimetype="text/event-stream")
        sse_response.headers["Cache-Control"] = "no-cache, no-transform"
        sse_response.headers["X-Accel-Buffering"] = "no"
        sse_response.headers["Connection"] = "keep-alive"
        return sse_response

    # Non-streaming fallback
    else:
        try:
            full_reply = ai_service.generate_chat_completion(formatted_payload_messages)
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
            logger.error(f"Chat completion error: {err}")
            return jsonify({
                "success": False,
                "error": str(err),
                "is_config_error": isinstance(err, ai_service.AIConfigurationError)
            }), 400


if __name__ == "__main__":
    is_production = bool(os.getenv("RENDER") or os.getenv("FLASK_ENV") == "production" or os.getenv("PRODUCTION"))
    host = os.getenv("FLASK_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", os.getenv("FLASK_PORT", "5001")))
    default_debug = "False" if is_production else "True"
    debug = os.getenv("FLASK_DEBUG", default_debug).lower() in ("true", "1", "t")

    logger.info(f"Starting BASIM'S AI on http://{host}:{port} (debug={debug}, production={is_production})")
    app.run(host=host, port=port, debug=debug)
