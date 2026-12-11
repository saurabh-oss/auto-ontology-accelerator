# Tools image: runs the pack verifier, the bootstrap and the sample agents so
# that nothing has to be installed on the host besides Docker.
# Base image pinned by digest; refresh deliberately (docker buildx imagetools inspect python:3.12-slim).
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY tools/requirements.txt /tmp/requirements.txt
# Every package pinned with hashes (compiled from requirements.in); pip refuses anything else.
RUN pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt

# The code, for Kubernetes, where nothing is mounted over it. Compose mounts the
# repository at /work, which hides these copies. Content (packs, policies,
# workflows, agent modules, sources.yaml) is never baked in: it is mounted.
COPY tools/ /work/tools/
COPY agents/run.py agents/runtime.py /work/agents/
COPY mcp-gateway/*.py /work/mcp-gateway/
COPY synthetic-data/ /work/synthetic-data/

# Unprivileged, like the gateway and the model gate. Agents run from this image too.
RUN useradd --system --uid 10003 --home-dir /tmp --no-create-home aoa
ENV HOME=/tmp
USER aoa

WORKDIR /work
