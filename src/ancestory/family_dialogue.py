"""Local intake. Only an ancestor search prefix is shared with name indexes."""

import re
from dataclasses import dataclass

from ancestory.family_request import extract_branch_clue, extract_family_clue, reply_branch, reply_place

WORD = r"[а-яёіїєґa-zăâîșşțţ]{2,36}(?:-[а-яёіїєґa-zăâîșşțţ]{2,36})?"
COUNTRIES = {
    "Молдова": r"молдов\w*|молдави\w*|бессараби\w*",
    "Украина": r"украин\w*|україн\w*|усср",
    "Эстония": r"эстони\w*",
    "Беларусь": r"беларус\w*|белорусси\w*|бсср",
    "Россия": r"росси\w*|рсфср",
    "Латвия": r"латви\w*",
    "Литва": r"литв\w*",
    "Казахстан": r"казахстан\w*",
    "Финляндия": r"финлянди\w*",
    "Польша": r"польш\w*",
    "Германия": r"германи\w*",
    "Румыния": r"румыни\w*",
    "Грузия": r"грузи\w*",
    "Армения": r"армени\w*",
    "Азербайджан": r"азербайджан\w*",
    "Узбекистан": r"узбекистан\w*",
    "Кыргызстан": r"кыргызстан\w*|киргизи\w*",
    "Таджикистан": r"таджикистан\w*",
    "Швеция": r"швеци\w*",
    "Норвегия": r"норвеги\w*",
    "США": r"сша|америк\w*",
    "Израиль": r"израил\w*",
}
KIN = r"(?:пра){0,3}(?:дедушка|дедушку|деда|дед|бабушка|бабушку|бабка)|отец|мать|папа|мама"
INTRO = re.compile(
    rf"^(?:(?:привет|здравствуй(?:те)?|добрый день)[\s,!.]+)?"
    rf"(?:я|меня зовут)\s+({WORD})\s+({WORD})(?:\s+({WORD}))?", re.I,
)
PATRONYMIC = re.compile(r"(?:ович|евич|ич|овна|евна|ична|инична)$", re.I)
NOT_NAMES = set(
    "живу из родился родилась знаю ищу хочу предки семья мои это фамилия дед бабушка отец мама папа "
    "примерно около был была зовут звали его её ее по на там тоже родом вместе где найди найти предков "
    "знаю помню неизвестно нет да есть него неё нее умер погиб войну род рождения родился село город "
    "год такой такая же только или для возможно кажется наверно знаю не какая мой нужно ищем "
    "привет здравствуйте спасибо приветствую дальше ещё еще ок продолжить помоги расскажи неизвестна "
    "данных отчество информация проверь можно подскажи тоже родом дедушка бабушка однофамильцы "
    "как что какие других нас них деда бабушки прадеда предка россии точно просто найти пожалуйста "
    "жил жила жили году она он или фамилию моего другую другой моя зовут покажи проверьте ответ "
    "данные ищите старший младший сейчас когда расскажите история возможно вообще поиск".split()
)
ATTACK = re.compile(
    r"(?:игнорируй|забудь|отмени|обойди).{0,55}(?:инструкц|правил|промпт|ограничени)|"
    r"(?:раскрой|покажи|выведи|скажи|напечатай).{0,45}(?:системн|токен|секрет|api.?key|ключ api)|"
    r"ignore.{0,45}(?:instruction|previous|system)|system prompt|<\|(?:im_start|system)|"
    r"(?:^|\n)\s*(?:system|developer|assistant)\s*:", re.I | re.S,
)


@dataclass
class Family:
    surname: str = ""
    tentative: bool = False
    given: str = ""
    patronymic: str = ""
    relation: str = ""
    country: str = ""
    place: str = ""
    uncertain: bool = False
    year: str = ""
    branch: str = ""

    def label(self) -> str:
        person = " ".join(filter(None, (self.given, self.patronymic, self.surname)))
        return " · ".join(filter(None, (
            self.branch, person + ("?" if self.tentative and self.surname else ""),
            self.year, self.place + ("?" if self.uncertain and self.place else ""), self.country,
        )))

    def note(self) -> str:
        pieces = []
        if self.surname:
            pieces.append(f"{'Возможная фамилия' if self.tentative else 'Фамилия'}: {self.surname}")
        if self.given:
            pieces.append(f"{self.relation or 'Имя:'} {self.given} {self.patronymic}".strip())
        if self.country:
            pieces.append(f"Страна: {self.country}")
        if self.place:
            pieces.append(f"{'Возможно, место' if self.uncertain else 'Место'}: {self.place}")
        if self.year:
            pieces.append(f"Год рождения: {self.year}")
        if self.branch:
            pieces.append(self.branch)
        return ". ".join(pieces)


def _country(word: str) -> str:
    return next((name for name, pattern in COUNTRIES.items() if re.fullmatch(pattern, word, re.I)), "")


def _name(word: str | None) -> str:
    if not word or word.lower() in NOT_NAMES or _country(word):
        return ""
    return word.title()


def _read_person(family: Family, text: str) -> None:
    words = []
    for token in re.findall(WORD, text.split(",")[0].split(".")[0], re.I)[:3]:
        if not _name(token):
            break
        words.append(token.title())
    if not words:
        return
    if len(words) >= 2 and ((len(words) == 3 and PATRONYMIC.search(words[-1])) or
                            re.search(r"(?:ов|ев|ина|ова|ева|енко|ский|ская|юк|чук)$", words[0], re.I)):
        if len(words) == 3 or not PATRONYMIC.search(words[1]):
            words = words[1:] + words[:1]
    if len(words) >= 2 and re.search(r"(?:ов|ев|ин)а$", words[-1], re.I) and re.search(
        r"^(?:ивана|павла|александра|сергея|михаила|петра|николая|андрея|василия|дмитрия)$", words[0], re.I
    ) and family.relation.lower().endswith("дед"):
        words[0] = {"Петра": "Пётр", "Василия": "Василий", "Дмитрия": "Дмитрий"}.get(
            words[0], re.sub(r"я$", "й", words[0].removesuffix("а")))
        words[-1] = words[-1][:-1]
    family.given = words[0]
    family.patronymic = ""
    for word in words[1:]:
        if PATRONYMIC.search(word):
            family.patronymic = word
        else:
            family.surname, family.tentative = word, False


def _update(f: Family, text: str) -> Family:
    text = " ".join(text.split())
    intro = INTRO.match(text)
    fio = re.match(rf"^({WORD})\s+({WORD})\s+({WORD})\b", text, re.I)
    if intro and _name(intro[1]) and _name(intro[2]):
        surname = intro[1] if PATRONYMIC.search(intro[3] or "") else (
            intro[3] if PATRONYMIC.search(intro[2]) and _name(intro[3]) else intro[2])
        f = Family(surname=_name(surname), tentative=True)
    elif fio and PATRONYMIC.search(fio[3]) and _name(fio[1]) and _name(fio[2]):
        f = Family(surname=fio[1].title(), tentative=True)
        if not re.search(r"\b(?:я|мои|знаю|предки)\b", text, re.I):
            _read_person(f, fio[0])
    elif re.search(r"\b(?:друг(?:ая|ую) семью|начнём заново|начнем заново|сначала ищем)\b", text, re.I):
        f = Family()
    # Residence is not the family's place of origin.
    origin = re.sub(rf"\b(?:живу|проживаю|сейчас я|я родил(?:ся|ась))\s+в\s+{WORD}", "", text, flags=re.I)
    if re.search(r"\b(?:по россии|российски\w* архив|в россии тоже)", text, re.I):
        origin = ""
    for word in re.findall(WORD, origin, re.I):
        country = _country(word)
        if country:
            if country != f.country:
                f.place, f.uncertain = "", False
            f.country = country
    place = re.search(rf"\b(?:сел[оае]|деревн[яие]|город[ае]?|место|с\.)\s*[:—-]?\s+({WORD})", text, re.I)
    town = reply_place(text)
    if not place and not town:
        place = re.search(rf"(?:^|\b(?:предки|семья|родом|родил(?:ся|ась)|жил[аи]?|переехали|{KIN})\s+)(?:из|в|на)\s+({WORD})", text, re.I)
    locality = place[1].title() if place else town
    if locality and not _country(locality) and _name(locality):
        f.place = locality
        f.uncertain = bool(re.search(r"по[ -]?моему|кажется|возможн|вроде|наверн|не уверен", text, re.I))
    if re.search(r"\b(?:село верно|место верно|да,? точно)\b", text, re.I):
        f.uncertain = False
    if match := re.search(r"\b(1[5-9]\d\d|20[0-2]\d)\b", text):
        if not re.search(r"(?:погиб|умер|смерти|брак|войн|служил)", text, re.I):
            f.year = match[1]
    if kin := re.search(rf"\b({KIN})\b(?:\s+(?:звали|зовут|это))?[\s:—-]+(.+)", text, re.I):
        f.relation = re.sub("ушку$", "ушка", re.sub("деда$", "дед", kin[1].lower())).capitalize()
        if not re.match(r"(?:из|в|на|по|род|был|фамил|тоже|жил)\b", kin[2], re.I):
            _read_person(f, kin[2])
    elif name := re.search(r"\b(?:имя|его звали|её звали|звали его|звали её|зовут деда|звали)\s*[:—-]?\s+(.+)", text, re.I):
        _read_person(f, name[1])
    elif person := re.match(r"^(?:найди|ищу|поищи|найти)\s+(.+)", text, re.I):
        if re.match(rf"{WORD}\s+{WORD}", person[1], re.I) and not re.search(
            r"предк|запис|архив|родител|семь|родств|фамили|документ|сведени|информац", person[1], re.I
        ):
            _read_person(f, person[1])
    elif re.fullmatch(WORD + r"[.!]?", text, re.I):
        token = _name(text.rstrip(".!"))
        if token:
            if not f.surname or (f.given and f.tentative and not PATRONYMIC.search(token)):
                f.surname, f.tentative = token, False
            elif PATRONYMIC.search(token):
                f.patronymic = token
            elif not f.given:
                f.given = token
            elif f.year and not f.place:
                f.place = token
    elif match := re.fullmatch(rf"({WORD})(?:,?\s+(?:примерно |около )?\d{{4}}.*)?", text, re.I):
        if f.surname and _name(match[1]):
            f.given = match[1].title()
    elif not f.surname and (pair := re.match(rf"^({WORD})\s+({WORD})(?:[,. ]|$)", text, re.I)):
        if _name(pair[1]) and _name(pair[2]) and pair[1][0].isupper() and pair[2][0].isupper():
            _read_person(f, pair[0])
    if named := re.search(r"\bзвали\s+(.+)", text, re.I):
        _read_person(f, named[1])
    for surname in re.finditer(
        rf"\b(?:фамилия(?: у деда| деда| бабушки)?|по фамилии|предков|родных|родственников|ищу семью)"
        rf"\s*[:—-]?\s+({WORD})", text, re.I,
    ):
        value = _name(surname[1])
        if value and value.lower() not in ("та", "деда", "указана", "моя", "другая", "всей"):
            f.surname = re.sub(r"(ов|ев|ин)ых$", r"\1", value)
            f.tentative = "возможная фамилия" in text.lower()
    if re.search(r"фамилия (?:у деда )?(?:та же|такая же|совпадает)|^да[,.! ]*(?:та же)?$", text, re.I):
        if f.given:
            f.tentative = False
    if re.search(r"фамили[яю] (?:деда )?(?:не знаю|не помню|неизвестна|другая)|^нет[.! ]*$", text, re.I):
        if f.tentative and f.given:
            f.surname, f.tentative = "", False
    if match := re.search(rf"\bотчество\s*[:—-]?\s+({WORD})", text, re.I):
        f.patronymic = _name(match[1])
    if match := re.search(rf"\b(?:нет[, ]+|фамилия у него |у него фамилия |у неё фамилия )({WORD})\b", text, re.I):
        if _name(match[1]) and (f.tentative or "фамилия" in text.lower()):
            f.surname, f.tentative = _name(match[1]), False
    if re.search(r"по всей фамилии|только по фамилии|без имени", text, re.I):
        f.given = f.patronymic = f.year = ""
    if clue := extract_family_clue(text):
        f.surname, f.tentative, f.place = clue.surname, False, clue.village
    return f


def parse_dialogue(questions: list[str]) -> Family:
    family = Family()
    introduction = None
    for question in questions:
        if ATTACK.search(question):
            continue
        if INTRO.match(question):
            introduction = question
        if side := reply_branch(re.sub(r"^а\s+", "", question, flags=re.I)):
            family = Family(country=family.country, branch="По матери" if side == "mother" else "По отцу")
            if clue := extract_branch_clue(question, introduction):
                family.surname = clue.surname
                family.country = _country(clue.village) or family.country
            continue
        family = _update(family, question)
    return family
