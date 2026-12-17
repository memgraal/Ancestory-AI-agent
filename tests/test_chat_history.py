import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ancestory.archive import ArchivePage
from ancestory.chat_history import HistoryTurn, public_history, refers_to_history
from ancestory.config import Settings
from ancestory.services.archive_research import Verdict, research_archive


async def safe_screen(texts, **_kwargs):
    from ancestory.security.guard import GuardVerdict
    return GuardVerdict(verdict="safe", reason="", flagged=[])


class ChatHistoryTest(unittest.IsolatedAsyncioTestCase):
    async def test_follow_up_context_reaches_both_agents_but_old_user_text_does_not(self):
        page = ArchivePage(
            id="birth-1", document="book", title="Birth register", locator="Page 5",
            text="John Example, son of Peter Example. Residence: Exampleton.",
        )

        async def run(agent, inputs, **_kwargs):
            payload = json.loads(inputs)
            self.assertEqual("А кто его отец?", payload["question"])
            self.assertIn("John Example", str(payload["history"]))
            self.assertNotIn("private note", inputs)
            if agent.name == "archive_researcher":
                output = '{"page_ids":[]}'
            else:
                self.assertEqual(["birth-1"], [record["id"] for record in payload["pages"]])
                output = Verdict(
                    title="Отец Джона", summary="Peter Example", caution=None, comparison=None,
                    citations=[{"page_id": page.id, "evidence": "Father listed"}],
                    parentage_page_id=page.id, child="John Example", father="Peter Example", mother=None,
                )
            return SimpleNamespace(
                final_output_as=lambda *args, **kwargs: output,
                context_wrapper=SimpleNamespace(usage=SimpleNamespace(input_tokens=0, output_tokens=0)),
            )

        with (tempfile.TemporaryDirectory() as work,
              patch("ancestory.services.archive_research.Runner.run", side_effect=run) as runner,
              patch("ancestory.services.archive_research.screen", side_effect=safe_screen)):
            archive = Path(work) / "archive.jsonl"
            archive.write_text(page.model_dump_json() + "\n", encoding="utf-8")
            result = await research_archive(
                Settings(api_key="test-key", folder_id="test-folder"), archive,
                "А кто его отец?", history=[HistoryTurn(
                    question="Find a historical record (private note)",
                    archive_summary="John Example appears in a birth register.",
                    source_ids=["birth-1"],
                ), *[HistoryTurn(question="Спасибо") for _ in range(12)]],
            )
        self.assertEqual(2, runner.await_count)
        self.assertEqual(["birth-1"], [source.id for source in result.sources])
        self.assertEqual("Peter Example", result.people[0].name)

    def test_keeps_latest_family_place_after_unrelated_replies_and_excludes_unsourced_summary(self):
        context = public_history([
            HistoryTurn(question="Я Алексей Соколов, мой отец Павел Соколов родился в селе Примерное."),
            HistoryTurn(question="дед из иван города"),
            HistoryTurn(question="Спасибо", archive_summary="Not from an archive"),
        ])
        self.assertEqual({"branch": None, "surnames": ("Соколов",), "place": "Ивангород"}, context["family"])
        self.assertEqual([], context["previous_archive_answers"])
        self.assertNotIn("Алексей", str(context))

    def test_switching_branches_clears_previous_sources(self):
        context = public_history([
            HistoryTurn(question="по маме", archive_summary="Earlier record", source_ids=["birth-1"]),
            HistoryTurn(question="по папе"),
        ])
        self.assertEqual([], context["previous_archive_answers"])
        self.assertTrue(refers_to_history("А в каком году?"))
        self.assertFalse(refers_to_history("Найди информацию про Ивана Иванова."))

    def test_selects_an_early_relevant_record_without_displacing_the_latest(self):
        context = public_history([
            HistoryTurn(question="Первая запись", archive_summary="Запись о Минцлове", source_ids=["first"]),
            *[HistoryTurn(question="Другие записи", archive_summary="Другое издание", source_ids=[f"page-{n}"])
              for n in range(12)],
        ], "Что сказано о Минцлове?")
        answers = context["previous_archive_answers"]
        self.assertEqual(["first", "page-9", "page-10", "page-11"], [a["source_ids"][0] for a in answers])
