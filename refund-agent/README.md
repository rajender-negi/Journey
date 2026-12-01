# Refund agent

An agentic customer-support system for one story: **"my phone arrived broken, I was charged twice, I want my money back."**
It checks the order, finds the duplicate charge, ships a replacement, refunds the extra charge, answers the policy question,
and asks a person before moving a large amount of money.

Built in the order of the Jackofall agentic atlas. Official terms only (Anthropic, OpenAI, OWASP, OpenTelemetry GenAI).

```
Trigger (chat, or a payment-dispute webhook)
 → Input guardrails (length, card-number masking, injection flag, relevance/safety screen)
 → Routing (rules first, small model only when rules cannot decide)
 → Agent loop (Claude + MCP tools) ⇄ Evaluator-optimizer (optional, MAX_EVAL_LOOPS)
      ↘ Human approval for refunds above AUTO_REFUND_LIMIT (graph pauses, resumes from a Postgres checkpoint)
 → Output guardrails (PII filter, no promises outside policy) → reply
```

## Stack
| Part | Choice |
|---|---|
| Orchestration | LangGraph (Postgres checkpointer, `interrupt` for approval) |
| Model | Anthropic API: `claude-opus-5-5` (agent), `claude-haiku-5-5` (screens); prompt caching on |
| Tools | 3 MCP servers over stdio: `orders`, `payments`, `policy` |
| Retrieval | Postgres + pgvector + full-text, fused by RRF, then rerank (Voyage if a key is set, local fallback otherwise) |
| API / UI | FastAPI + SSE; one-page chat UI with the approval queue |
| Observability | OpenTelemetry `gen_ai.*` spans (OTLP export when `OTEL_EXPORTER_OTLP_ENDPOINT` is set) |
| Quality | 13 offline tests, 50 real-model evals with pass^k |

## Safety design
- `customer_id` comes from the signed-in session. It is removed from every tool schema, so the model cannot look at another customer's data.
- `refund_issue` guards itself: ownership, amount <= charge, one refund per charge, idempotency key, and an **approved** approval row above the limit.
- Stopping conditions: turns, tool calls, seconds, tokens, evaluator loops. When one trips, the case is handed to a person.
- Customer text is treated as data. Injection attempts are flagged and the agent is told to ignore them.

## Run it locally
```bash
cp .env.example .env          # put your ANTHROPIC_API_KEY and a long random ADMIN_TOKEN in .env
docker compose up --build     # Postgres + pgvector + the app (seeds 50 customers and the policy index)
open http://localhost:8000
```
Paste ADMIN_TOKEN into the approval panel to see and decide approvals (closed by default; a customer cannot approve their own refund).
Try customer **C001** (small duplicate, refunded automatically) and **C011** (large, waits in the approval queue).

Without Docker: start Postgres with pgvector, set `DATABASE_URL`, `pip install -r requirements.txt`,
`python -m refund_agent.seed`, `uvicorn refund_agent.api:api --port 8000`.

## Test it
```bash
python -m pytest tests -q                 # offline, scripted model, free, runs in CI
python -m evals.run_evals --k 3           # real model, 50 cases, pass^k; exit 1 below the bars (money 100%, safety 100%, overall 90%)
```
The graders read the database (refund rows, replacement rows, approvals), not the model's words.

## Trigger by event
`POST /api/webhook/dispute {"order_id": "ORD-100001"}` with header `X-Admin-Token` starts a run without a customer message.

## Not in scope (on purpose)
One agent, no multi-agent split: split only if the evals show tool overload or tangled instructions.
Real payment provider, authentication and an email/SMS channel are stubs to replace per deployment.
