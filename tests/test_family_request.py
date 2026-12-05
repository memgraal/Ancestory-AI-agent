import unittest

from ancestory.family_request import extract_family_clue


class FamilyRequestTest(unittest.TestCase):
    def test_extracts_shared_surname_and_village_without_given_names(self):
        requests = (
            "я алексей соколов у меня отец соколов павел из села примерное найди мне предков",
            "Меня зовут Алексей Соколов. Мой отец Павел Соколов родился в селе Примерное. Найди предков.",
        )
        for request in requests:
            with self.subTest(request=request):
                clue = extract_family_clue(request)
                self.assertIsNotNone(clue)
                self.assertEqual(("Соколов", "Примерное"), (clue.surname, clue.village))
                public = clue.public_question().casefold()
                self.assertNotIn("алексей", public)
                self.assertNotIn("павел", public)

    def test_does_not_guess_a_surname_when_there_is_no_shared_name(self):
        self.assertIsNone(extract_family_clue(
            "Я Алексей Соколов, мой отец Павел Иванов из села Примерное. Найди предков.",
        ))
