# Architecture

This document has two parts. [Part 1](#part-1-what-this-repository-runs) describes what the code in this repository does today. [Part 2](#part-2-taking-the-pattern-to-an-enterprise-stack) describes how the same pattern maps onto a larger enterprise data platform; that part is a proposal and is not exercised by the code here.

## Part 1: What this repository runs

### Components

```mermaid
flowchart TB
  subgraph clients["Callers"]
    human["Person in an MCP client<br/>(Claude Code, Cursor, Claude Desktop)"]
    agent["Workflow agent, in its own container<br/>(agents/*.py on agents/runtime.py)"]
    approver["Human approver<br/>(scripts/approve.ps1, or the /approvals page)"]
    browser["Analyst / admin in a browser"]
  end

  subgraph accel["Accelerator (this repository)"]
    gw["Guardrail gateway<br/>identity · budget · surface · redaction · policy · ledger · audit"]
    pol[("policies/*.yaml<br/>declared actions + scenarios")]
    wf[("workflows/*.yaml<br/>contracts")]
    led[("Decision ledger<br/>decisions.jsonl, or Postgres")]
    packs[("semantic-packs/*.yaml<br/>certified KPI SQL + goldens")]
    seed["aoa-seed job<br/>(demo data only)"]
  end

  subgraph upstream["NVIDIA Auto Ontology (unmodified, pinned in upstream.lock)"]
    mcp["MCP server<br/>read-only tools"]
    fe["Web app + public API<br/>auth, roles, OAuth server"]
    be["Backend<br/>text-to-SQL agent"]
    ing["Ingestion + semantic compilation"]
  end

  subgraph pg["Postgres 17 + pgvector (one server, two databases)"]
    app[("auto_ontology<br/>catalog, ontology, embeddings, users")]
    dw[("enterprise_dw<br/>mktg_gold, hr_gold")]
  end

  gate["Model gate<br/>pacing · 429 retry · stats"]
  nim["Model endpoints<br/>(NVIDIA API catalog or any OpenAI-compatible)"]

  human -- "MCP + OAuth sign-in" --> gw
  agent -- "REST + API token" --> gw
  approver -- "REST + API token" --> gw
  gw --> led
  wf -. "identities, rehearsal" .-> agent
  browser --> fe
  gw -- "MCP" --> mcp
  gw -- "allow-listed read routes" --> fe
  gw -. reads .-> pol
  mcp --> fe
  fe --> be
  be --> ing
  be --> app
  ing --> app
  be -- "SELECT only (aoa_reader)" --> dw
  ing -- "SELECT only (aoa_reader)" --> dw
  seed -- "creates" --> dw
  packs -. "registered as SQL attributes by bootstrap" .-> fe
  packs -. "guard rules" .-> gw
  be --> gate
  ing --> gate
  gate --> nim
```

Packs, policies, workflows, agent modules and `sources.yaml` are read from a content directory (`AOA_CONTENT_DIR`, this repository by default), and the synthetic warehouse comes from a separate overlay, `docker-compose.demo.yml`, which `stack.ps1` adds unless `AOA_DEMO_DATA=false`. See [PRODUCTION.md](PRODUCTION.md).

Only two ports are published on the host, both bound to `127.0.0.1`: the web app and the gateway. Upstream's backend and ingestion ports are deliberately not published (upstream's own compose file publishes them): the backend trusts whatever `x-auto-ontology-user-id` it is sent, and the ingestion service has no authentication.

### The trust model

The identity that matters is the one upstream Auto Ontology has verified, never one a client asserts.

| Caller | Credential | How the gateway establishes identity |
| --- | --- | --- |
| Person in an MCP client | OAuth token from signing in to Auto Ontology | Asks Auto Ontology's UserInfo endpoint on each new token (cached 60 s); the sign-in must grant the `email` scope |
| Approver who signs in, on the approval page or another client | The same OAuth token (on the page, kept by the gateway in an HttpOnly cookie that only the page's routes accept) | As above; the role comes from `var/registry/people.json`, which the bootstrap writes from the contracts' `approvers:` by e-mail address, and only if that role approves some action and proposes none. Anyone else signed in has the role `interactive` |
| Headless agent, or an approver using the command-line tool | Auto Ontology API token | Token fingerprint must be in the gateway's agent registry, which binds it to a named identity and policy role; token liveness is checked upstream |

For both, the gateway then asks upstream whether the credential belongs to an administrator: it reads `GET /api/configurations/pii-detection`, which upstream allows administrators only, with the caller's own credential. `200` means an administrator, `403` any other account, `401` a credential that is not valid; anything else is refused, because the role could not be confirmed.

On top of the credential, every request must carry `x-auto-ontology-user-id`, and its value must equal the verified identity. The header is treated as a declaration to be checked, not as proof:

- no credential → `401` with an OAuth challenge
- header missing → `401 identity_header_missing`
- header names someone else → `403 identity_mismatch` (audited as an impersonation attempt)
- any account upstream reports as an administrator, the bootstrap admin, or any identity in `AOA_BLOCKED_IDENTITIES` → `403 identity_blocked`
- a sign-in that does not reveal an e-mail address → `401 email_required`

The gateway strips the client's `x-auto-ontology-user-id` and any `x-agent-*` header before forwarding, so nothing a client sends can reach the layer that trusts that header. A request must carry exactly one credential (one `x-api-key` or one `Authorization: Bearer`); upstream receives only that verified credential, never a second token or a session cookie it might prefer.

Every container of this project's own runs as an unprivileged user: the gateway as 10001, the model gate as 10002, the tools and agents as 10003. A one-shot `aoa-var-init` step, the only one that runs as root (no network, only the capabilities `chown` needs), gives each `var/` directory to the user that writes it and closes `var/secrets` and `var/credentials` to everyone else. Those hold only API tokens, never passwords: when a token has to be minted, bootstrap gives the account a one-time password through upstream's admin API, uses it once and forgets it.

Agents run in their own container, `aoa-agent`, not in the operator's tools container. It sits on an internal network whose only other members are the gateway and Postgres, so it cannot reach upstream's backend (which trusts the identity header), the model provider or the internet. It gets no `.env`: its only secrets are its own API token, mounted read-only by `scripts/run_agent.ps1` from `var/credentials/`, and the warehouse's read-only password. Its code, contracts and packs are read-only, and it cannot see the decision ledger, the audit log, the agent registry, `policies/` or anyone else's token. So an agent that has been talked into misbehaving still has only one way to act: a proposal the gateway decides.

Why signed-in roles come from the contracts: upstream's UserInfo reports an address, a name and an id, not groups, and its group list is readable only by administrators. So the gateway cannot learn a person's groups without an administrator credential, which it must never hold. A role from the file can approve and never propose, so a mistaken or tampered entry can at worst let someone rule, and every ruling is recorded by address and role.

Why API tokens need a registry: upstream resolves an API token to its owner's full permissions and offers no endpoint that tells a proxy who that owner is. Requiring registration means an agent can only ever act as the low-privilege account that was created for it.

### Request flows

**Interactive (MCP).** An MCP client connects to `<gateway>/mcp`, receives a `401` naming the gateway's resource metadata, discovers Auto Ontology as the authorization server, and sends the user through Auto Ontology's normal login. The gateway relays upstream's metadata but rewrites the authorization-server address from the in-network name to the browser-reachable one. After sign-in each `tools/call` is identity-checked, budget-charged and forwarded; the response streams back with e-mail addresses masked.

**Headless (REST).** The MCP server only accepts interactive sign-in, so unattended agents use the same question endpoint the web UI uses, `POST /api/chat/completions`, through the gateway. The REST surface is an allow-list of read operations; anything else is `403 route_not_exposed`.

**Acting.** An agent never executes an action on its own authority. It proposes; the gateway decides, records the proposal in the decision ledger, and later records who ruled and what happened:

```mermaid
sequenceDiagram
  participant A as Agent
  participant G as Gateway (policy + ledger)
  participant O as Auto Ontology
  participant H as Human approver
  A->>G: question (as the agent's own identity)
  G->>O: forwarded if identity + budget pass
  O-->>G: answer, SQL, rows
  Note over G: answer kept in the ledger (PII masked)
  G-->>A: answer + x-aoa-answer-id
  A->>G: POST /policy/evaluate {action, params, evidence_answers}
  Note over G: declared limits from policies/*.yaml<br/>cited answers compared with certified SQL<br/>their SQL checked against pack guards<br/>proposal written to the ledger
  alt inside every limit, mode enforce
    G-->>A: AUTO_EXECUTE (decision id, policy hash)
    A->>G: POST /decisions/{id}/execute (if the policy names a connector)
    G->>G: webhook, once; outcome recorded
  else outside a limit, or mode shadow
    G-->>A: ESCALATE (reasons, approver group, expiry)
    G-)H: notice (if the policy names one)
    H->>G: POST /decisions/{id}/resolve (approve / reject; two people above a threshold)
    A->>G: GET /decisions?status=approved
    A->>G: carry out approved actions (as above, or itself, then POST /decisions/{id}/outcome)
  else not permitted
    G-->>A: DENY
  end
```

The ledger's rules: only a holder of one of the action's `approver_roles` may rule; nobody rules on their own proposal; a decision is ruled on once, except that above a declared threshold it needs approvals from two (or more) different people, and one rejection closes it; an escalation nobody rules on before its `expires_after_hours` lapses, cannot then be approved, and the next proposal of it is decided afresh; only the proposer reports an outcome, and only for a decision that was auto-executed or approved. When the action's policy names a connector (`execute:`), the gateway carries it out instead: it records the dispatch, calls the connector once, and records the outcome itself ([PRODUCTION.md](PRODUCTION.md), section 7). A caller can read its own proposals and those it may approve.

### The decision layer

Three files describe a workflow, and three verifiers keep them honest. None of the verifiers uses a model, so all three run in CI.

| File | Declares | Verifier | What a failure means |
| --- | --- | --- | --- |
| `semantic-packs/*.yaml` | Each KPI as complete SQL, its golden value, tempting wrong queries, and `guards` (filters that must always apply to a table) | `tools/packs.py` | A definition, or the data, has drifted |
| `policies/*.yaml` | Each action: fields, limits, mode, approver roles, an example and scenarios | `tools/policies.py` | A scenario gets a different decision, or a limit is never exercised |
| `workflows/*.yaml` | One workflow: its agent and approver identities, the KPIs it reads, the actions it proposes, and its rehearsal | `tools/workflows.py` | The parts disagree, or the workflow would now propose or be decided differently on the practice warehouse |

The policy engine has no per-action code. An action is declared in YAML and evaluated in a fixed order: unknown action, malformed policy, role, undeclared fields, missing fields, field shape, `deny_if`, repeat of an earlier decision, limits, evidence, daily caps, then shadow mode. A string field may not carry control or invisible characters (a zero-width space makes two targets look alike to a person), and target fields are compared after Unicode normalisation and case folding, so `cmp-1005` is `CMP-1005`. A proposal the engine cannot decide is refused with `500 policy_error` and audited; nothing is authorised. A boolean a limit tests that the proposal leaves out is not taken as `false`: it cannot be shown to be inside the limit, so the proposal escalates. An action defined in two policy files is malformed, so neither definition applies.

Some figures in a proposal are facts the agent reports about the world, such as a campaign's budget cap, and a limit that divides by one is only as good as the figure. A field declared with `verify` is read again by the gateway: `verify.sql` runs as the warehouse's read-only role, in a read-only transaction with a five-second timeout, and a proposal whose figure differs by more than `tolerance_pct` (or that the warehouse cannot confirm) escalates. The campaign budget shift verifies `source_budget_usd` this way. The gateway passes the engine what the same identity proposed before, read from the ledger, so a repeat is recognised after a restart too. A malformed policy is answered with `DENY`, never ignored.

**Answers the gateway saw.** The gateway keeps the result of every answer that passes through it (`POST /api/chat/completions`: the SQL and the rows, after redaction) in the ledger, and returns its id in the `x-aoa-answer-id` header; `POST /certified {metric}` runs a pack metric's certified SQL as the read-only role and keeps that the same way. An action may declare `evidence.answers`: the certified metrics its decision rests on, and which answer column matches which proposal field. A proposal then cites the answers it rests on (`evidence_answers: {metric: answer id}`), and the engine escalates unless each cited answer is this agent's own, recent (`within_hours`), complete, has a row for the proposal's target, and agrees with the certified metric run now, row for row, within `tolerance_pct`. The cited answers' SQL is what the guards and `evidence.reads` are checked on. So the numbers an action rests on are ones the gateway saw come back, not ones the agent typed, and a model that redefined a window or a grain is caught by its result, not its wording.

`mode: shadow` computes the normal decision, returns `ESCALATE` instead of `AUTO_EXECUTE`, and records what it would have returned. `tools/autonomy.py` reads the ledger to report, per action, what ran unattended and how approvers ruled, and can re-decide the recorded proposals under a candidate policy directory without touching the live one. [WORKFLOWS.md](WORKFLOWS.md) is the guide to using all of this.

### Guardrails at a glance

| Guardrail | Where | Behaviour |
| --- | --- | --- |
| Identity | `mcp-gateway/guardrails.py` | See the trust model above |
| Budget | `BudgetLedger` | Sliding window per identity: all tool calls, a lower cap on questions (each runs a multi-step model agent), and a separate cap on proposals (`AOA_MAX_PROPOSALS_PER_WINDOW`), each of which is written to the ledger. Bodies sent to the gateway's own routes are limited to 256 KB. Protocol traffic (`initialize`, `tools/list`) is free. Over-budget MCP calls are answered in-protocol so the model sees the reason |
| Surface | `app.py` | Optional MCP tool allow-list; REST limited to read routes |
| Redaction | `LineRedactor` | E-mail addresses masked in every proxied response, safe across chunk boundaries. A backstop, not the primary control |
| Policy | `mcp-gateway/policy.py` | `AUTO_EXECUTE` / `ESCALATE` / `DENY` for actions declared in YAML: field shape, invalid combinations, per-action and percentage limits, daily totals and counts, repeats of an earlier decision, evidence and certified-rule checks, shadow mode |
| Ledger | `mcp-gateway/ledger.py` | Append-only record of every proposal, ruling and outcome, and the policy engine's memory of what was already decided. Enforces who may approve and who may report an outcome. E-mail addresses inside a proposal's fields, evidence SQL and reasons are masked before it is recorded, and only declared fields are kept. Repeats are matched on keyed fingerprints of the fields (the key, `decisions.key`, stays beside the ledger), so a target that is an e-mail address is still recognised |
| Audit | `var/audit/audit.jsonl` | One JSON line per decision with identity, route, tools, outcome, reasons and policy hash, and the trace id of the agent run it belongs to. Never tokens or request bodies |
| Telemetry | `mcp-gateway/telemetry.py` | OpenTelemetry spans and metrics over OTLP/HTTP, only when a collector is named: a span per request with identity, role and decision, counters for requests, refusals, proposals, rulings and outcomes. Never parameters, evidence or reasons ([PRODUCTION.md](PRODUCTION.md), section 6) |

### Model gate

Every model call from upstream's backend and ingestion service goes through `aoa-model-gate`; the overlay points all four model endpoints (reasoning, non-reasoning, embedding, rerank) at it. It exists because of what the free build.nvidia.com tier does under load, measured against a real key:

- about 40 requests per minute are accepted; a burst above that is refused with `429` and the key stays refused for a while
- upstream fans calls out in parallel (PII classification, compilation), its client library tries up to three request formats per structured call, and its own retries back off for only a few seconds

Unpaced, the first ingest after adding a key failed most PII classifications within seconds. The gate shares one token bucket across every caller (`AOA_MODEL_RPM`, default 35), waits out any `429` that still arrives instead of returning it, and reports counts through `.\scripts\stack.ps1 models`, including the tokens the provider reported per model; with a collector named it also exports a span per model call and the same counts as metrics. It holds no credentials. The overlay also lowers upstream's fan-out and raises its per-call timeout so a queued call is not abandoned.

### Keeping answers on the certified definitions

Registering certified SQL as SQL attributes is necessary but, measured here, not sufficient: the answering model paraphrases rather than copies, and one run dropped `deal_stg_cd = 'CLOSED_WON'`, counting forecast pipeline as revenue. Two layers address that:

- **Prevention.** The bootstrap publishes each pack's `conventions` and `guards` as an upstream custom prompt, which upstream places in the answering agent's system prompt as organization instructions.
- **Detection.** A pack's `guards` are machine-checkable: a query that reads a named table must filter it with named predicates. The policy engine parses every action's evidence SQL and escalates unless it is read-only, reads the tables the action declares (`evidence.reads`), and applies each required predicate as an `AND` condition of the `WHERE` (or the join's `ON`) of every query that reads the guarded table. A filter in a comment, in another case, or weakened by `OR` does not count. One form besides `WHERE` and `ON` is accepted: the predicates in the `FILTER (WHERE ...)` of every aggregate in a query's output (select list, `HAVING`, `QUALIFY`, `ORDER BY`), when everything else there is a `GROUP BY` key; an unfiltered aggregate, a window over unfiltered rows, a raw column or a subquery in the output undoes it. A model wrote that form in a live run. Otherwise the check is strict, so an equivalent but differently written filter escalates.

### Semantic packs and drift

A pack is the certified definition of each KPI as complete SQL, plus the value it must produce on the synthetic warehouse and the plausible-but-wrong queries it exists to prevent. `scripts/verify_packs.ps1` runs all three without any model. `scripts/bootstrap.ps1` registers the same SQL with Auto Ontology as SQL attributes so that agents retrieve it rather than compose their own.

Three checks follow a definition once it leaves the repository. On a warehouse that changes, the goldens are checked on a frozen copy (`AOA_FIXTURE_DATABASE`). `verify_packs.ps1 -Live` checks the live warehouse without goldens: every certified query runs and returns the columns its golden names, and every trap still differs. `verify_ontology.ps1` (`tools/ontology.py`) compares each certified KPI with the SQL attribute Auto Ontology holds, which someone may have edited in the web UI. When they differ, it runs both and reports whether today's numbers differ.

The warehouse is generated to make the wrong queries tempting: spend and conversions join on a shared key at different grains (fan-out), every deal is stored under two attribution models (double counting), pipeline rows carry forecast revenue, "overdue" is not a stored status, and terminated employees still have training rows.

### Known limits of the current build

- With the file ledger, budget counters are in the gateway's memory and reset on restart; with the Postgres ledger they are kept in the database and shared by every gateway. Daily policy totals are computed from the decision ledger, so they survive a restart and, with the Postgres ledger, are shared.
- Budgets count calls, not tokens or warehouse cost. The model gate counts tokens per model, but upstream sends no caller identity with its model calls, so they cannot be charged to the question or the identity that caused them.
- Redaction covers e-mail addresses only, by pattern. Names and other identifiers pass through.
- The registry's role vocabulary (`marketing_agent`, `people_ops_approver`, `interactive` and so on) is the gateway's own; upstream has only `admin` and `viewer`. Approvers named in a contract may rule with an API token or by signing in; the mapping is by e-mail address, not by identity-provider group.
- The decision ledger is a file read by one gateway process, or, with `AOA_LEDGER_STORE=postgres`, a database that several gateways share and can only append to. Every decision takes one global lock in that database.
- One kind of connector exists, a signed webhook, and the worked example's actions are dry runs; no real system of record has been connected. Approvals are made from the command line, on the gateway's approval page (`/approvals`, for approvers who sign in), or by another client holding a signed-in approver's session; none from a chat or ticketing tool.
- A repeated proposal is recognised per agent identity, by comparing the declared target fields after normalisation. Two different spellings of one thing that normalisation does not join (`CMP-1005` and `CMP1005`) are still two targets.
- For an action that declares `evidence.answers`, the figures are compared with the certified result, from answers the gateway kept. Only the columns the metric returns are compared: a proposal field that no answer column backs (an amount the agent computed from the answer, for example) is still the agent's. For an action without `evidence.answers`, the evidence check reads the SQL, not its result, and the SQL is supplied by the agent.

## Part 2: Taking the pattern to an enterprise stack

Nothing in this part is implemented or tested here, except where a row says "built". It is the intended direction, written so the local build can be walked into a design conversation.

### Principle: one owner per concern

| Concern | Owner in a lakehouse deployment | Role of this pattern |
| --- | --- | --- |
| Table storage | Open table format on object storage, so more than one engine can read it | None |
| Access control and data classification | The platform's catalog | Honour it: queries should run as the end user, not a shared service account |
| KPI definitions | The platform's native metric / semantic layer | Packs are *generated from* it and verified against it, never authored separately |
| Cross-source meaning, join paths, agent serving | Auto Ontology | Deployed alongside, read-only |
| Who may ask, how much, and what may be acted on | Gateway + policy files | This repository |

The risk to design against is two semantic layers that each define "ROAS". The rule above (packs mirror the platform's definitions and are checked for drift) is how this repository proposes to prevent it; the checking half exists today, the generating half does not.

### What changes from the local build

| Local build | Enterprise deployment |
| --- | --- |
| Synthetic Postgres warehouse | Auto Ontology connector to the real engine (upstream lists Databricks, Snowflake, BigQuery, Trino and others) |
| One `aoa_reader` role for every query | Per-user execution against the source so row and column rules apply to the asking user. Upstream has SSO federation hooks per connection; this needs validating per engine |
| API-token registry file | Workload identities issued by the organization's identity provider |
| In-memory call budgets | Shared store; ideally real cost signals from the model gateway and the warehouse |
| Approvals from the command line or the gateway's approval page | The organization's approval tool, calling the gateway's `/decisions` routes as the signed-in approver (the page is one such client) |
| Decision ledger in a file | The Postgres ledger (built: `AOA_LEDGER_STORE=postgres`), on a managed database with backups |
| Docker Compose on one machine, plain HTTP | Kubernetes, with TLS and NetworkPolicies in place of Compose's networks (built and run on a test cluster: [KUBERNETES.md](KUBERNETES.md)) |
| Simulated action | Action tools wrapping the system of record's own API |

### Analytics versus actions

Auto Ontology is a read-only question-answering layer over SQL sources. It is the right tool for "what is my team's onboarding completion rate" and the wrong tool for "book me three days of leave". For journeys such as hire-to-retire, where most requests are transactions against HR, IT and identity systems, the shape is:

- a concierge that knows who the employee is and routes each request
- action tools that wrap each system of record's official API, so that system's own approvals and audit trail apply
- a policy/document retrieval path for handbook and regional-rule questions
- Auto Ontology as the analytical component for reporting questions over a replicated warehouse, which is what `hr_gold` and `semantic-packs/employee_experience.yaml` model here

The gateway's policy engine is action-agnostic for this reason: an action is declared in a policy file with its fields and limits. The onboarding workflow in this repository is a first, small step in this direction. It proposes one kind of action, a ticket to the system that owns a backlog, and that action is simulated.
