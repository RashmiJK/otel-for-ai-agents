import asyncio
import logging
import time
from pprint import pprint

import config  # noqa: F401 — loads .env as a side effect of import
from claude_agent_sdk import query, ClaudeAgentOptions

# Shared across all three signals
from opentelemetry.sdk.resources import Resource

# Traces
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

# Metrics
from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

# Logs
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor

OTEL_ENV = {
    "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
    # Required for traces, which are in beta. Metrics and log events do not need this.
    "CLAUDE_CODE_ENHANCED_TELEMETRY_BETA": "1",
    # Choose an exporter per signal. Use otlp for the SDK; see the Note below.
    "OTEL_TRACES_EXPORTER": "otlp",
    "OTEL_METRICS_EXPORTER": "otlp",
    "OTEL_LOGS_EXPORTER": "otlp",
    # Standard OTLP transport configuration.
    "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4318",
    "OTEL_METRIC_EXPORT_INTERVAL": "1000",
    "OTEL_LOGS_EXPORT_INTERVAL": "1000",
    "OTEL_TRACES_EXPORT_INTERVAL": "1000",
    # Standard OTLP resource attributes. These are used to identify the service in the backend.
    "OTEL_SERVICE_NAME": "agentc-cli",
    "OTEL_RESOURCE_ATTRIBUTES": "service.version=0.0.1,deployment.environment=dev",
    # Enable logging of user prompts to the backend.
    "OTEL_LOG_USER_PROMPTS": "1",
    "OTEL_LOG_TOOL_DETAILS": "1",
    "OTEL_LOG_TOOL_CONTENT": "1",
    "OTEL_LOG_RAW_API_BODIES": "1",
}

async def run(prompt: str):
    options = ClaudeAgentOptions(
        mcp_servers={
            "opentelemetry-docs": {
                "type": "http",
                "url": "https://opentelemetry.mcp.kapa.ai",
            }
        },
        allowed_tools=[
            "Bash",
            "Read",
            "Glob",
            "mcp__opentelemetry-docs__search_open_telemetry_knowledge_sources",
        ],
        env=OTEL_ENV
    )
    async for message in query(prompt=prompt, options=options):
        yield message


if __name__ == "__main__":
    # Minimal app-level telemetry, separate from the CLI subprocess's own
    # telemetry (OTEL_ENV above):
    # - Traces: real parent-child linkage — the Claude Agent SDK
    #   auto-injects TRACEPARENT/TRACESTATE into the CLI subprocess, so its
    #   claude_code.interaction span becomes a child of agent_c_run below
    #   instead of a disconnected root trace.
    # - Metrics: no parent-child concept in OTel's data model — agentc-cli
    #   and agentc-app metrics stay two independent streams, associated
    #   only by sharing the same Resource attributes set here.
    # - Logs: in between — a log emitted while agent_c_run is active
    #   auto-picks up its trace_id/span_id via LoggingHandler, correlating
    #   it to that span, even though logs (like metrics) have no
    #   parent-child structure of their own.
    APP_RESOURCE = Resource.create({
        "service.name": "agentc-app",
        "service.version": "0.0.1",
        "deployment.environment": "dev",
    })

    # Traces
    tracer_provider = TracerProvider(resource=APP_RESOURCE)
    tracer_provider.add_span_processor(
        SimpleSpanProcessor(OTLPSpanExporter(endpoint="http://localhost:4318/v1/traces"))
    )
    trace.set_tracer_provider(tracer_provider)
    tracer = trace.get_tracer("agentc-app-tracer")

    # Metrics
    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint="http://localhost:4318/v1/metrics"),
        export_interval_millis=3000,
    )
    meter_provider = MeterProvider(resource=APP_RESOURCE, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)
    meter = metrics.get_meter("agentc-app-meter")
    run_counter = meter.create_counter(
        "agentc.app.run.count",
        unit="1",
        description="Number of agent_c runs started",
    )
    run_duration = meter.create_histogram(
        "agentc.app.run.duration",
        unit="ms",
        description="Time spent running an agent_c prompt end-to-end",
    )

    logger_provider = LoggerProvider(resource=APP_RESOURCE)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint="http://localhost:4318/v1/logs"))
    )
    set_logger_provider(logger_provider)
    app_logger = logging.getLogger("agentc-app")
    app_logger.addHandler(LoggingHandler(level=logging.INFO, logger_provider=logger_provider))
    app_logger.setLevel(logging.DEBUG)

    async def _main():
        async for message in run(
#            "What is Resource in Opentelemetry? Please provide a brief explanation and a link to the relevant documentation."
             "Search the OpenTelemtry documentation and provide a brief information on what is an exporter in OpenTelemetry. Inlcude citations."
        ):
            if hasattr(message, "result"):
                pprint(message.result)

    try:
        with tracer.start_as_current_span("agent_c_run"):
            run_counter.add(1)
            app_logger.info("Starting agent_c run")
            start = time.monotonic()
            asyncio.run(_main())
            run_duration.record((time.monotonic() - start) * 1000)
    except KeyboardInterrupt:
        print("Exiting...")
    finally:
        tracer_provider.force_flush()
        meter_provider.force_flush()
        logger_provider.force_flush()
