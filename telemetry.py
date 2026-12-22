"""Shared, app-level telemetry setup for both agents.

- Defines functions only; importing this module has no side effects.
- Callers (each agent's __main__, later app.py) call the setup once at startup.
- Providers are process-wide globals: after setup, any code calling
  trace.get_tracer(...) exports through the same pipeline.
"""

import logging
from dataclasses import dataclass

from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.metrics import Counter, Histogram
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

OTLP_ENDPOINT = "http://localhost:4318"  # the OpenTelemetry Collector

RUN_DURATION = "agent.run.duration"
# Agent runs take seconds to minutes; the SDK's default buckets top out at 10,000.
RUN_DURATION_BUCKETS_S = (1, 2, 5, 10, 20, 30, 45, 60, 90, 120, 180, 300)

_tracer_provider: TracerProvider | None = None
_meter_provider: MeterProvider | None = None
_logger_provider: LoggerProvider | None = None


def build_resource(service_name: str) -> Resource:
    return Resource.create(
        {
            "service.name": service_name,
            "service.version": "0.0.1",
            "deployment.environment": "dev",
        }
    )


def setup_tracing(service_name: str) -> TracerProvider:
    """Create and register the global TracerProvider. Safe to call more than once."""
    global _tracer_provider
    if _tracer_provider is not None:
        return _tracer_provider

    provider = TracerProvider(resource=build_resource(service_name))
    # Batched: spans queue up and export from a background thread, so a slow or
    # unreachable Collector never blocks the app (scripts call force_flush() at exit).
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{OTLP_ENDPOINT}/v1/traces"))
    )
    trace.set_tracer_provider(provider)
    _tracer_provider = provider
    return provider


def setup_metrics(service_name: str) -> MeterProvider:
    """Create and register the global MeterProvider. Safe to call more than once."""
    global _meter_provider
    if _meter_provider is not None:
        return _meter_provider

    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{OTLP_ENDPOINT}/v1/metrics"),
        export_interval_millis=3000,
    )
    duration_view = View(
        instrument_name=RUN_DURATION,
        aggregation=ExplicitBucketHistogramAggregation(boundaries=RUN_DURATION_BUCKETS_S),
    )
    provider = MeterProvider(
        resource=build_resource(service_name),
        metric_readers=[reader],
        views=[duration_view],
    )
    metrics.set_meter_provider(provider)
    _meter_provider = provider
    return provider


@dataclass(frozen=True)
class RunMetrics:
    count: Counter
    duration: Histogram


def create_run_metrics() -> RunMetrics:
    """Shared run instruments; record with an `agent` attribute ("C" or "L")."""
    meter = metrics.get_meter("otel-agents-app")
    return RunMetrics(
        count=meter.create_counter(
            "agent.run.count",
            unit="{run}",
            description="Number of agent runs started",
        ),
        duration=meter.create_histogram(
            RUN_DURATION,
            unit="s",
            description="Time spent running an agent prompt end-to-end",
        ),
    )


def _not_from_otel_sdk(record: logging.LogRecord) -> bool:
    # The SDK's own warnings (e.g. "failed to export") would otherwise be
    # exported through the same pipeline they are complaining about.
    return not record.name.startswith("opentelemetry")


def setup_logging(service_name: str) -> LoggerProvider:
    """Send Python logs to the Collector and the terminal. Safe to call more than once."""
    global _logger_provider
    if _logger_provider is not None:
        return _logger_provider

    # Build the OpenTelemetry sender (provider -> batch processor -> exporter).
    provider = LoggerProvider(resource=build_resource(service_name))
    provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{OTLP_ENDPOINT}/v1/logs"))
    )
    set_logger_provider(provider)

    # Build two handlers: one for OpenTelemetry, one for the terminal.
    otel_handler = LoggingHandler(logger_provider=provider)
    otel_handler.addFilter(_not_from_otel_sdk)
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.WARNING)

    # Get the root logger. WARNING keeps library INFO/DEBUG noise out.
    root = logging.getLogger()
    root.setLevel(logging.WARNING)

    # Attach both handlers to root, so they cover every logger that propagates.
    root.addHandler(otel_handler)
    root.addHandler(console_handler)

    # Also route warnings.warn(...) messages through logging.
    logging.captureWarnings(True)

    _logger_provider = provider
    return provider


def get_app_logger(name: str) -> logging.Logger:
    """A logger for our own code: INFO and above, exported via the root handler."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    return logger


_langchain_instrumented = False


def instrument_langchain() -> None:
    """Auto-instrument LangChain/LangGraph with OpenInference (after setup_tracing)."""
    global _langchain_instrumented
    if _langchain_instrumented:
        return
    if _tracer_provider is None:
        raise RuntimeError("Call setup_tracing() before instrument_langchain().")

    # Imported here so Agent C runs never load LangChain.
    from openinference.instrumentation.langchain import LangChainInstrumentor

    LangChainInstrumentor().instrument(tracer_provider=_tracer_provider)
    _langchain_instrumented = True
