"""Shared, app-level telemetry setup for both agents.

- Defines functions only; importing this module has no side effects.
- Callers (each agent's __main__, and otel_setup.py for app.py) call the setup once at startup.
- Providers are process-wide globals: after setup, any code calling
  trace.get_tracer(...) exports through the same pipeline.
"""

import logging
import os
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import TypeVar

from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.metrics import Counter, Histogram
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

# The Collector's address, changeable with OTel's standard variable. agent_c.py passes it on
# to the Claude CLI, so both send to the same place.
OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")

RUN_DURATION = "agent.run.duration"
# Agent runs take seconds to minutes; the SDK's default buckets top out at 10,000.
RUN_DURATION_BUCKETS_S = (1, 2, 5, 10, 20, 30, 45, 60, 90, 120, 180, 300)

_tracer_provider: TracerProvider | None = None
_meter_provider: MeterProvider | None = None
_logger_provider: LoggerProvider | None = None


def build_resource(service_name: str) -> Resource:
    return Resource.create({"service.name": service_name})


def setup_tracing(service_name: str) -> TracerProvider:
    """Create and register the global TracerProvider. Safe to call more than once."""
    global _tracer_provider
    if _tracer_provider is not None:
        return _tracer_provider

    provider = TracerProvider(resource=build_resource(service_name))
    # Batched: spans queue up and export from a background thread, so a slow or
    # unreachable Collector never blocks the app (scripts call force_flush() at exit).
    # Sent every second (default: 5 s), so a finished run's trace can be opened sooner.
    provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(endpoint=f"{OTLP_ENDPOINT}/v1/traces"),
            schedule_delay_millis=1000,
        )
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
    # log_code_attributes adds the file, function and line that wrote each log.
    otel_handler = LoggingHandler(logger_provider=provider, log_code_attributes=True)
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


_run_metrics: RunMetrics | None = None

T = TypeVar("T")  # whatever message type the agent's run() yields


async def traced_run(
    agent: str,
    run_fn: Callable[[str], AsyncIterator[T]],
    prompt: str,
    on_start: Callable[[str], None] | None = None,
) -> AsyncIterator[T]:
    """Run one agent prompt with the shared run telemetry, passing every message through.

    - Span `agent_run` (attribute `agent.name`), current for the whole run, so the
      agent's own spans nest under it (Agent L: OpenInference; Agent C: the CLI,
      via TRACEPARENT). An exception is recorded on the span and marks it as an error.
    - Metrics `agent.run.count` / `agent.run.duration` with `{"agent": agent}`.
    - A "Starting agent run: Agent C|L" log from the `agent_run` logger, linked to
      the span (the agent is also in its `agent.name` attribute, for filtering).
    - `on_start`, if given, receives the trace id before the agent runs, so the caller
      has it even when the run fails before its first message.
    - Call it from an `async def` (a Gradio async generator handler or asyncio.run):
      one task drives every step, so the span stays current across the yields.
      A plain `def` generator handler would lose it after the first step.
    """
    global _run_metrics
    if _run_metrics is None:  # created once, after setup_metrics() has run
        _run_metrics = create_run_metrics()
    attrs = {"agent": agent}

    tracer = trace.get_tracer("otel-agents-app")
    with tracer.start_as_current_span("agent_run", attributes={"agent.name": agent}) as span:
        if on_start is not None:
            on_start(trace.format_trace_id(span.get_span_context().trace_id))
        _run_metrics.count.add(1, attrs)
        get_app_logger("agent_run").info(
            "Starting agent run: Agent %s", agent, extra={"agent.name": agent}
        )
        start = time.monotonic()
        try:
            async for message in run_fn(prompt):
                yield message
        finally:  # failed runs are timed too
            _run_metrics.duration.record(time.monotonic() - start, attrs)
