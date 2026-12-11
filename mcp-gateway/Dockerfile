# Base image pinned by digest; refresh deliberately (docker buildx imagetools inspect python:3.12-slim).
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
# Every package pinned with hashes (compiled from requirements.in); pip refuses anything else.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY app.py approvals.py guardrails.py policy.py ledger.py ledger_store.py connectors.py telemetry.py warehouse.py ./
# The approval page (/approvals): one HTML file, its script and styles.
COPY web ./web
# The ledger's schema and setup script. Kubernetes copies them out of this image
# into the setup Job, which runs them on the Postgres image (psql).
COPY sql ./sql

# Unprivileged: the gateway needs no write access beyond its audit directory.
RUN useradd --system --uid 10001 --home /app aoa \
 && mkdir -p /var/log/aoa && chown aoa /var/log/aoa
USER aoa

EXPOSE 8080
# HTTPS when UVICORN_SSL_CERTFILE and UVICORN_SSL_KEYFILE name a certificate and key
# (uvicorn reads its options from UVICORN_* variables); plain HTTP otherwise.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os,ssl,sys,urllib.request; tls=bool(os.environ.get('UVICORN_SSL_CERTFILE')); url=('https' if tls else 'http')+'://127.0.0.1:8080/health'; ctx=ssl._create_unverified_context() if tls else None; sys.exit(0 if urllib.request.urlopen(url, timeout=3, context=ctx).status == 200 else 1)"

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080", "--no-server-header"]
