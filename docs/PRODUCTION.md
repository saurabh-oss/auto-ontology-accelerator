# Running it on your own content and data

This repository ships with a worked example: a synthetic warehouse, two KPI packs, two policy files, two workflows and their agents. This page is for a platform or data team that wants to run the same accelerator on its own definitions and its own warehouse, and needs to know what is ready for that and what is not.

The status has not changed: this is a proof of concept. It runs on one machine with Docker Compose, and on Kubernetes with a Helm chart ([KUBERNETES.md](KUBERNETES.md)). The sections below are written for Compose; on a cluster the content directory, warehouses and model provider work the same way, set through chart values instead of `.env`. What this page describes is implemented and has been run, unless a sentence says otherwise. The list of what is still needed before production is at the end, and in [GAPS.md](GAPS.md).

## The settings

| Setting in `.env` | Default | What it changes |
| --- | --- | --- |
| `AOA_CONTENT_DIR` | empty: this repository | Where packs, policies, workflows, agent modules and `sources.yaml` are read from |
| `AOA_DEMO_DATA` | `true` | `false` leaves out the synthetic warehouse (`docker-compose.demo.yml`) |
| `AOA_MODEL_UPSTREAM`, `AOA_MODEL_UPSTREAM_RETRIEVAL` | build.nvidia.com | Where the model gate sends model calls |
| `AOA_DW_KIND` | `postgres` | `databricks` makes the verifiers, the gateway's lookups and certified metrics read a Databricks SQL warehouse (section 2) |
| `AOA_FIXTURE_DATABASE` | empty | A frozen copy of your warehouse that goldens and rehearsals are checked on (section 2) |
| `AOA_LEDGER_STORE` | `file` | `postgres` keeps the decision ledger in a database that several gateways share (section 4) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | empty: no export | An OTLP/HTTP collector for the gateway's and model gate's traces and metrics (section 6) |
| `AOA_ACTION_*` | empty | Where a policy's connectors deliver: an approved action, or a notice of an escalation (section 7) |

## 1. Keep your content apart from the code

Your packs, policies and contracts are what decide what agents may do. They belong in a repository your data owners and business owners review, not in a fork of this one.

```powershell
.\scripts\init_content.ps1 C:\work\decision-content            # the layout, a README and a sources.yaml template
.\scripts\init_content.ps1 C:\work\decision-content -Example   # also copy the worked example to start from
```

Then add one line to `.env`:

```text
AOA_CONTENT_DIR=C:/work/decision-content
```

A relative path is read from this repository's root. `init_content.ps1` never overwrites a file that already exists.

| Path in the content directory | Holds | Checked by |
| --- | --- | --- |
| `sources.yaml` | The warehouses Auto Ontology reads | `bootstrap.ps1`, which tests each one before registering it |
| `semantic-packs/*.yaml` | Certified KPIs, goldens, traps, guards | `verify_packs.ps1` |
| `policies/*.yaml` | Declared actions, limits, approver roles, scenarios | `verify_policies.ps1` |
| `workflows/*.yaml` | One contract per workflow | `verify_workflows.ps1` |
| `agents/*.py` | One module per workflow, for the shared loop in this repository's `agents/runtime.py` | `verify_workflows.ps1` (rehearsal) |

Every script reads the content directory through `stack.ps1`, which hands it to Compose as an absolute path. Each container sees only the parts it needs:

| Container | Sees |
| --- | --- |
| `aoa-gateway` | `policies/` and `semantic-packs/`, read-only |
| `aoa-agent` | `agents/`, `workflows/` and `semantic-packs/`, read-only. Not `policies/`, not `sources.yaml`. The shared loop still comes from this repository |
| `aoa-tools` | The whole content directory, read-write (for the operator) |

The verifiers fail on a content directory that declares nothing. That is deliberate: an empty directory is much more often a wrong path than a real intention. The gateway reads policy files when they change, so a new policy takes effect without a restart. A new or moved content directory needs `.\scripts\stack.ps1 restart`.

**Verified here:** an example content directory outside the repository passed all three verifiers on a freshly generated warehouse (45 policy checks, 13 KPIs and 6 traps, 2 contracts). The marketing agent then ran from it end to end, through a gateway that read its policies from that directory. An empty directory failed each verifier with a message naming what is missing.

## 2. Point it at your warehouse

List each warehouse in the content directory's `sources.yaml`. The `connection` is handed to Auto Ontology as written, so it takes the fields of upstream's "Add connection" form for that type. Write secrets as `${NAME}` and put the value in `.env`:

```yaml
sources:
  - name: analytics warehouse
    connection:
      type: postgresql
      host: warehouse.internal.example
      port: "5432"
      database: analytics
      user: aoa_reader
      password: ${WAREHOUSE_READER_PASSWORD}
```

`.\scripts\bootstrap.ps1` registers each source that is not already registered. It compares type, host, port, database, account, warehouse and HTTP path. It tests each new connection through upstream first and stops at the first that fails. It never removes a connection: take one out in the web UI (**Settings → Connections**). A `${NAME}` that is not set in `.env` stops the bootstrap before anything is sent.

Set `AOA_DEMO_DATA=false` to leave the synthetic warehouse out. The stack then starts without the seed job, and `stack.ps1 reseed` refuses to run. A synthetic warehouse created earlier stays in the stack's Postgres volume, and its connection stays registered, until you remove them.

Use an account that can only read. Auto Ontology never needs to write to a source, and compilation runs profiling queries, so scope the account to the schemas you mean to model.

**Verified here:** with the worked example's `sources.yaml`, the bootstrap recognised the warehouse it had registered before and left it alone. A source with an unset `${NAME}`, and one whose host does not exist, each stopped the bootstrap before anything was registered (the second with upstream's own "Connection test failed"). Other connection types are passed to upstream unchanged; none has been run by this project.

### The accelerator's own reads: PostgreSQL or Databricks

Auto Ontology reads every source in `sources.yaml` itself. Three parts of the accelerator also read a warehouse directly, to run certified SQL: the pack verifier with the workflow rehearsal, the gateway (`verify` lookups and certified metrics served at `POST /certified`), and agents in `certified-sql` mode. They share one reader, `mcp-gateway/warehouse.py`, configured by the `AOA_DW_*` settings in `.env`:

| `AOA_DW_KIND` | Settings | What keeps it read-only |
| --- | --- | --- |
| `postgres` (default) | `AOA_DW_HOST`, `AOA_DW_PORT`, `AOA_DW_DATABASE`, `AOA_DW_READER_USER`, `AOA_DW_READER_PASSWORD` | The reader role's grants, and every session opened read-only with a statement timeout |
| `databricks` | `AOA_DW_DATABRICKS_HOST`, `AOA_DW_DATABRICKS_HTTP_PATH` (the SQL warehouse's HTTP path), `AOA_DW_DATABASE` (the Unity Catalog catalog), and a service principal's `AOA_DW_DATABRICKS_CLIENT_ID` and `AOA_DW_DATABRICKS_CLIENT_SECRET`, or `AOA_DW_DATABRICKS_TOKEN` | Only the principal's grants: the API has no read-only session |

On Databricks:

- **No driver.** Statements go to the SQL Statement Execution API (`POST /api/2.0/sql/statements`) over HTTPS. A statement still running after 50 seconds is cancelled. Parameters are sent as typed named parameters and never written into the SQL text. A result above the API's inline limit (25 MiB) fails, and so does a result link that points away from the workspace. A service principal's OAuth token is fetched once and reused until shortly before it expires.
- **Grant the principal reads and nothing else:** *Can use* on the SQL warehouse, then:

  ```sql
  GRANT USE CATALOG ON CATALOG analytics TO `<application-id>`;
  GRANT USE SCHEMA ON SCHEMA analytics.sales TO `<application-id>`;
  GRANT SELECT ON SCHEMA analytics.sales TO `<application-id>`;
  ```

- **Write packs and evidence in Databricks SQL.** The evidence guards parse SQL in the dialect of `AOA_DW_KIND` (set `AOA_SQL_DIALECT` to override it). Databricks identifiers are case-insensitive, so the guards also match an identifier in another case or in backticks.
- **`AOA_FIXTURE_DATABASE` names another catalog** for the frozen copy that goldens and rehearsals are checked on.
- **Agents read through the gateway.** Their network reaches only the gateway and the stack's own Postgres, and they are never given a Databricks credential. An agent gets a certified number from the gateway when it is a pack metric and the action names it in `evidence.answers`. A statement an agent would run itself stops it with a message that says so. In the worked example, the onboarding agent reads only pack metrics, while the marketing agent also runs its own `campaign_summary` statement, so on Databricks it would stop there. The rehearsal in `verify_workflows.ps1` runs in the operator's container and reads the warehouse directly.
- **Register the same warehouse with Auto Ontology** in `sources.yaml`, with the fields of upstream's Databricks connection:

  ```yaml
    - name: lakehouse
      connection:
        type: databricks
        host: dbc-1234abcd-5678.cloud.databricks.com
        http_path: /sql/1.0/warehouses/1234567890abcdef
        database: analytics
        password: ${DATABRICKS_TOKEN}
  ```

On Kubernetes, set `warehouse.kind: databricks` and `warehouse.databricks.{host, httpPath, credentialsSecret}` in the chart's values. The gateway then reads the credential's keys from that Secret.

Snowflake, BigQuery and other warehouses are not supported by these three parts yet. Write packs for them anyway: upstream's own SQL validation checks them when the bootstrap registers them. A policy field declared with `verify` then escalates every proposal that relies on it: that fails safe, but nothing runs unattended.

**Verified here:** the reader has tests against a fake Statement Execution API built from Databricks' API reference: typed values, catalog and warehouse id, parameters kept out of the SQL text, result chunks, failed and cancelled statements, refused credentials, one OAuth sign-in for many statements, and a result link to another host. The evidence guards have tests on Databricks SQL: backticked identifiers in another case, `current_date()`, `GROUP BY ALL` and three-part names. The chart renders with these values, and refuses to render without them. On PostgreSQL the same reader passed every verifier on the running stack. **Not run against a Databricks workspace.**

### Golden values on data that moves

The synthetic warehouse is deterministic, so its goldens are stable. Real data changes every day, and a golden computed on Monday fails on Tuesday. Three checks divide the work:

| Check | Reads | Catches |
| --- | --- | --- |
| `verify_packs.ps1` with `AOA_FIXTURE_DATABASE` set in `.env` | A frozen copy of your warehouse on the same server, readable by the reader role | A definition that no longer gives its golden value. The workflow rehearsal (`verify_workflows.ps1`) reads the same copy |
| `verify_packs.ps1 -Live` | The live warehouse | A certified query that no longer runs, or returns other columns than its golden names; a trap that now gives the certified answer. Goldens are not compared |
| `verify_ontology.ps1` | Auto Ontology and the live warehouse | A certified KPI whose SQL attribute in Auto Ontology is missing or is not the certified SQL (edited in the web UI, or a pack changed after the bootstrap registered it). It runs both queries and says whether today's numbers differ, and who last changed the attribute |

Refresh the fixture copy when you mean to, and record new goldens on it with `.\scripts\verify_packs.ps1 -Write`. A list of exceptions (campaigns over their cap) may rightly be empty on live data; `-Live` reads its columns from the query, not from its rows. The bootstrap never overwrites an attribute that exists, so to repair one that `verify_ontology.ps1` reports, delete it in the web UI and run `.\scripts\bootstrap.ps1`.

**Verified here:** on a fresh synthetic warehouse with every spend row then halved, the goldens failed five KPIs, `-Live` passed, and a frozen copy made before the change kept both the goldens and the rehearsal passing. After a spend column was renamed, `-Live` failed every KPI that reads it. Against the running stack, `verify_ontology.ps1` reported all 13 KPIs as held; pointed at a content copy whose True ROAS had lost its closed-won filter, it failed that KPI and showed both results (3.4273 from the attribute Auto Ontology holds, 4.8744 from the copy's SQL), and a change of white space alone passed.

## 3. Choose the model provider

The model gate forwards `/v1/chat/completions` and `/v1/embeddings` to `AOA_MODEL_UPSTREAM`. Any provider that serves those OpenAI-style routes can stand in: a self-hosted NIM, vLLM, or a hosted endpoint your agreements cover. Set the three model names in `.env` (`DEFAULT_MODELS_MODEL`, `EMBED_MODEL`, `RERANK_MODEL`) to models it serves, and its key in `DEFAULT_MODELS_API_KEY`. The bootstrap accepts any key that is not the placeholder.

Reranking is sent to `AOA_MODEL_UPSTREAM_RETRIEVAL` at `/v1/retrieval/<RERANK_MODEL>/reranking`, which is how NVIDIA's hosted reranker is addressed. A provider that does not serve that path needs a route of its own. On a paid or self-hosted endpoint, raise `AOA_MODEL_RPM`, or set it to `0` to stop pacing.

During compilation, column names and sampled values from your tables go into prompts. Send them only to an endpoint you may send that data to.

**Not run here:** only build.nvidia.com has been used. Other providers are expected to work from how the gate forwards requests, not from a test.

## 4. Keep the decision ledger in Postgres

By default the decision ledger is a file, `var/audit/decisions.jsonl`, that one gateway writes. Set `AOA_LEDGER_STORE=postgres` in `.env` and restart (`.\scripts\stack.ps1 up`) to keep it in a database instead:

- **Several gateways share it.** Each recognises a proposal another has decided, sees the same queue of escalations, and counts the same daily totals. Daily totals are computed from the ledger, with either store, so they also survive a restart.
- **The gateway can only add to it.** Its account (`aoa_ledger`) may read and insert; updating, deleting, truncating and dropping are refused by the database. Writes are serialised with an advisory lock, so every gateway reads events in the order they were committed.
- **The file is imported once.** On first start with an empty table, the gateway imports `decisions.jsonl` and its key (`decisions.key`, which fingerprints targets). The file is not changed and is no longer written.
- **If the database is unreachable, nothing is decided.** Proposals and rulings are refused with `ledger_unavailable` until it is back; the gateway reconnects by itself.

`setup.ps1` generates `AOA_LEDGER_PASSWORD` (it adds the setting to an existing `.env`, and reports only its name). The one-shot `aoa-ledger-init` service then creates the database, its two tables and the account in the stack's Postgres, using the server's admin password, which the gateway never gets. To keep the ledger on another server, set `AOA_LEDGER_HOST` (and `AOA_LEDGER_PORT`, `AOA_LEDGER_DATABASE`, `AOA_LEDGER_USER` if they differ), create the account (login, no other rights) and the database yourself, and run [`mcp-gateway/sql/ledger_schema.sql`](../mcp-gateway/sql/ledger_schema.sql) in it as an administrator of that server: `psql -d aoa_ledger -v role=aoa_ledger -f ledger_schema.sql`.

`.\scripts\autonomy.ps1` reads whichever store is set. `.\scripts\demo.ps1 reset` refuses to run on the Postgres ledger: it is append-only on purpose.

**Verified here:** in the test suite against a real Postgres (in CI as well): two ledgers share records, a write without the lock is shown to lose order, the account is refused every change but insert, the file is imported once, and a ledger reconnects after its connection is killed; two gateways on one database recognise each other's repeats, rulings and daily totals and write no file. Live, two temporary gateways on a database of their own in the stack's Postgres served the marketing agent: through the first, one shift ran unattended ($4,075.47) and one was escalated ($29,117.01), with the daily total read from the ledger; through the second, the same proposals were recognised as decided and as already waiting. The gateway's account was then refused `UPDATE`, `DELETE` and `TRUNCATE` on that database. A copy of this machine's file ledger (11 events, 6 decisions) imported into a fresh database as identical records, once, and `autonomy.ps1` printed the same scorecard from either store. The running stack still uses the file.

**Call budgets are shared too.** With the Postgres store, the budgets on tool calls, questions and proposals are kept in a table of their own (`budget_charges`), so behind two gateways a caller still gets each budget once. Each charge takes a lock for that caller and meter, counts the window and records the call; the gateway's account may delete only old rows of that table. If the database cannot be reached, calls are refused with `budget_unavailable` rather than let through uncounted. With the file store, budgets stay in the one gateway's memory. The short-lived cache of verified identities is still kept per gateway (R6 in [GAPS.md](GAPS.md)).

**Verified for budgets:** in the test suite against a real Postgres (in CI as well): two gateways on one database share one budget, four gateways charging 24 calls at once against a budget of ten let exactly ten through, and the gateway's account may delete budget rows but is refused deleting a ledger event. Not run live: the stack here uses the file store.

## 5. Let approvers sign in

An approver named in a workflow contract can rule by signing in to Auto Ontology, instead of holding an API token. Upstream's sign-in is its own accounts, or single sign-on that you configure under its **Settings → Single Sign-On** (not run by this project). The gateway asks upstream who a session belongs to; it learns an e-mail address and nothing about groups. So the role comes from the contracts: the bootstrap writes each approver's address and role to `var/registry/people.json`, and the gateway reads that file again when it changes.

```yaml
approvers:
  - identity: ops.approver@example.com
    role: marketing_ops_approver
    token: false          # rules by signing in only: no account or API token is made for them
```

Without `token: false` the bootstrap also creates the account and token that `approve.ps1` uses, as before. With it, the person needs an account in Auto Ontology (or single sign-on) with that address; an administrator account is refused, as everywhere.

The file can only give a signed-in person a role that approves some action and proposes none, so a person signing in can never act as an agent. A role that proposes is ignored with a warning, and an unreadable file gives nobody a role. `verify_workflows.ps1` fails a contract whose approver role also proposes.

Groups from your identity provider cannot be mapped to roles: upstream's sign-in does not report groups, its group list is readable only by administrators, and the gateway holds no administrator credential.

### The approval page

The gateway serves a page at `/approvals` on its public address (here `http://localhost:8082/approvals`; on Kubernetes `https://<gateway host>/approvals`). An approver opens it and signs in with Auto Ontology. The gateway sends the browser to upstream's sign-in and consent pages, as an MCP client would, and exchanges the code upstream sends back (authorization code with PKCE). The gateway registers itself as an OAuth client of upstream on its first sign-in, and needs no setting.

The page lists what waits for the person's role, oldest first. For each escalation it shows:

- the agent's reason, and why the policy sent it to a person;
- the figures, the evidence SQL and any cited answers;
- when it expires, and how many approvals it still needs.

The person approves or rejects it, with an optional note. The ruling goes through the same checks as `POST /decisions/<id>/resolve` and is recorded under their address and role. A second tab shows what has been ruled on or has expired.

![The approval page: an escalated budget shift with the reasons, the figures and Approve / Reject](images/approvals-queue.png)

What the page holds and accepts:

- **Where the session lives.** The session token stays in an `HttpOnly`, `SameSite=Strict` cookie scoped to `/approvals`, which the page's script cannot read. Only the page's own routes accept it: no other route of the gateway treats a cookie as a credential.
- **Checks on every request.** Every request still declares the person's address in `x-auto-ontology-user-id` and is verified like any other caller:
  - an administrator is refused at sign-in;
  - the role comes from `people.json`, as above;
  - a ruling must come from the page itself, as same-origin JSON.
- **What the page runs.** The page runs only its own script, under a strict content security policy, and puts every value on the page as text.
- **Consent at every sign-in.** Each sign-in shows upstream's consent screen. It reads "Authorize MCP access" and names the gateway by its client id; that wording is upstream's. The gateway asks for consent every time because that screen is what brings the browser back. When consent was given before, upstream hands the code over in the background, as it does for a desktop client, and leaves the browser on its "you can close this page" screen. The gateway ignores such background requests; only the browser's own return completes a sign-in.
- **How long a session lasts.** As long as upstream's access token, an hour by default. Signing out forgets the session in that browser. The gateway cannot revoke the token upstream, which allows revocation to confidential clients only.
- **Use the public address.** Open the page at `PUBLIC_GATEWAY_URL` (`publicUrls.gateway` on Kubernetes), because the sign-in returns there. Over HTTPS the cookies are marked `Secure`.

**To try it on the demo stack:** the bootstrap made the contract approvers' accounts with passwords nobody knows, because they rule with tokens. Name your own non-admin account instead:

1. Add it under `approvers:` in a contract, with the approver role and `token: false`.
2. If the address has no account in Auto Ontology, have the admin create one.
3. Run the bootstrap again.
4. Sign in on the page.

**Verified here:**

- *The REST routes, in the test suite.* A signed-in approver listed in the file sees the queue, reads the limits and rules, and is recorded by address and role. A listed address with an agent's role and an unlisted address are both refused as approvers, and so is everyone when the file is unreadable. The bootstrap wrote `people.json` with both contracts' approvers.
- *The page, live on 11 December 2026.* This ran on a temporary gateway with its own ledger, beside the Compose stack, with a non-admin account listed as an approver. A headless Chromium did the following:
  1. It signed in through upstream's own login and consent pages.
  2. It approved one of the marketing agent's escalations with a note, and the agent then read it as approved, with the note.
  3. It gave the first of two approvals to a shift above $50,000, which stayed waiting.
  4. It signed out and in again, and came back to the page.

  The audit log held exactly the sign-ins, the two rulings and the sign-out. Upstream's administrator signing in was refused, and no session was kept.
- *The page, in the test suite.* These are refused:
  - the page's session on every other route;
  - a request without the declared identity, or with a second credential;
  - a ruling from another origin, or sent as a form;
  - a sign-in response with the wrong state or issuer, or carrying a code upstream never issued;
  - sign-ins by administrators and by sessions without an e-mail.

  Background fetches of the return address are ignored, and the code is left unspent.
- *Not run:* the page on Kubernetes, and a ruling from it on this machine's live queue.

## 6. Send traces and metrics to your observability stack

The gateway and the model gate export OpenTelemetry traces and metrics over OTLP/HTTP when a collector is named, and nothing otherwise. In `.env`:

```ini
OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector.example:4318
# Optional: headers your collector or vendor wants, and attributes for every signal.
OTEL_EXPORTER_OTLP_HEADERS=api-key=...
OTEL_RESOURCE_ATTRIBUTES=deployment.environment=production
```

Then `.\scripts\stack.ps1 up`. On Kubernetes, set `observability.otlpEndpoint` (and `resourceAttributes`, `headersSecret`) in the chart's values. The other standard `OTEL_*` variables (sampler, per-signal endpoints, `OTEL_SDK_DISABLED`) apply too. Only the HTTP protocol is installed, not gRPC.

**One agent run is one trace.** Each run of an agent picks a trace id, prints it (`trace: ...` on its second line), and sends it with every call as a W3C `traceparent` header. The gateway makes its spans children of it, passes its own span on to upstream, and writes the trace id into each audit line, also when export is off. So `grep <trace id> var/audit/audit.jsonl` lists one run's questions, proposals and outcomes, and with a collector they appear as one trace.

| From | Spans | Metrics |
| --- | --- | --- |
| Gateway | one per request, named by route, with the caller's identity and role, the decision, action, decision id and mode, the refusal reason; children for the call to upstream and for a policy decision | `aoa.gateway.requests` and `aoa.gateway.request.duration` (by route, method, status), `aoa.gateway.refusals` (by reason), `aoa.gateway.proposals` (by action, decision, mode), `aoa.gateway.rulings`, `aoa.gateway.outcomes` |
| Model gate | one per model call, with the model, attempts, time queued and backing off, status, and the tokens the provider reported | `aoa.model_gate.calls` (by model, status), `aoa.model_gate.tokens` (by model, input or output), `aoa.model_gate.calls_without_usage`, `aoa.model_gate.rate_limited` (retried or returned), `aoa.model_gate.queue_wait` |

Nothing an agent proposed goes out: no parameters, evidence SQL or reasons (a reason may quote a target), and no tokens or keys. The caller's identity does, as in the audit log; it is an agent's service address or a person's sign-in address.

**Tokens are counted per model, not per person.** The model gate reads the `usage` figures the provider puts at the end of each reply (a JSON body, or the last event of a stream) and adds them up per model in `.\scripts\stack.ps1 models` as well as in the metrics. A streamed reply reports usage only if the caller asked for it; calls whose reply had none are counted as `replies_without_usage` rather than guessed. Tokens cannot be attributed to the person or agent whose question caused them: upstream sends no caller identity with its model calls. That is why budgets at the gateway still count calls ([GAPS.md](GAPS.md), R5).

**Verified here:** in the test suites, with in-memory exporters: spans, attributes, parent trace and metrics for proposals, refusals and model calls; nothing proposed and no credential on any span; token counts from JSON replies, streamed replies and embeddings. Live, in the Kubernetes end-to-end test ([KUBERNETES.md](KUBERNETES.md)) with an OpenTelemetry collector: the marketing agent's run arrived as one trace, the gateway's spans carried identity, role, decision and decision id, the model gate exported a span for each of upstream's model calls, and the request, proposal, ruling and model-call metrics arrived. Every audit line carried the run's trace id. On the Compose stack with a real build.nvidia.com key and a collector: the marketing agent's run in `ontology` mode arrived as one trace of 13 gateway spans under the id it printed, also found in its 6 audit lines; the model gate's spans arrived as separate traces, since upstream does not pass the trace on; and `stack.ps1 models` counted 63 calls (34 chat, 29 embedding) with every reply reporting its usage, 291,397 prompt and 17,916 completion tokens. Not run: a real tracing or metrics backend.

## 7. Connect actions to your systems

By default an agent carries out what policy allowed or a person approved, and reports the outcome. A policy can instead name a connector, and then the gateway carries the action out itself, once:

```yaml
onboarding_queue_escalation:
  execute:
    connector: webhook
    url: ${AOA_ACTION_TICKETS_URL}       # read from the gateway's environment
    secret: ${AOA_ACTION_TICKETS_SECRET} # optional: signs each request
    dry_run: true                        # the default: record what would be sent, send nothing
  escalation:
    expires_after_hours: 72              # unruled by then: lapsed; the next proposal is decided afresh
    approvals:
      - {field: shift_amount_usd, above: 50000, required: 2}   # two different people above $50,000
    notify:
      connector: webhook
      url: ${AOA_ACTION_APPROVALS_URL}   # told of each new escalation
      dry_run: true
```

Set the addresses in `.env` (on Kubernetes: `gateway.actions.env`, and `gateway.actions.secretName` with `secretKeys` for signing secrets) and restart the gateway. A policy may read only variables whose names start with `AOA_ACTION_`, so a policy file cannot reach any other secret the gateway holds.

- **One kind of connector: `webhook`.** An HTTP POST of JSON: the decision id, the action, who proposed it, its declared fields as the ledger recorded them, the decision and who approved it. Evidence SQL and answer ids are not sent. With a secret, the body is signed: `x-aoa-signature: sha256=<HMAC-SHA256 of the body>`.
- **Once.** The agent asks the gateway to carry the action out (`POST /decisions/<id>/execute`). The gateway records the dispatch in the ledger before sending, so a second request is refused, and sends the decision id as `idempotency-key` so a receiver that honours it will not act twice on a retry. The outcome (`executed`, or `failed` with the HTTP status) is recorded by the gateway, not reported by the agent; the agent can no longer report an outcome for it.
- **A dry run sends nothing.** It records `executed` with the detail `dry run: would POST to <host>`. The worked example's policies ship as dry runs. A connector that is not a dry run and has no address is refused with `connector_not_configured` before anything is recorded.
- **A notice is best effort.** It is sent after the escalation is recorded and does not hold up the agent; delivered or not, an audit line says so (`notified`, `notify_failed`).

**Verified here:** in the test suite: a signed POST with the idempotency key, a dry run, one dispatch only, a receiver that refuses (HTTP 500) recorded as `failed`, the agent's own outcome refused for a dispatched action, notices on a new escalation and not on a repeat, an expired escalation that cannot be approved and is decided afresh, two approvals from different people. Live, on a temporary gateway with its own ledger beside the stack, a copy of the marketing policy pointed at a receiver on the agents' network: the $4,357.08 shift was carried out by the gateway (`HTTP 202`), the receiver found the signature valid and the decision id as the idempotency key, and the $29,117.01 escalation was announced the same way. With the receiver not running, the gateway recorded the shift as `failed`. No real ticketing or advertising system has been connected.

## What is not ready for production

| Need | State | Open item |
| --- | --- | --- |
| Pack verifier, `verify` lookups and certified metrics on your warehouse | **Built for PostgreSQL and Databricks** (section 2). Databricks is tested against a fake API only, not run on a workspace; agents there read only through the gateway. Snowflake, BigQuery and others: to build | [GAPS](GAPS.md) R13 |
| Drift checks for goldens on data that changes daily | **Built:** a fixture copy for goldens, `-Live` for the live warehouse, `verify_ontology.ps1` for Auto Ontology (section 2). Run on PostgreSQL | R13 |
| Approvers who sign in | **Built at the gateway**, by e-mail from the contracts, with an approval page at `/approvals` (section 5). Run live on a temporary gateway, not on Kubernetes; groups cannot be mapped to roles | R9 |
| Ledger and daily totals shared by more than one gateway | **Built:** `AOA_LEDGER_STORE=postgres` (section 4). Not yet the default here | R6 |
| Call budgets shared by more than one gateway | **Built** with the Postgres store (section 4); covered by tests, not run live. The identity cache is still per gateway | R6 |
| Per-person data access | **In upstream** for Databricks only; not run through the gateway | R2 |
| Kubernetes deployment, with TLS | **Built:** a Helm chart beside upstream's, TLS at the ingress and in the gateway pod, NetworkPolicies ([KUBERNETES.md](KUBERNETES.md)). Run on one single-node test cluster with a placeholder model key; upstream's 1.3.0 release there, not the pinned commit. Compose is still plain HTTP on loopback | R14 |
| Helper scripts for Linux and macOS | **Built:** `scripts/aoa`, bash 3.2 or later. Not yet run on a Mac, nor to build and run a whole Compose stack on Linux | R11 |
| Secrets in a vault | **Built on Kubernetes:** the chart uses Secrets you supply (External Secrets, Vault; tested with one made by hand), and the bootstrap keeps tokens in Secrets. On Compose the bootstrap reads `.env`. Upstream supports HashiCorp Vault for its own connection credentials | R14 |
| Real action connectors | **Built:** a signed webhook the gateway calls once, with a dry run (section 7). Run live against a test receiver; no real system of record connected | R9c |
| Traces and metrics | **Built:** OpenTelemetry over OTLP/HTTP from the gateway and model gate (section 6). Run against a collector on Kubernetes and on Compose, not a real backend; no dashboards | R10 |
| Token and warehouse-cost budgets per caller | **To build:** tokens are counted per model; upstream sends no caller with its model calls | R5 |

[ENTERPRISE_ADOPTION.md](ENTERPRISE_ADOPTION.md) puts these in the order an adoption would need them.
