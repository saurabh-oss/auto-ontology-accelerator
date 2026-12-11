# Base image pinned by digest; refresh deliberately (docker buildx imagetools inspect python:3.12-slim).
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
# Every package pinned with hashes (compiled from requirements.in); pip refuses anything else.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY app.py telemetry.py ./

RUN useradd --system --uid 10002 --home /app aoa
USER aoa

EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8090/health', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8090", "--no-server-header"]
