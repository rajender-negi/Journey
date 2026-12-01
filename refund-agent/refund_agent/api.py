"""T · Trigger and interface: the chat API, the approval queue for the support lead, and an event trigger (webhook).

    uvicorn refund_agent.api:api --port 8000
"""
import hmac
import json
import os
import pathlib
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from . import db, run, tools

UI = pathlib.Path(__file__).parent / "ui" / "index.html"


@asynccontextmanager
async def lifespan(_):
    await run.app()
    await tools.hub()
    yield
    await tools.close()


api = FastAPI(title="Refund agent", lifespan=lifespan)


def lead_only(x_admin_token: str = Header(default="")):
    """The approval queue belongs to the support lead. Secure by default: with no ADMIN_TOKEN set, it stays closed."""
    token = os.getenv("ADMIN_TOKEN", "")
    if not token:
        raise HTTPException(503, "Set ADMIN_TOKEN to open the approval queue.")
    if not hmac.compare_digest(x_admin_token, token):
        raise HTTPException(401, "Support-lead token required.")


class Chat(BaseModel):
    customer_id: str
    message: str
    thread_id: str | None = None


class Decision(BaseModel):
    approved: bool
    by: str = "Rita (support lead)"
    note: str = ""


class Dispute(BaseModel):
    order_id: str
    reason: str = "The customer's bank reported a duplicate charge."


@api.get("/")
def index():
    return FileResponse(UI)


@api.get("/api/health")
def health():
    return {"ok": True}


@api.get("/api/customers")
def customers():
    return db.q("SELECT c.id, c.name, o.id AS order_id, o.item, o.amount::float AS amount FROM customers c JOIN orders o ON o.customer_id = c.id ORDER BY c.id")


@api.post("/api/chat")
async def chat(body: Chat):
    async def events():
        async for ev, data in run.stream(body.customer_id, body.message, body.thread_id):
            yield {"event": ev, "data": json.dumps(data)}
    return EventSourceResponse(events())


@api.get("/api/approvals", dependencies=[Depends(lead_only)])
def approvals(status: str = "pending"):
    return db.q("SELECT id, thread_id, customer_id, action, evidence, status, decided_by, note, created_at::text AS created_at "
                "FROM approvals WHERE status = %s ORDER BY id", status)


@api.post("/api/approvals/{approval_id}", dependencies=[Depends(lead_only)])
async def decide(approval_id: int, d: Decision):
    a = db.one("SELECT thread_id, status FROM approvals WHERE id = %s", approval_id)
    if not a:
        raise HTTPException(404, "No such approval")
    if a["status"] != "pending":
        raise HTTPException(409, f"Already {a['status']}")
    return await run.resume(a["thread_id"], d.approved, d.by, d.note)


@api.post("/api/webhook/dispute", dependencies=[Depends(lead_only)])
async def dispute(d: Dispute):
    """Event-driven trigger: the payment provider reports a dispute and a run starts by itself."""
    o = db.one("SELECT customer_id FROM orders WHERE id = %s", d.order_id)
    if not o:
        raise HTTPException(404, "Unknown order")
    text = f"[Event from the payment provider] Dispute on order {d.order_id}: {d.reason} Check for a duplicate charge on order {d.order_id} and resolve it."
    return await run.start(o["customer_id"], text, trigger="webhook")
