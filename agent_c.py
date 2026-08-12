import asyncio
import time
from pprint import pprint

import config  # noqa: F401 — loads .env as a side effect of import
from claude_agent_sdk import query, ClaudeAgentOptions
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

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
    # Minimal app-level tracer, separate from the CLI subprocess's own telemetry
    # (OTEL_ENV above). Its purpose here is to link traces to this application.
    # Claude Agent SDK auto-injects TRACEPARENT/TRACESTATE
    # into the CLI subprocess and its claude_code.interaction span becomes a
    # child of this one, instead of a disconnected root trace.
    provider = TracerProvider(resource=Resource.create({"service.name": "agentc-app"}))
    provider.add_span_processor(
        SimpleSpanProcessor(OTLPSpanExporter(endpoint="http://localhost:4318/v1/traces"))
    )
    trace.set_tracer_provider(provider)
    tracer = trace.get_tracer("agentc-app-tracer")

    async def _main():
        async for message in run(
#            "What is Resource in Opentelemetry? Please provide a brief explanation and a link to the relevant documentation."
             "Search the OpenTelemtry documentation and provide a brief information on what is an exporter in OpenTelemetry. Inlcude citations."
        ):
            if hasattr(message, "result"):
                pprint(message.result)

    try:
        with tracer.start_as_current_span("agent_c_manual_run"):
            asyncio.run(_main())
        time.sleep(5)
    except KeyboardInterrupt:
        print("Exiting...")
