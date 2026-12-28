"""Change types, the computed floor and review records (commit trailers)."""

import fnmatch
import hashlib
import re

from . import adopt as adopt_mod
from . import config as config_mod
from .util import Finding, Git

SUBJECT = re.compile(r"^(?P<type>[a-z]+)(\((?P<scope>[^()\n]+)\))?(?P<bang>!)?: (?P<desc>\S.*)$")
TYPES = {"docs", "deps", "fix", "feat", "refactor", "perf", "ci", "build", "chore", "test",
         "style", "revert"}
# What each level needs. 0: nothing. 1: a final review. 2: a plan and both reviews.
# 3: as 2, plus a decision record.
LEVEL = {"docs": 0, "deps": 0, "style": 1, "test": 1, "fix": 1, "ci": 1, "build": 1, "chore": 1,
         "revert": 1, "feat": 2, "refactor": 2, "perf": 2}
NEEDS = {0: "nothing", 1: "a final review", 2: "a plan and both reviews",
         3: "a plan, a decision record and both reviews"}
TRAILER = re.compile(r"^Piv-Review: (?P<kind>design|final) (?P<verdict>APPROVE|DONE)(?P<rest>.*)$", re.M)
DOC_PATHS = ("*.md", "docs/*", "*.txt", "LICENSE*")
NOT_DOCS = ("AGENTS.md", "CLAUDE.md", ".claude/*", ".agents/*", "piv.toml")
LOCKS = ("Cargo.lock", "Cargo.toml", "package.json", "package-lock.json", "pnpm-lock.yaml",
         "yarn.lock", "bun.lock", "go.mod", "go.sum", "requirements*.txt", "poetry.lock",
         "uv.lock", "pyproject.toml", "Gemfile", "Gemfile.lock", "composer.json", "composer.lock",
         "mix.exs", "mix.lock", "elm.json", "sky.toml", "sky.lock", "pubspec.lock", "pubspec.yaml")
HIGH_RISK = (".github/*", ".gitlab-ci.yml", ".gitlab/*", "piv.toml", "*deploy*", "*Dockerfile*",
             "*auth*", "*secret*", "*.tf", "infra/*", "terraform/*", "k8s/*", "helm/*")
TEST_PATH = re.compile(r"(^|/)(tests?|spec|__tests__|e2e)(/|$)|(_test|\.test|\.spec|_spec)\.[a-z]+$|(^|/)test_[^/]+$")
BOTS = ("dependabot[bot]", "renovate[bot]")
BIG = 400


def match(path: str, patterns) -> bool:
    return any(fnmatch.fnmatchcase(path, p) or fnmatch.fnmatchcase(path.split("/")[-1], p)
               for p in patterns)


def plan_hash(text: str) -> str:
    """The plan text above `## Progress log`, so progress notes do not void an approval."""
    body = text.split("\n## Progress log", 1)[0].rstrip() + "\n"
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def declared(commits: list[dict]) -> tuple[int, str]:
    best, name = -1, "none"
    for c in commits:
        if len(c["parents"]) > 1 or (TRAILER.search(c["message"]) and c["subject"].startswith("chore(piv): review")):
            continue
        m = SUBJECT.match(c["subject"])
        if not m:
            continue
        level = LEVEL.get(m.group("type"), 1)
        if m.group("bang") or re.search(r"^BREAKING[ -]CHANGE: ", c["message"], re.M):
            level = 3
        if level > best:
            best, name = level, m.group("type") + ("!" if level == 3 else "")
    return max(best, 0), name


def is_upgrade(git: Git, base: str, head: str, changed: list[str], root: str) -> bool:
    """True when the change is exactly what `piv adopt` produces. It needs no review then."""
    import os
    import shutil
    import tempfile
    if not changed:
        return False
    # Only an upgrade from a 1.2 or later base is recomputed. A first adoption or a move from
    # 1.1 depends on the date and the clone, so it is an ordinary reviewed change.
    raw = git.show(base, config_mod.PATH)
    if raw is None or b"[tier]" in raw or b"[review]" in raw:
        return False
    tmp = tempfile.mkdtemp(prefix="piv-adopt-")
    try:
        work = os.path.join(tmp, "w")
        git("worktree", "add", "--detach", "--quiet", work, base)
        try:
            writes, _s, _n = adopt_mod.plan(work)
            if set(writes) != set(changed):
                return False
            for path, text in writes.items():
                now = git.show(head, path)
                if text is None:
                    if now is not None:
                        return False
                elif now is None or now.decode("utf-8", "replace") != text:
                    return False
            return True
        finally:
            git("worktree", "remove", "--force", work, check=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


USES = re.compile(r"^([-+])(\s*)(-\s+)?uses:\s+(?P<target>[\w.-]+/[\w./-]+)@(?P<ref>[\w.-]+)(\s+#.*)?$")
SHA = re.compile(r"^[0-9a-f]{40}$")


def _only_action_pins(git: Git, base: str, head: str, path: str) -> bool:
    """True when a workflow change only moves existing `uses:` pins to other full commit SHAs, as
    Dependabot's actions updates do. A new or removed step, a different action, a tag or branch
    ref, or any other edit keeps the high-risk rule."""
    workflow = path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml"))
    # A composite action's own `uses:` steps, as in .github/actions/<name>/action.yml.
    composite = path.startswith(".github/actions/") and path.rsplit("/", 1)[-1] in ("action.yml", "action.yaml")
    if not (workflow or composite):
        return False
    out = git.out("diff", "--no-renames", "--no-ext-diff", "--no-textconv", "-U0", f"{base}...{head}", "--", path)
    hunks: list[tuple[list, list]] = []
    for line in out.splitlines():
        if line.startswith("@@"):
            hunks.append(([], []))
            continue
        # File headers come before the first hunk. Inside a hunk every +/- line counts.
        if not hunks or line[:1] not in "+-":
            continue
        m = USES.match(line)
        if not m or m.group("target").startswith("./"):
            return False
        hunks[-1][0 if m.group(1) == "-" else 1].append(m)
    if not hunks:
        return False
    # Pair each removed line with the added line in the same place: the same indentation and
    # the same action. A swap between steps, or a new or removed step, fails.
    for removed, added in hunks:
        if len(removed) != len(added):
            return False
        for old, new in zip(removed, added):
            if (old.group(2), old.group(3), old.group("target")) != (new.group(2), new.group(3), new.group("target")):
                return False
            if not SHA.match(new.group("ref")):
                return False
    return True


FROM = re.compile(r"^([-+])FROM(?P<platform>\s+--platform=\S+)?\s+(?P<image>[\w./-]+)(:[\w.-]+)?"
                  r"@sha256:(?P<digest>[0-9a-f]{64})(?P<stage>\s+AS\s+\S+)?\s*$", re.I)


def _only_image_digests(git: Git, base: str, head: str, path: str) -> bool:
    """True when a Dockerfile change only moves `FROM image@sha256:` digests, as Dependabot's
    docker updates do. Each removed line pairs with the added line in the same place: the same
    image, platform and stage name. The tag may change. Any other edit keeps the high-risk rule."""
    if not match(path, ("Dockerfile", "*.Dockerfile", "Dockerfile.*", "Containerfile")):
        return False
    out = git.out("diff", "--no-renames", "--no-ext-diff", "--no-textconv", "-U0", f"{base}...{head}", "--", path)
    hunks: list[tuple[list, list]] = []
    for line in out.splitlines():
        if line.startswith("@@"):
            hunks.append(([], []))
            continue
        if not hunks or line[:1] not in "+-":
            continue
        m = FROM.match(line)
        if not m:
            return False
        hunks[-1][0 if m.group(1) == "-" else 1].append(m)
    if not hunks:
        return False
    for removed, added in hunks:
        if len(removed) != len(added):
            return False
        for old, new in zip(removed, added):
            if [old.group(k) for k in ("platform", "image", "stage")] != [new.group(k) for k in ("platform", "image", "stage")]:
                return False
    return True


def _bot_pull_request() -> bool | None:
    """On GitHub, whether the pull request was opened by a known bot, as GitHub records it.
    None off GitHub, where only the git author is known."""
    import json as _json
    import os as _os
    path = _os.environ.get("GITHUB_EVENT_PATH")
    if not _os.environ.get("GITHUB_ACTIONS") or not path or not _os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        pr = (_json.load(fh) or {}).get("pull_request")
    if not pr:
        return False
    # The bot must have opened the pull request and made the push that started this run. A
    # person's push onto a bot's branch falls back to the normal rules.
    with open(path, encoding="utf-8") as fh:
        sender = ((_json.load(fh) or {}).get("sender") or {}).get("login")
    return (pr.get("user") or {}).get("login") in BOTS and sender in BOTS


def floor(git: Git, base: str, head: str, s: config_mod.Settings, commits: list[dict]) -> tuple[int, list[str]]:
    """The level the diff itself needs, and why."""
    changes = git.changed(base, head)
    paths = [p for _st, p in changes]
    why: list[str] = []
    level = 0
    non_docs = [p for p in paths if not match(p, DOC_PATHS) or match(p, NOT_DOCS)]
    opened_by_bot = _bot_pull_request()
    bot = commits and all(c["author"] in BOTS for c in commits) and opened_by_bot is not False
    if bot and paths and all(match(p, LOCKS) or _only_action_pins(git, base, head, p)
                                 or _only_image_digests(git, base, head, p) for p in paths):
        return 0, ["dependency update from a bot"]
    if non_docs:
        level = 1
        why.append(f"changes non-docs paths such as {non_docs[0]}")
    risky = [p for p in paths if match(p, HIGH_RISK) or match(p, s.high_risk)]
    if risky:
        level = 2
        why.append(f"changes high-risk paths such as {risky[0]}")
    size = git.numstat(base, head)
    if size > BIG:
        level = 2
        why.append(f"changes {size} lines, more than {BIG}")
    return level, why


def records(git: Git, commits: list[dict], head: str) -> tuple[list[dict], list[dict]]:
    design, final = [], []
    for c in commits:
        for m in TRAILER.finditer(c["message"]):
            fields = dict(re.findall(r"(\w+)=(\S+)", m.group("rest")))
            item = {"sha": c["sha"], "fields": fields, "tree": c["tree"]}
            (design if m.group("kind") == "design" else final).append(item)
    return design, final


def final_ok(git: Git, rec: dict, head: str, base_tip: str | None) -> bool:
    want = rec["fields"].get("tree")
    if not want:
        return False
    if want == git.tree(head):
        return True
    # A clean merge from the base after the review keeps it valid, when git recomputes the tree.
    if base_tip:
        p = git("merge-tree", "--write-tree", rec["sha"], base_tip, check=False)
        if p.returncode == 0 and p.stdout.split("\n", 1)[0].strip() == git.tree(head):
            return True
    return False


def check(git: Git, base: str, head: str, s: config_mod.Settings, root: str,
          base_tip: str | None = None) -> list[Finding]:
    out: list[Finding] = []
    commits = git.commits(base, head)
    for c in commits:
        if len(c["parents"]) > 1:
            continue
        subj = c["subject"]
        # Bots choose their own subjects. The subject rules are for people.
        if c["author"] in BOTS:
            continue
        if not SUBJECT.match(subj):
            out.append(Finding("review", "subject", f"commit {c['sha'][:7]} subject is not a Conventional Commit: {subj[:80]!r}"))
        elif SUBJECT.match(subj).group("type") not in TYPES:
            out.append(Finding("review", "subject", f"commit {c['sha'][:7]} uses unknown type {SUBJECT.match(subj).group('type')!r}"))
        # Bot titles name packages and groups, so they can run long. The length rule is for people.
        if len(subj) > s.title_max and c["author"] not in BOTS:
            out.append(Finding("review", "subject-length", f"commit {c['sha'][:7]} subject has {len(subj)} characters, more than {s.title_max}"))
        if s.no_attribution and re.search(r"^(Co-Authored-By:.*(claude|anthropic|openai|copilot|gemini|cursor)|.*Generated with)", c["message"], re.M | re.I):
            out.append(Finding("review", "attribution", f"commit {c['sha'][:7]} carries an AI attribution line"))
    changed = [p for _st, p in git.changed(base, head)]
    if is_upgrade(git, base, head, changed, root):
        return out
    dec, dname = declared(commits)
    comp, why = floor(git, base, head, s, commits)
    level = max(dec, comp)
    if comp == 0 and why == ["dependency update from a bot"]:
        level = 0
    design, final = records(git, commits, head)
    reason = f"type {dname}" + (f"; the diff {', '.join(why)}" if why and comp >= dec else "")
    if level >= 2:
        plans = [p for p in changed if p.startswith("docs/plans/") and p.endswith(".md") and not p.endswith("README.md")]
        good = False
        for rec in design:
            path = rec["fields"].get("plan", "")
            text = git.show(head, path)
            if text is not None and rec["fields"].get("sha256") == plan_hash(text.decode("utf-8", "replace")):
                good = True
        if not plans and not design:
            out.append(Finding("review", "plan", f"needs {NEEDS[level]} ({reason}); no plan in docs/plans/ in this change"))
        elif not good:
            out.append(Finding("review", "design", f"needs a design review record for the plan as it is now ({reason}). Run `piv record design <plan>` after an APPROVE"))
    if level >= 3:
        if not any(p.startswith("docs/decisions/") and p.endswith(".md") for p in changed):
            out.append(Finding("review", "decision", "a breaking change needs a record in docs/decisions/"))
    if level >= 1:
        if not any(final_ok(git, r, head, base_tip) for r in final):
            stale = " (the last one is stale: commits came after it)" if final else ""
            out.append(Finding("review", "final", f"needs a final review record at the head ({reason}){stale}. Run `piv record final` after a DONE"))
    if dec == 1 and dname.rstrip("!") == "fix" and not any(TEST_PATH.search(p) for p in changed):
        out.append(Finding("review", "fix-test", "a fix should change or add a test", blocking=False))
    if dname.rstrip("!") == "feat" and not any(p.startswith(s.behaviour_dir + "/") or TEST_PATH.search(p) for p in changed):
        out.append(Finding("review", "feat-test", f"a feature should change behaviour tests in {s.behaviour_dir}/", blocking=False))
    return out
