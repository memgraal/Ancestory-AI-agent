import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mcp import Client
from starlette.testclient import TestClient

from ancestory.archive import Archive, ArchivePage
from ancestory.config import Settings
from ancestory.observability import (
    BudgetExceeded, EventLog, SessionMonitor, estimate_cost, redact,
)


def usage(input_tokens, output_tokens, cached=0):
    return SimpleNamespace(
        input_tokens=input_tokens, output_tokens=output_tokens,
        input_tokens_details=SimpleNamespace(cached_tokens=cached),
    )


async def safe_screen(texts, **_kwargs):
    from ancestory.security.guard import GuardVerdict
    return GuardVerdict(verdict="safe", reason="", flagged=[])


class CostTest(unittest.TestCase):
    def test_cost_with_cache(self):
        self.assertAlmostEqual(0.45, estimate_cost("gpt://folder/qwen3.6-35b-a3b/latest", 3000, 2000, 500))

    def test_unknown_model_cost_none(self):
        self.assertIsNone(estimate_cost("gpt://folder/unknown-model", 10, 0, 10))

    def test_budget_exceeded_raises(self):
        monitor = SessionMonitor(budget_rub=0.4)
        monitor.record("verifier", "gpt://f/qwen3.6-35b-a3b", usage(3000, 500, cached=2000))
        with self.assertRaises(BudgetExceeded):
            monitor.check_budget()

    def test_unknown_cost_blocks_next_call(self):
        monitor = SessionMonitor(budget_rub=100)
        monitor.record("verifier", "gpt://f/unknown-model", usage(10, 10))
        self.assertEqual(1, monitor.unknown_cost_calls)
        with self.assertRaises(BudgetExceeded):
            monitor.check_budget()


class LogTest(unittest.TestCase):
    def test_redact_api_key(self):
        with patch.dict(os.environ, {"YANDEX_API_KEY": "AQVN-secret-value"}):
            self.assertNotIn("AQVN-secret-value", redact("key AQVN-secret-value"))
            self.assertEqual("Authorization: Api-Key ***", redact("Authorization: Api-Key abc.def"))
            with tempfile.TemporaryDirectory() as work:
                path = Path(work) / "log.jsonl"
                EventLog(path).write("error", detail="failed with AQVN-secret-value")
                text = path.read_text(encoding="utf-8")
        self.assertNotIn("AQVN-secret-value", text)
        self.assertEqual("error", json.loads(text)["event"])


def write_archive(work: str) -> Path:
    path = Path(work) / "archive.jsonl"
    record = ArchivePage(id="1", document="d", title="Книга", locator="Лист 1", text="Анна Петрова 1900")
    path.write_text(record.model_dump_json(), encoding="utf-8")
    return path


class OutageTest(unittest.IsolatedAsyncioTestCase):
    async def test_simulated_outage_is_tool_error(self):
        from ancestory.mcp.archive import configured_search, create_server

        with tempfile.TemporaryDirectory() as work:
            server = create_server(configured_search(write_archive(work), False))
            with patch.dict(os.environ, {"ANCESTORY_SIMULATE_ARCHIVE_OUTAGE": "1"}):
                async with Client(server) as client:
                    result = await client.call_tool("search_archive", {"query": "Петрова"})
        self.assertTrue(result.is_error)


class ResearchUsageTest(unittest.IsolatedAsyncioTestCase):
    async def test_research_reports_usage_and_logs_calls(self):
        from ancestory.observability import LoggingHooks
        from ancestory.services.archive_research import Candidates, Verdict, research_archive

        async def run(agent, inputs, **kwargs):
            hooks = kwargs["hooks"]
            self.assertIsInstance(hooks, LoggingHooks)
            await hooks.on_llm_end(None, agent, SimpleNamespace(usage=usage(1000, 100)))
            if agent.name == "archive_researcher":
                await agent.mcp_servers[0].call_tool("search_archive", {"query": "Петрова 1900"})
                output = Candidates(page_ids=["1"]).model_dump_json()
            else:
                output = Verdict(title="Вывод", summary="Сводка", caution=None, comparison=None,
                                 citations=[{"page_id": "1", "evidence": "Запись"}], parentage_page_id=None,
                                 child=None, father=None, mother=None)
            return SimpleNamespace(final_output_as=lambda *a, **k: output,
                                   context_wrapper=SimpleNamespace(usage=usage(1000, 100)))

        with tempfile.TemporaryDirectory() as work:
            log = EventLog(Path(work) / "log.jsonl")
            monitor = SessionMonitor(budget_rub=10)
            settings = Settings(api_key="test-key", folder_id="test-folder", model_path="qwen3.6-35b-a3b",
                                fast_model_path="qwen3.6-35b-a3b")
            with patch("ancestory.services.archive_research.Runner.run", side_effect=run), \
                    patch("ancestory.services.archive_research.screen", side_effect=safe_screen):
                finding = await research_archive(settings, write_archive(work), "Петрова 1900",
                                                 monitor=monitor, log=log)
            events = [json.loads(line)["event"] for line in log.path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(2000, finding.usage.input_tokens)
        self.assertAlmostEqual(0.46, finding.usage.cost_rub)
        self.assertEqual(2, events.count("llm_call"))
        self.assertIn("research_done", events)


class BudgetWebTest(unittest.TestCase):
    def test_web_returns_budget_message(self):
        from ancestory.web import create_app

        with tempfile.TemporaryDirectory() as work:
            app = create_app(write_archive(work), Settings(api_key="test-key", folder_id="test-folder"), public_search=False)
            client = TestClient(app, base_url="http://localhost")
            with patch("ancestory.web.research_archive", side_effect=BudgetExceeded("limit")):
                result = client.post("/api/research", json={"question": "Кто родители Анны Петровой?"})
        self.assertEqual(503, result.status_code)
        self.assertIn("Исчерпан бюджет", result.json()["error"])


if __name__ == "__main__":
    unittest.main()
