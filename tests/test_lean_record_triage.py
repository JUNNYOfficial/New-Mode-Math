import unittest
from src.lean_record_triage import classify


class TriageTest(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(classify("", "by trivial"), "missing_statement")
        self.assertEqual(classify("theorem x : True", None), "missing_proof")
        self.assertEqual(classify("theorem x : True", 1), "invalid_proof_type")

    def test_placeholders(self):
        self.assertEqual(classify("s", "by sorry"), "explicit_placeholder")
        self.assertEqual(classify("s", "by admit"), "explicit_placeholder")
        self.assertEqual(classify("s", 'by -- sorry\n  trivial'), "needs_native_verification")
        self.assertEqual(classify("s", 'by exact "sorry"'), "needs_native_verification")

    def test_partial(self):
        self.assertEqual(classify("s", "by"), "suspected_truncation")
        self.assertEqual(classify("s", "by trivial"), "needs_native_verification")
