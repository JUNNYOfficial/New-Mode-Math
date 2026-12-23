import unittest
from src import stages
from scripts.update_hf_card import insert_card, START, END
from scripts.audit_hol_source import replay_rows


class TransparencyTests(unittest.TestCase):
    def test_verbatim_identity(self):
        rows = [{"dataset": "d", "prover": "lean4", "statement": 'x = "a  b"', "proof": "by rfl"},
                {"dataset": "d", "prover": "lean4", "statement": 'x = "a b"', "proof": "by rfl"},
                {"dataset": "d", "prover": "lean4", "statement": 'x = "a b"', "proof": "by rfl", "statement_nl": "A variant"}]
        normalized = list(stages.normalize(iter(rows), {}))
        self.assertEqual(len({r["id"] for r in normalized}), 3)
        self.assertEqual(len(list(stages.dedup(iter(normalized + normalized), {}))), 3)
        with self.assertRaises(ValueError):
            list(stages.dedup(iter(rows), {}, {"dedup_mode": "statement"}))
        self.assertEqual(len(list(stages.dedup(iter(rows), {}, {"identity_policy": "legacy_v1"}))), 1)

    def test_card_idempotent_and_yaml_preserved(self):
        old = "---\nlicense: other\n---\n# Original\n"
        content = START + "\nlinks\n" + END
        result = insert_card(old, content)
        self.assertTrue(result.startswith("---\nlicense: other\n---\n"))
        self.assertIn("# Original", result)
        self.assertEqual(insert_card(result, content), result)
        with self.assertRaises(ValueError):
            insert_card(START, content)

    def test_hol_reason_partition(self):
        row = {"statement": "x = x", "proof": "REFL_TAC", "symbolic_name": "test", "type": "theorem"}
        cases = [row, row, dict(row, statement=""), dict(row, proof="")]
        actual, stats = replay_rows(cases, {"name": "hol4", "provers": ["hol4"]})
        self.assertEqual(sum(actual.values()), 1)
        self.assertEqual(stats["raw_nonblank_proof"], 3)
        self.assertEqual(stats["dedup_nonblank_proof"], 1)
        self.assertEqual(stats["empty_statement_nonblank_proof"], 1)
        self.assertEqual(stats["no_proof"], 1)
