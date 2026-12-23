import gzip
import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from src import split, stats
from src.processed import collect, iter_lines


class ProcessedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for i in range(2):
            rows = [json.dumps(dict(id=str(j), prover="lean4", statement="A  B",
                                    proof=str(j), dataset="a")) for j in range(i*50, i*50+50)]
            (self.root / f"a.jsonl.part{i:04d}").write_text("\n".join(rows))

    def test_cross_source_split(self):
        with gzip.open(self.root / "b.jsonl.gz", "wt") as out:
            out.write(json.dumps(dict(id="other", prover="lean4", statement="A\nB")))
        dest = self.root / "splits"
        with patch.multiple(split, PROCESSED=self.root, SPLITS=dest):
            split.main()
        groups = [list(iter_lines([p])) for p in dest.glob("*.gz")]
        self.assertEqual(sorted(map(len, groups)), [0, 0, 0, 0, 0, 101])

    def test_train_shards(self):
        dest = self.root / "splits"
        with patch.multiple(split, PROCESSED=self.root, SPLITS=dest, TRAIN_ROWS=40), \
                patch.object(split, "_bucket", return_value=0):
            split.main()
        sizes = [len(list(iter_lines([p]))) for p in sorted(dest.glob("train-*.gz"))]
        self.assertEqual(sizes, [40, 40, 20])

    def test_stats(self):
        out = self.root / "stats.json"
        with patch.multiple(stats, PROCESSED=self.root, OUT=out):
            stats.main()
        self.assertEqual(json.loads(out.read_text())["datasets"]["a"]["records"], 100)

    def test_gzip_shards(self):
        for index in range(2):
            with gzip.open(self.root / f"b.jsonl.part{index:04d}.gz", "wt") as f:
                f.write(str(index))
        self.assertEqual(list(iter_lines(collect(self.root)["b"])), ["0", "1"])

    def test_gap(self):
        (self.root / "a.jsonl.part0000").unlink()
        with self.assertRaisesRegex(ValueError, "missing shard"):
            collect(self.root)

    def test_conflict(self):
        (self.root / "a.jsonl.gz").touch()
        with self.assertRaisesRegex(ValueError, "whole files"):
            collect(self.root)

    def test_plain_preferred(self):
        (self.root / "b.jsonl.gz").touch()
        (self.root / "b.jsonl").write_text("plain")
        self.assertEqual(list(iter_lines(collect(self.root)["b"])), ["plain"])

    @unittest.skipUnless(find_spec("pyarrow"), "requires pyarrow")
    def test_parquet(self):
        from src import export_hf
        out = self.root / "hf"
        export_hf.export(self.root, out, batch_size=7)
        for name in ("a", "all"):
            table = export_hf.pq.read_table(out / f"{name}.parquet")
            self.assertEqual(table["id"].to_pylist(), list(map(str, range(100))))
