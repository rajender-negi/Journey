"""Runs the stand-in client API in a background thread when no CLIENT_API_URL is given (tests, evals, local runs).

In a real engagement the client API already runs in the client's environment and CLIENT_API_URL points at it.
"""
import os
import socket
import threading
import time

_started = False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ensure_client_api() -> str:
    global _started
    if os.getenv("CLIENT_API_URL"):
        return os.environ["CLIENT_API_URL"]
    import uvicorn

    from .client_api import api
    port = _free_port()
    srv = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    os.environ["CLIENT_API_URL"] = f"http://127.0.0.1:{port}"   # inherited by the generated MCP server process
    _started = True
    return os.environ["CLIENT_API_URL"]
