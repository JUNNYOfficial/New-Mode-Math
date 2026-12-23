import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from src.reclean_all import BASELINE, extract, merge, sha


class RecleanTest(unittest.TestCase):
    def test_baseline(self):
        self.assertEqual(len(BASELINE), 16)
        self.assertEqual(sum(BASELINE.values()), 1243902)

    def test_archive_traversal(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            archive = root / "unsafe.tar"
            with tarfile.open(archive, "w") as f:
                info = tarfile.TarInfo("../escape.thy")
                info.size = 1
                f.addfile(info, io.BytesIO(b"x"))
            with self.assertRaises(ValueError):
                extract(archive, root / "raw", lambda n: n.endswith(".thy"))

    def test_partial_and_corrupted_artifact(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            inputs = root / "inputs"
            inputs.mkdir()
            artifact = inputs / "setmm.parquet"
            artifact.write_bytes(b"test")
            (inputs / "receipt.json").write_text(json.dumps({
                "dataset": "setmm", "status": "success", "rows": 1,
                "artifacts": {artifact.name: {"sha256": sha(artifact)}}
            }))
            self.assertFalse(merge(inputs, root / "out"))
            self.assertEqual(json.loads((root / "out/summary.json").read_text())["status"], "incomplete")
            artifact.write_bytes(b"corrupted")
            with self.assertRaises(ValueError):
                merge(inputs, root / "out")


if __name__ == "__main__":
    unittest.main()
