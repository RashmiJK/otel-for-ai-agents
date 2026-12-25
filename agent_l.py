import asyncio
import glob as glob_module
import shlex
import subprocess
from pathlib import Path

import config  # noqa: F401 — loads .env as a side effect of import

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langchain_mcp_adapters.client import MultiServerMCPClient
from openinference.instrumentation.langchain import get_current_span as get_tool_span
from opentelemetry import trace

import telemetry
from safe_tools import is_secret_file, why_blocked

mcp_client = MultiServerMCPClient(
    {
        "docs-langchain": {
            "url": "https://docs.langchain.com/mcp",
            "transport": "streamable_http",
        }
    }
)

SHELL_TIME_LIMIT = 10  # seconds


def record_outcome(outcome: str, exit_code: int | None = None) -> None:
    """Put how a tool call ended on its span: ok, failed, blocked or timed_out.

    Needed because OpenInference marks the span OK whenever the tool returns, even
    if what it returns is an error message.
    """
    span = get_tool_span()  # the tool's own span; trace.get_current_span() is `agent_run`
    if span is None:  # not instrumented
        return
    span.set_attribute("tool.outcome", outcome)
    if exit_code is not None:
        span.set_attribute("process.exit.code", exit_code)


# Bash/Read/Glob equivalents, for rough tool-access parity with agent_c.py.
@tool
def shell(command: str) -> str:
    """Run one simple shell command: date, ls, pwd, sleep or wc. No pipes or wildcards."""
    if reason := why_blocked(command):
        record_outcome("blocked")
        return reason
    try:
        result = subprocess.run(
            shlex.split(command),  # no real shell, so nothing gets expanded or chained
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=SHELL_TIME_LIMIT,
        )
    except subprocess.TimeoutExpired:
        record_outcome("timed_out")
        return f"Stopped: the command ran longer than {SHELL_TIME_LIMIT} seconds."
    except (OSError, ValueError) as error:  # not installed, or unbalanced quotes
        record_outcome("failed")
        return f"Failed: {error}"
    record_outcome("ok" if result.returncode == 0 else "failed", result.returncode)
    return f"Exit code {result.returncode}\n{result.stdout}"


@tool
def read_file(file_path: str) -> str:
    """Read a text file."""
    if is_secret_file(file_path):
        record_outcome("blocked")
        return "Blocked: .env files hold API keys."
    try:
        text = Path(file_path).read_text()
    except (OSError, UnicodeDecodeError) as error:  # missing, a folder, or not text
        record_outcome("failed")
        return f"Failed: {error}"
    record_outcome("ok")
    return text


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
    agent = create_agent(model, tools=[shell, read_file, glob_tool, *mcp_tools])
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
