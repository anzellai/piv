"""`conform`: the repository holds the PIV contract exactly. This is what makes repositories alike."""

import datetime
import os
import re

from . import CONTRACT, FLOOR, KIT_REPO, contract_key
from . import config as config_mod
from . import render
from .util import Finding, PivError


def _read(root: str, path: str) -> str | None:
    full = os.path.join(root, path)
    if not os.path.isfile(full):
        return None
    with open(full, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _slug(root: str) -> str:
    slug = os.environ.get("GITHUB_REPOSITORY") or os.environ.get("CI_PROJECT_PATH")
    if slug:
        return slug
    cfg = _read(root, ".git/config") or ""
    m = re.search(r"url = \S*?[:/]([\w.-]+/[\w.-]+?)(\.git)?$", cfg, re.M)
    return m.group(1) if m else ""


def check(root: str, head: config_mod.Settings | None, base: config_mod.Settings | None,
          today: datetime.date | None = None) -> list[Finding]:
    today = today or datetime.date.today()
    out: list[Finding] = []
    if head is None:
        old = os.path.isdir(os.path.join(root, ".piv"))
        what = "piv.toml is from PIV 1.1" if old else "piv.toml is missing"
        return [Finding("conform", "settings", f"{what}. Run `piv adopt`")]
    have = head.contract
    if contract_key(have) < contract_key(FLOOR):
        out.append(Finding("conform", "contract", f"contract {have} is older than {FLOOR}, the oldest supported. Run `piv adopt`"))
    elif contract_key(have) < contract_key(CONTRACT):
        out.append(Finding("conform", "contract", f"contract {have} is behind {CONTRACT}. Run `piv adopt`", blocking=False))
    elif contract_key(have) > contract_key(CONTRACT):
        out.append(Finding("conform", "contract", f"contract {have} is newer than this piv ({CONTRACT})"))
    if have not in render.CONTRACTS:
        out.append(Finding("conform", "contract", f"contract {have} is not supported by this piv"))
        return out
    if head.kit_self and _slug(root) != KIT_REPO:
        out.append(Finding("conform", "kit", "[kit] self is only for the PIV kit repository", "piv.toml"))
    agents = _read(root, "AGENTS.md")
    if agents is None:
        out.append(Finding("conform", "agents", "AGENTS.md is missing. Run `piv adopt`", "AGENTS.md"))
    else:
        _b, blk, _a = render.split_block(agents)
        if blk is None:
            out.append(Finding("conform", "agents", "AGENTS.md has no PIV block. Run `piv adopt`", "AGENTS.md"))
        elif agents.count(render.BLOCK_BEGIN) != 1:
            out.append(Finding("conform", "agents", "AGENTS.md has more than one PIV block", "AGENTS.md"))
        elif blk != render.block(head):
            out.append(Finding("conform", "agents", "the PIV block in AGENTS.md differs from the contract. Run `piv adopt`", "AGENTS.md"))
    if not render.claude_ok(_read(root, "CLAUDE.md")):
        out.append(Finding("conform", "claude", "CLAUDE.md must import AGENTS.md with a line `@AGENTS.md`. Run `piv adopt`", "CLAUDE.md"))
    path, text = render.shim(head)
    if _read(root, path) != text:
        out.append(Finding("conform", "shim", f"{path} differs from the render of piv.toml. Run `piv adopt`", path))
    if head.host == "gitlab" and render.GITLAB_INCLUDE not in (_read(root, ".gitlab-ci.yml") or ""):
        out.append(Finding("conform", "shim", "`.gitlab-ci.yml` must include `.gitlab/piv.yml`", ".gitlab-ci.yml"))
    for wf in head.workflows:
        rel = f".github/workflows/{wf}"
        text = _read(root, rel)
        if text is None:
            out.append(Finding("conform", "checks", f"{rel} is named in [test] workflows but missing", "piv.toml"))
            continue
        # A required check must report on every pull request, or it blocks the merge forever.
        if re.search(r"^\s+paths(-ignore)?:", text, re.M):
            out.append(Finding("conform", "checks", "a workflow that reports required checks must not use path filters", rel))
        if re.search(r"^    name:.*\$\{\{", text, re.M):
            out.append(Finding("conform", "checks", "a job name built from an expression can rename a required check", rel, blocking=False))
    for p in render.LAYOUT:
        if not os.path.exists(os.path.join(root, p)):
            out.append(Finding("conform", "layout", f"{p} is missing. Run `piv adopt`", p))
    if os.path.isdir(os.path.join(root, ".piv")):
        out.append(Finding("conform", "layout", ".piv/ is left over from PIV 1.1. Run `piv adopt`", ".piv"))
    policy = base or head
    for e in policy.exceptions:
        if e.expires < today:
            out.append(Finding("conform", "exception", f"the exception for {e.rule} expired on {e.expires}. Fix it or renew it with a reason", "piv.toml"))
    return out


def load_head(root: str) -> config_mod.Settings | None:
    """The head settings, or None when piv.toml is missing or from PIV 1.1."""
    text = _read(root, config_mod.PATH)
    if text is None or "[tier]" in text or "[review]" in text:
        return None
    return config_mod.parse(text)
