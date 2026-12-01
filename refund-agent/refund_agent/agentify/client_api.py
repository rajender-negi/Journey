"""Stand-in for a client's existing REST API (the system we are asked to make agentic).

It knows nothing about agents or MCP. It enforces its own business rules (ownership, refund limits,
idempotency), like any real backend would, by reusing the same rules as the hand-written servers.

Docs here are deliberately terse, as client API docs usually are: the experiment measures whether a server
generated from an ordinary OpenAPI description works as well as hand-written MCP tools with agent-tuned descriptions.

The caller identity comes from the X-Customer-Id header. It stands in for the subject of a scoped,
short-lived OAuth access token; in a real client environment it would be a bearer token, never a pasted admin key.

    uvicorn refund_agent.agentify.client_api:api --port 8100
"""
from fastapi import FastAPI, HTTPException, Query, Security
from fastapi.security import APIKeyHeader
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from ..mcp_servers import orders as o
from ..mcp_servers import payments as p
from ..mcp_servers import policy as pol

api = FastAPI(title="Store API", version="1.0.0", description="Orders, payments and policies of the store.")
customer = APIKeyHeader(name="X-Customer-Id", scheme_name="customerSession",
                        description="Signed-in customer. Stands in for a scoped OAuth access token.")


def _run(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except ToolError as e:
        raise HTTPException(404, str(e))


class ReplacementIn(BaseModel):
    reason: str
    idempotency_key: str = Field(description="Unique per request. Retries with the same key do nothing.")


class RefundIn(BaseModel):
    payment_id: str
    amount: float = Field(gt=0)
    reason: str
    idempotency_key: str = Field(description="Unique per request. Retries with the same key do nothing.")
    approval_id: int | None = Field(default=None, description="Required above the auto-refund limit.")


@api.get("/orders", operation_id="orders_list", summary="List orders", tags=["orders"])
def list_orders(cid: str = Security(customer)):
    return o.orders_list(cid)


@api.get("/orders/{order_id}", operation_id="orders_get", summary="Get an order", tags=["orders"])
def get_order(order_id: str, cid: str = Security(customer)):
    return _run(o.orders_get, order_id, cid)


@api.get("/cases", operation_id="case_history", summary="List past support cases", tags=["support"])
def cases(cid: str = Security(customer)):
    return o.case_history(cid)


@api.post("/orders/{order_id}/replacements", operation_id="replacement_create", summary="Create a replacement shipment",
          tags=["orders"])
def replacement(order_id: str, body: ReplacementIn, cid: str = Security(customer)):
    return _run(o.replacement_create, order_id, body.reason, body.idempotency_key, cid)


@api.get("/orders/{order_id}/payments", operation_id="payments_list", summary="List payments for an order", tags=["payments"])
def payments(order_id: str, cid: str = Security(customer)):
    return _run(p.payments_list, order_id, cid)


@api.post("/orders/{order_id}/refunds", operation_id="refund_issue", summary="Refund a payment", tags=["payments"])
def refund(order_id: str, body: RefundIn, cid: str = Security(customer)):
    return _run(p.refund_issue, order_id, body.payment_id, body.amount, body.reason, body.idempotency_key, cid, body.approval_id)


@api.get("/policies/search", operation_id="policy_search", summary="Search store policies", tags=["policies"])
def policies(query: str = Query(min_length=2)):
    return pol.policy_search(query)
