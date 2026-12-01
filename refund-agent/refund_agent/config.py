"""All settings come from environment variables (see .env.example). Nothing secret is hard-coded."""
import os


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/refund")

# 1·5 Selecting your models: start with the most capable model, swap smaller ones in where evals still pass
# "anthropic" (default) or "openai_compat" (any OpenAI-compatible endpoint, see openai_compat.py)
MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "anthropic")
MODEL_MAIN = os.getenv("MODEL_MAIN", "claude-opus-5-5")        # agent loop, evaluator
MODEL_SMALL = os.getenv("MODEL_SMALL", "claude-haiku-5-5")     # input screens, routing fallback
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "2048"))

# X3 Stopping conditions
MAX_TURNS = int(os.getenv("MAX_TURNS", "12"))
MAX_TOOL_CALLS = int(os.getenv("MAX_TOOL_CALLS", "20"))
MAX_SECONDS = _f("MAX_SECONDS", 90)
MAX_RUN_TOKENS = int(os.getenv("MAX_RUN_TOKENS", "200000"))
MAX_EVAL_LOOPS = int(os.getenv("MAX_EVAL_LOOPS", "2"))

# 1·14 Human intervention: refunds above this amount pause for a person
AUTO_REFUND_LIMIT = _f("AUTO_REFUND_LIMIT", 5000)
CURRENCY = os.getenv("CURRENCY", "INR")

# 1·10 Retrieval
EMBED_DIM = 1024
VOYAGE_API_KEY = os.getenv("VOYAGE_API_KEY", "")
EMBED_MODEL = os.getenv("EMBED_MODEL", "voyage-3.5")
RERANK_MODEL = os.getenv("RERANK_MODEL", "rerank-2.5")
RETRIEVE_CANDIDATES = int(os.getenv("RETRIEVE_CANDIDATES", "50"))
RERANK_TOP = int(os.getenv("RERANK_TOP", "5"))

# Lifecycle stage 4 (tools): "mcp" hand-written servers, "openapi" generated from agentify/openapi.json
TOOLS_SOURCE = os.getenv("TOOLS_SOURCE", "mcp")

ACTION_TOOLS = {"refund_issue", "replacement_create"}   # change the world: guarded
FINAL_TOOL = "submit_resolution"                         # the final-output tool ends the loop
