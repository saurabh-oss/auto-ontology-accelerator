# Gap analysis and roadmap

The first version of this repository was scaffolded from a design conversation before anyone had read the upstream code. This page records where that scaffold and the upstream project disagreed, what has been corrected, and what is still open. It is kept so that the reasoning behind the current design is not lost and so that open items are not mistaken for finished ones.

Upstream facts below were checked against `NVIDIA/auto-ontology` at the commit in [`upstream.lock`](../upstream.lock).

## 1. Scaffold assumptions that upstream contradicts

| # | The scaffold assumed | What upstream actually does | Resolution |
| --- | --- | --- | --- |
| 1 | Upstream's compose file starts an MCP server on port 3003 | It ships an MCP package and image but does not compose it; its compose starts Postgres, pgAdmin, backend, ingestion, two migration jobs and the web app | The overlay adds the MCP service, built from upstream's own `mcp/` |
| 2 | `x-auto-ontology-user-id` is how a caller identifies itself to MCP | It is an internal header the web app sets for the backend, which trusts it blindly. MCP identity comes from an OAuth sign-in | Gateway verifies identity against upstream and treats the header as a declaration that must match. See [ARCHITECTURE.md](ARCHITECTURE.md#the-trust-model) |
| 3 | A gateway that requires the header "enforces identity passthrough" | The original proxy accepted any value, so anyone could claim to be anyone; with enforcement off it forwarded `anonymous@local` | Rewritten; anonymous, mismatched and admin identities are refused and audited |
| 4 | The MCP response is JSON | MCP streamable HTTP answers with server-sent events and session headers; the original proxy called `.json()` on it and dropped headers, so no MCP client could have completed a handshake | Streaming pass-through that preserves status and headers |
| 5 | OAuth discovery needs nothing from a proxy | Clients fetch resource metadata from the MCP origin and are sent to the authorization server it names; behind a proxy that is an in-network address a browser cannot reach | Gateway relays the metadata and rewrites the authorization-server address |
| 6 | A 3-line `.env` is enough | Upstream requires about fifteen settings, including `AUTH_SECRET`, `APP_URL`, Postgres settings, a source connection string and explicit embedding/rerank models; containers also read `.env` from inside the upstream folder | Complete `.env.example`; setup generates secrets; overlay redirects `env_file` so nothing is written inside `upstream/` |
| 7 | Semantic packs can be imported through Settings → Import / Export | Upstream imports its own model format or Apache Ossie YAML, not the invented pack format | Packs are applied through the public SQL-attribute API by the bootstrap. Ossie export of packs is open (item R4) |
| 8 | Tools are `retrieve`, `run_sql`, `submit` | Those are the answering agent's internal steps. The MCP tools are `ask_question`, `check_answerable`, `check_readiness`, `search_terms`, `get_term`, and four more | Docs and the tool-budget logic use the real names |
| 9 | Agents can be given roles such as `marketing_analyst` by header | Upstream has exactly two roles, `admin` and `viewer` | Client-sent role headers are stripped. Policy roles are assigned by the gateway's agent registry |
| 10 | Synthetic data loads into the `postgres` database with the superuser | Upstream keeps its own state in the `auto_ontology` database and reaches sources through connections | Separate `enterprise_dw` database, reached with a `SELECT`-only role |
| 11 | A connection string in `.env` is equivalent to a connection added in the UI | Upstream reads one or the other, and its `check_readiness` tool only recognises managed connections, so an env-only setup always reports "no database connection" | Bootstrap registers every warehouse in `sources.yaml` as a managed connection, testing it first; `CONNECTION_STRINGS` is left empty |

## 2. Defects in the scaffold itself

| Area | Problem | Status |
| --- | --- | --- |
| KPI packs | `TrueROAS` referenced an undefined alias; `BudgetUtilizationPct` referenced another metric by name, which is not SQL; CAC was promised in the README and never defined | Fixed: every metric is complete SQL, verified against golden values |
| Synthetic data | 4 campaigns, 8 spend rows, 3 employees: too small to show fan-out or to make a diagnostic meaningful; hard-coded dates that go stale | Fixed: about 24,000 rows, deterministic, dates relative to today, seeded incidents |
| Data loading | Piped through PowerShell 5.1, which re-encodes text and can corrupt non-ASCII SQL; a separate manual step | Fixed: one-shot container job, runs automatically on `up` |
| FinOps | Counter incremented on every HTTP request including handshakes, never reset, and `MAX_AUTONOMOUS_BUDGET_SHIFT_USD` was read and never used | Fixed: sliding window on real tool calls; action thresholds moved to `policies/` and enforced |
| PII | README claimed the gateway masks PII; no such code existed | Fixed for e-mail addresses; see limits below |
| Agent | Printed hard-coded "results"; never called MCP; enforced its own threshold in its own code | Fixed: queries through the gateway as a non-admin identity, policy decided by the gateway |
| Ports | Fixed host ports 3000/3001/3002/5432/8080 collide with common local services, and upstream publishes the unauthenticated backend ports | Fixed: free ports chosen at setup, loopback-only, backend ports unpublished |
| Reproducibility | `git pull` of upstream's moving `main`; exact-pinned Python packages with no wheels for current Python | Fixed: upstream pinned by commit; Python packages pinned exactly, with hashes, compiled from bounded ranges; tools run in a container |
| Model quota | Upstream defaults to parallel model calls with short retries; on the free tier the first ingest after adding a key had most PII classifications fail with `429` within seconds | Fixed: `aoa-model-gate` paces all model traffic under the quota and retries `429`s |
| Bootstrap | Re-running the bootstrap re-enabled compilation, which restarts a full run; KPI terms were looked up by name, but compilation names terms itself ("Account Master", "Conversion Event") | Fixed: compilation is enabled only when off; KPIs attach to the term that represents their table |
| Stale data | The warehouse ends on the day it was generated, so "trailing 14 days" KPIs drift as the calendar moves; two weeks later the drift check failed three KPIs | Fixed: the seed job regenerates a warehouse that no longer ends yesterday (same numbers, shifted) |
| Agent | Upstream returns result rows as a list of JSON strings; the agent discarded them and saw no findings | Fixed |
| Windows checkout | Git for Windows converts LF to CRLF by default. Upstream's images embed shell scripts, so a default clone builds images whose containers exit with `entrypoint.sh: No such file or directory` | Fixed: setup clones upstream with `core.autocrlf=false` and repairs an existing clone |
| Actions | Each action was a hand-written Python function in the gateway, so a second workflow meant changing gateway code; thresholds had no tests of their own | Fixed: actions are declared in `policies/*.yaml` with scenarios, verified by `tools/policies.py` |
| Approvals | Escalations were appended to a file that nothing read | Fixed at the gateway: a decision ledger with approver roles. See R9 for what remains |
| Repeats | A repeated proposal was not recognised. Running the marketing agent twice in a day carried out the same $4,357 shift twice, and each run of the onboarding agent added four more requests to the approver's queue. This happened here | Fixed: each action declares what makes two proposals the same (`duplicate:`), and the gateway decides it once, from its ledger. See R9d for what remains |
| Repository hygiene | No license, no `.gitignore` (so `.env` would have been committed), no tests | Fixed: Apache-2.0, NOTICE, ignore rules, gateway test suite, pack verifier |
| Naming | Sample data and docs named a real company and used look-alike e-mail domains | Fixed: fictional company, reserved `.example` domains |
| Agent isolation | Agents ran in the operator's tools container, which held `.env` (the admin and database passwords), every token including the approvers', the repository read-write (registry, policies, ledger) and a route to upstream's backend, which trusts the identity header. A compromised agent could have approved its own escalation | Fixed: agents run in `aoa-agent`, on an internal network that reaches only the gateway and the warehouse, with a read-only filesystem and only their own token. Found in a security review |
| Evidence check | The check was a text search: `SELECT 1` passed (no guarded table named), and so did certified filters placed in a comment, written in another case, or weakened by `OR` | Fixed: evidence is parsed; it must be read-only queries that read the tables the action declares under `evidence.reads`, and every query that reads a guarded table must apply each required filter as an `AND` condition. Found in a security review |
| Administrators | Administrators were kept out of agent traffic only by matching the bootstrap admin's e-mail, so any other upstream administrator got through, as did a sign-in that did not reveal an e-mail | Fixed: the gateway asks upstream whether each credential belongs to an administrator and refuses it if so, and refuses a sign-in without an e-mail. Found in a security review |
| Repeats and proposals | A repeat went unrecognised when its target was written with a zero-width space, and a target that is an e-mail address never matched, because the ledger stores it redacted. `differ` compared case-sensitively. Undeclared fields were accepted and recorded, proposals were unmetered and unbounded in size, and an integer too large for a float gave an unrecorded server error | Fixed: invisible characters are refused, targets are compared after normalisation and case folding and matched on keyed fingerprints, undeclared fields are refused and never recorded, proposals have their own budget and a size limit, and an oversized number is denied and recorded. Found in a security review |
| Agent-reported facts | A missing restricted-data flag counted as "no"; reporting an action `failed` freed it to run unattended again; the source budget a percentage limit divides by was whatever the agent said | Fixed: an unanswered flag escalates; a retry after a reported failure goes to a human; the budget is read from the warehouse by the gateway (`verify`). Other figures an agent reports remain its own (R9b). Found in a security review |
| Policy files | An action defined in two policy files was silently replaced by the later one | Fixed: neither applies; the action is reported malformed and denied. Found in a security review |
| Secrets and supply chain | `var/secrets` kept each account's password beside its token, readable by anyone on the machine, with a stale duplicate; the tools and agent image ran as root; GitHub Actions, base images and Python packages were not pinned exactly; `GET /policy` showed every limit to every caller | Fixed: tokens only, owner-only files, passwords set once through the admin API when a token is minted; the image runs as an unprivileged user; actions pinned by commit, images by digest, packages by hash; limits shown only to approvers. Found in a security review |
| Credentials | With two credential headers, the gateway verified one and could forward another, and a session cookie was forwarded, which upstream prefers to a token | Fixed: more than one credential is refused; only the verified one is forwarded, and cookies are dropped. Found in a security review |
| Daily totals | The total a daily limit counts was kept in the gateway's memory: a restart set it to zero, and a second gateway kept its own | Fixed: the total is computed from the ledger on every decision, so it survives a restart and, with the Postgres ledger, is shared |

## 3. Open items

Ordered by how much each one limits what the repository can honestly claim.

**R1. Answers drift from certified definitions in ways the guards cannot see.** With a free key the full loop works, and with the conventions prompt the agent's answers matched the certified SQL. But the model still paraphrases: one run defined the "prior period" as the 14 days before the trailing window instead of all earlier history, giving a prior ROAS of 2.26 against the certified 4.05. It happened again in a full live run on 10 December 2026 (`run_agent.ps1 -Workflow marketing_budget_guard` in `ontology` mode, 5 minutes 41 seconds for three questions): the same 2.26 against 4.05, every certified filter present, the guard passed, and the shift that ran unattended was $4,276.77 where certified SQL gives $4,357.08. The written limits still stopped the larger $29,117.01 shift. The output is in `video-kit/semantic-layer/terminal/b04-agent-asks-ontology.txt`. Guards check required filters, not windows or grain. Options: a guard form for time windows, or comparing an answer's result with the certified attribute's result before acting.

**R1b. A fluent answer can be incomplete.** Asked in the chat for the campaigns with the highest ROAS and the ones over their budget cap, the model answered in 86 seconds with the certified filters in place and correct ROAS figures, but a budget column of zeros and without the one campaign over its cap (CMP-1016, 117.4%), which `LIMIT 10` cut off. Nothing in this project checks an answer that no action rests on; a person reading the SQL would see it, an agent might not. The check is in `video-kit/semantic-layer/terminal/b08-chat-answer-check.txt`.

**R1a. Answering is not deterministic.** The same question occasionally returns no SQL. The agent asks once more and otherwise stops without acting.

**R2. Per-user data access.** Every query runs as the single `aoa_reader` role, so row- and column-level rules in the source cannot differ by user. Upstream's roles gate features, not data. For sensitive domains such as HR this is the main gap between demo and production. Upstream has zones and per-connection SSO federation hooks that need evaluating.

**R3. MCP through the gateway with desktop clients.** The path is proven with a scripted client (`tools/mcp_smoke.py`: discovery, dynamic registration, PKCE, `initialize`, `tools/list`, a tool call). Claude Code, Cursor and Claude Desktop have not been pointed at the gateway yet; each has its own expectations of OAuth discovery and long-lived streams.

**R4. Single source of truth for KPI definitions.** Packs are hand-written. The intended direction is to generate them from the platform's governed metric layer and to export them as Apache Ossie YAML, the interchange format upstream supports.

**R5. Real cost budgets.** Budgets count calls. The model gate sees every model request and could attribute tokens per question, but does not yet. Token and warehouse-credit accounting need signals upstream does not expose per question today.

**R6. Shared state, in part.** The decision ledger can be kept in Postgres (`AOA_LEDGER_STORE=postgres`), where several gateways share it and can only append to it, and daily policy totals are now computed from the ledger, so they are shared and survive a restart ([PRODUCTION.md](PRODUCTION.md), section 4). Still in each gateway's memory: the budgets on calls, questions and proposals (behind two gateways a caller gets each twice) and the short-lived cache of verified identities (harmless, but each gateway asks upstream separately). The Postgres ledger has run live on two temporary gateways and in the test suite; the stack here still uses the file, and no load test has been run. Every decision takes one global lock in the database, which bounds how many decisions per second all gateways together can make.

**R7. Broader redaction.** Only e-mail patterns are masked at the gateway. Upstream's PII tags are not yet used to drive masking.

**R7a. PII tagging quality on the default model.** With the model gate's token floor, upstream's classifier ran on 57 of 64 warehouse columns, and 7 fell back to manual review. It tagged all five genuinely personal columns (names and e-mail addresses), plus employee identifiers and HR dates (defensible), plus clear false positives such as budget caps, product-line codes and task statuses. It errs towards over-tagging, which is the safe direction, but tags need review before they drive masking.

**R8. Hire-to-retire concierge.** The analytical side exists (`hr_gold`, the employee-experience pack), and one people-operations workflow is built: the onboarding unblocker, which proposes a ticket to the system that owns a backlog of overdue tasks. Its action is simulated. A routing agent, action tools for individual HR and IT systems, and actions that concern a named employee are not built.

**R9. Approvals: built at the gateway, not yet connected to anything people use.** Escalations are recorded in the gateway's decision ledger. An approver with the right role rules on them through the gateway, and the agent then carries out what was approved. What is open:

- *One live approval has been made, and no live rejection.* A person approved one onboarding ticket and the agent carried it out. Rejection, and the refusal of a ruling from the wrong role or from the proposer, have been exercised only in the test suite.
- *Approvers can sign in, but there is nothing to sign in to.* The gateway accepts a ruling from a person signed in to Auto Ontology (or through its single sign-on) whose address a contract names as an approver ([PRODUCTION.md](PRODUCTION.md), section 5), and `token: false` spares them an API token. There is no approval screen, and `approve.ps1` still uses API tokens, so a signed-in approver needs a client holding their session token. That path is covered by the test suite; a live ruling from a session has not been made. Ruling from a chat or ticketing tool is not built.
- *Groups from an identity provider cannot become roles.* Upstream's sign-in reports an address, a name and an id, not groups, and its group list is readable only by administrators, which the gateway must never be. Roles therefore come from the contracts, by address. Mapping groups needs upstream to report them, or a directory lookup of the gateway's own.
- *No expiry or reminders.* An escalation waits for ever.
- *One approver is enough.* There is no rule requiring two people for larger actions.

**R9a. The scorecard has little history.** Shadow mode, the scorecard and replay work on the ledger, but the ledger here holds a handful of proposals from the sample runs. The claim that a record of rulings is good evidence for widening a limit is a design position; it has not been tested over weeks of real proposals.

**R9b. Evidence is supplied by the agent.** Fields declared with `verify` (today: a shift's source budget) are read from the warehouse by the gateway itself; everything else below still holds for the rest. The gateway checks the evidence SQL an agent attaches (parsed: read-only, reads the action's declared tables, applies the certified filters); it does not obtain or run that SQL itself, so it checks what the SQL reads and filters, not the number it produces. An honest agent sends the SQL its answer came from. Binding a proposal to an answer the gateway itself saw pass through would close this, and is not built.

**R9d. Repeats are recognised, within limits.** The same action on the same target is now decided once (see the table above). What that does not cover:

- *Per agent identity.* Two different agents proposing the same shift are not recognised as a repeat of each other.
- *The target is compared as text.* `duplicate.same` should name ids and codes. `CMP-1005` and `cmp-1005 ` match; two spellings of a free-text name do not.
- *A repeat of a waiting request keeps the first proposal's numbers.* If the backlog has grown from 11 to 14 since, the approver still sees 11. The repeat itself is in the audit log, and the ledger counts how often it was asked for.
- *A crash between authorisation and execution blocks a retry for the window.* An action that was authorised with no outcome reported counts as done. Reporting `failed` allows a retry, which a human decides.

**R9c. Actions are simulated.** Both sample workflows "carry out" an action by writing a line to a file. No system of record has been changed by this project.

**R10. Observability.** Structured audit lines exist; OpenTelemetry traces and metrics do not.

**R11. Non-Windows helper scripts.** The compose overlay and containers are platform-neutral; the convenience scripts are PowerShell only, `init_content.ps1` included. On a Linux host, `aoa-var-init` hands the `var/` directories to the containers' users (10001 and 10003), so the host user then needs `sudo` to read the secret files directly.

**R13. The accelerator's own warehouse reads are PostgreSQL only.** Auto Ontology connects to any warehouse it supports, and the bootstrap registers any of them from `sources.yaml` (only PostgreSQL has been run). But three parts read a warehouse themselves, with a PostgreSQL driver: the pack verifier, the gateway's `verify` lookups, and the agents' certified-SQL mode with the workflow rehearsal. On another warehouse the verifier cannot run your packs, a `verify` field escalates every proposal that relies on it (safe, but nothing runs unattended), and agents must ask Auto Ontology. The agents' network also reaches only the stack's own Postgres. On data that moves, goldens are checked on a frozen copy (`AOA_FIXTURE_DATABASE`), the live warehouse with `verify_packs.ps1 -Live` (queries run, columns, traps), and Auto Ontology's copy of each definition with `verify_ontology.ps1`; all three read PostgreSQL only, and refreshing the copy is left to you. `-Live` cannot tell a number that moved with the data from one that moved because a source table changed meaning. See [PRODUCTION.md](PRODUCTION.md).

**R14. Deployment.** One machine, Docker Compose, plain HTTP on loopback. There are no Kubernetes manifests or TLS for the gateway and model gate, and the bootstrap reads secrets from `.env` rather than a secrets manager (upstream supports HashiCorp Vault for its own connection credentials). The content directory (`AOA_CONTENT_DIR`) and the optional demo data (`AOA_DEMO_DATA`) are the first steps; see [PRODUCTION.md](PRODUCTION.md).

**R12. Integration tests in CI.** CI runs the gateway and model-gate tests (the Postgres ledger's among them, on a Postgres service), the pack drift check, the policy scenarios and the workflow rehearsals. Nothing in CI starts upstream or the gateway as a service, so the bootstrap, the MCP smoke test, the command-line approval tool and the agents' live path are only run by hand.

## 4. Claims from the original research that still need checking

The design conversation that led to this repository contained statements about third-party products that this repository does not depend on and that have not been verified here. Treat them as leads, not facts, before repeating them:

- that a second Spark engine can read and write the same governed tables with no copy, and the stated limits of that federation
- that Auto Ontology "auto-generates 90%" of an ontology. Upstream makes no such claim; it publishes benchmark standings instead

Two have since been checked, for [ENTERPRISE_ADOPTION.md](ENTERPRISE_ADOPTION.md):

- **That a warehouse vendor's catalog exposes its metric definitions for Auto Ontology to ingest as certified KPIs.** Not directly. At the pinned commit, upstream's Databricks connector reads tables, views, columns, comments and declared keys from Unity Catalog and has no code for metric views. The route for metric definitions is the interchange format below.
- **The name and backing of the interchange standard.** It is Apache Ossie, the name Open Semantic Interchange took when it entered the Apache Incubator in June 2026. Upstream imports and exports it, and the Ossie converters repository has converters for Databricks metric views, Snowflake, dbt and others. This project has not run any of them.
