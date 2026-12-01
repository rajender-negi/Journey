"""1·6 Augmented LLM: one place every model call goes through (screens, routing, the agent, the evaluator).

- Prompt caching: the system prompt and tool definitions are marked cacheable, so each turn pays only for new text.
- Every call is a gen_ai span with token usage.
- Tests replace the client with a scripted fake (see tests/fakes.py); nothing here needs a key at import time.
"""
import json
import re

from . import config
from .telemetry import model_span

_client = None


def client():
    global _client
    if _client is None:
        if config.MODEL_PROVIDER == "openai_compat":  # lifecycle stage 3 trial: same graph, another model
            from .openai_compat import Client
            _client = Client()
        else:
            import anthropic
            _client = anthropic.AsyncAnthropic()  # reads ANTHROPIC_API_KEY from the environment
    return _client


def set_client(c):
    """Swap the model client (tests use a scripted fake)."""
    global _client
    _client = c


async def chat(model: str, system: str, messages: list[dict], tools: list[dict] | None = None, max_tokens: int | None = None):
    kw = dict(model=model, max_tokens=max_tokens or config.MAX_TOKENS, messages=messages,
              system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}])
    if tools:
        tools = [dict(t) for t in tools]
        tools[-1] = {**tools[-1], "cache_control": {"type": "ephemeral"}}
        kw["tools"] = tools
    with model_span(model) as s:
        r = await client().messages.create(**kw)
        u = getattr(r, "usage", None)
        if u:
            s.set_attribute("gen_ai.usage.input_tokens", getattr(u, "input_tokens", 0) or 0)
            s.set_attribute("gen_ai.usage.output_tokens", getattr(u, "output_tokens", 0) or 0)
        s.set_attribute("gen_ai.response.finish_reasons", [str(getattr(r, "stop_reason", ""))])
        return r


def text_of(r) -> str:
    return "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")


def tokens_of(r) -> int:
    u = getattr(r, "usage", None)
    return (getattr(u, "input_tokens", 0) or 0) + (getattr(u, "output_tokens", 0) or 0) if u else 0


async def classify(system: str, text: str, model: str | None = None) -> dict:
    """A small-model call that must answer with one JSON object."""
    r = await chat(model or config.MODEL_SMALL, system + "\nAnswer with one JSON object only.", [{"role": "user", "content": text}], max_tokens=300)
    m = re.search(r"\{.*\}", text_of(r), re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}
