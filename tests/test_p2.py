import unittest
from src.adapters.coqfacts import CoqFactsPropsProofsAdapter
from src.provenance import source_group
from src.complexity import quantiles
from scripts.verify_lean_p2 import candidate,classify

class P2Test(unittest.TestCase):
    def test_coq_admitted_not_proof(self):
        a=CoqFactsPropsProofsAdapter({"name":"coq-test","provers":["coq"]})
        for terminator in ("Admitted","Abort","Qed","Defined"):
            r=a._map({"proposition":"Theorem x : True.","proof":f"Proof. exact I. {terminator}.","symbolic_name":"a"},{"a":"MIT"})
            self.assertEqual(r["source"]["proof_terminator"],terminator)
            self.assertEqual(r["proof"],None if terminator in ("Admitted","Abort") else "exact I.")

    def test_source_groups(self):
        self.assertEqual(source_group({"dataset":"afp","source":{"file":"data/raw/afp/thys/AutoCorres2/Test.thy"}}),("afp","AutoCorres2","2026-12-12"))
        self.assertEqual(source_group({"dataset":"lean-github","source":{"repo":"a","commit":"b"}}),("lean-github","a","b"))
        self.assertEqual(source_group({"dataset":"leandojo","source":{"file":"_target/deps/lean/library/init/core.lean"}})[1],"lean-dependency")

    def test_proof_filter_and_axioms(self):
        row={"dataset":"mathlib4","statement":"theorem t : True","proof":"by exact True.intro"}
        self.assertEqual(candidate(row),(": True","by exact True.intro"))
        for bad in ("by sorry","by native_decide","by run_tac foo","by exact sorryAx","by exact p2_chk_1","by exact True.intro\n#eval 1"):
            self.assertIsNone(candidate(dict(row,proof=bad)))
        self.assertEqual(classify("t",["'t' depends on axioms: [propext, Quot.sound]"],[])[0],"verified_core")
        self.assertEqual(classify("t",["'t' depends on axioms: [sorryAx]"],[])[0],"core_check_failed")
        self.assertEqual(classify("t",["'t' does not depend on any axioms"],["error"])[0],"core_check_failed")

    def test_quantiles(self):
        self.assertEqual(quantiles({1:1,2:2,9:1}),{"p25":1,"p50":2,"p75":2,"p90":9,"p99":9})

if __name__=="__main__":unittest.main()
