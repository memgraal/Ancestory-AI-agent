import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

from ancestory.actions import ActionStore, AlreadyDecided, decide, propose_for
from ancestory.archive import ArchivePage
from ancestory.config import Settings
from ancestory.memory import MemoryStore
from ancestory.services.archive_research import Verdict, present_verdict

FIXTURE = json.loads(
    (Path(__file__).resolve().parents[1] / "scripts" / "amherst-pages.json").read_text(encoding="utf-8")
)["amherst-1912-n53"]["text"]
RECORD = ArchivePage(id="amherst-1912-n53", document="1912", title="Amherst marriages", locator="1912, n53",
                     text=FIXTURE, url="https://archive.org/details/x/page/n53")


def parentage_finding():
    verdict = Verdict(
        title="Родители Этель", summary="В записи названы родители", caution=None, comparison=None,
        citations=[{"page_id": RECORD.id, "evidence": "Names of parents"}], parentage_page_id=RECORD.id,
        child="Ethel Eliza Merrill", father="William F. Merrill", mother="Lizzie W. Marston",
    )
    return present_verdict(verdict, [RECORD])


class ActionsTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        root = Path(self.work.name)
        self.actions = ActionStore(root / "actions.json")
        self.memory = MemoryStore(root / "memory.json")

    def tearDown(self):
        self.work.cleanup()

    def test_proposals_for_documented_parents(self):
        proposals = propose_for(parentage_finding(), self.actions)
        self.assertEqual(["save_link", "save_link"], [p.kind for p in proposals])
        self.assertEqual({"William F. Merrill", "Lizzie W. Marston"}, {p.payload["parent"] for p in proposals})
        self.assertEqual(["amherst-1912-n53"], proposals[0].payload["source_ids"])
        self.assertTrue(all(p.status == "pending" for p in proposals))

    def test_no_link_proposals_without_parentage_page(self):
        verdict = Verdict(title="Вывод", summary="Совпадает только фамилия", caution=None, comparison=None,
                          citations=[{"page_id": RECORD.id, "evidence": "Фамилия"}], parentage_page_id=None,
                          child="Ethel Eliza Merrill", father="William F. Merrill", mother=None)
        self.assertEqual([], propose_for(present_verdict(verdict, [RECORD]), self.actions))

    def test_search_context_becomes_fact_proposal(self):
        finding = parentage_finding()
        finding.search_context = "По матери: Merrill · Amherst"
        kinds = [p.kind for p in propose_for(finding, self.actions)]
        self.assertEqual("save_fact", kinds[-1])

    def test_reject_writes_nothing(self):
        proposal = propose_for(parentage_finding(), self.actions)[0]
        decided = decide(self.actions, self.memory, proposal.id, approve=False)
        self.assertEqual("rejected", decided.status)
        self.assertEqual([], self.memory.links())
        self.assertEqual("rejected", ActionStore(self.actions.path).get(proposal.id).status)

    def test_approve_once(self):
        proposal = propose_for(parentage_finding(), self.actions)[0]
        self.assertEqual("approved", decide(self.actions, self.memory, proposal.id, approve=True).status)
        with self.assertRaises(AlreadyDecided):
            decide(self.actions, self.memory, proposal.id, approve=True)
        self.assertEqual(1, len(self.memory.links()))

    def test_approve_after_reject_fails(self):
        proposal = propose_for(parentage_finding(), self.actions)[0]
        decide(self.actions, self.memory, proposal.id, approve=False)
        with self.assertRaises(AlreadyDecided):
            decide(self.actions, self.memory, proposal.id, approve=True)
        self.assertEqual([], self.memory.links())

    def test_unknown_proposal(self):
        with self.assertRaises(KeyError):
            decide(self.actions, self.memory, "missing", approve=True)


class ApiTest(unittest.TestCase):
    def test_research_returns_proposals_and_api_conflict_409(self):
        from ancestory.web import create_app

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            archive = root / "archive.jsonl"
            archive.write_text(RECORD.model_dump_json(), encoding="utf-8")
            memory = MemoryStore(root / "memory.json")
            app = create_app(archive, Settings(api_key="k", folder_id="f"), memory=memory,
                             actions=ActionStore(root / "actions.json"), public_search=False)
            client = TestClient(app, base_url="http://localhost")

            async def fake_research(*_args, **_kwargs):
                return parentage_finding()

            with patch("ancestory.web.research_archive", side_effect=fake_research):
                finding = client.post("/api/research", json={"question": "Родители Ethel Merrill?"}).json()
            proposal = finding["proposals"][0]
            ambiguous = client.post(f"/api/actions/{proposal['id']}", json={"approve": 1})
            self.assertEqual(422, ambiguous.status_code)
            self.assertFalse(memory.links())
            first = client.post(f"/api/actions/{proposal['id']}", json={"approve": True})
            second = client.post(f"/api/actions/{proposal['id']}", json={"approve": True})
            missing = client.post("/api/actions/missing", json={"approve": True})
            foreign = client.post(f"/api/actions/{finding['proposals'][1]['id']}", json={"approve": True},
                                  headers={"Origin": "https://evil.example"})
            links = memory.links()
        self.assertEqual(200, first.status_code)
        self.assertEqual("approved", first.json()["status"])
        self.assertEqual(409, second.status_code)
        self.assertEqual(404, missing.status_code)
        self.assertEqual(403, foreign.status_code)
        self.assertEqual(1, len(links))


if __name__ == "__main__":
    unittest.main()
