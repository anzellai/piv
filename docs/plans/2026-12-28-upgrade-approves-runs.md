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

1. After it opens the pull request, `upgrade-pr` lists held runs by the exact commit it pushed
   (`?head_sha=<sha>&status=action_required`). It approves a run only when its event is
   `pull_request`, its head commit is that commit and its head repository is this repository.
   A fork's pull request from a branch of the same name is never approved.
2. It polls every 10 seconds for up to two minutes. After the first approval it keeps polling
   until three polls in a row find nothing new, so runs held later are approved too.
3. Those runs execute the workflow files of the pushed commit. The job never changes a workflow
   file, so they equal the default branch's workflows. That covers `piv.yml` and the
   repository's own test workflows.
4. When no run was approved, for example because the approval call failed, it falls back to
   starting `piv.yml` and `[test] workflows` by hand, as before.

## Risks and rollback

- Approval runs only workflows that already run on every pull request. No deploy workflow is
  started by hand.
- Rollback: revert the merge.

## Tests

- `test_upgrade_pr_approves_its_held_runs`: of four held runs, only this repository's
  `pull_request` run of the pushed commit is approved. A fork run, a `pull_request_target` run
  and a run of another commit are not.
- `test_upgrade_pr_starts_only_named_workflows`: with no held run, the fallback starts only
  `piv.yml` and `[test] workflows`.

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, a drifted scratch repository catches up with no agent and no approval by
  hand. Proof: `gh pr view <n> -R <scratch> --json mergedAt,mergedBy` shows a merge by
  `app/github-actions`, and `gh api repos/<scratch>/actions/runs/<id> --jq .triggering_actor.login`
  on the pull request run shows `github-actions[bot]`.

## Progress log

- 2026-12-28: written after S6 on both scratch repositories.
- 2026-12-28: design review said CHANGES: matching by branch name could approve a fork's run.
  Now matched by commit, repository and event, with later held runs caught too.
- 2026-12-28: design re-review said APPROVE. A pull request run uses the merge ref of the pushed
  commit, which is still this repository's committed code. An approval on the last poll ends
  the loop inside the two-minute cap.
