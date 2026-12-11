"""OpenTelemetry for the gateway: traces and metrics, off unless configured.

Nothing is exported unless OTEL_EXPORTER_OTLP_ENDPOINT (or the traces- or
metrics-specific variant) names an OTLP/HTTP collector; OTEL_SDK_DISABLED=true
turns it off again. The standard OTEL_* variables apply (service name, resource
attributes, headers, sampler). Without a collector the API is a no-op, but an
incoming W3C ``traceparent`` is still read, so the audit line of a request an
agent tagged carries the agent's trace id either way.

What goes out: one server span per request, named after its route, with the
caller's identity and role, the decision, the action and decision id; a child
span for the call to upstream and one for a policy decision; and counters for
requests, refusals, proposals, rulings and outcomes. Never tokens, parameters,
evidence SQL or reasons (which may quote a target).
"""

from __future__ import annotations

import logging
import os
from typing import Any, Mapping

from opentelemetry import metrics, propagate, trace
from opentelemetry.context import Context
from opentelemetry.metrics import MeterProvider
from opentelemetry.trace import Span, SpanKind, TracerProvider

logger = logging.getLogger("aoa.gateway.telemetry")

# Event fields copied onto the request's span, as attribute names.
SPAN_FIELDS = {
    "identity": "enduser.id",
    "role": "enduser.role",
    "credential": "aoa.credential",
    "decision": "aoa.decision",
    "reason": "aoa.reason",
    "action": "aoa.action",
    "decision_id": "aoa.decision_id",
    "mode": "aoa.mode",
    "repeat_of": "aoa.repeat_of",
    "policy_version": "aoa.policy_version",
    "tools": "aoa.tools",
    "route": "aoa.route",
}


def configured(env: Mapping[str, str] = os.environ) -> bool:
    """True when an OTLP endpoint is named and the SDK is not disabled."""
    if (env.get("OTEL_SDK_DISABLED") or "").strip().lower() == "true":
        return False
    return any(env.get(name) for name in (
        "OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT",
    ))


def sdk_providers(service: str) -> tuple[TracerProvider, MeterProvider]:
    """Tracer and meter providers exporting over OTLP/HTTP, configured by OTEL_* variables."""
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider as SdkMeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider as SdkTracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    # OTEL_SERVICE_NAME, when set, wins over the default name.
    resource = Resource.create({} if os.environ.get("OTEL_SERVICE_NAME") else {"service.name": service})
    tracer_provider = SdkTracerProvider(resource=resource)
    tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    meter_provider = SdkMeterProvider(resource=resource, metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())])
    return tracer_provider, meter_provider


class Telemetry:
    """The gateway's tracer and instruments. Providers are the app's own, never global."""

    def __init__(self, tracer_provider: TracerProvider | None = None, meter_provider: MeterProvider | None = None) -> None:
        self.enabled = tracer_provider is not None or meter_provider is not None
        self._tracer_provider = tracer_provider or trace.NoOpTracerProvider()
        self._meter_provider = meter_provider or metrics.NoOpMeterProvider()
        self.tracer = self._tracer_provider.get_tracer("aoa.gateway")
        meter = self._meter_provider.get_meter("aoa.gateway")
        self.requests = meter.create_counter(
            "aoa.gateway.requests", unit="{request}", description="Requests answered, by route, method and status.")
        self.duration = meter.create_histogram(
            "aoa.gateway.request.duration", unit="s", description="Time to the response's first byte.")
        self.refusals = meter.create_counter(
            "aoa.gateway.refusals", unit="{request}", description="Requests the gateway refused, by reason.")
        self.proposals = meter.create_counter(
            "aoa.gateway.proposals", unit="{proposal}", description="Policy decisions on proposed actions.")
        self.rulings = meter.create_counter(
            "aoa.gateway.rulings", unit="{ruling}", description="Human rulings on escalations.")
        self.outcomes = meter.create_counter(
            "aoa.gateway.outcomes", unit="{outcome}", description="Outcomes agents reported for decided actions.")

    @classmethod
    def from_env(cls, service: str = "aoa-gateway") -> "Telemetry":
        if not configured():
            return cls()
        tracer_provider, meter_provider = sdk_providers(service)
        logger.info("OpenTelemetry export on: %s", os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "per-signal endpoints")
        return cls(tracer_provider, meter_provider)

    @staticmethod
    def extract(headers: Mapping[str, str]) -> Context:
        return propagate.extract(headers)

    @staticmethod
    def inject(headers: dict[str, str]) -> None:
        """Write the current span's context into outgoing headers (replacing the caller's)."""
        propagate.inject(headers)

    def server_span(self, name: str, parent: Context) -> Any:
        return self.tracer.start_as_current_span(name, context=parent, kind=SpanKind.SERVER)

    @staticmethod
    def trace_id(span: Span) -> str | None:
        """The span's trace id as 32 hex digits; with export off, the caller's, if it sent one."""
        context = span.get_span_context()
        return format(context.trace_id, "032x") if context.is_valid else None

    def record(self, span: Span, event: dict[str, Any]) -> None:
        """Annotate the request's span and count the event. Called with every audit line."""
        if span.is_recording():
            for field, attribute in SPAN_FIELDS.items():
                value = event.get(field)
                if value is None or value == []:
                    continue
                span.set_attribute(attribute, [str(v) for v in value] if isinstance(value, list) else
                                   value if isinstance(value, (bool, int, float)) else str(value))
        route = str(event.get("route") or "")
        decision = str(event.get("decision") or "")
        if decision == "deny" and event.get("reason"):
            self.refusals.add(1, {"aoa.route": route, "aoa.reason": str(event["reason"])})
        if route == "/policy/evaluate" and event.get("action"):
            self.proposals.add(1, {"aoa.action": str(event["action"]), "aoa.decision": decision,
                                   "aoa.mode": str(event.get("mode") or "")})
        elif route == "/decisions/{id}/resolve":
            self.rulings.add(1, {"aoa.action": str(event.get("action") or ""), "aoa.verdict": decision})
        elif route == "/decisions/{id}/outcome":
            self.outcomes.add(1, {"aoa.action": str(event.get("action") or ""), "aoa.outcome": decision})

    def shutdown(self) -> None:
        for provider in (self._tracer_provider, self._meter_provider):
            shutdown = getattr(provider, "shutdown", None)
            if shutdown is not None:
                try:
                    shutdown()
                except Exception:   # noqa: BLE001 - a collector that is gone must not stop a shutdown
                    logger.warning("telemetry shutdown failed", exc_info=True)
