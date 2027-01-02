"""Provider adapters. Each returns JSON text with token counts and the model that served it.

Adapters take their connection details from a ProviderConfig, so settings saved in the interface and
environment variables behave the same way.
"""

import ipaddress
import json
import os
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel

LOCAL_NAMES = {"localhost", "ollama", "host.docker.internal"}


class ProviderError(RuntimeError):
    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class ProviderConfig:
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    input_price: Decimal | None = None  # USD per million tokens
    output_price: Decimal | None = None
    enabled: bool = True


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


def is_local_url(url: str) -> bool:
    """True only for addresses that keep data on this machine or its private network."""
    host = (urlparse(url).hostname or "").lower()
    if host in LOCAL_NAMES:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


def _request(method: str, url: str, *, timeout: float, **kwargs) -> dict:
    try:
        send = httpx.post if method == "POST" else httpx.get
        response = send(url, timeout=timeout, **kwargs)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        raise ProviderError(f"HTTP {code}", retryable=code == 429 or code >= 500) from exc
    except httpx.TimeoutException as exc:
        raise ProviderError("timed out", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise ProviderError("connection failed", retryable=True) from exc
    except ValueError as exc:
        raise ProviderError("malformed response") from exc


def _wrap(payload: dict) -> str:
    return "<untrusted_data>\n" + json.dumps(payload, ensure_ascii=False).replace("</untrusted_data>", "") + "\n</untrusted_data>"


class Provider:
    name = label = ""
    default_model = default_base = default_embedding_model = ""
    key_env = base_env = ""
    needs_key = False
    simulated = False

    def env_config(self) -> ProviderConfig:
        base = (os.environ.get(self.base_env, "") if self.base_env else "") or self.default_base
        return ProviderConfig(api_key=os.environ.get(self.key_env, "") if self.key_env else "", base_url=base)

    def is_external(self, config: ProviderConfig | None = None) -> bool:
        return not is_local_url((config or self.env_config()).base_url)

    @property
    def external(self) -> bool:
        return self.is_external()

    def configured(self, config: ProviderConfig) -> bool:
        return bool(config.base_url) and (not self.needs_key or bool(config.api_key))

    def complete(self, task, system, payload, schema: type[BaseModel], model, config: ProviderConfig | None = None) -> Completion:
        raise NotImplementedError

    def list_models(self, config: ProviderConfig) -> list[str]:
        raise NotImplementedError

    def embed(self, texts: list[str], model: str, config: ProviderConfig) -> tuple[list[list[float]], int]:
        raise ProviderError(f"{self.name} has no embedding support here")


class MockProvider(Provider):
    """Offline and deterministic. No model runs: output is produced by fixed rules and labelled as simulated."""

    name, label, default_model, simulated = "mock", "Simulated (no AI model)", "mock-1", True

    def is_external(self, config=None) -> bool:
        return False

    def configured(self, config) -> bool:
        return True

    def list_models(self, config) -> list[str]:
        return [self.default_model]

    def complete(self, task, system, payload, schema, model, config=None) -> Completion:
        if task == "rewrite_bullets":
            out: dict = {"bullets": [_tidy(b) for b in payload["bullets"]]}
        elif task == "cover_letter":
            out = {"paragraphs": payload["draft_paragraphs"]}
        elif task == "professional_summary":
            years = payload.get("years_of_experience") or 0
            opening = payload.get("current_title") or "Candidate"
            if years >= 1:
                opening += f" with {int(years)} years of experience"
            skills = ", ".join(payload.get("skills", [])[:6])
            out = {"summary": f"{opening}." + (f" Skills include {skills}." if skills else "")}
        elif task == "interview_questions":
            out = {
                "technical": [f"Describe how you have worked with {t}." for t in payload.get("requirements", [])[:5]],
                "behavioural": ["Tell me about a time you had to learn something quickly."],
            }
        elif task == "extract_requirements":
            out = {"skills": []}  # there is no model to read the advertisement
        elif task == "connection_test":
            out = {"reply": "ok"}
        else:
            raise ProviderError(f"Mock provider does not support task {task}")
        text = json.dumps(out)
        return Completion(text, len(json.dumps(payload)) // 4, len(text) // 4, model)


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


class AnthropicProvider(Provider):
    name, label, needs_key = "anthropic", "Anthropic", True
    default_model, default_base, key_env = "claude-opus-5-6", "https://api.anthropic.com", "ANTHROPIC_API_KEY"

    def configured(self, config) -> bool:
        return bool(config.api_key or os.environ.get("ANTHROPIC_AUTH_TOKEN"))

    def _client(self, config, **kwargs):
        import anthropic

        options = {"api_key": config.api_key} if config.api_key else {}
        if config.base_url and config.base_url != self.default_base:
            options["base_url"] = config.base_url
        return anthropic.Anthropic(**options, **kwargs)

    def complete(self, task, system, payload, schema, model, config=None) -> Completion:
        import anthropic

        client = self._client(config or self.env_config(), timeout=120.0, max_retries=2)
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

    def list_models(self, config) -> list[str]:
        import anthropic

        try:
            return [m.id for m in self._client(config, timeout=10.0, max_retries=0).models.list(limit=100)]
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"API error {exc.status_code}") from exc
        except anthropic.AnthropicError as exc:
            raise ProviderError("connection failed or no credentials", retryable=True) from exc


class OpenAICompatibleProvider(Provider):
    """OpenAI, Google Gemini (through its OpenAI-compatible endpoint) and other compatible servers."""

    def __init__(self, name, label, base_env, default_base, key_env, needs_key=True, embedding_model=""):
        self.name, self.label, self.base_env, self.default_base = name, label, base_env, default_base
        self.key_env, self.needs_key, self.default_embedding_model = key_env, needs_key, embedding_model

    @staticmethod
    def _headers(config) -> dict:
        return {"Authorization": f"Bearer {config.api_key}"} if config.api_key else {}

    def _url(self, config, path: str) -> str:
        if not config.base_url:
            raise ProviderError(f"{self.name}: set the base URL")
        return f"{config.base_url.rstrip('/')}/{path}"

    def complete(self, task, system, payload, schema, model, config=None) -> Completion:
        config = config or self.env_config()
        if not config.base_url or not model:
            raise ProviderError(f"{self.name}: set the base URL and a model")
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": f"{system}\nReply with JSON matching this schema: {json.dumps(schema.model_json_schema())}"},
                {"role": "user", "content": _wrap(payload)},
            ],
            "response_format": {"type": "json_object"},
        }
        data = _request("POST", self._url(config, "chat/completions"), json=body, headers=self._headers(config), timeout=180)
        try:
            usage = data.get("usage") or {}
            return Completion(
                data["choices"][0]["message"]["content"],
                usage.get("prompt_tokens", 0),
                usage.get("completion_tokens", 0),
                data.get("model", model),
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("malformed response") from exc

    def list_models(self, config) -> list[str]:
        data = _request("GET", self._url(config, "models"), headers=self._headers(config), timeout=10)
        try:
            return sorted(str(m["id"]).removeprefix("models/") for m in data["data"])
        except (KeyError, TypeError) as exc:
            raise ProviderError("malformed response") from exc

    def embed(self, texts, model, config):
        body = {"model": model, "input": texts}
        data = _request("POST", self._url(config, "embeddings"), json=body, headers=self._headers(config), timeout=120)
        try:
            return [row["embedding"] for row in data["data"]], (data.get("usage") or {}).get("prompt_tokens", 0)
        except (KeyError, TypeError) as exc:
            raise ProviderError("malformed response") from exc


class OllamaProvider(Provider):
    """Local models through Ollama's native API, which constrains output to the JSON schema."""

    name, label = "ollama", "Ollama (local)"
    default_base, base_env, key_env = "http://localhost:11434", "OLLAMA_BASE_URL", "OLLAMA_API_KEY"
    default_embedding_model = "all-minilm"

    def _url(self, config, path: str) -> str:
        base = (config.base_url or self.default_base).rstrip("/").removesuffix("/v1")
        return f"{base}/api/{path}"

    def _headers(self, config) -> dict:
        return {"Authorization": f"Bearer {config.api_key}"} if config.api_key else {}

    def complete(self, task, system, payload, schema, model, config=None) -> Completion:
        config = config or self.env_config()
        if not model:
            raise ProviderError("ollama: choose a model (for example one listed by the connection test)")
        body = {
            "model": model,
            "stream": False,
            "format": schema.model_json_schema(),
            "messages": [
                {"role": "system", "content": f"{system}\nReply with JSON only."},
                {"role": "user", "content": _wrap(payload)},
            ],
            # Deterministic, and bounded so a runaway generation cannot hold a worker.
            "options": {"temperature": 0, "seed": 1, "num_predict": 1500, "num_ctx": 8192},
        }
        data = _request("POST", self._url(config, "chat"), json=body, headers=self._headers(config), timeout=300)
        try:
            if data.get("done_reason") == "length":
                raise ProviderError("the model's answer was cut off")
            return Completion(
                data["message"]["content"], data.get("prompt_eval_count", 0), data.get("eval_count", 0), data.get("model", model)
            )
        except (KeyError, TypeError) as exc:
            raise ProviderError("malformed response") from exc

    def installed(self, config) -> list[dict]:
        """Downloaded models with their size on disk, which is roughly the memory each needs, plus a margin."""
        data = _request("GET", self._url(config, "tags"), headers=self._headers(config), timeout=5)
        try:
            return [
                {
                    "name": m["name"],
                    "gb": round(m["size"] / 1e9, 2),
                    "parameters": m.get("details", {}).get("parameter_size", ""),
                    "quantization": m.get("details", {}).get("quantization_level", ""),
                }
                for m in sorted(data["models"], key=lambda m: m["name"])
            ]
        except (KeyError, TypeError) as exc:
            raise ProviderError("malformed response") from exc

    def list_models(self, config) -> list[str]:
        data = _request("GET", self._url(config, "tags"), headers=self._headers(config), timeout=10)
        try:
            return sorted(m["name"] for m in data["models"])
        except (KeyError, TypeError) as exc:
            raise ProviderError("malformed response") from exc

    def embed(self, texts, model, config):
        body = {"model": model, "input": texts}
        data = _request("POST", self._url(config, "embed"), json=body, headers=self._headers(config), timeout=120)
        try:
            return data["embeddings"], data.get("prompt_eval_count", 0)
        except (KeyError, TypeError) as exc:
            raise ProviderError("malformed response") from exc


PROVIDERS: dict[str, Provider] = {
    "mock": MockProvider(),
    "ollama": OllamaProvider(),
    "anthropic": AnthropicProvider(),
    "openai": OpenAICompatibleProvider(
        "openai", "OpenAI", "", "https://api.openai.com/v1", "OPENAI_API_KEY", embedding_model="text-embedding-3-small"
    ),
    "gemini": OpenAICompatibleProvider(
        "gemini",
        "Google Gemini",
        "",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "GEMINI_API_KEY",
        embedding_model="gemini-embedding-001",
    ),
    "compatible": OpenAICompatibleProvider(
        "compatible", "OpenAI-compatible server", "AI_COMPATIBLE_BASE_URL", "", "AI_COMPATIBLE_API_KEY", needs_key=False
    ),
}
