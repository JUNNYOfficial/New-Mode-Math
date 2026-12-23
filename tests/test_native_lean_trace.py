import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from src import benchmark, schema
from src.native_lean_trace import EXTRACTOR, PIN, project_events, sha


class NativeLeanTraceTests(unittest.TestCase):
    def test_projection_preserves_wrappers_bytes_and_unknown(self):
        source = "by\n  exact Nat.zero_le _".encode()
        event = {
            "full_name":"demo", "elaborated_type":"∀ n : Nat, 0 ≤ n",
            "start_byte":5, "end_byte":len(source), "depth":3,
            "syntax_kind":"Lean.Parser.Tactic.exact",
            "observed_constants":[{"full_name":"Nat.zero_le","start_byte":11,"end_byte":22}],
            "state_before":"n : Nat\n⊢ 0 ≤ n","state_after":"no goals",
        }
        wrapper = {**event,"syntax_kind":"Lean.Parser.Term.byTactic","start_byte":0,"depth":0}
        row, = project_events([wrapper,event],source,{"file":"Demo.lean"})
        self.assertEqual(row["tactics"],["exact Nat.zero_le _"])
        self.assertEqual(len(row["proof_steps"]),2)
        self.assertEqual(row["premises"][0]["premise"]["full_name"],"Nat.zero_le")
        self.assertIsNone(row["proof"])
        self.assertFalse(schema.validate_record(row))
        self.assertEqual(benchmark.route(row,(set(),set(),{})),("quarantine","native_trace_pilot"))
        with self.assertRaises(ValueError):
            list(project_events([{**event,"end_byte":1000}],source,{}))

    def test_pilot_parquet_roundtrip_if_installed(self):
        try:
            import pyarrow
        except ImportError:
            self.skipTest("optional pyarrow")
        from src.native_lean_parquet import export_pilot
        source = b"exact True.intro"
        events = [{"full_name":"demo","elaborated_type":"True","start_byte":0,
                   "end_byte":len(source),"depth":0,"syntax_kind":"Lean.Parser.Tactic.exact",
                   "observed_constants":[{"full_name":"True.intro","start_byte":6,"end_byte":len(source)}],
                   "state_before":"⊢ True","state_after":"no goals"}]
        rows = list(project_events(events,source,{"commit":PIN}))
        with tempfile.TemporaryDirectory() as tmp:
            pilot,out = Path(tmp)/"pilot",Path(tmp)/"out"
            pilot.mkdir()
            for name,items in (("events.jsonl",events),("records.jsonl",rows)):
                (pilot/name).write_text("\n".join(json.dumps(x) for x in items)+"\n")
            (pilot/"LICENSE").write_text("test notice")
            receipt = {"commit":PIN,"status":"native_file_elaboration_succeeded","theorems":1,
                       "events_sha256":sha((pilot/"events.jsonl").read_bytes()),
                       "records_sha256":sha((pilot/"records.jsonl").read_bytes()),"license_notices":["LICENSE"]}
            (pilot/"receipt.json").write_text(json.dumps(receipt))
            export_pilot(pilot,out)
            self.assertTrue(json.loads((out/"parquet-receipt.json").read_text())["readback_verified"])
            self.assertFalse((out/"all.parquet").exists())
            (pilot/"records.jsonl").write_text("tampered")
            with self.assertRaises(ValueError):
                export_pilot(pilot,Path(tmp)/"second")

    def test_actual_core_elaboration_if_installed(self):
        if not shutil.which("lean"):
            self.skipTest("optional Lean 4.12 toolchain")
        tool = ["lean","+leanprover/lean4:v4.12.0"]
        # Never attempt implicit toolchain installation in unit tests.
        if not shutil.which("elan"):
            self.skipTest("elan not installed")
        installed = subprocess.run(["elan","toolchain","list"],capture_output=True,text=True)
        if "leanprover/lean4:v4.12.0" not in installed.stdout:
            self.skipTest("Lean 4.12 not installed")
        source = EXTRACTOR.with_name("Smoke.lean")
        with tempfile.TemporaryDirectory() as tmp:
            events = Path(tmp)/"events.jsonl"
            subprocess.run(tool+["--run",str(EXTRACTOR),str(source),"Smoke",str(events)],check=True)
            rows = list(project_events(map(json.loads,events.read_text().splitlines()),source.read_bytes(),{}))
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[1]["tactics"],["intro h","exact h"])
            self.assertTrue(any(ref["premise"]["full_name"]=="Nat.add_comm" for ref in rows[0]["premises"]))
            # Any elaboration error must fail, not create a native receipt.
            bad = Path(tmp)/"Bad.lean"
            bad.write_text("theorem invalid : False := by exact True.intro\n")
            result = subprocess.run(tool+["--run",str(EXTRACTOR),str(bad),"Bad",str(Path(tmp)/"bad.jsonl")],capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertFalse((Path(tmp)/"bad.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
