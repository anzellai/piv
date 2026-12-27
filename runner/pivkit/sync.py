"""`piv sync`: open one pull request per selected repository that moves it to a kit release.

It runs on the owner's machine with the owner's token. For each repository it makes a fresh
clone of the default branch, writes the managed files, and opens a pull request from a new
branch. It never pushes to a default branch and never merges.
"""

import os
import re
import subprocess

from . import gh
from .checks.managed import AGENTS_PATH, BLOCK_BEGIN, BLOCK_END, PIV_PATH, split_block

CALLER = ".github/workflows/piv.yml"


def _run(cmd, cwd=None, check=True):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} failed: {proc.stderr.strip()[-300:]}")
    return proc.stdout


def fetch_kit(kit_repository: str, sha: str, dest: str):
    _run(["git", "init", "-q", dest])
    _run(["git", "-C", dest, "fetch", "-q", "--depth", "1", f"https://github.com/{kit_repository}", sha])
    _run(["git", "-C", dest, "-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD"])
    if _run(["git", "-C", dest, "rev-parse", "HEAD"]).strip() != sha:
        raise RuntimeError("kit checkout does not match the release SHA")


def render_agents(current: bytes | None, block: bytes) -> bytes:
    inner = b"\n" + block.strip() + b"\n"
    if current is None:
        return b"# Agents\n\n" + BLOCK_BEGIN + inner + BLOCK_END + b"\n"
    outside, inside, err = split_block(current)
    if err:
        raise RuntimeError(err)
    if inside is None:
        return current.rstrip(b"\n") + b"\n\n" + BLOCK_BEGIN + inner + BLOCK_END + b"\n"
    start = current.index(BLOCK_BEGIN) + len(BLOCK_BEGIN)
    stop = current.index(BLOCK_END)
    return current[:start] + inner + current[stop:]


def render_caller(current: str | None, template: str, kit: str, sha: str, tag: str) -> str:
    if current is None:
        return template.replace("{{KIT_SHA}}", sha).replace("{{KIT_TAG}}", tag)
    rx = re.compile(r"(uses:\s*" + re.escape(kit) + r"/\.github/workflows/piv\.yml@)[^\s#]+(\s*#\s*\S+)?")
    if not rx.search(current):
        raise RuntimeError(f"{CALLER} has no kit pin to move")
    return rx.sub(lambda m: f"{m.group(1)}{sha} # {tag}", current)


def sync_one(repo: str, args, sha: str, kit_dir: str) -> str:
    meta = gh.api(f"repos/{repo}")
    branch = meta["default_branch"]
    dest = os.path.join(args.workdir, repo.replace("/", "__"))
    if os.path.exists(dest):
        raise RuntimeError(f"{dest} exists. Use an empty work folder.")
    _run(["gh", "repo", "clone", repo, dest, "--", "--depth", "1", "--branch", branch, "-q"])
    _run(["git", "-C", dest, "config", "user.name", args.author_name])
    _run(["git", "-C", dest, "config", "user.email", args.author_email])
    vis = "public" if meta.get("visibility") == "public" else "private"

    def read(path):
        full = os.path.join(dest, path)
        return open(full, "rb").read() if os.path.exists(full) else None

    def write(path, data: bytes):
        full = os.path.join(dest, path)
        os.makedirs(os.path.dirname(full) or dest, exist_ok=True)
        with open(full, "wb") as fh:
            fh.write(data)

    with open(os.path.join(kit_dir, "PIV.md"), "rb") as fh:
        write(PIV_PATH, fh.read())
    with open(os.path.join(kit_dir, "templates", "agents-block.md"), "rb") as fh:
        write(AGENTS_PATH, render_agents(read(AGENTS_PATH), fh.read()))
    with open(os.path.join(kit_dir, "templates", f"caller-{vis}.yml"), encoding="utf-8") as fh:
        template = fh.read()
    current = read(CALLER)
    write(CALLER, render_caller(current.decode() if current else None, template, args.kit_repository, sha, args.tag).encode())
    if read("piv.toml") is None:
        return f"{repo}: not adopted (no piv.toml). Adopt it with its own pull request first."
    status = _run(["git", "-C", dest, "status", "--porcelain"])
    if not status.strip():
        return f"{repo}: already on {args.tag}"
    if args.dry_run:
        return f"{repo}: would change\n" + _run(["git", "-C", dest, "diff", "--stat"])
    work_branch = f"piv/sync-{args.tag}"
    title = f"chore: sync piv kit to {args.tag}"
    _run(["git", "-C", dest, "switch", "-q", "-c", work_branch])
    _run(["git", "-C", dest, "add", "-A"])
    _run(["git", "-C", dest, "commit", "-q", "-m", title])
    if work_branch == branch:
        raise RuntimeError("refusing to push to the default branch")
    _run(["git", "-C", dest, "push", "-q", "origin", f"HEAD:refs/heads/{work_branch}"])
    body = (f"Moves the PIV kit to {args.tag} ({sha}).\n\n"
            "Only managed files change. The rules job treats this as R0 when they equal the released kit output.")
    url = _run(["gh", "pr", "create", "-R", repo, "--base", branch, "--head", work_branch, "--title", title, "--body", body])
    return f"{repo}: {url.strip()}"


def main(args) -> int:
    gh.require_login(args.login)
    releases = gh.release_shas(args.kit_repository)
    sha = next((s for s, t in releases.items() if t == args.tag), None)
    if sha is None:
        print(f"piv sync: {args.tag} is not a release tag of {args.kit_repository}")
        return 2
    os.makedirs(args.workdir, exist_ok=True)
    kit_dir = os.path.join(args.workdir, "_kit")
    fetch_kit(args.kit_repository, sha, kit_dir)
    repos = args.repo or gh.selected_repos(args.owner, args.topic)
    failed = 0
    for repo in repos:
        try:
            print(sync_one(repo, args, sha, kit_dir))
        except (RuntimeError, gh.GhError) as exc:
            failed += 1
            print(f"{repo}: FAILED: {exc}")
    return 1 if failed else 0
