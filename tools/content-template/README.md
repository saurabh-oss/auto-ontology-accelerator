# Decision-layer content

This directory holds what makes the Auto Ontology Accelerator yours: the numbers
your agents may rely on, the actions they may propose, and the workflows that tie
the two together. The accelerator's code (gateway, model gate, tools) stays in its
own repository; point it here with one line in its `.env`:

```
AOA_CONTENT_DIR=<absolute path of this directory>
```

Keep this directory in version control. Every change to it is a change to what
agents may do, so review it like code and run the verifiers in CI.

| Path | What goes in it | Checked by |
| --- | --- | --- |
| `sources.yaml` | The warehouses Auto Ontology reads, registered by `scripts/bootstrap.ps1`. Secrets as `${NAME}`, read from `.env`. | `bootstrap.ps1` tests each connection before registering it |
| `semantic-packs/*.yaml` | Certified KPIs: complete SQL, a golden value, tempting wrong queries (traps), and `guards:` for filters that must always apply. | `scripts/verify_packs.ps1` |
| `policies/*.yaml` | Actions agents may propose: fields, limits, approver roles, `duplicate` rule, `evidence.reads`, `verify` lookups, optionally `evidence.answers` (the certified answers a proposal must cite), `escalation` (expiry, a second approver, notify) and `execute` (a connector the gateway calls), an example and scenarios. Start each in `mode: shadow`. | `scripts/verify_policies.ps1` |
| `workflows/*.yaml` | One contract per workflow: the decision, its owner, the agent and approver identities, the KPIs and actions it uses, the rehearsal. | `scripts/verify_workflows.ps1` |
| `agents/*.py` | One module per workflow, for the shared loop `agents/runtime.py` in the accelerator. Optional: an agent in another language or framework only needs the gateway's HTTP calls. | `scripts/verify_workflows.ps1` (rehearsal) |

The accelerator repository's own `semantic-packs/`, `policies/`, `workflows/` and
`agents/` are a worked example of every file above; `docs/WORKFLOWS.md` explains
them step by step, and `scripts/init_content.ps1 <dir> -Example` copies them here
to start from.

The verifiers fail on an empty directory on purpose: a content directory that
declares nothing is far more often a wrong path than a real intention.
