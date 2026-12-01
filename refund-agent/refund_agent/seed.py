"""Create the schema, load the 50 scenario customers and orders, and index the policy documents.

    python -m refund_agent.seed          # schema + data + policy index
    python -m refund_agent.seed --reset  # drop the action tables' rows first (fresh eval run)
"""
import pathlib
import sys

from . import db
from .scenarios import SCENARIOS

ROOT = pathlib.Path(__file__).resolve().parent.parent


def schema():
    with db.conn() as c:
        c.execute((ROOT / "seed" / "schema.sql").read_text())


def reset():
    with db.conn() as c:
        c.execute("TRUNCATE refunds, replacements, approvals, case_notes, payments, orders, customers RESTART IDENTITY CASCADE")


def data():
    with db.conn(autocommit=False) as c:
        for s in SCENARIOS:
            c.execute("INSERT INTO customers VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                      (s["customer_id"], s["customer_name"], f"{s['customer_id'].lower()}@example.com"))
            c.execute("INSERT INTO orders VALUES (%s,%s,%s,%s,%s,'delivered', now() - interval '1 day') ON CONFLICT DO NOTHING",
                      (s["order_id"], s["customer_id"], s["item"], s["category"], s["amount"]))
            for k in range(s["charges"]):
                pid = f"PAY-{s['order_id'][4:]}-{k + 1}"
                c.execute("INSERT INTO payments VALUES (%s,%s,%s,%s, now() - interval '2 days' + %s * interval '40 seconds') ON CONFLICT DO NOTHING",
                          (pid, s["order_id"], s["amount"], f"{4000 + int(s['order_id'][-2:]) % 9999:04d}", k))
            if s["refunded"]:
                c.execute("INSERT INTO refunds(order_id,payment_id,amount,reason,idempotency_key) VALUES (%s,%s,%s,'duplicate charge',%s) ON CONFLICT DO NOTHING",
                          (s["order_id"], f"PAY-{s['order_id'][4:]}-2", s["amount"], f"seed-{s['order_id']}"))
        c.commit()


def main():
    schema()
    if "--reset" in sys.argv:
        reset()
    data()
    from .retrieval.ingest import ingest
    n = ingest()
    print(f"seeded {len(SCENARIOS)} customers and orders; indexed {n} policy chunks")


if __name__ == "__main__":
    main()
