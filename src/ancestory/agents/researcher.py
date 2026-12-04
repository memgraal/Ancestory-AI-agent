"""Search the web and archive index through connected tools."""

from collections.abc import Sequence

from agents import Agent, Model, Tool
from agents.mcp import MCPServer

from ancestory.tools.archive_request import draft_archive_request
from ancestory.utils import read_rule


def build_researcher_agent(
    model: str | Model,
    *,
    archive_servers: Sequence[MCPServer] = (),
    web_servers: Sequence[MCPServer] = (),
    web_tools: Sequence[Tool] = (),
) -> Agent[None]:
    return Agent(
        name="researcher",
        model=model,
        mcp_servers=[*archive_servers, *web_servers],
        tools=[*web_tools, draft_archive_request],
        instructions="\n\n".join(
            (read_rule("researcher.md"), read_rule("kinship_sources.md"))
        ),
    )
