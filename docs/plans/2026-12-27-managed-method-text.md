# Skip the managed method copy in text checks

## Goal

Let a repository adopt the kit without a false `scan-suppression` finding on `.piv/PIV.md`.

## Discovery facts

- The proof of `v0.9.0` on `anzellai/piv-spike-private` pull request 3 failed `piv / rules`.
  One finding was "added line turns a scanner off" on `.piv/PIV.md`.
- `PIV.md` names `gitleaks:allow` in its checks table to explain the rule. Command:
  `grep -n gitleaks:allow PIV.md`.
- Every adoption adds `.piv/PIV.md`, so every adoption would fail the same way.
- The same text checks, `personal-mail` and `prose`, read the same added lines.

## Consumers and blast radius

All 12 repositories that will adopt the kit. No repository has adopted it yet.

## Reversibility and rollout

A revert restores the old behaviour. The fix ships as proving tag `v0.9.1`. `v1.0.0` goes on
the same commit once the proof passes.

## Threat model

1. A pull request hides a suppression inside `.piv/PIV.md`. Defence: the copy is skipped only
   while it equals the kit's own `PIV.md` byte for byte. Any other content is judged, and
   `managed-files` reports the difference too.
2. A repository relies on the skip for other files. Defence: the skip names one path only.

## Spikes

None. The failing run on pull request 3 is the evidence.

## Pre-mortem

- The skip could hide a real finding in the copy. It cannot, because an equal copy holds only
  the kit's reviewed text.

## Trade-offs with cost

- Rewording `PIV.md` to avoid the literal markers would make the method harder to read.
- A per-repository exclude would need a step in every adoption. The skip needs none.

## Slices

1. `Context.skip_text` skips excluded paths and the exact managed copy. The three text checks
   use it.

## Done criteria

1. `python3 -I runner/piv selftest` exits 0, with the fixtures
   `scan-suppression-pass-managed-method-copy` and `scan-suppression-fail-edited-method-copy`.
2. The kit CI is green, with `mutants: ... 0 problem(s)`.
3. After `v0.9.1`, `piv / rules` passes on the scratch adoption pull request once its records
   are posted.

## Progress log

- 2026-12-27: plan written after the `v0.9.0` proof found the false finding.
