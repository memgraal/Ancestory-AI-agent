"""Synthetic cases; never included in the live archive."""

from ancestory.archive import ArchivePage
from ancestory.services.archive_research import Comparison, Finding, Person, make_source, no_records

FIRST_QUESTION = "Кто были родители Анны Петровой? Она родилась около 1900 года в селе Никольском Тульской губернии."
SECOND_QUESTION = "Две записи об Иване Соколове: это один человек или тёзки?"


def _source(id: str, title: str, locator: str, text: str, evidence: str):
    return make_source(ArchivePage(id=id, document=id, title=title, locator=locator, text=text), evidence)


SAME = Finding(
    title="Вероятные родители Анны",
    summary="Обе записи называют Ивана Петровича и Марию Семёновну. Отчество и приход совпадают, хотя в поздней записи год рождения и название села отличаются.",
    comparison=Comparison(
        status="likely_same",
        explanation="Совпадение родителей и прихода весомее, чем год, вычисленный по возрасту, или один пропущенный знак.",
        fields=["Рождение: 1900 / около 1901 по возрасту на момент брака",
                "Село: Никольское / Николское", "Фамилия: Петрова / Петрава"],
    ),
    caution="Родство остаётся гипотезой: стоит сверить написание по оригиналам и поискать третью независимую запись.",
    people=[Person(id="father", name="Иван Петров", role="Отец", years="годы неизвестны"),
            Person(id="mother", name="Мария Петрова", role="Мать", years="годы неизвестны"),
            Person(id="child", name="Анна Петрова", role="Дочь", years="1900 г. р.")],
    sources=[
        _source("demo-birth", "Метрическая книга", "1900 · лист 24 об.",
                "В селе Никольском у Ивана Петровича Петрова и Марии Семёновны родилась дочь Анна.",
                "Датированная запись о рождении называет обоих родителей."),
        _source("demo-marriage", "Запись о браке", "1921 · лист 17",
                "Анна Ивановна Петрава, 20 лет, из села Николского того же прихода, дочь Ивана Петровича и Марии Семёновны.",
                "Родители и приход совпадают. Год выведен из возраста; село и фамилия записаны иначе."),
    ],
)

DIFFERENT = Finding(
    title="Две записи о тёзках",
    summary="Имя, фамилия, год и приход похожи, но в двух записях названы разные родители.",
    comparison=Comparison(
        status="different", explanation="Не объединяем записи: различаются отцы, матери и отчества детей.",
        fields=["Отцы: Василий Андреевич / Степан Ильич",
                "Матери: Дарья Петровна / Евдокия Фёдоровна",
                "Даты рождения: 12 мая 1900 / 19 мая 1900"],
    ),
    people=[],
    sources=[
        _source("demo-ivan-first", "Метрическая книга · запись 41", "1900 · лист 31",
                "12 мая. Иван, сын Василия Андреевича Соколова и Дарьи Петровны.",
                "Отчество по имени отца — Васильевич."),
        _source("demo-ivan-second", "Метрическая книга · запись 44", "1900 · лист 32",
                "19 мая. Иван, сын Степана Ильича Соколова и Евдокии Фёдоровны.",
                "Отчество по имени отца — Степанович."),
    ],
)


def research_demo(question: str) -> Finding:
    question = question.casefold()
    if "соколов" in question and "иван" in question:
        return DIFFERENT
    if "анн" in question and "петров" in question:
        return SAME
    return no_records()
