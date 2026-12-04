"""Start the local web-search MCP server for the researcher."""

import json
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from tempfile import TemporaryDirectory

from agents.mcp import MCPServerStdio, create_static_tool_filter

from ancestory.constants import (
    PLAYWRIGHT_LOCAL_BROWSERS_PATH,
    WEB_SEARCH_DEFAULT_ENGINES,
    WEB_SEARCH_MCP_TIMEOUT_SECONDS,
    WEB_SEARCH_MCP_TOOLS,
)


@asynccontextmanager
async def open_web_search_mcp() -> AsyncIterator[MCPServerStdio]:
    # Chromium may still hold profile files when the MCP process exits.
    with TemporaryDirectory(
        prefix="ancestory-web-search-", ignore_cleanup_errors=True
    ) as directory:
        async with MCPServerStdio(
            name="web_search",
            params={
                "command": sys.executable,
                "args": ["-m", "search_mcp", "--transport", "stdio"],
                "cwd": directory,
                "env": {
                    "SEARCH_MCP_CONFIG_DIR": directory,
                    "SEARCH_MCP_CACHE_DIR": directory,
                    "SEARCH_MCP_DEFAULT_ENGINES": json.dumps(
                        WEB_SEARCH_DEFAULT_ENGINES
                    ),
                    "SEARCH_MCP_RESCUE_ENABLED": "false",
                    "SEARCH_MCP_LOG_LEVEL": "WARNING",
                    "PLAYWRIGHT_BROWSERS_PATH": PLAYWRIGHT_LOCAL_BROWSERS_PATH,
                },
            },
            cache_tools_list=True,
            client_session_timeout_seconds=WEB_SEARCH_MCP_TIMEOUT_SECONDS,
            tool_filter=create_static_tool_filter(
                allowed_tool_names=list(WEB_SEARCH_MCP_TOOLS),
            ),
        ) as server:
            yield server
