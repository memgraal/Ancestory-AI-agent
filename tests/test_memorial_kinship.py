import unittest

from ancestory.archive import ArchivePage
from ancestory.memorial_kinship import memorial_hypotheses
from ancestory.services.archive_research import clean_caution


def card(card_id, name, patronymic, year, village="Примерское", surname="Соколов"):
    return ArchivePage(
        id=f"memorial-{card_id}", document="test", title="Карточка", locator="Тест",
        text=f"Фамилия: {surname}\nИмя: {name}\nОтчество: {patronymic}\n"
             f"Дата рождения/Возраст: __.__.{year}\nМесто рождения: губерния, с. {village}",
    )


class KinshipTest(unittest.TestCase):
    def test_suggests_siblings_and_parent_without_using_duplicate_or_other_village(self):
        pages = [
            card("1", "Лаврентий", "Андреевич", 1900),
            card("2", "Афанасий", "Лаврентьевич", 1922),
            card("3", "Степан", "Андреевич", 1909),
            card("4", "Лаврентий", "Андреевич", 1900),
            card("5", "Василий", "Андреевич", 1907, village="Другое"),
            card("6", "Дмитрий", "Васильевич", 1908),
        ]
        hints = memorial_hypotheses(pages)
        self.assertEqual(["father", "siblings"], [hint.relation for hint in hints])
        self.assertEqual([("memorial-1", "memorial-2"), ("memorial-1", "memorial-3")],
                         [hint.source_ids for hint in hints])

    def test_matched_village_alone_is_not_kinship(self):
        self.assertEqual([], memorial_hypotheses([
            card("1", "Лаврентий", "Андреевич", 1900),
            card("2", "Степан", "Андреевич", 1909, surname="Иванов"),
        ]))

    def test_caution_rejects_placeholder_but_preserves_real_note(self):
        for value in (None, "", " null ", "None", "undefined"):
            self.assertIsNone(clean_caution(value))
        self.assertEqual("Сверить оригинал.", clean_caution(" Сверить оригинал. "))
