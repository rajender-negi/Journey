"""Lifecycle stage 3 (Model) trial: run the same agent on any OpenAI-compatible Chat Completions endpoint
(Google Gemini API OpenAI compatibility, Ollama, Azure AI Foundry, ...), without changing the graph.

It exposes the same `client.messages.create(...)` call the graph already makes, translates the Claude Messages
format to Chat Completions and back, and returns content blocks shaped like Claude's (text / tool_use).

    MODEL_PROVIDER=openai_compat
    OPENAI_COMPAT_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
    OPENAI_COMPAT_API_KEY=<key>            # a secret, never in code
    MODEL_MAIN=gemini-...  MODEL_SMALL=gemini-...
"""
import asyncio
import json
import os
import uuid
from types import SimpleNamespace

import httpx

RETRIES = int(os.getenv("OPENAI_COMPAT_RETRIES", "6"))
# Gemini 3 models return a thought signature on function calls and require it back in the next request
# (extra_content.google.thought_signature). We keep it per tool-call id; history without one gets Google's
# documented placeholder so older turns stay valid.
_EXTRA: dict[str, dict] = {}
SKIP_SIG = {"google": {"thought_signature": "skip_thought_signature_validator"}}


class Block(SimpleNamespace):
    def model_dump(self, exclude_none=True):
        return {k: v for k, v in vars(self).items() if v is not None}


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if b.get("type") == "text")


def _gemini() -> bool:
    return "googleapis.com" in os.getenv("OPENAI_COMPAT_BASE_URL", "")


def clean_schema(s):
    """Keep JSON Schema to the subset OpenAI-compatible endpoints accept (Gemini rejects some keywords)."""
    if isinstance(s, list):
        return [clean_schema(x) for x in s]
    if not isinstance(s, dict):
        return s
    any_of = s.get("anyOf")
    if any_of and len(any_of) == 2 and {"type": "null"} in any_of:
        s = {**{k: v for k, v in s.items() if k != "anyOf"}, **next(x for x in any_of if x != {"type": "null"})}
    return {k: clean_schema(v) for k, v in s.items() if k not in ("title", "additionalProperties", "$schema", "default", "examples")}


def to_openai(system, messages: list[dict], tools: list[dict] | None) -> tuple[list[dict], list[dict] | None]:
    sys_text = _text(system) if isinstance(system, list) else (system or "")
    out = [{"role": "system", "content": sys_text}]
    for m in messages:
        c = m["content"]
        if m["role"] == "assistant":
            blocks = c if isinstance(c, list) else [{"type": "text", "text": c}]
            calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {})}}
                     for b in blocks if b.get("type") == "tool_use"]
            for i, call in enumerate(calls):
                extra = _EXTRA.get(call["id"]) or (SKIP_SIG if i == 0 and _gemini() else None)
                if extra:
                    call["extra_content"] = extra
            msg = {"role": "assistant", "content": _text(blocks) or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
            continue
        if isinstance(c, str):
            out.append({"role": "user", "content": c})
            continue
        for b in c:  # tool results become role "tool" messages, text stays a user message
            if b.get("type") == "tool_result":
                body = b["content"] if isinstance(b["content"], str) else _text(b["content"])
                out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": ("ERROR: " if b.get("is_error") else "") + body})
        t = _text(c)
        if t:
            out.append({"role": "user", "content": t})
    fns = None
    if tools:
        fns = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                 "parameters": clean_schema(t.get("input_schema") or {"type": "object", "properties": {}})}} for t in tools]
    return out, fns


def from_openai(data: dict):
    ch = (data.get("choices") or [{}])[0]
    msg = ch.get("message") or {}
    blocks = []
    if msg.get("content"):
        blocks.append(Block(type="text", text=msg["content"]))
    for i, tc in enumerate(msg.get("tool_calls") or []):
        f = tc.get("function") or {}
        try:
            args = json.loads(f.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        cid = tc.get("id") or f"call_{uuid.uuid4().hex[:12]}"
        if tc.get("extra_content"):
            _EXTRA[cid] = tc["extra_content"]
        blocks.append(Block(type="tool_use", id=cid, name=f.get("name"), input=args))
    u = data.get("usage") or {}
    stop = "tool_use" if msg.get("tool_calls") else ("max_tokens" if ch.get("finish_reason") == "length" else "end_turn")
    return SimpleNamespace(content=blocks, stop_reason=stop,
                           usage=SimpleNamespace(input_tokens=u.get("prompt_tokens", 0), output_tokens=u.get("completion_tokens", 0)))


class _Messages:
    def __init__(self, base_url: str, api_key: str):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.key = api_key

    async def create(self, model, max_tokens, messages, system=None, tools=None, **_):
        msgs, fns = to_openai(system, messages, [{k: v for k, v in t.items() if k != "cache_control"} for t in (tools or [])] or None)
        body = {"model": model, "max_tokens": max_tokens, "messages": msgs}
        if fns:
            body["tools"] = fns
        async with httpx.AsyncClient(timeout=120) as c:
            for attempt in range(RETRIES):
                r = await c.post(self.url, json=body, headers={"Authorization": f"Bearer {self.key}"})
                if r.status_code in (429, 500, 502, 503) and attempt < RETRIES - 1:  # free tiers rate-limit: wait and retry
                    wait = float(r.headers.get("retry-after", 0) or 0) or min(60, 5 * 2 ** attempt)
                    await asyncio.sleep(wait)
                    continue
                if r.status_code >= 400:
                    raise RuntimeError(f"model endpoint returned {r.status_code}: {r.text[:300]}")
                return from_openai(r.json())


class Client:
    def __init__(self, base_url: str | None = None, api_key: str | None = None):
        self.messages = _Messages(base_url or os.environ["OPENAI_COMPAT_BASE_URL"], api_key or os.environ["OPENAI_COMPAT_API_KEY"])
