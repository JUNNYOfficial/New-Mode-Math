import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from src import native_lean_batch as batch
from src import native_lean_trace as native


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.project=self.root/"project";self.project.mkdir()
        self.source=b"exact True.intro"
        self.file_sha=native.sha(self.source)
        self.env={"lean_version":"Lean (version 4.37.0, test)", "lake_manifest_sha256":"0"*64,
                  "extractor_sha256":"1"*64, "projection_sha256":"2"*64}
        self.entries=[batch.entry(f"Mathlib/Test/{name}.lean",batch.git_blob(self.source)) for name in ("A","B","C")]
        self.manifest=self.root/"manifest.json"
        self.m={"policy":batch.POLICY,"repo":batch.REPO,"commit":batch.PIN,"toolchain":batch.TOOLCHAIN,
                "shard_size":2,"modules":self.entries}
        batch.write(self.manifest,self.m)
        self.calls=[]
        self.fail=set()
        self.empty=set()
        for target, side in (
            ("identity",lambda project:self.env),
            ("source_digest",lambda project, e:self.file_sha),
            ("git",lambda project,*args:b"fixture license")):
            p=patch.object(batch,target,side_effect=side);p.start();self.addCleanup(p.stop)
        p=patch.object(native,"run",side_effect=self.extract);p.start();self.addCleanup(p.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def extract(self,project,file,module,commit,out,*,allow_empty,timeout):
        self.calls.append(module)
        if module in self.fail:
            raise TimeoutError("simulated module timeout")
        events=[] if module in self.empty else [
            {"full_name":module+".demo","elaborated_type":"True","start_byte":0,"end_byte":len(self.source),
             "depth":0,"syntax_kind":"Lean.Parser.Tactic.exact","state_before":"⊢ True","state_after":"no goals",
             "observed_constants":[{"full_name":"True.intro","start_byte":6,"end_byte":len(self.source)}]}]
        prov={"repo":batch.REPO,"commit":commit,"file":file,"module":module,
              "file_sha256":self.file_sha,"lean_toolchain":batch.TOOLCHAIN,
              **{k:self.env[k] for k in ("lean_version","lake_manifest_sha256","extractor_sha256")}}
        rows=list(native.project_events(events,self.source,prov))
        out.mkdir()
        native.jsonl(out/"events.jsonl",events);native.jsonl(out/"records.jsonl",rows)
        (out/"LICENSE").write_bytes(b"fixture license")
        report={**prov,"status":"native_file_elaboration_succeeded","theorems":len(rows),
                "native_events":len(events),"projected_tactics":sum(len(r["tactics"]) for r in rows),
                "observed_constant_occurrences":sum(len(r["premises"] or []) for r in rows),
                "events_sha256":native.sha((out/"events.jsonl").read_bytes()),
                "records_sha256":native.sha((out/"records.jsonl").read_bytes()),"license_notices":["LICENSE"]}
        batch.write(out/"receipt.json",report)

    def run_(self,index,retry=False):
        with redirect_stdout(io.StringIO()):
            return batch.run_shard(self.project,self.manifest,index,self.root/f"shard{index}",retry_failed=retry)

    def merge_(self):
        with redirect_stdout(io.StringIO()):
            return batch.merge(self.manifest,[self.root/"shard0",self.root/"shard1"],self.root/"merged")

    def test_plan_from_pinned_git_tree(self):
        blob=self.entries[0]["git_blob_sha"]
        raw=b"".join(f"100644 blob {blob}\t{e['file']}\0".encode()
                     for e in reversed(self.entries))
        with patch.object(batch,"git",side_effect=[batch.PIN.encode()+b"\n",raw]):
            planned=batch.plan(self.project,"Mathlib",2)
        self.assertEqual(planned,self.m)
        self.assertEqual(batch.planned_shards(planned),2)
        self.assertEqual(batch.shard(planned,1),self.entries[2:])

    def test_resume_and_merge_with_empty_module(self):
        self.empty.add(self.entries[2]["module"])
        first=self.run_(0);self.assertEqual(first["executed"],2)
        before=(self.root/"shard0/summary.json").read_bytes()
        second=self.run_(0);self.assertEqual(second["resumed"],2)
        self.assertEqual(second["executed"],0)
        self.assertEqual(before,(self.root/"shard0/summary.json").read_bytes())
        one=self.run_(1);self.assertTrue(one["complete"]);self.assertEqual(one["theorems"],0)
        report=self.merge_();self.assertEqual(report["module_count"],3);self.assertEqual(report["theorems"],2)
        self.assertEqual(report["modules"][-1]["status"],"no_projected_tactics")

    def test_failure_resume_and_retry(self):
        self.fail.add(self.entries[0]["module"])
        r=self.run_(0);self.assertFalse(r["complete"]);self.assertEqual(r["executed"],2)
        self.assertEqual(r["theorems"],1)
        second=self.run_(0);self.assertFalse(second["complete"]);self.assertEqual(second["skipped_failed"],1)
        self.assertEqual(second["resumed"],1)
        self.fail.clear()
        third=self.run_(0,retry=True);self.assertTrue(third["complete"]);self.assertEqual(third["executed"],1)
        self.assertEqual(third["resumed"],1)

    def test_tamper_and_missing_shard_fail_closed(self):
        self.run_(0)
        with self.assertRaises(ValueError):
            self.merge_()
        root=self.root/"shard0/modules"/self.entries[0]["module"]/"records.jsonl"
        root.write_text("altered")
        r=self.run_(0,retry=True);self.assertFalse(r["complete"]);self.assertEqual(r["executed"],0)
        self.assertEqual(root.read_text(),"altered")
        self.run_(1)
        with self.assertRaises(ValueError):
            self.merge_()
        self.assertFalse((self.root/"merged").exists())

    def test_changed_plan_and_bad_path_rejected(self):
        self.run_(0)
        batch.write(self.manifest,{**self.m,"shard_size":3})
        with self.assertRaises(ValueError):
            self.run_(0)
        with self.assertRaises(ValueError):
            batch.entry("Mathlib/../etc.lean","0"*40)
        with self.assertRaises(ValueError):
            batch.validate_manifest({**self.m,"modules":self.entries[::-1]})

    def test_merge_rejects_changed_summary(self):
        self.run_(0);self.run_(1)
        path=self.root/"shard1/summary.json"
        report=json.loads(path.read_bytes());report["modules"][0]["theorems"]=100
        batch.write(path,report)
        with self.assertRaises(ValueError):
            self.merge_()
        self.assertFalse((self.root/"merged").exists())


if __name__=="__main__":
    unittest.main()
