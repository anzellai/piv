"""Where `piv` runs: GitHub, GitLab or a local clone. It yields the mode, base and head."""

import dataclasses
import json
import os

from .util import Git

ZERO = "0" * 40


@dataclasses.dataclass
class Context:
    host: str          # github, gitlab or local
    mode: str          # change (a pull or merge request, or a branch) or branch (the default branch)
    head: str
    base: str | None   # the fork point with the target branch, for change mode
    event: str         # push, pull_request, schedule, dispatch, merge_request, local
    default_branch: str
    before: str | None = None  # the previous tip, for a push to the default branch


def _event() -> dict:
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _fork_point(git: Git, target: str, head: str) -> str | None:
    for ref in (f"refs/remotes/origin/{target}", target):
        tip = git.rev(ref)
        if tip:
            p = git("merge-base", tip, head, check=False)
            if p.returncode == 0:
                return p.stdout.strip()
    return None


def detect(git: Git, default_branch: str) -> Context:
    head = git.rev("HEAD")
    if os.environ.get("GITHUB_ACTIONS"):
        ev = _event()
        name = os.environ.get("GITHUB_EVENT_NAME", "")
        default = (ev.get("repository") or {}).get("default_branch") or default_branch
        if name in ("pull_request", "pull_request_target"):
            pr = ev.get("pull_request") or {}
            head = (pr.get("head") or {}).get("sha") or head
            target = (pr.get("base") or {}).get("ref") or os.environ.get("GITHUB_BASE_REF") or default
            return Context("github", "change", head, _fork_point(git, target, head), "pull_request", default)
        ref = os.environ.get("GITHUB_REF_NAME", "")
        if name in ("push", "schedule", "workflow_dispatch") and ref and ref != default:
            # A branch that is not the default one is judged as a change, such as an upgrade branch.
            kind = "dispatch" if name == "workflow_dispatch" else name
            return Context("github", "change", head, _fork_point(git, default, head), kind, default)
        before = ev.get("before") if name == "push" else None
        if before == ZERO:
            before = None
        kind = {"workflow_dispatch": "dispatch"}.get(name, name or "push")
        return Context("github", "branch", head, None, kind, default, before)
    if os.environ.get("GITLAB_CI"):
        default = os.environ.get("CI_DEFAULT_BRANCH") or default_branch
        if os.environ.get("CI_PIPELINE_SOURCE") == "merge_request_event":
            base = os.environ.get("CI_MERGE_REQUEST_DIFF_BASE_SHA") or _fork_point(
                git, os.environ.get("CI_MERGE_REQUEST_TARGET_BRANCH_NAME", default), head)
            return Context("gitlab", "change", head, base, "merge_request", default)
        before = os.environ.get("CI_COMMIT_BEFORE_SHA")
        if before == ZERO:
            before = None
        kind = "schedule" if os.environ.get("CI_PIPELINE_SOURCE") == "schedule" else "push"
        return Context("gitlab", "branch", head, None, kind, default, before)
    # Local: the current branch is a change unless it is the default branch.
    branch = git("symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
    remote_head = git("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", check=False).stdout.strip()
    default = remote_head.split("/", 1)[1] if "/" in remote_head else default_branch
    if branch and branch != default:
        return Context("local", "change", head, _fork_point(git, default, head), "local", default)
    return Context("local", "branch", head, None, "local", default)
