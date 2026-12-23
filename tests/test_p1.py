import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import enrich, stages, verify


class QualityTests(unittest.TestCase):
    def test_layout(self):
        text = 'theorem foo :\n  "a  b" = "a  b"'
        row = next(stages.normalize(iter([{"statement": text}]), {}))
        self.assertEqual(row["statement"], text)

    def test_afp(self):
        for file, expected in [("thys/Graph_Theory/lib/Base.thy", "graph_theory"),
                               ("thys/Test/Linear_Algebra.thy", "linear_algebra"),
                               ("thys/Test/Graphics.thy", "other")]:
            row = {"dataset": "afp", "source": {"file": file}}
            self.assertEqual(enrich.classify_field(row), expected)

    def test_verify(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "Test.lean"
            path.write_text("example : False := by sorry")
            self.assertEqual(verify.verify(path)["status"], "placeholder")
            path.write_text("example : True := by trivial")
            with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("lean", 1)):
                self.assertEqual(verify.verify(path)["status"], "timeout")
