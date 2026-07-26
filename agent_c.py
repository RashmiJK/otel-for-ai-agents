import asyncio
from pprint import pprint

import config  # noqa: F401 — loads .env as a side effect of import
from claude_agent_sdk import query, ClaudeAgentOptions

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
    "OTEL_SERVICE_NAME": "agent_c",
    "OTEL_RESOURCE_ATTRIBUTES": "service.version=0.0.1,deployment.environment=dev",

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
    async def _main():
        async for message in run(
            "What is Resource in Opentelemetry? Please provide a brief explanation and a link to the relevant documentation."
        ):
            if hasattr(message, "result"):
                pprint(message.result)
    while True:
        try:
            asyncio.run(_main())
        except KeyboardInterrupt:
            print("Exiting...")
            break
