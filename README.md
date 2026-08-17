# TalkToYourData

Chat with your NetSuite data (SQL databases later) via a Claude Managed
Agents orchestrator + subagent. See `.claude/plans/i-need-to-implement-fancy-wombat.md`
for the full architecture/plan.

## One-time bootstrap (script — everything else is UI after this)

The Anthropic-side resources (Agent, Environment, Vault, Memory Store) have
to exist before there's a running backend to click buttons in, so this one
step stays a script:

1. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
2. `cp .env.example .env` and set `ANTHROPIC_API_KEY` (needs Managed Agents
   beta access) — leave the `NETSUITE_MCP_*` fields blank, that's done in
   the UI now.
3. `.venv/bin/python scripts/setup_agents.py` — creates the Environment,
   Orchestrator + NetSuite Query Planner agents, Vault, and Memory Store;
   writes the created resource IDs back into `.env`.
4. `.venv/bin/uvicorn backend.app.main:app --reload`, open http://localhost:8000

Everything from here is in the web UI:

- **Chat** — talk to the orchestrator. No chat-message database anywhere —
  conversation history lives entirely in the Managed Agents session.
- **Connections** — paste in NetSuite MCP credentials (from NetSuite's
  Setup → AI Connector Service / MCP Standard Tools SuiteApp → OAuth
  client). This stores the credential in the Vault *and* wires the MCP
  server onto the orchestrator agent in one action — nothing else to
  configure or restart.
- **Profiling & Review** — "Start profiling run" drives a graded Outcome
  that uses the NetSuite MCP tools for real discovery (record structure,
  existing saved searches, sampled data — see `agents_config.py` for the
  full methodology/rubric) and streams progress live. Drafted entries land
  in `semantic_layer/draft/*.yaml`, never used to answer chat questions
  until you **Approve** or **Decline** them in the Review section below —
  a wrong metric/glossary definition silently trusted is worse than none,
  so nothing skips this gate.

## Terminal alternatives (same underlying code, useful for scripting/debugging)

```
.venv/bin/python scripts/test_chat_cli.py "your question"   # chat, one turn
.venv/bin/python scripts/run_profiling.py                    # profiling run
.venv/bin/python scripts/review_draft.py                     # interactive review
```
These call the exact same `backend/app/managed_agents.py` / `semantic_layer/write.py`
functions the UI uses — there's one implementation, not two that can drift.

## Semantic layer

`semantic_layer/*.yaml` (`tables.yaml`, `metrics.yaml`, `glossary.yaml`) is
the structured schema/metric/glossary data the orchestrator looks up via
its `lookup_schema` / `lookup_metric` / `lookup_glossary_term` tools —
this is what "Approve" in the Review tab actually writes to.

## Layout

```
agents_config.py          # shared: system prompts + tool defs + profiling
                           # Outcome description/rubric
backend/app/
  main.py                 # FastAPI app; serves frontend/ as static files
  config.py                # env var loading/validation
  managed_agents.py       # async Managed Agents wrapper — session registry,
                           # custom-tool dispatch, chat + profiling session
                           # creation, drives each session's stream for its
                           # whole lifetime
  routes/chat.py           # POST /sessions, POST /sessions/{id}/messages,
                           # GET /sessions/{id}/stream (SSE — shared by
                           # both chat and profiling sessions)
  routes/connections.py    # GET/POST /connections/netsuite — Vault
                           # credential + wires the agent's mcp_servers
  routes/profiling.py       # POST /profiling/runs
  routes/semantic_layer.py  # GET draft, POST draft/approve|decline
frontend/index.html        # Chat / Connections / Profiling & Review tabs,
                           # no build step
semantic_layer/
  lookup.py                 # lookup_schema/lookup_metric/lookup_glossary_term
                           # (reads live/*.yaml)
  write.py                  # write_semantic_layer_draft (profiling only,
                           # draft/*.yaml) + list_pending/approve/decline
                           # (shared by the CLI script and the API routes)
  tables.yaml, metrics.yaml, glossary.yaml   # live (what chat sessions see)
  draft/                    # profiling output, pending review
scripts/
  setup_agents.py            # one-time resource provisioning (the one
                           # step that has to be a script)
  test_chat_cli.py           # terminal chat client
  run_profiling.py           # terminal profiling trigger
  review_draft.py            # terminal review
```
