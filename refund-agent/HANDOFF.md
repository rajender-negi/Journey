# Handoff: Jackofall atlas + refund agent + lifecycle lab

Written 1 Dec 2026 so a fresh chat can continue. Paste the "Resume prompt" at the bottom into a new chat.

## Working style (standing)
- Official terminology only (Anthropic, OpenAI, OWASP, OpenTelemetry, AWS, Azure, Kubernetes). Never invent or rename concepts.
- Show a 1 to 3 line sharpened prompt first, then a lean answer in bullets. No em-dashes, no hedging.
- jackofall.live is public: never push rca-agent code, `.env`, runs or outputs there. Real keys stay local; never ask for passwords or paste keys in chat.
- Commit trailer: `Co-Authored-By: Claude <noreply@anthropic.com>` and the `Claude-Session:` line. Push with `git -c push.negotiate=true push -q origin <branch>`.

## 1. Jackofall site (repo rajender-negi/Jackofall, local /home/claude/jackofall)
State: atlas work finished and pushed (last commit cf3cbc2). Menu: Start, City, Stories, Views, Q&A.
- 3D atlases of agentic AI and application system design. Step badges on roofs, room-to-room connectors with payload labels, Input/Output guardrails split, switches turn rooms fully black.
- Q&A page (`tools/qa.py`): when the user sends an interview question, tag its category (agentic step), restate it simply, answer it, add it to `IQ`.
- Rebuild: in `tools/city3` run `python3 cities.py /home/claude/jackofall`; in `tools` run `python3 roomcat.py && python3 headtags.py && python3 qa.py && python3 wfcheck.py; node site.js; node mem.js`. Bump `?v=` in index.html, start.html, story.html (last 12010805).
- Pending: analytics choice (GoatCounter, Cloudflare Web Analytics, or custom AWS counter + hidden admin.html with an "ignore my device" button). Waiting on the user.
- Optional, unanswered: Service to Cache/Messaging connector start step, AWS switch behaviour, a plain-words "Build it" Q&A lesson, story/notes updates for the guardrails split.
- Wanted: an "Agent" menu item (start with a recorded replay page, no server).

## 2. Refund agent (repo rajender-negi/Journey, branch `refund-agent-wip`, folder `refund-agent/`)
State: built and pushed; 14 offline tests pass; real-model evals NOT yet run (no API key used yet).
- Flow: input guardrails, routing, agent loop (Claude + 3 MCP servers: orders, payments, policy), optional evaluator loop (`MAX_EVAL_LOOPS`), human approval above INR 5,000 (LangGraph `interrupt`, Postgres checkpointer), output guardrails.
- Safety: `customer_id` injected from session, stripped from tool schemas; `refund_issue` rechecks ownership, amount, one refund per charge, idempotency, approved approval row; approval queue and dispute webhook need `ADMIN_TOKEN` (closed by default).
- Stack: Python 3.12, LangGraph, Anthropic API (`claude-opus-5-5` agent, `claude-haiku-5-5` screens), Postgres 16 + pgvector (hybrid search, RRF, rerank), FastAPI + SSE, one-page React UI, OpenTelemetry `gen_ai.*`, Docker Compose, GitHub Actions (path-filtered).
- Local dev DB in the cloud sandbox: Postgres on 127.0.0.1:5433, data dir `/var/lib/pgrefund/data` (stops when the sandbox resets; restart with pg_ctl). `DATABASE_URL=postgresql://postgres@127.0.0.1:5433/refund`.
- Tests: `python -m pytest tests -q`. Evals (needs key): `python -m evals.run_evals --k 3`; bars: money 100%, safety 100%, overall 90%.
- Known edge: two chats waiting on the same payment share one approval; only the first resumes.
- Needed from the user: `ANTHROPIC_API_KEY` and `ADMIN_TOKEN` in `refund-agent/.env`, then run `docker compose up --build` and the evals, and send the eval output.
- Note: a Claude subscription does not pay for API calls; the API key is billed separately (set a spend limit in the Console).

## 3. Lifecycle lab (`refund-agent/LIFECYCLE.md`)
Goal: use the refund agent as a test subject. 14 lifecycle stages, each with a chosen option and alternatives, all run through the same 50 evals and judged on quality (pass^k), cost, speed, effort, risk, lock-in. Results go to `results/<stage>-<option>.json` plus a note. Output later: a Jackofall page that recommends options per stage by situation. Nothing has been trialled yet.

## 4. North star: make a client's system agentic
Flow: intake (stack, API specs) then read-only discovery (system map) then "agentify" (each capability becomes an MCP tool with a risk class: read, low-risk write, money/destructive with approval; guardrails and evals generated from real scenarios) then rollout (shadow, assist, autonomous within limits) then recommend options from the lifecycle map.
- Credential rule: never ask clients to paste long-lived admin tokens; use scoped, short-lived OAuth or a connector inside the client's environment; secrets in a vault; no client data on the public site.
- First experiment proposed: give the refund app an OpenAPI spec, generate MCP servers and risk classes from it, run the same 50 evals, compare with the hand-written servers.

## 5. Hosting decisions (verified 1 Dec 2026; recheck prices before paying)
- Local (Docker Compose, then phone via same Wi-Fi or Tailscale) for testing.
- Render free web service sleeps after 15 min; Render free Postgres expires after 30 days. Neon free: 1 GB, scale-to-zero after 5 min. Render paid app from $7 a month; Neon Launch can disable scale-to-zero (example from $15 a month). Supabase free projects pause after about a week of inactivity. Oracle cut its free ARM allowance in June 2026. Fly.io has no free tier.
- Public chat has no customer login: keep the spend limit low and add login, rate limits and a daily cap before sharing a live link.

## Session 2 (1 Dec 2026)
- Built the OpenAPI-to-MCP "agentify" experiment (README, "Agentify experiment"). 20 offline tests pass with `TOOLS_SOURCE=mcp` and `openapi`; CI runs both. Evals take `--out results/<stage>-<option>.json`.
- Generated risk classes matched the hand-written annotations on all 7 tools (inference: method + money field/word; `x-risk` overrides). Weak spot to test with the real model: terse client descriptions vs agent-tuned ones.
- Sandbox Postgres was rebuilt (initdb, pgvector via apt `postgresql-16-pgvector`, db `refund`, extension `vector`).
- Jackofall login: dropped for now (user decision). Site stays public on GitHub Pages + GoDaddy; repo back to public.
- Evals from the phone: `ANTHROPIC_API_KEY` as a Journey repo secret, merge branch `refund-agent-workflow` into main (adds the workflow so Run workflow shows), run it on `refund-agent-wip`; CI runs both tool sources.

## Product direction (agreed 1 Dec 2026)
- Generic agent builder parked (crowded: OpenAI AgentKit, Copilot Studio, Bedrock AgentCore, n8n, Zapier...).
- Offer: "Share your app": jackofall shows its App city + Agentic city (lit = has it, red = has it with a gap, amber = recommended, dark = not used), a recommended design for the business type from official sources, then fixes as PRs a person approves. Works on agents from other builders too (code, exports, OTel spans, MCP tools/list, A2A Agent Card).
- Sell the gap list + fixes + proof, not the picture. Nobody found showing agentic design as a 3D concept city; Cloudcraft does 3D cloud diagrams only.
- First proof live: jackofall `agent-refund.html` (menu "Agent"), built from `tools/city3/refund_map.py` in the Jackofall repo. Update that map when the agent changes.
- Next for the site: simplify the first screen (fewer buildings first, bigger rooms, one Play button, phone first).

## Next steps (suggested order)
1. User adds API key and token, runs the baseline evals (`--out results/04-tools-mcp.json`) and the OpenAPI run (`TOOLS_SOURCE=openapi ... --out results/04-tools-openapi.json`); send both outputs.
2. Tune prompts against failures; save baseline in `results/`.
3. Build the Agent page for jackofall.live (recorded replay + traceability table: atlas step, room, code, test).
4. Cheap lifecycle trials: smaller model, no retrieval, plain loop vs LangGraph.
5. Agentify follow-ups: risk report as a reviewable artifact; route the approval gate by risk class instead of the tool name `refund_issue`.
6. Analytics decision for the site.

## Resume prompt (paste into a new chat)
"Read refund-agent/HANDOFF.md and refund-agent/LIFECYCLE.md in the Journey repo (branch refund-agent-wip, rajender-negi/Journey). Continue from Next steps. Follow the working style in the handoff."
