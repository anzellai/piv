# Isolate the tests from CI variables and retry scanner downloads

Type: fix

## Goal

The kit's `main` is red, so `publish` did not run after the merge of #6. Fix the test that fails
there, and make scanner downloads survive a dropped connection, before the fleet migrates.

## Facts

- `test_unrelated_history_fails_closed` passes on a pull request and fails on a push to
  `main`. Proof: the `ci` and `publish` runs for e345af9 show "'review.base' not found in []".
- The cause: on a push, the runner sets `GITHUB_ACTIONS`, `GITHUB_EVENT_NAME=push` and
  `GITHUB_REF_NAME=main`. `host.detect` then reads the test repository as the default branch,
  so the review stage does not run.
- One `test` run on #6 failed with "Connection reset by peer" while it fetched a scanner. A rerun
  passed. Repositories download the same scanners on every run.

## Design

1. `tests/test_v12.py` removes the CI host variables when it loads, so every test describes a
   local run on every host.
2. `tools.get` retries a failed download up to four times, with waits of 3, 6 and 12 seconds.
   A checksum mismatch is never retried.

## Risks and rollback

- A longer wait on a host that is really offline: at most about 21 seconds before the error.
- Rollback: revert the merge.

## Tests

- `test_a_reset_connection_is_retried` and `test_a_checksum_mismatch_is_not_retried`.
- The whole suite passes with `GITHUB_ACTIONS=true GITHUB_EVENT_NAME=push GITHUB_REF_NAME=main`
  set.

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, `ci` and `publish` are green on `main`, and `dist` holds a build of the merge
  commit. Proof: `gh run list --branch main` and `v1/SOURCE` on `dist`.

## Progress log

- 2026-12-28: written after e345af9 turned `main` red.
- 2026-12-28: design review said APPROVE. It corrected the offline risk: each attempt can wait
  for its timeout. The timeout is now 60 seconds, so the worst case is about 4 minutes 21
  seconds. A 4xx answer is not retried. The variable cleanup moved to `tests/__init__.py`, so
  every test module gets it.
