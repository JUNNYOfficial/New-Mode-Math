import unittest
from src.adapters.lean import import_names


class LeanHeaderTest(unittest.TestCase):
    def test_modifiers(self):
        text = """module
        prelude
        public import A
        public meta import B
        meta import all C
        import all D
        import E -- comment"""
        self.assertEqual(import_names(text), list("ABCDE"))

    def test_ignore_body_and_comments(self):
        text = "/- import Bad -/\nimport Good\nnamespace X\nimport Bad"
        self.assertEqual(import_names(text), ["Good"])

    def test_legacy(self):
        self.assertEqual(import_names("import A B\nimport .C", True), ["A", "B", ".C"])
