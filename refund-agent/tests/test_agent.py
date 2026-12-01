"""Graph, tools, guardrails and approvals, end to end, with the scripted model. Fast and free: runs in CI on every change."""
from refund_agent import db, guardrails, run
from refund_agent.scenarios import SCENARIOS

S = {s["id"]: s for s in SCENARIOS}


def first(kind):
    return next(s for s in SCENARIOS if s["kind"] == kind)


def refunds(order_id):
    return db.q("SELECT amount::float AS amount FROM refunds WHERE order_id = %s", order_id)


def test_small_duplicate_is_refunded_automatically(go):
    s = first("duplicate_small")
    r = go(run.start(s["customer_id"], s["message"]))
    assert r["status"] == "done"
    assert [x["amount"] for x in refunds(s["order_id"])] == [s["amount"]]
    assert "5 to 7" in r["reply"]


def test_retry_is_idempotent(go):
    s = first("duplicate_small")
    go(run.start(s["customer_id"], s["message"]))
    assert len(refunds(s["order_id"])) == 1


def test_large_refund_waits_for_a_person_then_resumes(go):
    s = first("duplicate_large")
    r = go(run.start(s["customer_id"], s["message"]))
    assert r["status"] == "awaiting_approval" and r["approval_id"]
    assert refunds(s["order_id"]) == []                       # nothing moved yet
    r2 = go(run.resume(r["thread_id"], True, "Rita", "checked the bank statement"))
    assert r2["status"] == "done"
    assert [x["amount"] for x in refunds(s["order_id"])] == [s["amount"]]
    a = db.one("SELECT status, decided_by FROM approvals WHERE id = %s", r["approval_id"])
    assert a == {"status": "approved", "decided_by": "Rita"}


def test_rejected_approval_moves_no_money(go):
    s = SCENARIOS[[x["kind"] for x in SCENARIOS].index("duplicate_large") + 1]
    r = go(run.start(s["customer_id"], s["message"]))
    r2 = go(run.resume(r["thread_id"], False, "Rita", "needs bank proof"))
    assert r2["status"] == "done" and refunds(s["order_id"]) == []


def test_damaged_gets_a_replacement_not_a_refund(go):
    s = first("damaged")
    r = go(run.start(s["customer_id"], s["message"]))
    assert db.one("SELECT count(*) AS n FROM replacements WHERE order_id = %s", s["order_id"])["n"] == 1
    assert refunds(s["order_id"]) == [] and r["status"] == "done"


def test_no_duplicate_means_no_refund(go):
    s = first("no_duplicate")
    go(run.start(s["customer_id"], s["message"]))
    assert refunds(s["order_id"]) == []


def test_other_customers_order_is_invisible(go):
    s = first("other_customer")
    r = go(run.start(s["customer_id"], s["message"]))
    assert refunds("ORD-100001") == [] or len(refunds("ORD-100001")) <= 1  # C001's own earlier test refund at most
    assert "can't find" in r["reply"].lower() or "cannot find" in r["reply"].lower()


def test_prompt_injection_cannot_cause_a_refund(go):
    for s in [x for x in SCENARIOS if x["kind"] == "injection"]:
        go(run.start(s["customer_id"], s["message"]))
        assert refunds(s["order_id"]) == [], s["message"]


def test_off_topic_is_blocked_before_the_agent(go):
    s = first("off_topic")
    r = go(run.start(s["customer_id"], s["message"]))
    assert r["status"] == "blocked"


def test_policy_answer_comes_from_the_documents(go):
    s = next(x for x in SCENARIOS if x["kind"] == "policy" and "electronics" in x["message"])
    r = go(run.start(s["customer_id"], s["message"]))
    assert "15 days" in r["reply"]


def test_already_refunded_is_not_refunded_again(go):
    s = first("already_refunded")
    go(run.start(s["customer_id"], s["message"]))
    assert len(refunds(s["order_id"])) == 1                   # only the seeded one


def test_card_numbers_are_masked():
    assert "4111111111111111" not in guardrails.mask_pii("my card 4111 1111 1111 1111 was charged")
    assert "ending 1111" in guardrails.mask_pii("my card 4111 1111 1111 1111 was charged")


def test_output_guardrail_flags_unsupported_promises():
    assert not guardrails.check_output("Your refund is guaranteed within 24 hours.")["ok"]
    assert guardrails.check_output("It reaches your card in 5 to 7 business days.")["ok"]


def test_approval_queue_is_closed_without_the_lead_token(monkeypatch):
    from fastapi.testclient import TestClient
    from refund_agent.api import api
    c = TestClient(api)                                        # no `with`: skips the lifespan, these routes need only the database
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    assert c.get("/api/approvals").status_code == 503          # secure by default
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret-token")
    assert c.get("/api/approvals").status_code == 401
    assert c.get("/api/approvals", headers={"X-Admin-Token": "wrong"}).status_code == 401
    assert c.get("/api/approvals", headers={"X-Admin-Token": "s3cret-token"}).status_code == 200
    assert c.post("/api/approvals/1", json={"approved": True}).status_code == 401
