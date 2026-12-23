import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import benchmark, split
from src.adapters.lean import LeanAdapter, suspicious_proof
from src.processed import iter_lines


class BenchmarkTests(unittest.TestCase):
    def test_split_isolation_and_quarantine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            processed = root / "processed"
            processed.mkdir()
            rows = [
                {"id":"b1","dataset":"minif2f","prover":"lean3","statement":"theorem orig : True","source":{"file":"test.lean"}},
                {"id":"b2","dataset":"minif2f","prover":"lean3","statement":"theorem valid : False","source":{"file":"valid.lean"}},
                {"id":"b3","dataset":"proofnet","prover":"lean3","statement":"theorem p : 1 = 1 :="},
                {"id":"b4","dataset":"proofnet","prover":"lean3","statement":"theorem q : 2 = 2"},
                {"id":"duplicate","dataset":"mathlib4","prover":"lean4","statement":"theorem renamed : True","proof":"by trivial"},
                {"id":"bad","dataset":"mathlib4","prover":"lean4","statement":"theorem other : 3 = 3","proof":"rfl\ninstance : X := Y"},
                {"id":"ok","dataset":"mathlib4","prover":"lean4","statement":"theorem ok : 4 = 4","proof":"rfl"},
            ]
            for name in ("minif2f","proofnet","mathlib4"):
                (processed/f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows if r["dataset"]==name))
            dest=root/"splits"
            with patch.multiple(split,PROCESSED=processed,SPLITS=dest), patch.object(benchmark,"load_manifest",return_value={"b3":"valid"}):
                split.main()
            def ids(name):
                return {json.loads(l)["id"] for l in iter_lines(list(dest.glob(name+"*.jsonl.gz")))}
            self.assertEqual(ids("benchmark_test"),{"b1"})
            self.assertEqual(ids("benchmark_valid"),{"b2","b3"})
            self.assertEqual(ids("quarantine"),{"duplicate","b4","bad"})
            self.assertEqual(ids("train")|ids("valid")|ids("test"),{"ok"})
            self.assertEqual(json.loads((dest/"meta.json").read_text())["total"],len(rows))


class LeanBoundaryTests(unittest.TestCase):
    def test_commands_attributes_strings_and_imports(self):
        text='''import Init
namespace T
theorem a : True := by
  trivial
@[simp] lemma b : True := by trivial
def x := "-- sorry /-"
theorem c : "-- sorry" = "-- sorry" := rfl
section
theorem d : True := by
  sorry
end
'''
        records=list(LeanAdapter({"name":"sample","prover":"lean4"})._parse(text,Path("a.lean")))
        self.assertEqual([r["theorem_name"] for r in records],["a","b","c","d"])
        self.assertEqual(records[0]["proof"],"by\n  trivial")
        self.assertEqual(records[1]["proof"],"by trivial")
        self.assertEqual(records[2]["proof"],"rfl")
        self.assertIsNone(records[3]["proof"])
        self.assertEqual(records[0]["imports"],["Init"])
        self.assertEqual(records[0]["source"]["start_line"],3)

    def test_lean3_begin_end_and_nested_comment(self):
        text='''lemma a : true :=
begin
  /- comment /- theorem fake -/ -/
  trivial,
end
namespace A
lemma b : true := trivial
end A
'''
        rows=list(LeanAdapter({"name":"sample","prover":"lean3"})._parse(text,Path("a.lean")))
        self.assertEqual(len(rows),2)
        self.assertTrue(rows[0]["proof"].endswith("end"))
        self.assertEqual(rows[1]["proof"],"trivial")
        self.assertFalse(suspicious_proof('exact "lemma fake"'))
        self.assertTrue(suspicious_proof("rfl\n@[simp] lemma other : True := by trivial"))
