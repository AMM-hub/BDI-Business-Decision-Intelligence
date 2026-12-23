"""Universal provider-agnostic LLM adapter supporting OpenAI-compatible, Ollama, Gemini, Anthropic, and offline mode."""

from __future__ import annotations

import json
import os
import re
from typing import Literal, TypeVar

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

load_dotenv()

ProviderType = Literal["offline_deterministic", "cache", "openai_compatible", "ollama", "gemini", "anthropic"]
T = TypeVar("T", bound=BaseModel)


class LLMConfig(BaseModel):
    provider: ProviderType = "offline_deterministic"
    base_url: str = "https://openrouter.ai/api/v1"
    api_key: str = ""
    model: str = "deepseek/deepseek-chat"
    timeout_seconds: float = 90.0
    max_retries: int = 2
    temperature: float = 0.0

    @classmethod
    def from_env(cls, **overrides) -> "LLMConfig":
        raw_provider = (overrides.get("provider") or os.getenv("LLM_PROVIDER") or "offline_deterministic").strip().lower()
        if raw_provider not in ("offline_deterministic", "cache", "openai_compatible", "ollama", "gemini", "anthropic"):
            raise ValueError(f"Unsupported LLM_PROVIDER: {raw_provider}")
        default_base = "http://localhost:11434" if raw_provider == "ollama" else "https://openrouter.ai/api/v1"
        return cls(
            provider=raw_provider,  # type: ignore[arg-type]
            base_url=str(overrides.get("base_url") or os.getenv("LLM_BASE_URL") or default_base).rstrip("/"),
            api_key=str(overrides.get("api_key") or os.getenv("LLM_API_KEY") or ""),
            model=str(overrides.get("model") or os.getenv("LLM_MODEL") or "deepseek/deepseek-chat"),
            timeout_seconds=float(overrides.get("timeout_seconds") or os.getenv("LLM_TIMEOUT_SECONDS") or 90.0),
            max_retries=int(overrides.get("max_retries") or os.getenv("LLM_MAX_RETRIES") or 2),
            temperature=0.0,
        )


def _extract_json_object(raw_text: str) -> str:
    """Strip markdown code fences or surrounding prose to isolate a JSON object."""
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1]
    return text


class UniversalLLMClient:
    """Calls any supported LLM provider with temperature=0 and Pydantic validation-repair retries."""

    def __init__(self, config: LLMConfig, http_client: httpx.Client | None = None) -> None:
        self.config = config
        self._external_client = http_client

    def _call_provider(self, system_prompt: str, user_prompt: str) -> str:
        cfg = self.config
        client = self._external_client or httpx.Client(timeout=cfg.timeout_seconds)
        should_close = self._external_client is None
        try:
            if cfg.provider == "openai_compatible":
                headers = {"Content-Type": "application/json"}
                if cfg.api_key:
                    headers["Authorization"] = f"Bearer {cfg.api_key}"
                payload = {
                    "model": cfg.model,
                    "temperature": cfg.temperature,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                }
                resp = client.post(f"{cfg.base_url}/chat/completions", headers=headers, json=payload)
                resp.raise_for_status()
                return str(resp.json()["choices"][0]["message"]["content"])

            if cfg.provider == "ollama":
                payload = {
                    "model": cfg.model,
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": cfg.temperature, "num_ctx": 16384},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                }
                resp = client.post(f"{cfg.base_url}/api/chat", json=payload)
                resp.raise_for_status()
                return str(resp.json()["message"]["content"])

            if cfg.provider == "gemini":
                if not cfg.api_key:
                    raise ValueError("LLM_API_KEY is required for provider='gemini'.")
                base = cfg.base_url if "generativelanguage.googleapis.com" in cfg.base_url else "https://generativelanguage.googleapis.com"
                url = f"{base}/v1beta/models/{cfg.model}:generateContent?key={cfg.api_key}"
                payload = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {
                        "temperature": cfg.temperature,
                        "responseMimeType": "application/json",
                    },
                }
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                return str(resp.json()["candidates"][0]["content"]["parts"][0]["text"])

            if cfg.provider == "anthropic":
                if not cfg.api_key:
                    raise ValueError("LLM_API_KEY is required for provider='anthropic'.")
                base = cfg.base_url if "anthropic.com" in cfg.base_url else "https://api.anthropic.com"
                headers = {
                    "Content-Type": "application/json",
                    "x-api-key": cfg.api_key,
                    "anthropic-version": "2023-06-01",
                }
                payload = {
                    "model": cfg.model,
                    "max_tokens": 4096,
                    "temperature": cfg.temperature,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                }
                resp = client.post(f"{base}/v1/messages", headers=headers, json=payload)
                resp.raise_for_status()
                return str(resp.json()["content"][0]["text"])

            raise ValueError(f"Provider '{cfg.provider}' does not perform remote HTTP calls.")
        finally:
            if should_close:
                client.close()

    def complete_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
    ) -> T:
        schema_json = json.dumps(response_model.model_json_schema(), separators=(",", ":"))
        enriched_system = (
            f"{system_prompt}\n\n"
            "Return ONLY a single valid JSON object conforming strictly to this JSON Schema:\n"
            f"{schema_json}"
        )
        current_user = user_prompt
        last_error: Exception | None = None

        for attempt in range(self.config.max_retries + 1):
            raw = self._call_provider(enriched_system, current_user)
            json_text = _extract_json_object(raw)
            try:
                parsed = json.loads(json_text)
                return response_model.model_validate(parsed)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = exc
                if attempt >= self.config.max_retries:
                    break
                current_user = (
                    f"{user_prompt}\n\n"
                    f"PREVIOUS OUTPUT FAILED VALIDATION (attempt {attempt + 1}):\n{exc}\n"
                    "Fix every validation error and return ONLY the corrected valid JSON object."
                )

        raise ValueError(f"Structured output validation failed after {self.config.max_retries + 1} attempts: {last_error}")
