"""Fixture runner. Each fixture is a TOML file that builds a real git repository.

Fixture keys:
  [[base]]     commits that make the base branch: message, files, author_email
  [[commits]]  commits on the pull request branch
  [[main_after]] commits on the base branch after the pull request branched
  [pr]         title, body, author, number
  [[comments]] author, association, body
  releases     lines of `git ls-remote --tags` output
  kit_sha, kit_self
  [expect]     tier, reason, fail (checks that must report), only (checks to run)

A file value of "__DELETE__" removes the file. Strings may hold placeholders:
{{KIT_SHA}}, {{HEAD_TREE}}, {{BASE_SHA}}, {{COMMIT:n}}, {{COMMIT_BLOB:n:path}}, {{BLOB:path}}, {{KIT_FILE:path}},
{{CALLER:any}} (the caller template with the kit SHA and v1.0.0), {{CALLER_TAG:tag}}.
"""

import json
import os
import re
import subprocess
import tempfile
import tomllib

from . import config as config_mod
from . import context as context_mod
from .checks import REGISTRY, Finding, load_all
from .cli import KIT_DIR, load_releases, load_settings, resolve_base, run_checks
from .gitio import Repo

FIXTURES = os.path.join(KIT_DIR, "tests", "fixtures")
FAKE_KIT_SHA = "1" * 40
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Fixture", "GIT_COMMITTER_NAME": "Fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.com", "GIT_AUTHOR_EMAIL": "fixture@example.com",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
    "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.devnull,
}


class FixtureError(Exception):
    pass


def _git(cwd, *args, env_extra=None):
    env = dict(GIT_ENV, **(env_extra or {}))
    proc = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True)
    if proc.returncode != 0:
        raise FixtureError(f"git {' '.join(args)}: {proc.stderr.decode().strip()}")
    return proc.stdout.decode().strip()


class Builder:
    def __init__(self, root):
        self.root = root
        self.shas = []
        self.kit_sha = FAKE_KIT_SHA
        _git(root, "init", "-q", "-b", "main")

    def sub(self, text: str, head_tree: str = "") -> str:
        def rep(m):
            key = m.group(1)
            if key == "KIT_SHA":
                return self.kit_sha
            if key == "HEAD_TREE":
                return head_tree
            if key == "BASE_SHA":
                return self.base
            if key.startswith("COMMIT:"):
                return self.shas[int(key.split(":")[1])]
            if key.startswith("COMMIT_BLOB:"):
                n, path = key[12:].split(":", 1)
                return _git(self.root, "rev-parse", f"{self.shas[int(n)]}:{path}")
            if key.startswith("BLOB:"):
                return _git(self.root, "rev-parse", "HEAD:" + key[5:])
            if key.startswith("CALLER_TAG:"):
                with open(os.path.join(KIT_DIR, "templates", "caller.yml"), encoding="utf-8") as fh:
                    return fh.read().replace("{{KIT_SHA}}", self.kit_sha).replace("{{KIT_TAG}}", key[11:])
            if key.startswith("CALLER:"):
                with open(os.path.join(KIT_DIR, "templates", "caller.yml"), encoding="utf-8") as fh:
                    return fh.read().replace("{{KIT_SHA}}", self.kit_sha).replace("{{KIT_TAG}}", "v1.0.0")
            if key.startswith("KIT_FILE:"):
                with open(os.path.join(KIT_DIR, key[9:]), encoding="utf-8") as fh:
                    return fh.read()
            raise FixtureError(f"unknown placeholder {key}")
        return re.sub(r"\{\{([A-Z_]+(?::[^}]+)?)\}\}", rep, text)

    def commit(self, spec):
        for path, content in (spec.get("files") or {}).items():
            full = os.path.join(self.root, path)
            if content == "__DELETE__":
                _git(self.root, "rm", "-q", "--", path)
                continue
            os.makedirs(os.path.dirname(full) or self.root, exist_ok=True)
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(self.sub(content))
        if spec.get("revert") is not None:
            _git(self.root, "revert", "--no-edit", self.shas[spec["revert"]])
        else:
            _git(self.root, "add", "-A")
            _git(self.root, "commit", "-q", "--allow-empty", "-m", self.sub(spec.get("message", "chore: fixture")),
                 env_extra={"GIT_AUTHOR_EMAIL": spec.get("author_email", "fixture@example.com")})
        self.shas.append(_git(self.root, "rev-parse", "HEAD"))


def run_fixture(path: str):
    with open(path, "rb") as fh:
        spec = tomllib.load(fh)
    expect = spec.get("expect", {})
    with tempfile.TemporaryDirectory(prefix="piv-fixture-") as root:
        b = Builder(root)
        b.kit_sha = spec.get("kit_sha", FAKE_KIT_SHA)
        for c in spec.get("base") or [{"message": "chore: start", "files": {"README.md": "start\n"}}]:
            b.commit(c)
        b.base = b.shas[-1]
        for c in spec.get("commits") or []:
            b.commit(c)
        repo = Repo(root)
        tip = b.base
        if spec.get("main_after"):
            # The base branch moves on after the pull request branched. Check out the old base,
            # commit there, and judge from the merge base, as `piv check` does.
            head_sha = repo.rev("HEAD")
            _git(root, "checkout", "-q", "--detach", b.base)
            for c in spec["main_after"]:
                b.commit(c)
            _git(root, "checkout", "-q", head_sha)
            tip = b.shas[-1]
            b.base = resolve_base(repo, tip, head_sha)
        head_tree = repo.tree("HEAD")
        try:
            cfg = load_settings(repo, tip)
        except config_mod.ConfigError as exc:
            return _compare([Finding("config", str(exc))], None, expect)
        cfg.kit_repository = spec.get("kit_repository", "anzellai/piv")
        pr_spec = spec.get("pr")
        pr = context_mod.PullRequest()
        if pr_spec is not None:
            pr = context_mod.PullRequest(
                number=pr_spec.get("number", 1), title=b.sub(pr_spec.get("title", "chore: fixture")),
                body=b.sub(pr_spec.get("body", "")), author=pr_spec.get("author", "anzellai"),
            )
        comments = [
            context_mod.Comment(c.get("author", "anzellai"), c.get("association", "OWNER"),
                                b.sub(c["body"], head_tree), c.get("edited", False))
            for c in spec.get("comments") or []
        ]
        rel_path = os.path.join(root, ".git", "piv-releases")
        with open(rel_path, "w") as fh:
            # By default the kit SHA is a release. A fixture sets `releases = []` to say it is not.
            lines = spec.get("releases", ["{{KIT_SHA}}\trefs/tags/v1.0.0"])
            fh.write("\n".join(b.sub(l) for l in lines) + "\n")
        ctx = context_mod.Context(
            repo=repo, base=b.base, tip=tip, head="HEAD", cfg=cfg, kit_dir=KIT_DIR, kit_sha=b.kit_sha,
            kit_repository=cfg.kit_repository, pr=pr, comments=comments,
            release_shas=load_releases(rel_path), kit_self=spec.get("kit_self", False),
        )
        ctx.head = repo.rev("HEAD")
        only = set(expect["only"]) if "only" in expect else None
        findings = run_checks(ctx, only=only)
    return _compare(findings, ctx.tier, expect)


def _compare(findings, tier, expect):
    got = sorted({f.check for f in findings})
    want = sorted(set(expect.get("fail", [])))
    errors = []
    if got != want:
        errors.append(f"failing checks {got}, want {want}")
        errors += [f"  [{f.check}] {f.path or ''}:{f.line or ''} {f.message}" for f in findings]
    if "tier" in expect and (tier is None or tier.name != expect["tier"]):
        errors.append(f"tier {tier and tier.name} ({tier and tier.reason}), want {expect['tier']}")
    if "reason" in expect and (tier is None or expect["reason"] not in tier.reason):
        errors.append(f"tier reason `{tier and tier.reason}`, want `{expect['reason']}`")
    return errors


def fixture_files():
    return sorted(
        os.path.join(FIXTURES, f) for f in os.listdir(FIXTURES) if f.endswith(".toml")
    )


def coverage_gaps(files) -> list[str]:
    load_all()
    names = [os.path.basename(f) for f in files]
    gaps = []
    for check in REGISTRY:
        for kind in ("pass", "fail"):
            if not any(n.startswith(f"{check}-{kind}") for n in names):
                gaps.append(f"{check} has no {kind} fixture")
    return gaps


def main(args) -> int:
    files = fixture_files()
    failed = 0
    for path in files:
        try:
            errors = run_fixture(path)
        except (FixtureError, config_mod.ConfigError, KeyError, ValueError) as exc:
            errors = [f"fixture error: {exc}"]
        name = os.path.basename(path)
        if errors:
            failed += 1
            print(f"FAIL {name}")
            for e in errors:
                print(f"     {e}")
        elif getattr(args, "verbose", False):
            print(f"ok   {name}")
    gaps = coverage_gaps(files)
    for g in gaps:
        print(f"GAP  {g}")
    print(f"selftest: {len(files) - failed}/{len(files)} fixtures pass, {len(gaps)} coverage gap(s)")
    return 1 if failed or gaps else 0
