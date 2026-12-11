#!/usr/bin/env bash
# End-to-end test on Kubernetes, the way an operator would install it.
#
# A throwaway single-node k3s cluster in Docker; upstream's published 1.3.0
# chart and images beside this repository's chart and images built from the
# working tree; an OpenTelemetry collector. Then: the bootstrap, both
# worked-example agents, a human ruling and the approved action carried out,
# every repeat recognised, the scorecard, NetworkPolicy probes, an MCP client
# signing in through the gateway, and the gateway's and model gate's traces and
# metrics arriving at the collector.
#
# Needs only Docker and bash (Linux, macOS, or Git Bash on Windows). CI runs it.
#
#   deploy/test/e2e-k3s.sh                  # run, then delete the cluster
#   AOA_E2E_KEEP=1 deploy/test/e2e-k3s.sh   # leave the cluster running afterwards
#
# The model key is a placeholder and never a real one, so nothing that needs a
# model runs (compilation, question answering, KPI pack registration); agents
# read certified SQL. The decisions it rules on are its own, in its own cluster.
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash: pass container paths through untouched

cd "$(dirname "$0")/../.."
HOST_REPO="$(pwd -W 2>/dev/null || pwd)"

K3S_IMAGE=rancher/k3s:v1.37.3-k3s1@sha256:80bfd663457d6bab8f12c97a6023bd681ceca2a3e9de8279e995665a33a2b956
TOOLBOX_IMAGE=alpine/k8s:1.37.3@sha256:13dc944ef9f90986517337e9145e0f25457a825ff2b5c285e06252542326e5aa
# What upstream's 1.3.0 chart runs, pulled before installing: pulled during the
# install, they delay Postgres's volume and the backend past its progress deadline.
UPSTREAM_IMAGES="nvcr.io/nvidia/auto-ontology:1.3.0 nvcr.io/nvidia/auto-ontology-frontend:1.3.0 pgvector/pgvector:pg17 busybox:1.36"
COLLECTOR_IMAGE=otel/opentelemetry-collector:0.167.0@sha256:5aa3a4501ec3748a48ec7bc1558ce8803d8250f3f859cd8fbc789f3f771dac83
UPSTREAM_CHART=https://helm.ngc.nvidia.com/nvidia/charts/auto-ontology-1.3.0.tgz

CLUSTER=aoa-e2e-k3s
TOOLBOX=aoa-e2e-toolbox
NS=aoa
TAG=e2e
APP=http://frontend:3000
# HTTPS from the gateway pod itself, with a test CA: upstream's web app refuses to
# start with an MCP address that is plain HTTP and not localhost.
GATEWAY=https://aoa-gateway:8080
ADMIN_EMAIL=admin@example.com
random() { od -An -N12 -tx1 /dev/urandom | tr -d ' \n'; }
ADMIN_PASSWORD="E2e$(random)"
PG_PASSWORD="e2e$(random)"

step() { printf '\n== %s\n' "$*"; }
fail() { printf '\nFAILED: %s\n' "$*" >&2; exit 1; }
pass() { printf '   ok  %s\n' "$*"; }
# has <text> <basic regex>: no pipe, so no SIGPIPE race under pipefail.
has() { grep -q -- "$2" <<<"$1"; }
# In the toolbox (kubectl, helm, bash 5), at the repository's root.
tb() { docker exec -i -e AOA_CONTENT_DIR=/w "$TOOLBOX" "$@"; }
kc() { tb kubectl -n "$NS" "$@"; }
aoa() { tb bash scripts/aoa k8s "$@" --namespace "$NS"; }
# Exactly `want` lines of `text` contain `pattern`.
expect_count() {
    local want="$1" pattern="$2" text="$3" what="$4" got
    got="$(printf '%s\n' "$text" | grep -cF -- "$pattern" || true)"
    [ "$got" = "$want" ] || { printf '%s\n' "$text"; fail "$what: expected $want line(s) with '$pattern', found $got"; }
    pass "$what"
}

cleanup() {
    status=$?
    if [ "$status" != 0 ] && docker inspect "$TOOLBOX" >/dev/null 2>&1; then
        step "State at failure"
        kc get pods,jobs -o wide 2>/dev/null || true
        kc logs -l app.kubernetes.io/component=gateway --tail=30 --prefix 2>/dev/null || true
    fi
    if [ "${AOA_E2E_KEEP:-}" = 1 ]; then
        echo "Cluster kept: docker exec -it $TOOLBOX kubectl -n $NS get pods   (remove: docker rm -f $TOOLBOX $CLUSTER)"
    else
        docker rm -f "$TOOLBOX" "$CLUSTER" >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT

docker rm -f "$TOOLBOX" "$CLUSTER" >/dev/null 2>&1 || true

step "Build this repository's images"
docker build -q -t "aoa-gateway:$TAG" mcp-gateway >/dev/null
docker build -q -t "aoa-model-gate:$TAG" model-gate >/dev/null
docker build -q -t "aoa-tools:$TAG" -f tools/Dockerfile . >/dev/null
pass "aoa-gateway, aoa-model-gate, aoa-tools tagged $TAG"

step "Start k3s"
docker run -d --name "$CLUSTER" --privileged --tmpfs /run --tmpfs /var/run \
    "$K3S_IMAGE" server --disable=metrics-server --disable=traefik >/dev/null
for _ in $(seq 1 90); do
    has "$(docker exec "$CLUSTER" kubectl get nodes 2>/dev/null || true)" " Ready" && break
    sleep 2
done
has "$(docker exec "$CLUSTER" kubectl get nodes)" " Ready" || fail "the k3s node did not become ready"
docker run -d --name "$TOOLBOX" --network "container:$CLUSTER" -v "$HOST_REPO:/w:ro" -w /w \
    --entrypoint sleep "$TOOLBOX_IMAGE" infinity >/dev/null
docker exec "$CLUSTER" cat /etc/rancher/k3s/k3s.yaml | tb sh -c 'mkdir -p /root/.kube && cat > /root/.kube/config'
for image in aoa-gateway aoa-model-gate aoa-tools; do
    docker save "$image:$TAG" | docker exec -i "$CLUSTER" ctr -n k8s.io images import - >/dev/null
done
for image in $UPSTREAM_IMAGES $COLLECTOR_IMAGE; do
    docker exec "$CLUSTER" crictl pull "$image" >/dev/null
done
pass "k3s ready; images imported and pulled"

step "Collector, content, both charts"
tb kubectl create namespace "$NS" >/dev/null
kc apply -f - >/dev/null <<EOF
apiVersion: v1
kind: ConfigMap
metadata: {name: otel-collector}
data:
  config.yaml: |
    receivers:
      otlp: {protocols: {http: {endpoint: "0.0.0.0:4318"}}}
    exporters:
      debug: {verbosity: detailed}
    service:
      pipelines:
        traces: {receivers: [otlp], exporters: [debug]}
        metrics: {receivers: [otlp], exporters: [debug]}
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: otel-collector}
spec:
  selector: {matchLabels: {app: otel-collector}}
  template:
    metadata: {labels: {app: otel-collector}}
    spec:
      containers:
        - name: collector
          image: $COLLECTOR_IMAGE
          args: ["--config=/conf/config.yaml"]
          ports: [{containerPort: 4318}]
          volumeMounts: [{name: conf, mountPath: /conf}]
      volumes: [{name: conf, configMap: {name: otel-collector}}]
---
apiVersion: v1
kind: Service
metadata: {name: otel-collector}
spec:
  selector: {app: otel-collector}
  ports: [{port: 4318}]
EOF
aoa content >/dev/null
tb sh -ec '
    apk add -q openssl >/dev/null
    cd /tmp
    openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=aoa e2e test CA" -keyout ca.key -out ca.crt \
        -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" 2>/dev/null
    openssl req -newkey rsa:2048 -nodes -subj "/CN=aoa-gateway" -keyout tls.key -out tls.csr 2>/dev/null
    printf "%s\n" "subjectAltName=DNS:aoa-gateway,DNS:aoa-gateway.'"$NS"'.svc,DNS:aoa-gateway.'"$NS"'.svc.cluster.local" \
        "basicConstraints=critical,CA:FALSE" "keyUsage=critical,digitalSignature,keyEncipherment" \
        "extendedKeyUsage=serverAuth" "authorityKeyIdentifier=keyid" > ext
    openssl x509 -req -in tls.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 2 -extfile ext -out tls.crt 2>/dev/null'
kc create secret generic aoa-gateway-tls --type=kubernetes.io/tls \
    --from-file=tls.crt=/tmp/tls.crt --from-file=tls.key=/tmp/tls.key --from-file=ca.crt=/tmp/ca.crt >/dev/null
tb helm install aoa deploy/helm/aoa-accelerator -n "$NS" \
    --set upstream.secret.adminEmail="$ADMIN_EMAIL" --set upstream.secret.adminPassword="$ADMIN_PASSWORD" \
    --set upstream.secret.postgresPassword="$PG_PASSWORD" --set upstream.secret.modelsApiKey=nvapi-placeholder-not-a-key \
    --set publicUrls.app="$APP" --set publicUrls.gateway="$GATEWAY" \
    --set images.gateway.tag="$TAG" --set images.modelGate.tag="$TAG" --set images.tools.tag="$TAG" \
    --set gateway.tls.secretName=aoa-gateway-tls \
    --set observability.otlpEndpoint=http://otel-collector:4318 \
    --set observability.resourceAttributes=deployment.environment=e2e >/dev/null
tb helm install auto-ontology "$UPSTREAM_CHART" -n "$NS" -f deploy/helm/upstream-values.yaml \
    --set appUrl="$APP" --set mcpPublicUrl="$GATEWAY" >/dev/null
# Not helm --wait or rollout status: both give up on a Deployment past its progress deadline.
kc wait --for=condition=Available deploy --all --timeout=30m >/dev/null
kc wait --for=condition=complete job --all --timeout=15m >/dev/null
pass "upstream and the accelerator installed; every Deployment ready, every Job complete"

step "Bootstrap"
out="$(aoa bootstrap)"
printf '%s\n' "$out" | tail -n 12
# The gateway reads the registry from a Secret volume, which the kubelet refreshes within about a minute.
for pod in $(kc get pods -l app.kubernetes.io/component=gateway -o name); do
    for _ in $(seq 1 60); do
        has "$(kc exec "$pod" -- cat /var/lib/aoa/agent-registry.json 2>/dev/null || true)" onboarding.agent && break
        sleep 3
    done
    has "$(kc exec "$pod" -- cat /var/lib/aoa/agent-registry.json)" onboarding.agent || fail "$pod never saw the agent registry"
done
pass "accounts and tokens made; both gateway replicas know the agents"

step "Agents, first run"
marketing="$(aoa agent marketing_budget_guard)"
trace_id="$(printf '%s\n' "$marketing" | grep -o 'trace: [0-9a-f]\{32\}' | tail -n 1 | cut -d' ' -f2)"
expect_count 1 'decision:  AUTO_EXECUTE' "$marketing" "marketing: one shift runs unattended"
expect_count 1 'decision:  ESCALATE' "$marketing" "marketing: one shift goes to a human"
expect_count 1 "campaign_budget_shift: \$4,357.08" "$marketing" "marketing: the unattended shift is \$4,357.08"
expect_count 1 "campaign_budget_shift: \$29,117.01" "$marketing" "marketing: the escalated shift is \$29,117.01"
escalation="$(printf '%s\n' "$marketing" | grep 'decision:  ESCALATE' | sed 's/.*(id \([^,]*\),.*/\1/')"
onboarding="$(aoa agent onboarding_unblocker)"
expect_count 4 'decision:  ESCALATE' "$onboarding" "onboarding (shadow mode): four escalations"
ticket="$(printf '%s\n' "$onboarding" | grep 'decision:  ESCALATE' | head -n 1 | sed 's/.*(id \([^,]*\),.*/\1/')"

step "A human ruling, then the approved action carried out"
pending="$(aoa approve list)"
has "$pending" "${escalation:0:8}  campaign_budget_shift" || { printf '%s\n' "$pending"; fail "the escalation $escalation is not in the approver's queue"; }
pass "the escalation waits in the approver's queue"
ruled="$(aoa approve approve "$escalation" --note "e2e: approved by the test")"
expect_count 1 "approved by" "$ruled" "the approver's ruling is recorded"
ruled="$(aoa approve approve "$ticket" --note "e2e: approved by the test")"
expect_count 1 "approved by" "$ruled" "an onboarding escalation is approved (its connector is a dry run)"

step "Agents, second run: every repeat recognised"
marketing="$(aoa agent marketing_budget_guard)"
expect_count 1 '1 approved action(s) to carry out' "$marketing" "marketing: the approved shift is carried out"
expect_count 2 'a repeat; nothing done' "$marketing" "marketing: both shifts recognised as repeats"
onboarding="$(aoa agent onboarding_unblocker)"
expect_count 1 'executed by the gateway (dry run: would POST to' "$onboarding" "onboarding: the gateway carries out the approved ticket through its connector"
expect_count 3 'already in the decision ledger' "$onboarding" "onboarding: each open escalation answered by its request"
expect_count 1 'a repeat; nothing done' "$onboarding" "onboarding: the carried-out ticket recognised as a repeat"
scorecard="$(aoa autonomy)"
has "$scorecard" "campaign_budget_shift" || { printf '%s\n' "$scorecard"; fail "the scorecard does not list campaign_budget_shift"; }
pass "the autonomy scorecard runs"

step "NetworkPolicies"
probe() {   # probe <pod name> <component or ""> then host:port=want pairs
    local pod="$1" component="$2"; shift 2
    local labels="app.kubernetes.io/name=probe"
    [ -n "$component" ] && labels="app.kubernetes.io/name=aoa-accelerator,app.kubernetes.io/instance=aoa,app.kubernetes.io/component=$component"
    kc run "$pod" --image="aoa-tools:$TAG" --image-pull-policy=Never --labels="$labels" --restart=Never \
        --command -- sleep 600 >/dev/null
    kc wait --for=condition=Ready "pod/$pod" --timeout=2m >/dev/null
    sleep 5   # k3s's policy controller applies rules about a second after a pod starts
    kc exec -i "$pod" -- python - "$@" <<'EOF'
import socket, sys
bad = 0
for target in sys.argv[1:]:
    address, want = target.split("=")
    host, port = address.rsplit(":", 1)
    try:
        socket.getaddrinfo(host, int(port))
    except OSError:
        got = "no such host"   # a misspelt target must not pass as "closed"
    else:
        try:
            socket.create_connection((host, int(port)), timeout=4).close()
            got = "open"
        except OSError:
            got = "closed"
    bad += got != want
    print(f"   {'ok ' if got == want else 'BAD'}  {address:28} {got}")
sys.exit(1 if bad else 0)
EOF
}
# Upstream's Services: frontend, auto-ontology (backend), ingestion-service, postgres.
probe probe-agent agent aoa-gateway:8080=open postgres:5432=open frontend:3000=closed auto-ontology:3001=closed \
    ingestion-service:3002=closed aoa-mcp:3003=closed aoa-model-gate:8090=closed 1.1.1.1:443=closed \
    || fail "an agent pod reached something it must not, or missed the gateway"
probe probe-other "" aoa-gateway:8080=open frontend:3000=open postgres:5432=closed auto-ontology:3001=closed \
    ingestion-service:3002=closed aoa-mcp:3003=closed aoa-model-gate:8090=closed \
    || fail "a pod of no component reached something it must not"

step "An MCP client signs in through the gateway"
kc apply -f - >/dev/null <<EOF
apiVersion: v1
kind: Pod
metadata: {name: mcp-smoke}
spec:
  restartPolicy: Never
  containers:
    - name: smoke
      image: aoa-tools:$TAG
      imagePullPolicy: Never
      command: [python, tools/mcp_smoke.py]
      env:
        - {name: APP_URL, value: "$APP"}
        - {name: AUTO_ONTOLOGY_MCP_PUBLIC_URL, value: "$GATEWAY"}
        - {name: AUTO_ONTOLOGY_ADMIN_EMAIL, value: "$ADMIN_EMAIL"}
        - name: AUTO_ONTOLOGY_ADMIN_PASSWORD
          valueFrom: {secretKeyRef: {name: auto-ontology-secrets, key: AUTO_ONTOLOGY_ADMIN_PASSWORD}}
        - {name: SSL_CERT_FILE, value: /tls/ca.crt}
      volumeMounts: [{name: tls, mountPath: /tls, readOnly: true}]
  volumes: [{name: tls, secret: {secretName: aoa-gateway-tls}}]
EOF
kc wait --for=jsonpath='{.status.phase}'=Succeeded pod/mcp-smoke --timeout=3m >/dev/null || { kc logs mcp-smoke; fail "the MCP smoke test failed"; }
kc logs mcp-smoke | sed 's/^/   /'

step "Traces and metrics at the collector"
logs=""
for _ in $(seq 1 30); do
    logs="$(kc logs deploy/otel-collector --tail=-1)"
    if has "$logs" "aoa.gateway.proposals" && has "$logs" "aoa.model_gate.calls"; then break; fi
    sleep 5
done
has "$logs" "Trace ID *: $trace_id" || fail "no span of the agent's run (trace $trace_id) reached the collector"
pass "the marketing agent's run is one trace ($trace_id)"
has "$logs" "aoa.decision: Str(AUTO_EXECUTE)" || fail "no span carries a policy decision"
pass "gateway spans carry the policy decision"
has "$logs" "service.name: Str(aoa-model-gate)" || fail "no telemetry from the model gate"
pass "the model gate exports spans for upstream's model calls"
for metric in aoa.gateway.requests aoa.gateway.proposals aoa.gateway.rulings aoa.model_gate.calls; do
    has "$logs" "Name: $metric\$" || fail "metric $metric did not arrive"
done
pass "metrics: requests, proposals, rulings, model calls"

step "Passed"
