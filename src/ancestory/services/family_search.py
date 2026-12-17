"""Conversational search across name indexes, with a usable path without a model."""

import asyncio
import logging
import re
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from ancestory.archive import ArchivePage
from ancestory.archive_search import ArchiveSearchResult, ParallelArchiveSearch, SearchSource
from ancestory.chat_history import HistoryTurn
from ancestory.config import Settings
from ancestory.directories import BOOK, BOOK_SITE, EDITIONS, NOVGOROD, ROMANIAN, Directories, latin, name_prefix
from ancestory.family_dialogue import ATTACK, Family, parse_dialogue
from ancestory.observability import BudgetExceeded, SessionMonitor
from ancestory.security.guard import GuardUnavailable
from ancestory.services.handoff import Handoff
from ancestory.memorial_kinship import memorial_hypotheses
from ancestory.russian_archives import OBD, POLK
from ancestory.services.archive_research import Comparison, Finding, GuideLink, Verdict, make_source, present_verdict, research_archive

logger = logging.getLogger(__name__)

REGIONAL = {
    "Молдова": ("Архивы Молдовы", BOOK_SITE, "Семь томов «Книги памяти». В PDF перейдите на указанный лист."),
    "Украина": ("Архивы Украины", "https://archives.gov.ua/", "По области и району найдите архив, где хранятся метрики прихода."),
    "Эстония": ("Saaga · Эстония", "https://www.ra.ee/dgs/explorer.php", "В церковных книгах ищите приход и год рождения."),
    "Беларусь": ("Архивы Беларуси", "https://archives.gov.by/", "Для метрических книг уточните уезд и приход."),
    "Латвия": ("Raduraksti · Латвия", "https://www.raduraksti.arhivi.lv/", "Церковные книги и ревизские сказки."),
    "Литва": ("Архивы Литвы", "https://www.archyvai.lt/", "Проверьте название прихода на языке записи."),
    "Польша": ("Архивы Польши", "https://www.szukajwarchiwach.gov.pl/", "Ищите по месту, затем по приходу."),
    "Финляндия": ("Национальный архив Финляндии", "https://astia.narc.fi/", "Ищите церковные книги по приходу."),
    "Казахстан": ("Архив Президента Казахстана", "https://archive.president.kz/funds/ecatalog/", "Электронный каталог фондов."),
    "Россия": ("Яндекс · Поиск по архивам", "https://ya.ru/archive", "Сверьте фамилию с названием прихода и годом."),
}
RUSSIA = "Дополнительно: Новгород, 1912"
WIDER = "Искать по всей фамилии"
VERIFY = "Сверить находки с ИИ"
MORE = "Как проверить родство?"
DRAFT = "Составить запрос в архив"
SOURCES = "Какие архивы доступны?"


def links_for(f: Family) -> list[GuideLink]:
    links = []
    if f.country in REGIONAL:
        title, url, detail = REGIONAL[f.country]
        links.append(GuideLink(title=title, url=url, detail=detail))
    if f.country == "Молдова":
        links.append(GuideLink(title="Метрические книги Молдовы", url="https://www.familysearch.org/search/collection/1943763",
                               detail="1811–1936 · Выберите приход и год. Для просмотра может потребоваться вход."))
    if f.surname:
        query = urlencode({"last_name": f.surname, "first_name": f.given})
        links.append(GuideLink(title="Память народа · Россия", url=f"https://pamyat-naroda.ru/heroes/?{query}",
                               detail="В документах о потерях проверьте место призыва, адрес и имя родственника."))
        links.extend([
            GuideLink(title="ОБД «Мемориал» · вся выдача",
                      url="https://obd-memorial.ru/html/search.htm?" + urlencode({"f": f.surname, "n": f.given}),
                      detail="Откройте скан донесения и графу с адресом семьи."),
            GuideLink(title="Герои Великой войны · 1914–1918", url=f"https://gwar.mil.ru/heroes/?{query}",
                      detail="Проверьте губернию, уезд и часть в карточках потерь."),
            GuideLink(title="Гид по архивам России", url="https://guides.rusarchives.ru/guides-list",
                      detail="Выберите регион, затем архив и фонд по историческому месту жительства."),
        ])
    if f.country != "Молдова":
        query = urlencode({"q.surname": f.surname, "q.givenName": f.given, "q.birthLikePlace": f.place or f.country})
        links.append(GuideLink(title="FamilySearch · поиск записей",
                               url=f"https://www.familysearch.org/search/record/results?{query}",
                               detail="Сверьте место рождения, имена родителей и супругов. Может потребоваться вход."))
    return links


def _reply(title, text, **kwargs):
    return Finding(title=title, summary=text, people=[], sources=[], **kwargs)


def _parents(question: str, pages: list[ArchivePage]) -> Finding | None:
    # This format is used in the manually transcribed English marriage register.
    # The match starts with the requested name and cannot cross a spouse separator.
    pattern = r"([A-Z][a-z]+(?: [A-Z][a-z.]*){1,3})"
    for page in pages:
        if page.kind != "record":
            continue
        for child, father, mother in re.findall(
            rf"{pattern} \([^();\n]+\), parents {pattern} and {pattern}(?=[.;])", page.text,
        ):
            if child.casefold() not in question.casefold():
                continue
            return present_verdict(Verdict(
                title=f"Родители {child}", summary=f"В записи о браке {child} указаны родители: {father} и {mother}.",
                caution="Это расшифровка. Проверьте графу Names of parents на скане.", comparison=None,
                citations=[{"page_id": page.id, "evidence": f"{child} → {father}, {mother}"}],
                parentage_page_id=page.id, child=child, father=father, mother=mother,
            ), [page])
    return None


async def search_without_model(question: str, sources: list[SearchSource]) -> Finding:
    if not sources or ATTACK.search(question):
        return _reply("Уточним поиск", "Назовите фамилию и страну. Для поиска по собственному архиву подключите JSONL.",
                      actions=[SOURCES])
    report = await ParallelArchiveSearch(sources).search(question, 5)
    pages = [p for p in report.pages if not ATTACK.search(p.text)]
    if result := _parents(question, pages):
        result.checked_sources = report.checked
        result.unavailable_sources = report.unavailable
        return result
    return Finding(
        title="Вот подходящие страницы" if pages else "Уточним запрос",
        summary=(f"Первое совпадение: {pages[0].locator}.\n\n{pages[0].text[:650]}" if pages else
                 "Попробуйте исходное написание фамилии без окончаний и название населённого пункта."),
        caution="Поиск по тексту без ИИ. Сверьте строки с оригиналом.",
        checked_sources=report.checked, unavailable_sources=report.unavailable,
        sources=[make_source(p, "Совпадение по тексту страницы.") for p in pages], people=[],
    )


def _source_help(extra: list[SearchSource]) -> Finding:
    connected = [OBD, POLK, BOOK, *EDITIONS.values(), *(source.label for source in extra)]
    return _reply(
        "Где я могу искать",
        "По фамилии из любой страны проверяю ОБД «Мемориал» и истории «Бессмертного полка». "
        "Также доступны молдавская «Книга памяти» о военных потерях и указатели репрессированных "
        "«Открытый список». Выбор зависит от страны. Указатели показывают имена, а не родство. "
        "По запросу могу проверить и новгородский справочник 1912 года.\n\n"
        "Оригиналы, закрытые фонды и метрические книги нужно открывать отдельно. "
        "Напишите, откуда были ваши родные, и я подберу каталог.",
        links=[GuideLink(title=t, url=u, detail=d) for t, u, d in REGIONAL.values()],
        follow_up="Доступны для поиска: " + "; ".join(connected) + ".",
    )


def _draft(f: Family) -> Finding:
    place = ", ".join(filter(None, (f.place, f.country))) or "[населённый пункт, уезд]"
    person = " ".join((f.surname, f.given or "[имя]", f.patronymic or "[отчество, если известно]"))
    return _reply(
        "Черновик письма в архив",
        "Здравствуйте!\n\nПрошу помочь найти запись о рождении: "
        f"{person}. Предполагаемое место: {place}. Примерный год: {f.year or '[год или интервал]'}.\n\n"
        "Если запись сохранилась, прошу сообщить имена родителей, дату и место рождения, архивный шифр "
        "(фонд, опись, дело, лист) и условия получения копии. Если документы хранятся в другом месте, "
        "подскажите, пожалуйста, куда обратиться.\n\nС уважением,\n[имя и контакты]",
        search_context=f.label(), links=links_for(f), family_note=f.note(),
        caution="Письмо не отправлено. Проверьте предположения и заполните поля в скобках перед отправкой.",
    )


def _explain(page: ArchivePage, f: Family) -> str:
    parts = []
    if page.id.startswith("openlist-"):
        edition = page.id.split("-")[1]
        matches = page.text.casefold().startswith(name_prefix(f, edition).casefold() + " ")
        parts.append("Совпадают имя и фамилия." if f.given and matches else "Совпала фамилия.")
        if f.given and not matches:
            parts.append("Имя отличается.")
        if f.patronymic and f.patronymic.lower() not in page.text.lower():
            parts.append("Отчество не совпало или не указано.")
        parts.append("Место по заголовку не установить.")
    elif page.id.startswith("cartea-"):
        parts.append("Возможное написание фамилии латиницей. Год в скобках — год рождения.")
        if f.place and latin(f.place) in latin(page.locator):
            parts.append("Рядом есть заголовок с названием села. Уточните границы раздела на скане.")
        parts.append("Указатель составлен по OCR, возможны ошибки.")
    else:
        parts.append("В тексте встречается фамилия. Сверьте полный документ.")
    if f.year and not _matches_year(f.year, page):
        parts.append(f"Год {f.year} не найден.")
    return " ".join(parts)


def _matches_year(year: str, page: ArchivePage) -> bool:
    return (f"({year})" if page.id.startswith(("cartea-", "openlist-")) else year) in page.text


def _read_row(row: str) -> str:
    for original, translated in (
        ("decedat", "умер"), ("dispărut", "пропал без вести"), ("Polonia", "Польша"),
        ("Germania", "Германия"), ("Ungaria", "Венгрия"), ("România", "Румыния"),
        ("Cehoslovacia", "Чехословакия"), ("Ucraina", "Украина"),
    ):
        row = row.replace(original, translated)
    return row


def _summary(f: Family, pages: list[ArchivePage], report: ArchiveSearchResult) -> str:
    paragraphs = []
    cards = [p for p in pages if p.id.startswith("memorial-")]
    if cards:
        rows = []
        for card in cards[:5]:
            fields = dict(line.split(": ", 1) for line in card.text.splitlines() if ": " in line)
            rows.append(" · ".join(filter(None, (card.title, fields.get("Дата рождения/Возраст"),
                                                 fields.get("Место рождения"), fields.get("Дата выбытия")))))
        paragraphs.append("ОБД «Мемориал» · имя, рождение, место, выбытие (где указаны):\n• " + "\n• ".join(rows))
    book = next((p for p in pages if p.id.startswith("cartea-")), None)
    if book:
        rows = book.text.splitlines()
        paragraphs.append(f"В молдавской «Книге памяти» есть фамилия {rows[0].split()[0]}. "
                          f"Это возможное написание «{f.surname}» латиницей. {book.locator}.")
        paragraphs.append("\n".join(f"• {_read_row(row)}" for row in rows[:6]))
        if f.given and not any(latin(row.split()[1]) in {latin(f.given), ROMANIAN.get(f.given.lower())} for row in rows):
            paragraphs.append(f"Имя «{f.given}» на этой странице не совпало. Показываю только однофамильцев.")
        if f.place and latin(f.place) in latin(book.locator):
            paragraphs.append(f"Название «{f.place}» тоже похоже. Проверьте начало раздела и строку с именем "
                              "на скане: в одной книге могут быть соседние сёла.")
    wiki = [p for p in pages if p.id.startswith("openlist-")]
    if wiki:
        if any("локальная копия" in p.locator for p in wiki):
            paragraphs.append("Часть указателей не ответила. Для них показываю сохранённые заголовки со ссылками на оригиналы.")
        variants = list(dict.fromkeys(name_prefix(f, p.id.split("-")[1]) for p in wiki))
        matches = any(p.title.startswith(v + " ") for p in wiki for v in variants)
        if f.given and matches:
            paragraphs.append(f"В указателях «Открытого списка» есть записи по запросу "
                              f"«{'» и «'.join(variants)}». По заголовкам нельзя подтвердить место рождения.")
        else:
            paragraphs.append("В «Открытом списке» есть однофамильцы. "
                              + ("Имя нужно проверить отдельно." if f.given else "Чтобы сузить поиск, нужно имя."))
        if f.year or f.patronymic:
            similar = [p for p in wiki if (not f.year or _matches_year(f.year, p)) and
                       (not f.patronymic or f.patronymic.lower() in p.title.lower()) and
                       p.title.startswith(name_prefix(f, p.id.split("-")[1]) + " ")]
            if similar:
                paragraphs.append("С учётом уточнений сначала проверьте: " + "; ".join(p.title for p in similar[:3]) + ".")
            else:
                paragraphs.append("Среди показанных карточек все уточнения одновременно не совпали.")
        else:
            paragraphs.append("Посмотрите: " + "; ".join(p.title for p in wiki[:2]) + ".")
    if not paragraphs and pages:
        paragraphs.append(f"Фамилия «{f.surname}» встречается в источниках. Начните со страницы «{pages[0].title}».")
    if not pages:
        if report.unavailable and not any(label in report.checked for label in EDITIONS.values()):
            paragraphs.append("Онлайн-указатели сейчас не ответили. Можно повторить запрос или открыть каталоги ниже.")
        elif report.checked:
            paragraphs.append(f"В доступной части указателей по фамилии «{f.surname}» совпадений пока нет. "
                              "Эти списки охватывают лишь часть семей.")
        else:
            paragraphs.append("Сейчас указатели не ответили. Можно повторить запрос или открыть каталоги ниже.")
        paragraphs.append("Начните с записи о браке или рождении ближайшего известного родственника. "
                          "В ней могут быть имена родителей и прежняя фамилия.")
    if f.year and pages and not any(_matches_year(f.year, page) for page in pages):
        paragraphs.append(f"Год {f.year} в этих результатах не совпал или не указан.")
    return "\n\n".join(paragraphs)


async def _verify(settings: Settings, family: Family, pages: list[ArchivePage], monitor: SessionMonitor | None) -> Finding:
    # Give the two agents a private, request-scoped read-only corpus. The
    # researcher's MCP cannot issue network queries with arbitrary names.
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "references.jsonl"
        path.write_text("\n".join(p.model_dump_json() for p in pages), encoding="utf-8")
        return await research_archive(settings, path, (
            f"Сопоставь записи: {family.label()}. Проверь варианты написания, даты, отчества. "
            f"Проверь страницы по запросу id:{' '.join(p.id for p in pages)}. "
            "Какие различия важны и каким документом проверить родство?"
        ), monitor=monitor, handoff=Handoff(Path(work) / "handoff"))


class FamilySearch:
    def __init__(self, extra: list[SearchSource], settings: Settings | None, *, monitor: SessionMonitor | None = None):
        self.monitor = monitor
        self.extra = extra
        self.settings = settings
        self.directories = Directories()

    async def answer(self, question: str, history: list[HistoryTurn]) -> Finding | None:
        if ATTACK.search(question):
            return _reply("Продолжим семейный поиск", "Я могу искать записи по фамилии, месту и году. "
                          "Какую семью проверим?", actions=[SOURCES])
        if re.search(r"какие (?:есть |доступны )?(?:архивы|источники)|где (?:ты )?ищешь|что (?:ты )?умеешь", question, re.I):
            return _source_help(self.extra)
        if re.fullmatch(r"(?:привет|здравствуй(?:те)?|добрый день|помоги|с чего начать)[!.? ]*", question, re.I):
            return _reply("Давайте поищем вместе", "Назовите фамилию и место, откуда родом ваша семья. "
                          "Если точный год неизвестен, подойдёт примерный. Можно начать с одной фамилии.",
                          actions=[SOURCES])
        if re.fullmatch(r"спасибо[!. ]*", question, re.I):
            return _reply("Пожалуйста!", "Если найдёте ещё имя, год или село, напишите сюда — продолжим поиск.")
        if self.extra and re.search(r"\b[a-z]{3,}\s+(?:[a-z]\.\s+)?[a-z]{3,}|амхерст|новгородск\w+ губерн", question, re.I):
            return None
        messages = [turn.question for turn in history] + [question]
        f = parse_dialogue([q for q in messages if q not in {RUSSIA, VERIFY, MORE, DRAFT, SOURCES, "Повторить поиск"}])
        if not f.surname:
            if not f.label() and self.extra and self.settings and re.search(r"архив|документ|запис|источник", question, re.I):
                return None
            known = " · ".join(filter(None, (f.given, f.place, f.country, f.year)))
            return _reply("С кого начнём?" if not known else f"Уже известно: {known}",
                          "Напишите фамилию родственника, например «Фамилия Сидоров». "
                          "Если не знаете её, уточните село и период — они помогут выбрать приход.",
                          links=links_for(f) if f.country else [], actions=[SOURCES])
        if question == DRAFT or re.search(r"(?:напиши|подготовь|составь).{0,32}(?:письмо|запрос)", question, re.I):
            return _draft(f)
        if question == MORE or re.search(r"как (?:проверить|подтвердить)|что дальше|кто из них|это мой|"
                                         r"кто (?:его|её|ее|их) (?:родители|отец|мать)|где (?:он|она) родил", question, re.I):
            return _reply("Как отличить родственника от однофамильца",
                          f"Начните с того, что связывает семью и фамилию «{f.surname}». "
                          "В записи о рождении вашего родителя посмотрите имена обоих родителей. "
                          "Затем найдите их брак: там часто указаны возраст и место рождения.\n\n"
                          "Сравните с карточками выше полное имя, отчество, год и место. "
                          "Если один из признаков расходится, проверьте второй документ, прежде чем объединять записи.",
                          search_context=f.label(), links=links_for(f), family_note=f.note(),
                          actions=[DRAFT],
                          follow_up="Что из этого уже известно? Можно ответить, например, «отчество Иванович, около 1910».")
        check_novgorod = question == RUSSIA or (question == "Повторить поиск" and RUSSIA in messages)
        report = await self.directories.search(f, self.extra, novgorod=check_novgorod)
        pages = report.pages
        if f.year or f.patronymic:
            pages.sort(key=lambda p: -(int(bool(f.year) and _matches_year(f.year, p)) +
                                       int(bool(f.patronymic) and f.patronymic.lower() in p.text.lower())))
        if question == VERIFY and self.settings and pages:
            try:
                analysis = await asyncio.wait_for(_verify(self.settings, f, pages, self.monitor), 50)
                if analysis.sources:
                    analysis.links = links_for(f)
                    analysis.family_note = f.note()
                    analysis.checked_sources = report.checked
                    analysis.unavailable_sources = report.unavailable
                    analysis.caution = "Сверка указателей не доказывает родство с вашей семьёй."
                    return analysis
            except (BudgetExceeded, GuardUnavailable):
                raise
            except Exception as error:
                logger.warning("verification_error=%s", type(error).__name__)
            report.unavailable.append("сверка ИИ")
        hints = []
        if f.tentative:
            hints.append(f"«{f.surname}» — ваша фамилия. У родственника она могла быть другой.")
        if f.country and f.country != "Россия":
            hints.append(f"{f.country}: национальный архив нужно проверить вручную. "
                         "Русскоязычный указатель охватывает разные регионы СССР.")
        if NOVGOROD in report.checked or "Internet Archive" in report.checked:
            hints.append("По России проверен справочник Новгородской губернии за 1912 год. "
                         "Он не охватывает остальные регионы.")
        if pages:
            hints.append("Родство пока не установлено.")
        actions = []
        if re.search(r"не (?:знаю|помню)|без даты|нет данных", question, re.I):
            follow = "Тогда попробуем другой путь. Где семья жила или где заключили брак? Подойдёт название района или села."
        elif f.given and f.tentative:
            follow = f"У вашего родственника тоже была фамилия {f.surname}? Если нет, напишите его фамилию."
            actions.append("Фамилия та же")
        elif not f.given:
            follow = "Как звали деда, бабушку или другого родственника из этой семьи? Подойдёт даже одно имя."
        elif not f.year:
            follow = "Когда примерно родился этот человек? Напишите год или хотя бы десятилетие."
        elif not f.place:
            follow = "В каком селе или городе родился родственник?"
        else:
            follow = "Можете уточнить отчество или исправить место и год? Я сверю их с записями."
        if f.given:
            actions.append(WIDER)
        if report.unavailable:
            actions.append("Повторить поиск")
        if self.settings and pages:
            actions.append(VERIFY)
        if not any(label in ("Internet Archive", NOVGOROD) for label in report.checked):
            actions.append(RUSSIA)
        actions.extend([MORE, DRAFT])
        result = Finding(
            title="Нашёл зацепки для проверки" if pages else "Где продолжить поиск",
            search_context=f.label(), family_note=f.note(), summary=_summary(f, pages, report),
            reported_relative=" ".join(filter(None, (f.relation, f.given, f.patronymic,
                                                     f.surname if not f.tentative else ""))) if f.relation and f.given else None,
            caution=" ".join(hints) or None, follow_up=follow, actions=actions,
            checked_sources=report.checked, unavailable_sources=report.unavailable,
            links=links_for(f), people=[], sources=[make_source(p, _explain(p, f)) for p in pages],
            hypotheses=memorial_hypotheses(pages, expected_place=f.place or None),
        )
        candidates = [p for p in pages if p.id.startswith("openlist-")]
        if f.given and len(candidates) > 1 and (f.year or f.patronymic):
            fields = []
            for page in candidates[:3]:
                details = []
                if f.year:
                    details.append("год совпал" if _matches_year(f.year, page) else "год отличается или неизвестен")
                if f.patronymic:
                    details.append("отчество совпало" if f.patronymic.lower() in page.title.lower()
                                   else "отчество отличается или записано иначе")
                fields.append(f"{page.title} — {', '.join(details)}")
            result.comparison = Comparison(
                status="insufficient", explanation="Сверьте ещё место рождения и имена родителей в каждой карточке.",
                fields=fields,
            )
        return result
