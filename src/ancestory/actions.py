"""Proposed memory writes that take effect only after the user approves them."""

import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from ancestory.memory import LinkData, MemoryCorrupted, MemoryStore

if TYPE_CHECKING:
    from ancestory.services.archive_research import Finding

DEFAULT_ACTIONS_PATH = Path("data/runtime/actions.json")
_ROLES = {"Отец", "Мать"}


class Proposal(BaseModel):
    id: str
    kind: Literal["save_fact", "save_link"]
    summary: str
    payload: dict
    status: Literal["pending", "approved", "rejected"] = "pending"
    created_at: datetime
    decided_at: datetime | None = None


class AlreadyDecided(ValueError):
    """The proposal was approved or rejected before."""


class _State(BaseModel):
    proposals: dict[str, Proposal] = Field(default_factory=dict)


class ActionStore:
    def __init__(self, path: Path | None = DEFAULT_ACTIONS_PATH) -> None:
        self.path = path
        self._session = _State()

    def _load(self) -> _State:
        if self.path is None:
            return self._session
        if not self.path.exists():
            return _State()
        try:
            return _State.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise MemoryCorrupted(f"Не удалось прочитать предложения: {self.path}") from error

    def validate(self) -> None:
        self._load()

    def _save(self, state: _State) -> None:
        if self.path is None:
            while len(state.proposals) > 512:
                state.proposals.pop(next(iter(state.proposals)))
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent, delete=False) as file:
            file.write(state.model_dump_json(indent=2))
        os.replace(file.name, self.path)

    def propose(self, kind: str, summary: str, payload: dict) -> Proposal:
        proposal = Proposal(id=uuid4().hex, kind=kind, summary=summary, payload=payload,
                            created_at=datetime.now(timezone.utc))
        if kind == "save_link":
            LinkData.model_validate(payload)
        state = self._load()
        state.proposals[proposal.id] = proposal
        self._save(state)
        return proposal

    def get(self, proposal_id: str) -> Proposal:
        return self._load().proposals[proposal_id]

    def _store(self, proposal: Proposal) -> None:
        state = self._load()
        state.proposals[proposal.id] = proposal
        self._save(state)


def decide(actions: ActionStore, memory: MemoryStore, proposal_id: str, approve: bool) -> Proposal:
    """The only place where a proposal changes memory, and only on explicit approval."""
    proposal = actions.get(proposal_id)
    if proposal.status != "pending":
        raise AlreadyDecided("Действие уже обработано")
    if approve is True:
        if proposal.kind == "save_link":
            memory.add_link(LinkData.model_validate(proposal.payload))
        else:
            memory.add_fact(str(proposal.payload["text"]))
    proposal.status = "approved" if approve is True else "rejected"
    proposal.decided_at = datetime.now(timezone.utc)
    actions._store(proposal)
    return proposal


def propose_for(finding: "Finding", actions: ActionStore) -> list[Proposal]:
    """Build proposals from code-checked results only; model text never chooses the action."""
    proposals = []
    source = next((item for item in finding.sources if item.id == finding.parentage_source_id), None)
    child = next((person for person in finding.people if person.id == "child"), None)
    if source and child:
        evidence = finding.link_evidence
        for parent in finding.people:
            if parent.role not in _ROLES:
                continue
            payload = LinkData(
                child=child.name, parent=parent.name, role=parent.role, source_ids=[source.id],
                locator=source.locator, url=source.url,
                matches=evidence.matches if evidence else [], conflicts=evidence.conflicts if evidence else [],
            ).model_dump()
            proposals.append(actions.propose(
                "save_link", f"Добавить в древо: {parent.name} — {parent.role.lower()} — {child.name}", payload,
            ))
    if finding.search_context and finding.sources:
        text = f"Семейная ветка: {finding.search_context}"
        proposals.append(actions.propose("save_fact", f"Запомнить: {finding.search_context}", {"text": text}))
    return proposals
