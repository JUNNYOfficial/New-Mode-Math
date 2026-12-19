import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import enrich
from src import push_hf
from src import split
from src.adapters.coq import CoqAdapter
from src.adapters.coqfacts import CoqFactsPropsProofsAdapter, _strip_proof
from src.adapters.lean import LeanAdapter, _split_signature


class TestEnrich(unittest.TestCase):
    def test_classify_mathlib4_by_source_dir(self):
        r = {"dataset": "mathlib4", "prover": "lean4",
             "source": {"file": "Mathlib/Algebra/Group/Basic.lean"}}
        self.assertEqual(enrich.classify_field(r), "algebra")

    def test_classify_mathcomp(self):
        r = {"dataset": "mathcomp", "prover": "coq",
             "source": {"file": "mathcomp/algebra/foo.v"}}
        self.assertEqual(enrich.classify_field(r), "algebra")

    def test_classify_coqfacts_symbolic_name(self):
        r = {"dataset": "coq-facts-props-proofs", "prover": "coq",
             "source": {"symbolic_name": "math-comp-math-comp"}}
        self.assertEqual(enrich.classify_field(r), "algebra")

    def test_classify_minif2f(self):
        r = {"dataset": "minif2f", "prover": "lean3", "theorem_name": "imo_2000_p1"}
        self.assertEqual(enrich.classify_field(r), "olympiad")

    def test_classify_proofnet_by_prefix(self):
        r = {"dataset": "proofnet", "prover": "lean3", "id": "Rudin|3.1"}
        self.assertEqual(enrich.classify_field(r), "analysis")

    def test_classify_metamath_tokens(self):
        r = {"dataset": "setmm", "prover": "metamath",
             "statement": "|- ( ph -> ph )", "theorem_name": "id"}
        self.assertEqual(enrich.classify_field(r), "propositional_logic")

    def test_classify_unknown_is_other(self):
        r = {"dataset": "afp", "prover": "isabelle", "statement": "whatever"}
        self.assertEqual(enrich.classify_field(r), "other")

    def test_count_steps(self):
        self.assertEqual(enrich.count_steps({"prover": "metamath", "proof": "a b c"}), 3)
        self.assertEqual(enrich.count_steps({"prover": "lean4", "proof": "intro\nsimp\nexact h\n"}), 3)

    def test_enrich_record_fills_stats_and_license(self):
        r = {"dataset": "setmm", "prover": "metamath", "statement": "|- ( ph -> ph )",
             "theorem_name": "id", "proof": "a b c"}
        enrich.enrich_record(r)
        self.assertEqual(r["proof_len"], 5)
        self.assertEqual(r["num_steps"], 3)
        self.assertEqual(r["field"], "propositional_logic")
        self.assertEqual(r["license"], "CC0-1.0")


class TestCoqAdapter(unittest.TestCase):
    def _parse(self, text):
        return list(CoqAdapter({"name": "mathcomp", "provers": ["coq"]})._parse(text, Path("x.v")))

    def test_parses_proof(self):
        rec = self._parse("Lemma foo : forall n, n = n.\nProof. intros. reflexivity. Qed.")[0]
        self.assertEqual(rec["theorem_name"], "foo")
        self.assertEqual(rec["assertion_type"], "lemma")
        self.assertIn("foo :", rec["statement"])
        self.assertEqual(rec["proof"], "intros. reflexivity.")

    def test_declaration_without_proof(self):
        rec = self._parse("Theorem bar : True.")[0]
        self.assertIsNone(rec["proof"])
        self.assertIn("bar :", rec["statement"])


class TestLeanAdapter(unittest.TestCase):
    def test_split_signature_top_level(self):
        sig, body = _split_signature("theorem foo (a b : Nat) : a + b = b + a := by omega")
        self.assertEqual(sig, "theorem foo (a b : Nat) : a + b = b + a")
        self.assertEqual(body, "by omega")

    def test_split_signature_ignores_nested(self):
        sig, body = _split_signature("theorem f : (fun x => x) = id := by rfl")
        self.assertEqual(sig, "theorem f : (fun x => x) = id")
        self.assertEqual(body, "by rfl")

    def test_parse_nulls_sorry(self):
        recs = list(LeanAdapter({"name": "mathlib4", "provers": ["lean4"]})._parse(
            "theorem bar : False := by sorry", Path("x.lean")))
        self.assertEqual(len(recs), 1)
        self.assertIsNone(recs[0]["proof"])

    def test_parse_keeps_proof(self):
        recs = list(LeanAdapter({"name": "mathlib4", "provers": ["lean4"]})._parse(
            "theorem foo (a : Nat) : a = a := by rfl", Path("x.lean")))
        self.assertEqual(recs[0]["theorem_name"], "foo")
        self.assertEqual(recs[0]["proof"], "by rfl")


class TestCoqFactsAdapter(unittest.TestCase):
    def test_strip_proof(self):
        self.assertEqual(_strip_proof("Proof. intros. reflexivity. Qed."), "intros. reflexivity.")

    def test_map_joins_license(self):
        adapter = CoqFactsPropsProofsAdapter({"name": "coq-facts-props-proofs", "provers": ["coq"]})
        row = {
            "proposition": "Lemma foo : forall n, n = n.",
            "proof": "Proof. intros. reflexivity. Qed.",
            "symbolic_name": "math-comp-math-comp",
            "imports": "",
            "filename": "a.v",
        }
        rec = adapter._map(row, {"math-comp-math-comp": "CECILL-B"})
        self.assertEqual(rec["theorem_name"], "foo")
        self.assertEqual(rec["assertion_type"], "lemma")
        self.assertEqual(rec["license"], "CECILL-B")
        self.assertEqual(rec["proof"], "intros. reflexivity.")


class TestSplit(unittest.TestCase):
    def test_bucket_deterministic_and_in_range(self):
        for i in range(100):
            b = split._bucket(f"id-{i}")
            self.assertGreaterEqual(b, 0)
            self.assertLess(b, 100)
        self.assertEqual(split._bucket("abc"), split._bucket("abc"))


class TestAfpField(unittest.TestCase):
    def test_number_theory_entry(self):
        r = {"dataset": "afp", "prover": "isabelle",
             "source": {"file": "data/raw/afp/thys/Prime_Number_Theorem/Prime_Number_Theorem.thy"}}
        self.assertEqual(enrich.classify_field(r), "number_theory")

    def test_algebra_entry(self):
        r = {"dataset": "afp", "prover": "isabelle",
             "source": {"file": "data/raw/afp/thys/Polynomial_Factorization/Polynomial_Factorization.thy"}}
        self.assertEqual(enrich.classify_field(r), "algebra")

    def test_unknown_entry(self):
        r = {"dataset": "afp", "prover": "isabelle",
             "source": {"file": "data/raw/afp/thys/SomeUnknownEntry/SomeUnknownEntry.thy"}}
        self.assertEqual(enrich.classify_field(r), "other")

    def test_authoritative_topic_and_license(self):
        # "Green" has no keyword hint; the authoritative metadata maps it to analysis.
        self.assertEqual(enrich._afp_field("data/raw/afp/thys/Green/Green.thy"), "analysis")
        self.assertEqual(enrich._afp_license("data/raw/afp/thys/Green/Green.thy"), "BSD-3-Clause")


class TestPushHf(unittest.TestCase):
    def test_normalize_flattens_nested_and_fills(self):
        rec = {"id": "x", "prover": "lean4", "dataset": "d", "statement": "s",
               "proof": "p", "imports": ["A"], "source": {"file": "a.lean"},
               "proof_len": 2, "num_steps": 1}
        out = push_hf._normalize(rec)
        self.assertEqual(out["imports"], '["A"]')
        self.assertEqual(out["source"], '{"file": "a.lean"}')
        self.assertEqual(out["proof_len"], 2)
        self.assertIsNone(out["statement_nl"])
        self.assertEqual(len(out), 14)

    def test_build_card_contains_sections(self):
        names = ["mathlib4", "setmm", "minif2f", "proofnet", "mathcomp",
                 "coq-facts-props-proofs", "afp"]
        card = push_hf.build_card("acme/theorem-corpus", names, include_splits=True)
        self.assertIn("## Statistics", card)
        self.assertIn("## Splits", card)
        self.assertIn("## Data sources", card)
        self.assertIn("coq_facts_props_proofs", card)
        self.assertIn("train", card)


if __name__ == "__main__":
    unittest.main()
