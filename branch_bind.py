"""Check Python call bindings across peer branches without importing the project."""

from __future__ import annotations

import argparse
import ast
import inspect
import json
import re
import subprocess
import sys
import warnings
from collections import Counter
from dataclasses import dataclass

P = inspect.Parameter
EMPTY = inspect.Signature.empty


# All defaults are opaque. Neither parse expressions into values nor invoke them.
class _OpaqueDefault:
    def __repr__(self):
        return "..."


DEFAULT = _OpaqueDefault()


def signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> inspect.Signature:
    """Build the call interface using names, kinds and default presence only."""
    a = node.args
    params = []
    positional = a.posonlyargs + a.args
    required = len(positional) - len(a.defaults)
    for i, arg in enumerate(positional):
        kind = P.POSITIONAL_ONLY if i < len(a.posonlyargs) else P.POSITIONAL_OR_KEYWORD
        params.append(P(arg.arg, kind, default=EMPTY if i < required else DEFAULT))
    if a.vararg:
        params.append(P(a.vararg.arg, P.VAR_POSITIONAL))
    for arg, default in zip(a.kwonlyargs, a.kw_defaults):
        params.append(
            P(arg.arg, P.KEYWORD_ONLY, default=EMPTY if default is None else DEFAULT)
        )
    if a.kwarg:
        params.append(P(a.kwarg.arg, P.VAR_KEYWORD))
    return inspect.Signature(params)


@dataclass(frozen=True)
class Shape:
    count: int
    keywords: tuple[str, ...] = ()


def bind(sig: inspect.Signature, call: Shape) -> dict[str, str]:
    """Trace each supplied input slot to its destination parameter."""
    if len(set(call.keywords)) != len(call.keywords):
        raise ValueError("duplicate keywords")
    args = ["arg" + str(i + 1) for i in range(call.count)]
    kwargs = {key: "kw:" + key for key in call.keywords}
    # A keyword sharing a positional-only name belongs in **kwargs, even
    # when an earlier positional-only parameter was omitted. Some versions
    # of inspect.bind can assign it to a later positional-only default.
    pos_keys = {n for n, p in sig.parameters.items() if p.kind == P.POSITIONAL_ONLY}
    catchall = next(
        (n for n, p in sig.parameters.items() if p.kind == P.VAR_KEYWORD), None
    )
    destinations = {}
    for key in call.keywords:
        if key not in pos_keys:
            continue
        if not catchall:
            raise TypeError(f"positional-only parameter {key!r} passed by keyword")
        destinations[kwargs.pop(key)] = f"**{catchall}[{key}]"
    bound = sig.bind(*args, **kwargs)
    for name, value in bound.arguments.items():
        kind = sig.parameters[name].kind
        if kind == P.VAR_POSITIONAL:
            for index, token in enumerate(value):
                destinations[token] = f"*{name}[{index}]"
        elif kind == P.VAR_KEYWORD:
            for key, token in value.items():
                destinations[token] = f"**{name}[{key}]"
        else:
            destinations[value] = name
    return destinations


def compare_call(
    before: inspect.Signature, after: inspect.Signature, call: Shape
) -> dict:
    """Separate a rejected peer binding from a still-valid but changed assignment."""
    try:
        original = bind(before, call)
    except (TypeError, ValueError):
        return {"kind": "unverified", "reason": "call does not bind on caller branch"}
    try:
        peer = bind(after, call)
    except TypeError as error:
        return {"kind": "rejected", "reason": str(error), "before": original}
    changes = [
        {"slot": slot, "before": target, "after": peer[slot]}
        for slot, target in original.items()
        if target != peer[slot]
    ]
    if not changes:
        return {"kind": "stable"}
    return {"kind": "retargeted", "changes": changes}


@dataclass(frozen=True)
class Definition:
    line: int
    signature: inspect.Signature


@dataclass(frozen=True)
class Use:
    target: str
    line: int
    shape: Shape | None
    fingerprint: str


@dataclass
class Module:
    functions: dict[str, Definition]
    calls: list[Use]
    gaps: list[dict]


class Names(ast.NodeVisitor):
    """Conservatively collect bindings without entering nested function bodies."""

    def __init__(self):
        self.writes = set()
        self.wildcard = False

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.writes.add(node.id)

    def visit_Import(self, node):
        for alias in node.names:
            self.writes.add(alias.asname or alias.name.split(".")[0])

    def visit_ImportFrom(self, node):
        for alias in node.names:
            if alias.name == "*":
                self.wildcard = True
            self.writes.add(alias.asname or alias.name)

    def visit_FunctionDef(self, node):
        self.writes.add(node.name)

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef

    def visit_Lambda(self, node):
        pass

    def visit_ExceptHandler(self, node):
        if node.name:
            self.writes.add(node.name)
        self.generic_visit(node)

    def visit_MatchAs(self, node):
        if node.name:
            self.writes.add(node.name)
        self.generic_visit(node)

    visit_MatchStar = visit_MatchAs

    def visit_MatchMapping(self, node):
        if node.rest:
            self.writes.add(node.rest)
        self.generic_visit(node)


class Calls(ast.NodeVisitor):
    """Resolve direct imports and module aliases. Bail out on uncertain scopes."""

    def __init__(self, bindings, module):
        self.bindings = bindings
        self.module = module
        self.blocked = set()
        self.uncertain = False

    def visit_FunctionDef(self, node):
        old = self.blocked
        for arg in (*node.args.defaults, *node.args.kw_defaults):
            if arg is not None:
                self.visit(arg)
        for deco in node.decorator_list:
            self.visit(deco)
        names = Names()
        for statement in node.body:
            names.visit(statement)
        a = node.args
        params = a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg]
        self.blocked = old | names.writes | {arg.arg for arg in params if arg}
        for statement in node.body:
            self.visit(statement)
        self.blocked = old

    visit_AsyncFunctionDef = visit_FunctionDef

    def special_scope(self, node):
        # Bindings in these scopes need separate evaluation rules.
        old = self.uncertain
        self.uncertain = True
        self.generic_visit(node)
        self.uncertain = old

    def visit_ClassDef(self, node):
        # Ordinary method bodies resolve free globals outside the class namespace.
        for statement in node.body:
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.visit(statement)
            else:
                self.special_scope(statement)

    visit_Lambda = visit_GeneratorExp = special_scope
    visit_DictComp = visit_ListComp = visit_SetComp = special_scope

    def visit_Call(self, node):
        parts = []
        current = node.func
        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value
        if isinstance(current, ast.Name) and current.id in self.bindings:
            name = current.id
            target = ".".join([self.bindings[name], *reversed(parts)])
            if (
                name in self.blocked
                or self.uncertain
                or (name.startswith("__") and not name.endswith("__"))
            ):
                self.module.gaps.append(
                    {"line": node.lineno, "target": target, "reason": "uncertain scope"}
                )
            else:
                shape = None
                if not any(isinstance(a, ast.Starred) for a in node.args) and all(
                    k.arg is not None for k in node.keywords
                ):
                    shape = Shape(len(node.args), tuple(k.arg for k in node.keywords))
                # Keep the AST solely in memory for multiset matching across revisions.
                key = ast.dump(node, include_attributes=False)
                self.module.calls.append(Use(target, node.lineno, shape, key))
        self.generic_visit(node)


def analyze(module_name: str, source: str | bytes, *, package: bool = False) -> Module:
    if isinstance(source, bytes):
        source = source.decode("utf-8-sig")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(source)
    result = Module({}, [], [])
    counts = {}
    other = Names()
    targets = {}
    package_parts = module_name.split(".")
    if not package:
        package_parts.pop()

    def register(key, target):
        targets[key] = target
        counts[key] = counts.get(key, 0) + 1

    for statement in tree.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            key = statement.name
            target = module_name + "." + key
            register(key, target)
            if statement.decorator_list:
                result.gaps.append(
                    {
                        "line": statement.lineno,
                        "target": target,
                        "reason": "decorated function",
                    }
                )
            else:
                result.functions[target] = Definition(
                    statement.lineno, signature(statement)
                )
        elif isinstance(statement, ast.Import):
            for alias in statement.names:
                root = alias.name.split(".")[0]
                register(alias.asname or root, alias.name if alias.asname else root)
        elif isinstance(statement, ast.ImportFrom):
            level = statement.level
            if level > len(package_parts):
                other.visit(statement)
                result.gaps.append(
                    {
                        "line": statement.lineno,
                        "reason": "relative import outside source root",
                    }
                )
                continue
            prefix = package_parts[: len(package_parts) + 1 - level] if level else []
            if statement.module:
                prefix.append(statement.module)
            for alias in statement.names:
                if alias.name == "*":
                    other.wildcard = True
                else:
                    register(
                        alias.asname or alias.name, ".".join([*prefix, alias.name])
                    )
        else:
            other.visit(statement)
    if other.wildcard:
        result.gaps.append({"reason": "wildcard import"})
    for key, target in list(targets.items()):
        if counts[key] > 1 or key in other.writes or other.wildcard:
            del targets[key]
            result.functions.pop(module_name + "." + key, None)
            result.gaps.append(
                {"target": target, "reason": "ambiguous or reassigned name"}
            )
    visitor = Calls(targets, result)
    visitor.visit(tree)
    return result


@dataclass
class Snapshot:
    """Only changed modules need to be included. Missing ones inherit base."""

    modules: dict[str, Module]

    def definitions(self):
        return {
            target: func
            for mod in self.modules.values()
            for target, func in mod.functions.items()
        }


def cross(base: Snapshot, agents: dict[str, Snapshot]) -> dict:
    """Compare new uses in A against changes to functions in B, both directions."""
    if len(agents) < 2:
        raise ValueError("need at least two agent snapshots")
    originals = base.definitions()
    changes = {}
    gaps = []
    findings = []
    empty = Module({}, [], [])
    for name, snap in sorted(agents.items()):
        for module_name, mod in sorted(snap.modules.items()):
            for target, func in mod.functions.items():
                old = originals.get(target)
                if old and old.signature != func.signature:
                    changes.setdefault(target, {})[name] = func
            for gap in mod.gaps:
                gaps.append({"agent": name, "module": module_name, **gap})
            for target in sorted(
                base.modules.get(module_name, empty).functions.keys()
                - mod.functions.keys()
            ):
                gaps.append(
                    {
                        "agent": name,
                        "module": module_name,
                        "target": target,
                        "reason": "removed or no longer resolvable",
                    }
                )
    evaluated = 0
    for caller, snap in sorted(agents.items()):
        funcs = snap.definitions()
        for module_name, mod in sorted(snap.modules.items()):
            previous = Counter(
                (c.target, c.fingerprint)
                for c in base.modules.get(module_name, empty).calls
            )
            for use in mod.calls:
                key = (use.target, use.fingerprint)
                if previous[key]:
                    previous[key] -= 1
                    continue
                peers = changes.get(use.target, {})
                for provider, changed in sorted(peers.items()):
                    if provider == caller:
                        continue
                    info = {
                        "caller": caller,
                        "provider": provider,
                        "module": module_name,
                        "line": use.line,
                        "target": use.target,
                        "baseLine": originals[use.target].line,
                        "providerLine": changed.line,
                    }
                    owner = use.target.rpartition(".")[0]
                    declared = (
                        funcs.get(use.target)
                        if owner in snap.modules
                        else originals[use.target]
                    )
                    if (
                        not declared
                        or declared.signature != originals[use.target].signature
                    ):
                        gaps.append(
                            {**info, "reason": "caller also changed the interface"}
                        )
                    elif use.shape is None:
                        gaps.append({**info, "reason": "unpacked arguments"})
                    else:
                        evidence = compare_call(
                            declared.signature, changed.signature, use.shape
                        )
                        if evidence["kind"] == "unverified":
                            gaps.append({**info, "reason": evidence["reason"]})
                            continue
                        evaluated += 1
                        if evidence["kind"] != "stable":
                            findings.append(
                                {
                                    **info,
                                    **evidence,
                                    "callerSignature": str(declared.signature),
                                    "providerSignature": str(changed.signature),
                                    "positional": use.shape.count,
                                    "keywords": list(use.shape.keywords),
                                }
                            )
    return {"evaluatedPairs": evaluated, "findings": findings, "gaps": gaps}


def git(repo, *args, data=b"", allow_no=False):
    """Read committed Git objects only. No checkout, merge, filters or lazy fetch."""
    process = subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "--no-optional-locks",
            "--no-lazy-fetch",
            "--literal-pathspecs",
            "-C",
            repo,
            *args,
        ],
        check=False,
        input=data,
        capture_output=True,
        timeout=30,
    )
    if process.returncode == 1 and allow_no:
        return None
    if process.returncode:
        raise ValueError(
            f"Git {args[0]} failed. Check the repository, refs and available local objects."
        )
    return process.stdout


def commit(repo, ref):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_./-]{0,199}", ref):
        raise ValueError(
            "Use simple local refs or commit IDs, without revision expressions."
        )
    return (
        git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        .strip()
        .decode("ascii")
    )


def tree(repo, revision, root):
    paths = {}
    listing = git(
        repo,
        "ls-tree",
        "-rzl",
        "--full-tree",
        revision,
        "--",
        *([root] if root else []),
    )
    for entry in listing.split(b"\0"):
        if not entry:
            continue
        fields, path = entry.split(b"\t", 1)
        if not path.endswith(b".py"):
            continue
        mode, kind, blob, size = fields.split()
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise ValueError("Unsupported Python symlink or non-regular entry.")
        paths[path.decode("utf8")] = (blob, int(size))
    return paths


def module_for(path, root):
    if root and not path.startswith(root + "/"):
        raise ValueError("Use a source root relative to the Git top-level directory.")
    name = path[len(root) + 1 :] if root else path
    parts = name[:-3].split("/")
    package = parts[-1] == "__init__"
    if package:
        parts.pop()
    if not parts or not all(part.isidentifier() for part in parts):
        raise ValueError(
            "Use an import root containing valid Python modules and packages."
        )
    return ".".join(parts), package


def blobs(repo, entries):
    sizes = dict(entries)
    if (
        len(sizes) > 600
        or sum(sizes.values()) > 16 * 1024 * 1024
        or max(sizes.values(), default=0) > 1024 * 1024
    ):
        raise ValueError(
            "Too much changed code. Narrow --root (600 blobs, 16 MiB total, 1 MiB each)."
        )
    if not sizes:
        return {}
    response = git(
        repo, "cat-file", "--batch", data=b"".join(oid + b"\n" for oid in sizes)
    )
    files = {}
    pos = 0
    for oid, size in sizes.items():
        end = response.index(b"\n", pos)
        if response[pos:end].split() != [oid, b"blob", str(size).encode()]:
            raise ValueError("Git blob metadata mismatch.")
        pos = end + 1
        files[oid] = response[pos : pos + size]
        pos += size + 1
    if pos != len(response):
        raise ValueError("Incomplete Git object response.")
    return files


def scan(repo, base, agents, root=""):
    if root and not all(part.isidentifier() for part in root.split("/")):
        raise ValueError("Use a repository-relative Python source directory, e.g. src.")
    if not 2 <= len(agents) <= 8:
        raise ValueError("Compare 2 to 8 different agents.")
    for name in agents:
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,39}", name):
            raise ValueError(
                "Invalid agent name. Use letters, digits, underscores and hyphens."
            )
    base_id = commit(repo, base)
    refs = {name: commit(repo, ref) for name, ref in sorted(agents.items())}
    if len(set(refs.values())) != len(refs):
        raise ValueError("Agent tips must be distinct commits.")
    original = tree(repo, base_id, root)
    changes = {}
    changed_paths = set()
    for name, ref in refs.items():
        if (
            git(repo, "merge-base", "--is-ancestor", base_id, ref, allow_no=True)
            is None
        ):
            raise ValueError(f"Base must be an ancestor of {name}.")
        files = tree(repo, ref, root)
        changes[name] = {
            p: files.get(p)
            for p in sorted(original.keys() | files.keys())
            if original.get(p) != files.get(p)
        }
        changed_paths.update(changes[name])
    if not original and not changed_paths:
        raise ValueError("No Python files at this source root. Check --root.")
    owners = {}
    metadata = {}
    for path in sorted(changed_paths):
        mod, package = module_for(path, root)
        if mod in owners:
            raise ValueError("Multiple files resolve to the same Python module.")
        owners[mod] = path
        metadata[path] = (mod, package)
    for index in [original, *changes.values()]:
        for path in index:
            if path not in changed_paths:
                alt = (
                    path[: -len("/__init__.py")] + ".py"
                    if path.endswith("/__init__.py")
                    else path[:-3] + "/__init__.py"
                )
                if alt in changed_paths:
                    raise ValueError(
                        "Ambiguous module and package at this source root."
                    )
    initial = {p: original[p] for p in sorted(changed_paths) if p in original}
    objects = blobs(
        repo,
        [
            entry
            for index in [initial, *changes.values()]
            for entry in index.values()
            if entry
        ],
    )

    def snapshot(index):
        modules = {}
        for path, entry in index.items():
            mod, package = metadata[path]
            if entry is None:
                modules[mod] = Module({}, [], [])
                continue
            try:
                modules[mod] = analyze(mod, objects[entry[0]], package=package)
            except (ValueError, SyntaxError, RecursionError) as error:
                raise ValueError(
                    f"Cannot parse {path} with this Python version."
                ) from error
        return Snapshot(modules)

    report = cross(snapshot(initial), {k: snapshot(v) for k, v in changes.items()})
    report["format"] = "branch-bind/1"
    report["base"] = base_id
    report["agents"] = refs
    report["paths"] = owners
    report["changedFiles"] = {k: len(v) for k, v in changes.items()}
    return report


def demo():
    old = Snapshot(
        {
            "pricing": analyze(
                "pricing",
                "def quote(amount, currency): pass\ndef reserve(sku, count, **options): pass",
            )
        }
    )
    api = Snapshot(
        {
            "pricing": analyze(
                "pricing",
                "def quote(currency, amount): pass\ndef reserve(sku, count, *, region=None, **options): pass",
            )
        }
    )
    client = Snapshot(
        {
            "checkout": analyze(
                "checkout",
                "from pricing import quote\nquote(20, 'EUR')\nquote(20, currency='EUR')\nquote(amount=20,currency='EUR')\nquote(*values)",
            )
        }
    )
    stock = Snapshot(
        {
            "warehouse": analyze(
                "warehouse",
                "import pricing\npricing.reserve('gloves', 2, region='west')",
            )
        }
    )
    report = cross(old, {"api": api, "client": client, "stock": stock})
    report["format"] = "branch-bind/1"
    report["paths"] = {
        "pricing": "pricing.py",
        "checkout": "checkout.py",
        "warehouse": "warehouse.py",
    }
    report["agents"] = {"api": None, "client": None, "stock": None}
    report["base"] = None
    return report


def describe(report):
    findings = report["findings"]
    gaps = report["gaps"]
    yield f"Checked pairs: {report['evaluatedPairs']} | Findings: {len(findings)} | Coverage gaps: {len(gaps)}"
    if not report["evaluatedPairs"]:
        yield "No eligible cross-branch calls were checked. Verify the import root and coverage."
    for f in findings:
        path = report["paths"][f["module"]]
        peer = report["paths"][f["target"].rpartition(".")[0]]
        yield (
            f"{f['kind']}  {f['caller']}:{path}:{f['line']} -> "
            f"{f['provider']}:{peer}:{f['providerLine']}  {f['target']}"
        )
        if f["kind"] == "retargeted":
            for move in f["changes"]:
                yield f"  {move['slot']}: {move['before']} -> {move['after']}"
        else:
            yield "  " + f["reason"]
    for gap in gaps[:20]:
        label = gap.get("agent", gap.get("caller"))
        yield f"  skipped {label}:{gap['module']}:{gap.get('line', '?')}  {gap['reason']}"
    if len(gaps) > 20:
        yield "More coverage gaps available with --json."
    yield "Direct calls only. Review both tips and run integration tests before merging."


def handoff(report, worker):
    """Produce a focused work list. Retain the inputs so a peer can verify revisions."""
    yield f"Branch Bind review for {worker}"
    if report["base"]:
        yield "Base " + report["base"]
        for name, tip in report["agents"].items():
            yield f"{name} {tip}"
    else:
        yield "Synthetic example"
    findings = [f for f in report["findings"] if worker in (f["caller"], f["provider"])]
    gaps = [
        g
        for g in report["gaps"]
        if worker in (g.get("agent"), g.get("caller"), g.get("provider"))
    ]
    yield (
        f"All agents | Checked pairs: {report['evaluatedPairs']} | Findings: {len(report['findings'])} | "
        f"Gaps: {len(report['gaps'])}"
    )
    yield f"Assigned review | Findings: {len(findings)} | Gaps: {len(gaps)}"
    if not report["evaluatedPairs"]:
        yield "No eligible pairs. Verify the import root and inspect manually."
    for f in findings:
        caller = report["paths"][f["module"]]
        provider = report["paths"][f["target"].rpartition(".")[0]]
        yield ""
        yield f"{f['caller']} {caller}:{f['line']} -> {f['provider']} {provider}:{f['providerLine']}"
        yield f"{f['target']} {f['callerSignature']} -> {f['providerSignature']}"
        if f["kind"] == "rejected":
            yield "Rejected by the new signature: " + f["reason"]
        else:
            for change in f["changes"]:
                yield f"{change['slot']}: {change['before']} -> {change['after']}"
        if worker == f["caller"]:
            yield "Check the intended inputs with the provider. Cover the call with a test."
        else:
            yield "Confirm the public contract with the caller. Test the previous call shape."
    for g in gaps:
        yield f"Review manually: {g.get('agent', g.get('caller'))} {g['module']}:{g.get('line', '?')} {g['reason']}"
    yield "Recheck the revised tips and run integration tests. Do not infer merge safety."


def exit_status(report, ci, strict):
    if strict and (report["gaps"] or not report["evaluatedPairs"]):
        return 3
    return int((ci or strict) and bool(report["findings"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--base", help="common starting commit")
    parser.add_argument("--agent", action="append", default=[], metavar="NAME=REF")
    parser.add_argument(
        "--root", default="", help="import root relative to Git root (e.g. src)"
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument(
        "--handoff", metavar="NAME", help="write a focused review for one named agent"
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="like --ci, but exit 3 for gaps or zero checked pairs",
    )
    parser.add_argument("--ci", action="store_true", help="exit 1 on findings")
    args = parser.parse_args(argv)
    if args.demo:
        if args.base or args.agent or args.root or args.repo != ".":
            parser.error("--demo is standalone")
        report = demo()
    else:
        agents = {}
        for spec in args.agent:
            name, sep, ref = spec.partition("=")
            if not sep or name in agents:
                parser.error("use one --agent NAME=REF per worker with a unique name")
            agents[name] = ref
        if not args.base:
            parser.error("specify --base and --agent or use --demo")
        try:
            report = scan(args.repo, args.base, agents, args.root)
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            parser.error(str(exc))
    if args.handoff is not None:
        if args.handoff not in report["agents"]:
            parser.error("handoff name must match a scanned agent")
        print("\n".join(handoff(report, args.handoff)))
    elif args.json:
        print(json.dumps(report, indent=2))
    else:
        print("\n".join(describe(report)))
    return exit_status(report, args.ci, args.strict)


if __name__ == "__main__":
    sys.exit(main())
