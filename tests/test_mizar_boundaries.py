from pathlib import Path
import unittest

from src.adapters.mizar import MizarAdapter


class TestMizarBoundaries(unittest.TestCase):
    def parse(self, source):
        return list(MizarAdapter({"name": "mizar-mml"})._parse(source, Path("a.miz")))

    def test_ignore_comment_and_stop_at_semicolon(self):
        rows = self.parse(""":: theorem Fake: P proof end;
theorem Th1: P;
definition
  let x be set;
  proof thus thesis; end;
end;
theorem Th2: Q by A1;
""")
        self.assertEqual([r["theorem_name"] for r in rows], ["Th1", "Th2"])
        self.assertIsNone(rows[0]["proof"])
        self.assertEqual(rows[0]["statement"], "P")
        self.assertEqual(rows[1]["proof"], "by A1")

    def test_nested_case_and_unclosed_proof(self):
        rows = self.parse("""theorem :: Th3
  Q
proof
  per cases;
  suppose A; thus thesis; end;
  suppose B; thus thesis; end;
end;
theorem Th4: R proof
  thus thesis;
theorem Th5: S from S1(A);
""")
        self.assertEqual(len(rows), 3)
        self.assertIn("suppose B", rows[0]["proof"])
        self.assertIsNone(rows[1]["proof"])
        self.assertEqual(rows[2]["proof"], "from S1(A)")
        self.assertEqual(rows[0]["source"]["extraction"], "mizar_lexical_v2")

    def test_end_in_comment(self):
        rows = self.parse("""theorem P proof
:: end; theorem fake
  thus thesis;
end;
""")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["proof"], "thus thesis;")


if __name__ == "__main__":
    unittest.main()
