# Change types

The type is the Conventional Commit type of the commit subjects. The highest one counts.
`piv` also computes a floor from the diff, and the higher of the two applies.

| Type | Plan | Reviews |
|---|---|---|
| `docs`, `deps` from Dependabot or Renovate | no | none |
| `fix`, `ci`, `build`, `chore`, `test`, `style`, `revert` | no | final |
| `feat`, `refactor`, `perf` | yes | design and final |
| any type with `!` or `BREAKING CHANGE:` | yes, plus `docs/decisions/` | design and final |

The floor from the diff:
- A non-docs file makes the change at least final-review level. `AGENTS.md`, `CLAUDE.md`
  and `piv.toml` are not docs.
- More than 400 changed lines need a plan and both reviews.
- CI, deploy, Docker, auth, secrets, infrastructure, `piv.toml` and `[paths] high_risk` paths
  need a plan and both reviews.
- A pull request that is exactly the output of `piv adopt` needs no review.

Evidence, reported as warnings: a fix should change a test. A feature should change behaviour
tests.
