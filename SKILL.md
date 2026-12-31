---
name: branch-bind
description: Review committed Python changes across parallel coding agents or Git worktrees before integration. Use to find direct calls that silently bind to different parameters or fail after another branch changes a function signature. Produce focused handoffs and report coverage gaps.
license: MIT
---

# Review calls across branches

Use the sibling `branch_bind.py` with Python 3.11+ and a recent Git. Resolve the script relative to this file. Run with isolated imports. No package installation or network fetch is required for a local repository with complete objects.

## Establish scope

Identify the shared starting commit, two to eight distinct committed worker tips and the Python import root. Prefer full commit IDs when available. Keep human-readable worker labels separate from their refs. State that local uncommitted edits are excluded. If the inputs are unclear, clarify the base or scope before drawing conclusions. Never change or fetch branches to satisfy a scan.

## Compare

Replace the sample path, names, refs and source root with the agreed inputs. Omit the root option for imports resolved from the repository top level.

```sh
python -I branch_bind.py --repo /path/to/repo --base main --agent api=feature/api --agent client=feature/checkout --root src --json --strict
```

Inspect the JSON even with a nonzero result. Status 1 means findings, 2 indicates an invalid invocation or unavailable inputs, and 3 means incomplete coverage or no eligible pairs. Status 3 takes precedence over findings. An exit of 0 does not prove merge safety.

1. Record the base, resolved worker tips, evaluatedPairs, findings and gaps. Stop on an input error and explain the missing input.
2. For a retargeted call, cite the two source paths and lines, slot, old parameter and new parameter. Review the intended meaning before proposing a change. A rename can be deliberate.
3. For a rejected call, report the binding error and identify the contract the two workers need to agree on. Do not assume an implementation fix.
4. For each gap, record the missing evidence or unsupported construct. Check unsupported dynamic patterns manually when in scope. Never convert an unknown check into a pass.
5. Rerun with the same resolved commits and `--handoff client` instead of `--json` for a focused work list. Keep the report local. Share it with another party only when authorized. It can reveal private paths, identifiers and commit IDs.

## Verify

After authorized changes, repeat the scan with the updated tips and the original base. Reproduce the issue with a specific test on the combined changes in an approved test environment. If integration tests cannot run, mark them unverified. Do not check out, merge, push, send messages or edit code as part of a review alone.

## Offline exercise

Run `python -I branch_bind.py --demo --strict`. Expect status 3, four checked pairs, two retargeted calls, one rejected call and one gap. The first input moves from amount to currency. The control using both names stays stable. Run `python -I branch_bind.py --demo --handoff stock` and confirm it includes the move from `**options[region]` to `region` without a checkout finding. This exercise checks the tool and the reading of its report. Evaluate agent performance separately using unseen changes.
