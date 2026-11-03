"""
AI Service module for BASIM'S AI.
Connects to FreeLLMAPI or any OpenAI-compatible Chat Completions API.
Supports streaming responses, conversational context, and runtime configuration.
"""

import json
import os
import re
from typing import Generator, List, Dict, Any, Optional
import requests
from dotenv import load_dotenv

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

# Load environment variables
load_dotenv(dotenv_path=ENV_PATH)

DEFAULT_SYSTEM_PROMPT = (
    "You are BASIM'S AI, a sophisticated, helpful, precise, and polite AI assistant. "
    "Provide clear, accurate, and insightful answers. "
    "Use clean GitHub-flavored Markdown for headings, lists, bold text, and code blocks. "
    "When providing code, specify the programming language in the markdown fence."
)


class AIConfigurationError(Exception):
    """Raised when the AI gateway configuration is incomplete or invalid."""
    pass


class AIServiceError(Exception):
    """Raised when the AI gateway request fails."""
    pass


def diagnose_request_exception(err: Exception, endpoint: str, timeout: Optional[int] = None) -> str:
    """
    Analyzes low-level socket, connection, permission, and timeout errors
    and generates clear, actionable diagnostic messages.
    """
    err_str = str(err)
    lower_err = err_str.lower()

    # 1. Permission Denied / Sandbox Isolation
    if "[errno 1]" in lower_err or "operation not permitted" in lower_err or "[errno 13]" in lower_err or "permission denied" in lower_err:
        return (
            f"Permission Denied (Operation not permitted): Outbound socket connection to '{endpoint}' "
            f"was blocked by the OS or sandbox environment ([Errno 1] Operation not permitted). "
            f"Ensure the Flask backend is running with outbound network permissions "
            f"(e.g., started directly in your terminal with 'python3 app.py')."
        )

    # 2. Connection Refused
    if "[errno 61]" in lower_err or "connection refused" in lower_err or "connectionrefused" in lower_err:
        return (
            f"Connection Refused: No service is listening at '{endpoint}'. "
            f"Please verify that FreeLLMAPI is actively running on port 31415 and accepting connections on 127.0.0.1."
        )

    # 3. Timeout
    if isinstance(err, requests.exceptions.Timeout) or "timed out" in lower_err:
        timeout_val = f" ({timeout}s)" if timeout else ""
        return (
            f"Connection Timeout: The AI gateway at '{endpoint}' did not respond within the timeout period{timeout_val}. "
            f"The gateway might be overloaded or suspended."
        )

    # 4. Host resolution / DNS failure
    if "nameresolutionerror" in lower_err or "getaddrinfo failed" in lower_err or "failed to resolve" in lower_err:
        return (
            f"Host Resolution Error: Unable to resolve hostname in '{endpoint}'. "
            f"Check your Base URL configuration."
        )

    # 5. Generic Connection Error fallback
    return f"Connection Failed: Unable to reach AI gateway at '{endpoint}'. Details: {err_str}"


def diagnose_http_error(response: requests.Response, endpoint: str, model: str) -> str:
    """
    Analyzes non-200 HTTP responses from the gateway, distinguishing authentication,
    not found, rate limits, model errors, and upstream provider failures.
    """
    status = response.status_code
    error_detail = ""
    error_code = ""
    error_type = ""

    try:
        err_json = response.json()
        if "error" in err_json:
            error_obj = err_json["error"]
            if isinstance(error_obj, dict):
                error_detail = error_obj.get("message", str(error_obj))
                error_code = error_obj.get("code", "")
                error_type = error_obj.get("type", "")
            else:
                error_detail = str(error_obj)
        else:
            error_detail = response.text[:300]
    except Exception:
        error_detail = response.text[:300]

    if not error_detail:
        error_detail = f"Server returned HTTP {status} with empty response body."

    # 1. Authentication Failure
    if status in (401, 403):
        return (
            f"Authentication Failure ({status}): The API key was rejected by the gateway at '{endpoint}'. "
            f"Details: {error_detail}"
        )

    # 2. Endpoint Not Found
    if status == 404:
        return (
            f"Endpoint Not Found (404): The path '{endpoint}' was not found on the gateway. "
            f"Check that your Base URL is correct (e.g., http://127.0.0.1:31415/v1). Details: {error_detail}"
        )

    # 3. Model Error / Upstream Provider Error
    lower_detail = error_detail.lower()
    if status in (400, 422) or "model" in lower_detail or "upstream" in lower_detail or error_type == "provider_error" or error_code == "upstream_failed":
        return (
            f"Model / Upstream Provider Error ({status}): Model '{model}' failed on gateway. "
            f"Details: {error_detail}"
        )

    # 4. Rate Limit
    if status == 429:
        return (
            f"Rate Limit Exceeded (429): Gateway request quota reached. "
            f"Details: {error_detail}"
        )

    # 5. Gateway Server Error
    if status in (500, 502, 503, 504):
        return (
            f"Gateway Service Error ({status}): The gateway failed to process the request for model '{model}'. "
            f"Details: {error_detail}"
        )

    return f"Gateway Error ({status}): {error_detail}"


def get_ai_config() -> Dict[str, Any]:
    """
    Returns the current AI configuration status.
    Masks the API key for security.
    """
    # Reload in case .env was updated
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    
    base_url = os.getenv("FREE_LLM_API_BASE_URL", "").strip()
    api_key = os.getenv("FREE_LLM_API_KEY", "").strip()
    model = os.getenv("FREE_LLM_MODEL", "").strip()
    system_prompt = os.getenv("SYSTEM_PROMPT", DEFAULT_SYSTEM_PROMPT).strip()

    masked_key = ""
    if api_key:
        if len(api_key) <= 8:
            masked_key = "••••••••"
        else:
            masked_key = f"{api_key[:4]}••••••••{api_key[-4:]}"

    is_configured = bool(base_url and api_key and model)

    return {
        "base_url": base_url,
        "api_key_masked": masked_key,
        "has_api_key": bool(api_key),
        "model": model,
        "system_prompt": system_prompt,
        "is_configured": is_configured
    }


def update_env_config(base_url: str, api_key: str, model: str, system_prompt: Optional[str] = None) -> None:
    """
    Updates the .env file and environment variables with new settings.
    """
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    
    # Read existing content if exists
    existing_lines = []
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            existing_lines = f.readlines()

    keys_to_update = {
        "FREE_LLM_API_BASE_URL": base_url.strip(),
        "FREE_LLM_API_KEY": api_key.strip(),
        "FREE_LLM_MODEL": model.strip(),
    }
    if system_prompt is not None:
        keys_to_update["SYSTEM_PROMPT"] = system_prompt.strip()

    updated_keys = set()
    new_lines = []
    for line in existing_lines:
        line_stripped = line.strip()
        matched = False
        for k, v in keys_to_update.items():
            if line_stripped.startswith(f"{k}="):
                new_lines.append(f"{k}={v}\n")
                updated_keys.add(k)
                matched = True
                break
        if not matched:
            new_lines.append(line)

    for k, v in keys_to_update.items():
        if k not in updated_keys:
            new_lines.append(f"{k}={v}\n")

    # Try updating .env file if filesystem is writable (local dev)
    try:
        with open(env_path, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
    except (IOError, PermissionError, OSError):
        # On ephemeral/read-only cloud environments like Render, persist in memory
        pass

    # Update current process environment
    for k, v in keys_to_update.items():
        os.environ[k] = v


def build_endpoint_url(base_url: str) -> str:
    """
    Normalizes the base URL into a full OpenAI-compatible chat completions endpoint.
    Handles variations like:
      - https://api.freellmapi.com/v1
      - https://api.freellmapi.com/v1/
      - https://api.freellmapi.com
      - https://api.freellmapi.com/v1/chat/completions
    """
    url = base_url.rstrip("/")
    if url.endswith("/chat/completions"):
        return url
    if url.endswith("/v1"):
        return f"{url}/chat/completions"
    return f"{url}/v1/chat/completions"


def prepare_messages(conversation_history: List[Dict[str, str]], system_prompt: Optional[str] = None) -> List[Dict[str, str]]:
    """
    Formats messages for the OpenAI chat completions payload.
    Includes system prompt and recent message history to maintain conversational context.
    """
    sys_prompt = system_prompt or os.getenv("SYSTEM_PROMPT", DEFAULT_SYSTEM_PROMPT).strip()
    
    formatted_messages: List[Dict[str, str]] = []
    if sys_prompt:
        formatted_messages.append({"role": "system", "content": sys_prompt})
    
    # Keep the last 20 messages for context budget
    recent_history = conversation_history[-20:]
    for msg in recent_history:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if role in ("user", "assistant", "system") and content:
            formatted_messages.append({"role": role, "content": content})
            
    return formatted_messages


def stream_chat_completion(
    messages: List[Dict[str, str]],
    model_override: Optional[str] = None,
    timeout: int = 60
) -> Generator[str, None, None]:
    """
    Streams AI response chunks from the OpenAI-compatible gateway using SSE.
    Yields content token chunks as they arrive.
    """
    config = get_ai_config()
    base_url = config["base_url"]
    api_key = os.getenv("FREE_LLM_API_KEY", "").strip()
    model = model_override or config["model"]

    if not base_url:
        raise AIConfigurationError(
            "API Base URL is not configured. Please set FREE_LLM_API_BASE_URL in .env or the Settings panel."
        )
    if not api_key:
        raise AIConfigurationError(
            "API Key is missing. Please set FREE_LLM_API_KEY in .env or the Settings panel."
        )
    if not model:
        raise AIConfigurationError(
            "AI Model is not configured. Please set FREE_LLM_MODEL in .env or the Settings panel."
        )

    endpoint = build_endpoint_url(base_url)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream"
    }

    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "temperature": 0.7
    }

    try:
        response = requests.post(
            endpoint,
            headers=headers,
            json=payload,
            stream=True,
            timeout=(10, timeout)
        )
    except Exception as err:
        error_msg = diagnose_request_exception(err, endpoint, timeout=timeout)
        raise AIServiceError(error_msg)

    if response.status_code != 200:
        error_msg = diagnose_http_error(response, endpoint, model)
        raise AIServiceError(error_msg)

    # Process SSE stream
    for line in response.iter_lines():
        if not line:
            continue
        decoded_line = line.decode("utf-8").strip()
        
        if decoded_line.startswith("data: "):
            data_str = decoded_line[6:].strip()
            if data_str == "[DONE]":
                break
            try:
                data_json = json.loads(data_str)
                choices = data_json.get("choices", [])
                if choices:
                    delta = choices[0].get("delta", {})
                    content_chunk = delta.get("content", "")
                    if content_chunk:
                        yield content_chunk
            except json.JSONDecodeError:
                continue


def generate_chat_completion(
    messages: List[Dict[str, str]],
    model_override: Optional[str] = None,
    timeout: int = 60
) -> str:
    """
    Non-streaming completion fallback.
    """
    config = get_ai_config()
    base_url = config["base_url"]
    api_key = os.getenv("FREE_LLM_API_KEY", "").strip()
    model = model_override or config["model"]

    if not base_url or not api_key or not model:
        raise AIConfigurationError("AI gateway credentials are incomplete. Please configure them in Settings.")

    endpoint = build_endpoint_url(base_url)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "temperature": 0.7
    }

    try:
        response = requests.post(
            endpoint,
            headers=headers,
            json=payload,
            timeout=(10, timeout)
        )
    except Exception as err:
        error_msg = diagnose_request_exception(err, endpoint, timeout=timeout)
        raise AIServiceError(error_msg)

    if response.status_code != 200:
        error_msg = diagnose_http_error(response, endpoint, model)
        raise AIServiceError(error_msg)

    data = response.json()
    choices = data.get("choices", [])
    if choices:
        return choices[0].get("message", {}).get("content", "")
    return ""


def generate_title_from_prompt(prompt: str) -> str:
    """
    Generates a concise 3-6 word conversation title from the first prompt.
    """
    cleaned = re.sub(r'[\r\n\t]+', ' ', prompt).strip()
    cleaned = re.sub(r'^[#*\-•\s]+', '', cleaned)
    
    # Strip common conversational starters
    prefixes = [
        "can you help me with", "can you help me to", "can you explain",
        "please explain", "what is", "how do i", "how to", "tell me about",
        "write a", "create a"
    ]
    lower = cleaned.lower()
    for prefix in prefixes:
        if lower.startswith(prefix):
            cleaned = cleaned[len(prefix):].strip()
            break
            
    words = cleaned.split()
    if not words:
        return "New Chat"
    
    title = " ".join(words[:5])
    if len(title) > 36:
        title = title[:33] + "..."
    return title.capitalize()
