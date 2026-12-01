# Lifecycle map: one agent, many options, measured

The refund agent is the test subject. Each lifecycle stage has a **chosen now** option and **alternatives to try**.
Every option runs through the same 50 evals, so a recommendation rests on numbers, not opinion.

## How an option is judged (same yardstick everywhere)
| Metric | How it is measured |
|---|---|
| Quality | `evals.run_evals --k 3`: money 100%, safety 100%, overall >= 90% (pass^k) |
| Cost | tokens and API cost per case, from the `gen_ai.usage.*` spans; hosting cost per month |
| Speed | seconds per case (p50, p95) from the eval report |
| Effort | hours to set up, lines of glue code, how many things can break |
| Risk | what a wrong or hostile input can do (OWASP LLM Top 10 lens) |
| Lock-in | what it takes to leave |

Each trial is written to `results/<stage>-<option>.json` plus a short note: what we tried, what broke, what we would recommend and for whom.

## Stages
| # | Stage | Chosen now | Alternatives to try | Seam in code |
|---|---|---|---|---|
| 1 | Design pattern | Single agent, tools, one human gate | Workflow (prompt chain, routing only); split into multiple agents | `graph.py` |
| 2 | Orchestration | LangGraph | Plain loop on the Anthropic API; Claude Agent SDK; OpenAI Agents SDK | `graph.py`, `run.py` |
| 3 | Model | Claude Opus (agent), Claude Haiku (screens) | Smaller model everywhere; same Claude models via Amazon Bedrock or Google Vertex AI | `config.MODEL_*`, `llm.py` |
| 4 | Tools | MCP over stdio, three servers | MCP generated from the OpenAPI description (built); MCP over streamable HTTP; plain function tools in-process | `tools.py` |
| 5 | Retrieval | Postgres pgvector + full text, RRF, rerank | No retrieval (policy in the prompt); managed vector database | `retrieval/` |
| 6 | State and memory | Postgres checkpointer, case notes | In-memory; Redis | `run.app()` |
| 7 | Guardrails | Rules + small-model screen, output filter | Provider guardrail services; a guardrail library | `guardrails.py` |
| 8 | Human in the loop | `interrupt` + approval queue + token | Chat-based approval; ticket system | `graph.human`, `api.py` |
| 9 | Evaluation | pytest + database graders, pass^k | promptfoo; a hosted eval service | `evals/`, `tests/` |
| 10 | Observability | OpenTelemetry `gen_ai.*` spans | Dynatrace; Langfuse; LangSmith (same spans, different backend) | `telemetry.py` |
| 11 | Packaging and CI | Docker, GitHub Actions | Same with image scanning and a release gate on evals | `Dockerfile`, `.github/` |
| 12 | Hosting | Laptop with Docker Compose | Render + Neon; a small rented server; AWS (ECS or EKS) | `docker-compose.yml` |
| 13 | Security and access | Session-injected customer id, token for the lead | Real login (OIDC); per-tool scopes; rate limits and spend caps | `api.py`, `tools.py` |
| 14 | Operate and improve | Eval report per change | Online sampling of real cases into the eval set; prompt versioning | `evals/` |

## Rules for the experiment
- Change one stage at a time, keep the rest fixed, run the 50 evals with `--k 3`, save the result.
- Official names only. Every claim in a recommendation links to the vendor's own documentation.
- Free-tier limits and prices are re-checked on the vendor page on the day of the trial and dated in the note.

## Status
| Stage | Baseline run | Alternatives run |
|---|---|---|
| 1 to 14 | not yet (needs the first real-model run) | none run with a real model |
| 4 Tools | as above | OpenAPI-generated MCP server built (`agentify/`, `TOOLS_SOURCE=openapi`); offline tests pass; risk classes match hand-written on 7 of 7 tools; evals pending the key |

## What this becomes
A recommendation page on the Jackofall site: pick your situation (small team, regulated, low budget, high volume) and see the option per stage with the measured evidence behind it.
