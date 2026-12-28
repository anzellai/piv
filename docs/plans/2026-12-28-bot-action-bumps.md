# Treat a bot's action pin bump as a dependency update

Type: fix

## Goal

Dependabot's GitHub Actions updates must pass `piv/validate` without a person, like its lock
file updates. Today they need a plan and both reviews, because they change workflow files.

## Facts

- `review.floor` gives level 0 to a bot change only when every path is a manifest or lock file.
  `.github/*` is high risk, so a workflow change needs a plan and both reviews. Proof:
  `src/piv/review.py`.
- A Dependabot actions update changes only `uses:` lines, each of the form
  `uses: owner/action@<sha> # <version>`. A sample bump checked during a fleet migration review
  had 18 changed lines, all of that form.
- An agent cannot add review commits to a Dependabot branch without breaking Dependabot's own
  rebases.

## Design

1. A change by a known bot whose every path is a lock file, or a workflow file where every
   changed line is a `uses:` reference with a `@` pin, is a dependency update. It needs no plan
   and no review.
2. Any other changed line in a workflow file keeps the high-risk rule.
3. The CI-config stage still runs zizmor and actionlint on the new pins.

## Risks and rollback

- The bot check reads the git author, which anyone who can push can set. That is the stated
  1.2 limit (I23). The diff is still limited to `uses:` pins, and zizmor still checks them.
- Rollback: revert the merge.

## Tests

- `test_bot_action_pin_bump_needs_nothing`, `test_bot_workflow_change_beyond_pins_needs_reviews`
  and `test_person_action_pin_bump_needs_reviews`.

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, a Dependabot actions bump on a 1.2 repository passes `piv/validate` once it
  has the 1.2 files. Proof: `gh pr checks <n> -R <repo>`.

## Progress log

- 2026-12-28: written after a fleet migration design review.
