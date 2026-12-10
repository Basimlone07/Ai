"""NVIDIA NIM provider adapter."""
import logging
import os
import re

import ai_service

logger = logging.getLogger("basims_ai")
NVIDIA = "nvidia"
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_NVIDIA_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"
NVIDIA_TIMEOUT_SECONDS = 60


def normalize_provider(value):
    if value is None or value == "":
        return NVIDIA
    if not isinstance(value, str):
        raise ValueError("Only the NVIDIA NIM provider is supported.")
    value = value.strip().lower()
    if value in {"nvidia_nim", "nim"}:
        value = NVIDIA
    if value != NVIDIA:
        raise ValueError("Only the NVIDIA NIM provider is supported.")
    return value


def get_default_provider():
    configured = os.getenv("AI_PROVIDER", NVIDIA).strip().lower()
    try:
        return normalize_provider(configured)
    except ValueError:
        logger.warning("Invalid AI_PROVIDER configuration; using NVIDIA NIM.")
        return NVIDIA


def provider_status():
    """Safe public configuration metadata; never returns credential values."""
    return {
        "default_provider": get_default_provider(),
        "providers": {
            NVIDIA: {
                "configured": bool(os.getenv("NVIDIA_API_KEY", "").strip()),
                "model": os.getenv("NVIDIA_MODEL", DEFAULT_NVIDIA_MODEL).strip()
                or DEFAULT_NVIDIA_MODEL,
            },
        },
    }


class NvidiaNimProvider:
    def __init__(self, api_key=None, model=None, client_factory=None):
        self.api_key = (api_key if api_key is not None else os.getenv("NVIDIA_API_KEY", "")).strip()
        self.model = (model if model is not None else os.getenv("NVIDIA_MODEL", DEFAULT_NVIDIA_MODEL)).strip()
        if not self.api_key:
            raise ai_service.AIConfigurationError("NVIDIA_API_KEY is not configured in the server environment.")
        if not self.model or len(self.model) > 200 or re.search(r"\s|\.\.", self.model):
            raise ai_service.AIConfigurationError("NVIDIA_MODEL is invalid. Set it to a model identifier from the NVIDIA API catalog.")
        if client_factory is None:
            try:
                from openai import OpenAI
                client_factory = OpenAI
            except ImportError as error:
                raise ai_service.AIConfigurationError("The OpenAI Python SDK is required for NVIDIA NIM. Install project requirements.") from error
        self._client_factory = client_factory
        self._client_instance = None

    @property
    def client(self):
        if self._client_instance is None:
            self._client_instance = self._client_factory(
                api_key=self.api_key,
                base_url=NVIDIA_BASE_URL,
                timeout=NVIDIA_TIMEOUT_SECONDS,
                max_retries=0,
            )
        return self._client_instance

    @staticmethod
    def _messages(messages):
        system_prompt = os.getenv("SYSTEM_PROMPT", ai_service.DEFAULT_SYSTEM_PROMPT).strip()
        if not system_prompt:
            system_prompt = ai_service.DEFAULT_SYSTEM_PROMPT
        result = [{"role": "system", "content": system_prompt}]
        for item in messages:
            role = item.get("role")
            content = item.get("content")
            if role in {"user", "assistant"} and isinstance(content, str):
                result.append({"role": role, "content": content})
        return result

    @staticmethod
    def _error(error):
        status = getattr(error, "status_code", None) or getattr(error, "code", None)
        try:
            status = int(status)
        except (TypeError, ValueError):
            status = None

        if status in (401, 403):
            category = "authentication"
        elif status in (400, 404, 422):
            category = "invalid_request"
        elif status == 429:
            category = "rate_limit"
        elif status and status >= 500:
            category = "upstream"
        else:
            category = "network_or_sdk"

        logger.warning(
            "NVIDIA NIM request failed (category=%s, status=%s, error_type=%s).",
            category,
            status or "unknown",
            type(error).__name__,
        )
        if category == "authentication":
            return ai_service.AIConfigurationError(
                "NVIDIA rejected the configured credentials or model access."
            )
        if category == "invalid_request":
            return ai_service.AIServiceError(
                "NVIDIA rejected the request configuration. Check NVIDIA_MODEL and request compatibility."
            )
        if category == "rate_limit":
            return ai_service.AIServiceError(
                "NVIDIA NIM rate limit reached. Please try again later."
            )
        return ai_service.AIServiceError(
            "NVIDIA NIM is temporarily unavailable. Please try again later."
        )

    def generate(self, messages):
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=self._messages(messages),
                stream=False,
            )
            text = response.choices[0].message.content
            if not isinstance(text, str) or not text.strip():
                raise ai_service.AIServiceError("NVIDIA returned an empty response.")
            return text
        except ai_service.AIServiceError: raise
        except Exception as error: raise self._error(error) from error
        finally:
            self.close()

    def stream(self, messages):
        response = None
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=self._messages(messages),
                stream=True,
            )
            for chunk in response:
                choices = getattr(chunk, "choices", None) or []
                if choices:
                    delta = getattr(choices[0], "delta", None)
                    content = getattr(delta, "content", None) if delta else None
                    if isinstance(content, str) and content: yield content
        except GeneratorExit:
            logger.info("NVIDIA NIM stream cancelled.")
            raise
        except Exception as error:
            raise self._error(error) from error
        finally:
            close = getattr(response, "close", None)
            if close:
                try:
                    close()
                except Exception as error:
                    logger.warning(
                        "NVIDIA stream cleanup failed (error_type=%s).",
                        type(error).__name__,
                    )
            self.close()

    def close(self):
        client, self._client_instance = self._client_instance, None
        if client is not None:
            try:
                client.close()
            except Exception as error:
                logger.warning(
                    "NVIDIA client cleanup failed (error_type=%s).",
                    type(error).__name__,
                )


def get_provider(provider):
    normalize_provider(provider)
    return NvidiaNimProvider()
