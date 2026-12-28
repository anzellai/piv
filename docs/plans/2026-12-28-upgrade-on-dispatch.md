# Start the upgrade job by hand on the default branch

Type: feat

## Goal

Spike S6 must show a repository catching up with no agent. Today the upgrade job runs only on
the weekly schedule, so S6 waits up to a week. A manual run of the shim on the default branch
should also start it. The owner can then trigger an upgrade at any time. This must land before
any repository adopts 1.2, because later a shim change needs a new contract version.

## Facts

- The GitHub shim's `upgrade` job has `if: github.event_name == 'schedule'`. Proof:
  `src/piv/render.py`.
- The shim already allows `workflow_dispatch`. A manual run on the upgrade branch starts
  `piv/validate` there, so the new condition must not start `upgrade` on that branch.
- No repository holds a 1.2 shim yet. Proof: the fleet still requires `piv / rules`.

## Design

1. The `upgrade` job runs on `schedule`, or on `workflow_dispatch` when the ref is the
   repository's default branch from `piv.toml`.
2. Downloads also retry when a response body is cut short (`http.client.HTTPException`).
3. Tests: the rendered condition, a 404 tried once and a 503 tried four times, a cut body
   retried, and `host.detect` modes under GitHub push and dispatch variables.

## Risks and rollback

- Anyone who can start a workflow can start the upgrade job. That is the owner alone, and the
  job only writes `piv adopt` output.
- Rollback: revert the merge before any repository adopts 1.2.

## Tests

- `PIV_REQUIRE_SCANNERS=1 python3 -I -m unittest discover -s tests -p 'test_*.py' -t .`

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, `publish` is green and `dist` holds the merge build. Proof:
  `gh run list --branch main` and `v1/SOURCE` on `dist`.

## Progress log

- 2026-12-28: written after #7.
- 2026-12-28: design review said APPROVE. Added from its findings: the condition tests
  `github.ref == 'refs/heads/<branch>'`, so a tag of the same name cannot start the job, and a
  `piv-upgrade` concurrency group stops a scheduled and a manual run from racing. The proof of
  the goal is S6 on the scratch repositories right after this merge. When the shim itself must
  change, the job still only warns, as the 1.2 plan states (I6).
