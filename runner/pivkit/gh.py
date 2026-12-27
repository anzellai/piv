"""Small wrapper over the `gh` CLI for the local tools. Never prints tokens."""

import json
import subprocess

from . import version_key


class GhError(RuntimeError):
    pass


class Forbidden(GhError):
    """HTTP 403, such as rulesets on a private repository of a free organisation."""


def api(path: str, paginate: bool = False, method: str = "GET", accept_404: bool = False):
    cmd = ["gh", "api", "-X", method, path]
    if paginate:
        cmd += ["--paginate", "--slurp"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        if accept_404 and ("404" in proc.stderr or "Not Found" in proc.stdout):
            return None
        if "HTTP 403" in proc.stderr:
            raise Forbidden(f"gh api {path}: HTTP 403")
        raise GhError(f"gh api {path}: {proc.stderr.strip() or proc.stdout.strip()[:300]}")
    data = json.loads(proc.stdout or "null")
    if paginate and isinstance(data, list) and data and isinstance(data[0], list):
        data = [x for page in data for x in page]
    elif paginate and isinstance(data, list) and data and isinstance(data[0], dict) and "total_count" in data[0]:
        key = next(k for k in data[0] if isinstance(data[0][k], list))
        data = [x for page in data for x in page[key]]
    return data


def login() -> str:
    return api("user")["login"]


def require_login(expected: str):
    got = login()
    if got != expected:
        raise GhError(f"active gh account is {got}, expected {expected}. Run `gh auth switch`.")


def selected_repos(owners, topic: str) -> list[str]:
    """Repositories with the topic. The search index can lag, so each one is read again."""
    names = set()
    for owner in owners:
        q = f"topic:{topic} user:{owner} fork:true"
        for item in api(f"search/repositories?q={q.replace(' ', '+')}&per_page=100", paginate=True):
            names.add(item["full_name"])
    out = []
    for name in sorted(names):
        repo = api(f"repos/{name}")
        if topic in (repo.get("topics") or []) and not repo.get("archived"):
            out.append(name)
    return out


def release_shas(kit_repository: str, branch: str = "main") -> dict:
    """Commit SHA -> tag for every `v*` tag, with annotated tags peeled.

    Only a tag on a commit of the kit's main branch counts, so a tag on an unmerged branch or a
    fork-only commit is never a release.
    """
    out = {}
    for ref in api(f"repos/{kit_repository}/git/matching-refs/tags/v", paginate=True) or []:
        tag = ref["ref"][len("refs/tags/"):]
        obj = ref["object"]
        sha = obj["sha"]
        while obj["type"] == "tag":
            obj = api(f"repos/{kit_repository}/git/tags/{sha}")["object"]
            sha = obj["sha"]
        # Two tags on one commit: keep the highest version.
        if sha not in out or version_key(tag) > version_key(out[sha]):
            out[sha] = tag
    return {sha: tag for sha, tag in out.items() if on_branch(kit_repository, sha, branch)}


def on_branch(repo: str, sha: str, branch: str) -> bool:
    """The commit is on the branch: the branch is the same as it, or ahead of it."""
    cmp = api(f"repos/{repo}/compare/{sha}...{branch}", accept_404=True) or {}
    return cmp.get("status") in ("identical", "ahead")
