import asyncio
import sys
from functools import lru_cache
from pathlib import Path

from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient


SERVER_PATH = Path(__file__).with_name("mcp_server.py").resolve()

client = MultiServerMCPClient({
    "shop" : {
        "command": sys.executable,
        "args" : [str(SERVER_PATH)],
        "transport": "stdio",
    },
})


def content_to_text(content) -> str:
    """MCP повертає список блоків, склеюємо їх в рядок"""
    if isinstance(content, str):
        return content
    return "\n".join(block.get("text", "") for block in content if isinstance(block, dict))


def make_sync(mcp_tool) -> StructuredTool:
    """Асинхронний MCP-tool -> синхронний tool з тією ж назвою, описом і схемою аргументів"""
    def run(**kwargs) -> str:
        return content_to_text(asyncio.run(mcp_tool.ainvoke(kwargs)))
    return StructuredTool.from_function(
        func=run, name=mcp_tool.name, description=mcp_tool.description, args_schema=mcp_tool.args_schema,
    )


@lru_cache(maxsize=1)
def load_mcp_tools() -> list[StructuredTool]:
    """Один раз питаємо сервер, які в нього tools (list_tools), і загортаємо їх"""
    return [make_sync(t) for t in asyncio.run(client.get_tools())]


def read_resource(uri: str) -> str:
    """Прочитати mcp resource як текст"""
    blobs = asyncio.run(client.get_resources("shop", uris=[uri]))
    return blobs[0].as_string()


def get_prompt(name: str, **arguments) -> str:
    """Отримати заповнений mcp prompt як текст"""
    messages = asyncio.run(client.get_prompt("shop", name, arguments=arguments))
    return "\n".join(m.content for m in messages)


if __name__ == "__main__":
    tools = load_mcp_tools()
    print(f"Loaded {len(tools)} MCP tools: {[t.name for t in tools]}")
    print(tools[0].invoke({"order_id": "ORD-1003"})[:120], "...")
    print(read_resource("policy://returns").splitlines()[1])
    print(get_prompt("support_reply", customer_name="Олег", issue_summary="подвійне списання"))
