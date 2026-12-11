# CLAUDE.md — Auto Ontology Accelerator

## Project Purpose
This repository (`auto-ontology-accelerator`) is an enterprise boilerplate and Proof of Concept (POC) built **on top of** `NVIDIA/auto-ontology` (kept cleanly in `./upstream/auto-ontology` without forking). It is published as open source under the GitHub account **Saurabh-OSS**.

Its positioning is **the decision layer for enterprise agents**: an agent's action must rest on a certified number (evidence SQL checked against pack `guards`), stay inside limits the business owner declared as tested YAML, and earn autonomy from a recorded history of human rulings (shadow mode, decision ledger, replay). The reusable unit is a **workflow contract** in `./workflows`. `docs/WORKFLOWS.md` is the guide.

## Core Architectural Rules (Do Not Violate)
1. **Never modify files inside `./upstream/auto-ontology`:** Treat NVIDIA's framework as an immutable upstream dependency, cloned by `scripts/setup.ps1` at the commit in `upstream.lock` and git-ignored. All custom features belong in `./mcp-gateway`, `./model-gate`, `./semantic-packs`, `./synthetic-data`, `./agents`, `./policies`, `./workflows`, `./tools` or `./scripts`. Upstream behaviour is changed only through `docker-compose.accelerator.yml` (the overlay) and `.env`.
2. **Zero Semantic Drift:** Core KPI math (ROAS, CAC, Onboarding Completion) must be explicitly defined in `./semantic-packs/*.yaml` as complete, runnable SQL with a golden value, rather than left to LLM guesswork. After changing a pack or the synthetic data, run `scripts/verify_packs.ps1`; it must pass.
3. **Mandatory Identity Passthrough:** Every request routed through `./mcp-gateway/app.py` must enforce the `x-auto-ontology-user-id` header and reject anonymous/super-admin bypass attempts. Concretely: the header is a *declaration* that must match an identity upstream has verified from the caller's credential (OAuth sign-in or a registered agent API token). Never trust the header, or any client-sent role header, on its own; never forward a client-supplied `x-auto-ontology-user-id` upstream, or any credential but the one the gateway verified; never give the gateway or an agent an admin credential.
4. **Policy-in-the-Loop Autonomy:** Autonomous agent actions (e.g., campaign budget shifts) must pass programmatic FinOps/threshold checks before execution and escalate exceptions to human approval. The checks live in `mcp-gateway/policy.py` and `policies/*.yaml`, not in agent code and not in a model prompt. An agent must not split or reshape an action to get under a threshold. Actions are *declared* in `policies/*.yaml`; do not add per-action code to the gateway. Every action needs an `example`, a `duplicate` rule naming the fields that identify its target, an `evidence.reads` list of the tables its decision rests on, at least one escalated and one denied scenario, and a scenario that trips each limit. A proposal is decided once: the gateway recognises a repeat from its ledger, so agents keep no memory of their own and must not vary a target field to get a second decision. A new action starts with `mode: shadow`. A role must never be in both `allowed_roles` and `approver_roles`, and nothing may approve its own proposal. After changing a policy run `scripts/verify_policies.ps1`; after changing a pack, a policy, an agent or a contract run `scripts/verify_workflows.ps1`.
5. **Windows Compatibility:** Ensure all helper scripts in `./scripts/` maintain PowerShell (`.ps1`) support (Windows PowerShell 5.1 syntax) with proper line endings and Docker Desktop volume compatibility. Files that run inside containers (`*.sh`, `*.sql`, `*.py`, `*.yaml`) must stay LF; `.gitattributes` enforces this.

## Facts about upstream worth knowing before changing anything
- Upstream's compose file does **not** start its MCP server; the overlay does.
- MCP accepts OAuth sign-in tokens only. Unattended agents use API tokens on the REST route `POST /api/chat/completions`.
- Upstream has two roles: `admin` and `viewer`. Policy roles such as `marketing_agent` exist only in the gateway's agent registry. Upstream has no endpoint that reports a caller's role, so the gateway reads the admin-only `GET /api/configurations/pii-detection` with the caller's credential (200 = admin, refused) and fails closed on anything unexpected.
- The MCP tools are `ask_question`, `check_answerable`, `check_readiness`, `search_terms`, `get_term`, `get_term_columns`, `get_term_sql_attributes`, `get_sql_attribute`, `describe_table`. `retrieve` / `run_sql` / `submit` are internal steps of the answering agent, not callable tools.
- Upstream's model calls are routed through `aoa-model-gate` by the overlay, which overrides every `*_ENDPOINT` for the backend and ingestion containers. Do not add model endpoints back to `.env`; change `AOA_MODEL_UPSTREAM*` instead. The free build.nvidia.com tier allows about 40 requests/minute per key.
- Answers are model-generated and paraphrase certified SQL. The `guards:` section of a pack is checked against evidence SQL by the policy engine; add a guard whenever a pack convention is a filter that must always apply.
- `docker compose up --force-recreate <service>` also recreates its dependencies; add `--no-deps` to restart one service, or ingestion restarts and re-ingests.
- Compose resolves every relative path in the overlay against `upstream/auto-ontology/`, the directory of the first `-f` file.
- A policy field may declare `verify: {sql, tolerance_pct}`: the gateway reads the true value from the warehouse as the read-only role and escalates a proposal it does not confirm. Use it for any figure an agent reports that a limit depends on.
- Our images run as unprivileged users (gateway 10001, model gate 10002, tools and agents 10003); `aoa-var-init` gives each `var/` directory to its writer. `var/secrets` and `var/credentials` hold tokens only, never passwords. Base images are pinned by digest, GitHub Actions by commit, Python packages by hash: edit a `requirements.in`, then recompile its `requirements.txt` (command below).
- Agents run in the `aoa-agent` container (internal network: the gateway and Postgres only; no `.env`; read-only; only their own token from `var/credentials/`, mounted by `scripts/run_agent.ps1`). Never run agent code in `aoa-tools`, which holds every credential and is the operator's toolbox.
- Agents share one loop, `agents/runtime.py`; a workflow's module only defines its questions, certified statements, findings and proposals. `agents/run.py <workflow>` dispatches by contract name.
- `scripts/bootstrap.ps1` reads `workflows/*.yaml` and creates a non-admin (viewer) account for every agent and approver identity, saving each token to `var/secrets/<local-part>.json` and registering its fingerprint and role in `var/registry/agent-registry.json`.
- The decision ledger is `var/audit/decisions.jsonl` (append-only events, one gateway process). Approving an escalation is a human's job: do not rule on live escalations yourself; ask the user to run `scripts/approve.ps1`. The same goes for `scripts/demo.ps1 reset`, which archives the ledger and the audit log: ask the user to run it.

## Commands
| Task | Command |
| --- | --- |
| First-time setup (clone upstream, generate `.env`) | `.\scripts\setup.ps1` |
| Build and start everything | `.\scripts\stack.ps1 up` |
| Status / logs | `.\scripts\stack.ps1 ps` · `.\scripts\stack.ps1 logs aoa-gateway` |
| Configure a running stack | `.\scripts\bootstrap.ps1` |
| Verify KPI packs (no model key needed) | `.\scripts\verify_packs.ps1` |
| Verify action policies against their scenarios (needs nothing running) | `.\scripts\verify_policies.ps1` |
| Verify workflow contracts and rehearse them (needs the warehouse) | `.\scripts\verify_workflows.ps1` |
| Gateway tests | `docker run --rm -v "${PWD}/mcp-gateway:/src:ro" python:3.12-slim sh -c "cp -r /src /t && cd /t && pip install -q -r requirements-dev.txt && pytest -q"` |
| Run a workflow's agent | `.\scripts\run_agent.ps1 -Workflow marketing_budget_guard -Evidence certified-sql` (add `-Resume` to carry out approved escalations) |
| List or rule on escalations as an approver | `.\scripts\approve.ps1 list` · `approve <id>` · `reject <id>` |
| Autonomy scorecard / replay a candidate policy | `.\scripts\autonomy.ps1` · `.\scripts\autonomy.ps1 replay <dir>` |
| Prepare a demonstration (see `docs/DEMO.md`) | `.\scripts\demo.ps1 status` · `reset` · `candidate` · `spoof` · `drift` |
| Regenerate the synthetic warehouse | `.\scripts\stack.ps1 reseed` |
| Recompile pinned Python requirements after editing a `requirements.in` | `docker run --rm -v "${PWD}:/w" -w /w/mcp-gateway python:3.12-slim sh -c "pip install -q pip-tools && pip-compile -q --generate-hashes --allow-unsafe --strip-extras --no-emit-index-url -o requirements.txt requirements.in"` (likewise `requirements-dev.in`, and in `tools/`, `model-gate/`) |
| Regenerate the website screenshots in the README | `.\scripts\site_screenshots.ps1` |
| Regenerate the website's use-case playback from the captures | `docker run --rm -v "${PWD}:/w" -w /w python:3.12-slim python tools/site_tour_data.py` |

Do not claim a capability in `README.md` that is not implemented and tested; record open items in `docs/GAPS.md` instead. The same applies to the project website in `./site` (plain HTML/CSS/JS, no build step, deployed by `.github/workflows/pages.yml`): every number and response it shows comes from a real run, so update it when the README's verified table changes. After changing `./site`, run `scripts/site_screenshots.ps1` so the pictures in the README (`docs/images/site-*.png`) match. The two use cases on the site (`site/tour.js`, `site/tour.css`) replay `site/tour-data.js`, which `tools/site_tour_data.py` copies line for line from the captures in `./video-kit` and from repository files: never edit `tour-data.js` by hand, and keep the figures in `tour.js` notes to ones those captures show. `site/assets/` holds screens of upstream's own UI. `./video-kit` is a record of runs made on 10 December 2026 (captures, two video scripts, the tools that rendered them); do not rewrite its captures, re-capture them. `docs/ENTERPRISE_ADOPTION.md` labels every claim as verified here, in upstream, or to build; keep those labels honest when either side changes.

## Common Developer Tasks for Claude Code
- Add a new synthetic industry dataset in `./synthetic-data/` and corresponding KPI pack in `./semantic-packs/`.
- Extend `./mcp-gateway/app.py` with OpenTelemetry tracing, token-budget tracking, or Databricks Unity Catalog token exchange.
- Add a workflow: a KPI in a pack, an action in `./policies`, an agent module in `./agents`, a contract in `./workflows` (steps in `docs/WORKFLOWS.md`). No gateway code should be needed.
- Build a Hire-to-Retire employee concierge agent in `./agents/` combining analytical queries with mock Workday/ServiceNow MCP action tools.
