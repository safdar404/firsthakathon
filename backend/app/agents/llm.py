"""Provider-agnostic LLM client (Anthropic or any OpenAI-compatible API).

If no key is configured, or a call fails, callers fall back to deterministic templates,
so the demo never breaks on stage. The LLM is NEVER asked for a compliance decision.
"""
from __future__ import annotations

import json
import os
import re
import time

import httpx


class LLMUnavailable(RuntimeError):
    pass


def anthropic_key() -> str:
    """Anthropic key; also accepted if an sk-ant- key was pasted into OPENAI_API_KEY by mistake."""
    k = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not k and (os.getenv("OPENAI_API_KEY") or "").strip().startswith("sk-ant-"):
        k = os.environ["OPENAI_API_KEY"].strip()
    return k


def openai_key() -> str:
    k = (os.getenv("OPENAI_API_KEY") or "").strip()
    return "" if k.startswith("sk-ant-") else k


def provider() -> str:
    p = (os.getenv("LLM_PROVIDER") or "").strip().lower()
    if p:
        return p
    if anthropic_key():
        return "anthropic"
    if openai_key():
        return "openai"
    return "none"


def model_name() -> str:
    p = provider()
    if p == "anthropic":
        return os.getenv("ANTHROPIC_MODEL") or "claude-sonnet-5-5"
    if p == "openai":
        return os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
    return "offline-templates"


def complete(system: str, user: str, max_tokens: int = 900, temperature: float = 0.2) -> tuple[str, dict]:
    p = provider()
    t0 = time.time()
    try:
        if p == "anthropic":
            r = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": anthropic_key(),
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model_name(),
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
                timeout=45,
            )
            r.raise_for_status()
            text = "".join(b.get("text", "") for b in r.json()["content"])
        elif p == "openai":
            base = os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
            r = httpx.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {openai_key()}"},
                json={
                    "model": model_name(),
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                },
                timeout=45,
            )
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"]
        else:
            raise LLMUnavailable("No LLM configured")
    except LLMUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001
        raise LLMUnavailable(str(exc)) from exc
    return text, {"provider": p, "model": model_name(), "ms": int((time.time() - t0) * 1000)}


def extract_json(text: str):
    m = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    raw = m.group(1) if m else text
    start = min([i for i in (raw.find("{"), raw.find("[")) if i >= 0], default=0)
    return json.loads(raw[start:])


def supports_tools() -> bool:
    """Tool-use supervisor runs on Anthropic (Claude). Other providers use the fixed workflow."""
    return provider() == "anthropic" and bool(anthropic_key())


def chat_tools(system: str, messages: list, tools: list, max_tokens: int = 1200) -> dict:
    """One Claude turn with tools. Returns the raw Messages API response (content blocks, stop_reason)."""
    if not supports_tools():
        raise LLMUnavailable("Tool use needs an Anthropic key")
    try:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": anthropic_key(), "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": model_name(), "max_tokens": max_tokens, "temperature": 0, "system": system, "tools": tools, "messages": messages},
            timeout=60,
        )
        r.raise_for_status()
        return r.json()
    except Exception as exc:  # noqa: BLE001
        raise LLMUnavailable(str(exc)) from exc


def complete_vision(system: str, text: str, image: bytes, media_type: str = "image/jpeg", max_tokens: int = 4000) -> tuple[str, dict]:
    """Ask the model about an image (scanned plan). Anthropic or OpenAI-compatible vision models."""
    import base64

    b64 = base64.b64encode(image).decode()
    p = provider()
    t0 = time.time()
    try:
        if p == "anthropic":
            r = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": anthropic_key(), "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={
                    "model": model_name(), "max_tokens": max_tokens, "temperature": 0, "system": system,
                    "messages": [{"role": "user", "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": b64}},
                        {"type": "text", "text": text},
                    ]}],
                },
                timeout=90,
            )
            r.raise_for_status()
            out = "".join(b.get("text", "") for b in r.json()["content"])
        elif p == "openai":
            base = os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
            r = httpx.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {openai_key()}"},
                json={"model": model_name(), "max_tokens": max_tokens, "temperature": 0, "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{b64}"}}]},
                ]},
                timeout=90,
            )
            r.raise_for_status()
            out = r.json()["choices"][0]["message"]["content"]
        else:
            raise LLMUnavailable("No LLM configured")
    except LLMUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001
        raise LLMUnavailable(str(exc)) from exc
    return out, {"provider": p, "model": model_name(), "ms": int((time.time() - t0) * 1000)}
