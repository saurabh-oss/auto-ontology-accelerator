# Running it on Kubernetes

This page is for the platform team that runs the accelerator on a cluster instead of one machine with Docker Compose. It covers what is deployed, the install, secrets, TLS, network isolation and day-to-day operation, and it ends with what has been run and what has not.

The project is still a proof of concept, on Kubernetes as on Compose; [PRODUCTION.md](PRODUCTION.md) lists what is missing for production either way. What this page describes is implemented and was run on a test cluster (last section), unless a sentence says otherwise.

## What is deployed

Two Helm releases, side by side in one namespace:

| Release | Chart | Runs |
| --- | --- | --- |
| `auto-ontology` | NVIDIA's published chart 1.3.0, unmodified, with [`deploy/helm/upstream-values.yaml`](../deploy/helm/upstream-values.yaml) | Upstream's web UI, backend, ingestion worker, migrations and Postgres |
| `aoa` | [`deploy/helm/aoa-accelerator`](../deploy/helm/aoa-accelerator) | The guardrail gateway (two replicas), the model gate, upstream's MCP server (which upstream's chart does not deploy), setup Jobs, the bootstrap, the agents and NetworkPolicies |

| Object (release `aoa`) | What it is | Compose equivalent |
| --- | --- | --- |
| `aoa-gateway` Deployment and Service | Identity, budgets, policy, decision ledger. Two replicas share the ledger in upstream's Postgres; audit lines go to stdout | `aoa-gateway` |
| `aoa-model-gate` | Paces every model call upstream makes | `aoa-model-gate` |
| `aoa-mcp` | Upstream's MCP server; only the gateway may reach it | `auto-ontology-mcp` |
| `aoa-ledger-init-<revision>` Job | Creates the ledger's database, tables and append-only account | `aoa-ledger-init` |
| `aoa-demo-seed-<revision>` Job | The synthetic warehouse, when `demoData.enabled` | `aoa-seed` |
| `aoa-bootstrap` CronJob (never scheduled) | Accounts, API tokens, registry, sources, KPI packs. Keeps tokens and the registry in Secrets | `bootstrap.ps1` |
| `aoa-agent-<workflow>` CronJobs | One per workflow: carries out what was approved, then diagnoses and proposes | `run_agent.ps1 -Resume`, then `run_agent.ps1` |
| `aoa-operator` CronJob (never scheduled) | The template for one-off operator Jobs: approvals and the scorecard | `approve.ps1`, `autonomy.ps1` |
| ConfigMaps `aoa-content-*` | Your packs, policies, contracts, agent modules and `sources.yaml` | the content directory |

On Kubernetes the decision ledger is always the Postgres store, which is append-only to the gateway (PRODUCTION.md, section 4). Upstream's chart has no MCP server and no per-model routing, which is why this chart deploys the first and writes upstream's Secret (next section) for the second.

## What you need

- A cluster whose network plugin **enforces NetworkPolicy** (without one, the isolation below is not there), and a default StorageClass for upstream's Postgres.
- A registry the cluster can pull from, for the accelerator's three images; they are not published. Upstream's images come from `nvcr.io` and need no sign-in.
- `kubectl` and `helm` on the operator's machine, and Docker to build the images.
- Optional: an ingress controller and certificates (cert-manager or your own).

The commands below use the bash command line, `scripts/aoa`, which runs on Linux and macOS (bash 3.2 or later). On Windows, `.\scripts\k8s.ps1` takes the same subcommands, written as `-Namespace`, `-Release`, `-Registry`, `-Tag` and `-Push`.

## Install

**1. Build and push the images.**

```bash
scripts/aoa k8s images --registry registry.example.com/aoa --tag 0.1.0 --push
```

It prints the three `--set images...` lines for step 3. Without `--tag`, the tag is the current commit.

**2. Load your content.** A content directory works as it does on Compose (PRODUCTION.md, section 1): `AOA_CONTENT_DIR` in the environment or `.env`, otherwise this repository's worked example.

```bash
kubectl create namespace aoa
scripts/aoa k8s content --namespace aoa
```

This creates or replaces five ConfigMaps (`aoa-content-semantic-packs`, `-policies`, `-workflows`, `-agents`, `-sources`). Run it again whenever the content changes: both gateway replicas read changed policies within about a minute, without a restart, and agents and the bootstrap read the rest when they next run.

**3. Install the accelerator's chart.** Keep secrets in a values file outside git, or in Secrets of your own (next section).

```yaml
# my-secrets.yaml (not in git)
upstream:
  secret:
    adminEmail: admin@example.com
    adminPassword: "..."
    postgresPassword: "..."     # letters and digits: it goes into connection URLs
    modelsApiKey: "nvapi-..."
```

```yaml
# my-values.yaml
publicUrls:
  app: https://aoa.example.com
  gateway: https://gateway.aoa.example.com
images:
  gateway: {repository: registry.example.com/aoa/aoa-gateway, tag: "0.1.0"}
  modelGate: {repository: registry.example.com/aoa/aoa-model-gate, tag: "0.1.0"}
  tools: {repository: registry.example.com/aoa/aoa-tools, tag: "0.1.0"}
ingress:
  enabled: true
  className: nginx
  app: {host: aoa.example.com, tlsSecretName: aoa-tls}
  gateway: {host: gateway.aoa.example.com, tlsSecretName: aoa-gateway-tls}
```

```bash
helm install aoa deploy/helm/aoa-accelerator -n aoa -f my-secrets.yaml -f my-values.yaml
```

Every setting is described in [`values.yaml`](../deploy/helm/aoa-accelerator/values.yaml). The gateway and the agents wait for the ConfigMaps of step 2, and the setup Jobs wait for upstream's Postgres.

**4. Install upstream's chart.** Use NVIDIA's published 1.3.0 chart, with the same two public addresses:

```yaml
# my-upstream.yaml
appUrl: https://aoa.example.com
mcpPublicUrl: https://gateway.aoa.example.com
```

```bash
helm install auto-ontology https://helm.ngc.nvidia.com/nvidia/charts/auto-ontology-1.3.0.tgz \
  -n aoa -f deploy/helm/upstream-values.yaml -f my-upstream.yaml
```

Not the chart in `upstream/auto-ontology/helm` at the commit in `upstream.lock`: that commit is newer than the 1.3.0 release, and its chart waits for a database migration the 1.3.0 images do not contain, so the backend never starts. The published chart differs from it only in that migration id. This also means the cluster runs upstream's 1.3.0 release (commit `be339d8`), while Compose builds upstream from the newer pinned commit. Every check in the last section passed on 1.3.0.

**5. Bootstrap.** Once upstream's pods are ready:

```bash
scripts/aoa k8s bootstrap --namespace aoa
```

It starts a Job from the `aoa-bootstrap` CronJob, waits for it and prints its log. It registers the warehouses in `sources.yaml`, creates a non-admin account and API token for every agent and approver in the contracts, and switches on semantic compilation. Run it once more when compilation has finished (the web UI shows it under **Settings → Semantic Compilation**), to register the KPI packs. Re-running is safe: tokens are kept from one run to the next.

It writes three Secrets, and its service account may touch only those:

| Secret | Holds | Read by |
| --- | --- | --- |
| `aoa-tokens` | Every API token, one file per identity | the operator's Jobs (approvals) and the next bootstrap |
| `aoa-agent-credentials` | One key per workflow, `<workflow>.json`, with that workflow's agent token | each agent CronJob mounts only its own key |
| `aoa-registry` | `agent-registry.json` (fingerprints and roles, no tokens) and `people.json` (approvers who sign in) | the gateway, within about a minute |

**6. Run an agent, rule, read the record.**

```bash
scripts/aoa k8s agent marketing_budget_guard --namespace aoa
scripts/aoa k8s approve list --namespace aoa
scripts/aoa k8s approve approve 3f2a9c1e --note "Agreed with finance" --namespace aoa
scripts/aoa k8s autonomy --namespace aoa
```

Agents are installed suspended. To run one on its schedule, set `suspend: false` for it under `agents:` in your values. Each run first carries out what a person approved since the last one, then proposes. `approve` and `autonomy` run as one-off Jobs made from the `aoa-operator` CronJob, which holds the approvers' tokens and read access to the ledger. As with Compose, ruling on an escalation is a person's decision.

Add `--release <name>` to every `k8s` command if the accelerator's release is not called `aoa`.

## Secrets

The chart writes two Secrets unless told not to:

- **Its own,** `aoa-secrets`: `AOA_LEDGER_PASSWORD` and `AOA_DW_READER_PASSWORD`. Values left empty are generated once and kept across upgrades. To provide it yourself (with External Secrets, Vault or by hand), create a Secret with those two keys and set `secrets.existingSecret` to its name.
- **Upstream's,** `auto-ontology-secrets`, which every upstream pod reads. The chart writes it so that every model endpoint, reranking included, points at the model gate, with timeouts long enough for the gate's pacing. Upstream's own values cannot do that, so install upstream with `bundledSecret.enabled: false`, as `upstream-values.yaml` does. The Secret is kept when the chart is uninstalled or `upstream.secret.create` is turned off, because upstream's pods depend on it. To provide it yourself, set `upstream.secret.create: false` and give your Secret the keys [`templates/secrets.yaml`](../deploy/helm/aoa-accelerator/templates/secrets.yaml) writes. Any model endpoint you leave out goes straight to the provider, unpaced.

Warehouse passwords that `sources.yaml` writes as `${NAME}` come from the bootstrap's environment: put them in a Secret and list it under `bootstrap.extraEnvFrom`.

To have the gateway's `verify` lookups and certified metrics read a Databricks SQL warehouse, set `warehouse.kind: databricks`, `warehouse.database` to the catalog, and `warehouse.databricks.host`, `httpPath` and `credentialsSecret`. That Secret holds a service principal's `AOA_DW_DATABRICKS_CLIENT_ID` and `AOA_DW_DATABRICKS_CLIENT_SECRET`, or `AOA_DW_DATABRICKS_TOKEN`; the gateway is given those keys only, and agents none ([PRODUCTION.md](PRODUCTION.md), section 2). The chart renders with these values; it has not been run against a workspace.

The bootstrap needs upstream's administrator password, which it reads from upstream's Secret. The gateway, the agents and the operator's Jobs never get an administrator credential, as on Compose.

## TLS

There are two places to terminate TLS, and they can be combined.

**At the ingress.** Set `ingress.enabled`, a class, two hosts and a TLS Secret for each. The chart refuses an ingress without TLS. The web UI and the gateway get one host each: people sign in at the first, and MCP clients and agents outside the cluster connect to the second. Set `publicUrls` and upstream's `appUrl` and `mcpPublicUrl` to the same `https://` addresses: sign-in checks the first, and OAuth tokens for MCP are bound to the second. The gateway's approval page is at `https://<gateway host>/approvals`, and its sign-in returns to `publicUrls.gateway`, so that must be the address approvers use ([PRODUCTION.md](PRODUCTION.md), section 5; not yet run on Kubernetes).

**In the gateway pod.** Set `gateway.tls.secretName` to a `kubernetes.io/tls` Secret that also has a `ca.crt` (cert-manager writes one). The gateway then serves only HTTPS, its probes use HTTPS, and the agents and the operator's Jobs connect with `https://` and trust that `ca.crt`. Use it when traffic must stay encrypted inside the cluster.

With both, the ingress controller must speak HTTPS to the gateway and trust its CA. That configuration belongs to the controller. For Traefik, create a `ServersTransport` and name it in `gateway.service.annotations`:

```yaml
apiVersion: traefik.io/v1alpha1
kind: ServersTransport
metadata: {name: aoa-gateway, namespace: aoa}
spec:
  serverName: aoa-gateway
  rootCAs: [{secret: aoa-gateway-tls}]
```

```yaml
gateway:
  tls: {secretName: aoa-gateway-tls}
  service:
    annotations:
      traefik.ingress.kubernetes.io/service.serverstransport: aoa-aoa-gateway@kubernetescrd
```

Without that, Traefik answers 500 for the gateway's host. ingress-nginx has its own annotations for the same thing (`backend-protocol`, `proxy-ssl-secret`, `proxy-ssl-verify`); they have not been run here.

The model gate, the MCP server and upstream's own pods speak plain HTTP inside the namespace, as they do on Compose. The NetworkPolicies below limit who can reach them.

**The gateway's public address must be HTTPS** unless it is `localhost`: upstream's web app refuses to start when `mcpPublicUrl` is plain HTTP on any other host (`MCP resource URL must use HTTPS, except for localhost or loopback IP development URLs`). A cluster reached only from inside, as in the end-to-end test, therefore needs the gateway's in-pod TLS.

## Traces and metrics

Set `observability.otlpEndpoint` to an OTLP/HTTP collector, for example `http://otel-collector.observability:4318`, and the gateway and model gate export traces and metrics to it ([PRODUCTION.md](PRODUCTION.md), section 6, lists them). `observability.resourceAttributes` adds attributes such as `deployment.environment=production`, and `observability.headersSecret` names a Secret key holding `OTEL_EXPORTER_OTLP_HEADERS` for a collector that wants a key. Only the agents have egress rules, so the gateway and model gate can reach a collector anywhere. Without an endpoint nothing is exported, and each audit line still carries the trace id of the agent run it belongs to.

## Network isolation

With `networkPolicies.enabled` (the default), the chart installs the cluster version of the Compose overlay's networks:

| Pods | Accept connections from | May connect to |
| --- | --- | --- |
| Upstream backend and ingestion | Upstream's own frontend, backend and ingestion only. They trust the identity header and have no authentication of their own | unrestricted |
| Upstream Postgres | Upstream's pods; the gateway, setup Jobs, agents and operator Jobs of this release | unrestricted |
| MCP server | The gateway only | unrestricted |
| Model gate | Upstream backend and ingestion only | unrestricted |
| Agents | Nothing | The gateway, upstream's Postgres (the read-only warehouse role) and DNS. Not upstream's backend or frontend, not the model gate, not the internet |
| Gateway | Anyone (it is the way in) | unrestricted |

If your agents read a warehouse outside the cluster in `certified-sql` mode, add the egress rule to `networkPolicies.agentExtraEgress`. If cluster DNS does not run as `k8s-app: kube-dns` in `kube-system`, set `networkPolicies.dns`.

On k3s's built-in network policy controller, the rules took effect about a second after a pod started: a connection made in the first moment got through, and the same connection a few seconds later did not. That is how that controller works, not something the chart can change. Other network plugins have not been tried.

## Day to day

| Task | Command |
| --- | --- |
| Update packs, policies, contracts or agent modules | `scripts/aoa k8s content` |
| Register sources and packs again, mint tokens for new identities | `scripts/aoa k8s bootstrap` |
| Run an agent now | `scripts/aoa k8s agent <workflow>` |
| See and rule on escalations | `scripts/aoa k8s approve list` · `approve <id>` · `reject <id>` (add `--note "..."`) |
| Autonomy scorecard | `scripts/aoa k8s autonomy` |
| Follow one agent run | the agent's log prints `trace: <id>`; `kubectl logs -l app.kubernetes.io/component=gateway \| grep <id>` gives its audit lines, and a collector shows it as one trace |
| Audit lines | `kubectl logs -l app.kubernetes.io/component=gateway --prefix` (one JSON line per decision, from each replica) |
| Upgrade the accelerator | `helm upgrade aoa deploy/helm/aoa-accelerator -n aoa --reuse-values --set images.gateway.tag=...`. The setup Jobs run again: the ledger's changes nothing that exists, and the demo warehouse is regenerated only if its dates have gone stale |

The ledger, daily totals, repeat detection and the budgets on calls, questions and proposals are kept in Postgres, so both replicas share them. Only the cache of verified identities is per replica ([GAPS.md](GAPS.md), R6).

The marketing shift is carried out by the agent writing a line to a file inside its pod, which disappears with the pod. The onboarding ticket is carried out by the gateway through a dry-run webhook connector; to send it, set `gateway.actions.env` (and `secretName`, `secretKeys` for a signing secret) and set `dry_run: false` in your policy ([PRODUCTION.md](PRODUCTION.md), section 7). The gateway's pods have no egress NetworkPolicy, so they can reach the receiver.

## What has been run

On 10 and 11 December 2026, on single-node k3s clusters (Kubernetes 1.37.3, Traefik 3.7, k3s's built-in network policy controller) in Docker on Windows 11. Upstream's published 1.3.0 chart and images; this repository's images built from the working tree; the worked example's content; a placeholder model key, never a real one.

| Check | Result |
| --- | --- |
| Chart lint and schema validation | `helm lint --strict`, and `kubeconform` against Kubernetes 1.37 for four value sets (defaults; TLS and ingress; existing Secrets; no NetworkPolicies, demo data or agents). In CI as well |
| Install | Both releases installed; every pod ready, both setup Jobs complete, upstream's migrations passed |
| Hardening | Every pod of this chart runs as a non-root user with a read-only root filesystem and no capabilities |
| Bootstrap | Registered the warehouse, created four non-admin accounts and tokens, wrote the three Secrets; the gateway admitted the agents within a minute. Run again after the switch to `https` addresses: it reused the four kept tokens and rewrote the registry. Registering the KPI packs failed there, because upstream computes an embedding for each and the provider refused the placeholder key |
| Agents through the gateway | Marketing: one shift ran unattended ($4,357.08) and one was escalated ($29,117.01). Onboarding in shadow mode: four escalations. Run again: every repeat recognised, with the escalation answered by the existing request |
| Two gateway replicas | Both served requests and recognised each other's decisions from the shared ledger |
| Content updates | A policy changed through `k8s content` was in force on both replicas 69 seconds later, without a restart; a content directory outside the repository was used the same way |
| Approvals and scorecard | `approve list` and `autonomy` as Jobs; a note with spaces, quotes and non-ASCII characters reached the tool intact, from bash and from Windows PowerShell 5.1. In the end-to-end test, an escalation of the test's own was approved and carried out |
| NetworkPolicies | An agent pod reached the gateway and Postgres, and not upstream's backend, ingestion or frontend, the MCP server, the model gate or the internet. A pod of no component reached the gateway, and not Postgres, the MCP server, upstream's backend or the model gate. See the note on timing above |
| Model routing | 334 requests from upstream's pods went through the model gate (model listings, chat completions, embeddings), paced at 35 a minute; the provider refused the model calls, because the key was a placeholder |
| TLS | Agents and operator Jobs over in-pod HTTPS, verifying the CA. Through Traefik with a test CA: the web UI and the gateway over HTTPS, the MCP resource metadata naming the public `https://` addresses, an anonymous MCP request refused with 401, and the gateway reached over verified HTTPS behind Traefik with a `ServersTransport` |
| End-to-end test | `deploy/test/e2e-k3s.sh` passed from a clean start on 11 December 2026 (28 minutes, most of it downloading upstream's images), and CI runs it on every push. With the gateway on in-pod HTTPS and a test CA, it checks: the bootstrap; both agents' decisions and amounts as above; the escalated shift in the approver's queue, approved through `approve`, and carried out on the next run; both marketing shifts then refused as repeats and the four onboarding requests answered by the open ones; the scorecard; the NetworkPolicy probes above, with every target name checked to exist; the MCP smoke test (discovery, registration, PKCE, a spoofed identity refused, `tools/list`, `check_readiness` ready, one tool call charged); and the telemetry below |
| Traces and metrics | With `observability.otlpEndpoint` pointed at an OpenTelemetry collector (debug exporter): the marketing agent's run arrived as one trace; the gateway's proposal spans carried identity, role, decision, decision id and mode, and no proposal parameters; the model gate exported a span for each of upstream's model calls (190 in one run, 161 of them refused by the provider for the placeholder key); the request, proposal, ruling and model-call metrics arrived; every audit line carried the run's trace id |
| Existing Secrets | Switching to `secrets.existingSecret` (a Secret made by hand; no External Secrets or Vault operator was run) and `upstream.secret.create: false` on a running release: the chart's Secret was removed, upstream's was kept, the gateway used the new one and the ledger stayed readable |

Not run on Kubernetes: semantic compilation, KPI pack registration, question answering and reranking (they need a real model key), `ontology` mode for agents, a rejection, the bootstrap with `extraEnvFrom`, ingress-nginx, cert-manager, other network plugins, more than one node, and a cluster upgrade. On Compose, compilation, question answering and `ontology` mode have been run (README, "What has been verified").
