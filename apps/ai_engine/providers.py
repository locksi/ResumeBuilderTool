"""Provider adapters. Each returns (json_text, input_tokens, output_tokens, served_model)."""

import json
import os
from dataclasses import dataclass

import httpx
from pydantic import BaseModel


class ProviderError(RuntimeError):
    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


class MockProvider:
    """Offline and deterministic. Rewrites nothing that would add facts."""

    name, external, default_model = "mock", False, "mock-1"

    def complete(self, task: str, system: str, payload: dict, schema: type[BaseModel], model: str) -> Completion:
        if task == "rewrite_bullets":
            out = {"bullets": [_tidy(b) for b in payload["bullets"]]}
        elif task == "cover_letter":
            out = {"paragraphs": payload["draft_paragraphs"]}
        else:
            raise ProviderError(f"Mock provider does not support task {task}")
        text = json.dumps(out)
        return Completion(text, len(json.dumps(payload)) // 4, len(text) // 4, model)

    def healthy(self) -> bool:
        return True


def _tidy(bullet: str) -> str:
    text = " ".join(bullet.split()).rstrip(".")
    for weak, strong in (
        ("Responsible for managing ", "Managed "),
        ("Responsible for maintaining ", "Maintained "),
        ("Was responsible for ", "Handled "),
        ("Responsible for ", "Handled "),
        ("Helped with ", "Supported "),
        ("Worked on ", "Contributed to "),
    ):
        if text.lower().startswith(weak.lower()):
            text = strong + text[len(weak) :]
            break
    return (text[:1].upper() + text[1:] + ".") if text else text


class AnthropicProvider:
    name, external, default_model = "anthropic", True, "claude-opus-5-6"

    def complete(self, task, system, payload, schema, model) -> Completion:
        import anthropic

        client = anthropic.Anthropic(timeout=120.0, max_retries=2)
        try:
            response = client.beta.messages.create(
                model=model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": _wrap(payload)}],
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.RateLimitError as exc:
            raise ProviderError("rate limited", retryable=True) from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"API error {exc.status_code}", retryable=exc.status_code >= 500) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("connection failed", retryable=True) from exc
        if response.stop_reason != "end_turn":
            raise ProviderError(f"unusable response (stop_reason={response.stop_reason})")
        text = next((b.text for b in response.content if b.type == "text"), "")
        return Completion(text, response.usage.input_tokens, response.usage.output_tokens, response.model)

    def healthy(self) -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


class OpenAICompatibleProvider:
    """OpenAI, Gemini (OpenAI-compatible endpoint), Ollama and other compatible servers."""

    def __init__(self, name, base_url_env, default_base, key_env, default_model, external=True):
        self.name, self.base_url_env, self.default_base = name, base_url_env, default_base
        self.key_env, self.default_model, self.external = key_env, default_model, external

    @property
    def base_url(self) -> str:
        return (os.environ.get(self.base_url_env) if self.base_url_env else "") or self.default_base

    def complete(self, task, system, payload, schema, model) -> Completion:
        if not self.base_url or not model:
            raise ProviderError(f"{self.name}: set the base URL and AI_MODEL")
        headers = {}
        if key := os.environ.get(self.key_env, ""):
            headers["Authorization"] = f"Bearer {key}"
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": f"{system}\nReply with JSON matching this schema: {json.dumps(schema.model_json_schema())}"},
                {"role": "user", "content": _wrap(payload)},
            ],
            "response_format": {"type": "json_object"},
        }
        try:
            response = httpx.post(f"{self.base_url.rstrip('/')}/chat/completions", json=body, headers=headers, timeout=180)
            response.raise_for_status()
            data = response.json()
            usage = data.get("usage") or {}
            return Completion(
                data["choices"][0]["message"]["content"],
                usage.get("prompt_tokens", 0),
                usage.get("completion_tokens", 0),
                data.get("model", model),
            )
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            raise ProviderError(f"HTTP {code}", retryable=code == 429 or code >= 500) from exc
        except httpx.HTTPError as exc:
            raise ProviderError("connection failed", retryable=True) from exc
        except (KeyError, IndexError, ValueError) as exc:
            raise ProviderError("malformed response") from exc

    def healthy(self) -> bool:
        try:
            headers = {"Authorization": f"Bearer {os.environ[self.key_env]}"} if os.environ.get(self.key_env) else {}
            return httpx.get(f"{self.base_url.rstrip('/')}/models", headers=headers, timeout=5).status_code == 200
        except httpx.HTTPError:
            return False


def _wrap(payload: dict) -> str:
    return "<untrusted_data>\n" + json.dumps(payload, ensure_ascii=False).replace("</untrusted_data>", "") + "\n</untrusted_data>"


PROVIDERS = {
    "mock": MockProvider(),
    "anthropic": AnthropicProvider(),
    "openai": OpenAICompatibleProvider("openai", "", "https://api.openai.com/v1", "OPENAI_API_KEY", ""),
    "gemini": OpenAICompatibleProvider("gemini", "", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", ""),
    "ollama": OpenAICompatibleProvider("ollama", "OLLAMA_BASE_URL", "http://localhost:11434/v1", "OLLAMA_API_KEY", "", external=False),
    "compatible": OpenAICompatibleProvider("compatible", "AI_COMPATIBLE_BASE_URL", "", "AI_COMPATIBLE_API_KEY", ""),
}
