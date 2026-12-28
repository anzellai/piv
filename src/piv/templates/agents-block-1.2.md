<!-- piv:begin contract={{CONTRACT}} -->
## PIV

This repository follows PIV {{CONTRACT}}: plan, implement, validate. These rules are mandatory.
`piv` is the checker. Get it with:
`curl -fsSLo piv.pyz https://raw.githubusercontent.com/anzellai/piv/dist/v1/piv.pyz`
Run it with `python3 -I piv.pyz <command>`. `piv.pyz` is never committed.

Before the first commit of a task:
1. Run `python3 -I piv.pyz adopt --check`. If it reports drift, run `python3 -I piv.pyz adopt`
   and commit the result as `chore(piv): upgrade to contract <version>`.
2. Pick the change type from the commit subject. `piv` raises it from the diff when needed.

| Type | Plan in `docs/plans/` | Reviews |
|---|---|---|
| `docs`, `deps` from a bot | no | none |
| `fix`, `ci`, `build`, `chore`, `test`, `style` | no | final |
| `feat`, `refactor`, `perf`, more than 400 lines, CI, deploy, auth or `piv.toml` paths | yes | design and final |
| any type with `!` | yes, plus a record in `docs/decisions/` | design and final |

The loop:
1. Plan: write `docs/plans/YYYY-MM-DD-slug.md` from `python3 -I piv.pyz guide plan`.
2. Design review: a fresh agent reads only the plan. On APPROVE, run
   `python3 -I piv.pyz record design <plan path>`. On CHANGES, revise and ask again, at most 3 rounds.
3. Implement: test first. Logic tests run with {{TEST_LOGIC}}. Behaviour tests live in
   `{{BEHAVIOUR_DIR}}` and run with {{TEST_BEHAVIOUR}}.
4. Validate: run `python3 -I piv.pyz validate` until it passes.
5. Final review: a fresh agent reads only the diff. On DONE, run `python3 -I piv.pyz record final`
   as the last commit. Any later commit needs a new final review.
6. Merge only when `piv/validate` is green on the host.

Commit subjects follow Conventional Commits, at most {{TITLE_MAX}} characters.
Details: `python3 -I piv.pyz guide`.
<!-- piv:end -->
