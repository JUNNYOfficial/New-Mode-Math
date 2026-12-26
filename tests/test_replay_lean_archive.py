import unittest

from src.replay_lean_archive import axioms_from_log, inject


class ReplayTests(unittest.TestCase):
    def test_exact_match_required(self):
        source = "namespace Nat\nlemma foo : True := by trivial\nend Nat\n"
        row = {"id": "mathlib4-lean4-abc", "statement": "lemma foo : True",
               "proof": "by trivial", "theorem_name": "foo"}
        rewritten, matches = inject(source, [row], "Nat")
        self.assertEqual(list(matches), [row["id"]])
        self.assertIn("#print axioms _root_.Nat.foo", rewritten)
        row["proof"] = "by exact True.intro"
        self.assertEqual(inject(source, [row], "Nat"), (source, {}))

    def test_root_qualified_name(self):
        source = "namespace List\nlemma _root_.Foo.bar : True := by trivial\nend List\n"
        row = {"id": "mathlib4-lean4-abc", "statement": "lemma _root_.Foo.bar : True",
               "proof": "by trivial", "theorem_name": "_root_.Foo.bar"}
        rewritten, _ = inject(source, [row], "List")
        self.assertIn("#print axioms _root_.Foo.bar", rewritten)

    def test_axiom_log_requires_unique_markers(self):
        log = "REPLAY_START:id\n'foo' depends on axioms: [propext, Quot.sound]\nREPLAY_END:id"
        self.assertEqual(axioms_from_log(log, "id"), ["propext", "Quot.sound"])
        self.assertIsNone(axioms_from_log(log + "\nREPLAY_START:id", "id"))
        self.assertEqual(axioms_from_log(
            "REPLAY_START:id\n'foo' does not depend on any axioms\nREPLAY_END:id", "id"), [])


if __name__ == "__main__":
    unittest.main()
