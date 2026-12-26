import unittest
from src.native_aggregate import aggregate, KEYS, IDENTITY


def receipt():
    return {**dict.fromkeys(IDENTITY, "fixed"), **dict.fromkeys(KEYS, 0),
            "shards": [0], "modules": [{"file": "Mathlib/A.lean", "status": "completed"}],
            "candidate_rows_selected": 3, "bound_rows": 2, "unbound_rows": 1,
            "complete_selected_shards": True, "standalone_replay": False}


class AggregateTest(unittest.TestCase):
    def test_complete(self):
        result = aggregate([receipt()], 1, 3)
        self.assertTrue(result["complete"])
        self.assertEqual(result["completed_modules"], 1)

    def test_missing_duplicate_and_identity(self):
        self.assertFalse(aggregate([], 1, 3)["complete"])
        self.assertFalse(aggregate([receipt(), receipt()], 1, 6)["complete"])
        second = receipt()
        second["runner_sha256"] = "different"
        second["shards"] = [1]
        second["modules"] = []
        self.assertFalse(aggregate([receipt(), second], 2, 6)["complete"])

    def test_failed_module_preserved(self):
        r = receipt()
        r["complete_selected_shards"] = False
        r["modules"][0].update(status="failed_or_missing", module_failure="timeout")
        result = aggregate([r], 1, 3)
        self.assertFalse(result["complete"])
        self.assertEqual(result["failed_modules"][0]["module_failure"], "timeout")

    def test_accounting_and_replay(self):
        r = receipt()
        r["bound_rows"] = 1
        r["standalone_replay"] = True
        self.assertFalse(aggregate([r], 1, 3)["complete"])
