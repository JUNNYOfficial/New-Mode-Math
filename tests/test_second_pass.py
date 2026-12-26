import unittest

from src.second_pass import classify
from src.second_pass_views import key


class SecondPassTests(unittest.TestCase):
    def test_structure_and_proof_are_independent(self):
        row = {"prover": "lean4", "statement": "theorem x (n : Nat) : n = n",
               "proof": "by rfl\n\ntheorem y : True := by trivial"}
        state, reasons, proof = classify(row)
        self.assertEqual(state, "complete_structure")
        self.assertEqual(reasons, [])
        self.assertEqual(proof, "suspected_boundary_contamination")

    def test_dangling_and_unbalanced(self):
        for statement in ("theorem x : True →", "theorem x : (True"):
            self.assertEqual(classify({"prover": "lean4", "statement": statement})[0],
                             "incomplete")

    def test_comments_do_not_trigger_boundary(self):
        row = {"prover": "lean4", "statement": "theorem x : True",
               "proof": 'by\n  -- theorem fake : True\n  trivial'}
        self.assertEqual(classify(row)[2], "present_unverified")

    def test_name_independent_overlap(self):
        a = {"prover": "lean4", "statement": "theorem foo : True"}
        b = {"prover": "lean4", "statement": "theorem bar : True"}
        self.assertEqual(key(a), key(b))

    def test_unknown_language_remains_reviewable(self):
        self.assertEqual(classify({"prover": "mizar", "statement": "for x holds P x"})[0],
                         "review")


if __name__ == "__main__":
    unittest.main()
