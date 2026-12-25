import asyncio
import glob as glob_module

import config  # noqa: F401 — loads .env as a side effect of import

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_community.tools import ShellTool
from langchain_community.tools.file_management.read import ReadFileTool
from langchain_core.messages import AIMessage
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

# Test prompt for `uv run agent_l.py`; app.py also shows it as an example pill.
EXAMPLE_PROMPT = "Search the LangChain docs: what is a LangGraph checkpointer?"


async def run(prompt: str):
    # submit_feedback writes to the LangChain docs team; keep only the read-only tools.
    mcp_tools = [t for t in await mcp_client.get_tools() if t.name != "submit_feedback"]
    agent = create_agent(model, tools=[shell_tool, read_tool, glob_tool, *mcp_tools])
    span = trace.get_current_span()  # `agent_run`, opened by telemetry.traced_run()
    input_tokens = output_tokens = 0
    async for chunk in agent.astream(
        {"messages": [{"role": "user", "content": prompt}]}, stream_mode="updates"
    ):
        for update in chunk.values():
            for message in update["messages"]:
                if isinstance(message, AIMessage) and message.usage_metadata:
                    # Running totals, so a run that fails midway still shows its tokens.
                    # OpenAI's input count already includes cached input.
                    input_tokens += message.usage_metadata["input_tokens"]
                    output_tokens += message.usage_metadata["output_tokens"]
                    span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
                    span.set_attribute("gen_ai.usage.output_tokens", output_tokens)
                yield message


if __name__ == "__main__":
    # telemetry.traced_run() records the run: an agent_run span (the
    # OpenInference LangGraph spans nest under it), run metrics, a start log.
    tracer_provider = telemetry.setup_tracing("agentl-app")
    telemetry.instrument_langchain()
    meter_provider = telemetry.setup_metrics("agentl-app")
    logger_provider = telemetry.setup_logging("agentl-app")

    async def main():
        async for message in telemetry.traced_run("L", run, EXAMPLE_PROMPT):
            message.pretty_print()

    try:
        asyncio.run(main())
    finally:
        tracer_provider.force_flush()
        meter_provider.force_flush()
        logger_provider.force_flush()
