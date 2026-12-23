import tempfile
import unittest
from pathlib import Path
from src import curriculum as c
from src import corpus_quality as q
from src.metamath_graph import parse_database,analyze_proof
from src.metamath_steps import replay

DB="""$c wff |- ( ) -> $.
$v ph ps $.
wph $f wff ph $.
wps $f wff ps $.
${ h1 $e |- ph $.
   h2 $e |- ( ph -> ps ) $.
   mp $a |- ps $. $}
ax $a |- ph $.
imp $a |- ( ph -> ps ) $.
th $p |- ps $= wph wps wph ax wph wps imp mp $.
"""

class P3Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)/"test.mm";p.write_text(DB)
        self.nodes,self.labels=parse_database(p)
    def tearDown(self):self.tmp.cleanup()
    def test_graph_and_replay(self):
        p="wph wps wph ax wph wps imp mp"
        refs,peak,steps=analyze_proof(p,self.labels,self.nodes,self.labels["th"])
        self.assertEqual(steps,8);self.assertEqual(refs[self.labels["wph"]],3)
        trace=list(replay(p,self.nodes,self.labels,"|- ps"))
        self.assertEqual(trace[-1]["premise_steps"],[0,1,3,6])
        self.assertEqual(trace[-1]["expression"],"|- ps")
        with self.assertRaises(ValueError):list(replay(p,self.nodes,self.labels,"|- ph"))
    def test_invalid_graph(self):
        with self.assertRaises(ValueError):analyze_proof("mp",self.labels,self.nodes,self.labels["th"])
        with self.assertRaises(ValueError):analyze_proof("th",self.labels,self.nodes,self.labels["th"])
    def test_course_tiers(self):
        t={"lean4":{"chars":{"p25":10,"p75":100},"steps":{"p25":1,"p75":10}}}
        self.assertEqual(c.tier_for({"prover":"lean4","proof":"by rfl","num_steps":1},t),1)
        self.assertEqual(c.tier_for({"prover":"lean4","proof":"by rfl","num_steps":11},t),3)
    def test_alignment_scope(self):
        row={"id":"x","prover":"lean4","dataset":"mathlib4","statement":"theorem foo (a b : Nat) : a + b = b + a","theorem_name":"addition_comm","proof":"by rfl"}
        self.assertTrue(list(c.alignment_keys(row,q.FORMAL|q.DECLARED|q.TRACE)))
        self.assertEqual(list(c.alignment_keys(row,q.EVAL)),[])
        self.assertTrue(c.valid_pair("terminal_identifier_identity",("a","coq","coq",True),("b","lean4","mathlib4",True)))
        self.assertFalse(c.valid_pair("terminal_identifier_identity",("a","lean3","mathlib",True),("b","lean4","mathlib4",True)))

if __name__=="__main__":unittest.main()
