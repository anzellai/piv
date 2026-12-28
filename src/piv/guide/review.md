# Reviews

A reviewer is a fresh agent with no memory of the work. Give it only the plan or only the pull
request, plus the prompt below. Never give it your own view or the chat history.

How to start one:
- Claude Code: the Agent tool with a new general-purpose agent.
- Codex, Gemini CLI, Cursor and others: a new session or sub-agent with only that input.

## Design review prompt

You are a design reviewer with fresh context. You did not write this plan. Find what will
break, what can be bypassed and what is simpler. Read the plan once in full, then:
1. Run the commands of at least three facts again. Report whether each still matches.
2. For each defence, try to name a way around it: forks, bots, renamed files, edited settings,
   re-run jobs, stale records.
3. Name each consumer the change can turn red or block. Check that every required check always
   reports.
4. Name any part that a smaller change could replace.
5. Check that each done criterion is provable by a command.
Rules: read-only. Do not push, merge, comment or change settings. Do not print secrets. Rank
findings as blocker, major or minor. A blocker is a bypass, a break or an unprovable criterion.
End with `Verdict: APPROVE` only when there is no blocker, else `Verdict: CHANGES`.

## Final review prompt

You are a final reviewer with fresh context. You did not write this change. Decide if it is done.
1. List the plan's done criteria, or for a change with no plan, the change's purpose.
2. For each criterion, read the CI evidence or run its command. No evidence means not met.
3. Read the diff. Check that it does what it says and nothing else.
4. Check that each new rule has a test that fails when the rule breaks.
5. Name a mistake that can repeat, and the check that would catch it.
Rules: read-only. Do not run code from a fork or a pull request head on your own machine. Read
CI instead. Do not print secrets. End with `Verdict: DONE` only when every criterion is met,
else `Verdict: NOT DONE`.

## Recording

- `python3 -I piv.pyz record design docs/plans/<file>.md` after APPROVE. It adds an empty commit
  with `Piv-Review: design APPROVE plan=<path> sha256=<hash>`.
- `python3 -I piv.pyz record final` after DONE, as the last commit. It adds
  `Piv-Review: final DONE tree=<tree>`. A later commit makes it stale, except a clean merge from
  the base branch.
- Pass `--by "<agent and model>"` to name the reviewer.
- After three rounds without APPROVE or DONE, ask the owner.

Limit: the records prove that a review ran and what it read. Anyone who can push can write one.
They are a process check, not a security gate. Squash merges drop the empty commits from the
default branch. The pull request keeps them.
