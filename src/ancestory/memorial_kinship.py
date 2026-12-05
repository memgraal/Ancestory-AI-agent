"""Suggest checkable kinship hypotheses from historical Memorial cards."""

import re
from itertools import combinations
from typing import Literal

from pydantic import BaseModel

from ancestory.archive import ArchivePage


class KinshipHypothesis(BaseModel):
    first: str
    second: str
    relation: Literal["siblings", "father"]
    reason: str
    source_ids: tuple[str, str]


def _norm(text: str) -> str:
    return text.casefold().replace("ё", "е").strip()


def memorial_matches_surname(page: ArchivePage, clue: str) -> bool:
    surname = re.search(r"^Фамилия: ([^\n]+)$", page.text, re.M)
    if not surname:
        return False
    name = _norm(surname[1])
    words = set(re.findall(r"[а-я]+(?:-[а-я]+)*", _norm(clue)))
    return any(name + ending in words for ending in ("", "а", "у", "ом", "е", "ы", "ов", "овым", "ых"))


def memorial_hypotheses(pages: list[ArchivePage], *, expected_place: str | None = None) -> list[KinshipHypothesis]:
    records = []
    for page in pages:
        if not page.id.startswith("memorial-"):
            continue
        fields = dict(line.split(": ", 1) for line in page.text.splitlines() if ": " in line)
        name = tuple(fields.get(key, "") for key in ("Фамилия", "Имя", "Отчество"))
        village = re.search(r"\bс\.\s*([^,;.]+)", fields.get("Место рождения", ""), re.I)
        year = re.search(r"\b(?:18|19)\d{2}\b", fields.get("Дата рождения/Возраст", ""))
        if all(name) and village and year:
            if expected_place and _norm(village[1]) != _norm(expected_place):
                continue
            records.append((page.id, name, village[1].strip(), int(year[0])))

    hints = {}
    for (first_id, first, place, year), (second_id, second, other_place, other_year) in combinations(records, 2):
        if _norm(first[0]) != _norm(second[0]) or _norm(place) != _norm(other_place):
            continue
        if _norm(first[1]) == _norm(second[1]):
            continue
        if year > other_year:
            first_id, second_id = second_id, first_id
            first, second = second, first
            year, other_year = other_year, year
        gap = other_year - year
        given = _norm(first[1])
        patronymic = _norm(second[2])
        expected = {given + "ович", given + "евич"}
        if given.endswith("ий"):
            expected.update({given[:-2] + "ьевич", given[:-1] + "евич"})
        if given.endswith("й"):
            expected.add(given[:-1] + "евич")
        if 16 <= gap <= 60 and patronymic in expected:
            relation = "father"
            reason = (f"Совпали фамилия и село {place}; отчество второго соответствует имени первого. "
                      f"Разница в возрасте — {gap} г. Нужна запись о рождении, где назван отец.")
        elif gap <= 20 and _norm(first[2]) == patronymic:
            relation = "siblings"
            reason = (f"Совпали фамилия, отчество и село {place}; годы рождения {year} и {other_year}. "
                      "Нужны записи о рождении обоих, чтобы сравнить родителей.")
        else:
            continue
        key = (relation, *sorted((_norm(" ".join(first)), _norm(" ".join(second)))))
        hints.setdefault(key, KinshipHypothesis(
            first=" ".join(first), second=" ".join(second), relation=relation, reason=reason,
            source_ids=(first_id, second_id),
        ))
    return sorted(hints.values(), key=lambda hint: hint.relation != "father")[:5]
