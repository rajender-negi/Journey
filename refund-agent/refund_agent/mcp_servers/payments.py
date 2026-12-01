"""MCP server: payments. One read tool and one high-risk action tool.

refund_issue carries its own safeguards (defence in depth, on top of the graph's approval step):
the order must belong to the customer, the amount cannot exceed the charge, a payment is refunded at most once,
the idempotency key makes retries safe, and above the auto-refund limit an approved approval id is required.
"""
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .. import config, db

server = MCPServer("payments", instructions="Read the charges on an order and refund a duplicate charge.")


def _order(order_id: str, customer_id: str) -> dict:
    o = db.one("SELECT id, customer_id FROM orders WHERE id = %s", order_id.strip().upper())
    if not o or o["customer_id"] != customer_id:
        raise ToolError(f"Order {order_id} was not found for this customer.")
    return o


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def payments_list(order_id: str, customer_id: str) -> dict:
    """List every charge on one order of the signed-in customer, oldest first, with any refund already issued for each charge.
    Two captured charges of the same amount on the same order mean the second one is a duplicate."""
    o = _order(order_id, customer_id)
    rows = db.q("SELECT p.id, p.amount::float AS amount, p.card_last4, p.created_at::text AS created_at, p.status, "
                "r.amount::float AS refunded_amount, r.created_at::text AS refunded_at "
                "FROM payments p LEFT JOIN refunds r ON r.payment_id = p.id WHERE p.order_id = %s ORDER BY p.created_at", o["id"])
    return {"order_id": o["id"], "charges": rows, "currency": config.CURRENCY}


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True))
def refund_issue(order_id: str, payment_id: str, amount: float, reason: str, idempotency_key: str, customer_id: str,
                 approval_id: int | None = None) -> dict:
    """Refund one charge (for example a duplicate charge) to the original card. Money moves: use only after payments_list
    shows the charge is a duplicate. Refunds above the auto-refund limit need a person's approval first; the system asks for it.
    idempotency_key: use '<payment_id>-refund'."""
    o = _order(order_id, customer_id)
    p = db.one("SELECT id, amount::float AS amount FROM payments WHERE id = %s AND order_id = %s", payment_id, o["id"])
    if not p:
        raise ToolError(f"Payment {payment_id} is not on order {o['id']}.")
    if amount <= 0 or amount > p["amount"]:
        raise ToolError(f"Refund amount must be between 0 and the charge, {p['amount']}.")
    if amount > config.AUTO_REFUND_LIMIT:
        a = db.one("SELECT status, action FROM approvals WHERE id = %s AND customer_id = %s", approval_id, customer_id) if approval_id else None
        args = (a or {}).get("action", {}).get("args", {})
        if not a or a["status"] != "approved" or args.get("payment_id") != payment_id or float(args.get("amount", -1)) != float(amount):
            return {"status": "approval_required", "limit": config.AUTO_REFUND_LIMIT}
    prior = db.one("SELECT amount::float AS amount, created_at::text AS created_at FROM refunds WHERE payment_id = %s", payment_id)
    if prior:
        return {"status": "already_refunded", "payment_id": payment_id, **prior}
    with db.conn() as c:
        row = c.execute("INSERT INTO refunds(order_id,payment_id,amount,reason,idempotency_key,approval_id) VALUES (%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT DO NOTHING RETURNING id", (o["id"], payment_id, amount, reason, idempotency_key, approval_id)).fetchone()
    if not row:
        return {"status": "already_refunded", "payment_id": payment_id}
    return {"status": "refunded", "refund_id": row["id"], "payment_id": payment_id, "amount": amount,
            "currency": config.CURRENCY, "arrives": "5 to 7 business days"}


if __name__ == "__main__":
    server.run("stdio")
