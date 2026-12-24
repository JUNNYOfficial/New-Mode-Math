import unittest
from src.native_lean_binding import bind

class BindingTest(unittest.TestCase):
    def test_exact_text_and_boundaries(self):
        source=b"lemma a : True := by trivial\nlemma b : True := by trivial\n"
        end=source.index(b"\n")
        row={"id":"a","statement":"lemma a : True","proof":"by trivial","theorem_name":"a",
             "source":{"file":"a.lean","start_line":1}}
        e={"full_name":"X.a","start_byte":source.index(b"trivial"),"end_byte":end,
           "command_spans":[[0,end]],"proof_constants":["True.intro"],"type_constants":["True"]}
        rows,reasons=bind(source,[row],[e])
        self.assertEqual(reasons,{"bound":1})
        self.assertEqual(rows[0]["id"],"a")
        self.assertEqual(rows[0]["proof_constants"],["True.intro"])
        self.assertFalse(rows[0]["standalone_script_replayed"])
        self.assertEqual(bind(source,[dict(row,proof="by exact True.intro")],[e])[0],[])
        self.assertEqual(bind(source,[row],[dict(e,command_spans=[[0,len(source)]])])[0],[])
        self.assertEqual(bind(source,[row,dict(row,id="duplicate")],[e])[0],[])

if __name__=="__main__": unittest.main()
