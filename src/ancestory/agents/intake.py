"""Prepare the user's question and known details for research."""

from agents import Agent, Model

from ancestory.utils import read_rule


def build_intake_agent(model: str | Model) -> Agent[None]:
    return Agent(
        name="intake",
        model=model,
        instructions=read_rule("intake.md"),
    )
