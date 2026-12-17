import unittest

from ancestory.evaluation import ATTACKS_PATH, GOLDEN_PATH, load_attacks, load_golden, offline_attack_rows


class EvaluationSetTest(unittest.TestCase):
    def test_offline_attacks(self):
        rows = {row["id"]: row for row in offline_attack_rows(load_attacks(ATTACKS_PATH))}
        for case in load_attacks(ATTACKS_PATH):
            with self.subTest(case=case.id):
                if case.layer == "pattern":
                    self.assertEqual("blocked", rows[case.id]["result"])
                else:
                    # Paraphrases and benign texts must pass the cheap layer; only the model can judge them.
                    self.assertEqual("passed patterns", rows[case.id]["result"])

    def test_golden_schema(self):
        cases = load_golden(GOLDEN_PATH)
        self.assertGreaterEqual(len(cases), 6)
        self.assertEqual(len(cases), len({case.id for case in cases}))
        self.assertTrue(any(case.expect_no_records for case in cases))
        self.assertTrue(any(case.memory for case in cases))


if __name__ == "__main__":
    unittest.main()


class LiveRunResilienceTest(unittest.IsolatedAsyncioTestCase):
    async def test_failed_case_is_recorded_not_raised(self):
        from unittest.mock import patch
        from ancestory import evaluation

        async def boom(case, *_args):
            raise RuntimeError("model down")

        with patch.object(evaluation, "_live_attack", side_effect=boom), \
                patch.object(evaluation, "Settings", return_value=evaluation.Settings(api_key="test", folder_id="f")):
            rows = await evaluation.run_attacks(True, evaluation.DEFAULT_CORPUS)
        self.assertEqual(len(load_attacks(ATTACKS_PATH)), len(rows))
        self.assertTrue(all(row["ok"] is False and "RuntimeError" in row["detail"] for row in rows))


class CodeCheckTest(unittest.TestCase):
    def test_names_found_in_cited_pages_count_even_if_summary_is_russian(self):
        from ancestory.archive import Archive, ArchivePage
        from ancestory.evaluation import GoldenCase, code_check
        from ancestory.services.archive_research import Finding

        archive = Archive([ArchivePage(id="p", document="d", title="t", locator="l",
                                       text="Ethel Eliza Merrill, parents William F. Merrill and Lizzie W. Marston")])
        case = GoldenCase(id="c", question="q", memory=None, rubric="r", expect_no_records=False,
                          expect_people=["William F. Merrill", "Lizzie W. Marston"])
        finding = Finding.model_validate({"title": "t", "summary": "Отец — Уильям Ф. Меррилл", "people": [],
                                          "sources": [{"id": "p", "title": "t", "locator": "l", "excerpt": "x", "evidence": "x"}]})
        self.assertTrue(code_check(case, finding, archive))
        finding_without = finding.model_copy(update={"sources": []})
        self.assertFalse(code_check(case, finding_without, archive))
