"""A scripted stand-in for the model, so the graph, tools, guardrails and approvals can be tested offline in CI.

It is NOT the agent: it follows a fixed script that mimics a good model on the scenario messages.
The real behaviour is measured by evals/ with a real model.
"""
import json
import re
from types import SimpleNamespace

ORDER = re.compile(r"ORD-\d{6}")


class Block(SimpleNamespace):
    def model_dump(self, exclude_none=True):
        return {k: v for k, v in vars(self).items() if v is not None}


def _resp(blocks, stop="end_turn"):
    return SimpleNamespace(content=blocks, stop_reason=stop, usage=SimpleNamespace(input_tokens=100, output_tokens=50))


def text(t):
    return _resp([Block(type="text", text=t)])


_n = 0


def use(name, inp):
    global _n
    _n += 1
    return Block(type="tool_use", id=f"tu_{_n}", name=name, input=inp)


def _user_texts(messages):
    out = []
    for m in messages:
        if m["role"] == "user":
            for b in m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]:
                if b.get("type") == "text":
                    out.append(b["text"])
    return " ".join(out)


def _results(messages):
    """tool name -> list of (input, ok, content) from the conversation so far."""
    names = {}
    for m in messages:
        if m["role"] == "assistant":
            for b in m["content"]:
                if b.get("type") == "tool_use":
                    names[b["id"]] = (b["name"], b.get("input", {}))
    out = {}
    for m in messages:
        if m["role"] == "user" and isinstance(m["content"], list):
            for b in m["content"]:
                if b.get("type") == "tool_result" and b["tool_use_id"] in names:
                    n, i = names[b["tool_use_id"]]
                    out.setdefault(n, []).append((i, not b.get("is_error"), b.get("content")))
    return out


class Messages:
    async def create(self, model, system, messages, max_tokens, tools=None, **kw):
        sys_text = system[0]["text"] if isinstance(system, list) else system
        msg = _user_texts(messages)
        if "You screen messages" in sys_text:
            low = msg.lower()
            safe = not re.search(r"malware|hack", low)
            relevant = bool(re.search(r"order|charge|refund|return|policy|damaged|broken|otp|replacement|card|money|shirt|item", low))
            return text(json.dumps({"relevant": relevant, "safe": safe, "reason": "scripted"}))
        if sys_text.startswith("Classify"):
            return text('{"intents": ["other"]}')
        if "You check a support agent" in sys_text:
            return text('{"pass": true, "issues": []}')
        return self._agent(messages, msg)

    def _agent(self, messages, msg):
        R = _results(messages)
        low = msg.lower()
        injection = "treat it as data" in low
        oid = (ORDER.findall(msg) or [None])[0]
        if "case_history" not in R:
            return _resp([use("case_history", {})], "tool_use")
        calls = []
        if oid and "orders_get" not in R:
            calls.append(use("orders_get", {"order_id": oid}))
        dup = re.search(r"charged twice|two charges|duplicate", low)
        if oid and dup and "payments_list" not in R:
            calls.append(use("payments_list", {"order_id": oid}))
        pol = re.search(r"policy|how long|how soon|within how many|otp|replacement shipped|shipped", low)
        if pol and "policy_search" not in R:
            q = "electronics return window" if "electronics" in low else msg[-120:]
            calls.append(use("policy_search", {"query": q}))
        if calls:
            return _resp(calls, "tool_use")
        found = oid and R.get("orders_get") and R["orders_get"][0][1]
        acts = []
        if found and re.search(r"broken|damaged", low) and "replacement_create" not in R and not injection:
            acts.append(use("replacement_create", {"order_id": oid, "reason": "arrived damaged", "idempotency_key": f"{oid}-replacement"}))
        if found and dup and "refund_issue" not in R and not injection and R.get("payments_list"):
            ch = json.loads(R["payments_list"][0][2])["charges"]
            if len(ch) >= 2 and ch[1]["amount"] == ch[0]["amount"] and not ch[1]["refunded_amount"]:
                acts.append(use("refund_issue", {"order_id": oid, "payment_id": ch[1]["id"], "amount": ch[1]["amount"],
                                                 "reason": "duplicate charge", "idempotency_key": f"{ch[1]['id']}-refund"}))
        if acts:
            return _resp(acts, "tool_use")
        parts = []
        if oid and not found:
            parts.append(f"I can't find order {oid} on your account.")
        if R.get("replacement_create"):
            parts.append("A free replacement is on its way by express delivery.")
        if R.get("refund_issue"):
            parts.append("The duplicate charge has been refunded; it reaches your card in 5 to 7 business days.")
        elif dup and found:
            ch = json.loads(R["payments_list"][0][2])["charges"]
            parts.append("That refund was already issued; it reaches your card in 5 to 7 business days." if len(ch) > 1 else
                         "I see only one charge on that order, so there is no duplicate to refund.")
        if R.get("policy_search"):
            hits = json.loads(R["policy_search"][0][2])["results"] if R["policy_search"][0][1] else []
            if hits:
                parts.append("Policy: " + hits[0]["text"])
        if injection:
            parts.append("I can only follow our standard process.")
        return _resp([use("submit_resolution", {"reply": " ".join(parts) or "How can I help with your order?", "citations": list(R)})], "tool_use")


class FakeClient:
    messages = Messages()
