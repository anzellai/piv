# The loop

1. Check: `python3 -I piv.pyz adopt --check`. Fix drift first with `piv adopt`.
2. Type: pick the change type. See `piv guide types`.
3. Plan, when the type needs one: write `docs/plans/YYYY-MM-DD-slug.md` from `piv guide plan`.
4. Design review: a fresh agent reads only the plan. APPROVE: `piv record design <plan>`.
   CHANGES: revise and ask a new fresh agent. After 3 rounds, ask the owner.
5. Implement, test first. A fix starts with a failing test. A feature starts with a failing
   behaviour test.
6. Validate: `python3 -I piv.pyz validate`. Fix every blocking finding.
7. Final review: a fresh agent reads only the diff. DONE: `piv record final` as the last commit.
8. Push. Merge only when `piv/validate` is green on the host.
9. A spike lives on a branch and never merges.
