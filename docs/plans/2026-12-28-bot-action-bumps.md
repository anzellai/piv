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

1. A change by a known bot whose every path is a lock file, or a workflow file where the change
   only moves existing pins, is a dependency update. It needs no plan and no review.
2. "Only moves existing pins" means: every changed line is a `uses: owner/repo[/path]@ref`
   line, every added line pins a full 40-character commit SHA, and within each diff hunk the
   n-th removed line and the n-th added line have the same indentation and the same action. A new or removed step, a different action, a tag or
   branch ref, a local `./` action or any other edit keeps the high-risk rule.
3. On GitHub the change also counts as a bot's only when GitHub records the pull request as
   opened by Dependabot or Renovate, and the push that started the run was the bot's own
   (`sender`). A person's push onto a bot's branch falls back to the normal rules. A git author
   name alone is not enough there.
4. The CI-config stage still runs zizmor and actionlint on the new pins.

## Risks and rollback

- Off GitHub, the bot check reads only the git author, which anyone who can push can set. That
  is the stated 1.2 limit (I23).
- A SHA that exists only in a fork of the same action repository resolves on GitHub. zizmor
  runs offline, so it does not catch that. On GitHub, only a pull request that Dependabot or
  Renovate opened gets the rule, and those bots take SHAs from the upstream repository.
- Rollback: revert the merge.

## Tests

- `test_bot_action_pin_bump_needs_nothing`, `test_bot_workflow_change_beyond_pins_needs_reviews`,
  `test_person_action_pin_bump_needs_reviews`, `test_bot_added_or_removed_step_needs_reviews`
  and `test_bot_pin_bumps_that_are_not_plain_sha_moves_need_reviews` (tag ref, other action,
  reusable workflow swap), `test_bot_swap_between_steps_needs_reviews` and
  `test_bot_rule_on_github_needs_a_bot_opened_pull_request` (including a person's push onto a
  bot's pull request).

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- The rule accepts a realistic Dependabot actions update. Proof:
  `test_a_real_shaped_dependabot_actions_update_qualifies`, a fixture shaped like a real update
  (two jobs, comments after pins, an unchanged `with:` block, two files).

## Progress log

- 2026-12-28: written after a fleet migration design review.
- 2026-12-28: design review said CHANGES: the first rule accepted any action and any ref. It now
  accepts only one-for-one moves to full SHAs. A sample Dependabot diff of nine bumps qualifies.
- 2026-12-28: design re-review said CHANGES: a swap between steps passed, and a spoofed author
  could bring a fork SHA. Pins now pair line by line, and on GitHub the pull request must be
  opened by the bot. The sample Dependabot pull request still qualifies with the paired rule.
- 2026-12-28: round 3 said CHANGES: a person could push onto a bot's pull request. The bot must
  now also be the run's sender. The sample check became a fixture test.
