import asyncio
from pprint import pprint

import config  # noqa: F401 — loads .env as a side effect of import

from claude_agent_sdk import (
    ClaudeAgentOptions,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    ResultMessage,
    query,
)
from opentelemetry import trace

import telemetry
from safe_tools import why_blocked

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
    # Send counters as running totals. The CLI's default is "delta" (only what's new), which
    # Prometheus-style backends drop, so its token and cost metrics would never show up.
    "OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE": "cumulative",
    # Standard OTLP resource attributes. These are used to identify the service in the backend.
    "OTEL_SERVICE_NAME": "agentc-cli",
    "OTEL_RESOURCE_ATTRIBUTES": "service.version=0.0.1,deployment.environment=dev",
    # Enable logging of user prompts to the backend.
    "OTEL_LOG_USER_PROMPTS": "1",
    "OTEL_LOG_TOOL_DETAILS": "1",
    "OTEL_LOG_TOOL_CONTENT": "1",
    "OTEL_LOG_RAW_API_BODIES": "1",
}

# Test prompt for `uv run agent_c.py`; app.py also shows it as an example pill.
EXAMPLE_PROMPT = "Search the OpenTelemetry docs: what is an exporter? Cite sources."


def record_usage(result: ResultMessage) -> None:
    """Put the whole run's tokens and cost on the current span (`agent_run`)."""
    usage = result.usage or {}
    # Claude's `input_tokens` leaves out cached input; OTel's attribute includes it.
    input_tokens = sum(
        usage.get(key) or 0
        for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    )
    span = trace.get_current_span()
    span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
    span.set_attribute("gen_ai.usage.output_tokens", usage.get("output_tokens") or 0)
    if result.total_cost_usd is not None:
        span.set_attribute("agent.cost_usd", result.total_cost_usd)  # the SDK's estimate


async def check_shell(
    hook_input: HookInput, tool_use_id: str | None, context: HookContext
) -> HookJSONOutput:
    """Hook: Claude Code calls this before each Bash command and obeys the answer."""
    if hook_input["hook_event_name"] != "PreToolUse":
        return {}
    reason = why_blocked(hook_input["tool_input"].get("command", ""))
    if reason is None:
        return {}  # no objection, so the command runs
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


async def run(prompt: str):
    options = ClaudeAgentOptions(
        mcp_servers={
            "opentelemetry-docs": {
                "type": "http",
                "url": "https://opentelemetry.mcp.kapa.ai",
            }
        },
        # The only built-in tools Claude is offered; Write, WebSearch and the rest are hidden.
        tools=["Bash", "Read", "Glob"],
        # Pre-approved, so they run without asking. This does not limit what Bash can run...
        allowed_tools=[
            "Bash",
            "Read",
            "Glob",
            "mcp__opentelemetry-docs__search_open_telemetry_knowledge_sources",
        ],
        # ...so this hook checks each command first. If the hook itself fails, block.
        hooks={"PreToolUse": [HookMatcher("Bash", [check_shell], on_failure="block")]},
        disallowed_tools=["Read(//**/.env*)"],  # .env files hold API keys
        # Pinned: otherwise the CLI picks its own default, which can change between versions.
        model="claude-opus-5-5",
        # Isolate the CLI from the machine it runs on, so every clone gets the same agent:
        # - setting_sources=[]: no user/project settings, output style, plugins or CLAUDE.md.
        # - strict_mcp_config: only the MCP servers listed above.
        # - CLAUDE_CODE_DISABLE_AUTO_MEMORY: no Claude Code memory (the two options miss it).
        setting_sources=[],
        strict_mcp_config=True,
        env={**OTEL_ENV, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"},
    )
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, ResultMessage):
            record_usage(message)
        yield message


if __name__ == "__main__":
    # Minimal app-level telemetry, separate from the CLI subprocess's own
    # telemetry (OTEL_ENV above). telemetry.traced_run() records the run:
    # - Traces: real parent-child linkage — the Claude Agent SDK
    #   auto-injects TRACEPARENT/TRACESTATE into the CLI subprocess, so its
    #   claude_code.interaction span becomes a child of the agent_run span
    #   instead of a disconnected root trace.
    # - Metrics: no parent-child concept in OTel's data model — agentc-cli
    #   and agentc-app metrics stay two independent streams, associated
    #   only by sharing the same Resource attributes (telemetry.build_resource).
    # - Logs: in between — a log emitted while agent_run is active
    #   auto-picks up its trace_id/span_id via LoggingHandler, correlating
    #   it to that span, even though logs (like metrics) have no
    #   parent-child structure of their own.
    tracer_provider = telemetry.setup_tracing("agentc-app")
    meter_provider = telemetry.setup_metrics("agentc-app")
    logger_provider = telemetry.setup_logging("agentc-app")

    async def _main():
        async for message in telemetry.traced_run("C", run, EXAMPLE_PROMPT):
            if hasattr(message, "result"):
                pprint(message.result)

    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        print("Exiting...")
    finally:
        tracer_provider.force_flush()
        meter_provider.force_flush()
        logger_provider.force_flush()
