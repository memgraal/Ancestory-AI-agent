"""People, sources, and relationship claims used by the agents."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Person(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(
        min_length=1,
        description="Given name and patronymic, or the name as recorded",
    )
    surname: str | None


class Citation(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1)
    locator: str | None = Field(
        description="Archive reference, act number, page, or image number"
    )
    url: str | None = Field(
        description="Direct link to the document or record"
    )


class FamilyRelationship(BaseModel):
    person: Person
    relative: Person
    relation: Literal["father", "mother", "husband", "wife", "sibling"]
    pedigree: Literal["birth", "adopted", "foster"] | None = Field(
        description=(
            "Type of a parent relationship when the source establishes it"
        ),
    )
    status: Literal["documented", "hypothesis", "contradicted"]
    sources: list[Citation]
