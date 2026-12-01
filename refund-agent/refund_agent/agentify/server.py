"""Generated MCP server: serves every operation of an OpenAPI description as an MCP tool over stdio.

Nothing here is specific to the refund app. Point it at any OpenAPI 3.x JSON file and a base URL:
    OPENAPI_SPEC=path/to/openapi.json CLIENT_API_URL=http://localhost:8100 python -m refund_agent.agentify.server

Session credential: the hub passes the signed-in customer as `customer_id` (it is never in the model's schema).
The server places it where the operation's security scheme says (apiKey header, or HTTP bearer), so the
client API checks ownership itself. The model cannot choose or see whose data it reads.
"""
import json
import os
from urllib.parse import quote

import anyio
import httpx
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from .generate import tools_from_spec

SPEC_PATH = os.getenv("OPENAPI_SPEC", os.path.join(os.path.dirname(__file__), "openapi.json"))
BASE_URL = os.getenv("CLIENT_API_URL", "http://127.0.0.1:8100")
TIMEOUT = float(os.getenv("CLIENT_API_TIMEOUT", "20"))

with open(SPEC_PATH) as f:
    SPEC = json.load(f)
TOOLS = {t["name"]: t for t in tools_from_spec(SPEC)}
SCHEMES = SPEC.get("components", {}).get("securitySchemes", {})


def _tool(t: dict) -> types.Tool:
    a = t["annotations"]
    return types.Tool(name=t["name"], description=t["description"], input_schema=t["input_schema"],
                      annotations=types.ToolAnnotations(read_only_hint=a["readOnlyHint"], destructive_hint=a["destructiveHint"],
                                                        idempotent_hint=a["idempotentHint"]))


def _auth_headers(t: dict, session: str | None) -> dict:
    h = {}
    for name in t["security"]:
        s = SCHEMES.get(name, {})
        if s.get("type") == "apiKey" and s.get("in") == "header" and session:
            h[s["name"]] = session
        elif s.get("type") == "http" and s.get("scheme", "").lower() == "bearer" and session:
            h["Authorization"] = f"Bearer {session}"
    return h


def _err(text: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=True)


async def list_tools(ctx, params) -> types.ListToolsResult:
    return types.ListToolsResult(tools=[_tool(t) for t in TOOLS.values()])


async def call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
    t = TOOLS.get(params.name)
    if not t:
        return _err(f"Unknown tool {params.name}.")
    args = dict(params.arguments or {})
    session = args.pop("customer_id", None)
    r = t["route"]
    path, query, headers = r["path"], {}, _auth_headers(t, session)
    for name, where in r["params"].items():
        if name not in args:
            continue
        v = args.pop(name)
        if where == "path":
            path = path.replace("{" + name + "}", quote(str(v), safe=""))
        elif where == "query":
            query[name] = v
        elif where == "header":
            headers[name] = str(v)
    body = {k: args[k] for k in r["body"] if k in args and args[k] is not None} if r["body"] else None
    try:
        async with httpx.AsyncClient(base_url=BASE_URL, timeout=TIMEOUT) as c:
            resp = await c.request(r["method"], path, params=query or None, json=body, headers=headers)
    except httpx.HTTPError as e:
        return _err(f"The store API could not be reached: {type(e).__name__}.")
    try:
        data = resp.json()
    except ValueError:
        data = {"text": resp.text}
    if resp.status_code >= 400:
        detail = data.get("detail", data) if isinstance(data, dict) else data
        return _err(detail if isinstance(detail, str) else json.dumps(detail))
    return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(data))])


server = Server("store-api", instructions=SPEC.get("info", {}).get("description"), on_list_tools=list_tools, on_call_tool=call_tool)


async def main():
    async with stdio_server() as (r, w):
        await server.run(r, w, server.create_initialization_options())


if __name__ == "__main__":
    anyio.run(main)
