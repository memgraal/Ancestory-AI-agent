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
