"""Agentify step: turn an OpenAPI 3.x description into MCP tool definitions with a risk class each.

One operation becomes one tool:
- name        <- operationId
- description <- summary + description
- inputSchema <- path, query and header parameters plus the JSON request body properties, flattened
- annotations <- MCP ToolAnnotations (readOnlyHint, destructiveHint, idempotentHint) from the risk class

Risk classes (north star in HANDOFF.md): read, write (low-risk), money (moves money or destroys data: needs approval).
Inference is a first guess for a person to review, never the final word:
- GET / HEAD                    -> read
- POST / PUT / PATCH            -> write
- DELETE                        -> money (destructive)
- a money field in the body (amount, price, total, value) or a money word in the
  operationId or path (refund, payment, charge, payout, transfer) on a non-read method -> money
- an `x-risk` Specification Extension on the operation overrides the inference

Security schemes are never exposed to the model: the generated server fills them from the session.

    python -m refund_agent.agentify.generate refund_agent/agentify/openapi.json   # prints the risk report
"""
import json
import re
import sys

METHODS = ("get", "head", "post", "put", "patch", "delete")
MONEY_FIELDS = {"amount", "price", "total", "value"}
MONEY_WORDS = re.compile(r"refund|payment|charge|payout|transfer", re.I)
IDEMPOTENCY_FIELDS = {"idempotency_key", "idempotencyKey", "Idempotency-Key"}


def _deref(spec: dict, node):
    """Resolve local $ref pointers (#/components/...) recursively."""
    if isinstance(node, dict):
        if "$ref" in node:
            target = spec
            for part in node["$ref"].lstrip("#/").split("/"):
                target = target[part]
            return _deref(spec, target)
        return {k: _deref(spec, v) for k, v in node.items()}
    if isinstance(node, list):
        return [_deref(spec, v) for v in node]
    return node


def _clean(schema: dict) -> dict:
    """Drop OpenAPI-only keys the model does not need; flatten FastAPI's anyOf [T, null] for optional fields."""
    s = {k: v for k, v in schema.items() if k not in ("title",)}
    any_of = s.get("anyOf")
    if any_of and len(any_of) == 2 and {"type": "null"} in any_of:
        s = {**s, **next(x for x in any_of if x != {"type": "null"})}
        s.pop("anyOf")
    return s


def classify(method: str, path: str, op: dict, body_props: dict) -> tuple[str, str]:
    """Returns (risk class, reason)."""
    if op.get("x-risk") in ("read", "write", "money"):
        return op["x-risk"], "x-risk extension in the spec"
    if method in ("get", "head"):
        return "read", f"{method.upper()} method"
    if method == "delete":
        return "money", "DELETE method (destructive)"
    hits = sorted(MONEY_FIELDS & set(body_props))
    if hits:
        return "money", f"money field in request body: {', '.join(hits)}"
    m = MONEY_WORDS.search(op.get("operationId", "") + " " + path)
    if m:
        return "money", f"money word in operationId or path: {m.group(0)}"
    return "write", f"{method.upper()} method"


def annotations(risk: str, method: str, props: dict) -> dict:
    idem = method in ("get", "head", "put", "delete") or bool(IDEMPOTENCY_FIELDS & set(props))
    return {"readOnlyHint": risk == "read", "destructiveHint": risk == "money", "idempotentHint": idem}


def tools_from_spec(spec: dict) -> list[dict]:
    out = []
    global_sec = spec.get("security", [])
    for path, item in spec.get("paths", {}).items():
        shared = item.get("parameters", [])
        for method in METHODS:
            if method not in item:
                continue
            op = _deref(spec, item[method])
            props, required, route = {}, [], {"method": method.upper(), "path": path, "params": {}, "body": []}
            for prm in _deref(spec, shared) + op.get("parameters", []):
                if prm.get("in") == "cookie":
                    continue
                props[prm["name"]] = {**_clean(prm.get("schema", {})), **({"description": prm["description"]} if prm.get("description") else {})}
                route["params"][prm["name"]] = prm["in"]
                if prm.get("required"):
                    required.append(prm["name"])
            body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
            body_props = {}
            if body:
                body_props = {k: _clean(v) for k, v in body.get("properties", {}).items()}
                props.update(body_props)
                route["body"] = list(body_props)
                required += body.get("required", [])
            risk, reason = classify(method, path, op, body_props)
            desc = " ".join(x for x in (op.get("summary"), op.get("description")) if x) or op.get("operationId", "")
            out.append({
                "name": op["operationId"],
                "description": desc,
                "input_schema": {"type": "object", "properties": props, "required": sorted(set(required))},
                "annotations": annotations(risk, method, props),
                "risk": risk,
                "risk_reason": reason,
                "needs_approval": risk == "money",
                "security": [k for s in op.get("security", global_sec) for k in s],
                "route": route,
            })
    return out


def risk_report(tools: list[dict]) -> list[dict]:
    return [{"tool": t["name"], "route": f"{t['route']['method']} {t['route']['path']}", "risk": t["risk"],
             "reason": t["risk_reason"], "needs_approval": t["needs_approval"], **t["annotations"]} for t in tools]


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        print(json.dumps(risk_report(tools_from_spec(json.load(f))), indent=2))
