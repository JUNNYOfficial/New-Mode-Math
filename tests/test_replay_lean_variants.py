import unittest

from src.replay_lean_variants import diagnose, inject_variants


class VariantTests(unittest.TestCase):
    def test_boundary_prefix_requires_command_boundary(self):
        row = {"theorem_name": "foo", "statement": "lemma foo : True",
               "proof": "by trivial\n\nend Nat"}
        index = {"foo": [("lemma foo : True", "by trivial")]}
        self.assertEqual(diagnose(row, index), ("boundary_prefix_repair", "by trivial"))
        row["proof"] = "by trivial extra"
        self.assertEqual(diagnose(row, index), ("different_proof", None))

    def test_whitespace_equivalence_stays_unverified(self):
        row = {"theorem_name": "foo", "statement": "lemma foo : True",
               "proof": "by trivial"}
        index = {"foo": [("lemma foo :\n  True", "by trivial")]}
        self.assertEqual(diagnose(row, index), ("normalized_statement_only", None))

    def test_lean_punctuation_in_name(self):
        source = "namespace List\nlemma head!_nil : True := by trivial\nend List\n"
        row = {"id": "mathlib4-lean4-abc", "theorem_name": "head!_nil",
               "statement": "lemma head!_nil : True", "proof": "by trivial"}
        rewritten, accepted = inject_variants(source, [row], "List")
        self.assertIn("#print axioms _root_.List.head!_nil", rewritten)
        self.assertIn(row["id"], accepted)


if __name__ == "__main__":
    unittest.main()
