import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from httpx import Request, Response
from openai import AuthenticationError
from starlette.testclient import TestClient

from ancestory.archive import Archive, ArchivePage
from ancestory.config import Settings
from ancestory.services.archive_demo import FIRST_QUESTION, SECOND_QUESTION
from ancestory.services.archive_research import ArchiveSession, Candidates, Verdict, present_verdict, research_archive
from ancestory.web import create_app


def page(page_id, text):
    return ArchivePage(
        id=page_id, document="test", title="Метрическая книга",
        locator=f"Лист {page_id}", text=text,
    )


async def safe_screen(texts, **_kwargs):
    from ancestory.security.guard import GuardVerdict
    return GuardVerdict(verdict="safe", reason="", flagged=[])


class ArchiveTest(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_retrieves_variant_and_tracks_ids(self):
        pages = [
            page("1", "Анна Петрова, 1900, Никольское"),
            page("2", "Анна Петрова, 1901, Николское"),
            page("3", "Иван Кузнецов, 1890, Берёзово"),
        ]
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "archive.jsonl"
            path.write_text("\n".join(record.model_dump_json() for record in pages), encoding="utf-8")
            archive = Archive.load(path)
            self.assertEqual(["1", "2"], [p.id for p in archive.search("Никольское 1900")])
            async with ArchiveSession(path) as server:
                tools = await server.list_tools()
                self.assertEqual(["search_archive"], [tool.name for tool in tools])
                result = await server.call_tool("search_archive", {"query": "Никольское 1900"})
                self.assertFalse(result.is_error)
                self.assertEqual({"1", "2"}, set(server.retrieved_pages))

    async def test_live_handoff_uses_only_pages_returned_by_mcp(self):
        pages = [page("1", "Анна Петрова, 1900, Никольское"),
                 page("2", "Анна Петрава, 1901, Николское"),
                 page("3", "Иван Кузнецов, 1890, Берёзово")]
        calls = []

        async def run(agent, inputs, **_kwargs):
            calls.append(agent.name)
            if agent.name == "archive_researcher":
                await agent.mcp_servers[0].call_tool("search_archive", {"query": "Никольское 1900"})
                self.assertIsNone(agent.output_type)
                output = Candidates(page_ids=["1", "2", "3"]).model_dump_json()
            else:
                self.assertEqual(["1", "2"], [item["id"] for item in json.loads(inputs)["pages"]])
                output = Verdict(
                    title="Вывод", summary="Сводка", caution=None,
                    comparison={"status": "likely_same", "explanation": "Совпадение", "fields": ["1900 / 1901"]},
                    citations=[{"page_id": key, "evidence": "Проверка"} for key in ["1", "2", "3"]],
                    parentage_page_id=None,
                    child="Анна", father="Иван", mother=None,
                )
            return SimpleNamespace(
                final_output_as=lambda *args, **kwargs: output,
                context_wrapper=SimpleNamespace(usage=SimpleNamespace(input_tokens=0, output_tokens=0)),
            )

        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "archive.jsonl"
            path.write_text("\n".join(record.model_dump_json() for record in pages), encoding="utf-8")
            with patch("ancestory.services.archive_research.Runner.run", side_effect=run), \
                    patch("ancestory.services.archive_research.screen", side_effect=safe_screen):
                settings = Settings(api_key="test-key", folder_id="test-folder")
                finding = await research_archive(settings, path, "Никольское 1900")
        self.assertEqual(["archive_researcher", "archive_verifier"], calls)
        self.assertEqual(["1", "2"], [source.id for source in finding.sources])

    def test_unknown_citation_not_displayed(self):
        verdict = Verdict(
            title="Вывод", summary="Сводка", caution=None,
            comparison={"status": "likely_same", "explanation": "Совпадение", "fields": []},
            citations=[{"page_id": "known", "evidence": "Фрагмент"}, {"page_id": "unknown", "evidence": "Домысел"}],
            parentage_page_id="unknown",
            child="Анна", father="Иван", mother=None,
        )
        finding = present_verdict(verdict, [page("known", "Текст источника")])
        self.assertEqual(["known"], [source.id for source in finding.sources])
        self.assertIsNone(finding.comparison)
        self.assertEqual([], finding.people)

    def test_direct_parentage_with_one_cited_page(self):
        annotation_path = Path(__file__).resolve().parents[1] / "scripts" / "amherst-pages.json"
        fixture = json.loads(annotation_path.read_text(encoding="utf-8"))["amherst-1912-n53"]
        record = page("amherst-1912-n53", fixture["text"])
        verdict = Verdict(
            title="Родители Этель", summary="В записи перечислены родители", caution=None, comparison=None,
            citations=[{"page_id": record.id, "evidence": "Names of parents"}],
            parentage_page_id=record.id, child="Ethel Eliza Merrill",
            father="William F. Merrill", mother="Lizzie W. Marston",
        )
        finding = present_verdict(verdict, [record])
        self.assertEqual(["William F. Merrill", "Lizzie W. Marston", "Ethel Eliza Merrill"],
                         [person.name for person in finding.people])
        extra_comparison = verdict.model_validate({
            **verdict.model_dump(),
            "comparison": {"status": "likely_same", "explanation": "Одна запись", "fields": []},
        })
        single = present_verdict(extra_comparison, [record])
        self.assertIsNone(single.comparison)
        self.assertEqual(finding.people, single.people)
        verdict.father = "Invented Name"
        self.assertNotIn("Invented Name", [p.name for p in present_verdict(verdict, [record]).people])


class WebTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app(public_search=False), base_url="http://localhost")

    def test_demo_cases(self):
        status = self.client.get("/api/status").json()
        self.assertEqual("demo", status["mode"])
        cases = [(FIRST_QUESTION, "likely_same", 3), (SECOND_QUESTION, "different", 0)]
        for question, match, family_size in cases:
            with self.subTest(match=match):
                response = self.client.post("/api/research", json={"question": question})
                self.assertEqual(200, response.status_code)
                finding = response.json()
                self.assertEqual(match, finding["comparison"]["status"])
                self.assertEqual(2, len(finding["sources"]))
                self.assertEqual(family_size, len(finding["people"]))
        no_match = self.client.post("/api/research", json={"question": "Где родилась Мария Власова?"})
        self.assertEqual([], no_match.json()["sources"])

    def test_rejects_external_origin_and_bad_request(self):
        origin = self.client.post("/api/research", json={"question": FIRST_QUESTION},
                                  headers={"Origin": "https://example.org"})
        self.assertEqual(403, origin.status_code)
        invalid = self.client.post("/api/research", content=json.dumps({"question": " "}),
                                   headers={"Content-Type": "application/json"})
        self.assertEqual(422, invalid.status_code)

    def test_expired_key_returns_actionable_error_without_provider_details(self):
        error = AuthenticationError(
            "Provider error detail",
            response=Response(401, request=Request("POST", "https://example.org")),
            body=None,
        )
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "archive.jsonl"
            path.write_text(page("1", "Текст источника").model_dump_json(), encoding="utf-8")
            client = TestClient(create_app(path, Settings(api_key="test-key", folder_id="test-folder"), public_search=False),
                                base_url="http://localhost")
            with patch("ancestory.web.research_archive", side_effect=error):
                result = client.post("/api/research", json={"question": FIRST_QUESTION})
        self.assertEqual(503, result.status_code)
        self.assertIn("срок действия", result.json()["error"])
        self.assertNotIn("Provider error detail", result.text)
