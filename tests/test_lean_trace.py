import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src import benchmark, pipeline, schema, stages
from src.adapters.lean_trace import trace_fields
from src.adapters.leandojo import LeanDojoAdapter
from src.adapters.leanworkbook import LeanWorkbookAdapter
from src.adapters.lean import LeanAdapter


TRACE = [
    {"tactic": "  exact Nat.zero_le _", "state_before": "n : Nat\n⊢ 0 ≤ n",
     "state_after": "no goals", "annotated_tactic":
     ["exact <a>Nat.zero_le</a> _", [{"full_name": "Nat.zero_le",
                                      "def_path": "Mathlib/Nat.lean", "def_pos": [1, 2]}]]},
    {"tactic": "skip", "state_before": None, "state_after": "", "annotated_tactic": ["skip", []]},
]


class LeanTraceTest(unittest.TestCase):
    def test_projection_and_unknown(self):
        fields = trace_fields(TRACE)
        self.assertEqual(fields["tactics"], [step["tactic"] for step in TRACE])
        self.assertEqual(fields["proof_states"][0]["before"], TRACE[0]["state_before"])
        self.assertEqual(fields["proof_states"][1]["after"], "")
        self.assertEqual(fields["premises"], [{"step_index": 0, "premise": TRACE[0]["annotated_tactic"][1][0]}])
        self.assertEqual(fields["proof_steps"], TRACE)
        self.assertIsNone(trace_fields([{"tactic":"rfl"}])["premises"])
        self.assertEqual(trace_fields([{"tactic":"rfl","annotated_tactic":["rfl",[]]}])["premises"], [])

    def test_pipeline_explicit_split_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "test.json"
            out = Path(tmp) / "output.jsonl"
            raw.write_text(json.dumps([{"url":"https://github.com/leanprover-community/mathlib4",
                                        "commit":"abc","file_path":"Mathlib/Nat.lean",
                                        "full_name":"demo","traced_tactics":TRACE}]))
            entry = {"name":"leandojo","adapter":"leandojo","prover":"lean4"}
            stats = pipeline.clean(entry, raw, out, options={"on_error":"raise"})
            self.assertEqual(stats["output.records"],1)
            record = json.loads(out.read_text())
            self.assertEqual(record["proof_steps"], TRACE)
            self.assertIn("-v3-",record["id"])
            self.assertEqual(record["source"]["statement_kind"],"initial_goal")
            self.assertEqual(benchmark.route(record,(set(),set(),{})),("quarantine","external_benchmark_trace"))
            self.assertFalse(schema.validate_record(record))
            bad = {**record,"proof_states":[{"step_index":4,"before":"","after":None}]}
            self.assertTrue(schema.validate_record(bad))
            with self.assertRaises(ValueError):
                list(LeanDojoAdapter({**entry,"prover":"lean3"}).iter_records(raw))

    def test_no_trace_for_source_or_catalog(self):
        entry = {"name":"mathlib4","prover":"lean4"}
        row = next(LeanAdapter(entry)._parse("theorem demo : True := by trivial",Path("Mathlib/Test.lean")))
        self.assertNotIn("tactics",row)
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "corpus.jsonl"
            raw.write_text(json.dumps({"path":"Mathlib/Test.lean","premises":[{"kind":"theorem","full_name":"demo",
                             "code":"theorem demo : True"}]})+"\n")
            (Path(tmp)/"test.json").write_text("invalid")
            rows = list(LeanDojoAdapter(entry).iter_records(Path(tmp)))
            self.assertEqual(len(rows),1)
            self.assertNotIn("premises",rows[0])

    def test_trace_identity_prevents_loss(self):
        base = {"prover":"lean4","dataset":"d","statement":"s","proof":"p"}
        a = {**base, **trace_fields(TRACE)}
        b = {**base, **trace_fields([{**TRACE[0],"state_before":"changed"}, TRACE[1]])}
        rows = list(stages.normalize(iter([base,a,b,a]),{}))
        self.assertIn("-v2-",rows[0]["id"])
        self.assertEqual(len({r["id"] for r in rows}),3)
        self.assertEqual(len(list(stages.dedup(iter(rows),{}))),3)

    def test_workbook(self):
        adapter = LeanWorkbookAdapter({"name":"lean-workbook"})
        rec = adapter._map({"formal_statement":"theorem demo : True", "proof":["trivial"]},Path("x.json"))
        self.assertEqual(rec["tactics"], ["trivial"])
        self.assertNotIn("proof_states",rec)

    def test_lean_github_parquet_when_available(self):
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
            import pandas
        except ImportError:
            self.skipTest("optional pyarrow/pandas")
        from src.adapters.leangithub import LeanGithubAdapter
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lean-github.parquet"
            base = {"url":"https://example.org/lean","commit":"abc","file_path":"Demo.lean","full_name":"demo"}
            pq.write_table(pa.Table.from_pylist([
                {**base,"start":"[2, 1]","end":"[2, 5]","tactic":"exact h",
                 "state_before":"h : True\n⊢ True","state_after":""},
                {**base,"start":"[1, 1]","end":"[1, 5]","tactic":"intro h",
                 "state_before":"⊢ True → True","state_after":"h : True\n⊢ True"}
            ]),path)
            rec = next(LeanGithubAdapter({"name":"lean-github"}).iter_records(path))
            self.assertEqual(rec["tactics"],["intro h","exact h"])
            self.assertEqual(rec["proof_states"][1]["after"],"")
            self.assertEqual(rec["proof_steps"][0]["start"],"[1, 1]")
            self.assertIsNone(rec["premises"])
            legacy = next(LeanGithubAdapter({"name":"lean-github","include_traces":False}).iter_records(path))
            self.assertNotIn("tactics",legacy)

    def test_node_parquet_roundtrip_when_available(self):
        root = Path(__file__).resolve().parents[1]
        if not shutil.which("node") or not (root/"scripts/node_modules/hyparquet").exists():
            self.skipTest("optional Node Parquet dependencies")
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp)/"processed",Path(tmp)/"out"
            source.mkdir()
            row = {"id":"x","dataset":"d","prover":"lean4","statement":"⊢ True",**trace_fields(TRACE)}
            (source/"d.jsonl").write_text(json.dumps(row)+"\n"+json.dumps({"id":"y","dataset":"d","prover":"lean4","statement":"s"})+"\n")
            cmd = ["node",str(root/"scripts/export_parquet.mjs"),str(source),str(out),"--include-deps"]
            proc = subprocess.run(cmd,check=True,capture_output=True,text=True)
            self.assertIn("verified entire combined file 2",proc.stdout)
            info = json.loads((out/"dataset_info.json").read_text())
            self.assertEqual(info["total_num_rows"],2)
            self.assertIn("lean_trace_encoding",info)
            legacy_out = Path(tmp)/"legacy"
            before = (out/"all.parquet").read_bytes()
            legacy = subprocess.run(cmd[:3]+[str(legacy_out),"--include-deps","--legacy-schema"],capture_output=True,text=True)
            self.assertFalse(legacy_out.exists())
            blocked = subprocess.run(cmd,capture_output=True,text=True)
            self.assertNotEqual(blocked.returncode,0)
            self.assertEqual((out/"all.parquet").read_bytes(),before)
            self.assertNotEqual(legacy.returncode,0)
            self.assertIn("legacy schema would discard trace data",legacy.stderr)
            try:
                import pyarrow.parquet as pq
            except ImportError:
                return
            a,b = pq.read_table(out/"all.parquet").to_pylist()
            for key in stages.TRACE_FIELDS:
                self.assertEqual(json.loads(a[key]),row[key])
                self.assertIsNone(b[key])

    def test_pyarrow_roundtrip_when_available(self):
        try:
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest("optional pyarrow")
        from src.export_hf import export
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp)/"processed",Path(tmp)/"out"
            source.mkdir()
            row = {"id":"x","dataset":"d","prover":"lean4","statement":"s",**trace_fields(TRACE)}
            (source/"d.jsonl").write_text(json.dumps(row)+"\n"+json.dumps({"id":"y","dataset":"d","prover":"lean4","statement":"s"})+"\n")
            export(source,out)
            a,b = pq.read_table(out/"all.parquet").to_pylist()
            for key in stages.TRACE_FIELDS:
                self.assertEqual(json.loads(a[key]),row[key])
                self.assertIsNone(b[key])


if __name__ == "__main__":
    unittest.main()
