# Security

## Scope

This is a proof of concept intended to run on a developer machine. It has not been security-reviewed and should not be exposed to a network or pointed at real data without your own review. In particular:

- every query against the warehouse runs as one shared read-only role (no per-user row or column security)
- gateway budgets and policy counters are in memory and reset on restart
- redaction masks e-mail patterns only
- all published ports bind to `127.0.0.1`; do not change that without adding TLS and an authenticating reverse proxy

[`docs/GAPS.md`](docs/GAPS.md) lists the open items in full.

## Secrets

`scripts/setup.ps1` generates every secret into `.env`, which is git-ignored, as is `var/` (agent token, audit log). Never commit either. If a secret is exposed, run `.\scripts\setup.ps1 -Force` followed by `.\scripts\stack.ps1 destroy` and start again; rotate your model API key with its provider.

## Reporting a vulnerability

For issues in this repository, please use GitHub's private vulnerability reporting ("Report a vulnerability" under the repository's Security tab) rather than a public issue.

For issues in NVIDIA Auto Ontology itself, follow the process in the upstream repository's `SECURITY.md`.
