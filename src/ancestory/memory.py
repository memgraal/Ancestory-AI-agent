"""User-confirmed facts and family links kept between dialogues and restarts."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError

DEFAULT_MEMORY_PATH = Path("data/runtime/memory.json")
Text = Annotated[str, Field(min_length=1, max_length=1500)]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _key(name: str) -> str:
    return " ".join(name.casefold().replace("ё", "е").split())


class Fact(BaseModel):
    id: str
    text: Text
    created_at: datetime
    updated_at: datetime


class LinkData(BaseModel):
    child: Annotated[str, Field(min_length=1, max_length=120)]
    parent: Annotated[str, Field(min_length=1, max_length=120)]
    role: Literal["Отец", "Мать"]
    source_ids: list[str] = Field(min_length=1, max_length=8)
    locator: Annotated[str, Field(max_length=200)]
    url: str | None = None
    matches: list[Annotated[str, Field(max_length=420)]] = Field(default_factory=list, max_length=8)
    conflicts: list[Annotated[str, Field(max_length=420)]] = Field(default_factory=list, max_length=8)


class SavedLink(LinkData):
    id: str
    confirmed_at: datetime


class _State(BaseModel):
    facts: list[Fact] = Field(default_factory=list)
    links: list[SavedLink] = Field(default_factory=list)


class MemoryCorrupted(RuntimeError):
    """The memory file exists but cannot be read; it is left untouched."""


class MemoryStore:
    """JSON file store. Only user actions and confirmed proposals write to it."""

    def __init__(self, path: Path = DEFAULT_MEMORY_PATH) -> None:
        self.path = path

    def _load(self) -> _State:
        if not self.path.exists():
            return _State()
        try:
            return _State.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (OSError, ValidationError, ValueError) as error:
            raise MemoryCorrupted(f"Не удалось прочитать память: {self.path}") from error

    def _save(self, state: _State) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent, delete=False) as file:
            file.write(state.model_dump_json(indent=2))
        os.replace(file.name, self.path)

    def facts(self) -> list[Fact]:
        return self._load().facts

    def links(self) -> list[SavedLink]:
        return self._load().links

    def add_fact(self, text: str) -> Fact:
        state = self._load()
        now = _now()
        fact = Fact(id=uuid4().hex, text=text.strip(), created_at=now, updated_at=now)
        state.facts.append(fact)
        self._save(state)
        return fact

    def update_fact(self, fact_id: str, text: str) -> Fact:
        state = self._load()
        fact = next((item for item in state.facts if item.id == fact_id), None)
        if fact is None:
            raise KeyError(fact_id)
        fact.text = Fact.model_validate({**fact.model_dump(), "text": text.strip()}).text
        fact.updated_at = _now()
        self._save(state)
        return fact

    def delete_fact(self, fact_id: str) -> None:
        state = self._load()
        remaining = [item for item in state.facts if item.id != fact_id]
        if len(remaining) == len(state.facts):
            raise KeyError(fact_id)
        state.facts = remaining
        self._save(state)

    def add_link(self, data: LinkData | dict) -> SavedLink:
        link = LinkData.model_validate(data)
        state = self._load()
        for saved in state.links:
            if (_key(saved.child), _key(saved.parent), saved.role) == (_key(link.child), _key(link.parent), link.role):
                saved.source_ids = list(dict.fromkeys([*saved.source_ids, *link.source_ids]))[:8]
                self._save(state)
                return saved
        saved = SavedLink(**link.model_dump(), id=uuid4().hex, confirmed_at=_now())
        state.links.append(saved)
        self._save(state)
        return saved

    def delete_link(self, link_id: str) -> None:
        state = self._load()
        remaining = [item for item in state.links if item.id != link_id]
        if len(remaining) == len(state.links):
            raise KeyError(link_id)
        state.links = remaining
        self._save(state)

    def snapshot(self) -> dict:
        return json.loads(self._load().model_dump_json())

    def tree(self) -> dict:
        """Nodes are people named in confirmed links; same normalized name means same node.

        A parent with the child's own name is a namesake (a son named after his father),
        never the same person: that parent gets a separate "старший" node.
        """
        nodes: dict[str, dict] = {}

        def node(name: str, elder: bool = False) -> str:
            key = _key(name) + ("#elder" if elder else "")
            nodes.setdefault(key, {"id": f"p{len(nodes) + 1}", "name": f"{name} (старший)" if elder else name})
            return nodes[key]["id"]

        edges = [{
            "id": link.id, "child": node(link.child),
            "parent": node(link.parent, elder=_key(link.parent) == _key(link.child)), "role": link.role,
            "locator": link.locator, "url": link.url, "source_ids": link.source_ids,
            "matches": link.matches, "conflicts": link.conflicts,
        } for link in self.links()]
        return {"nodes": list(nodes.values()), "edges": edges}

    def context_for_agents(self) -> dict:
        state = self._load()
        return {
            "facts": [fact.text for fact in state.facts],
            "links": [f"{link.parent} — {link.role} — {link.child}" for link in state.links],
        }



def memory_discrepancies(finding: Any, links: list[SavedLink]) -> list[str]:
    """Saved links whose parent differs from the parent the archive names for the same child."""
    people = {person.role: person.name for person in finding.people}
    child = people.get("Ребёнок")
    if not child:
        return []
    notes = []
    for link in links:
        archived = people.get(link.role)
        if archived and _key(link.child) == _key(child) and _key(link.parent) != _key(archived):
            role = "отец" if link.role == "Отец" else "мать"
            notes.append(f"В памяти записано иначе: {role} {link.child} — {link.parent}; "
                         f"архив называет {archived}. Проверьте, какая запись верна.")
    return notes
