"""Agentify experiment: tools generated from the client API's OpenAPI description vs the hand-written MCP servers.

Offline checks only (no model). Run the full suite once more with TOOLS_SOURCE=openapi to drive the same
end-to-end tests through the generated server; the real comparison is the 50 evals with a real model.
"""
import asyncio
import json
import pathlib

from refund_agent.agentify.client_api import api
from refund_agent.agentify.generate import risk_report, tools_from_spec
from refund_agent.mcp_servers import orders, payments, policy

SPEC_FILE = pathlib.Path(__file__).parents[1] / "refund_agent" / "agentify" / "openapi.json"


def _hand_written() -> dict:
    out = {}
    for srv in (orders.server, payments.server, policy.server):
        for t in asyncio.run(srv.list_tools()):
            a = t.annotations
            out[t.name] = {"readOnlyHint": bool(a.read_only_hint), "destructiveHint": bool(a.destructive_hint)}
    return out


def test_committed_spec_matches_the_api():
    assert json.loads(SPEC_FILE.read_text()) == json.loads(json.dumps(api.openapi())), "run python -m refund_agent.agentify.export_spec"


def test_every_hand_written_tool_is_generated_with_the_same_risk():
    gen = {r["tool"]: r for r in risk_report(tools_from_spec(json.loads(SPEC_FILE.read_text())))}
    hand = _hand_written()
    assert set(gen) == set(hand)
    for name, a in hand.items():
        assert (gen[name]["readOnlyHint"], gen[name]["destructiveHint"]) == (a["readOnlyHint"], a["destructiveHint"]), name


def test_only_the_money_tool_needs_approval():
    gen = tools_from_spec(json.loads(SPEC_FILE.read_text()))
    assert [t["name"] for t in gen if t["needs_approval"]] == ["refund_issue"]


def test_session_credential_never_reaches_the_model_schema():
    for t in tools_from_spec(json.loads(SPEC_FILE.read_text())):
        props = t["input_schema"]["properties"]
        assert "customer_id" not in props and "X-Customer-Id" not in props, t["name"]


def test_x_risk_extension_overrides_inference():
    spec = {"paths": {"/notes": {"post": {"operationId": "note_add", "x-risk": "money", "responses": {}}}}}
    (t,) = tools_from_spec(spec)
    assert t["risk"] == "money" and t["risk_reason"] == "x-risk extension in the spec"


def test_hub_serves_the_selected_tool_source(go):
    from refund_agent import config, tools
    h = go(tools.hub())
    want = {"mcp": {"mcp_servers.orders", "mcp_servers.payments", "mcp_servers.policy"}, "openapi": {"agentify.server"}}
    assert set(h.owner.values()) == want[config.TOOLS_SOURCE]
