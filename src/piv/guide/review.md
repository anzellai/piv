# Reviews

A reviewer is a fresh agent with no memory of the work. Give it only the plan or only the diff,
plus the prompt below. Never give it your own conclusion.

Design review prompt: "Review this plan for a PIV change. Check the goal, the facts, the design,
the risks and the tests. Reply APPROVE, or CHANGES with numbered blockers."

Final review prompt: "Review this diff against its plan. Check correctness, tests, security and
scope. Reply DONE, or CHANGES with numbered blockers."

How to start one:
- Claude Code: the Agent tool with a new general-purpose agent.
- Codex, Gemini CLI, Cursor and others: a new session or sub-agent with only that input.

Recording:
- `python3 -I piv.pyz record design docs/plans/<file>.md` after APPROVE. It adds an empty commit
  with `Piv-Review: design APPROVE plan=<path> sha256=<hash>`.
- `python3 -I piv.pyz record final` after DONE, as the last commit. It adds
  `Piv-Review: final DONE tree=<tree>`. A later commit makes it stale, except a clean merge from
  the base branch.
- Pass `--by "<agent and model>"` to name the reviewer.

Limit: the records prove that a review ran and what it read. Anyone who can push can write one.
They are a process check, not a security gate. Squash merges drop the empty commits from the
default branch. The pull request keeps them.
