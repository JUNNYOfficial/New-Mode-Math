import json
from pathlib import Path
import tempfile
import unittest
from src.native_lean_rollout import plan, select, validate, git_blob, sha, rows_jsonl, write

class RolloutTest(unittest.TestCase):
    def test_plan_coverage_and_order(self):
        groups = {"Mathlib/A/B.lean":[1], "Mathlib/A/C.lean":[1,2], "Mathlib/Z/X.lean":[1]}
        pilot={"modules":[{"file":"Mathlib/A/B.lean"}]}
        self.assertEqual(plan(groups,pilot), [["Mathlib/A/B.lean","Mathlib/A/C.lean","Mathlib/Z/X.lean"]])
        self.assertEqual(select([1,2,3],2,6),[2])
        with self.assertRaises(ValueError):
            select([1],1,1)

    def test_recompute_binding_and_reject_tampering(self):
        raw=b"lemma a : True := True.intro"
        file="Mathlib/A/B.lean"
        r={"id":"one","statement":"lemma a : True","proof":"True.intro","source":{"file":"data/raw/mathlib4/"+file,"start_line":1},"theorem_name":"a"}
        e={"event_kind":"term","full_name":"a","start_byte":18,"end_byte":len(raw),"command_spans":[[0,len(raw)]],"proof_constants":["True.intro"],"type_constants":["True"]}
        from src.native_lean_binding import bind
        bindings,_=bind(raw,[r],[e])
        self.assertEqual(len(bindings),1)
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/"source.lean").write_bytes(raw)
            rows_jsonl(d/"events.jsonl",[e])
            rows_jsonl(d/"bindings.jsonl",bindings)
            receipt={"policy":"test","file":file,"candidate_rows":1,"source_sha256":sha(raw),"git_blob_sha":git_blob(raw),"status":"completed","sha256":{n:sha((d/n).read_bytes()) for n in ("events.jsonl","bindings.jsonl")}}
            write(d/"receipt.json",receipt)
            self.assertEqual(validate(d,file,[r],{"policy":"test"})[1],bindings)
            (d/"bindings.jsonl").write_text("[]")
            with self.assertRaises(ValueError):
                validate(d,file,[r],{"policy":"test"})

if __name__=="__main__": unittest.main()
