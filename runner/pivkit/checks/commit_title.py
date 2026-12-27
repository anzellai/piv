import re

from . import Finding, check

TYPES = "feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert"
TITLE_RE = re.compile(rf"^(?:{TYPES})(?:\([a-z0-9][a-z0-9._/-]*\))?!?: \S.*$")
GIT_REVERT_RE = re.compile(r'^Revert ".+"$')
SQUASH_SUFFIX_RE = re.compile(r" \(#\d+\)$")


def problem(title: str, max_len: int) -> str | None:
    if GIT_REVERT_RE.match(title):
        return None
    # A squash merge adds ` (#123)` to the pull request title. It does not count.
    title = SQUASH_SUFFIX_RE.sub("", title)
    if len(title) > max_len:
        return f"title is {len(title)} characters, the limit is {max_len}"
    if not TITLE_RE.match(title):
        return "title is not a Conventional Commits title such as `fix(parser): handle tabs`"
    if title.endswith("."):
        return "title ends with a full stop"
    return None


@check("commit-title")
def run(ctx):
    findings = []
    for c in ctx.commits():
        if len(c.parents) > 1:
            continue
        title = c.message.split("\n", 1)[0]
        p = problem(title, ctx.cfg.title_max)
        if p:
            findings.append(Finding("commit-title", f"commit {c.sha[:12]}: {p}"))
    if ctx.pr.number is not None:
        p = problem(ctx.pr.title, ctx.cfg.title_max)
        if p:
            findings.append(Finding("commit-title", f"pull request {p}"))
    return findings
