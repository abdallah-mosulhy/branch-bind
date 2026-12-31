import ast
import inspect
import itertools
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

from branch_bind import (
    Shape,
    Snapshot,
    analyze,
    bind,
    compare_call,
    cross,
    demo,
    exit_status,
    handoff,
    main,
    signature,
)


class ReviewTests(unittest.TestCase):
    def test_default_omitted_and_args_hidden(self):
        source = "def f(x: Secret='HIDDEN', /, *, mode=foo('OTHER')): pass"
        iface = signature(ast.parse(source).body[0])
        self.assertEqual(str(iface), "(x=..., /, *, mode=...)")
        self.assertNotIn("HIDDEN", json.dumps(demo()))

    def test_three_agents(self):
        r = demo()
        self.assertEqual(r["evaluatedPairs"], 4)
        self.assertEqual(len(r["findings"]), 3)
        self.assertEqual(len(r["gaps"]), 1)
        self.assertEqual(
            r["findings"][-1]["changes"],
            [{"slot": "kw:region", "before": "**options[region]", "after": "region"}],
        )
        self.assertEqual(json.loads(json.dumps(r)), r)

    def test_handoff_focus(self):
        worker = "\n".join(handoff(demo(), "stock"))
        self.assertNotIn("checkout.py", worker)
        self.assertIn("warehouse.py:2", worker)
        self.assertIn("**options[region]", worker)
        owner = "\n".join(handoff(demo(), "api"))
        self.assertIn("checkout.py:2", owner)
        self.assertIn("Rejected by the new signature", owner)
        self.assertIn("unpacked arguments", owner)
        self.assertIn("Confirm the public contract", owner)

    def test_flags(self):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(main(["--demo", "--handoff", "stock"]), 0)
            self.assertEqual(main(["--demo", "--handoff", "stock", "--ci"]), 1)
            self.assertEqual(main(["--demo", "--strict", "--json"]), 3)
            with self.assertRaises(SystemExit) as cm:
                main(["--demo", "--handoff", "absent"])
            self.assertEqual(cm.exception.code, 2)
            with self.assertRaises(SystemExit):
                main(["--demo", "--handoff", "stock", "--json"])

    def test_strict_exit_zero_requires_evidence(self):
        r = {"evaluatedPairs": 0, "findings": [], "gaps": []}
        self.assertEqual(exit_status(r, False, True), 3)
        r["evaluatedPairs"] = 1
        self.assertEqual(exit_status(r, False, True), 0)
        r["findings"].append({"kind": "rejected"})
        self.assertEqual(exit_status(r, False, True), 1)

    def test_incorrect_encoding_and_parse_error(self):
        with self.assertRaises(UnicodeDecodeError):
            analyze("m", b"# coding: ascii\nx='\xff'")
        with self.assertRaises(SyntaxError):
            analyze("m", "def f(:")

    def test_methods_resolve_globals(self):
        mod = analyze(
            "app",
            "from .api import fetch\nclass C:\n def go(self): fetch(1)",
            package=True,
        )
        self.assertEqual(mod.calls[0].target, "app.api.fetch")

    def test_changed_call_against_two_providers(self):
        def provider(code):
            return Snapshot({"service": analyze("service", code)})

        base = provider("def f(a,b): pass")
        other = provider("def f(b,a): pass")
        incompatible = provider("def f(*,a,b): pass")
        caller = Snapshot({"user": analyze("user", "from service import f\nf(1,2)")})
        agents = {"first": other, "second": incompatible, "caller": caller}
        report = cross(base, agents)
        self.assertEqual(report, cross(base, dict(reversed(list(agents.items())))))
        self.assertEqual(
            [e["kind"] for e in report["findings"]], ["retargeted", "rejected"]
        )

    def test_actual_binding_matrix(self):
        # Compare against calls to these handwritten fixtures only, without eval.
        def old(a=0, b=0, *items, mode=0, **options):
            return locals()

        def new(b=0, a=0, /, *items, mode=0, extra=0, **options):
            return locals()

        def strict(a, /, b, *, mode):
            return locals()

        def observed(fn, args, kwargs):
            try:
                actual = fn(*args, **kwargs)
            except TypeError:
                return None
            result = {}
            for key, value in actual.items():
                if key == "items":
                    for i, item in enumerate(value):
                        result[item] = f"*items[{i}]"
                elif key == "options":
                    for k, v in value.items():
                        result[v] = f"**options[{k}]"
                elif value:
                    result[value] = key
            return result

        for count in range(5):
            for enabled in itertools.product([False, True], repeat=4):
                keys = tuple(
                    k for k, b in zip(("a", "b", "mode", "extra"), enabled) if b
                )
                call = Shape(count, keys)
                args = ["arg" + str(i + 1) for i in range(count)]
                kwargs = {key: "kw:" + key for key in keys}
                before = observed(old, args, kwargs)
                for fn in [old, new, strict]:
                    actual = observed(fn, args, kwargs)
                    if actual is None:
                        with self.assertRaises(TypeError):
                            bind(inspect.signature(fn), call)
                    else:
                        self.assertEqual(bind(inspect.signature(fn), call), actual)
                    expected = (
                        "unverified"
                        if before is None
                        else "rejected"
                        if actual is None
                        else "retargeted"
                        if actual != before
                        else "stable"
                    )
                    self.assertEqual(
                        compare_call(
                            inspect.signature(old), inspect.signature(fn), call
                        )["kind"],
                        expected,
                    )
