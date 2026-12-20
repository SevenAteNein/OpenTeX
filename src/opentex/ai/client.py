"""Chat clients for OpenAI-compatible endpoints (Ollama, LM Studio, llama.cpp,
OpenRouter, OpenAI, …) and Anthropic, using only the standard library.

API keys are kept in the OS keychain through the optional `keyring` package;
without it they are kept in memory for the session only.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

SERVICE = "OpenTeX"

SYSTEM_PROMPT = (
    "You are a LaTeX expert inside OpenTeX, a LaTeX editor. Answer concisely. When you propose changes, "
    "give complete LaTeX snippets in ```latex fenced blocks that can be pasted as they are. Do not invent packages."
)

_session_keys: dict[str, str] = {}


def get_key(provider: str) -> str:
    try:
        import keyring  # type: ignore

        return keyring.get_password(SERVICE, provider) or _session_keys.get(provider, "")
    except Exception:  # noqa: BLE001 - keyring missing or no backend
        return _session_keys.get(provider, "")


def set_key(provider: str, key: str) -> bool:
    """Store a key. Returns True if it went to the OS keychain."""
    _session_keys[provider] = key
    try:
        import keyring  # type: ignore

        if key:
            keyring.set_password(SERVICE, provider, key)
        else:
            try:
                keyring.delete_password(SERVICE, provider)
            except Exception:  # noqa: BLE001
                pass
        return True
    except Exception:  # noqa: BLE001
        return False


@dataclass
class AIConfig:
    provider: str = "openai-compatible"  # openai-compatible | anthropic
    base_url: str = "http://localhost:11434/v1"
    model: str = "llama3.1"
    api_key: str = ""
    timeout: float = 120


class AIError(RuntimeError):
    pass


def _post(url: str, headers: dict, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - user-configured endpoint
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise AIError(f"HTTP {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise AIError(f"Cannot reach {url}: {e.reason}") from e


def chat(cfg: AIConfig, messages: list[dict]) -> str:
    """messages: [{role: user|assistant, content: str}] → assistant reply."""
    if cfg.provider == "anthropic":
        base = (cfg.base_url or "https://api.anthropic.com").rstrip("/")
        if "localhost:11434" in base:
            base = "https://api.anthropic.com"
        data = _post(
            base + "/v1/messages",
            {"x-api-key": cfg.api_key, "anthropic-version": "2023-06-01"},
            {"model": cfg.model, "max_tokens": 4096, "system": SYSTEM_PROMPT, "messages": messages},
            cfg.timeout,
        )
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    base = cfg.base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
    data = _post(
        base + "/chat/completions",
        headers,
        {"model": cfg.model, "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages]},
        cfg.timeout,
    )
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError) as e:
        raise AIError(f"Unexpected response: {str(data)[:300]}") from e
