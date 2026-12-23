import hashlib
import unittest

from src.adapters.hol import HolAdapter
from src.schema import validate_record
from src.premise_deps import match_graph_row


class DepsTests(unittest.TestCase):
    def test_hol_deps_evidence(self):
        row = {"statement": "A", "proof": "REFL_TAC", "symbolic_name": "a", "deps": ["B"]}
        cfg = {"name": "hol4", "provers": ["hol4"]}
        modern = HolAdapter(cfg)._map(row)
        self.assertEqual(modern["deps"], ["B"])
        self.assertEqual(modern["deps_status"], "upstream_declared")
        self.assertNotIn("deps", HolAdapter(dict(cfg, include_deps=False))._map(row))
        self.assertNotIn("deps", HolAdapter(cfg)._map(dict(row, deps=None)))
        self.assertEqual(HolAdapter(cfg)._map(dict(row, deps=[]))["deps"], [])
        with self.assertRaises(ValueError):
            HolAdapter(cfg)._map(dict(row, deps="B"))

    def test_validation(self):
        base = {"id": "a", "prover": "hol4", "dataset": "hol4", "statement": "A"}
        self.assertEqual(validate_record(base), [])
        self.assertTrue(validate_record(dict(base, deps=[])))
        self.assertTrue(validate_record(dict(base, deps_status="upstream_declared")))
        self.assertTrue(validate_record(dict(base, deps=[""], deps_status="upstream_declared")))
        self.assertEqual(validate_record(dict(base, deps=[], deps_status="upstream_declared")), [])

    def test_graph_status_bound_to_proof(self):
        nodes = [{"node": 0, "kind": "$a", "label": "ax"}, {"node": 1, "kind": "$p", "label": "th", "statement": "|- ph"}]
        row = {"id": "d", "dataset": "setmm", "theorem_name": "th", "statement": "|- ph", "proof": "ax"}
        proof = {"node": 1, "id": "d", "assertions": [[0, 1]], "proof_sha256": hashlib.sha256(b"ax").hexdigest()}
        self.assertEqual(match_graph_row(row, nodes, proof)["deps"], ["ax"])
        with self.assertRaises(ValueError):
            match_graph_row(dict(row, proof="other"), nodes, proof)
