import subprocess
import unittest
from unittest.mock import patch
from src.lean_independent_replay import replay

ROW = {"id": "a", "statement": "theorem t : True", "proof": "by trivial"}


class ReplayTest(unittest.TestCase):
    def test_success_is_not_axiom_audit(self):
        with patch("src.lean_independent_replay.subprocess.run",
                   return_value=subprocess.CompletedProcess([], 0, "", "")):
            r = replay(ROW, ".")
        self.assertEqual(r["status"], "elaborated")
        self.assertFalse(r["axioms_audited"])

    def test_timeout(self):
        with patch("src.lean_independent_replay.subprocess.run",
                   side_effect=subprocess.TimeoutExpired("lean", 1)):
            self.assertEqual(replay(ROW, ".", 1)["status"], "timeout")

    def test_placeholder_skipped(self):
        self.assertEqual(replay({**ROW, "proof": "by sorry"}, ".")["status"],
                         "skipped_structural")

    def test_failed(self):
        with patch("src.lean_independent_replay.subprocess.run",
                   return_value=subprocess.CompletedProcess([], 1, "", "unknown identifier")):
            self.assertEqual(replay(ROW, ".")["status"], "elaboration_failed")
