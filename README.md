# Branch Bind · Python call checks across parallel Git branches

**One agent swaps two Python parameters. A second agent adds a positional call. Git merges the files cleanly. Where does each argument go?**

[Try the interactive example](https://abdallah-mosulhy.github.io/branch-bind/) · [Single Python file](https://github.com/abdallah-mosulhy/branch-bind/releases/latest/download/branch_bind.py) · [Offline viewer](https://github.com/abdallah-mosulhy/branch-bind/releases/latest/download/branch-bind.html) · [Agent Skill](https://github.com/abdallah-mosulhy/branch-bind/releases/latest/download/branch-bind-skill.zip) · [العربية](README.ar.md) · [More examples](https://abdallah-mosulhy.github.io/kitfold-html/examples.html)

[![Inspect a Python argument conflict and filter the review by worker](walkthrough.gif)](https://abdallah-mosulhy.github.io/branch-bind/)

<details>
<summary>View the original still image</summary>

[![The first argument moves from amount to currency and the second moves from currency to amount.](preview.png)](https://abdallah-mosulhy.github.io/branch-bind/)

</details>

Branch Bind compares **2–8 local Git tips** against a shared starting commit. It pairs added or changed direct calls on one branch with signature edits on another, tests how Python binds the supplied slots, then gives each worker a review list. Use it with separate worktrees, multiple coding agents or ordinary feature branches.

## Try it in 30 seconds

Download [branch_bind.py](https://github.com/abdallah-mosulhy/branch-bind/releases/latest/download/branch_bind.py) and run it with Python 3.11+. The demo uses in-memory fixtures. There are no package dependencies or API keys.

```sh
python -I branch_bind.py --demo
python -I branch_bind.py --demo --handoff stock
```

In the demo the API branch changes `quote(amount, currency)` to `quote(currency, amount)`. The client branch adds the following calls.

| Client call | Combined behavior |
| --- | --- |
| `quote(20, "EUR")` | Both arguments still bind. The first now reaches currency |
| `quote(20, currency="EUR")` | Rejected. The first argument already supplied currency |
| `quote(amount=20, currency="EUR")` | Same bindings. Counted as checked |
| `quote(*values)` | Coverage gap. The unpacked values are unknown |

A third branch supplies `region` through a keyword. The API now gives it an explicit parameter instead of collecting it under `**options`. The demo totals **4 checked pairs, 3 findings and 1 gap**. These are synthetic examples. A retargeted argument is a review lead. A harmless parameter rename can produce the same signal.

## Review real branches

Use a trusted local repository with the needed commits and blobs available. Use a recent Git supporting `--no-lazy-fetch`. The tests ran on Git 2.56 and Python 3.13. Replace the example refs with local branch names or full commit IDs. Use a shared starting commit that is still an ancestor of every tip.

```sh
python -I branch_bind.py --repo . --base main --agent api=feat/pricing --agent client=feat/checkout
```

For imports such as `from shop.api import quote` with code under `src/shop/api.py`, pass `--root src`. Run from your repository's top-level directory or supply its path with `--repo`. Each name before `=` is your own short worker label.

```sh
python -I branch_bind.py --base main --agent api=feat/pricing --agent client=feat/checkout --root src --json > report.json
python -I branch_bind.py --base main --agent api=feat/pricing --agent client=feat/checkout --root src --handoff client
```

Open the [viewer](https://abdallah-mosulhy.github.io/branch-bind/), choose **Open JSON**, then filter by worker. **Save review** exports the selected items as plain text. Counts at the top always describe the complete scan. The CLI handoff also includes the original base and tip IDs, so a peer can check that the review is current. Neither tool contacts another agent.

The viewer accepts UTF-8 `branch-bind/1` JSON up to 5 MiB and 20,000 review items, with individual text fields up to 8,192 characters. It draws the first twelve movements per call and exports all movements for selected items. The [offline HTML](https://github.com/abdallah-mosulhy/branch-bind/releases/latest/download/branch-bind.html) works as a local file.

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Scan completed. Without policy flags, review the report even on success |
| 1 | `--ci` or `--strict` found retargeted or rejected calls |
| 2 | Usage, Git or input error |
| 3 | `--strict` found coverage gaps or zero checked pairs. This takes precedence over 1 |

`--json` and `--handoff NAME` are mutually exclusive. A handoff only filters the text. Status codes still reflect **all agents**. Strict mode can flag unrelated unsupported constructs in changed modules. A successful scan cannot establish that a merge is safe.

## What is compared

1. Resolve refs to immutable commits and verify ancestry. Read the trees and changed Python blobs with Git plumbing. The CLI does not fetch missing objects, check out branches, stage changes, create a merged tree or import project code.
2. Parse Python syntax with [ast](https://docs.python.org/3/library/ast.html). Compare direct calls as a multiset in each module. Moving the same call down a few lines does not create a new use. One extra copy does.
3. For each eligible caller and peer edit, construct signatures from parameter names, kinds and default presence. Bind placeholder slots with [inspect.Signature.bind](https://docs.python.org/3/library/inspect.html#inspect.Signature.bind). Positional-only names that also appear in keyword arguments are handled separately under [PEP 570](https://peps.python.org/pep-0570/).
4. Compare destinations. Report an error only if the shape bound on the caller's tip and fails against the peer signature. Otherwise list changed slots or count a stable pair.

Only the reports omit literal argument values and default expressions. Paths, commit IDs, names and parameter shapes can still be sensitive. Keep reports local and review exports before sharing. Use `-I` to isolate Python imports and run on trusted local repositories.

### Boundaries

- Committed tips only. Uncommitted edits, staged changes, untracked files and the eventual conflict resolution are outside the comparison.
- One Python import root. Use UTF-8 source with valid module names, top-level functions and direct imports. Module aliases, relative imports, positional-only and keyword-only slots, variadic parameters and ordinary direct calls inside methods are supported.
- Decorators, re-exports, nested and conditional definitions, local imports, wildcard imports, class and instance dispatch, dynamic rebinding, comprehensions, aliases through assignment, star expansion and removals may produce gaps or go undetected. If both branches change the same interface, inspect the overlap manually.
- No checking of return types, implementation changes, runtime defaults, annotations, argument values or business behavior. This is a pairwise comparison. Higher-order interactions need integration tests.
- Limits apply to changed content across the base and all tips. Up to 600 distinct blobs, 1 MiB each, 16 MiB combined. The Git trees themselves are listed in memory. A symlink ending in .py under the selected root stops the scan.

## Agent workflow

Extract the [skill ZIP](https://github.com/abdallah-mosulhy/branch-bind/releases/latest/download/branch-bind-skill.zip) into a supported agent's skills directory. Keep `branch-bind/` intact. See [SKILL.md](SKILL.md) for a calibration case. Try this request with your actual refs.

> Review the pricing and checkout branches against their shared starting commit using Branch Bind. Show which argument changed destination, prepare a separate review for the client and list any checks you could not complete. Leave both branches untouched.

## Reproduce the tests

```sh
python -B -m unittest
python -B build.py --check
python -B build.py --pack
```

The 29 tests include temporary Git histories where a clean text merge still changes argument bindings. A matrix compares 240 calls to three handwritten Python fixtures with the static predictions. The tests do not measure agent performance. Optionally run `node browser.cjs` with Playwright and local browsers. Use `CHROME_CHANNEL=chrome` for installed Chrome. The viewer was checked in Chrome 159, Firefox 153 and WebKit 26.5.

For broad API changes see [Griffe](https://mkdocstrings.github.io/griffe/). For wider worktree overlap detection see [Grove](https://github.com/NathanDrake2406/grove). Branch Bind concentrates on the exact cross-branch call and its individual parameter assignments.

[MIT license](LICENSE)

## Related tools

- [Delegate Latch](https://github.com/abdallah-mosulhy/delegate-latch) — Give one agent the task. See when another needs to review it again.
- [Worktree Wires](https://github.com/abdallah-mosulhy/worktree-wires) — Find the frontend connected to the wrong local backend.
