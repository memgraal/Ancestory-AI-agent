import unittest

from ancestory.memorial import parse_card
from ancestory.services.archive_research import Verdict, present_verdict


def fixture(fields: dict[str, str]) -> str:
    return "".join(
        f'<div><span class="card_param-title">{key}</span>'
        f'<span class="card_param-result">{value}</span></div>'
        for key, value in fields.items()
    )


class MemorialCardTest(unittest.TestCase):
    def test_extracts_only_archival_fields_and_preserves_original_values(self):
        fields = {
            "Фамилия": "Соколов", "Имя": "Иван", "Отчество": "Петрович",
            "Место рождения": "с. Примерское", "Дата выбытия": "__.03.1945",
            "Последнее место службы": "п/п 12345 &quot;и&quot;",
            "Произвольное поле": "не передавать поисковику",
        }
        page = parse_card("123", fixture(fields))
        self.assertEqual("memorial-123", page.id)
        self.assertEqual("reference", page.kind)
        self.assertIn("Дата выбытия: __.03.1945", page.text)
        self.assertIn('п/п 12345 "и"', page.text)
        self.assertNotIn("Произвольное поле", page.text)
        self.assertEqual("https://obd-memorial.ru/html/info.htm?id=123", page.url)

    def test_rejects_non_card_pages_and_unsafe_ids(self):
        with self.assertRaises(ValueError):
            parse_card("123", "<html>Войдите</html>")
        with self.assertRaises(ValueError):
            parse_card("123&param=456", fixture({"Фамилия": "Соколов", "Имя": "Иван"}))

    def test_comparison_shows_both_card_values_even_if_model_omits_them(self):
        names = {"Фамилия": "Соколов", "Имя": "Иван", "Дата рождения/Возраст": "1900"}
        left = parse_card("123", fixture({**names, "Место рождения": "Примерское", "Дата выбытия": "__.03.1945"}))
        right = parse_card("234", fixture({**names, "Место рождения": "Примерное", "Дата выбытия": "__.05.1945"}))
        verdict = Verdict(
            title="Один человек", summary="Сводка", caution=None,
            comparison={"status": "likely_same", "explanation": "Есть сходство", "fields": ["Даты"]},
            citations=[{"page_id": page.id, "evidence": "Карточка"} for page in (left, right)],
            parentage_page_id=None, child=None, father=None, mother=None,
        )
        finding = present_verdict(verdict, [left, right])
        self.assertIn("Место рождения: Примерское / Примерное", finding.comparison.fields)
        self.assertIn("Дата выбытия: __.03.1945 / __.05.1945", finding.comparison.fields)
        self.assertEqual([], finding.people)
