import asyncio
import glob as glob_module
import time

import config  # noqa: F401 — loads .env as a side effect of import

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_community.tools import ShellTool
from langchain_community.tools.file_management.read import ReadFileTool
from langchain_core.tools import tool
from langchain_mcp_adapters.client import MultiServerMCPClient
from opentelemetry import trace

import telemetry

mcp_client = MultiServerMCPClient(
    {
        "docs-langchain": {
            "url": "https://docs.langchain.com/mcp",
            "transport": "streamable_http",
        }
    }
)

# Bash/Read/Glob equivalents, for rough tool-access parity with agent_c.py.
shell_tool = ShellTool(ask_human_input=True)  # prompts before executing, unlike the default
read_tool = ReadFileTool()


@tool
def glob_tool(pattern: str) -> list[str]:
    """Find files matching a glob pattern (e.g. '**/*.py')."""
    return glob_module.glob(pattern, recursive=True)


model = init_chat_model("openai:gpt-4.1")


async def run(prompt: str):
    mcp_tools = await mcp_client.get_tools()
    agent = create_agent(model, tools=[shell_tool, read_tool, glob_tool, *mcp_tools])
    async for chunk in agent.astream(
        {"messages": [{"role": "user", "content": prompt}]}, stream_mode="updates"
    ):
        for update in chunk.values():
            for message in update["messages"]:
                yield message


if __name__ == "__main__":
    tracer_provider = telemetry.setup_tracing("agentl-app")
    telemetry.instrument_langchain()
    tracer = trace.get_tracer("agentl-app-tracer")

    meter_provider = telemetry.setup_metrics("agentl-app")
    run_metrics = telemetry.create_run_metrics()
    run_attrs = {"agent": "L"}

    logger_provider = telemetry.setup_logging("agentl-app")
    app_logger = telemetry.get_app_logger("agentl-app")

    async def main():
        async for message in run(
            "Search the LangChain documentation and briefly explain "
            "what a LangGraph checkpointer is."
        ):
            message.pretty_print()

    try:
        with tracer.start_as_current_span("agent_l_run"):
            run_metrics.count.add(1, run_attrs)
            app_logger.info("Starting agent_l run")
            start = time.monotonic()
            asyncio.run(main())
            run_metrics.duration.record(time.monotonic() - start, run_attrs)
    finally:
        tracer_provider.force_flush()
        meter_provider.force_flush()
        logger_provider.force_flush()
