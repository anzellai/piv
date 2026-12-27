# Make the title limit a setting, 100 by default

## Goal

Raise the default commit and pull request title limit from 72 to 100 characters, and let a
repository set its own limit with `[checks] title_max`.

## Discovery facts

- The owner asked for a looser default on 2026-12-27, after seeing how Sky titles run.
- Recent titles over 72, 100 and 120 characters, from
  `git log origin/main -200 --format=%s | awk '{print length}'` in each clone:
  - sky: 37, 16 and 4 of 62.
  - kite: 43, 17 and 8 of 91.
  - sky-lang.org: 10, 0 and 0 of 100.
  - sky-cve-watch: 8, 3 and 1 of 90.
- The check judges only the commits of a pull request and its title, never older history.
  Command: `grep -n "ctx.commits\|ctx.pr.title" runner/pivkit/checks/commit_title.py`.
- No repository has adopted the kit on its default branch yet, apart from the scratch repository.

## Consumers and blast radius

Every adopting repository. The change only makes the check looser by default. The kit itself
keeps 72 through its own `piv.toml`.

## Reversibility and rollout

A revert restores the fixed 72 limit. Rollout:

1. Merge with `piv merge`.
2. Tag `v1.0.1` on the merge commit. The owner asked for the work end to end in chat on
   2026-12-27.
3. Repin the open adoption pull requests to `v1.0.1`, with the `.piv/PIV.md` copy of that tag.

## Threat model

1. A pull request raises its own limit. Defence: `piv.toml` is read from the base tip and is
   R2, so a raised limit applies only after a reviewed merge.
2. A repository sets a limit that turns the check off. Defence: the value must be a whole
   number from 50 to 200, or the settings fail to load.

## Spikes

None.

## Pre-mortem

- A consumer pinned to `v1.0.0` keeps 72 until it moves to `v1.0.1`. Only the scratch
  repository is pinned to it, and it will be deleted.

## Trade-offs with cost

- 120 by default would flag almost no title, so the check would mean little.
- A fixed 100 with no setting would stop the kit itself from keeping 72.

## Slices

1. `DEFAULT_TITLE_MAX = 100` and `[checks] title_max` in `config.py`. `commit-title` reads it.
   The template, `PIV.md` and the kit's own `piv.toml` (72) follow.

## Done criteria

1. `python3 -I runner/piv selftest` exits 0, with the fixtures `commit-title-fail-too-long`,
   `commit-title-pass-repo-limit`, `commit-title-fail-repo-limit`,
   `commit-title-pass-squash-suffix` and `tier-fail-config-bad-title-max`.
2. `gh pr checks <n> -R anzellai/piv --required` exits 0, after the records are posted.

## Progress log

- 2026-12-27: plan written.
