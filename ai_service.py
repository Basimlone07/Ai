"""
AI Service module for BASIM'S AI.
Provides shared conversation configuration and helpers for the NVIDIA NIM adapter.
"""

import json
import os
import re
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

# Load environment variables
load_dotenv(dotenv_path=ENV_PATH)

DEFAULT_NVIDIA_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"

# Default system prompt for BASIM'S AI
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


def scrub_sensitive_data(text: str) -> str:
    """Removes API keys, authorization tokens, and query credentials from text."""
    if not text:
        return ""
    # Scrub credentials and authorization data from diagnostic text.
    cleaned = re.sub(r'(?i)(api[_-]?key\s*[=:]\s*)[^\s,;]+', r'\1[REDACTED_API_KEY]', text)
    cleaned = re.sub(r'([?&]key=)[^&\s]+', r'\1[REDACTED_API_KEY]', cleaned)
    # Scrub Bearer tokens or authorization headers
    cleaned = re.sub(r'(Bearer\s+)[A-Za-z0-9._-]+', r'\1[REDACTED_TOKEN]', cleaned)
    return cleaned
def get_ai_config() -> Dict[str, Any]:
    """Returns safe NVIDIA NIM metadata without exposing the server-only prompt."""
    model = os.getenv("NVIDIA_MODEL", DEFAULT_NVIDIA_MODEL).strip() or DEFAULT_NVIDIA_MODEL
    has_api_key = bool(os.getenv("NVIDIA_API_KEY", "").strip())
    return {
        "provider": "nvidia",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "has_api_key": has_api_key,
        "model": model,
        "is_configured": has_api_key,
    }


def prepare_messages(conversation_history: List[Dict[str, str]], system_prompt: Optional[str] = None) -> List[Dict[str, str]]:
    """
    Sanitizes conversation history for the configured AI provider.
    Retains up to the last 20 messages to balance context budget and performance.
    """
    recent_history = conversation_history[-20:]
    formatted_messages: List[Dict[str, str]] = []
    for msg in recent_history:
        role = msg.get("role", "user")
        content = (msg.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            formatted_messages.append({"role": role, "content": content})
    return formatted_messages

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
