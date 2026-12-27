# Skip the managed method copy in the suppression check

## Goal

Let a repository adopt the kit without a false `scan-suppression` finding on `.piv/PIV.md`.

## Discovery facts

- The proof of `v0.9.0` on `anzellai/piv-spike-private` pull request 3 failed `piv / rules`.
  One finding was "added line turns a scanner off" on `.piv/PIV.md`. Command:
  `gh api repos/anzellai/piv-spike-private/check-runs/161313525439/annotations`.
- `PIV.md` names the gitleaks allow marker in its checks table, to explain the rule. Command:
  `grep -n 'gitleaks:[a]llow' PIV.md`.
- Every adoption adds `.piv/PIV.md`, so every adoption would fail the same way.
- `personal-mail` and `prose` pass on `PIV.md` today. Only `scan-suppression` needs the skip.
  Fixture: `prose-pass-managed-method-copy`, with `prose = true`.

## Consumers and blast radius

All 12 repositories that will adopt the kit. No repository has adopted it yet.

## Reversibility and rollout

A revert restores the old behaviour. Rollout:

1. Merge with `piv merge`.
2. Tag `v0.9.1` on the merge commit. The owner approved the proving and release tags in chat
   on 2026-12-27, and asked for the work end to end.
3. Move the pin of the scratch adoption pull request to `v0.9.1`. The managed files are
   unchanged since `v0.9.0`, so only the pin and its comment change. Command:
   `git diff --quiet v0.9.0 <merge sha> -- PIV.md templates/caller.yml templates/agents-block.md`.
4. Post its records and rerun `piv / rules`.
5. Tag `v1.0.0` on the same commit once the proof passes.
6. Change the scratch caller comment to `# v1.0.0`, with the same SHA. The highest tag on a
   commit wins, so `# v0.9.1` would no longer match. Post a final record for the new head and
   rerun `piv / rules`.

The runner reports version 1.0.0 under the proving tag. This is accepted, because the proving
tag and `v1.0.0` name the same commit.

## Threat model

1. A pull request hides a suppression inside `.piv/PIV.md`. Defence: the copy is skipped only
   while it equals the kit's own `PIV.md` byte for byte. Any other content is judged, and
   `managed-files` reports the difference too.
2. A repository relies on the skip for other files. Defence: the skip names one path only.
   The exact kit text at any other path is judged.
3. Mail addresses or prose faults reach the copy. Defence: `personal-mail` and `prose` do not
   skip the copy.

## Spikes

None. The failing run on pull request 3 is the evidence.

## Pre-mortem

- The skip could hide a real finding in the copy. It cannot, because an equal copy holds only
  the kit's reviewed text.
- A plan that quotes a suppression marker trips the check on its own pull request. Write the
  marker in a form that does not match, as this plan does.

## Trade-offs with cost

- Rewording `PIV.md` to avoid the literal markers would make the method harder to read.
- A per-repository exclude would need a step in every adoption. The skip needs none.

## Slices

1. `Context.skip_suppression_scan` skips excluded paths and the exact managed copy. Only
   `scan-suppression` uses it, and a unit test holds that. In the kit itself nothing is
   skipped, because there the method is the root `PIV.md`.
2. `templates/plan.md` warns against quoting a suppression marker literally.

## Done criteria

1. `python3 -I runner/piv selftest` exits 0, with the fixtures
   `scan-suppression-pass-managed-method-copy`, `scan-suppression-fail-edited-method-copy` and
   `scan-suppression-fail-method-copy-other-path`.
2. The kit CI is green. Command: `gh pr checks 3 -R anzellai/piv --required` shows every check
   as pass. The required `test` job runs `tests/mutants.py`, which exits 1 on any survivor.
3. Release criterion, after rollout step 6:
   `gh pr checks 3 -R anzellai/piv-spike-private --required` exits 0 with every check passing.

## Progress log

- 2026-12-27: design review round 3 said APPROVE (0/0/5). Final review round 3 said NOT DONE
  only for the missing records, with 4 minors. This commit adds the kit-self fixture and its
  mutant, so the guard has a failing test.
- 2026-12-27: design review round 2 said CHANGES (1 blocker, 1 major, 3 minors). Final review
  round 2 said DONE with minors. This revision adds rollout step 6, the managed-file command,
  the approval pointer, the prose fixture, the kit-self guard and the rename.

- 2026-12-27: design review said CHANGES (2 blockers, 3 majors, 3 minors). Final review said
  NOT DONE, for the same plan text. This revision drops the literal marker, narrows the skip to
  `scan-suppression`, adds the rollout steps and commands, and adds a fixture for another path.
- 2026-12-27: plan written after the `v0.9.0` proof found the false finding.
