import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import split


class SplitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.source = root / "sample.jsonl"
        self.output = root / "splits"
        paths = patch.multiple(split, PROCESSED=root, SPLITS=self.output)
        paths.start()
        self.addCleanup(paths.stop)

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.output.iterdir()}

    def test_reproducible_outputs(self):
        rows = [json.dumps({"id": str(i)}) for i in range(200)]
        with gzip.open(self.source.with_suffix(".jsonl.gz"), "wt") as f:
            f.write("\n".join(rows))
        split.main()
        first = self.snapshot()
        meta = json.loads(first["meta.json"])
        self.assertEqual(meta["total"], len(rows))
        for name, count in meta["counts"].items():
            data = first[f"{name}.jsonl.gz"]
            self.assertEqual(data[4:8], bytes(4))
            actual = gzip.decompress(data).decode().splitlines()
            self.assertEqual(len(actual), count)
            low, high = {"train": (0, 90), "valid": (90, 95), "test": (95, 100)}[name]
            expected = [r for i, r in enumerate(rows) if low <= split._bucket(str(i)) < high]
            self.assertEqual(actual, expected)
        split.main()
        self.assertEqual(first, self.snapshot())

    def test_failed_run_preserves_previous_outputs(self):
        self.source.write_text('{"id":"ok"}\n')
        split.main()
        before = self.snapshot()
        self.source.unlink()
        with self.assertRaisesRegex(ValueError, "No JSONL"):
            split.main()
        self.source.write_text("\n")
        with self.assertRaisesRegex(ValueError, "No records"):
            split.main()
        for bad in ["{", "[]", "{}", '{"id":42}', '{"id":" "}']:
            with self.subTest(bad=bad):
                self.source.write_text('{"id":"new"}\n\n' + bad)
                with self.assertRaisesRegex(ValueError, "sample.jsonl:3:"):
                    split.main()
                self.assertEqual(before, self.snapshot())
