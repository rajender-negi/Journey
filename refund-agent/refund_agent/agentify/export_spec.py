"""Write the stand-in client API's OpenAPI description to openapi.json (what a client would hand over).

    python -m refund_agent.agentify.export_spec
"""
import json
import os

from .client_api import api

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "openapi.json")
    with open(out, "w") as f:
        json.dump(api.openapi(), f, indent=2)
    print(out)
