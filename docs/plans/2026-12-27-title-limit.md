# Make the title limit a setting, 100 by default

## Goal

Raise the default commit and pull request title limit from 72 to 100 characters, and let a
repository set its own limit with `[checks] title_max`. Release it as `v1.1.0`.

## Discovery facts

- The owner asked for a looser default on 2026-12-27, after seeing how Sky titles run.
- Recent titles over 72, 100 and 120 characters, from
  `git log origin/main -<n> --format=%s | awk '{print length}'` in each clone:
  - sky, last 200 (62 exist): 37, 16 and 4.
  - kite, last 200 (91 exist): 43, 17 and 8.
  - sky-lang.org, last 100: 10, 0 and 0.
  - sky-cve-watch, last 200 (90 exist): 8, 3 and 1.
- The check judges only the commits of a pull request and its title, never older history.
  Command: `grep -n "ctx.commits\|ctx.pr.title" runner/pivkit/checks/commit_title.py`.
- No repository in the topic list has `.piv/PIV.md` on its default branch. Command: for each,
  `gh api repos/anzellai/<repo>/contents/.piv/PIV.md`. The scratch repository is the exception.
- One adoption pull request is open, anzellai/sky#508, pinned to `v1.0.0`. Command:
  `gh search prs --owner anzellai --state open "head:piv/adopt"`.

## Consumers and blast radius

Every adopting repository, and the open pull request anzellai/sky#508. The change only makes
the check looser by default. The kit itself keeps 72 through its own `piv.toml`.

## Reversibility and rollout

A revert restores the fixed 72 limit. Rollout:

1. Merge with `piv merge`.
2. Tag `v1.1.0` on the merge commit. The owner asked for this work end to end, in chat on
   2026-12-27.
3. Repin anzellai/sky#508 to `v1.1.0`. That means the caller SHA and comment, the `.piv/PIV.md`
   copy of that tag, and any text that cites 72.

## Threat model

1. A pull request raises its own limit. Defence: `piv.toml` is read from the base tip and is
   R2, so a raised limit applies only after a reviewed merge.
2. A repository sets a limit that turns the check off. Defence: the value must be a whole
   number from 50 to 200, or the settings fail to load.
3. A title of the form `Revert "..."` skips the check, at any length. This was true before and
   stays an accepted risk, because git writes those titles.

## Spikes

None.

## Pre-mortem

- A repository pinned to `v1.0.0` keeps 72 until it moves. That is the scratch repository,
  which will be deleted, and anzellai/sky#508, which is repinned before merge.
- A default written twice can drift. There is one constant, `DEFAULT_TITLE_MAX`, and the
  settings dataclass uses it.

## Trade-offs with cost

- 100 flags 16 to 19 percent of recent Sky and kite titles. 120 flags 6 to 9 percent. 100 is
  chosen because it still catches the long titles, and a repository can raise it.
- A fixed limit with no setting would stop the kit itself from keeping 72.
- This is a minor release, `v1.1.0`, because it adds a setting and changes a default.

## Slices

1. `DEFAULT_TITLE_MAX = 100` and `[checks] title_max` in `config.py`. `commit-title` reads it.
   The template, `PIV.md`, the kit's own `piv.toml` (72) and `VERSION` (1.1.0) follow.

## Done criteria

1. `python3 -I runner/piv selftest` exits 0, with the fixtures `commit-title-fail-too-long`,
   `commit-title-fail-default-with-config`, `commit-title-fail-head-raises-limit`,
   `commit-title-pass-repo-limit`, `commit-title-fail-repo-limit`,
   `commit-title-pass-squash-suffix` and the `tier-fail-config-*title-max*` fixtures.
2. `python3 -I tests/mutants.py` exits 0, in the required `test` job.
3. `gh pr checks 4 -R anzellai/piv --required` exits 0, after the records are posted.
4. After rollout: `gh api repos/anzellai/piv/git/matching-refs/tags/v1.1.0` resolves to the
   merge commit, and `gh pr diff 508 -R anzellai/sky` holds `# v1.1.0`.

## Progress log

- 2026-12-27: design review said CHANGES (1/2/7) and final review said NOT DONE. This revision
  uses one default, adds bound and default fixtures and mutants, names anzellai/sky#508, adds
  done criteria for the tag and the repin, and moves the release to `v1.1.0`.
- 2026-12-27: plan written.
