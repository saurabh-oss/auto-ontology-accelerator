# Running it on your own content and data

This repository ships with a worked example: a synthetic warehouse, two KPI packs, two policy files, two workflows and their agents. This page is for a platform or data team that wants to run the same accelerator on its own definitions and its own warehouse, and needs to know what is ready for that and what is not.

The status has not changed: this is a proof of concept that runs on one machine with Docker Compose. What this page describes is implemented and has been run, unless a sentence says otherwise. The list of what is still needed before production is at the end, and in [GAPS.md](GAPS.md).

## Three settings

| Setting in `.env` | Default | What it changes |
| --- | --- | --- |
| `AOA_CONTENT_DIR` | empty: this repository | Where packs, policies, workflows, agent modules and `sources.yaml` are read from |
| `AOA_DEMO_DATA` | `true` | `false` leaves out the synthetic warehouse (`docker-compose.demo.yml`) |
| `AOA_MODEL_UPSTREAM`, `AOA_MODEL_UPSTREAM_RETRIEVAL` | build.nvidia.com | Where the model gate sends model calls |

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

### What still assumes PostgreSQL

Three parts of the accelerator read a warehouse themselves rather than through Auto Ontology. Today all three use a PostgreSQL driver and the `AOA_DW_*` settings in `.env` (`AOA_DW_HOST`, `AOA_DW_PORT`, `AOA_DW_DATABASE`, `AOA_DW_READER_USER`, `AOA_DW_READER_PASSWORD`):

| Part | Effect on another warehouse type |
| --- | --- |
| The pack verifier (`verify_packs.ps1`) | Cannot run your packs. Write them for your warehouse anyway; upstream's own SQL validation checks them when the bootstrap registers them |
| Policy fields declared with `verify` | Cannot be checked, so every proposal that relies on one is escalated to a human. That fails safe, but nothing runs unattended |
| The agents' `-Evidence certified-sql` mode and the workflow rehearsal | Cannot run. Agents ask Auto Ontology instead (the default `ontology` mode) |

The agents' network is internal and reaches only the gateway and the stack's own Postgres, so the certified-SQL mode reaches no other warehouse, even a PostgreSQL one, unless you give it a route.

### Golden values on data that moves

The synthetic warehouse is deterministic, so its goldens are stable. Real data changes every day, and a golden computed on Monday fails on Tuesday. Compute goldens over a closed period (last fiscal quarter) or a frozen fixture schema. A check that tells real drift from new data is not built (see the list at the end).

## 3. Choose the model provider

The model gate forwards `/v1/chat/completions` and `/v1/embeddings` to `AOA_MODEL_UPSTREAM`. Any provider that serves those OpenAI-style routes can stand in: a self-hosted NIM, vLLM, or a hosted endpoint your agreements cover. Set the three model names in `.env` (`DEFAULT_MODELS_MODEL`, `EMBED_MODEL`, `RERANK_MODEL`) to models it serves, and its key in `DEFAULT_MODELS_API_KEY`. The bootstrap accepts any key that is not the placeholder.

Reranking is sent to `AOA_MODEL_UPSTREAM_RETRIEVAL` at `/v1/retrieval/<RERANK_MODEL>/reranking`, which is how NVIDIA's hosted reranker is addressed. A provider that does not serve that path needs a route of its own. On a paid or self-hosted endpoint, raise `AOA_MODEL_RPM`, or set it to `0` to stop pacing.

During compilation, column names and sampled values from your tables go into prompts. Send them only to an endpoint you may send that data to.

**Not run here:** only build.nvidia.com has been used. Other providers are expected to work from how the gate forwards requests, not from a test.

## What is not ready for production

| Need | State | Open item |
| --- | --- | --- |
| Pack verifier and `verify` lookups for Databricks, Snowflake, BigQuery and others | **To build:** PostgreSQL only | [GAPS](GAPS.md) R13 |
| Drift check for goldens on data that changes daily | **To build** | R13 |
| Approvers who sign in with your identity provider; groups mapped to approver roles | **To build:** approvers are registered accounts with API tokens | R9 |
| Ledger, budgets and daily totals in a shared store, for more than one gateway | **To build:** a file and process memory | R6 |
| Per-person data access | **In upstream** for Databricks only; not run through the gateway | R2 |
| Kubernetes deployment and TLS for the gateway and model gate | **To build:** Docker Compose on one machine, plain HTTP on loopback | R14 |
| Helper scripts for Linux and macOS | **To build:** PowerShell only; the containers are platform-neutral | R11 |
| Secrets in a vault | **In upstream** for connection credentials (HashiCorp Vault). Bootstrap reads secrets from `.env` | R14 |
| Real action connectors | **To build:** both sample actions write a line to a file | R9c |

[ENTERPRISE_ADOPTION.md](ENTERPRISE_ADOPTION.md) puts these in the order an adoption would need them.
