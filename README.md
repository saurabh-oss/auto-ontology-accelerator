# Auto Ontology Accelerator

A governed starting point for building AI agents on top of [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology).

Auto Ontology builds a semantic layer over your databases and answers questions through it. This repository wraps it, unmodified, with the things a team has to add before letting agents near enterprise data: a realistic dataset to practise on, KPI definitions that are tested rather than trusted, a gateway that controls who may ask what and how much, and a policy check between an agent's recommendation and an action.

**[Project website](https://saurabh-oss.github.io/auto-ontology-accelerator/)** — interactive walkthrough of the traps, the gateway's checks and the policy tiers.

[![The project website: "Let agents ask your data. Not guess at it." with a live view of a request passing the gateway's five checks](docs/images/site-hero.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/)

## New here? The idea in one minute

- **An ontology** is the agreed map between business words and data: what "revenue" or "customer" means, where it lives, and how it is calculated. Without one, the same question has several honest answers. In this project's sample data, "how many customers do we have?" is 2,500, 1,604, 1,282 or 856, depending on the definition.
- **NVIDIA Auto Ontology** drafts that map automatically from your databases, lets experts certify it, and serves it to AI agents so they answer from agreed definitions instead of guessing.
- **This project** adds what the map does not: tested KPI definitions, a gateway that checks who is asking and how much, and a policy gate between an agent's answer and an action. Auto Ontology gives an agent a map; this adds the rules of the road.

[`docs/CONCEPTS.md`](docs/CONCEPTS.md) explains all three from scratch, with real-life examples.

**Thinking of using it on your own platform?** [`docs/ENTERPRISE_ADOPTION.md`](docs/ENTERPRISE_ADOPTION.md) is a phased plan for Databricks with Unity Catalog, Snowflake, BigQuery and others. It covers how this works alongside the platform's own semantic layer (it does not replace it), and it marks what has been tested, what upstream supports, and what you would still have to build.

> **Status: proof of concept.** It runs on one machine with Docker. It is not production software. See [what has been verified](#what-has-been-verified) and [`docs/GAPS.md`](docs/GAPS.md).
>
> Independent community project; not affiliated with or endorsed by NVIDIA.

## What it adds

| | Upstream Auto Ontology gives you | This repository adds |
| --- | --- | --- |
| **Data to learn on** | A sample sales database | A generated marketing and employee-experience warehouse (about 24,000 rows) with the traps real warehouses have: join fan-out, double-counted revenue, forecast mixed with actuals, PII, derived statuses |
| **KPI definitions** | SQL attributes you certify in the UI | Version-controlled KPI packs: each metric is complete SQL with a golden value, plus the wrong-but-plausible queries it must not be confused with. A verifier fails on drift, with no model involved |
| **Identity** | Sign-in and two roles (admin, viewer) | A gateway that only passes requests whose declared identity matches a verified one, and never lets an admin account be used for agent traffic |
| **Cost control** | None per caller | Per-identity budgets on tool calls and on questions |
| **Model quota** | Parallel model calls that exhaust a free-tier key within seconds | A pacing proxy that keeps all model traffic under the provider's per-minute quota and absorbs `429` refusals by waiting |
| **Exposure** | Backend ports published without authentication; fixed host ports | Backend ports closed, everything on loopback, free ports picked automatically, read-only source access |
| **Actions** | Read-only by design | A deterministic policy engine that decides auto-execute, escalate or deny for an agent's proposed action |
| **Evidence** | SQL returned with each answer | An audit line for every gateway decision, and a check that the SQL behind an action applies the certified rules (an action built on drifted SQL is escalated) |
| **Setup** | Manual `.env`, separate sample-data repo | Three commands on Windows |

## How it fits together

```mermaid
flowchart LR
  person["Person in an MCP client"] -- "MCP + sign-in" --> gw
  agent["Unattended agent"] -- "REST + API token" --> gw
  gw["Guardrail gateway<br/>identity · budget · redaction · policy · audit"]
  gw --> ao["NVIDIA Auto Ontology<br/>(unmodified, pinned)"]
  ao -- "SELECT only" --> dw[("Synthetic warehouse<br/>mktg_gold · hr_gold")]
  ao --> models["Model endpoints"]
  packs[("KPI packs")] -. "certified SQL" .-> ao
  policies[("Policy files")] -. "thresholds" .-> gw
```

Full detail, including the trust model and request flows: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## A look at the website

The [project website](https://saurabh-oss.github.io/auto-ontology-accelerator/) explains the same ideas interactively. Every number and response on it comes from a real run of this repository. Click a picture to open that part of the site.

| | |
| :---: | :---: |
| [![A real table shown with its cryptic column names replaced by the names and meanings Auto Ontology generated](docs/images/site-start-here.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#basics) | [![Four real-life cases where one word has several correct numbers, including four counts of "customers" from this project's data](docs/images/site-same-word.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#basics) |
| **What an ontology is.** One real table, before and after | **Why it matters.** The same word, different numbers |
| [![Side by side: the query a model writes returns 13.55, the certified definition returns 3.54](docs/images/site-traps.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#problem) | [![Three levels compared: a model alone, with Auto Ontology, and with this project](docs/images/site-levels.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#basics) |
| **The problem.** A plausible query, the wrong number | **What this project adds**, level by level |
| [![Architecture diagram: people and agents reach Auto Ontology only through the guardrail gateway](docs/images/site-architecture.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#architecture) | [![The gateway refusing a request whose declared identity does not match its credential](docs/images/site-gateway.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#gateway) |
| **Architecture.** One door in, read-only all the way down | **The gateway.** A spoofed identity is refused |

[![The policy simulator: a proposed budget shift of $4,357 is within every autonomous bound and is auto-executed](docs/images/site-policy.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#policy)

**Policy in the loop.** The agent proposes; thresholds in a file decide.

The pictures are generated from `site/` by `.\scripts\site_screenshots.ps1`.

## Quickstart (Windows 10/11)

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) (WSL 2 backend), Git for Windows, and a free API key from [build.nvidia.com](https://build.nvidia.com) (starts with `nvapi-`). No GPU and no local Python are required.

```powershell
git clone https://github.com/Saurabh-OSS/auto-ontology-accelerator.git
cd auto-ontology-accelerator

# 1. Clone upstream at the pinned commit, generate secrets, pick free ports
.\scripts\setup.ps1

# 2. Paste your key into .env:  DEFAULT_MODELS_API_KEY=nvapi-...
notepad .env

# 3. Build and start everything (first build takes 15-40 minutes; it compiles upstream)
.\scripts\stack.ps1 up

# 4. Connect the warehouse, create the agent account, switch on compilation
.\scripts\bootstrap.ps1
```

`stack.ps1 up` prints the two URLs to use. If ports 3000 and 8080 were free they are:

- **Web UI** `http://localhost:3000` — sign in with `AUTO_ONTOLOGY_ADMIN_EMAIL` and `AUTO_ONTOLOGY_ADMIN_PASSWORD` from `.env`
- **Gateway** `http://localhost:8080` — agents and MCP clients connect here

Semantic compilation starts after step 4. On a free key it takes about 15 minutes, because the model gate paces every model call to stay inside the free quota. When **Settings → Semantic Compilation** in the UI reports it is ready, run `.\scripts\bootstrap.ps1` once more to register the certified KPIs. Re-running it at any time is safe.

If PowerShell refuses to run the scripts, start it with `powershell -ExecutionPolicy Bypass` or run `Set-ExecutionPolicy -Scope Process Bypass` first.

## Try it

### 1. Prove the KPI definitions (no model key needed)

```powershell
.\scripts\verify_packs.ps1
```

Every certified metric is run against the warehouse and compared with its golden value, and every documented trap is run to show it gives a different answer:

```text
  ok    True ROAS
  ok    trap: joins daily spend to conversions row by row  ->  {true_roas: 13.552}  (certified: {true_roas: 3.5386})
  ok    Attributed Revenue
  ok    trap: sums both attribution models and forecast pipeline  ->  {attributed_revenue_usd: 57567359.2}  (certified: {attributed_revenue_usd: 20238252.1})
```

### 2. Watch the policy tiers (no model key needed)

```powershell
.\scripts\run_agent.ps1 -Evidence certified-sql
```

The agent finds the two incidents seeded in the data and proposes a budget move for each. The gateway, not the agent, decides:

```text
[Tier 1] diagnosing
  finding: CMP-1005 ROAS collapsed  4.05 -> 0.12
  finding: CMP-1016 is over its budget cap (117.4% used)

[Tier 2] 2 proposal(s) submitted to the gateway policy engine

  campaign_budget_shift: $4,357.08  CMP-1005 -> CMP-1039
    decision:  AUTO_EXECUTE
      - Within every autonomous bound.
    -> executed (simulated ad-platform call; see var/agent/executed_actions.jsonl)

  campaign_budget_shift: $29,117.01  CMP-1007 -> CMP-1016
    decision:  ESCALATE
      - Shift $29,117.01 exceeds the autonomous cap of $5,000.00.
      - Shift is 24.3% of the source budget; the autonomous limit is 10%.
      - Would bring today's autonomous total to $33,474.09; the daily limit is $15,000.00.
    -> [Tier 3] queued for marketing-ops-approvers (var/agent/pending_approvals.jsonl)
```

In this mode the agent reads its evidence by running the certified pack SQL with the warehouse's read-only role, so it works before the ontology exists. Identity, policy and audit still go through the gateway.

Change a threshold in [`policies/marketing_actions.yaml`](policies/marketing_actions.yaml) and run it again; the gateway reloads the file and the decision changes.

### 3. Ask questions (needs the model key and a compiled ontology)

In the web UI's **Chat**, try:

- *Which campaigns have the highest ROAS, and which are over their budget cap?*
- *Did any campaign increase spend recently while its return collapsed?*
- *What is the onboarding completion rate, and which system has the most overdue tasks?*

Each answer shows its SQL. Compare it with the certified SQL in [`semantic-packs/`](semantic-packs/).

Then run the agent against the ontology instead of the pack: `.\scripts\run_agent.ps1`

### 4. Probe the guardrails

```powershell
$gw = "http://localhost:8080"   # your gateway URL

# Anonymous: refused with an OAuth challenge
curl.exe -s -i -X POST "$gw/mcp" -H "content-type: application/json" -d "{}" | Select-Object -First 8

# The agent's own token, but claiming to be someone else: refused as an identity mismatch
$token = (Get-Content var\secrets\agent.json | ConvertFrom-Json).token
curl.exe -s "$gw/usage" -H "x-api-key: $token" -H "x-auto-ontology-user-id: cfo@example.com"

# Honest declaration: allowed, and shows the remaining budget
curl.exe -s "$gw/usage" -H "x-api-key: $token" -H "x-auto-ontology-user-id: marketing.agent@example.com"

# Every decision is on record
Get-Content var\audit\audit.jsonl -Tail 5
```

### 5. Connect an MCP client

Point the client at the **gateway**, not at upstream's MCP port (which is not published), and declare who you are. You are then sent to Auto Ontology's login page; sign in as a non-admin user (create one under **Settings → Users**), because the gateway refuses the admin account.

Claude Code:

```powershell
claude mcp add --transport http auto-ontology http://localhost:8080/mcp --header "x-auto-ontology-user-id: you@example.com"
```

Cursor (`~/.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "auto-ontology": {
      "url": "http://localhost:8080/mcp",
      "headers": { "x-auto-ontology-user-id": "you@example.com" }
    }
  }
}
```

The header must be the e-mail address you sign in with.

To check the same path without a desktop client, `python tools/mcp_smoke.py` (needs `pip install httpx` on the host) performs the sign-in an MCP client would and calls a tool through the gateway.

## The synthetic warehouse

A fictional B2B software company, "Meridian Software". Everything is generated and deterministic: every load produces the same numbers, with dates sliding so the data always ends yesterday.

| Table | Rows | Grain |
| --- | ---: | --- |
| `mktg_gold.dim_cmpgn_mstr` | 48 | campaign (4 product lines × 4 channels × 3 regions) |
| `mktg_gold.dim_acct_mstr` | 2,500 | customer account |
| `mktg_gold.fct_ad_spnd_dly` | 8,460 | campaign × day, 180 days |
| `mktg_gold.fct_crm_conv` | 7,697 | deal × attribution model × credited campaign |
| `hr_gold.dim_emp_mstr` | 640 | employee, with manager hierarchy |
| `hr_gold.fct_onb_task` | 513 | new hire × onboarding task, across four source systems |
| `hr_gold.fct_lms_enrl` | 3,195 | employee × course |
| `hr_gold.fct_pto_bal` | 1,180 | employee × leave type |

Two incidents are planted for the diagnostic agent: campaign `CMP-1005` nearly doubles its daily spend over the last 14 days while its return on ad spend falls from 4.05 to 0.12, and `CMP-1016` is 17% over its budget cap.

Column names are deliberately cryptic and undocumented. Auto Ontology reaches the warehouse with a `SELECT`-only role.

## What has been verified

Checked on Windows 11 with Docker Desktop and a free build.nvidia.com key, against the upstream commit in [`upstream.lock`](upstream.lock).

| Capability | Status | How |
| --- | --- | --- |
| Setup on a machine where ports 3000, 5432 and 8080 are taken | Verified | `setup.ps1` moved all three and generated every secret |
| Whole stack builds and starts from nothing | Verified | `stack.ps1 destroy`, then `up`: every service healthy, both migrations pass |
| Warehouse generation is deterministic; source role is read-only | Verified | identical results on Postgres 16 and 17 and after regeneration; a `DELETE` as the reader role is refused |
| Certified KPIs match their golden values; traps give different answers | Verified | `verify_packs.ps1`: 12 metrics and 5 traps |
| Gateway guardrails and evidence guards | Verified | 37 tests against a fake upstream, plus live probes: anonymous, missing header, spoofed identity, unregistered token, write route, drifted evidence |
| Model gate on a free key | Verified | 7 tests; live: about 200 model calls during ingest and compilation, every rate-limit refusal absorbed, none returned to upstream |
| Catalog ingest, embeddings, PII classification | Verified | 8 tables, 64 columns, 72 embeddings; 63 of 64 columns classified, all five truly personal columns tagged (see [GAPS](docs/GAPS.md) for false positives) |
| Semantic compilation | Verified | about 13 minutes on the free tier: 8 terms, 7 inferred joins, 57 column descriptions |
| KPI packs registered in the ontology | Verified | 12 of 12 attached to the term for their table, all passing upstream's SQL validation; conventions published as a custom prompt |
| Question answering through the gateway | Verified | agent in `ontology` mode, as its non-admin identity: both planted incidents found, numbers identical to the certified SQL, one `AUTO_EXECUTE` and one `ESCALATE` |
| MCP through the gateway with OAuth sign-in | Verified with a scripted client | [`tools/mcp_smoke.py`](tools/mcp_smoke.py): discovery, registration, PKCE, `tools/list`, `check_readiness` reports ready. Desktop clients not yet tried |

Answers are produced by a model and are not deterministic. Before the conventions prompt existed, one run dropped the closed-won filter and overstated ROAS; another measured a different time window. The evidence guards exist because of the first; the second is an open item in [`docs/GAPS.md`](docs/GAPS.md).

## Repository layout

```text
auto-ontology-accelerator/
├── docker-compose.accelerator.yml   overlay applied on top of upstream's compose file
├── upstream.lock                    upstream commit this was built and tested against
├── .env.example                     every setting, documented
├── scripts/                         setup, stack, bootstrap, verify_packs, run_agent, site_screenshots (PowerShell)
├── synthetic-data/                  warehouse generator (SQL) and the seed job
├── semantic-packs/                  certified KPI definitions with goldens and traps
├── policies/                        thresholds for autonomous actions
├── mcp-gateway/                     guardrail gateway (FastAPI) and its tests
├── model-gate/                      pacing proxy between upstream and the model provider, and its tests
├── agents/                          tiered-autonomy marketing diagnostic agent
├── tools/                           pack verifier, bootstrap, tools image
├── docs/                            CONCEPTS.md, ARCHITECTURE.md, ENTERPRISE_ADOPTION.md, GAPS.md, images/
├── site/                            project website (static; deployed to GitHub Pages)
└── upstream/                        NVIDIA/auto-ontology, cloned by setup (git-ignored)
```

## Everyday commands

| | |
| --- | --- |
| Start / stop | `.\scripts\stack.ps1 up` · `.\scripts\stack.ps1 down` |
| Status and logs | `.\scripts\stack.ps1 ps` · `.\scripts\stack.ps1 logs aoa-gateway` |
| Show URLs | `.\scripts\stack.ps1 urls` |
| Model-call statistics (requests, 429s absorbed, time spent waiting) | `.\scripts\stack.ps1 models` |
| Regenerate the warehouse | `.\scripts\stack.ps1 reseed` |
| pgAdmin as well | `.\scripts\stack.ps1 up -Tools` |
| Delete everything, including data | `.\scripts\stack.ps1 destroy` |
| Regenerate the README's website pictures (needs Edge or Chrome) | `.\scripts\site_screenshots.ps1` |
| Move to a newer upstream | put the commit in `upstream.lock`, then `setup.ps1` and `stack.ps1 up` |

## Troubleshooting

- **The first build fails on a download.** Upstream's images pull several hundred megabytes of dependencies. Run `.\scripts\stack.ps1 up` again; finished layers are cached.
- **A container exits with `entrypoint.sh: No such file or directory`.** Upstream was cloned with Windows line-ending conversion. `.\scripts\setup.ps1` detects and repairs this; run it, then `.\scripts\stack.ps1 up` to rebuild. Always let the setup script do the clone.
- **The UI loads without its left navigation.** A stale session cookie. Clear site data for the UI's address and sign in again.
- **Compilation is slow.** On the free tier the model gate paces all model calls to about 35 a minute, so a first compilation takes a while. `.\scripts\stack.ps1 models` shows progress. With a paid or self-hosted endpoint, raise `AOA_MODEL_RPM` in `.env`.
- **Chat says it cannot answer.** The ontology is not compiled. Check the key in `.env`, then **Settings → Semantic Compilation**.
- **Changed the key or `.env`.** `.\scripts\stack.ps1 restart`
- More: upstream's [troubleshooting guide](https://github.com/NVIDIA/auto-ontology/blob/main/skills/nvidia-ontology-setup/references/troubleshooting.md).

## Roadmap and contributing

Open items, in priority order, are in [`docs/GAPS.md`](docs/GAPS.md). Issues and pull requests are welcome. Two rules keep the project honest: nothing inside `upstream/` is ever edited, and the README does not claim anything that is not implemented and tested.

## License

[Apache-2.0](LICENSE). See [`NOTICE`](NOTICE). NVIDIA Auto Ontology is a separate project under its own Apache-2.0 license and is downloaded at setup, not redistributed here. All sample data is fictional.
