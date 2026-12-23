import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import pipeline
from src import stages
from src.adapters.isabelle import IsabelleAdapter
from src.adapters.jsonl import JsonlAdapter
from src.adapters.metamath import MetamathAdapter
from src.adapters.pisa import PisaAdapter

FIXTURES = ROOT / "tests" / "fixtures"

JSONL_ENTRY = {
    "name": "sample",
    "prover": "lean4",
    "adapter": "jsonl",
    "field_map": {
        "id": "id",
        "statement": "stmt",
        "proof": "proof",
        "theorem_name": "name",
    },
}


class TestJsonlAdapter(unittest.TestCase):
    def test_maps_fields(self):
        adapter = JsonlAdapter(JSONL_ENTRY)
        records = list(adapter.iter_records(FIXTURES / "jsonl" / "sample.jsonl"))
        self.assertEqual(len(records), 5)
        self.assertEqual(records[0]["prover"], "lean4")
        self.assertEqual(records[0]["dataset"], "sample")
        self.assertEqual(records[0]["statement"], "theorem t1 : 1 + 1 = 2")
        self.assertEqual(records[0]["theorem_name"], "t1")


class TestMetamathAdapter(unittest.TestCase):
    def test_extracts_assertions(self):
        adapter = MetamathAdapter("sample-mm")
        records = list(adapter.iter_records(FIXTURES / "metamath" / "sample.mm"))
        names = {r["theorem_name"] for r in records}
        self.assertEqual(names, {"wi", "ax-1", "thm1"})

        theorem = next(r for r in records if r["theorem_name"] == "thm1")
        self.assertEqual(theorem["proof"], "wph wph wi")
        self.assertEqual(theorem["assertion_type"], "theorem")
        self.assertEqual(theorem["statement"], "|- ( ph -> ph )")

        axiom = next(r for r in records if r["theorem_name"] == "wi")
        self.assertEqual(axiom["assertion_type"], "axiom")
        self.assertIsNone(axiom["proof"])


class TestPipeline(unittest.TestCase):
    def test_clean_dedup_and_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.jsonl"
            stats = pipeline.clean(
                JSONL_ENTRY,
                FIXTURES / "jsonl" / "sample.jsonl",
                out,
                options={"require_proof": True, "min_statement_len": 3},
            )
            self.assertEqual(stats["dedup.dropped"], 1)
            self.assertEqual(stats["filter.dropped"], 2)
            self.assertEqual(stats["output.records"], 2)

            records = [json.loads(line) for line in out.read_text().splitlines()]
            names = {r["theorem_name"] for r in records}
            self.assertEqual(names, {"t1", "t2"})
            self.assertTrue(all(r["id"] for r in records))

    def test_clean_metamath_without_proof_requirement(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "mm.jsonl"
            stats = pipeline.clean(
                {"name": "sample-mm", "adapter": "metamath"},
                FIXTURES / "metamath" / "sample.mm",
                out,
                options={"require_proof": False},
            )
            self.assertEqual(stats["output.records"], 3)
            records = [json.loads(line) for line in out.read_text().splitlines()]
            self.assertTrue(all(r["prover"] == "metamath" for r in records))


class TestFilterAndValidate(unittest.TestCase):
    def test_filter_by_license_and_field(self):
        records = [
            {"id": "a", "prover": "coq", "dataset": "d", "statement": "s", "proof": "p",
             "license": "MIT", "field": "algebra", "num_steps": 1},
            {"id": "b", "prover": "coq", "dataset": "d", "statement": "s", "proof": "p",
             "license": "GPL-3.0-only", "field": "algebra", "num_steps": 1},
            {"id": "c", "prover": "coq", "dataset": "d", "statement": "s", "proof": "p",
             "license": "MIT", "field": "topology", "num_steps": 1},
        ]
        out = list(stages.filter_records(
            iter(records), {},
            {"allowed_licenses": ["MIT"], "allowed_fields": ["algebra"], "require_proof": False},
        ))
        self.assertEqual([r["id"] for r in out], ["a"])

    def test_validate_proof_stats_consistency(self):
        base = {"id": "x", "prover": "metamath", "dataset": "d", "statement": "s",
                "proof": "a b c", "imports": [], "field": "logic", "license": "CC0-1.0"}
        good = {**base, "proof_len": 5, "num_steps": 3}
        stats = {}
        list(stages.validate_records(iter([good]), stats, {}))
        self.assertEqual(stats["validate.invalid"], 0)

        bad = {**base, "proof_len": 99, "num_steps": 3}
        stats = {}
        list(stages.validate_records(iter([bad]), stats, {}))
        self.assertEqual(stats["validate.invalid"], 1)


class TestIsabelleAdapter(unittest.TestCase):
    def test_extracts_declarations(self):
        adapter = IsabelleAdapter({"name": "afp", "provers": ["isabelle"]})
        records = list(adapter.iter_records(FIXTURES / "isabelle" / "sample.thy"))
        names = {r["theorem_name"] for r in records}
        self.assertEqual(names, {"id", "foo", "baz", "no_proof"})

        lemma = next(r for r in records if r["theorem_name"] == "id")
        self.assertEqual(lemma["proof"], "blast")
        self.assertEqual(lemma["assertion_type"], "lemma")

        corollary = next(r for r in records if r["theorem_name"] == "baz")
        self.assertIn("show", corollary["proof"])

        no_proof = next(r for r in records if r["theorem_name"] == "no_proof")
        self.assertIn("sorry", no_proof["proof"])


class TestPisaAdapter(unittest.TestCase):
    def test_reconstructs_theorems(self):
        adapter = PisaAdapter({"name": "pisa", "provers": ["isabelle"]})
        records = list(adapter.iter_records(FIXTURES / "pisa" / "sample.json"))
        self.assertEqual(len(records), 2)

        foo = next(r for r in records if r["theorem_name"] == "foo")
        self.assertEqual(foo["statement"], 'lemma foo: "A"')
        self.assertEqual(foo["proof"], "apply auto done")
        self.assertEqual(len(foo["proof_steps"]), 2)

        bar = next(r for r in records if r["theorem_name"] == "bar")
        self.assertEqual(bar["proof"], "by simp")


    def test_is_trivial(self):
        from src.stages import _is_trivial
        self.assertTrue(_is_trivial("by simp"))
        self.assertTrue(_is_trivial("reflexivity"))
        self.assertTrue(_is_trivial("blast"))
        self.assertFalse(_is_trivial("intros; simpl; auto"))
        self.assertFalse(_is_trivial("by exact h"))


class TestNearDedup(unittest.TestCase):
    def test_near_review_never_drops_statement(self):
        from src.near_dedup import dedup_near
        records = [
            {"id": "a", "prover": "coq", "dataset": "d", "statement": "theorem t : forall x, x = x", "proof": "p"},
            {"id": "b", "prover": "coq", "dataset": "d", "statement": "theorem t : forall y, y = y", "proof": "p"},
            {"id": "c", "prover": "coq", "dataset": "d", "statement": "theorem t : 1 + 1 = 2", "proof": "p"},
        ]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "in.jsonl"
            p.write_text("\n".join(json.dumps(r) for r in records))
            out = Path(d) / "out.jsonl"
            result = dedup_near([p], out, 0.5)
            self.assertEqual(result["dropped"], 0)
            kept = [json.loads(line)["id"] for line in open(out)]
            self.assertEqual(kept, ["a", "b", "c"])
            self.assertTrue(Path(result["matches"]).exists())


if __name__ == "__main__":
    unittest.main()
