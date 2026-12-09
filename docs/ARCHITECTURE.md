# Architecture

This document has two parts. [Part 1](#part-1-what-this-repository-runs) describes what the code in this repository does today. [Part 2](#part-2-taking-the-pattern-to-an-enterprise-stack) describes how the same pattern maps onto a larger enterprise data platform; that part is a proposal and is not exercised by the code here.

## Part 1: What this repository runs

### Components

```mermaid
flowchart TB
  subgraph clients["Callers"]
    human["Person in an MCP client<br/>(Claude Code, Cursor, Claude Desktop)"]
    agent["Headless agent<br/>(agents/marketing_diagnostic_agent.py)"]
    browser["Analyst / admin in a browser"]
  end

  subgraph accel["Accelerator (this repository)"]
    gw["Guardrail gateway<br/>identity · budget · surface · redaction · policy · audit"]
    pol[("policies/*.yaml")]
    packs[("semantic-packs/*.yaml<br/>certified KPI SQL + goldens")]
    seed["aoa-seed job"]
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
  be --> gate
  ing --> gate
  gate --> nim
```

Only two ports are published on the host, both bound to `127.0.0.1`: the web app and the gateway. Upstream's backend and ingestion ports are deliberately not published (upstream's own compose file publishes them): the backend trusts whatever `x-auto-ontology-user-id` it is sent, and the ingestion service has no authentication.

### The trust model

The identity that matters is the one upstream Auto Ontology has verified, never one a client asserts.

| Caller | Credential | How the gateway establishes identity |
| --- | --- | --- |
| Person in an MCP client | OAuth token from signing in to Auto Ontology | Asks Auto Ontology's UserInfo endpoint on each new token (cached 60 s) |
| Headless agent | Auto Ontology API token | Token fingerprint must be in the gateway's agent registry, which binds it to a named identity and policy role; token liveness is checked upstream |

On top of the credential, every request must carry `x-auto-ontology-user-id`, and its value must equal the verified identity. The header is treated as a declaration to be checked, not as proof:

- no credential → `401` with an OAuth challenge
- header missing → `401 identity_header_missing`
- header names someone else → `403 identity_mismatch` (audited as an impersonation attempt)
- the bootstrap admin, or any identity in `AOA_BLOCKED_IDENTITIES` → `403 identity_blocked`

The gateway strips the client's `x-auto-ontology-user-id` and any `x-agent-*` header before forwarding, so nothing a client sends can reach the layer that trusts that header.

Why API tokens need a registry: upstream resolves an API token to its owner's full permissions and offers no endpoint that tells a proxy who that owner is. Requiring registration means an agent can only ever act as the low-privilege account that was created for it.

### Request flows

**Interactive (MCP).** An MCP client connects to `<gateway>/mcp`, receives a `401` naming the gateway's resource metadata, discovers Auto Ontology as the authorization server, and sends the user through Auto Ontology's normal login. The gateway relays upstream's metadata but rewrites the authorization-server address from the in-network name to the browser-reachable one. After sign-in each `tools/call` is identity-checked, budget-charged and forwarded; the response streams back with e-mail addresses masked.

**Headless (REST).** The MCP server only accepts interactive sign-in, so unattended agents use the same question endpoint the web UI uses, `POST /api/chat/completions`, through the gateway. The REST surface is an allow-list of read operations; anything else is `403 route_not_exposed`.

**Acting.** An agent never executes an action on its own authority:

```mermaid
sequenceDiagram
  participant A as Agent
  participant G as Gateway
  participant O as Auto Ontology
  participant H as Human approver
  A->>G: question (as the agent's own identity)
  G->>O: forwarded if identity + budget pass
  O-->>A: answer, SQL, rows (PII masked)
  A->>G: POST /policy/evaluate {action, params, evidence_sql}
  Note over G: deterministic rules from policies/*.yaml
  alt inside every bound
    G-->>A: AUTO_EXECUTE (decision id, policy hash)
    A->>A: carry out action (simulated here)
  else outside a bound
    G-->>A: ESCALATE (reasons, approver group)
    A->>H: queue for approval
  else not permitted
    G-->>A: DENY
  end
```

### Guardrails at a glance

| Guardrail | Where | Behaviour |
| --- | --- | --- |
| Identity | `mcp-gateway/guardrails.py` | See the trust model above |
| Budget | `BudgetLedger` | Sliding window per identity: all tool calls, and a lower cap on questions (each runs a multi-step model agent). Protocol traffic (`initialize`, `tools/list`) is free. Over-budget MCP calls are answered in-protocol so the model sees the reason |
| Surface | `app.py` | Optional MCP tool allow-list; REST limited to read routes |
| Redaction | `LineRedactor` | E-mail addresses masked in every proxied response, safe across chunk boundaries. A backstop, not the primary control |
| Policy | `mcp-gateway/policy.py` | `AUTO_EXECUTE` / `ESCALATE` / `DENY` from YAML thresholds; per-action, percentage, daily-cumulative, confidence, evidence, certified-rule and PII-segment checks |
| Audit | `var/audit/audit.jsonl` | One JSON line per decision with identity, route, tools, outcome, reasons and policy hash. Never tokens or request bodies |

### Model gate

Every model call from upstream's backend and ingestion service goes through `aoa-model-gate`; the overlay points all four model endpoints (reasoning, non-reasoning, embedding, rerank) at it. It exists because of what the free build.nvidia.com tier does under load, measured against a real key:

- about 40 requests per minute are accepted; a burst above that is refused with `429` and the key stays refused for a while
- upstream fans calls out in parallel (PII classification, compilation), its client library tries up to three request formats per structured call, and its own retries back off for only a few seconds

Unpaced, the first ingest after adding a key failed most PII classifications within seconds. The gate shares one token bucket across every caller (`AOA_MODEL_RPM`, default 35), waits out any `429` that still arrives instead of returning it, and reports counts through `.\scripts\stack.ps1 models`. It holds no credentials. The overlay also lowers upstream's fan-out and raises its per-call timeout so a queued call is not abandoned.

### Keeping answers on the certified definitions

Registering certified SQL as SQL attributes is necessary but, measured here, not sufficient: the answering model paraphrases rather than copies, and one run dropped `deal_stg_cd = 'CLOSED_WON'`, counting forecast pipeline as revenue. Two layers address that:

- **Prevention.** The bootstrap publishes each pack's `conventions` and `guards` as an upstream custom prompt, which upstream places in the answering agent's system prompt as organization instructions.
- **Detection.** A pack's `guards` are machine-checkable: SQL that reads a named table must contain named predicates. The policy engine checks every action's evidence SQL against them and escalates on a miss, naming the rule. The check is textual and strict, so an equivalent but differently written filter also escalates.

### Semantic packs and drift

A pack is the certified definition of each KPI as complete SQL, plus the value it must produce on the synthetic warehouse and the plausible-but-wrong queries it exists to prevent. `scripts/verify_packs.ps1` runs all three without any model. `scripts/bootstrap.ps1` registers the same SQL with Auto Ontology as SQL attributes so that agents retrieve it rather than compose their own.

The warehouse is generated to make the wrong queries tempting: spend and conversions join on a shared key at different grains (fan-out), every deal is stored under two attribution models (double counting), pipeline rows carry forecast revenue, "overdue" is not a stored status, and terminated employees still have training rows.

### Known limits of the current build

- Budget counters and the policy engine's daily totals are in memory, in one process. They reset on restart and are not shared between replicas.
- Budgets count calls, not tokens or warehouse cost. Upstream does not report token usage per question.
- Redaction covers e-mail addresses only, by pattern. Names and other identifiers pass through.
- The agent registry holds one agent. Its role vocabulary (`marketing_agent`, `interactive`) is the gateway's own; upstream has only `admin` and `viewer`.
- Action execution is simulated. There is no approval UI: escalations are appended to a file.

## Part 2: Taking the pattern to an enterprise stack

Nothing in this part is implemented or tested here. It is the intended direction, written so the local build can be walked into a design conversation.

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
| In-memory budgets | Shared store; ideally real cost signals from the model gateway and the warehouse |
| File-based escalation queue | The organization's approval workflow |
| Simulated action | Action tools wrapping the system of record's own API |

### Analytics versus actions

Auto Ontology is a read-only question-answering layer over SQL sources. It is the right tool for "what is my team's onboarding completion rate" and the wrong tool for "book me three days of leave". For journeys such as hire-to-retire, where most requests are transactions against HR, IT and identity systems, the shape is:

- a concierge that knows who the employee is and routes each request
- action tools that wrap each system of record's official API, so that system's own approvals and audit trail apply
- a policy/document retrieval path for handbook and regional-rule questions
- Auto Ontology as the analytical component for reporting questions over a replicated warehouse, which is what `hr_gold` and `semantic-packs/employee_experience.yaml` model here

The gateway's policy engine is written to be action-agnostic for this reason: an action is a named kind with required fields and bounds.
