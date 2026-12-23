import unittest
from src.p5 import shape, require, changed_inputs
from src.complexity import quantiles


class P5Tests(unittest.TestCase):
    def test_typed_renaming_preserves_repetition_and_constants(self):
        def nodes(var, other, statement, typecode="wff", hyp=None):
            result = [{"kind": "$f", "statement": f"{typecode} {var}"},
                      {"kind": "$f", "statement": f"wff {other}"}]
            if hyp is not None:
                result.append({"kind": "$e", "statement": hyp})
            result.append({"kind": "$p", "statement": statement,
                           "mandatory": list(range(len(result)))})
            return result
        def key(*args, **kw):
            n = nodes(*args, **kw)
            return shape(n, len(n)-1)
        self.assertEqual(key("ph", "ps", "|- ( ph -> ps )"),
                         key("x", "y", "|- ( x -> y )"))
        self.assertNotEqual(key("ph", "ps", "|- ( ph -> ph )"),
                            key("x", "y", "|- ( x -> y )"))
        self.assertNotEqual(key("ph", "ps", "|- ( ph -> ps )"),
                            key("x", "y", "|- ( x -> y )", typecode="class"))
        self.assertNotEqual(key("ph", "ps", "|- ( ph -> ps )"),
                            key("x", "y", "|- ( x /\\ y )"))
        self.assertNotEqual(key("ph", "ps", "|- ( ph -> ps )", hyp="|- ph"),
                            key("x", "y", "|- ( x -> y )", hyp="|- y"))
    def test_training_quantile(self):
        self.assertEqual(quantiles({1: 25, 3: 50, 5: 25})["p75"], 3)
    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            require(False, "bad")

    def test_source_change_invalidates(self):
        a = {"registry_sha256": "r", "verification_sha256": {"v": "1"}, "shards": {"a": "1"}}
        self.assertFalse(changed_inputs(a, a)["full_rebuild_required"])
        b = dict(a, shards={"b": "2"})
        result = changed_inputs(a, b)
        self.assertTrue(result["full_rebuild_required"])
        self.assertEqual(result["changed_inputs"]["shards"], ["a", "b"])
