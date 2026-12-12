# Adopting this in an enterprise: a plan

This page is for a data platform lead, architect or engineer who has run the project on a laptop and wants to know what it would take to use it on real data: on Databricks with Unity Catalog, on Snowflake, on BigQuery, or across several of them. It also answers the question that comes up first: does this work alongside the platform's own semantic layer, or replace it?

Read [CONCEPTS.md](CONCEPTS.md) first if "ontology" and "semantic layer" are new terms.

## The short answer

- **It does not replace your catalog.** Unity Catalog, Snowflake Horizon or BigQuery IAM stay in charge of who can read which table, row and column. Auto Ontology reads through them with ordinary `SELECT` access.
- **It does not replace your metric layer.** If you already define metrics in Unity Catalog metric views, Snowflake semantic views, dbt or LookML, those stay the source of truth. This project's KPI packs should point at them or be generated from them, never compete with them.
- **It adds two things the platform layers do not give you.** An automatically drafted map of the tables nobody has documented yet (from NVIDIA Auto Ontology), and controls around agents: tested definitions, verified identity, budgets, an audit trail, and a decision layer before any action: declared limits, human approval of exceptions, and a record to widen those limits from (from this repository).

## How much of this has been tested

This project has only ever been run against the PostgreSQL warehouse it generates. Nothing on this page beyond that has been run by this project. Each claim below carries one of four labels so you can tell what you are relying on.

| Label | Meaning |
| --- | --- |
| **Verified here** | Run and checked in this repository. See the [verified table](../README.md#what-has-been-verified). |
| **Built, not run** | In this repository and covered by its tests against a stand-in for the vendor's service, but never run against the real one. |
| **In upstream** | Present in NVIDIA Auto Ontology's code or documentation at the commit in [`upstream.lock`](../upstream.lock). Read, not run, by this project. |
| **To build** | Does not exist. A work item for whoever adopts this, listed in [the work list](#what-you-would-have-to-build). |

Statements about Databricks, Snowflake and other vendors' products come from their public documentation as of December 2026 and are linked under [Sources](#sources). Check the current documentation before depending on a preview feature.

## Four layers, four jobs

Most confusion about "sync or replace" comes from treating four different jobs as one.

| Layer | Its job | Examples | Who owns it after adoption |
| --- | --- | --- | --- |
| **Catalog and governance** | Who may read what; row filters, column masks, lineage | Unity Catalog, Snowflake Horizon, BigQuery IAM | The platform. Unchanged |
| **Metric layer** | One governed calculation per business metric, run by the engine | Unity Catalog metric views, Snowflake semantic views, dbt Semantic Layer, LookML, Power BI semantic models | The platform, where one exists |
| **Ontology** | Business names, meanings and joins for every table, including the ones no metric covers; retrieval for natural-language questions | NVIDIA Auto Ontology | Auto Ontology, reviewed by your experts |
| **Agent controls** | Tests on definitions, identity, budgets, audit; and for actions, declared limits, approvals and a record of both | This repository | You |

The first two layers are about data. The last two are about letting software ask questions of that data without supervision. A platform metric layer tells an engine how to calculate ROAS. It does not tell you whether the agent that just proposed moving $29,000 used that calculation, who the agent was acting for, or whether the move is within its authority.

### Where Auto Ontology overlaps with what you have

Auto Ontology answers natural-language questions, and so do Databricks Genie, Snowflake Cortex Analyst and Microsoft Fabric data agents. That overlap is real. A fair way to choose:

| Prefer the platform's own assistant when | Prefer Auto Ontology when |
| --- | --- |
| Your data is on one platform and stays there | Questions span several engines (it connects to eleven) |
| The questions are covered by metrics you have already modelled | Most tables are undocumented and nobody has time to model them by hand |
| You want a vendor-supported service | You need to run it yourself, with your own model endpoints, inside your network |
| | You want agents to reach it over MCP with your own controls in front |

You do not have to decide on opinion. The KPI packs here are a set of questions with known-correct answers and known-wrong ones. Point any answering engine at the same data and score it against them.

## Three ways to keep definitions in one place

A metric defined twice will drift. Pick one of these per domain and write the choice down.

### Pattern A: the platform's metric layer is the source of truth

Use this wherever a metric layer already exists. It is the recommended pattern on Databricks and Snowflake.

1. Metrics stay defined in the platform (for example a Unity Catalog metric view).
2. The KPI pack does not restate the formula. Its `sql` calls the platform object, so the calculation lives in exactly one place. On Databricks that is a query using `MEASURE()` against the metric view.
3. The pack still adds what the platform does not: a golden value, the trap queries, and the `guards` that the policy engine checks an agent's evidence against.
4. Auto Ontology receives each pack entry as a certified SQL attribute, so an agent that asks for ROAS retrieves the query that calls the metric view.

Status: packs, goldens, traps, guards and registration are **verified here** on PostgreSQL. Calling a Unity Catalog metric view or a Snowflake semantic view from a pack is **to build**. Two things need testing first: whether upstream's SQL validation accepts `MEASURE()`, and whether its Databricks connector lists a metric view at all. Its code reads tables, views, columns, comments and constraints, and contains nothing specific to metric views.

### Pattern B: the KPI packs are the source of truth

Use this where no metric layer exists yet. The packs in git hold the full SQL, as they do in this repository today. When the platform's metric layer arrives, move to pattern A; until then, the packs are reviewed and versioned like code.

Status: **verified here**.

### Pattern C: an interchange format in the middle

Use this when several tools each hold definitions, for example dbt for modelling, a platform metric layer for BI and Auto Ontology for agents.

[Apache Ossie](https://ossie.apache.org/) (incubating; formerly Open Semantic Interchange) is a vendor-neutral YAML format for datasets, relationships and metrics. Auto Ontology imports and exports it under **Settings → Import / Export** and at `POST /api/model/import` and `POST /api/model/export`. The [Ossie converters repository](https://github.com/apache/ossie-converters) holds converters for Databricks metric views, Snowflake, dbt, LookML, Power BI and Auto Ontology itself.

```mermaid
flowchart LR
  dbt["dbt semantic models"] <--> ossie
  uc["Unity Catalog<br/>metric views"] <--> ossie
  sf["Snowflake<br/>semantic views"] <--> ossie
  ossie(("Apache Ossie<br/>YAML"))
  ossie <--> ao["Auto Ontology<br/>terms and SQL attributes"]
  ossie -. "to build" .-> packs["KPI packs<br/>goldens · traps · guards"]
```

Status: Ossie import and export are **in upstream**. Generating KPI packs from an Ossie file is **to build** (open item R4 in [GAPS.md](GAPS.md)). The converters are incubating code and do not all work in both directions, so check the one you need before planning around it.

## Reference plan: Databricks with Unity Catalog

```mermaid
flowchart LR
  people["People<br/>MCP client or web UI"] -- "SSO" --> gw
  agents["Unattended agents"] -- "API token" --> gw
  gw["Guardrail gateway<br/>identity · budget · policy · audit"] --> ao["NVIDIA Auto Ontology<br/>(unmodified)"]
  ao -- "SQL warehouse<br/>SELECT only" --> uc
  subgraph dbx["Databricks"]
    uc["Unity Catalog<br/>grants · row filters · masks"] --> gold[("Gold tables")]
    mv["Metric views"] --> gold
  end
  ao --> gate["Model gate"] --> models["Model endpoint<br/>you choose"]
  packs[("KPI packs in git")] -. "certified SQL" .-> ao
  packs -. "calls" .-> mv
  policies[("Policy files in git")] -.-> gw
```

The plan has five phases. Each ends with a check that tells you whether to continue.

### Phase 0: run it as shipped

Follow the [Quickstart](../README.md#quickstart-windows-1011) on a laptop with the synthetic warehouse. Run the pack verifier, the agent and the guardrail probes.

**Done when** the team that will own this can explain why the spoofed-identity request is refused and why the $29,117 proposal is escalated.

### Phase 1: a read-only pilot on one domain

Pick one domain with a clear owner and five to ten metrics people argue about. Marketing attribution and finance are typical.

1. **Create a service principal for Auto Ontology.** Grant it `USE CATALOG`, `USE SCHEMA` and `SELECT` on the gold schemas for that domain only, and permission to use one SQL warehouse. Nothing else. Auto Ontology never needs write access.
2. **Add the connection.** Upstream's Databricks connector takes a URL of the form `databricks://token:<access-token>@<workspace-host>/<catalog>?http_path=<sql-warehouse-path>`. One connection covers one catalog. Limit it further with the schema allowlist and the table allow and deny patterns on the connection. **In upstream.** To keep it in version control, list it in your content directory's `sources.yaml` (fields `host`, `http_path`, `database`, `password` as `${NAME}`), and `bootstrap.ps1` tests and registers it. Registration from `sources.yaml` is **verified here** with PostgreSQL only; see [PRODUCTION.md](PRODUCTION.md).
3. **Improve what the catalog says before you compile.** The connector reads table and column comments and uses them as descriptions, and reads declared primary and foreign keys. Every comment and constraint you add in Unity Catalog is one less thing a model has to guess. It does not read Databricks query history, so that source of hints is unavailable here. **In upstream.**
4. **Choose where model calls go.** During compilation, column names and sampled values from your tables are included in prompts. Send them only to an endpoint you are allowed to send that data to: a self-hosted NIM, or a hosted endpoint covered by your agreements. Set it with `AOA_MODEL_UPSTREAM` in `.env`. Upstream also has settings that reduce what is scanned (distinct-value scanning, and `PREVENT_SEMANTIC_FK_DB_QUERIES`).
5. **Compile, then review.** Switch on semantic compilation. Have the domain owner read every generated term and description and certify the ones that are right. Expect corrections: in this project's run, the PII classifier tagged budget caps and task statuses as personal data.
6. **Write the KPI pack.** One entry per metric, in Databricks SQL, following pattern A or B. Add the trap queries your analysts already know about. Add a `guard` for every filter that must always apply.
7. **Pin the golden values to data that does not move.** The synthetic warehouse is deterministic, which is why its goldens are stable. Production data changes daily. Compute each golden over a frozen copy (`AOA_FIXTURE_DATABASE`), and check the live warehouse with `verify_packs.ps1 -Live` (queries run, columns and traps hold) and Auto Ontology's copy of each definition with `verify_ontology.ps1`. **Verified here** on PostgreSQL; see [PRODUCTION.md](PRODUCTION.md). On Databricks they read through the option in the next step, with `AOA_FIXTURE_DATABASE` naming a frozen catalog.
8. **Run the verifier against Databricks.** Set `AOA_DW_KIND=databricks`, the workspace host, the SQL warehouse's HTTP path and a service principal's OAuth secret in `.env` ([PRODUCTION.md](PRODUCTION.md), section 2). The verifier, the gateway's `verify` lookups and its certified metrics then read through Databricks' Statement Execution API, and the evidence guards parse Databricks SQL. Agents get certified numbers from the gateway; they hold no Databricks credential. **Built, not run:** tested against a fake of the API, not against a workspace.
9. **Put the gateway in front** and give pilot users non-admin accounts.

**Done when** the verifier passes in CI against Databricks, and the domain owner agrees that answers to twenty real questions match what an analyst would have produced.

### Phase 2: identity and per-person access

In the pilot every query runs as one service principal, so every user sees what that principal sees. That is acceptable for a non-sensitive domain and not for HR or finance.

1. **Turn on single sign-on** in Auto Ontology (**Settings → Single Sign-On**) against your identity provider. **In upstream.**
2. **Run queries as the signed-in person.** Upstream's Databricks connection has an option, "Authenticate as signed-in user". With it on, the user's SSO token is exchanged for a short-lived Databricks token, and the query runs with that person's own Unity Catalog grants, row filters and column masks. This needs a federation policy in the Databricks account that trusts your identity provider. If the exchange fails, the request is refused; it does not fall back to the shared credential. **In upstream.** At the pinned commit, Databricks is the only connector with this option.
3. **Decide how unattended agents get access.** An agent authenticates with an API token and has no SSO token to exchange. Once any connection uses per-person access, upstream's code refuses every question that arrives without one. So an agent needs either a token from your identity provider for its own service identity, or a separate Auto Ontology deployment whose connection runs as a service principal with exactly the Unity Catalog grants that agent is entitled to. Neither has been tried. **To build and test.**
4. **Carry the sign-in through the gateway.** The gateway verifies the caller against upstream today. Whether it passes through everything per-person access needs has not been tested. **To build and test.**
5. **Move gateway state out of memory.** Daily policy totals are computed from the decision ledger, which can be kept in Postgres and shared by several gateways (`AOA_LEDGER_STORE=postgres`). **Verified here** with two gateways. With that store, call budgets are kept in the database too, so they are shared: **verified here** in the test suite, not yet run live (R6 in [GAPS.md](GAPS.md)).

**Done when** two users with different Unity Catalog grants ask the same question and each sees only their own rows, and the audit log shows who asked.

### Phase 3: actions

Until now everything is read-only. This phase lets an agent propose a change in another system.

[WORKFLOWS.md](WORKFLOWS.md) is the step-by-step guide for this phase. In outline:

1. **Declare one action** in [`policies/`](../policies/), with the finance or operations owner: its fields, the limits inside which it may run alone, who may approve an exception, and scenarios that prove each limit. Set `mode: shadow`, so every proposal goes to a human while the gateway records what it would have allowed. **Verified here** for two sample actions.
2. **Write the workflow contract** in [`workflows/`](../workflows/) and rehearse it. On your platform the rehearsal needs a dataset with known incidents; this repository's rehearsal runs on its synthetic warehouse. **Verified here** on PostgreSQL only.
3. **Connect the real action.** The sample agents' "execution" is a line written to a file. Replace it with a call to the real system, made only for a decision the gateway's ledger reports as executable. **To build.**
4. **Give approvers a place to rule.** The gateway holds escalations in its decision ledger and enforces who may approve. An approver named in a contract may rule while signed in to Auto Ontology, by e-mail address, with no API token, on the gateway's approval page; this is **verified here** in the test suite and live in a browser on a temporary gateway, not yet on Kubernetes. Approvers may also use a command-line script that holds an API token. Connecting the approval tool your teams already use to the gateway's `/decisions` routes is **to build**. Mapping identity-provider groups to approver roles needs upstream to report groups, which it does not (R9).
5. **Keep the evidence rule.** Require evidence SQL with every proposal, and keep the guards. They caught a dropped filter in this project that would have overstated ROAS as 5.53 instead of 4.05.
6. **Move the ledger to a shared store** before running more than one gateway: `AOA_LEDGER_STORE=postgres`, in which the gateway can only append. **Verified here** with two gateways and an import of the file ledger (R6).

**Done when** a month of proposals has run in shadow mode, the scorecard shows how often approvers agreed with policy, and the owner has replayed the limits they intend to enforce against that record.

### Phase 4: production

| Need | State |
| --- | --- |
| Kubernetes deployment of Auto Ontology | **In upstream:** a Helm chart and published images (1.3.0) |
| Kubernetes deployment of the gateway, model gate, MCP server, bootstrap and agents | **Verified here** on one single-node test cluster: a Helm chart beside upstream's, with TLS at the ingress and in the gateway pod, NetworkPolicies, two gateway replicas on a shared ledger. Not run with a real model key or on several nodes; the accelerator's images must be built and pushed by you. See [KUBERNETES.md](KUBERNETES.md) (R14) |
| Your definitions kept apart from this code | **Verified here:** packs, policies, workflows, agents and `sources.yaml` are read from `AOA_CONTENT_DIR`, and the synthetic warehouse is optional (`AOA_DEMO_DATA=false`). See [PRODUCTION.md](PRODUCTION.md) |
| Secrets | **In upstream:** HashiCorp Vault for connection credentials. Without it, credentials are stored unencrypted in Auto Ontology's Postgres. **Verified here** on Kubernetes: the chart uses Secrets you supply instead of generating them (tested with a Secret created by hand, which is what External Secrets or a Vault operator would create; neither operator has been run), and the bootstrap keeps tokens in Secrets |
| Tracing and metrics | **Verified here** on a test cluster and on Compose with a real key: the gateway and model gate export OpenTelemetry traces and metrics over OTLP/HTTP when a collector is named, and one agent run is one trace. Checked against a collector's debug output, not a tracing backend; no dashboards are provided (R10) |
| Cost budgets | **Partly built.** The model gate counts provider-reported tokens per model (**verified here** with a real key: every reply reported its usage). Budgets still count calls: tokens cannot be charged to a caller, because upstream sends no identity with its model calls, and warehouse spend is not measured (R5) |
| End-to-end tests in CI | **Verified here:** a k3s cluster with both charts, the bootstrap, both agents, a ruling, repeats, NetworkPolicy probes, an MCP sign-in and trace export, from a clean start; CI runs it on every push. Nothing that needs a model key, and not the Compose stack (R12) |
| Scripts for Linux and macOS | **Verified here** in part (R11): `scripts/aoa` in bash, checked under bash 3.2 and run against Compose and Kubernetes; not yet run on a Mac or to build a whole Compose stack on Linux |
| The model gate | Optional outside the free tier. Keep it if you want one place that sees and paces every model call; otherwise point upstream at your endpoint directly |

## Other platforms

The pattern is the same everywhere: a read-only credential scoped to one domain, an ontology compiled and reviewed, KPI packs verified in CI, the gateway in front. What differs is below. Everything in the "Auto Ontology" columns is **in upstream** and not run by this project, except PostgreSQL.

| Platform | Connects | Runs queries as | Reads query history | Platform metric layer | Path between the two |
| --- | --- | --- | --- | --- | --- |
| **Databricks** | Yes, one catalog per connection | Service credential, or the signed-in person | No | Unity Catalog metric views | Pattern A, or Ossie |
| **Snowflake** | Yes, password or key-pair | Service credential only | Yes | Semantic views | Pattern A, or Ossie |
| **BigQuery** | Yes, service account; each query capped at 40 GiB billed by default | Service credential only | Yes, when a location is set | LookML in Looker | Ossie |
| **Trino / Starburst** | Yes | Service credential only | No | None of its own; often dbt | Ossie from dbt |
| **ClickHouse, MySQL, DuckDB and others** | Yes | Service credential only | Not checked | Usually dbt | Ossie from dbt |
| **PostgreSQL** | Yes. **Verified here** | Service credential only | Current activity only | Usually dbt | Pattern B today |
| **Microsoft Fabric, Synapse, SQL Server** | No connector at the pinned commit | — | — | Power BI semantic models, Fabric IQ ontology | Not available |

Three consequences worth planning for:

- **Outside Databricks, access is per service credential, not per person.** Give each audience its own Auto Ontology connection and credential, scoped by the platform's own roles, and do not put sensitive domains behind a shared one.
- **On Snowflake, query history helps.** Upstream uses recent queries to propose SQL attributes, so the ontology starts closer to how analysts already calculate things.
- **Compilation runs profiling queries on your warehouse.** Scope connections tightly and watch the first run's cost.

## What you would have to build

Ordered by when the plan above needs it.

| # | Work item | Needed in | Open item |
| --- | --- | --- | --- |
| 1 | Pack verifier on Snowflake or BigQuery, and a first run on a Databricks workspace (the Databricks option is **built, not run**) | Phase 1 | R13 |
| 2 | `verify` lookups and drift checks beyond PostgreSQL and Databricks. (On Databricks they are **built, not run**. Drift checks for data that moves, a fixture copy, `-Live` and `verify_ontology.ps1`, and registration from `sources.yaml` are **verified here** with PostgreSQL) | Phase 1 | R13 |
| 3 | Test of pattern A: a pack entry that calls a metric view or semantic view | Phase 1 | R4 |
| 4 | Pack generation from an Ossie file | Phase 1, pattern C | R4 |
| 5 | Guards for time windows and grain, not only required filters (filters in aggregate `FILTER` clauses are **verified here** in tests). (Comparing an answer an action cites with the certified result is **verified here**: in tests and scenarios, and live with answers that agreed) | Phase 1 | R1 |
| 6 | Per-person access through the gateway; a separate path for agents | Phase 2 | R2 |
| 7 | Shared call budgets under load (daily totals, the ledger and call budgets are shared in Postgres, **verified here**; budgets in tests only) | Phase 2 | R6 |
| 8 | Redaction driven by PII tags, beyond e-mail addresses | Phase 2 | R7 |
| 9 | Approval tool connected to the gateway's decision ledger (signed-in approvers, expiry and a second approver are **verified here** in tests; the gateway's own approval page is **verified here** live in a browser on a temporary gateway; a notice to a webhook is **verified here** against a test receiver); reminders; identity-provider groups as approver roles; a real system of record behind the action connector (a signed webhook with a dry run is **verified here** against a test receiver) | Phase 3 | R9, R9c |
| 10 | Token budgets per caller (needs upstream to pass the caller with its model calls) and warehouse-spend accounting; dashboards and a real tracing backend (export is **verified here** against a collector, on a test cluster and on Compose; token counts are **verified here** with a real key); end-to-end tests with a model key; the Kubernetes chart on a production-like cluster with a real model key (it is **verified here** on a test cluster) | Phase 4 | R5, R10, R12, R14 |

Contributions for any of these are welcome. See [GAPS.md](GAPS.md) for the detail behind each R-number, and its [roadmap](GAPS.md#5-roadmap) for the order in which this project means to build them: phase 5 built part of items 5, 7 and 9 (what is labelled **verified here** in them), and what remains of them is open; items 1 to 4, 6, 8 and 10 belong to the proposed phase 6.

## Risks to settle before starting

- **This is a proof of concept.** It has run on one machine, and on one single-node test cluster. Treat the plan above as a route, not a guarantee.
- **Data reaches the model endpoint.** Column names and sampled values during compilation, and question text and query results during answering. Choose the endpoint first.
- **Answers are generated and vary between runs.** The same question has occasionally returned no SQL, and a reworded time window is not caught by the guards (R1); for an action that declares `evidence.answers` the gateway compares the answer's figures with the certified result instead. Keep a human in the loop for anything that matters until your own measurements say otherwise.
- **Upstream moves quickly.** This project pins one commit and never edits upstream's code. Budget time to move the pin and re-run the checks.
- **Definitions in two places drift.** Choose pattern A, B or C per domain before writing the first pack.

## Sources

Upstream facts were read from `NVIDIA/auto-ontology` at the commit in [`upstream.lock`](../upstream.lock): `docs/connections.md`, `docs/authentication.md`, `docs/architecture.md`, `DEPLOYMENT.md` and the connectors under `auto_ontology/connectors/`.

Vendor documentation, checked December 2026:

- [Apache Ossie (incubating)](https://ossie.apache.org/) and its [converters](https://github.com/apache/ossie-converters)
- [Unity Catalog metric views](https://docs.databricks.com/aws/en/metric-views) (Databricks)
- [Databricks OAuth token federation](https://docs.databricks.com/aws/en/dev-tools/auth/oauth-federation)
- [CREATE SEMANTIC VIEW](https://docs.snowflake.com/en/sql-reference/sql/create-semantic-view) (Snowflake)
- [MetricFlow](https://github.com/dbt-labs/metricflow) (dbt)
- [Fabric IQ overview](https://learn.microsoft.com/en-us/fabric/iq/overview) (Microsoft)
