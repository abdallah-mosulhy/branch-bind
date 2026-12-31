import ast
import json
import unittest

from branch_bind import Shape, Snapshot, analyze, bind, compare_call, cross, signature


def sig(params):
    return signature(ast.parse(f"def f({params}): pass").body[0])


def check(call, *, after="currency, amount", old="", extras=None):
    initial = Snapshot(
        {
            "shop.api": analyze("shop.api", "def charge(amount, currency): pass"),
            "shop.web": analyze("shop.web", old),
        }
    )
    worker = Snapshot({"shop.web": analyze("shop.web", call), **(extras or {})})
    provider = Snapshot(
        {"shop.api": analyze("shop.api", f"\ndef charge({after}): pass")}
    )
    return cross(initial, {"web": worker, "billing": provider})


class BindingTests(unittest.TestCase):
    def test_reorder(self):
        result = compare_call(sig("x,y"), sig("y,x"), Shape(2))
        self.assertEqual(
            result,
            {
                "kind": "retargeted",
                "changes": [
                    {"slot": "arg1", "before": "x", "after": "y"},
                    {"slot": "arg2", "before": "y", "after": "x"},
                ],
            },
        )

    def test_varargs_and_keywords(self):
        self.assertEqual(
            bind(sig("a,/,*tail,strict=False,**kw"), Shape(3, ("strict", "a"))),
            {
                "arg1": "a",
                "arg2": "*tail[0]",
                "arg3": "*tail[1]",
                "kw:strict": "strict",
                "kw:a": "**kw[a]",
            },
        )

    def test_keyword_collision(self):
        self.assertEqual(
            compare_call(sig("a,b"), sig("b,a"), Shape(1, ("b",)))["kind"], "rejected"
        )

    def test_new_optional_moves_captured_keyword(self):
        result = compare_call(
            sig("x, **kw"), sig("x, *, mode=None, **kw"), Shape(1, ("mode",))
        )
        self.assertEqual(
            result["changes"],
            [{"slot": "kw:mode", "before": "**kw[mode]", "after": "mode"}],
        )

    def test_keyword_only_and_invalid_base(self):
        self.assertEqual(
            compare_call(sig("a,*,b"), sig("a"), Shape(2))["kind"], "unverified"
        )
        self.assertEqual(
            compare_call(sig("a,b"), sig("a,*,b"), Shape(2))["kind"], "rejected"
        )

    def test_relative_import_and_omission_of_values(self):
        result = check("from .api import charge as debit\ndebit(700, 'SECRET')")
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertNotIn("700", json.dumps(result))
        self.assertEqual(result["evaluatedPairs"], 1)
        f = result["findings"][0]
        self.assertEqual(
            (f["kind"], f["caller"], f["provider"], f["target"], f["line"]),
            ("retargeted", "web", "billing", "shop.api.charge", 2),
        )

    def test_keyword_call_unchanged(self):
        result = check("import shop.api as api\napi.charge(currency='USD',amount=42)")
        self.assertEqual(result, {"evaluatedPairs": 1, "findings": [], "gaps": []})

    def test_line_relocation_and_duplicate(self):
        source = "import shop.api\nshop.api.charge(1, 'usd')\n"
        self.assertEqual(check("\n" + source, old=source)["evaluatedPairs"], 0)
        self.assertEqual(
            check(source + "shop.api.charge(1, 'usd')", old=source)["evaluatedPairs"], 1
        )

    def test_unsupported_values(self):
        for code in ["charge(*args)", "charge(1,**kw)", "charge(1)"]:
            result = check("from shop.api import charge\n" + code)
            self.assertEqual(result["findings"], [])
            self.assertEqual(len(result["gaps"]), 1)

    def test_shadowing(self):
        for code in [
            "def f(charge):\n charge(1,2)",
            "charge = local\ncharge(1,2)",
            "class X:\n result = charge(1,2)",
            "[charge(1,2) for charge in y]",
        ]:
            result = check("from shop.api import charge\n" + code)
            self.assertEqual(result["findings"], [])
            self.assertTrue(result["gaps"])

    def test_both_edit_interface(self):
        result = check(
            "from shop.api import charge\ncharge(1,2)",
            extras={
                "shop.api": analyze(
                    "shop.api", "def charge(amount, currency, lang=None): pass"
                )
            },
        )
        self.assertEqual(result["findings"], [])
        self.assertIn("caller also", result["gaps"][0]["reason"])

    def test_nonexecuting_defaults(self):
        self.assertEqual(sig("a=raise_if_evaluated()"), sig("a=42"))
        mod = analyze(
            "shop.api", "raise Exception('fail')\nasync def fetch(a, /, b=None): pass"
        )
        self.assertIn("shop.api.fetch", mod.functions)
