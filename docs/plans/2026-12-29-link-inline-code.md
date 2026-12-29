# Skip inline code in the link check

Type: fix

## Goal

Fix #13. The `docs.link` check must not read text inside an inline code span as a link.

## Facts

- `stages.docs` skips fenced code blocks. It does not skip inline code spans.
- Sky's `CHANGELOG.md` quotes code such as `` `rt.Coerce[func(P) any](submit)` `` in prose.
  The check reads `(submit)` as a broken relative link.
- The check reads every line of a changed file. So any pull request that edits that file fails,
  even on lines it does not touch. This blocks the Sky release-prep pull request.
- Repositories fetch the newest channel build on every run. A merge to the kit `main` reaches
  every repository with no upgrade pull request.

## Design

1. Before the link search, `stages.docs` removes inline code spans from each line.
2. A span follows CommonMark: a run of N backticks opens it, and the next run of exactly N
   backticks closes it. An opening run with no closing run on the line is plain text, and the
   scan goes on just past that run.
3. Each span, from its opening run to its closing run, becomes one space. Brackets around it
   stay, so `` [`x`](missing.md) `` is still checked as a link. The space keeps
   `` [a]`x`(missing.md) `` from turning into a link.
4. Outside a span, a backtick after an odd number of backslashes is a literal backtick. It is
   not part of a run, so the run starts after it. Inside a span, a backslash is literal.
5. Fence detection runs first and is unchanged.
6. Spans that cross a line break stay out of scope. They are rare in prose.

## Risks and rollback

- A real link inside backticks is no longer checked. CommonMark does not render it as a link,
  so this matches what a reader sees.
- An old, separate bug: a prose line that starts with a triple-backtick inline span flips the
  fence state. This change does not touch it. A follow-up issue tracks it.
- A span that crosses a line break is read wrongly. Its closing run on the next line can pair
  with a later backtick there and hide a real link. This is rare.
- A span inside a link target, as in `` [a](foo`bar`.md) ``, hides that link from the check.
  This is rare.
- Rollback: revert the merge.

## Tests

- Both tests write `docs/b.md`, so a link to `b.md` resolves.
- `test_inline_code_is_not_a_link`: each of these lines passes.

```text
Use `rt.Coerce[func(P) any](submit)` here.
`![alt](url)`
`` a ` [b](missing.md) ``
`` x `[a](missing.md)`
[a]`x`(missing.md)
\``a [x](missing.md)`
\\`[x](missing.md)`
[`x`](b.md)
```

- `test_links_outside_code_are_still_checked`: each of these lines gives one finding.

```text
[`x`](missing.md)
`x``[y](missing.md)
`x` [y](missing.md)
\`a [x](missing.md) `b`
`a\` [x](missing.md) `
`a``b` [x](missing.md)
```

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, `dist` holds a build of the merge commit. Proof: `v1/SOURCE` on `dist`.
- Sky's `CHANGELOG.md` passes `piv validate` with the new build. Proof: a local run in a Sky
  clone.

## Progress log

- 2026-12-29: written for #13.
- 2026-12-29: design review said CHANGES. It asked to keep brackets around spans, to scan on
  after an unclosed run, to handle escapes and to test each case. All are now in the design.
- 2026-12-29: second design review said CHANGES. A deleted span could join `[a]` and `(x)`
  into a false link, so a span now becomes one space. It also asked for escape tests and a
  Risks line on spans across lines. All are added.
- 2026-12-29: third design review said APPROVE. Its nits are applied: the test lines sit in a
  code block, a test for a longer run inside a span is added, and Risks names spans inside a
  link target.
