"""An MCP client for the shipped service; no application imports or test doubles."""

from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import urlparse

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


def require(condition, message):
    if not condition:
        raise AssertionError(message)


@asynccontextmanager
async def connect(endpoint, token):
    url = urlparse(endpoint)
    require(url.scheme == "http" and url.hostname == "127.0.0.1"
            and url.path == "/mcp" and not url.username and not url.password
            and not url.query and not url.fragment, "expected local MCP endpoint")
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=200,
        trust_env=False,
    ) as http:
        async with streamable_http_client(endpoint, http_client=http) as (read, write, _):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=200)) as session:
                await session.initialize()
                yield session


async def call(session, name, **arguments):
    result = await session.call_tool(name, arguments)
    require(not result.isError and isinstance(result.structuredContent, dict),
            f"{name}: MCP did not return a structured tool result")
    return result.structuredContent
