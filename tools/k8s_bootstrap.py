"""Run the bootstrap inside Kubernetes, keeping what it writes in Secrets.

On Docker Compose the bootstrap keeps its files under var/ on the operator's
machine. In a cluster it runs as a Job (the chart's `<release>-bootstrap`
CronJob, started by hand) whose var/ is scratch space, so this wrapper:

1. loads the tokens kept from earlier runs, so a working token is reused and
   not minted again;
2. runs tools/bootstrap.py unchanged;
3. stores what it wrote in three Secrets:
     AOA_K8S_TOKENS_SECRET       every API token it holds (agents and approvers)
     AOA_K8S_CREDENTIALS_SECRET  each agent's own token, one key per workflow
                                 (<workflow>.json); a workflow's CronJob mounts
                                 only its own key
     AOA_K8S_REGISTRY_SECRET     agent-registry.json and people.json, which the
                                 gateway reads (fingerprints and roles, no token)

It talks to the Kubernetes API with the Job's service account, which the chart
allows to read and replace those three Secrets and to create them.
"""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

import httpx
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bootstrap  # noqa: E402

ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")


class Secrets:
    """The few Secret operations the bootstrap needs, in its own namespace."""

    def __init__(self) -> None:
        if not (ACCOUNT / "token").exists():
            raise SystemExit("k8s_bootstrap: no service account token; this runs only inside the cluster")
        self.namespace = (ACCOUNT / "namespace").read_text(encoding="utf-8").strip()
        self.http = httpx.Client(
            base_url="https://kubernetes.default.svc",
            verify=str(ACCOUNT / "ca.crt"),
            headers={"authorization": "Bearer " + (ACCOUNT / "token").read_text(encoding="utf-8").strip()},
            timeout=30.0,
        )

    def _path(self, name: str = "") -> str:
        return f"/api/v1/namespaces/{self.namespace}/secrets" + (f"/{name}" if name else "")

    def read(self, name: str) -> dict[str, str]:
        response = self.http.get(self._path(name))
        if response.status_code == 404:
            return {}
        response.raise_for_status()
        return {k: base64.b64decode(v).decode("utf-8") for k, v in (response.json().get("data") or {}).items()}

    def write(self, name: str, files: dict[str, str]) -> None:
        body = {
            "apiVersion": "v1",
            "kind": "Secret",
            "type": "Opaque",
            "metadata": {"name": name, "labels": {"app.kubernetes.io/managed-by": "aoa-bootstrap"}},
            "data": {k: base64.b64encode(v.encode("utf-8")).decode("ascii") for k, v in sorted(files.items())},
        }
        response = self.http.put(self._path(name), json=body)
        if response.status_code == 404:
            response = self.http.post(self._path(), json=body)
        if response.status_code >= 400:
            raise SystemExit(f"k8s_bootstrap: could not write Secret {name}: HTTP {response.status_code} {response.text[:300]}")


def files_in(directory: Path) -> dict[str, str]:
    if not directory.is_dir():
        return {}
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(directory.glob("*.json"))}


def credentials_by_workflow() -> dict[str, str]:
    """Each contract's agent token, under the workflow's name, as its CronJob mounts it."""
    found: dict[str, str] = {}
    for path in sorted((bootstrap.CONTENT / "workflows").glob("*.yaml")):
        spec = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        identity = str((spec.get("agent") or {}).get("identity") or "")
        held = bootstrap.CREDENTIALS_DIR / (identity.split("@")[0] + ".json")
        if identity and held.exists():
            found[f"{spec.get('name') or path.stem}.json"] = held.read_text(encoding="utf-8")
    return found


def main() -> int:
    names = {key: os.environ.get(key, "") for key in
             ("AOA_K8S_TOKENS_SECRET", "AOA_K8S_CREDENTIALS_SECRET", "AOA_K8S_REGISTRY_SECRET")}
    missing = [key for key, value in names.items() if not value]
    if missing:
        raise SystemExit(f"k8s_bootstrap: {', '.join(missing)} not set")
    secrets = Secrets()

    kept = secrets.read(names["AOA_K8S_TOKENS_SECRET"])
    for file_name, text in kept.items():
        bootstrap.write_private(bootstrap.SECRETS_DIR / file_name, json.loads(text))
    bootstrap.say(f"loaded {len(kept)} token(s) kept from earlier runs")

    try:
        result = bootstrap.main()
    finally:
        # Stored even when the bootstrap stops part way, so a token it minted is not lost.
        tokens = files_in(bootstrap.SECRETS_DIR)
        if tokens:
            secrets.write(names["AOA_K8S_TOKENS_SECRET"], tokens)
        credentials = credentials_by_workflow()
        if credentials:
            secrets.write(names["AOA_K8S_CREDENTIALS_SECRET"], credentials)
    # Written only by a run that reached the registration step, so a failed run
    # never replaces the gateway's registry with an empty one.
    registry = {p.name: p.read_text(encoding="utf-8")
                for p in (bootstrap.REGISTRY, bootstrap.SIGN_IN_ROLES) if p.exists()}
    if len(registry) == 2:
        secrets.write(names["AOA_K8S_REGISTRY_SECRET"], registry)
        bootstrap.say(f"stored the registry in Secret {names['AOA_K8S_REGISTRY_SECRET']}; the gateway reads it within a minute")
    bootstrap.say(f"stored {len(tokens)} token(s) in Secret {names['AOA_K8S_TOKENS_SECRET']}, and "
                  f"{len(credentials)} workflow agent credential(s) in Secret {names['AOA_K8S_CREDENTIALS_SECRET']}")
    return result


if __name__ == "__main__":
    sys.exit(main())
