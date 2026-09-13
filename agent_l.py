import glob as glob_module

import config  # noqa: F401 — loads .env as a side effect of import
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_community.tools import ShellTool
from langchain_community.tools.file_management.read import ReadFileTool
from langchain_core.tools import tool
from langchain_mcp_adapters.client import MultiServerMCPClient

mcp_client = MultiServerMCPClient({
    "docs-langchain": {
        "url": "https://docs.langchain.com/mcp",
        "transport": "http",
    }
})

# Bash/Read/Glob equivalents, for rough tool-access parity with agent_c.py.
shell_tool = ShellTool(ask_human_input=True)  # prompts before executing, unlike the default
read_tool = ReadFileTool()


@tool
def glob_tool(pattern: str) -> list[str]:
    """Find files matching a glob pattern (e.g. '**/*.py')."""
    return glob_module.glob(pattern, recursive=True)

model = init_chat_model("openai:gpt-4.1")


async def run(prompt: str) -> str:
    mcp_tools = await mcp_client.get_tools()
    agent = create_agent(model, tools=[shell_tool, read_tool, glob_tool, *mcp_tools])
    response = await agent.ainvoke({"messages": prompt})
    return response["messages"][-1].content


if __name__ == "__main__":
    import asyncio

    print(asyncio.run(run(
        "Search the LangChain documentation and briefly explain what a LangGraph checkpointer is."
    )))
