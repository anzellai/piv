"""`piv adopt`: bring a repository to the current contract from any start.

The start can be nothing, PIV 1.1 (the `.piv/` folder and a pinned reusable workflow) or an
older 1.x contract. Every step is safe to repeat. The result depends only on piv.toml and the
repository's own text, so two agents get the same files.
"""

import datetime
import os
import re

from . import CONTRACT
from . import config as config_mod
from . import render

OLD_11 = [".piv/PIV.md", ".piv"]
OLD_11_SHIM = ".github/workflows/piv.yml"


def _read(root: str, path: str) -> str | None:
    p = os.path.join(root, path)
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def _from_11(text: str | None) -> config_mod.Settings:
    """Carry the 1.1 settings that still mean something: the title limit and R2 paths."""
    import tomllib
    s = config_mod.Settings()
    if not text:
        return s
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return s
    tm = (data.get("checks") or {}).get("title_max")
    if isinstance(tm, int) and 50 <= tm <= 200:
        s.title_max = tm
    r2 = (data.get("tier") or {}).get("r2") or []
    s.high_risk = [p for p in r2 if isinstance(p, str)]
    return s


def is_11(root: str) -> bool:
    if os.path.isdir(os.path.join(root, ".piv")):
        return True
    text = _read(root, "piv.toml") or ""
    return "[tier]" in text or "[review]" in text


def current_settings(root: str) -> config_mod.Settings:
    text = _read(root, config_mod.PATH)
    if is_11(root):
        return _from_11(text)
    return config_mod.parse(text)


def _default_branch(root: str) -> str:
    head = os.path.join(root, ".git", "refs", "remotes", "origin", "HEAD")
    if os.path.isfile(head):
        with open(head, encoding="utf-8") as fh:
            m = re.match(r"ref: refs/remotes/origin/(.+)", fh.read().strip())
            if m:
                return m.group(1)
    return "main"


def _detect_host(root: str) -> str:
    if os.path.isfile(os.path.join(root, ".gitlab-ci.yml")) and not os.path.isdir(
            os.path.join(root, ".github", "workflows")):
        return "gitlab"
    cfg = _read(root, ".git/config") or ""
    return "gitlab" if "gitlab" in cfg and "github.com" not in cfg else "github"


def plan(root: str, today: datetime.date | None = None) -> tuple[dict[str, str | None], config_mod.Settings, list[str]]:
    """The writes adoption needs: path -> new text, or None to delete. Also notes for the agent."""
    today = today or datetime.date.today()
    notes: list[str] = []
    fresh = not os.path.isfile(os.path.join(root, config_mod.PATH))
    old11 = is_11(root)
    s = current_settings(root)
    if fresh or old11:
        s.host = _detect_host(root)
        s.branch = _default_branch(root)
    s.contract = CONTRACT
    writes: dict[str, str | None] = {}

    if old11:
        notes.append("migrated from PIV 1.1: removed .piv/, kept title_max and R2 paths as high_risk")
        for dirpath, _dirs, files in os.walk(os.path.join(root, ".piv")):
            for f in files:
                writes[os.path.relpath(os.path.join(dirpath, f), root)] = None

    # Stages a repository does not have yet get an expiring exception, listed for the agent.
    if fresh or old11:
        expiry = today + datetime.timedelta(days=90)
        for key, cmd in (("results.logic", s.test_logic), ("results.behaviour", s.test_behaviour)):
            if not cmd and not any(e.rule == key for e in s.exceptions):
                s.exceptions.append(config_mod.Exception_(
                    key, "no tests of this kind yet at adoption", expiry))
                notes.append(f"set [test] in piv.toml; {key} is excepted until {expiry}")

    writes[config_mod.PATH] = config_mod.dump(s)
    agents = _read(root, "AGENTS.md")
    claude = _read(root, "CLAUDE.md")
    writes["AGENTS.md"] = render.agents(agents, s)
    # Claude Code reads AGENTS.md only through an import in CLAUDE.md. Its own text stays.
    writes["CLAUDE.md"] = render.claude(claude)
    path, text = render.shim(s)
    writes[path] = text
    if s.host == "gitlab":
        ci = _read(root, ".gitlab-ci.yml")
        if ci is None:
            writes[".gitlab-ci.yml"] = "include:\n  " + render.GITLAB_INCLUDE + "\n"
        elif render.GITLAB_INCLUDE not in ci:
            if re.search(r"^include:", ci, re.M):
                notes.append("add `" + render.GITLAB_INCLUDE + "` under include: in .gitlab-ci.yml")
            else:
                writes[".gitlab-ci.yml"] = "include:\n  " + render.GITLAB_INCLUDE + "\n\n" + ci
    # CI output never belongs in the repository.
    ignore = _read(root, ".gitignore")
    if ignore is None:
        writes[".gitignore"] = "piv-out/\n"
    elif not any(line.strip() in ("piv-out/", "piv-out", "/piv-out/", "/piv-out") for line in ignore.splitlines()):
        writes[".gitignore"] = ignore.rstrip("\n") + ("\n" if ignore.strip() else "") + "piv-out/\n"
    for path, name in render.LAYOUT.items():
        if not os.path.exists(os.path.join(root, path)):
            writes[path] = render.template(name)
    if not os.path.isdir(os.path.join(root, s.behaviour_dir)) and s.test_behaviour == "":
        notes.append(f"behaviour tests go in {s.behaviour_dir}/ when they exist")
    # Drop writes that change nothing.
    for p in list(writes):
        if writes[p] is not None and _read(root, p) == writes[p]:
            del writes[p]
    return writes, s, notes


def apply(root: str, writes: dict[str, str | None]) -> None:
    for path, text in sorted(writes.items()):
        full = os.path.join(root, path)
        if text is None:
            if os.path.isfile(full):
                os.remove(full)
            continue
        os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    gone = os.path.join(root, ".piv")
    if os.path.isdir(gone):
        for dirpath, dirs, files in os.walk(gone, topdown=False):
            if not files and not dirs:
                os.rmdir(dirpath)
