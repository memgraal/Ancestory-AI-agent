"""Extract archive search hints from a casual family introduction locally."""

import re
from dataclasses import dataclass

_WORD = r"[А-ЯЁа-яё]+(?:-[А-ЯЁа-яё]+)*"
_GREETING = r"(?:(?:привет|здравствуйте)[\s,!.]+)?"
_SELF_INTRODUCTION = re.compile(
    rf"^\s*{_GREETING}(?:меня зовут\b|я\s+(?!(?:ищу|хочу|знаю|думаю|пытаюсь)\b){_WORD}\s+{_WORD})",
    re.IGNORECASE,
)
_INTRODUCTION = re.compile(
    rf"^\s*{_GREETING}(?:я|меня зовут)\s+(?P<speaker>{_WORD}(?:\s+{_WORD}){{1,2}})"
    rf"[\s,.;—]+(?:у меня\s+|мо[йя]\s+)?(?:отец|папа|мать|мама)\s+"
    rf"(?P<parent>{_WORD}(?:\s+{_WORD}){{1,2}})\s+"
    rf"(?:(?:родился|родилась)\s+)?(?:из|в)\s+(?:сел[аое]|деревн[иея]|с\.)\s*"
    rf"[«\"]?(?P<place>{_WORD}(?:\s+(?!(?:найди|поищи|помоги)\b){_WORD}){{0,3}})"
    rf"(?:[»\",.;]|\s|$)",
    re.IGNORECASE,
)
_MOTHER = r"(?:маме|матери|материнской линии|мама|мать)"
_FATHER = r"(?:папе|отцу|отцовской линии|папа|отец)"
_BRANCH_REPLY = re.compile(rf"^\s*(?:по\s+)?(?:(?P<mother>{_MOTHER})|{_FATHER})[.!?]?\s*$", re.I)
_PLACE_REPLY = re.compile(
    rf"^\s*(?:мой\s+|моя\s+)?(?:дед(?:ушка)?|бабушка|отец|мать|папа|мама)\s+"
    rf"(?:(?:родился|родилась|родом)\s+)?(?:из|в)\s+(?:(?:села|селе|города|городе)\s+)?"
    rf"(?P<place>{_WORD}(?:\s+{_WORD}){{0,2}})[.!?]?\s*$",
    re.I,
)
_BRANCH_NAMES = {
    side: re.compile(
        rf"\bпо\s+{line}\b\s*(?::\s*)?(?:зовут\s+)?(?P<names>{_WORD}(?:\s+{_WORD}){{1,8}}?)"
        rf"(?=\s+(?:а\s+)?по\s+(?:{_MOTHER}|{_FATHER})\b|\s+(?:найди|поищи|помоги)\b|[.,;!?]|$)",
        re.I,
    )
    for side, line in (("mother", _MOTHER), ("father", _FATHER))
}
_PARENTS_FROM = re.compile(rf"\bродители\s+(?:оба\s+)?(?:родом\s+)?из\s+(?P<place>{_WORD})", re.I)


@dataclass(frozen=True)
class FamilyClue:
    surname: str
    village: str
    other_surnames: tuple[str, ...] = ()

    @property
    def surnames(self) -> tuple[str, ...]:
        return (self.surname, *self.other_surnames)

    def public_question(self) -> str:
        return (
            f"Поищи исторические записи о предках. Фамилии: {', '.join(self.surnames)}. "
            f"Семейная подсказка о месте: {self.village}. "
            "Проверь, что говорят архивы, и отдели гипотезы от установленных связей."
        )


def is_self_introduction(question: str) -> bool:
    return bool(_SELF_INTRODUCTION.match(question))


def reply_branch(question: str) -> str | None:
    match = _BRANCH_REPLY.fullmatch(question)
    if not match:
        return None
    return "mother" if match["mother"] else "father"


def reply_place(question: str) -> str | None:
    match = _PLACE_REPLY.fullmatch(question)
    if not match:
        return None
    place = match["place"]
    if re.fullmatch(r"иван[ -]?город(?:а|е)?", place, re.I):
        return "Ивангород"
    return place[:1].upper() + place[1:]


def extract_branch_clue(question: str, previous_question: str | None) -> FamilyClue | None:
    branch = reply_branch(question)
    if not branch or not previous_question:
        return None
    names = _BRANCH_NAMES[branch].search(previous_question)
    place = _PARENTS_FROM.search(previous_question)
    if not names or not place:
        return None
    surnames = []
    for person in re.split(r"\s+и\s+", names["names"], flags=re.I):
        words = person.split()
        if len(words) == 3 and words[-1].casefold().endswith(("вич", "вна", "ична", "инична")):
            words.pop()
        if len(words) != 2:
            return None
        surnames.append(words[-1].capitalize())
    if not surnames or len(surnames) > 2:
        return None
    surnames = list(dict.fromkeys(surnames))
    location = place["place"].capitalize()
    if location.casefold() == "эстонии":
        location = "Эстония"
    return FamilyClue(surnames[0], location, tuple(surnames[1:]))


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
