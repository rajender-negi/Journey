"""MCP server: orders (Environment the agent reads, and one low-risk action).

Every tool takes customer_id. The agent graph injects it from the signed-in session, never from the model,
so the agent can only see and change this customer's orders (least privilege; no confused deputy).
"""
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .. import db

server = MCPServer("orders", instructions="Read a customer's orders and arrange replacements for damaged items.")


def _own(order_id: str, customer_id: str) -> dict:
    o = db.one("SELECT id, item, category, amount::float AS amount, status, delivered_at::text AS delivered_at, customer_id "
               "FROM orders WHERE id = %s", order_id.strip().upper())
    if not o or o["customer_id"] != customer_id:
        raise ToolError(f"Order {order_id} was not found for this customer.")
    return o


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def orders_get(order_id: str, customer_id: str) -> dict:
    """Get one order of the signed-in customer: item, category (electronics, home, clothing), amount, status and delivery date.
    Use it first whenever the customer names an order id like ORD-100001."""
    o = _own(order_id, customer_id)
    o["replacements"] = db.q("SELECT reason, created_at::text AS created_at FROM replacements WHERE order_id = %s", o["id"])
    o.pop("customer_id")
    return o


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def orders_list(customer_id: str) -> dict:
    """List the signed-in customer's orders, newest first. Use it when the customer does not give an order id."""
    return {"orders": db.q("SELECT id, item, amount::float AS amount, status FROM orders WHERE customer_id = %s ORDER BY id DESC LIMIT 20", customer_id)}


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def case_history(customer_id: str) -> dict:
    """Summaries of this customer's earlier resolved cases (long-term memory). Read it once at the start of a case."""
    return {"cases": db.q("SELECT summary, created_at::text AS created_at FROM case_notes WHERE customer_id = %s ORDER BY id DESC LIMIT 5", customer_id)}


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True))
def replacement_create(order_id: str, reason: str, idempotency_key: str, customer_id: str) -> dict:
    """Ship a free replacement for an item that arrived damaged (policy: report within 48 hours; replacement ships express, no charge).
    Use only when the customer says the item arrived damaged or broken. idempotency_key: use '<order_id>-replacement'."""
    o = _own(order_id, customer_id)
    with db.conn() as c:
        row = c.execute("INSERT INTO replacements(order_id, reason, idempotency_key) VALUES (%s,%s,%s) "
                        "ON CONFLICT (idempotency_key) DO NOTHING RETURNING id", (o["id"], reason, idempotency_key)).fetchone()
    if not row:
        return {"status": "already_created", "order_id": o["id"]}
    return {"status": "created", "replacement_id": row["id"], "order_id": o["id"], "shipping": "express, no charge"}


if __name__ == "__main__":
    server.run("stdio")
