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

1. `upgrade-pr` lists this repository's pull requests from `piv/upgrade`, open and closed. A
   fork's pull request of the same name is ignored. When the lookup fails, it changes nothing.
2. When one of them is open, it waits.
3. When none is open and the branch exists, it deletes the branch only if its tip is exactly the
   head of a merged upgrade pull request. Then it opens a new upgrade pull request.
4. Any other `piv/upgrade` branch may be someone's work. The job leaves it, prints a warning
   and waits.

## Risks and rollback

- The job deletes only a branch whose tip is already merged. That loses no commit.
- Rollback: revert the merge.

## Tests

- `test_upgrade_pr_replaces_a_merged_leftover_branch`: the branch is rebuilt.
- `test_upgrade_pr_keeps_a_branch_that_is_not_a_merged_upgrade`: the branch survives.
- `test_upgrade_pr_waits_for_an_open_one_and_ignores_forks`.
- `test_upgrade_pr_does_nothing_when_the_lookup_fails`: the branch survives.

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, a manual run on piv-spike's `main` opens an upgrade pull request that merges
  with no person. Proof: `gh pr view <n> -R anzellai/piv-spike --json mergedBy`.

## Progress log

- 2026-12-28: written after the second S6 run on piv-spike.
- 2026-12-28: design review said CHANGES: a failed lookup could delete the branch. Fixed as above.
- 2026-12-28: design re-review said APPROVE. The job now reads the exact `refs/heads/piv/upgrade`
  ref and deletes it with a lease on the tip it read.
- 2026-12-28: final review said NOT DONE: the lease and the failed-lookup rule had no test that
  fails when they break. Both now have one, checked by removing each rule. A failed branch read
  also changes nothing.
