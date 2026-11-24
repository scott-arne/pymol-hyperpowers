"""Call an MCP server's tools in-process through the SDK's client, as an agent's client would."""

from __future__ import annotations

from typing import Any

import anyio
from mcp import Client


async def _call(server: Any, name: str, arguments: dict[str, Any]) -> Any:
    async with Client(server) as client:
        return await client.call_tool(name, arguments)


def call_tool(server: Any, name: str, arguments: dict[str, Any] | None = None) -> Any:
    """Call one tool; returns the SDK's result object."""
    return anyio.run(_call, server, name, arguments or {})


def error_text(result: Any) -> str:
    """The text content of a tool result."""
    return "\n".join(item.text for item in result.content if item.type == "text")


def structured_value(result: Any) -> Any:
    """A tool result that must have succeeded: its structured value, with ``{"result": v}`` unwrapped."""
    assert not result.is_error, error_text(result)
    content = result.structured_content
    if isinstance(content, dict) and set(content) == {"result"}:
        return content["result"]
    return content


def tool_value(server: Any, name: str, arguments: dict[str, Any] | None = None) -> Any:
    """Call a tool that must succeed; returns its structured value, with ``{"result": v}`` unwrapped."""
    return structured_value(call_tool(server, name, arguments))


def tool_error(server: Any, name: str, arguments: dict[str, Any] | None = None) -> str:
    """Call a tool that must fail; returns its error text."""
    result = call_tool(server, name, arguments)
    assert result.is_error, result.structured_content
    return error_text(result)


def list_tools(server: Any) -> list[Any]:
    """The server's tool definitions."""

    async def fetch() -> list[Any]:
        async with Client(server) as client:
            return list((await client.list_tools()).tools)

    return anyio.run(fetch)


def instructions(server: Any) -> str | None:
    """The instructions the server sends when a client connects."""

    async def fetch() -> str | None:
        async with Client(server) as client:
            return client.instructions

    return anyio.run(fetch)
