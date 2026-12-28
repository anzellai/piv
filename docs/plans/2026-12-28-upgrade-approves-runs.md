# Let the upgrade job approve its own held runs

Type: feat

## Goal

Spike S6 showed that an upgrade pull request opened by the weekly job does not merge without a
person. This change lets the job finish the upgrade by itself.

## Facts

- On anzellai/piv-spike, the job opened pull request #2 and turned on auto-merge. Its manual
  `piv/validate` run on the branch passed, but GitHub held the pull request's own run with
  `action_required`. That held run is the newest Actions result for the commit, so the merge
  stayed blocked. Proof: `gh run list -R anzellai/piv-spike --branch piv/upgrade`.
- After the held run was approved through the API, it passed and auto-merge merged #2.
- On anzellai/piv-spike-private, a job using only the built-in token with `actions: write`
  approved the held run with `POST /repos/{repo}/actions/runs/{id}/approve`. The run passed and
  auto-merge merged #7. Proof: `gh pr view 7 -R anzellai/piv-spike-private`.

## Design

1. After it opens the pull request, `upgrade-pr` looks for runs of its branch with status
   `action_required`, for up to two minutes. It approves each one.
2. Those runs execute the branch's workflow files. The job never changes a workflow file, so
   they equal the default branch's workflows. That covers `piv.yml` and the repository's own
   test workflows.
3. When it finds no held run, it falls back to starting `piv.yml` and `[test] workflows` by hand,
   as before.

## Risks and rollback

- Approval runs only workflows that already run on every pull request. No deploy workflow is
  started by hand.
- Rollback: revert the merge.

## Tests

- `test_upgrade_pr_approves_its_held_runs` and `test_upgrade_pr_starts_only_named_workflows`.

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, a drifted scratch repository catches up with no agent and no approval by
  hand. Proof: the upgrade pull request URL and its merge time in the progress log.

## Progress log

- 2026-12-28: written after S6 on both scratch repositories.
