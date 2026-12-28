# Do not let a merged upgrade branch block the next upgrade

Type: fix

## Goal

The upgrade job must open a new upgrade pull request whenever the repository drifts and no
upgrade pull request is open.

## Facts

- After anzellai/piv-spike #2 merged, its branch `piv/upgrade` stayed on the remote. Proof:
  `git ls-remote --heads https://github.com/anzellai/piv-spike`.
- The next manual run on `main` printed "piv: piv/upgrade is still open" and opened nothing.
  Proof: run 52365388041, job `upgrade`.
- `upgrade-pr` treats an existing branch as an open pull request.

## Design

1. `upgrade-pr` asks for open pull requests from `piv/upgrade`. When one is open, it waits.
2. When none is open but the branch exists, it deletes the leftover branch and opens a new
   upgrade pull request.

## Risks and rollback

- Deleting `piv/upgrade` loses nothing: no pull request uses it, and the job recreates it from
  `piv adopt` output.
- Rollback: revert the merge.

## Tests

- `test_upgrade_pr_replaces_a_leftover_branch` and `test_upgrade_pr_waits_for_an_open_one`.

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, a manual run on piv-spike's `main` opens an upgrade pull request that merges
  with no person. Proof: `gh pr view <n> -R anzellai/piv-spike --json mergedBy`.

## Progress log

- 2026-12-28: written after the second S6 run on piv-spike.
