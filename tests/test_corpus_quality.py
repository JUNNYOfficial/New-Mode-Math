import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from src import corpus_quality as q

def row(id, statement, **kw):
    return dict(id=id, statement=statement, prover="lean4", dataset="mathlib4",
                proof="by rfl", license="Apache-2.0", source={"file":"a.lean"}, **kw)

class QualityTest(unittest.TestCase):
    def test_views(self):
        r = row("a", "theorem a : 1 = 1")
        mask,status,lic=q.attributes(r,{})
        self.assertTrue(q.included("clean",mask))
        self.assertFalse(q.included("verified",mask))
        self.assertTrue(q.included("verified",mask|q.VERIFIED))
        self.assertFalse(q.included("clean",mask|q.EVAL))
        self.assertTrue(q.included("clean",mask|q.NEAR_PEER))
        self.assertFalse(q.included("near_dedup",mask|q.NEAR_PEER))
        r["license"]="BSD-3-Clause or LGPL (per entry)"
        self.assertEqual(q.attributes(r,{})[2],"ambiguous")
        r["proof"]="by sorry"
        self.assertFalse(q.included("all_formal",q.attributes(r,{})[0]))

    def test_tokens_and_guards(self):
        codes={}
        a=row("a","theorem a : A = B + 1")
        b=row("b","lemma b : A = B + 1")
        c=row("c","lemma c : A ≠ B + 2")
        self.assertEqual(q.feature_row(a,0,0,codes)[8:],q.feature_row(b,0,0,codes)[8:])
        self.assertNotEqual(q.feature_row(a,0,0,codes)[24:32],q.feature_row(c,0,0,codes)[24:32])

    @unittest.skipUnless(os.environ.get("CORPUS_LSH"),"set CORPUS_LSH to compiled helper")
    def test_helper(self):
        # Use alphabetic tokens, no digits in the renamed identifier.
        names=" ".join("v"+chr(97+i//26)+chr(97+i%26) for i in range(80))
        statement="theorem a : "+names+" = result"
        cases=[
            (row("a",statement),0,2),
            (row("b",statement.replace("theorem a","theorem b")),0,1),
            (row("c",statement.replace("vaa","different")),3,0),
            (row("d",statement.replace(" = "," ≠ ")),4,0),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"input"; out=Path(tmp)/"output"; codes={}
            p.write_bytes(b"".join(q.feature_row(r,part,rank,codes) for r,part,rank in cases))
            args=[os.environ["CORPUS_LSH"],str(p),str(out),".85","64"]
            subprocess.run(args,check=True)
            result=out.read_text()
            self.assertIn("1\t0\t1\texact\ttraining",result)
            self.assertTrue(any(x.startswith("0\t2\t") and x.endswith("near\tevaluation") for x in result.splitlines()))
            self.assertFalse(any(x.split("\t")[1]=="3" for x in result.splitlines()))
            subprocess.run(args,check=True)
            self.assertEqual(out.read_text(),result)

if __name__=="__main__": unittest.main()
