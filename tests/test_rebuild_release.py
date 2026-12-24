import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src import rebuild_release as release
from src.reclean_all import sha


class RebuildReleaseTest(unittest.TestCase):
    def test_corrected_input_is_bound_and_corruption_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            previous = root / "previous"
            corrected = root / "corrected"
            def artifact(name, dest, rows):
                dest.mkdir(parents=True)
                file = dest / (name + ".jsonl.gz")
                file.write_bytes(name.encode())
                receipt = {"status": "success", "rows": rows, "artifacts": {
                    file.name: {"bytes": file.stat().st_size, "sha256": sha(file)}
                }}
                (dest/"receipt.json").write_text(json.dumps(receipt))
                return receipt
            old = artifact("setmm", previous/"reclean-setmm-attempt-1", 2)
            fix = artifact("mizar-mml", corrected, 3)
            for relpath, data in [
                (release.REBUILD, {"sources":{"setmm":old,"mizar-mml":{"rows":100}}}),
                (release.CORRECTION, {"datasets":{"mizar-mml":{"corrected_receipt":fix}}})
            ]:
                p=root/relpath
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(json.dumps(data))
            with patch.object(release,"ROOT",root),patch.object(release,"BASELINE",{"setmm":2,"mizar-mml":100}),patch.object(release,"TOTAL",5):
                proc, receipts = release.assemble(previous, corrected, root/"out")
                self.assertEqual(receipts["mizar-mml"]["rows"],3)
                self.assertEqual((proc/"mizar-mml.jsonl.gz").read_bytes(),b"mizar-mml")
                (corrected/"mizar-mml.jsonl.gz").write_bytes(b"corrupt")
                with self.assertRaisesRegex(ValueError,"artifact integrity mismatch"):
                    release.assemble(previous, corrected, root/"bad")


if __name__ == "__main__":
    unittest.main()
