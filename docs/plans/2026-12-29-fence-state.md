# Read code fences as CommonMark does

Type: fix

## Goal

Fix #14. The link check must treat a line as a code fence only when CommonMark reads it as one.

## Facts

- `stages.docs` flips its fence state on any line whose text starts with three backticks.
- A prose line that starts with an inline span, such as ```` ```x``` text ````, flips the
  state. The check then skips the real lines after it, or checks lines inside a real fence.
- A closing fence must use the same character as the opening fence, and be at least as long.
  Today a shorter or longer run of backticks always closes.
- Fences made of tildes (`~~~`) are not known today. Lines inside them are checked as prose.

## Design

1. A new helper `fence(line)` returns the fence character and run length, or nothing. A line
   opens a fence when, after leading spaces or tabs, it starts with three or more backticks or three
   or more tildes. For a backtick fence, the rest of the line must hold no backtick.
2. Inside a fence, a line closes it when, after leading spaces or tabs, it holds only a run of
   the same character, at least as long as the opening run, and then only spaces or tabs.
3. The opening line, the closing line and every line between are not checked for links.
4. Leading spaces and tabs stay unlimited, as today, so fences inside list items keep working.
5. A fence left open at the end of the file covers the rest of the file, as in CommonMark.

## Risks and rollback

- A fence indented four or more spaces outside a list is an indented code block in
  CommonMark. Both readings skip the lines, so links there are still not checked.
- Rollback: revert the merge.

## Tests

`test_fences_follow_commonmark`: each case is a whole file, with `missing.md` as a broken link.

```text
inline span then link:     ```x``` [a](missing.md)            -> 1 finding
backtick fence:            ``` / [a](missing.md) / ```          -> 0
tilde fence:               ~~~ / [a](missing.md) / ~~~          -> 0
short run does not close:  ```` / ``` / [a](missing.md) / ````  -> 0
other char does not close: ``` / ~~~ / [a](missing.md) / ```    -> 0
text after run no close:   ``` / ``` x / [a](missing.md) / ```  -> 0
after close is checked:    ``` / x / ``` / [a](missing.md)      -> 1, on line 4
unclosed fence:            ``` / [a](missing.md)                -> 0
info string allowed:       ```python / [a](missing.md) / ```    -> 0
indented in a list:        - x / "  ```" / [a](missing.md) / "  ```" -> 0
longer run closes:         ``` / x / ```` / [a](missing.md)     -> 1, on line 4
tilde info may hold `:     ~~~ `x` / [a](missing.md) / ~~~      -> 0
span line, then a fence:   ```x``` text / ``` / [a](missing.md) / ``` -> 0
tabs around a fence:       TAB``` / x / ```TAB / [a](missing.md) -> 1, on line 4
tilde fence closes:        ~~~ / x / ~~~ / [a](missing.md)      -> 1, on line 4
```

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, `dist` holds a build of the merge commit. Proof: `v1/SOURCE` on `dist`.
- #14 is closed by the pull request.

## Progress log

- 2026-12-29: written for #14.
- 2026-12-29: design review said APPROVE. Its nits are applied: tabs count as spaces around a
  fence, and four more cases are tested. A re-review approved that version and asked that the
  tab and tilde cases check the line after the closer. Both now do.
