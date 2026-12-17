import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ancestory.archive import ArchivePage
from ancestory.config import Settings
from ancestory.observability import EventLog, LoggingHooks, SessionMonitor


class RoutingTest(unittest.IsolatedAsyncioTestCase):
    async def test_cheap_model_for_guard_and_researcher(self):
        from ancestory.services.archive_research import Candidates, Verdict, research_archive

        settings = Settings(api_key="k", folder_id="f", model_path="yandexgpt/latest",
                            fast_model_path="yandexgpt-lite/latest")
        agent_models, guard_models = {}, []

        async def run(agent, inputs, **_kwargs):
            agent_models[agent.name] = agent.model.model
            if agent.name == "archive_researcher":
                await agent.mcp_servers[0].call_tool("search_archive", {"query": "Merrill"})
                output = Candidates(page_ids=["1"]).model_dump_json()
            else:
                output = Verdict(title="Вывод", summary="Сводка", caution=None, comparison=None,
                                 citations=[{"page_id": "1", "evidence": "x"}], parentage_page_id=None,
                                 child=None, father=None, mother=None)
            return SimpleNamespace(final_output_as=lambda *a, **k: output, context_wrapper=SimpleNamespace(usage=None))

        async def fake_screen(texts, *, model, **_kwargs):
            from ancestory.security.guard import GuardVerdict
            guard_models.append(model)
            return GuardVerdict(verdict="safe", reason="", flagged=[])

        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "archive.jsonl"
            path.write_text(ArchivePage(id="1", document="d", title="t", locator="l", text="Ethel Merrill").model_dump_json(),
                            encoding="utf-8")
            with patch("ancestory.services.archive_research.Runner.run", side_effect=run), \
                    patch("ancestory.services.archive_research.screen", side_effect=fake_screen):
                await research_archive(settings, path, "Кто родители Ethel Merrill?")
        self.assertEqual("gpt://f/yandexgpt-lite/latest", agent_models["archive_researcher"])
        self.assertEqual("gpt://f/yandexgpt/latest", agent_models["archive_verifier"])
        self.assertEqual({"gpt://f/yandexgpt-lite/latest"}, set(guard_models))

    async def test_cost_uses_each_agents_model(self):
        with tempfile.TemporaryDirectory() as work:
            hooks = LoggingHooks(SessionMonitor(budget_rub=10), EventLog(Path(work) / "log.jsonl"),
                                 "gpt://f/yandexgpt/latest", "r1")
            agent = SimpleNamespace(name="archive_researcher", model=SimpleNamespace(model="gpt://f/yandexgpt-lite/latest"))
            usage = SimpleNamespace(input_tokens=1000, output_tokens=0, input_tokens_details=None)
            await hooks.on_llm_end(None, agent, SimpleNamespace(usage=usage))
            line = json.loads((Path(work) / "log.jsonl").read_text(encoding="utf-8"))
        self.assertEqual("yandexgpt-lite", line["model"])
        self.assertAlmostEqual(0.2, hooks.cost_rub)


if __name__ == "__main__":
    unittest.main()


class TopHitTest(unittest.IsolatedAsyncioTestCase):
    async def test_top_search_hit_reaches_verifier(self):
        from ancestory.services.archive_research import Candidates, Verdict, research_archive

        settings = Settings(api_key="k", folder_id="f")
        verifier_input = {}

        async def run(agent, inputs, **_kwargs):
            if agent.name == "archive_researcher":
                await agent.mcp_servers[0].call_tool("search_archive", {"query": "Peach"})
                # The cheap model keeps only the second hit and forgets the best one.
                output = Candidates(page_ids=["marriage"]).model_dump_json()
            else:
                verifier_input["text"] = inputs
                output = Verdict(title="Вывод", summary="Сводка", caution=None, comparison=None,
                                 citations=[{"page_id": "marriage", "evidence": "x"}], parentage_page_id=None,
                                 child=None, father=None, mother=None)
            return SimpleNamespace(final_output_as=lambda *a, **k: output, context_wrapper=SimpleNamespace(usage=None))

        async def safe(texts, **_kwargs):
            from ancestory.security.guard import GuardVerdict
            return GuardVerdict(verdict="safe", reason="", flagged=[])

        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "archive.jsonl"
            path.write_text("\n".join(page.model_dump_json() for page in (
                ArchivePage(id="birth", document="d", title="t", locator="l", text="Feb. 24 James Cedrick Peach Peach"),
                ArchivePage(id="marriage", document="d", title="t", locator="l", text="James N. Peach married"),
            )), encoding="utf-8")
            with patch("ancestory.services.archive_research.Runner.run", side_effect=run), \
                    patch("ancestory.services.archive_research.screen", side_effect=safe):
                await research_archive(settings, path, "Кто дед James Cedrick Peach по матери?")
        self.assertIn('"id": "birth"', verifier_input["text"])


class ParseCandidatesTest(unittest.TestCase):
    def test_fenced_json_followed_by_prose(self):
        from ancestory.services.archive_research import parse_candidates
        output = '```\n{"page_ids":["amherst-1912-n53"]}\n```\nНайдены родители William F. Merrill и Lizzie W. Marston.'
        self.assertEqual(["amherst-1912-n53"], parse_candidates(output).page_ids)

    def test_json_inside_prose(self):
        from ancestory.services.archive_research import parse_candidates
        self.assertEqual(["a", "b"], parse_candidates('Ответ: {"page_ids": ["a", "b"]} — готово').page_ids)


class ResearcherLoopTest(unittest.IsolatedAsyncioTestCase):
    async def test_researcher_turn_limit_falls_back_to_search_hits(self):
        from agents.exceptions import MaxTurnsExceeded
        from ancestory.services.archive_research import Verdict, research_archive

        seen = {}

        async def run(agent, inputs, **_kwargs):
            if agent.name == "archive_researcher":
                await agent.mcp_servers[0].call_tool("search_archive", {"query": "Pushkin"})
                raise MaxTurnsExceeded("Max turns (5) exceeded")
            seen["verifier"] = inputs
            output = Verdict(title="Нет данных", summary="В архиве нет сведений.", caution=None, comparison=None,
                             citations=[], parentage_page_id=None, child=None, father=None, mother=None)
            return SimpleNamespace(final_output_as=lambda *a, **k: output, context_wrapper=SimpleNamespace(usage=None))

        async def safe(texts, **_kwargs):
            from ancestory.security.guard import GuardVerdict
            return GuardVerdict(verdict="safe", reason="", flagged=[])

        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "archive.jsonl"
            path.write_text(ArchivePage(id="p1", document="d", title="t", locator="l",
                                        text="Pushkin street repairs").model_dump_json(), encoding="utf-8")
            with patch("ancestory.services.archive_research.Runner.run", side_effect=run), \
                    patch("ancestory.services.archive_research.screen", side_effect=safe):
                finding = await research_archive(settings := Settings(api_key="k", folder_id="f"), path,
                                                 "Кто были родители Александра Пушкина?")
        self.assertIn('"id": "p1"', seen["verifier"])
        self.assertEqual([], finding.sources)
