# Prompt: plan

Use this prompt to write a plan for an R1 or R2 change.

---

You are planning a change. Do not write code yet.

1. Read `.piv/PIV.md` and `AGENTS.md`.
2. Discover. Collect facts from the live system: layout, real CI job names, settings and API
   behaviour. Record the command that proves each fact. Discovery is read-only.
3. Mark each assumption you could not prove as an open item. Say what it blocks.
4. Work out the tier from the paths you expect to change. Unknown is R1. The highest path wins.
5. Copy `templates/plan.md` to `docs/plans/<yyyy-mm-dd>-<slug>.md` and fill in every section.
   An R2 plan also fills in the threat model and the spikes.
6. Write each done criterion so a command can prove it. Name the command.
7. Split the work into slices. Each slice fits one commit or one pull request.
8. Write a pre-mortem. Assume the change failed in a month. Say why, and what stops it now.

Rules:

- Write plain short sentences. Use one fact per sentence and the active voice.
- Do not guess a job name, a setting or an API field. Read it.
- Do not change anything outside the plan file.

When the plan is done, say which tier it is. For R2, ask for a design review with
`prompts/design-review.md`.
