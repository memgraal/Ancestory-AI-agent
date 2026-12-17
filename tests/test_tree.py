import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient

from ancestory.archive import ArchivePage
from ancestory.memory import MemoryStore
from ancestory.services.archive_research import Verdict, present_verdict

RECORD = ArchivePage(id="rec", document="d", title="Marriages 1911", locator="1912, n53",
                     text="Ethel Eliza Merrill, parents William F. Merrill and Lizzie W. Marston")


def link(parent, role):
    return {"child": "Ethel Eliza Merrill", "parent": parent, "role": role, "source_ids": ["rec"],
            "locator": "1912, n53", "url": None, "matches": ["Имя"], "conflicts": []}


class TreeTest(unittest.TestCase):
    def test_verdict_matches_passed_through(self):
        verdict = Verdict(
            title="Родители", summary="Сводка", caution=None, comparison=None,
            citations=[{"page_id": "rec", "evidence": "Names of parents"}], parentage_page_id="rec",
            child="Ethel Eliza Merrill", father="William F. Merrill", mother=None,
            matches=["Имя невесты совпадает с вопросом"], conflicts=["Возраст 26 vs 1884 г. р."],
        )
        finding = present_verdict(verdict, [RECORD])
        self.assertEqual(["Имя невесты совпадает с вопросом"], finding.link_evidence.matches)
        self.assertEqual(["Возраст 26 vs 1884 г. р."], finding.link_evidence.conflicts)

    def test_no_link_evidence_without_parentage(self):
        verdict = Verdict(title="Вывод", summary="Сводка", caution=None, comparison=None,
                          citations=[{"page_id": "rec", "evidence": "x"}], parentage_page_id=None,
                          child=None, father=None, mother=None, matches=["что-то"], conflicts=[])
        self.assertIsNone(present_verdict(verdict, [RECORD]).link_evidence)

    def test_tree_from_memory(self):
        from ancestory.web import create_app

        with tempfile.TemporaryDirectory() as work:
            store = MemoryStore(Path(work) / "memory.json")
            store.add_link(link("William F. Merrill", "Отец"))
            store.add_link(link("Lizzie W. Marston", "Мать"))
            tree = TestClient(create_app(memory=store), base_url="http://localhost").get("/api/tree").json()
        self.assertEqual(3, len(tree["nodes"]))
        self.assertEqual(2, len(tree["edges"]))
        child = next(node for node in tree["nodes"] if node["name"] == "Ethel Eliza Merrill")
        self.assertTrue(all(edge["child"] == child["id"] for edge in tree["edges"]))
        self.assertEqual({"Отец", "Мать"}, {edge["role"] for edge in tree["edges"]})
        self.assertEqual(["Имя"], tree["edges"][0]["matches"])


if __name__ == "__main__":
    unittest.main()
