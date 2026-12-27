# Make the title limit a setting, 100 by default

## Goal

Raise the default commit and pull request title limit from 72 to 100 characters, and let a
repository set its own limit with `[checks] title_max`. Release it as `v1.1.0`.

## Discovery facts

- The owner asked for a looser default on 2026-12-27, after seeing how Sky titles run.
- Recent titles over 72, 100 and 120 characters, counted as the check counts, with a squash
  suffix ` (#n)` removed. Command, in each clone: `git log origin/main -<n> --format=%s`, then
  Python `len` after `re.sub(r' \(#\d+\)$', '', title)`:
  - sky, a shallow clone of 62 commits: 34, 14 and 1.
  - kite, 91 commits: 42, 16 and 8.
  - sky-lang.org, last 100: 10, 0 and 0.
  - sky-cve-watch, 90 commits: 8, 3 and 1.
- The check judges only the commits of a pull request and its title, never older history.
  Command: `grep -n "ctx.commits\|ctx.pr.title" runner/pivkit/checks/commit_title.py`.
- No repository in the topic list has `.piv/PIV.md` on its default branch. Command: for each
  repository from `gh search repos --topic piv --owner anzellai --owner JokerAces`,
  `gh api repos/<owner>/<repo>/contents/.piv/PIV.md`. The scratch repository is the exception.
- One adoption pull request is open, anzellai/sky#508, pinned to `v1.0.0`. It is a draft, so it
  cannot merge before the repin. Command:
  `gh search prs --owner anzellai --owner JokerAces --state open "head:piv/adopt"`.

## Consumers and blast radius

Every adopting repository, and the open pull request anzellai/sky#508. The change only makes
the check looser by default. The kit itself keeps 72 through its own `piv.toml`.

## Reversibility and rollout

A revert restores the fixed 72 limit. Rollout:

1. Merge with `piv merge`.
2. Tag `v1.1.0` on the merge commit. The owner asked for this work end to end, in chat on
   2026-12-27.
3. Right after the tag, repin anzellai/sky#508 to `v1.1.0`. That means the caller SHA and
   comment, the `.piv/PIV.md` copy of that tag, and any text that cites 72. Sky keeps the
   default of 100, as the owner chose. The repin changes the head tree, so #508 gets a new final
   record before it leaves draft.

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
  which will be deleted, and anzellai/sky#508, a draft that is repinned right after the tag.
- A default written twice can drift. There is one constant, `DEFAULT_TITLE_MAX`, and the
  settings dataclass uses it.

## Trade-offs with cost

- 100 flags 14 of 62 recent Sky titles (23 percent) and 16 of 91 kite titles (18 percent). 120
  flags 1 Sky title and 8 kite titles. 100 is chosen because it still catches the long titles,
  and a repository can raise it.
- Keeping 72 as the default, with Sky and kite raising their own, was weighed. The owner asked
  for a looser default for every repository.
- A fixed limit with no setting would stop the kit itself from keeping 72.
- This is a minor release, `v1.1.0`, because it adds a setting and changes a default.

## Slices

1. `DEFAULT_TITLE_MAX = 100` and `[checks] title_max` in `config.py`. `commit-title` reads it.
   The template, `PIV.md`, the kit's own `piv.toml` (72) and `VERSION` (1.1.0) follow.

## Done criteria

1. `python3 -I runner/piv selftest -v` exits 0 and prints `ok` for each `commit-title-*` and
   `tier-fail-config-*title-max*` fixture, including the edges at 49, 50 and 200.
2. `python3 -I tests/mutants.py` exits 0, in the required `test` job.
3. `gh pr checks 4 -R anzellai/piv --required` exits 0, after the records are posted.
4. After the tag: `test "$(gh api repos/anzellai/piv/commits/v1.1.0 --jq .sha)" =
   "$(gh pr view 4 -R anzellai/piv --json mergeCommit --jq .mergeCommit.oid)"` exits 0.
5. After the merge, the kit keeps 72: `git show origin/main:piv.toml | grep -x 'title_max = 72'`.
6. After the repin: `gh pr diff 508 -R anzellai/sky | grep -F 'piv.yml@<v1.1.0 sha> # v1.1.0'`
   matches, and `gh pr checks 508 -R anzellai/sky` shows `piv / rules` passing once its records
   are posted.

## Progress log

- 2026-12-27: design review round 2 said CHANGES (1/2/7). Final review round 2 said DONE with
  minors. This revision fixes the tag criterion, recounts the titles as the check counts,
  states the repin and re-review of anzellai/sky#508, and adds the bound edge fixtures.

- 2026-12-27: design review said CHANGES (1/2/7) and final review said NOT DONE. This revision
  uses one default, adds bound and default fixtures and mutants, names anzellai/sky#508, adds
  done criteria for the tag and the repin, and moves the release to `v1.1.0`.
- 2026-12-27: plan written.
