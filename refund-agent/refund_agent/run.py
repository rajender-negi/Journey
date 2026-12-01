"""Start, resume and inspect runs. Used by the API, the evals and the command line.

    python -m refund_agent.run C001 "I was charged twice for order ORD-100001"
"""
import asyncio
import sys

from langgraph.types import Command

from . import config, db, graph
from .telemetry import agent_span

_app = None
_pool = None


async def app(memory: bool = False):
    """The compiled graph with a Postgres checkpointer (or in-memory for tests)."""
    global _app, _pool
    if _app is None:
        if memory:
            from langgraph.checkpoint.memory import InMemorySaver
            cp = InMemorySaver()
        else:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from psycopg_pool import AsyncConnectionPool
            _pool = AsyncConnectionPool(config.DATABASE_URL, max_size=10, open=False, kwargs={"autocommit": True, "prepare_threshold": 0})
            await _pool.open()
            cp = AsyncPostgresSaver(_pool)
            await cp.setup()
        _app = graph.build(cp)
    return _app


def reset_app():
    global _app
    _app = None


def _out(thread_id: str, st: dict, interrupted) -> dict:
    v = st.values if hasattr(st, "values") else st
    return dict(thread_id=thread_id, status="awaiting_approval" if interrupted else v.get("status"), reply=v.get("reply", ""),
                actions=v.get("actions", []), flags=v.get("flags", []), intents=v.get("intents", []),
                approval_id=(v.get("pending") or {}).get("approval_id"), eval_issues=v.get("eval_issues", []))


async def _finish(a, cfg, thread_id):
    st = await a.aget_state(cfg)
    interrupted = bool(st.next) and "human" in st.next
    return _out(thread_id, st, interrupted)


async def start(customer_id: str, text: str, thread_id: str | None = None, trigger: str = "chat") -> dict:
    a = await app()
    thread_id = thread_id or graph.new_thread()
    cfg = {"configurable": {"thread_id": thread_id}}
    email = (db.one("SELECT email FROM customers WHERE id = %s", customer_id) or {}).get("email", "")
    with agent_span(thread_id):
        await a.ainvoke({"customer_id": customer_id, "customer_email": email, "user_text": text, "trigger": trigger,
                         "thread_id": thread_id, "flags": [], "evidence": [], "actions": []}, cfg)
    return await _finish(a, cfg, thread_id)


async def resume(thread_id: str, approved: bool, by: str, note: str = "") -> dict:
    a = await app()
    cfg = {"configurable": {"thread_id": thread_id}}
    with agent_span(thread_id):
        await a.ainvoke(Command(resume={"approved": approved, "by": by, "note": note}), cfg)
    return await _finish(a, cfg, thread_id)


async def stream(customer_id: str, text: str, thread_id: str | None = None):
    """Yield (event, data) as each step finishes, for the chat UI."""
    a = await app()
    thread_id = thread_id or graph.new_thread()
    cfg = {"configurable": {"thread_id": thread_id}}
    email = (db.one("SELECT email FROM customers WHERE id = %s", customer_id) or {}).get("email", "")
    yield "thread", {"thread_id": thread_id}
    with agent_span(thread_id):
        async for upd in a.astream({"customer_id": customer_id, "customer_email": email, "user_text": text, "trigger": "chat",
                                    "thread_id": thread_id, "flags": [], "evidence": [], "actions": []}, cfg, stream_mode="updates"):
            for node, val in upd.items():
                if node == "__interrupt__":
                    continue
                yield "step", {"node": node, "summary": _summ(node, val or {})}
    yield "result", await _finish(a, cfg, thread_id)


def _summ(node: str, v: dict) -> str:
    if node == "input_guardrails":
        return "blocked: " + v.get("reply", "") if v.get("status") == "blocked" else "passed" + (f" ({', '.join(v.get('flags', []))})" if v.get("flags") else "")
    if node == "router":
        return "contains: " + ", ".join(v.get("intents", []))
    if node == "agent":
        if v.get("pending"):
            return "a refund above the limit needs approval"
        last = (v.get("messages") or [{}])[-1]
        names = [b.get("name") for b in last.get("content", []) if isinstance(b, dict) and b.get("type") == "tool_use"] if last.get("role") == "assistant" else []
        uses = [b for m in (v.get("messages") or [])[-2:] for b in (m.get("content") or []) if isinstance(b, dict) and b.get("type") == "tool_use"]
        return "called " + ", ".join(sorted({b["name"] for b in uses})) if uses else ("drafted the reply" if v.get("draft") else "thinking")
    if node == "evaluator":
        return "checked: pass" if v.get("status") == "checked" and not v.get("eval_issues") else ("sent back: " + "; ".join(v.get("eval_issues", [])))
    if node == "human":
        return "decision received"
    if node == "output_guardrails":
        return "reply checked"
    return ""


if __name__ == "__main__":
    print(asyncio.run(start(sys.argv[1], sys.argv[2])))
