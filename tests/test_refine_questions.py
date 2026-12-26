import unittest

from src.refine_questions import fingerprint, named_declaration


class RefineQuestionsTests(unittest.TestCase):
    def test_requires_named_declaration_and_outer_type(self):
        for text in ("x : Nat ⊢ x = x", "theorem x (n : Nat)",
                     "theorem x : True := by trivial", "theorem x : sorry"):
            with self.subTest(text=text):
                self.assertIsNone(named_declaration(text))
        self.assertIsNotNone(named_declaration("protected theorem x (n : Nat) : n = n"))

    def test_assignment_in_type_is_conservatively_excluded(self):
        self.assertIsNone(named_declaration("theorem x : let n := 2; n = 2"))

    def test_fingerprint_ignores_names_comments_and_spacing(self):
        def key(statement):
            return fingerprint({"prover": "lean4", "statement": statement})
        self.assertEqual(key("theorem foo (n : Nat) : n = n"),
                         key("lemma bar (n:Nat) : n=n /- note -/"))
        self.assertNotEqual(key('theorem a : "a b" = "a b"'),
                            key('theorem b : "ab" = "ab"'))

    def test_contextual_goal_can_block_named_theorem(self):
        goal = {"prover": "lean4", "statement": "n : Nat\n⊢ n = n"}
        theorem = {"prover": "lean4", "statement": "theorem t : n = n"}
        self.assertEqual(fingerprint(goal), fingerprint(theorem))


if __name__ == "__main__":
    unittest.main()
