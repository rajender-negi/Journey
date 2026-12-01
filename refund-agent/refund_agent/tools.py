"""MCP client hub: starts the three MCP servers over stdio, lists their tools for the model, and calls them.

- The model never sees or sets customer_id: it is removed from every tool schema and injected from the session.
- submit_resolution is the final-output tool (OpenAI: the run ends when the model calls it).
"""
import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from . import config
from .telemetry import tool_span

# Lifecycle stage 4 seam. TOOLS_SOURCE=mcp: three hand-written MCP servers.
# TOOLS_SOURCE=openapi: one server generated from the client API's OpenAPI description (agentify/).
SERVERS = {"mcp": ("mcp_servers.orders", "mcp_servers.payments", "mcp_servers.policy"),
           "openapi": ("agentify.server",)}[config.TOOLS_SOURCE]

FINAL = {
    "name": config.FINAL_TOOL,
    "description": "Finish the case. Call this once, when every part of the customer's message is handled. "
                   "reply: the message to the customer. citations: the tool facts and policy sources each claim rests on.",
    "input_schema": {"type": "object", "required": ["reply", "citations"], "properties": {
        "reply": {"type": "string", "description": "Plain, friendly reply to the customer."},
        "citations": {"type": "array", "items": {"type": "string"},
                      "description": "One entry per claim, e.g. 'payments_list: PAY-100001-2 duplicate of PAY-100001-1' or 'Billing and refunds policy › Refund timing'."},
        "actions": {"type": "array", "items": {"type": "string"}, "description": "Actions taken, e.g. 'refund PAY-100001-2 INR 2499'."}}},
}


class Hub:
    def __init__(self):
        self._task = None
        self._err = None
        self.sessions: dict[str, ClientSession] = {}
        self.owner: dict[str, str] = {}
        self.schemas: list[dict] = []
        self._lock = asyncio.Lock()

    async def start(self):
        """The MCP sessions live in one background task that owns them, so start and stop can be called from any task."""
        if self._task:
            await self._ready.wait()
            return self
        self._ready, self._stop = asyncio.Event(), asyncio.Event()
        self._task = asyncio.get_running_loop().create_task(self._own())
        await self._ready.wait()
        if self._err:
            raise self._err
        return self

    async def _own(self):
        try:
            if config.TOOLS_SOURCE == "openapi":
                from .agentify.host import ensure_client_api
                ensure_client_api()
            async with AsyncExitStack() as stack:
                for name in SERVERS:
                    p = StdioServerParameters(command=sys.executable, args=["-m", f"refund_agent.{name}"], env=dict(os.environ),
                                              cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                    r, w = await stack.enter_async_context(stdio_client(p))
                    s = await stack.enter_async_context(ClientSession(r, w))
                    await s.initialize()
                    self.sessions[name] = s
                    for t in (await s.list_tools()).tools:
                        sch = json.loads(json.dumps(t.input_schema))
                        sch.get("properties", {}).pop("customer_id", None)
                        sch["required"] = [x for x in sch.get("required", []) if x != "customer_id"]
                        sch.pop("title", None)
                        self.owner[t.name] = name
                        self.schemas.append({"name": t.name, "description": t.description or "", "input_schema": sch})
                self.schemas.append(FINAL)
                self._ready.set()
                await self._stop.wait()
        except Exception as e:  # surface start-up errors to the caller
            self._err = e
            self._ready.set()

    async def stop(self):
        if self._task:
            self._stop.set()
            await self._task
            self._task = None

    async def call(self, name: str, args: dict, customer_id: str) -> tuple[bool, str]:
        """Returns (ok, text). Errors come back as text so the model can read them and recover."""
        if name not in self.owner:
            return False, f"Unknown tool {name}."
        args = {**args, "customer_id": customer_id}
        with tool_span(name, args) as span:
            async with self._lock:  # one stdio request at a time per hub keeps the transport simple
                res = await self.sessions[self.owner[name]].call_tool(name, args)
            text = "\n".join(getattr(c, "text", "") for c in res.content)
            span.set_attribute("error.type", "tool_error") if res.is_error else None
            return (not res.is_error), text


_hub: Hub | None = None


async def hub() -> Hub:
    global _hub
    if _hub is None:
        _hub = Hub()
    await _hub.start()
    return _hub


async def close():
    global _hub
    if _hub:
        await _hub.stop()
        _hub = None
