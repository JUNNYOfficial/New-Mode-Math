import gzip
import json
from pathlib import Path
import tempfile
import unittest

from src.audit_rebuild_delta import scan, compare


class TestRebuildDelta(unittest.TestCase):
    def test_multiset_and_order_independent_fingerprint(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            def dump(file, records):
                path = root / file
                with gzip.open(path, "wt") as out:
                    for row in records:
                        out.write(json.dumps(row) + "\n")
                return scan([path], "mathlib")
            a = {"id": "1", "dataset": "mathlib", "source": {"file": "a.lean"},
                 "theorem_name": "a", "statement": "lemma a : True", "proof": "trivial"}
            b = dict(a, id="2", theorem_name="b", statement="lemma b : True", proof="trivial\nlemma c : True := trivial")
            old = dump("old.gz", [a, b])
            self.assertEqual(old[0]["suspect_proof_boundary"], 1)
            self.assertEqual(dump("reorder.gz", [b, a])[0]["identity_digest"], old[0]["identity_digest"])
            new = dump("new.gz", [a, dict(b, proof="trivial")])
            result = compare(old, new)
            self.assertEqual(result["named_declaration_multiset"]["shared"], 2)
            self.assertEqual(result["exact_file_statement_proof_multiset"], {"shared": 1, "old_only": 1, "new_only": 1})
            self.assertNotEqual(old[0]["identity_digest"], new[0]["identity_digest"])


if __name__ == "__main__":
    unittest.main()
