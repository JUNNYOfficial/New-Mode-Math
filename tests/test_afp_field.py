import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import enrich


class TestAfpField(unittest.TestCase):
    def test_authoritative_topic_and_license(self):
        # "Green" has no keyword hint; the authoritative metadata maps it to analysis.
        self.assertEqual(enrich._afp_field("data/raw/afp/thys/Green/Green.thy"), "analysis")
        self.assertEqual(enrich._afp_license("data/raw/afp/thys/Green/Green.thy"), "BSD-3-Clause")

    def test_number_theory_entry(self):
        self.assertEqual(
            enrich._afp_field("data/raw/afp/thys/Prime_Number_Theorem/Prime_Number_Theorem.thy"),
            "number_theory",
        )

    def test_algebra_entry(self):
        self.assertEqual(
            enrich._afp_field("data/raw/afp/thys/Polynomial_Factorization/Polynomial_Factorization.thy"),
            "algebra",
        )

    def test_unknown_entry_falls_back_to_other(self):
        self.assertEqual(
            enrich._afp_field("data/raw/afp/thys/SomeUnknownEntry/SomeUnknownEntry.thy"),
            "other",
        )

    def test_classify_field_afp_branch(self):
        record = {"dataset": "afp", "prover": "isabelle",
                  "source": {"file": "data/raw/afp/thys/Green/Green.thy"}}
        self.assertEqual(enrich.classify_field(record), "analysis")


if __name__ == "__main__":
    unittest.main()
