import unittest
from src.semantic_review import candidates


class SemanticReviewTest(unittest.TestCase):
    def test_cross_partition_and_no_drops(self):
        rows = [{"id": "a", "partition": "train", "embedding": [1, 0]},
                {"id": "b", "partition": "test", "embedding": [1, 0]},
                {"id": "c", "partition": "train", "embedding": [0, 1]}]
        pairs = list(candidates(rows, cross_partition=True, block_size=1))
        self.assertEqual([(p["left_id"], p["right_id"]) for p in pairs], [("a", "b")])
        self.assertEqual(len(rows), 3)

    def test_invalid_vectors(self):
        with self.assertRaises(ValueError):
            list(candidates([{"id": "a", "embedding": [0, 0]}]))
        with self.assertRaises(ValueError):
            list(candidates([{"id": "a", "embedding": [1]}, {"id": "a", "embedding": [1]}]))

    def test_top_k(self):
        rows = [{"id": str(i), "embedding": [1, 0]} for i in range(4)]
        self.assertEqual(len(list(candidates(rows, top_k=1))), 3)
