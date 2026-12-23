import json
import tempfile
import unittest
from pathlib import Path
from src.verify_metamath import prepare


class MetamathVerificationTest(unittest.TestCase):
    def test_rewrite_only_proof_and_match_statement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "raw.mm"
            corpus = root / "data.jsonl"
            out = root / "out.mm"
            source.write_text("$( Fake label f $p |- x $= bad $. $)\n"
                              "$c |- x $.\na $a |- x $.\n"
                              "p $p |- x $= ( a ) A $.\n"
                              "q $p |- x $= a $.\n")
            corpus.write_text("\n".join(json.dumps(r) for r in [
                {"id":"p","theorem_name":"p","prover":"metamath","statement":"|- x","proof":"a"},
                {"id":"q","theorem_name":"q","prover":"metamath","statement":"|- y","proof":"a"},
                {"id":"r","theorem_name":"r","prover":"metamath","statement":"|- x","proof":"a"},
            ]))
            result = prepare(source, [corpus], out, root / "temp.jsonl")
            self.assertEqual(result, {"p":"included","q":"statement_mismatch","r":"source_label_not_found"})
            self.assertIn("p $p |- x $=\n    a\n$.", out.read_text())
            self.assertIn("q $p |- x $= a $.", out.read_text())
