# Leave site routes out of the link check

Type: feat

## Goal

A repository can mark Markdown files that are web site source. In those files, the
`docs.link` check does not read a link that starts with `/` as a repository path.

## Facts

- `stages.docs` reads a link that starts with `/` as a path from the repository root.
- Some repositories keep site pages in Markdown. A generator turns them into app pages. In
  those files, `/privacy` names an app route, not a file.
- One such repository has 7 route links in one FAQ file. Any change to that file fails
  `piv/validate`, because the check reads every line of a changed file.
- That repository checks its route links against its app routes in its own tests.
- `piv.toml` has no setting for this today. A dated `[[exception]]` fits a short gap, not a
  lasting fact.

## Design

1. `piv.toml` gains an optional `[paths] site` list of path patterns. `Settings` gains
   `site: list[str]`, parsed with `_list(..., "paths.site")`, and `SECTIONS["paths"]` becomes
   `{"high_risk", "site"}`. It matches through `review.match`, the same way as `high_risk`. So
   `*` also matches `/`, and a pattern is also tried against the file name alone.
2. In a file that matches `site`, a link whose target starts with `/` is skipped. Every other
   link in that file is still checked.
3. Files that do not match keep today's behaviour.
4. `config.dump` writes `site` under `[paths]`, right after `high_risk`, with a one-line
   comment. It writes it only when the list is not empty. So `piv adopt` writes the same
   `piv.toml` as before for every repository that does not set it.
5. The parser rejects a `site` value that is not a list of strings, like `high_risk`.
6. The adopt guide names the setting in one line, with its reach: `content/*` covers every
   file below `content/`, and `README.md` covers every file of that name.
7. No contract change. The key adds no rendered output, so no repository needs `piv adopt`.

Fact, not a step: `piv.toml` is already high risk, so a change that adds `site` needs a plan and
both reviews in that repository. That is right, because the setting weakens a check.

## Risks and rollback

- A real broken root link inside a site file is no longer caught by PIV. The repository's own
  tests own those links. The setting is opt-in per path.
- A broad pattern such as `*.md` turns the root-link check off in every Markdown file. The
  guide line names this reach.
- Any older `piv` rejects `site` as an unknown key. CI always takes the newest build, so this
  only hits a stale local copy. Fetch the newest build to fix it.
- Rollback: revert the merge. A repository that set `site` then fails to parse `piv.toml`, so
  it must drop the line first.

## Tests

- `test_site_root_links_are_skipped`: with `site = ["content/*"]`, `content/faq.md` and
  `content/sub/faq.md` holding `[p](/privacy)` and `[q](/privacy#x)` pass. `[g](missing.md)`
  in the same file still fails.
- `test_root_links_outside_site_are_checked`: the same `[p](/privacy)` in `docs/a.md` fails.
- `test_site_setting_round_trips`: parse then dump keeps `site`. A `piv.toml` without `site`
  dumps with no `site` line. `site = "content/*"` and `site = [1]` are rejected with an error
  that names `paths.site`.
- `test_adopt_keeps_site`: on an adopted repository without `site`, `adopt.plan` writes no
  `piv.toml`. After adding `site` and adopting, a second `adopt.plan` writes nothing, and
  `piv.toml` still parses with the same `site` list.

## Done criteria

- `test` and `piv/validate` are green on the pull request. Proof: `gh pr checks <number>`.
- After the merge, `dist` holds a build of the merge commit. Proof: `v1/SOURCE` on `dist`.

## Progress log

- 2026-12-29: written after a repository's site FAQ could not be edited.
- 2026-12-29: design review said CHANGES. The type is now `feat`, the plan names the
  `SECTIONS` and `Settings` edits, the matching reach is named, and tests cover nested files,
  anchors and adopt.
- 2026-12-29: second design review said APPROVE. Its nits are applied: the plan says where
  `dump` writes `site`, and the adopt and parse tests are concrete.
