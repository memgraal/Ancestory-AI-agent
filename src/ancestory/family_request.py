"""Extract archive search hints from a casual family introduction locally."""

import re
from dataclasses import dataclass

_WORD = r"[А-ЯЁа-яё]+(?:-[А-ЯЁа-яё]+)*"
_INTRODUCTION = re.compile(
    rf"^\s*(?:я|меня зовут)\s+(?P<speaker>{_WORD}(?:\s+{_WORD}){{1,2}})"
    rf"[\s,.;—]+(?:у меня\s+|мо[йя]\s+)?(?:отец|папа|мать|мама)\s+"
    rf"(?P<parent>{_WORD}(?:\s+{_WORD}){{1,2}})\s+"
    rf"(?:(?:родился|родилась)\s+)?(?:из|в)\s+(?:сел[аое]|деревн[иея]|с\.)\s*"
    rf"[«\"]?(?P<place>{_WORD}(?:\s+(?!(?:найди|поищи|помоги)\b){_WORD}){{0,3}})"
    rf"(?:[»\",.;]|\s|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FamilyClue:
    surname: str
    village: str

    def public_question(self) -> str:
        return (
            f"Поищи исторические записи о предках семьи с фамилией {self.surname}. "
            f"Семейная подсказка о месте: {self.village}. "
            "Проверь, что говорят архивы, и отдели гипотезы от установленных связей."
        )


def extract_family_clue(question: str) -> FamilyClue | None:
    match = _INTRODUCTION.match(question)
    if not match:
        return None
    speaker_names = {name.casefold() for name in match["speaker"].split()}
    shared = [name for name in match["parent"].split() if name.casefold() in speaker_names]
    if len(shared) != 1:
        return None
    surname = shared[0]
    village = match["place"]
    return FamilyClue(surname[:1].upper() + surname[1:], village[:1].upper() + village[1:])
