import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from starlette.testclient import TestClient

from ancestory.config import Settings
from ancestory.family_request import extract_branch_clue, extract_family_clue, is_self_introduction, reply_branch, reply_place
from ancestory.memorial import parse_card
from ancestory.services.archive_research import Verdict, research_archive
from ancestory.web import create_app


_TWO_BRANCHES = (
    "Привет я Мария Петрова, родилась в Норвегии. Мои родители оба из эстонии "
    "мою бабушку и дедушку по маме зовут анна сидорова ивановна и пётр сидоров "
    "а по папе елена новикова и николай петров найди предков"
)


async def safe_screen(texts, **_kwargs):
    from ancestory.security.guard import GuardVerdict
    return GuardVerdict(verdict="safe", reason="", flagged=[])


def archive_session(*pages):
    session = MagicMock(retrieved_pages={page.id: page for page in pages}, unavailable_sources=set(), blocked_ids=set(), top_hits=[], screened=set())
    session.__aenter__.return_value = session
    session.call_tool = AsyncMock()
    return session


def card(card_id, surname, given, place):
    fields = {
        "Фамилия": surname, "Имя": given, "Отчество": "Иванович",
        "Дата рождения/Возраст": "1900", "Место рождения": f"с. {place}",
    }
    return parse_card(card_id, "".join(
        f'<span class="card_param-title">{key}</span>'
        f'<span class="card_param-result">{value}</span>' for key, value in fields.items()
    ))


class FamilyRequestTest(unittest.TestCase):
    def test_extracts_shared_surname_and_village_without_given_names(self):
        requests = (
            "я алексей соколов у меня отец соколов павел из села примерное найди мне предков",
            "Привет, я Алексей Соколов, у меня отец Соколов Павел из села Примерное, найди предков.",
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

    def test_detects_long_personal_intro_but_not_regular_search(self):
        self.assertTrue(is_self_introduction(
            "Привет я Мария Петрова, родилась в Норвегии. Бабушка из Швеции. Найди предков.",
        ))
        self.assertFalse(is_self_introduction("Я ищу предков Петровых из Осло."))

    def test_accepts_conversational_mother_and_father_replies(self):
        self.assertEqual("mother", reply_branch("мама"))
        self.assertEqual("father", reply_branch("папа"))
        self.assertEqual("mother", reply_branch("по маме"))
        self.assertEqual("father", reply_branch("По папе."))
        self.assertIsNone(reply_branch("Найди предков"))

    def test_follow_up_resolves_branch_and_uses_parents_country_not_birthplace(self):
        mother = extract_branch_clue("по маме", _TWO_BRANCHES)
        father = extract_branch_clue("по папе.", _TWO_BRANCHES)
        bare_mother = extract_branch_clue("мама", _TWO_BRANCHES)
        self.assertEqual(("Сидорова", "Сидоров"), mother.surnames)
        self.assertEqual(("Новикова", "Петров"), father.surnames)
        self.assertEqual(("Сидорова", "Сидоров"), bare_mother.surnames)
        self.assertEqual("Эстония", mother.village)
        public = mother.public_question().casefold()
        self.assertNotIn("анна", public)
        self.assertNotIn("николай", public)
        self.assertNotIn("норвег", public)

    def test_selected_cards_are_searched_even_without_an_estonian_archive(self):
        app = create_app(settings=Settings(api_key="test-key", folder_id="test-folder"), memorial_records=("17",), public_search=False)
        client = TestClient(app, base_url="http://localhost")
        archive = archive_session(card("17", "Кузнецов", "Семён", "Примерное"))
        with (patch("ancestory.services.archive_research.ArchiveSession", return_value=archive),
              patch("ancestory.services.archive_research.Runner.run") as run,
              patch("ancestory.services.archive_research.screen", side_effect=safe_screen)):
            response = client.post("/api/research", json={
                "question": "по маме", "history": [{"question": _TWO_BRANCHES}],
            })
        archive.call_tool.assert_awaited_once_with("search_archive", {"query": "Сидорова Сидоров Эстония", "limit": 8})
        run.assert_not_called()
        self.assertEqual(200, response.status_code)
        result = response.json()
        self.assertEqual("По матери: Сидорова, Сидоров · Эстония", result["search_context"])
        self.assertEqual("Подходящих записей нет", result["title"])
        self.assertIn("не всего архива", result["summary"])
        self.assertEqual("https://www.ra.ee/dgs/explorer.php", result["archive_catalog_url"])
        self.assertEqual([], result["sources"])
        self.assertEqual([], result["hypotheses"])

    def test_grandfathers_place_refines_previous_branch_via_api(self):
        app = create_app(settings=Settings(api_key="test-key", folder_id="test-folder"), memorial_records=("17",), public_search=False)
        client = TestClient(app, base_url="http://localhost")
        for question in ("дед из иван города", "Дедушка родился в Ивангороде.", "мой дед из города Ивангорода"):
            self.assertEqual("Ивангород", reply_place(question))
        archive = archive_session()
        with (patch("ancestory.services.archive_research.ArchiveSession", return_value=archive),
              patch("ancestory.services.archive_research.screen", side_effect=safe_screen)):
            response = client.post("/api/research", json={
                "question": "дед из иван города", "history": [
                    {"question": _TWO_BRANCHES}, {"question": "по маме"},
                    *[{"question": "Спасибо"} for _ in range(12)],
                ],
            })
        archive.call_tool.assert_awaited_once_with("search_archive", {"query": "Сидорова Сидоров Ивангород", "limit": 8})
        self.assertEqual(200, response.status_code)
        result = response.json()
        self.assertEqual("По матери: Сидорова, Сидоров · Ивангород", result["search_context"])
        self.assertEqual("Подходящих записей нет", result["title"])
        self.assertEqual([], result["sources"])


class FamilyResearchTest(unittest.IsolatedAsyncioTestCase):
    settings = Settings(api_key="test-key", folder_id="test-folder")

    async def test_unparsed_introduction_does_not_call_model_or_archive(self):
        with patch("ancestory.services.archive_research.build_client") as build_client:
            result = await research_archive(
                self.settings, None, "Привет я Мария Петрова. Обе бабушки из Швеции. Найди предков.",
                memorial_records=("17", "18"),
            )
        build_client.assert_not_called()
        self.assertEqual("Уточните, какую ветку искать", result.title)
        self.assertEqual([], result.sources)
        self.assertEqual([], result.hypotheses)

    async def test_rejects_mismatched_memorial_cards_even_if_the_agent_selects_them(self):
        pages = [card("17", "Соколов", "Павел", "Примерное"), card("18", "Соколов", "Дмитрий", "Примерное")]

        class FakeArchiveSession:
            retrieved_pages = {page.id: page for page in pages}
            unavailable_sources = set()
            blocked_ids = set()
            top_hits: list = []
            screened: set = set()

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

        async def run(agent, *_args, **_kwargs):
            self.assertEqual("archive_researcher", agent.name)
            return SimpleNamespace(
                final_output_as=lambda *args, **kwargs: '{"page_ids":["memorial-17","memorial-18"]}',
                context_wrapper=SimpleNamespace(usage=SimpleNamespace(input_tokens=0, output_tokens=0)),
            )

        with (patch("ancestory.services.archive_research.ArchiveSession", return_value=FakeArchiveSession()),
              patch("ancestory.services.archive_research.Runner.run", side_effect=run),
              patch("ancestory.services.archive_research.screen", side_effect=safe_screen)):
            result = await research_archive(
                self.settings, None, "Найди предков Петровых из Швеции", memorial_records=("17", "18"),
            )
        self.assertEqual([], result.sources)
        self.assertEqual([], result.hypotheses)
        self.assertIn("не всего архива", result.summary)

    async def test_surname_only_matches_can_be_cited_without_a_family_tree(self):
        archive = archive_session(
            card("17", "Сидоров", "Павел", "Примерное"),
            card("18", "Сидоров", "Дмитрий", "Примерное"),
        )

        async def run(agent, inputs, **_kwargs):
            self.assertEqual("archive_verifier", agent.name)
            self.assertEqual(["memorial-17", "memorial-18"], [page["id"] for page in json.loads(inputs)["pages"]])
            verdict = Verdict(
                title="Совпадает фамилия", summary="Место не совпадает.", caution=None, comparison=None,
                citations=[{"page_id": "memorial-17", "evidence": "Совпадение по фамилии"}],
                parentage_page_id=None, child=None, father=None, mother=None,
            )
            return SimpleNamespace(
                final_output_as=lambda *args, **kwargs: verdict,
                context_wrapper=SimpleNamespace(usage=SimpleNamespace(input_tokens=0, output_tokens=0)),
            )

        app = create_app(settings=self.settings, memorial_records=("17", "18"), public_search=False)
        client = TestClient(app, base_url="http://localhost")
        with (patch("ancestory.services.archive_research.ArchiveSession", return_value=archive),
              patch("ancestory.services.archive_research.Runner.run", side_effect=run),
              patch("ancestory.services.archive_research.screen", side_effect=safe_screen)):
            response = client.post("/api/research", json={
                "question": "по маме", "history": [{"question": _TWO_BRANCHES}],
            })
        self.assertEqual(200, response.status_code)
        result = response.json()
        self.assertEqual(["memorial-17"], [source["id"] for source in result["sources"]])
        self.assertEqual([], result["hypotheses"])
        self.assertEqual([], result["people"])
        self.assertIn("только подключённые карточки", result["caution"])
