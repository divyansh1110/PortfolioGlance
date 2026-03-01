import json
import re
import logging
from contextlib import asynccontextmanager

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

logger = logging.getLogger(__name__)

# MCP server endpoint
KITE_MCP_URL = "https://mcp.kite.trade/mcp"


class KiteMcpSession:
    """Full-featured wrapper around an MCP ClientSession connected to Kite MCP."""

    def __init__(self, mcp_session: ClientSession):
        self._mcp = mcp_session

    async def call_tool(self, tool_name: str, arguments: dict | None = None) -> dict | list | str:
        """Call a tool on the Kite MCP server and return the parsed result."""
        arguments = arguments or {}
        logger.debug("MCP call_tool: %s(%s)", tool_name, arguments)
        result = await self._mcp.call_tool(tool_name, arguments)

        texts = []
        for block in result.content:
            if hasattr(block, "text"):
                texts.append(block.text)

        combined = "\n".join(texts)

        try:
            return json.loads(combined)
        except (json.JSONDecodeError, TypeError):
            return combined

    async def login(self) -> str:
        """Call the login tool and return just the clean login URL."""
        raw = await self.call_tool("login")
        raw_str = raw if isinstance(raw, str) else json.dumps(raw)

        match = re.search(r'https://kite\.zerodha\.com/connect/login\S+', raw_str)
        if match:
            url = match.group(0).rstrip(')')
            return url
        return raw_str

    async def list_tools(self) -> list:
        """List all tools available on the Kite MCP server."""
        result = await self._mcp.list_tools()
        return result.tools

@asynccontextmanager
async def get_kite_session():
    """Async context manager yielding a KiteMcpSession connected to the hosted Kite MCP."""
    async with streamable_http_client(KITE_MCP_URL) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as mcp_session:
            await mcp_session.initialize()
            logger.info("Connected to Kite MCP server at %s", KITE_MCP_URL)
            yield KiteMcpSession(mcp_session)
