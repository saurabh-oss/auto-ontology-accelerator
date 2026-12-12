# Auto Ontology Accelerator

**The decision layer for enterprise agents**, built on [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology).

Giving an agent access to data is the easy part. The hard part is letting it *act*: move budget, raise a ticket, change something in another system. That needs three things an agent framework does not give you:

- **The number behind the action must be the certified one.** Every proposal carries the SQL it rests on, and that SQL is checked against the rules of the tested KPI definitions.
- **What the agent may do alone is written by the business owner, as tested code.** Limits live in a YAML file with examples of what must be allowed, escalated and refused. Not in a prompt, and not in the agent.
- **Autonomy is earned from a record.** A new action starts in shadow mode. Every proposal, human ruling and outcome goes into a ledger, and a limit can be replayed against that history before anyone widens it.

Each agentic workflow is described by one small **contract** that ties these together and is rehearsed in CI on a practice warehouse, with no model involved. Two worked workflows are included, one in marketing and one in HR. The gateway contains no code specific to either: each is a KPI pack, a policy file, a contract and a short agent module.

Auto Ontology itself is wrapped unmodified. It builds the semantic layer over your databases and answers questions through it. This repository adds a guardrail gateway in front of it, the tested KPI packs, and the decision layer described above.

**[Project website](https://saurabh-oss.github.io/auto-ontology-accelerator/)** — starts from what an ontology is, shows why this is called an accelerator, and plays two use cases back from real runs, before the gateway's checks, the policy tiers and a workflow contract.

[![The project website: five gates between an agent and an action, replaying real gateway answers](docs/images/site-hero.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/)

## Where to start

| You want to | Read |
| --- | --- |
| Understand ontologies, Auto Ontology and this project from scratch | [`docs/CONCEPTS.md`](docs/CONCEPTS.md) |
| Build a governed agentic workflow of your own | [`docs/WORKFLOWS.md`](docs/WORKFLOWS.md) |
| Run it on your own definitions and warehouse | [`docs/PRODUCTION.md`](docs/PRODUCTION.md) |
| Run it on Kubernetes | [`docs/KUBERNETES.md`](docs/KUBERNETES.md) |
| Plan this on Databricks with Unity Catalog, Snowflake, BigQuery or others | [`docs/ENTERPRISE_ADOPTION.md`](docs/ENTERPRISE_ADOPTION.md) |
| See two use cases played back, step by step | [the website](https://saurabh-oss.github.io/auto-ontology-accelerator/#usecases), or [below](#two-worked-use-cases) |
| Demonstrate it to someone, step by step | [`docs/DEMO.md`](docs/DEMO.md) |
| See how the parts fit and what is trusted | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| Know what is not done | [`docs/GAPS.md`](docs/GAPS.md) |

> **Status: proof of concept.** It runs on one machine with Docker, and a Helm chart has run it on one Kubernetes test cluster. It is not production software. The actions it takes are simulated. See [what has been verified](#what-has-been-verified) and [`docs/GAPS.md`](docs/GAPS.md).
>
> Independent community project; not affiliated with or endorsed by NVIDIA.

## The idea in one minute

- **An ontology** is the agreed map between business words and data: what "revenue" or "customer" means, where it lives, and how it is calculated. Without one, the same question has several honest answers. In this project's sample data, "how many customers do we have?" is 2,500, 1,604, 1,282 or 856, depending on the definition.
- **NVIDIA Auto Ontology** drafts that map automatically from your databases, lets experts certify it, and serves it to AI agents so they answer from agreed definitions instead of guessing.
- **This project** adds what the map does not: tested KPI definitions, a gateway that checks who is asking and how much, and a decision layer between an agent's answer and an action. Auto Ontology gives an agent a map; this adds the rules of the road, and a driving record.

## What it adds

| | Upstream Auto Ontology gives you | This repository adds |
| --- | --- | --- |
| **Actions** | Read-only by design | A policy engine that decides auto-execute, escalate or deny for an agent's proposed action. Actions are declared in YAML with their limits; adding one needs no gateway code |
| **Evidence** | SQL returned with each answer | Answers kept by the gateway as they pass through it, and compared with the certified result before an action resting on them runs; a check that their SQL applies the certified rules. An action built on a drifted number or drifted SQL is escalated, with the difference named |
| **Tested policy** | Not applicable | Every action ships examples with the decision each must get. A verifier fails if any limit is never exercised |
| **Approvals** | Not applicable | A decision ledger: escalations wait for a named approver role, expire if nobody rules, need two people above a threshold, and nobody approves their own proposal; only what was approved is carried out, by the agent or by the gateway through a signed webhook, once |
| **Repeats** | Not applicable | The same action on the same target is decided once. An agent that runs again gets the earlier decision back: no second request to the approver, and nothing carried out twice |
| **Earning autonomy** | Not applicable | Shadow mode for new actions, a scorecard of how approvers ruled, and replay of a candidate policy against recorded proposals |
| **Workflow contracts** | Not applicable | One file per workflow naming its KPIs, actions, agent and approvers, rehearsed on the practice warehouse in CI |
| **KPI definitions** | SQL attributes you certify in the UI | Version-controlled KPI packs: each metric is complete SQL with a golden value, plus the wrong-but-plausible queries it must not be confused with. A verifier fails on drift, with no model involved |
| **Identity** | Sign-in and two roles (admin, viewer) | A gateway that only passes requests whose declared identity matches a verified one, and never lets an admin account be used for agent traffic |
| **Cost control** | None per caller | Per-identity budgets on tool calls and on questions, shared by every gateway on the Postgres store; tokens counted per model |
| **Model quota** | Parallel model calls that exhaust a free-tier key within seconds | A pacing proxy that keeps all model traffic under the provider's per-minute quota and absorbs `429` refusals by waiting |
| **Exposure** | Backend ports published without authentication; fixed host ports | Backend ports closed, everything on loopback, free ports picked automatically, read-only source access |
| **Data to learn on** | A sample sales database | A generated marketing and employee-experience warehouse (about 24,000 rows) with the traps real warehouses have: join fan-out, double-counted revenue, forecast mixed with actuals, PII, derived statuses |
| **Setup** | Manual `.env`, separate sample-data repo | Three commands on Windows; the same in bash for Linux and macOS |
| **Deployment** | A Helm chart for its own services; the MCP server is not in it | A companion chart beside upstream's: gateway, model gate, MCP server, bootstrap and agents, with TLS and network policies |

## Why it is called an accelerator

You can run NVIDIA Auto Ontology on its own, and you should: it drafts the glossary and answers questions with the SQL shown. This project covers the stretch that comes next, when an answer is about to become an action inside a company. That stretch is much the same for every team, so it is built here once, tested, and written down. That is what it accelerates.

| Stretch | On your own | Here | Evidence |
| --- | --- | --- | --- |
| A running stack | Write the environment file by hand, fetch sample data from a second repository, free up fixed ports | Four commands: upstream cloned at a pinned commit, every secret generated, busy ports moved | Verified on a machine with ports 3000, 5432 and 8080 taken |
| A first ontology on a free key | Parallel model calls exhaust a free-tier key within seconds, and compilation fails | A model gate paces every call and waits instead of failing | Compilation failed, then took about 13 minutes |
| Numbers you can stand behind | Certify a query in the interface, and find out later if the data shifted under it | KPI packs in version control: SQL, a golden value, and the wrong queries it must not be confused with | 13 KPIs and 6 traps, checked on every change with no model |
| Agents with names and budgets | A backend that trusts a header saying who the caller is, and two roles | A gateway that verifies who is calling, keeps admin accounts out of agent traffic, and counts each identity's calls | 212 gateway tests, plus live probes |
| From answers to actions | Auto Ontology is read-only by design; anything that acts is yours to write and defend | Actions declared in YAML, decided by a policy engine, approved in a ledger, started in shadow mode, decided once | 3 actions and 54 checks; every limit tripped by a scenario |
| The second workflow, and the tenth | Each new agent is a new integration and a new security review | A workflow is four files a business owner can read; the gateway does not change | The onboarding workflow was added this way after the marketing one |
| A plan for your own platform | Work out where this sits beside your catalog and metric layer | An [adoption plan](docs/ENTERPRISE_ADOPTION.md) with a reference path for Databricks, every claim labelled | Written and labelled. Nothing has been run on Databricks |

"Accelerator" means the road is shorter, not that it is finished: this is a proof of concept on one machine with simulated actions. [`docs/GAPS.md`](docs/GAPS.md) lists what is open.

[![What Auto Ontology gives you on its own, beside the seven things still to build before an agent may act](docs/images/site-why.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#why)

## Two worked use cases

Both were run from start to finish on 10 December 2026. The website [plays them back](https://saurabh-oss.github.io/auto-ontology-accelerator/#usecases) step by step, using the output those runs printed; [`docs/DEMO.md`](docs/DEMO.md) is the same material as a script for presenting it. The raw captures (`video-kit/`, cited below by file name) are kept by the maintainer and are not in this repository.

**1. An onboarding agent that has to earn its autonomy** (agents acting across HR, IT, identity and learning systems). The agent finds four systems with overdue onboarding tasks and proposes one priority ticket for each. The limits are the People Operations owner's, in a file. The action is in shadow mode, so every proposal waits for a person; one was approved and carried out, one rejected. Run again, the agent raises nothing twice. The record so far is two rulings with 50% agreement, which is far too little to widen anything on.

[![The onboarding use case on the website: a diagram of the systems, gateway, agent and approver, and the first of six steps replayed from a real run](docs/images/site-usecase-employee.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#uc-employee)

Real: identity checks, policy decisions, approvals, repeat recognition, the ledger, the tested definitions. Simulated: the four systems (synthetic data) and the ticket itself (a line in a file). Not built: connections to Workday or ServiceNow.

**2. Beside a semantic layer on Databricks** (the step before a metric layer, and the step after). Auto Ontology drafts meanings for tables nobody has modelled. The KPI packs give each definition a test. An agent's proposal is then checked against that definition: a $2,000 shift inside every limit is still sent to a person because its SQL dropped the closed-won filter.

[![The semantic-layer use case on the website: people and agents reach Auto Ontology through the gateway, with Unity Catalog, metric views and gold tables on the Databricks side](docs/images/site-usecase-semantic.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#uc-semantic)

Two things those runs showed, which the website shows too:

- **A live chat answer was fluent and half right.** Asked for the campaigns with the highest ROAS and the ones over their budget cap, it took 86 seconds, kept the certified filters and got the ROAS figures right. Its budget column was zero on every row (the top campaign has used 83.4% of its cap), and the one campaign over its cap, CMP-1016 at 117.4%, was cut off by `LIMIT 10`. The check is in `video-kit/semantic-layer/terminal/b08-chat-answer-check.txt`.
- **The evidence check reads the SQL, not its result.** In a live run a model kept every certified filter and changed the comparison period, reporting an earlier ROAS of 2.26 where the certified figure is 4.05, and a $4,276.77 shift ran unattended ($4,357.08 on certified SQL). The written limits still stopped the $29,117.01 shift. This is open item R1 in [`docs/GAPS.md`](docs/GAPS.md).

Real: the tested definitions, the evidence check, the identity checks, and Auto Ontology answering on PostgreSQL. Not run: anything on a Databricks workspace, including a pack that calls a metric view; the files in `video-kit/semantic-layer/sketch/` are sketches written from Databricks' documentation.

## How it fits together

```mermaid
flowchart LR
  person["Person in an MCP client"] -- "MCP + sign-in" --> gw
  agent["Workflow agent"] -- "questions, proposals, outcomes" --> gw
  approver["Human approver"] -- "rulings" --> gw
  gw["Guardrail gateway<br/>identity · budget · redaction · policy · ledger · audit"]
  gw --> ao["NVIDIA Auto Ontology<br/>(unmodified, pinned)"]
  ao -- "SELECT only" --> dw[("Synthetic warehouse<br/>mktg_gold · hr_gold")]
  ao --> models["Model endpoints"]
  packs[("KPI packs")] -. "certified SQL" .-> ao
  packs -. "guard rules" .-> gw
  policies[("Policy files")] -. "limits" .-> gw
  contracts[("Workflow contracts")] -. "who, what, rehearsal" .-> agent
```

Full detail, including the trust model and request flows: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## A workflow in four files

A workflow is one decision an agent is trusted with. The onboarding workflow, added second, consists of:

| File | What it holds |
| --- | --- |
| [`semantic-packs/employee_experience.yaml`](semantic-packs/employee_experience.yaml) | The KPI "Onboarding Backlog by System" as complete SQL, its golden rows, a tempting wrong query, and the guard rule that "overdue" means pending and past its due date |
| [`policies/people_actions.yaml`](policies/people_actions.yaml) | The action `onboarding_queue_escalation`: its fields, the limits inside which it runs alone, who may approve, `mode: shadow`, and eleven scenarios |
| [`agents/onboarding_unblocker_agent.py`](agents/onboarding_unblocker_agent.py) | About 70 lines: the question to ask, the columns the answer must have, and how findings become proposals |
| [`workflows/onboarding_unblocker.yaml`](workflows/onboarding_unblocker.yaml) | The contract: the agent's identity and role, the approver, the KPIs and actions it uses, and what must happen in rehearsal |

[`docs/WORKFLOWS.md`](docs/WORKFLOWS.md) explains the method and lists the steps to add your own.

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
| [![A workflow contract shown part by part: the certified KPI and its guard rule, with who checks it and who owns it](docs/images/site-workflows.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#workflows) | [![Four recorded proposals in shadow mode: one escalated on a real limit, three that policy would have allowed but a person still decides](docs/images/site-autonomy.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#workflows) |
| **Workflow contracts.** Meaning, authority, identity, rehearsal | **Earning autonomy.** Shadow mode, then replay a candidate policy |
| [![A screen of NVIDIA Auto Ontology showing a table with abbreviated column names, with tabs for the glossary, a term, the graph and a chat answer](docs/images/site-ontology-ui.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#shots) | [![Seven numbered stretches of work, each comparing doing it on your own with what this project supplies and the evidence](docs/images/site-road.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#road) |
| **Auto Ontology on this data.** Five of its own screens | **The road it shortens.** Seven stretches, with evidence |

[![The policy simulator: a proposed budget shift of $4,357 is within every autonomous bound and is auto-executed](docs/images/site-policy.png)](https://saurabh-oss.github.io/auto-ontology-accelerator/#policy)

**Policy as tested code.** The agent proposes; limits in a file decide, and scenarios prove the limits.

The pictures are generated from `site/` by `.\scripts\site_screenshots.ps1`. The terminal output and file excerpts in the two use cases are copied line for line from the captures in `video-kit/` by [`tools/site_tour_data.py`](tools/site_tour_data.py); that folder is kept locally and is not in this repository, so the generated `site/tour-data.js` is committed instead.

## Quickstart (Windows 10/11)

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) (WSL 2 backend), Git for Windows, and a free API key from [build.nvidia.com](https://build.nvidia.com) (starts with `nvapi-`; another OpenAI-compatible provider can stand in, see [`docs/PRODUCTION.md`](docs/PRODUCTION.md)). No GPU and no local Python are required.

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

### On Linux or macOS

`scripts/aoa` has every script's commands under one name, in bash 3.2 or later. It needs Docker with the compose plugin, and git:

```bash
scripts/aoa setup            # as setup.ps1
scripts/aoa stack up         # as stack.ps1 up
scripts/aoa bootstrap        # as bootstrap.ps1
scripts/aoa help             # every command, with its PowerShell equivalent
```

It has been run against a Compose stack from Git Bash and with bash 3.2 on Linux, but a whole stack has not yet been built and run on a Linux or macOS host ([`docs/GAPS.md`](docs/GAPS.md), R11).

### On Kubernetes

A Helm chart in [`deploy/helm/aoa-accelerator`](deploy/helm/aoa-accelerator) installs beside NVIDIA's own chart, with TLS, network policies, Secrets you may supply yourself, and the agents as CronJobs. [`docs/KUBERNETES.md`](docs/KUBERNETES.md) is the guide, including what has been run on a cluster and what has not.

### With your own definitions and data

The repository's packs, policies, workflows and agents are a worked example. To use your own, keep them in a directory of their own and point the stack at it. To leave out the synthetic warehouse, list your warehouses in that directory's `sources.yaml`:

```powershell
.\scripts\init_content.ps1 C:\work\decision-content -Example   # layout, plus the worked example to start from
# in .env:  AOA_CONTENT_DIR=C:/work/decision-content   and   AOA_DEMO_DATA=false
.\scripts\stack.ps1 up
.\scripts\bootstrap.ps1                                           # tests and registers each source in sources.yaml
```

[`docs/PRODUCTION.md`](docs/PRODUCTION.md) covers the content directory, connecting a warehouse, choosing another model provider, and what is not ready for production. In short: the accelerator's own checks still read PostgreSQL only.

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

### 2. Prove the policies and the workflows (no model key needed)

```powershell
.\scripts\verify_policies.ps1
.\scripts\verify_workflows.ps1
```

The first runs every action's example and scenarios through the gateway's own policy engine, and fails if a limit is never tripped by one:

```text
campaign_budget_shift  (mode: enforce)
  ok    example: Move budget from one campaign to another.
          AUTO_EXECUTE: Within every autonomous bound.
  ok    a shift above the per-action cap goes to a human
          ESCALATE: Shift $29,117.01 exceeds the autonomous cap of $5,000.00.
  ok    evidence that counts forecast pipeline as revenue goes to a human
          ESCALATE: Evidence SQL reads mktg_gold.fct_crm_conv without the certified filter(s) deal_stg_cd = 'CLOSED_WON' ...
  ok    moving more than the source campaign has is refused
          DENY: shift_amount_usd exceeds the source campaign's budget.
```

The second checks that each workflow contract agrees with its pack, its policy and its identities, then rehearses the workflow on the warehouse: the agent's logic on certified SQL, decided by the same policy engine.

### 3. Run a workflow: propose, decide, approve, carry out (no model key needed)

```powershell
.\scripts\run_agent.ps1 -Evidence certified-sql
```

The marketing agent finds the two incidents seeded in the data and proposes a budget move for each. The gateway, not the agent, decides:

```text
=== Campaign budget guard ===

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
    -> [Tier 3] waiting for marketing-ops-approvers in the decision ledger
```

In this mode the agent reads its evidence by running the certified pack SQL with the warehouse's read-only role, so it works before the ontology exists. Identity, policy, the ledger and audit still go through the gateway.

The escalation now waits for a human. As the approver:

```powershell
.\scripts\approve.ps1 list                                             # what is waiting, with the reasons
.\scripts\approve.ps1 approve 3f2a9c1e --note "Agreed with finance"    # use the id that list printed
.\scripts\run_agent.ps1 -Resume                                         # the agent carries out what was approved
```

`approve.ps1` signs in to the gateway as the approver named in the workflow contract, a separate non-admin account. The gateway refuses a ruling from anyone without the approver role, and from the agent that made the proposal.

An approver may instead rule in a browser, with no token. The gateway serves an approval page at `/approvals` (here `http://localhost:8082/approvals`). The approver signs in with their Auto Ontology account and sees each escalation with the agent's reason, why it needs a person, the figures and the evidence. Then they approve or reject it with a note, under the same rules. [`docs/PRODUCTION.md`](docs/PRODUCTION.md), section 5, explains how to name such an approver and what the page accepts.

![The approval page: an escalated budget shift with the reasons, the figures and Approve / Reject](docs/images/approvals-queue.png)

Change a limit in [`policies/marketing_actions.yaml`](policies/marketing_actions.yaml) and run the agent again; the gateway reloads the file and the decision changes.

Run the agent again without changing anything and it proposes the same two shifts. The gateway recognises both from its ledger. Nothing is carried out twice, and the approver's queue does not grow:

```text
  campaign_budget_shift: $4,357.08  CMP-1005 -> CMP-1039
    decision:  DENY
      - Already decided: decision b0482abc for the same source_campaign CMP-1005, target_campaign CMP-1039 was carried out at 2026-12-10T19:48:30Z. The same action on the same target is decided once in 24 hours.
    -> a repeat; nothing done

  campaign_budget_shift: $29,117.01  CMP-1007 -> CMP-1016
    decision:  ESCALATE
      - Already proposed: decision fb5f519d for the same source_campaign CMP-1007, target_campaign CMP-1016 has been waiting for a human since 2026-12-10T19:48:30Z. No new request was raised.
    -> [Tier 3] already in the decision ledger; no second request raised
```

What counts as "the same" is declared per action (`duplicate:` in the policy file), and the agent keeps no memory of its own.

### 4. Run a second workflow in shadow mode, and read the record

```powershell
.\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql
.\scripts\autonomy.ps1
```

The onboarding agent proposes one ticket for each system that holds overdue new-hire tasks. Its action is new, so it is in shadow mode: policy decides, a human rules anyway, and the ledger keeps both.

```text
onboarding_queue_escalation
  proposed 4:  ran unattended 0   sent to a human 4   denied 0
  human rulings:  approved 0   rejected 0   still pending 4   (approval rate n/a)
  carried out:    executed 0   failed 0
  shadow mode:    policy would have let 3 run unattended; approvers approved 0 and rejected 0 of those ruled on (agreement n/a)
```

To see what a changed policy would have done with the same proposals, copy `policies\` to another folder, edit the copy, and replay:

```powershell
.\scripts\autonomy.ps1 replay var\candidate
```

The live policy is not touched. [`docs/WORKFLOWS.md`](docs/WORKFLOWS.md#earning-autonomy) walks through a real replay.

### 5. Ask questions (needs the model key and a compiled ontology)

In the web UI's **Chat**, try:

- *Which campaigns have the highest ROAS, and which are over their budget cap?*
- *Did any campaign increase spend recently while its return collapsed?*
- *What is the onboarding completion rate, and which system has the most overdue tasks?*

Each answer shows its SQL. Compare it with the certified SQL in [`semantic-packs/`](semantic-packs/).

Then run the agent against the ontology instead of the pack: `.\scripts\run_agent.ps1`

### 6. Probe the guardrails

```powershell
$gw = "http://localhost:8080"   # your gateway URL

# Anonymous: refused with an OAuth challenge
curl.exe -s -i -X POST "$gw/mcp" -H "content-type: application/json" -d "{}" | Select-Object -First 8

# The agent's own token, but claiming to be someone else: refused as an identity mismatch
$token = (Get-Content var\secrets\marketing.agent.json | ConvertFrom-Json).token
curl.exe -s "$gw/usage" -H "x-api-key: $token" -H "x-auto-ontology-user-id: cfo@example.com"

# Honest declaration: allowed, and shows the remaining budget
curl.exe -s "$gw/usage" -H "x-api-key: $token" -H "x-auto-ontology-user-id: marketing.agent@example.com"

# Every decision is on record
Get-Content var\audit\audit.jsonl -Tail 5
```

### 7. Connect an MCP client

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

Incidents are planted for the two sample workflows. For marketing: campaign `CMP-1005` nearly doubles its daily spend over the last 14 days while its return on ad spend falls from 4.05 to 0.12, and `CMP-1016` is 17% over its budget cap. For onboarding: 22 new-hire tasks are overdue across four systems, 11 of them in the identity system.

Column names are deliberately cryptic and undocumented. Auto Ontology reaches the warehouse with a `SELECT`-only role.

## What has been verified

Checked on Windows 11 with Docker Desktop and a free build.nvidia.com key, against the upstream commit in [`upstream.lock`](upstream.lock).

| Capability | Status | How |
| --- | --- | --- |
| Setup on a machine where ports 3000, 5432 and 8080 are taken | Verified | `setup.ps1` moved all three and generated every secret |
| Whole stack builds and starts from nothing | Verified | `stack.ps1 destroy`, then `up`: every service healthy, both migrations pass |
| Warehouse generation is deterministic; source role is read-only | Verified | identical results on Postgres 16 and 17 and after regeneration; a `DELETE` as the reader role is refused |
| Certified KPIs match their golden values; traps give different answers | Verified | `verify_packs.ps1`: 13 metrics and 6 traps |
| Gateway guardrails, evidence guards, policy engine, decision ledger and approval page | Verified | 212 tests against a fake upstream and, for the ledger, a real Postgres (including a request carrying two credentials; evidence with its certified filters in a comment, in another case, weakened by `OR`, or reading none of the decision's tables; a target rewritten in another case or with an invisible character; undeclared fields; a number too large to read; an unanswered restricted-data flag; a retry after a reported failure; a budget the warehouse does not confirm; an action defined in two files), plus live probes: anonymous, missing header, spoofed identity, unregistered token, write route, drifted evidence, and a registered API token of an administrator other than the bootstrap admin |
| Action policies behave as their scenarios say | Verified | `verify_policies.ps1`: 3 actions, 3 examples and 51 scenarios; every limit tripped by at least one |
| An action rests on a number the gateway checked | Verified | an answer is kept by the gateway with an id; a proposal cites it, and is escalated unless the answer is the agent's own, recent, has a row for the target and agrees with the certified SQL run at decision time. Scenarios replay the 10 December drift (prior ROAS 2.26 against 4.05) and an answer that leaves out a campaign; both go to a human. Live on 11 December 2026, on a temporary gateway with its own ledger: on certified SQL the $4,357.08 shift ran unattended; in `ontology` mode the model's figures agreed with the certified ones (4.0547 against 4.05), but the shift escalated on the evidence guard, which did not then recognise the certified filters written inside `FILTER (WHERE ...)`. The guard now does, when every aggregate carries them, and that answer passes it; checked on the recorded answer, not in a new run ([GAPS](docs/GAPS.md), R1) |
| Escalations that expire, a second approver, a notice | Tested; the notice run live | an expired escalation cannot be approved and is decided afresh; above a threshold two different people must approve, and one rejection closes it; covered by tests and scenarios, also across two gateways on Postgres. A notice of a new escalation reached a test receiver, signed. No person has yet ruled under these rules on the live stack |
| The gateway carries out an action through a connector | Verified against a test receiver | a policy's `execute:` webhook: live, the $4,357.08 shift was delivered once with a valid HMAC signature and its decision id as idempotency key (`HTTP 202`), and recorded as `failed` when the receiver was down; a dry run sends nothing. No real system of record connected ([`docs/PRODUCTION.md`](docs/PRODUCTION.md), section 7) |
| Call budgets shared by several gateways | Tested, not run live | with the Postgres store: two gateways share one budget; four charging 24 calls at once against a budget of ten let exactly ten through. The stack here uses the file store |
| An agent holds only its own credential | Verified | probed from inside the `aoa-agent` container: no `.env` secrets in its environment; no `var/secrets`, registry, ledger or `policies/` on its filesystem; upstream's backend, the web app, the MCP server, the model gate and the internet unreachable; only the gateway and the warehouse's read-only role. Both agents then ran end to end from it |
| Your own content directory, and the stack without demo data | Verified | an example content directory outside the repository passed all three verifiers on a fresh warehouse, and the marketing agent ran from it end to end through a gateway reading its policies; an empty one failed each verifier. Compose config renders with and without the demo overlay. Bootstrap recognised an already-registered source from `sources.yaml`, and stopped before registering a source with an unset secret or an unreachable host. Other warehouse types and model providers have not been run ([`docs/PRODUCTION.md`](docs/PRODUCTION.md)) |
| The verifiers and the gateway on a Databricks SQL warehouse | Tested against a fake API, not run on a workspace | `AOA_DW_KIND=databricks` reads through Databricks' Statement Execution API with a service principal. 19 tests against a fake API built from Databricks' API reference: typed values, parameters kept out of the SQL text, result chunks, failed and cancelled statements, refused credentials, one OAuth sign-in for many statements, a result link to another host. The evidence guards are tested on Databricks SQL, and the chart renders with these values. On PostgreSQL the same reader passed every verifier on the running stack. Agents on Databricks read only through the gateway ([`docs/PRODUCTION.md`](docs/PRODUCTION.md), section 2; [GAPS](docs/GAPS.md), R13) |
| Workflow contracts are consistent and rehearse as stated | Verified | `verify_workflows.ps1`: 2 contracts, 6 rehearsal steps, on certified SQL with the gateway's own policy engine |
| A second workflow from files alone | Verified | the onboarding workflow is a KPI, a policy file, an agent module and a contract; no gateway code names either workflow or its actions |
| Propose, decide and record through the live gateway | Verified | marketing: one `AUTO_EXECUTE` ($4,357.08, carried out, outcome recorded) and one `ESCALATE` ($29,117.01). Onboarding, in shadow mode: four `ESCALATE`, three of which policy would have allowed |
| Approve, then carry out | Verified | one live approval: a person approved the onboarding ticket for the HR system with `approve.ps1` (decision `82f04982`), and `run_agent.ps1 -Workflow onboarding_unblocker -Resume` carried it out and recorded the outcome. A rejection was made in the 10 December rehearsal, on a second copy of the gateway with its own ledger (`video-kit/shared/rehearsal-record/`); the rules (approver role, no self-approval, one ruling, proposer-only outcome) are covered by the test suite |
| A repeated proposal is decided once | Verified | live, by running both agents again: the $4,357 shift already carried out was refused, the ticket already carried out was refused, and every proposal still waiting for a human was answered with the existing request instead of a new one. The earlier double execution is recorded in [GAPS](docs/GAPS.md) |
| A decision ledger several gateways share, in Postgres | Verified, not the default here | live, two temporary gateways on one ledger database: the second recognised the first's decisions as repeats and read its daily total; the gateway's database account was refused `UPDATE`, `DELETE` and `TRUNCATE`. A copy of this machine's file ledger imported once, to identical records and the same scorecard. Tests in CI on a Postgres service: shared records, ordering under the lock, reconnecting. The running stack still uses the file ([`docs/PRODUCTION.md`](docs/PRODUCTION.md)) |
| Approvers who sign in, on an approval page | Verified on a temporary gateway | the gateway gives a signed-in person the approver role a contract names for their address, and never a role that proposes; bootstrap writes the list from the contracts. The page at `/approvals`, live on 11 December 2026, with a headless Chromium on a gateway with its own ledger beside the Compose stack: signed in through Auto Ontology's own login and consent pages as a non-admin account named as an approver; approved one of the marketing agent's escalations with a note, which the agent then read as approved; gave the first of two approvals to a shift above $50,000; signed out and in again; upstream's administrator refused at sign-in. Its session is accepted by the page alone, with a declared identity, as same-origin JSON; covered by tests. Not run on Kubernetes, and no ruling from it on this machine's live queue ([`docs/PRODUCTION.md`](docs/PRODUCTION.md), section 5) |
| Definitions checked on data that moves | Verified | on a warehouse whose spend was then halved, goldens failed and `verify_packs.ps1 -Live` passed; a frozen copy (`AOA_FIXTURE_DATABASE`) kept goldens and rehearsals passing; a renamed column failed `-Live`. `verify_ontology.ps1` on the running stack: all 13 KPIs held as certified; on a copy whose True ROAS lost its closed-won filter it failed that KPI and showed both results |
| Scorecard and policy replay on the recorded ledger | Verified | `autonomy.ps1` on six live proposals; a candidate policy with a wider limit released one escalation and pushed another to a human through the daily count |
| Model gate on a free key | Verified | 10 tests; live: about 200 model calls during ingest and compilation, every rate-limit refusal absorbed, none returned to upstream |
| Catalog ingest, embeddings, PII classification | Verified | 8 tables, 64 columns, 72 embeddings; 63 of 64 columns classified, all five truly personal columns tagged (see [GAPS](docs/GAPS.md) for false positives) |
| Semantic compilation | Verified | about 13 minutes on the free tier: 8 terms, 7 inferred joins, 57 column descriptions |
| KPI packs registered in the ontology | Verified | 13 of 13 attached to the term for their table, all passing upstream's SQL validation; conventions published as a custom prompt |
| Question answering through the gateway | Verified | both workflow agents in `ontology` mode, each as its own non-admin identity. Marketing: both planted incidents found, findings identical to the certified SQL, one `AUTO_EXECUTE` and one `ESCALATE`. Onboarding: the four backlog rows identical to the certified SQL, and the generated SQL passed the evidence guards |
| Auto Ontology's own screens on this data, and a chat question | Captured with a headless browser | glossary, term, graph, table and chat pages on 10 December 2026 (`video-kit/shared/ui/`). The chat answer took 86 seconds; its SQL carried the certified filters and its ROAS figures matched, but its budget column was zero on every row and it left out the one campaign over its cap |
| MCP through the gateway with OAuth sign-in | Verified with a scripted client | [`tools/mcp_smoke.py`](tools/mcp_smoke.py): discovery, registration, PKCE, `tools/list`, `check_readiness` reports ready; on Compose, and on Kubernetes over the gateway's HTTPS in the end-to-end test. Desktop clients not yet tried |
| Kubernetes, beside upstream's published chart | Verified on one test cluster | single-node k3s with Kubernetes 1.37 and upstream's 1.3.0 release, a placeholder model key: both charts installed; bootstrap wrote its Secrets; both agents ran through the gateway with the same decisions as on Compose, repeats recognised across two gateway replicas; a changed policy in force on both 69 seconds after `k8s content`; network policies kept an agent pod to the gateway and the warehouse; TLS at the ingress and in the gateway pod; upstream's model calls arrived at the model gate. Compilation, questions and a real key not run there ([`docs/KUBERNETES.md`](docs/KUBERNETES.md)) |
| End-to-end test on Kubernetes | Verified | [`deploy/test/e2e-k3s.sh`](deploy/test/e2e-k3s.sh), from a clean start here; CI runs it on every push: both charts on a throwaway k3s cluster; bootstrap; both agents with the expected decisions and amounts; a ruling through the approval tool and the approved shift carried out; an approved onboarding ticket carried out by the gateway through its dry-run connector; every repeat recognised; NetworkPolicy probes; the MCP smoke test; traces at a collector. Placeholder model key |
| Traces and metrics (OpenTelemetry) | Verified on a test cluster and on Compose | an agent run's calls reached a collector as one trace (on Kubernetes, and on the Compose stack with a real key: the marketing agent's run in `ontology` mode arrived as 13 gateway spans under the trace id it printed, the same id as in its 6 audit lines), with identity, role, decision and decision id on the gateway's spans and no proposal parameters; a span per model call from the model gate; request, proposal, ruling and model-call metrics; every audit line carries the run's trace id. Covered by tests too. Not run against Jaeger, Tempo, Prometheus or a vendor ([`docs/PRODUCTION.md`](docs/PRODUCTION.md), section 6) |
| Token counts per model | Verified | the model gate adds up the `usage` the provider reports (JSON replies, streamed replies, embeddings) in `stack.ps1 models` and as metrics; covered by tests with a fake provider. Run with a real build.nvidia.com key: an ingest and one marketing agent run in `ontology` mode made 63 model calls (34 chat, 29 embedding), and every reply reported its usage (291,397 prompt and 17,916 completion tokens). Not attributable to a caller: upstream sends no identity with its model calls |
| The command line on Linux and macOS | Checked, not run end to end | `scripts/aoa`: `shellcheck` clean and run under bash 3.2 in CI; `setup` under bash 3.2 on Linux; Compose commands from Git Bash; the `k8s` commands from Linux, and `content`, `images`, `agent`, `approve` and `autonomy` from PowerShell 5.1 through `k8s.ps1` (`images` built the three images from both; pushing them has not been run). No whole stack built on a Linux or macOS host yet |

Answers are produced by a model and are not deterministic. Before the conventions prompt existed, one run dropped the closed-won filter and overstated ROAS; another measured a different time window, and a full live run on 10 December 2026 did so again (an earlier ROAS of 2.26 where the certified figure is 4.05, in a run that took 5 minutes 41 seconds). The evidence guards exist because of the first. The second is why an action can now require the answers it rests on to agree with the certified result; that check has caught it in tests and scenarios, not yet in a live run, and is described with what remains open in [`docs/GAPS.md`](docs/GAPS.md) (R1).

## Repository layout

```text
auto-ontology-accelerator/
├── docker-compose.accelerator.yml   overlay applied on top of upstream's compose file
├── docker-compose.demo.yml          the synthetic warehouse's seed job (left out with AOA_DEMO_DATA=false)
├── sources.yaml                     the warehouses bootstrap registers (here: the synthetic one)
├── upstream.lock                    upstream commit this was built and tested against
├── .env.example                     every setting, documented
├── scripts/                         setup, stack, bootstrap, init_content, verify_* (packs, policies, workflows, ontology), run_agent, approve, autonomy, demo, k8s, site_screenshots (PowerShell); aoa, the same commands in bash
├── deploy/helm/                     aoa-accelerator, the Helm chart; upstream-values.yaml for upstream's chart beside it
├── synthetic-data/                  warehouse generator (SQL) and the seed job
├── semantic-packs/                  certified KPI definitions with goldens and traps
├── policies/                        declared actions: limits, mode, approver roles, scenarios
├── workflows/                       one contract per agentic workflow
├── mcp-gateway/                     guardrail gateway, policy engine and decision ledger (FastAPI), the ledger's Postgres schema, and tests
├── model-gate/                      pacing proxy between upstream and the model provider, and its tests
├── agents/                          shared agent loop and the two sample workflow agents
├── tools/                           pack, policy, workflow and ontology verifiers, approvals, autonomy report, bootstrap, site_tour_data, content-template/
├── docs/                            CONCEPTS.md, WORKFLOWS.md, ARCHITECTURE.md, PRODUCTION.md, KUBERNETES.md, ENTERPRISE_ADOPTION.md, DEMO.md, GAPS.md, images/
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
| Verify packs, policies, workflow contracts | `.\scripts\verify_packs.ps1` · `.\scripts\verify_policies.ps1` · `.\scripts\verify_workflows.ps1` |
| On data that moves: check the live warehouse; check Auto Ontology still holds the certified SQL | `.\scripts\verify_packs.ps1 -Live` · `.\scripts\verify_ontology.ps1` |
| Run a workflow's agent; carry out approved actions | `.\scripts\run_agent.ps1 -Workflow <name>` · add `-Resume` |
| Rule on escalations as an approver | `.\scripts\approve.ps1 list` · `approve <id>` · `reject <id>`, or sign in at the gateway's `/approvals` page |
| Autonomy scorecard; replay a candidate policy | `.\scripts\autonomy.ps1` · `.\scripts\autonomy.ps1 replay <folder>` |
| Prepare a demonstration: empty the record (archived, not deleted), write a candidate policy, run a probe | `.\scripts\demo.ps1 reset` · `candidate` · `spoof` · `drift` · `status` |
| Regenerate the warehouse | `.\scripts\stack.ps1 reseed` |
| Start a content directory of your own | `.\scripts\init_content.ps1 <dir>` · add `-Example` |
| pgAdmin as well | `.\scripts\stack.ps1 up -Tools` |
| Delete everything, including data | `.\scripts\stack.ps1 destroy` |
| Regenerate the README's website pictures (needs Edge or Chrome) | `.\scripts\site_screenshots.ps1` |
| Move to a newer upstream | put the commit in `upstream.lock`, then `setup.ps1` and `stack.ps1 up` |
| Any of the above on Linux or macOS | `scripts/aoa <command>` (`scripts/aoa help` lists them) |
| On Kubernetes: content, images, bootstrap, an agent, approvals, the scorecard | `scripts/aoa k8s content` · `images` · `bootstrap` · `agent <workflow>` · `approve` · `autonomy` (Windows: `.\scripts\k8s.ps1`) |

## Troubleshooting

- **The first build fails on a download.** Upstream's images pull several hundred megabytes of dependencies. Run `.\scripts\stack.ps1 up` again; finished layers are cached.
- **A container exits with `entrypoint.sh: No such file or directory`.** Upstream was cloned with Windows line-ending conversion. `.\scripts\setup.ps1` detects and repairs this; run it, then `.\scripts\stack.ps1 up` to rebuild. Always let the setup script do the clone.
- **The UI loads without its left navigation.** A stale session cookie. Clear site data for the UI's address and sign in again.
- **Compilation is slow.** On the free tier the model gate paces all model calls to about 35 a minute, so a first compilation takes a while. `.\scripts\stack.ps1 models` shows progress. With a paid or self-hosted endpoint, raise `AOA_MODEL_RPM` in `.env`.
- **Chat says it cannot answer.** The ontology is not compiled. Check the key in `.env`, then **Settings → Semantic Compilation**.
- **Changed the key or `.env`.** `.\scripts\stack.ps1 restart`
- More: upstream's [troubleshooting guide](https://github.com/NVIDIA/auto-ontology/blob/main/skills/nvidia-ontology-setup/references/troubleshooting.md).

## Roadmap and contributing

Five phases are done: your own content (phase 1), a shared ledger and definitions checked on moving data (2), Kubernetes and a bash command line (3), traces, token counts and an end-to-end test in CI (4), and trusting the number (5): answers kept by the gateway and compared with the certified result before acting, escalations that expire or need a second approver, a signed webhook the gateway calls to carry an action out, and call budgets in the shared store. What phase 5 left open (a guard form for time windows and grain, reminders, ruling from a chat or ticketing tool, a real system of record) is in GAPS. One is under way:

- **Phase 6, reach:** the verifier, `verify` lookups and certified metrics on Databricks (built and tested against a fake API; not yet run on a workspace) and Snowflake; packs to and from Apache Ossie; per-person data access and redaction driven by PII tags; desktop MCP clients; a multi-node cluster with a real key, dashboards and a tracing backend.

The roadmap and every open item behind it are in [`docs/GAPS.md`](docs/GAPS.md#5-roadmap). Issues and pull requests are welcome. Two rules keep the project honest: nothing inside `upstream/` is ever edited, and the README does not claim anything that is not implemented and tested.

## License

[Apache-2.0](LICENSE). See [`NOTICE`](NOTICE). NVIDIA Auto Ontology is a separate project under its own Apache-2.0 license and is downloaded at setup, not redistributed here. All sample data is fictional.
