"""Assess whether the sources support a proposed family relationship."""

from agents import Agent, Model
from pydantic import BaseModel

from ancestory.models import FamilyRelationship
from ancestory.utils import read_rule


class VerificationReport(BaseModel):
    summary: str
    relationships: list[FamilyRelationship]


def build_verifier_agent(
    model: str | Model, *, for_export: bool = False
) -> Agent[None]:
    return Agent(
        name="verifier",
        model=model,
        instructions=read_rule("verifier.md"),
        output_type=VerificationReport if for_export else None,
    )
