"""Read selected public wartime catalogue cards from OBD Memorial."""

import asyncio
import re
from html.parser import HTMLParser
from urllib.request import HTTPRedirectHandler, build_opener

from ancestory.archive import Archive, ArchivePage, exact_page_ids

_FIELDS = frozenset({
    "Фамилия", "Имя", "Отчество", "Дата рождения/Возраст", "Место рождения",
    "Дата и место призыва", "Последнее место службы", "Воинское звание",
    "Причина выбытия", "Дата выбытия", "Дата пленения", "Лагерь", "Судьба",
    "Название источника донесения", "Номер фонда источника информации",
    "Номер описи источника информации", "Номер дела источника информации",
})
_MAX_HTML = 1_000_000


def record_id(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{0,11}", value):
        raise ValueError("ID карточки должен состоять из цифр")
    return value


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _CardFields(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.fields: dict[str, str] = {}
        self._field = ""
        self._role = ""
        self._parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag != "span":
            return
        classes = dict(attrs).get("class", "").split()
        if "card_param-title" in classes:
            self._field = ""
            self._role = "title"
            self._parts = []
        elif "card_param-result" in classes:
            self._role = "value"
            self._parts = []

    def handle_data(self, data):
        if self._role:
            self._parts.append(data)

    def handle_endtag(self, tag):
        if tag != "span" or not self._role:
            return
        text = " ".join("".join(self._parts).split())
        if self._role == "title":
            self._field = text
        elif self._field in _FIELDS and text:
            self.fields.setdefault(self._field, text[:180])
            self._field = ""
        self._role = ""


def parse_card(card_id: str, html: str) -> ArchivePage:
    card_id = record_id(card_id)
    parser = _CardFields()
    parser.feed(html)
    fields = parser.fields
    if not fields.get("Фамилия") or not fields.get("Имя"):
        raise ValueError("ОБД «Мемориал» не вернул публичную карточку")
    name = " ".join(fields[key] for key in ("Фамилия", "Имя", "Отчество") if key in fields)
    text = "\n".join(f"{key}: {value}" for key, value in fields.items())
    return ArchivePage(
        id=f"memorial-{card_id}", document=f"memorial-{card_id}",
        title=f"ОБД «Мемориал» · карточка {card_id}",
        locator=f"Карточка {card_id} · электронная расшифровка",
        text=text, url=f"https://obd-memorial.ru/html/info.htm?id={card_id}",
        kind="reference", search_aliases=name,
    )


def compare_fields(left: ArchivePage, right: ArchivePage) -> list[str]:
    def fields(page: ArchivePage) -> dict[str, str]:
        return dict(line.split(": ", 1) for line in page.text.splitlines() if ": " in line)

    left_fields, right_fields = fields(left), fields(right)
    result = []
    for label in ("Место рождения", "Дата выбытия", "Дата рождения/Возраст", "Последнее место службы"):
        first, second = left_fields.get(label), right_fields.get(label)
        if first and second:
            result.append(f"{label}: {first} / {second}" if first != second else f"{label} совпадает: {first}")
        elif first or second:
            result.append(f"{label}: {first or 'не указано'} / {second or 'не указано'}")
    return result


def _read_card(card_id: str) -> ArchivePage:
    card_id = record_id(card_id)
    url = f"https://obd-memorial.ru/html/info.htm?id={card_id}"
    with build_opener(_NoRedirect).open(url, timeout=7) as response:
        body = response.read(_MAX_HTML + 1)
        encoding = response.headers.get_content_charset() or "utf-8"
    if len(body) > _MAX_HTML:
        raise ValueError("ОБД «Мемориал»: карточка слишком большая")
    return parse_card(card_id, body.decode(encoding))


class MemorialCard:
    def __init__(self, card_id: str) -> None:
        self.card_id = record_id(card_id)

    async def search(self, query: str, limit: int) -> list[ArchivePage]:
        if not query.strip():
            return []
        if (ids := exact_page_ids(query)) is not None and f"memorial-{self.card_id}" not in ids:
            return []
        page = await asyncio.to_thread(_read_card, self.card_id)
        return Archive([page]).search(query, limit)
