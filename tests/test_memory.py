import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from starlette.testclient import TestClient

from ancestory.archive import ArchivePage
from ancestory.config import Settings
from ancestory.memory import MemoryCorrupted, MemoryStore, SavedLink


def link(**changes):
    data = {"child": "Ethel Eliza Merrill", "parent": "William F. Merrill", "role": "Отец",
            "source_ids": ["amherst-1912-n53"], "locator": "Annual report 1912, n53", "url": None,
            "matches": ["Имя невесты"], "conflicts": []}
    return {**data, **changes}


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.path = Path(self.work.name) / "runtime" / "memory.json"

    def tearDown(self):
        self.work.cleanup()

    def test_persists_across_instances(self):
        fact = MemoryStore(self.path).add_fact("Бабушка по матери — из Амхерста")
        MemoryStore(self.path).add_link(link())
        reopened = MemoryStore(self.path)
        self.assertEqual([fact.id], [item.id for item in reopened.facts()])
        self.assertEqual(1, len(reopened.links()))

    def test_update_delete(self):
        store = MemoryStore(self.path)
        fact = store.add_fact("Фамилия Merrill")
        updated = store.update_fact(fact.id, "Фамилия Merrill, город Amherst")
        self.assertEqual("Фамилия Merrill, город Amherst", MemoryStore(self.path).facts()[0].text)
        self.assertGreaterEqual(updated.updated_at, fact.created_at)
        store.delete_fact(fact.id)
        self.assertEqual([], MemoryStore(self.path).facts())
        with self.assertRaises(KeyError):
            store.delete_fact(fact.id)

    def test_link_dedup(self):
        store = MemoryStore(self.path)
        first = store.add_link(link())
        second = store.add_link(link(child="ethel  eliza merrill", source_ids=["other"]))
        self.assertEqual(first.id, second.id)
        self.assertEqual(["amherst-1912-n53", "other"], store.links()[0].source_ids)

    def test_corrupted_file_raises(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{broken", encoding="utf-8")
        with self.assertRaises(MemoryCorrupted):
            MemoryStore(self.path).facts()
        self.assertEqual("{broken", self.path.read_text(encoding="utf-8"))

    def test_context_marks_user_confirmed(self):
        store = MemoryStore(self.path)
        store.add_fact("Прадед — William F. Merrill")
        store.add_link(link())
        context = store.context_for_agents()
        self.assertEqual(["Прадед — William F. Merrill"], context["facts"])
        self.assertEqual("William F. Merrill — Отец — Ethel Eliza Merrill", context["links"][0])

    def test_saved_link_validates_role(self):
        with self.assertRaises(ValueError):
            SavedLink.model_validate({**link(role="Дядя"), "id": "x", "confirmed_at": "2026-01-01T00:00:00Z"})


class ApiTest(unittest.TestCase):
    def setUp(self):
        from ancestory.web import create_app

        self.work = tempfile.TemporaryDirectory()
        self.store = MemoryStore(Path(self.work.name) / "memory.json")
        self.client = TestClient(create_app(memory=self.store), base_url="http://localhost")

    def tearDown(self):
        self.work.cleanup()

    def test_fact_crud(self):
        created = self.client.post("/api/memory/facts", json={"text": "Ветка по матери: Merrill"}).json()
        self.assertEqual(["Ветка по матери: Merrill"], [f["text"] for f in self.client.get("/api/memory").json()["facts"]])
        self.assertEqual(200, self.client.put(f"/api/memory/facts/{created['id']}", json={"text": "Merrill, Amherst"}).status_code)
        self.assertEqual("Merrill, Amherst", self.store.facts()[0].text)
        self.assertEqual(204, self.client.delete(f"/api/memory/facts/{created['id']}").status_code)
        self.assertEqual([], self.store.facts())

    def test_unknown_id_404(self):
        self.assertEqual(404, self.client.delete("/api/memory/facts/missing").status_code)
        self.assertEqual(404, self.client.put("/api/memory/facts/missing", json={"text": "x"}).status_code)
        self.assertEqual(404, self.client.delete("/api/memory/links/missing").status_code)

    def test_link_delete(self):
        saved = self.store.add_link(link())
        self.assertEqual(1, len(self.client.get("/api/memory").json()["links"]))
        self.assertEqual(204, self.client.delete(f"/api/memory/links/{saved.id}").status_code)
        self.assertEqual([], self.store.links())

    def test_rejects_external_origin_and_empty_text(self):
        response = self.client.post("/api/memory/facts", json={"text": "x"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(403, response.status_code)
        self.assertEqual(422, self.client.post("/api/memory/facts", json={"text": "  "}).status_code)


async def safe_screen(texts, **_kwargs):
    from ancestory.security.guard import GuardVerdict
    return GuardVerdict(verdict="safe", reason="", flagged=[])


class AgentContextTest(unittest.IsolatedAsyncioTestCase):
    async def test_memory_passed_to_agents(self):
        from ancestory.services.archive_research import Candidates, Verdict, research_archive

        inputs_seen = {}

        async def run(agent, inputs, **_kwargs):
            inputs_seen[agent.name] = json.loads(inputs)
            if agent.name == "archive_researcher":
                await agent.mcp_servers[0].call_tool("search_archive", {"query": "Merrill"})
                output = Candidates(page_ids=["1"]).model_dump_json()
            else:
                output = Verdict(title="Вывод", summary="Сводка", caution=None, comparison=None,
                                 citations=[{"page_id": "1", "evidence": "Запись"}], parentage_page_id=None,
                                 child=None, father=None, mother=None)
            return SimpleNamespace(final_output_as=lambda *a, **k: output, context_wrapper=SimpleNamespace(usage=None))

        memory = {"facts": ["Прабабушка — Ethel Merrill"], "links": []}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "archive.jsonl"
            path.write_text(ArchivePage(id="1", document="d", title="t", locator="l",
                                        text="Ethel Merrill 1911").model_dump_json(), encoding="utf-8")
            with patch("ancestory.services.archive_research.Runner.run", side_effect=run), \
                    patch("ancestory.services.archive_research.screen", side_effect=safe_screen):
                await research_archive(Settings(api_key="k", folder_id="f"), path, "Кто родители Ethel Merrill?",
                                       memory=memory)
        for name in ("archive_researcher", "archive_verifier"):
            self.assertEqual(memory, inputs_seen[name]["confirmed_by_user"])


if __name__ == "__main__":
    unittest.main()
