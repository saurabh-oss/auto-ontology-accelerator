"""OpenTelemetry for the model gate: traces and metrics, off unless configured.

Nothing is exported unless OTEL_EXPORTER_OTLP_ENDPOINT (or the traces- or
metrics-specific variant) names an OTLP/HTTP collector; OTEL_SDK_DISABLED=true
turns it off again. The standard OTEL_* variables apply.

What goes out: one span per model call (model, path, attempts, time queued and
backing off, status, tokens), and counters for calls, tokens and rate-limit
refusals, plus a histogram of time spent queued. Never prompts, replies or the
caller's key. Token counts are the provider's own ``usage`` figures; a streamed
reply carries them only if the caller asked for them, so calls whose reply had
none are counted apart rather than guessed.
"""

from __future__ import annotations

import logging
import os
from typing import Mapping

from opentelemetry import metrics, propagate, trace
from opentelemetry.context import Context
from opentelemetry.metrics import MeterProvider
from opentelemetry.trace import TracerProvider

logger = logging.getLogger("aoa.model-gate.telemetry")


def configured(env: Mapping[str, str] = os.environ) -> bool:
    if (env.get("OTEL_SDK_DISABLED") or "").strip().lower() == "true":
        return False
    return any(env.get(name) for name in (
        "OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT",
    ))


class Telemetry:
    def __init__(self, tracer_provider: TracerProvider | None = None, meter_provider: MeterProvider | None = None) -> None:
        self.enabled = tracer_provider is not None or meter_provider is not None
        self._tracer_provider = tracer_provider or trace.NoOpTracerProvider()
        self._meter_provider = meter_provider or metrics.NoOpMeterProvider()
        self.tracer = self._tracer_provider.get_tracer("aoa.model_gate")
        meter = self._meter_provider.get_meter("aoa.model_gate")
        self.calls = meter.create_counter(
            "aoa.model_gate.calls", unit="{call}", description="Model calls answered, by model and status.")
        self.tokens = meter.create_counter(
            "aoa.model_gate.tokens", unit="{token}", description="Tokens the provider reported, by model and type.")
        self.unmetered = meter.create_counter(
            "aoa.model_gate.calls_without_usage", unit="{call}", description="Successful calls whose reply reported no usage.")
        self.rate_limited = meter.create_counter(
            "aoa.model_gate.rate_limited", unit="{response}", description="429 responses from the provider, retried or returned.")
        self.queue_wait = meter.create_histogram(
            "aoa.model_gate.queue_wait", unit="s", description="Time a call waited for the shared pacing budget.")

    @classmethod
    def from_env(cls, service: str = "aoa-model-gate") -> "Telemetry":
        if not configured():
            return cls()
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.metrics import MeterProvider as SdkMeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider as SdkTracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({} if os.environ.get("OTEL_SERVICE_NAME") else {"service.name": service})
        tracer_provider = SdkTracerProvider(resource=resource)
        tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        meter_provider = SdkMeterProvider(resource=resource, metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())])
        logger.info("OpenTelemetry export on: %s", os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "per-signal endpoints")
        return cls(tracer_provider, meter_provider)

    @staticmethod
    def extract(headers: Mapping[str, str]) -> Context:
        return propagate.extract(headers)

    def shutdown(self) -> None:
        for provider in (self._tracer_provider, self._meter_provider):
            shutdown = getattr(provider, "shutdown", None)
            if shutdown is not None:
                try:
                    shutdown()
                except Exception:   # noqa: BLE001 - a collector that is gone must not stop a shutdown
                    logger.warning("telemetry shutdown failed", exc_info=True)
