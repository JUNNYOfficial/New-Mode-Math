import unittest
from src.audit_native_axioms import validate


class AxiomTest(unittest.TestCase):
    expected = {"A.t": ("one", "Mathlib.A")}
    row = dict(full_name="A.t", module="Mathlib.A", axioms=["propext"])

    def test_imports_do_not_imply_replay(self):
        out, = validate([self.row], self.expected)
        self.assertFalse(out["standalone_script_replayed"])
        self.assertEqual(out["outside_standard"], [])

    def test_flag_placeholder(self):
        out, = validate([dict(self.row, axioms=["sorryAx"])], self.expected)
        self.assertEqual(out["outside_standard"], ["sorryAx"])

    def test_reject_bad_coverage_or_ownership(self):
        for rows in ([], [self.row, self.row], [dict(self.row, module="Mathlib.B")],
                     [dict(self.row, full_name="B.t")], [dict(self.row, axioms="")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                list(validate(rows, self.expected))
