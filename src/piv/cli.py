"""The `piv` command line."""

import argparse
import dataclasses
import datetime
import hashlib
import importlib.resources
import json
import os
import re
import subprocess
import sys
import time

from . import CONTRACT, KIT_REPO, VERSION
from . import adopt as adopt_mod
from . import conform as conform_mod
from . import config as config_mod
from . import host as host_mod
from . import render, review, stages
from .util import Finding, Git, PivError, report, run as run_cmd

STAGE_ORDER = ("conform", "review", "docs", "secrets", "deps", "sast", "ci", "containers", "sbom", "dast")


def _root(path: str) -> str:
    p = subprocess.run(["git", "-C", path, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if p.returncode != 0:
        raise PivError(f"{path} is not a git repository")
    return p.stdout.strip()


def _digest() -> str:
    me = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if me.endswith(".pyz") and os.path.isfile(me):
        with open(me, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    return "source"


def validate(root: str, ran: dict | None = None, only: list[str] | None = None) -> list[Finding]:
    git = Git(root)
    try:
        head_s = conform_mod.load_head(root)
    except PivError as e:
        report([Finding("conform", "settings", str(e))])
        return [Finding("conform", "settings", str(e))]
    s = head_s or config_mod.Settings()
    ctx = host_mod.detect(git, s.branch)
    print(f"piv {VERSION} contract {CONTRACT} ({_digest()[:16]}): {ctx.host} {ctx.mode} at {ctx.head[:12]}"
          + (f", base {ctx.base[:12]}" if ctx.base else ""))
    base_s = None
    base_tip = None
    if ctx.mode == "change" and ctx.base:
        raw = git.show(ctx.base, config_mod.PATH)
        try:
            base_s = config_mod.parse(raw) if raw and b"[tier]" not in raw else None
        except PivError:
            base_s = None
        target = ctx.default_branch
        base_tip = git.rev(f"refs/remotes/origin/{target}") or git.rev(target)
    if base_s is not None:
        # Exceptions come from the base, so a change cannot excuse its own findings.
        s = dataclasses.replace(s, exceptions=base_s.exceptions)
    changed = [p for _st, p in git.changed(ctx.base, ctx.head)] if ctx.mode == "change" and ctx.base else []
    findings: list[Finding] = []
    want = set(only or STAGE_ORDER)
    for stage in STAGE_ORDER:
        if stage not in want:
            continue
        try:
            if stage == "conform":
                findings += conform_mod.check(root, head_s, base_s)
            elif stage == "review":
                if ctx.mode == "change" and not ctx.base:
                    # No fork point: an unrelated history or a missing target ref. Fail closed.
                    findings.append(Finding("review", "base", f"no merge base with {ctx.default_branch}; fetch it with full history"))
                elif ctx.mode == "change" and ctx.base != ctx.head:
                    findings += review.check(git, ctx.base, ctx.head, s, root, base_tip)
            elif stage == "docs":
                findings += stages.docs(ctx, git, root, s, changed)
            elif stage == "secrets":
                findings += stages.secrets(ctx, git, root, s)
            elif stage == "deps":
                findings += stages.deps(ctx, git, root, s)
            elif stage == "sast":
                findings += stages.sast(ctx, git, root, s)
            elif stage == "ci":
                findings += stages.ci(ctx, git, root, s)
            elif stage == "containers":
                findings += stages.containers(ctx, git, root, s)
            elif stage == "sbom":
                findings += stages.sbom(ctx, root)
            elif stage == "dast":
                findings += stages.dast(ctx, root, s)
        except PivError as e:
            # A broken scanner blocks a change. On the default branch it reports, like the scans.
            findings.append(Finding(stage, "error", str(e), blocking=stage == "conform" or ctx.mode == "change"))
    if ran is not None:
        findings += stages.results(root, s, ran)
    for f in findings:
        if f.blocking and s.excepted(f.key, f.path):
            f.blocking = False
            f.message += " (excepted in piv.toml)"
    return findings


def _sh(command: str, root: str, label: str) -> int:
    print(f"::group::{label}" if os.environ.get("GITHUB_ACTIONS") else f"--- {label}: {command}", flush=True)
    env = dict(os.environ, PIV_OUT=os.path.join(root, stages.OUT))
    code = subprocess.run(["sh", "-ec", command], cwd=root, env=env).returncode
    if os.environ.get("GITHUB_ACTIONS"):
        print("::endgroup::", flush=True)
    print(f"--- {label}: exit {code}", flush=True)
    return code


def cmd_run(args) -> int:
    root = _root(args.repo)
    try:
        s = conform_mod.load_head(root) or config_mod.Settings()
    except PivError:
        s = config_mod.Settings()
    os.makedirs(os.path.join(root, stages.OUT), exist_ok=True)
    ran: dict[str, int | None] = {"logic": None, "behaviour": None}
    setup_failed = False
    for i, c in enumerate(s.setup, 1):
        if _sh(c, root, f"setup {i}") != 0:
            setup_failed = True
            break
    for stage, c in (("logic", s.test_logic), ("behaviour", s.test_behaviour)):
        if c:
            ran[stage] = 1 if setup_failed else _sh(c, root, f"test-{stage}")
    findings = validate(root, ran)
    if setup_failed:
        findings.append(Finding("results", "setup", "a [ci] setup command failed"))
    report(findings)
    return 1 if any(f.blocking for f in findings) else 0


def cmd_validate(args) -> int:
    root = _root(args.repo)
    findings = validate(root, None, args.stage or None)
    report(findings)
    return 1 if any(f.blocking for f in findings) else 0


def cmd_adopt(args) -> int:
    root = _root(args.repo)
    writes, s, notes = adopt_mod.plan(root)
    if args.check:
        if not writes:
            print(f"piv: up to date with contract {CONTRACT}")
            return 0
        for p, t in sorted(writes.items()):
            print(f"drift: {p} {'(delete)' if t is None else ''}".rstrip())
        print("piv: run `piv adopt` and commit the result")
        return 1
    adopt_mod.apply(root, writes)
    for p, t in sorted(writes.items()):
        print(f"{'deleted' if t is None else 'wrote'} {p}")
    for n in notes:
        print(f"note: {n}")
    if not writes:
        print(f"piv: already at contract {CONTRACT}")
    return 0


def cmd_guide(args) -> int:
    base = importlib.resources.files("piv").joinpath("guide")
    topic = args.topic or "index"
    f = base.joinpath(f"{topic}.md")
    if not f.is_file():
        names = sorted(x.name[:-3] for x in base.iterdir() if x.name.endswith(".md"))
        print(f"piv: no guide topic {topic!r}. Topics: {', '.join(names)}", file=sys.stderr)
        return 2
    print(f.read_text("utf-8"), end="")
    return 0


def cmd_record(args) -> int:
    root = _root(args.repo)
    git = Git(root)
    by = args.by or os.environ.get("PIV_REVIEWER") or "agent"
    date = datetime.date.today().isoformat()
    if git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise PivError("commit or stash your changes first: the record names the committed state")
    if args.kind == "design":
        if not args.plan:
            raise PivError("name the plan: piv record design docs/plans/<file>.md")
        rel = os.path.relpath(os.path.abspath(args.plan), root)
        text = git.show("HEAD", rel)
        if text is None:
            raise PivError(f"{rel} is not committed at HEAD")
        h = review.plan_hash(text.decode("utf-8"))
        subject = f"chore(piv): review design {os.path.basename(rel)[:-3]}"[:72]
        trailer = f"Piv-Review: design APPROVE plan={rel} sha256={h} by={by} date={date}"
    else:
        subject = "chore(piv): review final"
        trailer = f"Piv-Review: final DONE tree={git.tree('HEAD')} by={by} date={date}"
    git("commit", "--allow-empty", "--no-verify", "-q", "-m", subject, "-m", trailer)
    print(trailer)
    return 0


def _gh(*args, input=None, check=True):
    return run_cmd(["gh", *args], input=input, check=check)


def cmd_protect(args) -> int:
    root = _root(args.repo)
    s = conform_mod.load_head(root) or config_mod.Settings()
    if s.host == "gitlab":
        print("GitLab, once per project:")
        print("1. Settings > Merge requests: turn on 'Pipelines must succeed'. Protect the default branch.")
        print("2. Build > Pipeline schedules: add a weekly schedule on the default branch.")
        return 0
    repo = args.slug or run_cmd(["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"],
                                check=True).stdout.strip()
    # piv/validate must come from GitHub Actions. A named test check may come from any app.
    checks = [{"context": "piv/validate", "integration_id": 15368}] + [{"context": c} for c in s.checks]
    names = {c["context"] for c in checks}
    # A required check that never reports blocks every merge. Require only checks that ran on
    # the default branch's latest commit or on the latest merged pull request.
    def ran_on(ref):
        out = _gh("api", f"repos/{repo}/commits/{ref}/check-runs?per_page=100", "--jq",
                  "[.check_runs[].name]", check=False).stdout
        return set(json.loads(out or "[]"))
    seen = ran_on(s.branch)
    last = _gh("pr", "list", "-R", repo, "--state", "merged", "--limit", "1", "--json", "headRefOid",
               "--jq", ".[0].headRefOid // empty", check=False).stdout.strip()
    if last:
        seen |= ran_on(last)
    missing = [c for c in s.checks if c not in seen]
    if missing:
        raise PivError(f"{repo}: {', '.join(missing)} did not report on {s.branch}; fix [test] checks first")
    for wf in s.workflows:
        with open(os.path.join(root, ".github", "workflows", wf), encoding="utf-8") as fh:
            text = fh.read()
        if re.search(r"^\s+paths(-ignore)?:", text, re.M):
            raise PivError(f"{wf} uses path filters, so its checks would not report on every pull request")
    listed = _gh("api", f"repos/{repo}/rulesets", check=False)
    if listed.returncode != 0:
        print(f"{repo}: rulesets are not available on this plan, so piv/validate stays advisory")
        return 0
    rulesets = json.loads(listed.stdout or "[]")
    target = None
    for rs in rulesets:
        full = json.loads(_gh("api", f"repos/{repo}/rulesets/{rs['id']}").stdout)
        if full.get("target") != "branch" or full.get("source_type") != "Repository":
            continue
        if any(r["type"] == "required_status_checks" for r in full.get("rules", [])):
            target = full
            break
    if target is None:
        body = {"name": "PIV main", "target": "branch", "enforcement": "active",
                "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
                "rules": [{"type": "deletion"}, {"type": "non_fast_forward"},
                          {"type": "required_status_checks", "parameters": {
                              "strict_required_status_checks_policy": False,
                              "required_status_checks": checks}}]}
        _gh("api", "-X", "POST", f"repos/{repo}/rulesets", "--input", "-", input=json.dumps(body))
        print(f"{repo}: created ruleset PIV main requiring {', '.join(sorted(names))}")
    else:
        rules = []
        for r in target["rules"]:
            if r["type"] == "required_status_checks":
                keep = [c for c in r["parameters"]["required_status_checks"]
                        if c["context"] not in ("piv / rules", "piv / scan") and c["context"] not in names]
                r["parameters"]["required_status_checks"] = keep + checks
            rules.append(r)
        body = {k: target[k] for k in ("name", "target", "enforcement", "conditions", "bypass_actors") if k in target}
        body["rules"] = rules
        _gh("api", "-X", "PUT", f"repos/{repo}/rulesets/{target['id']}", "--input", "-", input=json.dumps(body))
        print(f"{repo}: ruleset {target['name']} now requires {', '.join(sorted(names))}")
    # The weekly upgrade job opens and merges its own pull requests.
    _gh("api", "-X", "PATCH", f"repos/{repo}", "-F", "allow_auto_merge=true",
        "-F", "delete_branch_on_merge=true", "--silent")
    _gh("api", "-X", "PUT", f"repos/{repo}/actions/permissions/workflow", "-f", "default_workflow_permissions=read",
        "-F", "can_approve_pull_request_reviews=true", "--silent")
    print(f"{repo}: auto-merge on; GitHub Actions may open pull requests")
    return 0


def cmd_upgrade_pr(args) -> int:
    """GitHub, weekly or on a manual run of the default branch: open and auto-merge one pull
    request when the PIV files drift."""
    root = _root(args.repo)
    git = Git(root)
    writes, s, _notes = adopt_mod.plan(root)
    if not writes:
        print(f"piv: up to date with contract {CONTRACT}")
        return 0
    path, _text = render.shim(s)
    if any(p.startswith(".github/workflows/") for p in writes):
        # The built-in token cannot change workflow files. An agent applies this one.
        print(f"::warning title=piv upgrade::{path} must change; the next agent task runs `piv adopt`")
        return 0
    # One upgrade pull request at a time. Later drift waits until it merges.
    branch = "piv/upgrade"
    listed = _gh("pr", "list", "--head", branch, "--state", "all", "--limit", "50", "--json",
                 "number,state,headRefOid,isCrossRepository", check=False)
    try:
        prs = [p for p in json.loads(listed.stdout) if not p.get("isCrossRepository")]
    except (json.JSONDecodeError, TypeError, AttributeError):
        prs = None
    if listed.returncode != 0 or prs is None:
        # Never act on a failed lookup. Try again next time.
        print(f"piv: could not list the {branch} pull requests, so nothing changes this run")
        return 0
    if any(p.get("state") == "OPEN" for p in prs):
        print(f"piv: the {branch} pull request is still open")
        return 0
    ref = f"refs/heads/{branch}"
    remote = git("ls-remote", "origin", ref, check=False)
    if remote.returncode != 0:
        print(f"piv: could not read {ref}, so nothing changes this run")
        return 0
    tip = next((line.split("\t")[0] for line in remote.stdout.splitlines() if line.endswith("\t" + ref)), "")
    if tip:
        # Delete a leftover branch only when it is exactly the head of a merged upgrade pull
        # request. Any other branch of that name may be someone's work, so wait.
        if not any(p.get("state") == "MERGED" and p.get("headRefOid") == tip for p in prs):
            print(f"::warning title=piv upgrade::{branch} exists without a merged upgrade pull request; remove it by hand")
            return 0
        # The lease fails the delete when someone pushed to the branch after it was read.
        git("push", "-q", f"--force-with-lease={ref}:{tip}", "origin", "--delete", branch)
    git("switch", "-q", "-c", branch)
    adopt_mod.apply(root, writes)
    git("add", "-A", "--", *writes.keys())
    git("-c", "user.name=github-actions[bot]",
        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "commit", "-q", "-m", f"chore(piv): upgrade to contract {CONTRACT}")
    git("push", "-q", "origin", f"HEAD:refs/heads/{branch}")
    title = f"chore(piv): upgrade to contract {CONTRACT}"
    body = ("Opened by the weekly PIV job. The diff is exactly what `piv adopt` writes, "
            "so `piv/validate` accepts it without reviews. It merges when the check is green.")
    _gh("pr", "create", "--base", s.branch, "--head", branch, "--title", title, "--body", body)
    # GitHub holds the runs of a pull request opened with the built-in token until someone
    # approves them. Approve only runs of the commit this job just pushed, from this repository,
    # for the pull_request event. A fork's branch of the same name is never approved. The runs
    # use the default branch's workflow files, because this job never changes one.
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    head = git.rev("HEAD")
    approved: set[int] = set()
    quiet = 0
    for _ in range(12):
        out = _gh("api", f"repos/{repo}/actions/runs?head_sha={head}&status=action_required", "--jq",
                  "[.workflow_runs[]|{id, event, sha: .head_sha, repo: .head_repository.full_name}]",
                  check=False).stdout
        new = 0
        for run in json.loads(out or "[]"):
            if run.get("event") != "pull_request" or run.get("sha") != head or run.get("repo") != repo:
                continue
            if run["id"] in approved:
                continue
            if _gh("api", "-X", "POST", f"repos/{repo}/actions/runs/{run['id']}/approve", check=False).returncode == 0:
                approved.add(run["id"])
                new += 1
        # After the first approval, wait three quiet polls for runs that are held later.
        quiet = 0 if new else quiet + 1
        if approved and quiet >= 3:
            break
        time.sleep(10)
    if not approved:
        # No held run: start piv.yml and the named test workflows, never a deploy or release one.
        for name in ["piv.yml", *s.workflows]:
            _gh("workflow", "run", name, "--ref", branch, check=False)
    # Auto-merge only where piv/validate is required. Elsewhere it could merge before the check.
    rules = _gh("api", f"repos/{os.environ.get('GITHUB_REPOSITORY', '')}/rules/branches/{s.branch}",
                "--jq", "[.[]|select(.type==\"required_status_checks\")|.parameters.required_status_checks[].context]",
                check=False).stdout
    if "piv/validate" in (rules or ""):
        _gh("pr", "merge", branch, "--auto", "--squash")
    else:
        print("piv: piv/validate is not required here, so the upgrade waits for a person or an agent")
    print(f"piv: opened {branch}")
    return 0


def cmd_selftest(args) -> int:
    s = config_mod.Settings(test_logic="make test")
    assert config_mod.parse(config_mod.dump(s)) == s, "piv.toml does not round-trip"
    for host in config_mod.HOSTS:
        s.host = host
        path, text = render.shim(s)
        assert text.endswith("\n") and "piv/validate" in text, path
    assert render.split_block(render.agents(None, s))[1] == render.block(s)
    print(f"piv {VERSION}: selftest passed")
    return 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="piv", description=f"PIV {VERSION}, contract {CONTRACT}. https://github.com/{KIT_REPO}")
    p.add_argument("--repo", default=".", help="the repository, default the current folder")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="run the setup and test commands from piv.toml, then validate")
    v = sub.add_parser("validate", help="check the contract, the change type, reviews and security")
    v.add_argument("--stage", action="append", choices=STAGE_ORDER)
    a = sub.add_parser("adopt", help="bring the repository to the current contract")
    a.add_argument("--check", action="store_true", help="only report drift")
    g = sub.add_parser("guide", help="print the method")
    g.add_argument("topic", nargs="?")
    r = sub.add_parser("record", help="commit a review record")
    r.add_argument("kind", choices=("design", "final"))
    r.add_argument("plan", nargs="?")
    r.add_argument("--by", help="the reviewing agent and model")
    pr = sub.add_parser("protect", help="require piv/validate on the default branch")
    pr.add_argument("--slug", help="owner/name, default from the clone")
    sub.add_parser("upgrade-pr", help="CI only: open the upgrade pull request when files drift")
    sub.add_parser("selftest", help="check that this piv works")
    sub.add_parser("version")
    args = p.parse_args(argv)
    handlers = {"run": cmd_run, "validate": cmd_validate, "adopt": cmd_adopt, "guide": cmd_guide,
                "record": cmd_record, "protect": cmd_protect, "upgrade-pr": cmd_upgrade_pr,
                "selftest": cmd_selftest}
    if args.cmd == "version":
        print(f"piv {VERSION} contract {CONTRACT}")
        return 0
    try:
        return handlers[args.cmd](args)
    except PivError as e:
        print(f"piv: {e}", file=sys.stderr)
        return 2
