"""The OpenAI-compatible adapter: Claude-format in, Chat Completions out, and back. Offline, with a fake HTTP endpoint."""
import asyncio
import json

import httpx

from refund_agent import openai_compat as oc


def test_tool_round_trip(monkeypatch):
    seen = {}

    def handler(req: httpx.Request):
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls", "message": {"content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "payments_list", "arguments": '{"order_id": "ORD-100001"}'}}]}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 3}})

    real = httpx.AsyncClient
    monkeypatch.setattr(oc.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    msgs = [{"role": "user", "content": "charged twice on ORD-100001"},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t0", "name": "orders_get", "input": {"order_id": "ORD-100001"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t0", "content": '{"id": "ORD-100001"}'}]}]
    tools = [{"name": "payments_list", "description": "x", "input_schema": {"type": "object", "title": "T", "properties": {
        "order_id": {"type": "string"}, "approval_id": {"anyOf": [{"type": "integer"}, {"type": "null"}], "default": None}}}}]
    r = asyncio.run(oc.Client("http://x/v1", "k").messages.create(model="m", max_tokens=50, messages=msgs,
                                                                   system=[{"type": "text", "text": "sys"}], tools=tools))
    b = seen["body"]
    assert [m["role"] for m in b["messages"]] == ["system", "user", "assistant", "tool"]
    assert b["messages"][2]["tool_calls"][0]["function"]["name"] == "orders_get"
    params = b["tools"][0]["function"]["parameters"]
    assert "title" not in params and params["properties"]["approval_id"] == {"type": "integer"}
    assert r.stop_reason == "tool_use" and r.content[0].type == "tool_use" and r.content[0].input == {"order_id": "ORD-100001"}
    assert r.usage.input_tokens == 11


def test_gemini_thought_signature_is_sent_back(monkeypatch):
    monkeypatch.setenv("OPENAI_COMPAT_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
    r = oc.from_openai({"choices": [{"message": {"tool_calls": [{"id": "g1", "type": "function", "extra_content": {"google": {"thought_signature": "SIG"}},
                                                                 "function": {"name": "orders_get", "arguments": "{}"}}]}}]})
    hist = [{"role": "assistant", "content": [{"type": "tool_use", "id": r.content[0].id, "name": "orders_get", "input": {}}]},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "old", "name": "orders_list", "input": {}}]}]
    msgs, _ = oc.to_openai("s", hist, None)
    assert msgs[1]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "SIG"
    assert msgs[2]["tool_calls"][0]["extra_content"] == oc.SKIP_SIG
