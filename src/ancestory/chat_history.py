"""Find context in the local dialogue without forwarding old user text."""

import re
from dataclasses import replace
from typing import Annotated

from pydantic import BaseModel, Field

from ancestory.family_request import (
    FamilyClue, extract_branch_clue, extract_family_clue, is_self_introduction, reply_branch, reply_place,
)

_SUMMARY_LIMIT = 4
_WORD = re.compile(r"[^\W_]{4,}")
_REFERENCE = re.compile(r"\b(?:он|она|его|е[её]|ему|ей|они|их|там|тогда|это|этот|эта|эти|этом)\b", re.I)
_ELLIPSIS = re.compile(r"^\s*(?:а\s+)?(?:где именно|когда именно|в каком году|что ещё)[?!.]?\s*$", re.I)
SourceId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9._-]{1,80}$")]


class HistoryTurn(BaseModel):
    question: str = Field(max_length=1500)
    archive_summary: str | None = Field(default=None, max_length=900)
    scan_text: str | None = Field(default=None, max_length=8000)
    source_ids: list[SourceId] = Field(default_factory=list, max_length=8)
    search_context: str | None = Field(default=None, max_length=400)
    evidence_key: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    excerpts: list[Annotated[str, Field(max_length=620)]] = Field(default_factory=list, max_length=8)


def refers_to_history(question: str) -> bool:
    return len(question) <= 150 and bool(_REFERENCE.search(question) or _ELLIPSIS.fullmatch(question))


def family_context(questions: list[str]) -> tuple[str | None, FamilyClue | None]:
    introduction = None
    branch = None
    clue = None
    for text in questions:
        if is_self_introduction(text):
            introduction = text
            branch, clue = None, extract_family_clue(text)
        elif line := reply_branch(text):
            branch, clue = line, extract_branch_clue(text, introduction)
        elif (place := reply_place(text)) and clue:
            clue = replace(clue, village=place)
    return branch, clue


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold().replace("ё", "е")))


def public_history(history: list[HistoryTurn], question: str = "") -> dict:
    branch, clue = family_context([turn.question for turn in history])
    answers = []
    for turn in history:
        if is_self_introduction(turn.question) or reply_branch(turn.question) or reply_place(turn.question):
            answers.clear()
        if turn.archive_summary and turn.source_ids:
            answers.append({"summary": turn.archive_summary, "source_ids": turn.source_ids})
    if len(answers) > _SUMMARY_LIMIT:
        # Keep the last cited answer for pronouns, and rank the rest across the whole topic.
        terms = _words(question)
        ranked = sorted(
            range(len(answers) - 1),
            key=lambda index: (len(terms & _words(answers[index]["summary"])), index),
            reverse=True,
        )
        selected = sorted(ranked[:_SUMMARY_LIMIT - 1])
        answers = [*(answers[index] for index in selected), answers[-1]]
    return {
        "family": {"branch": branch, "surnames": clue.surnames, "place": clue.village} if clue else None,
        "previous_archive_answers": answers,
    }
