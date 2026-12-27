import argparse
import os
import sys

from . import VERSION, version_key
from . import config as config_mod
from . import context as context_mod
from .checks import ORDER, REGISTRY, Finding, load_all
from .gitio import GitError, Repo

KIT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _escape(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_prop(value: str) -> str:
    return _escape(value).replace(":", "%3A").replace(",", "%2C")


def report(findings, tier, out=sys.stdout, github=False, summary_path=None):
    tier_text = f"{tier.name} ({tier.reason})" if tier else "unknown"
    print(f"piv: tier {tier_text}", file=out)
    for f in findings:
        if github:
            props = [f"title={_escape_prop('piv ' + f.check)}"]
            if f.path:
                props.insert(0, f"file={_escape_prop(f.path)}")
                if f.line:
                    props.insert(1, f"line={f.line}")
            print(f"::error {','.join(props)}::{_escape(f.message)}", file=out)
        else:
            where = f"{f.path}:{f.line}: " if f.path and f.line else (f"{f.path}: " if f.path else "")
            print(f"[{f.check}] {where}{f.message}", file=out)
    print(f"piv: {len(findings)} finding(s)", file=out)
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(f"### piv rules\n\nTier: **{tier_text}**\n\n")
            if not findings:
                fh.write("All checks pass.\n")
            for f in findings:
                where = f" `{f.path}`" if f.path else ""
                fh.write(f"- **{f.check}**{where}: {f.message}\n")


def load_releases(path):
    out = {}
    if not path:
        return out
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            # `git ls-remote --tags` format: "<sha>\trefs/tags/v1.0.0^{}" for annotated tags.
            if len(parts) == 2 and parts[1].startswith("refs/tags/v"):
                tag = parts[1][len("refs/tags/"):].removesuffix("^{}")
                # A lightweight tag names its commit. An annotated one names it on its `^{}` line.
                # The tag object's own line names no commit, so it never matches a pin.
                # Two tags on one commit keep the highest version.
                if parts[0] not in out or version_key(tag) > version_key(out[parts[0]]):
                    out[parts[0]] = tag
    return out


def resolve_base(repo, base_tip: str, head: str) -> str:
    """Judge the pull request from its fork point, not from the moving tip of its base."""
    return repo.merge_base(base_tip, head)


def load_settings(repo, tip: str):
    """Settings come from the base tip, the newest and strictest. A pull request that branched
    from an old commit cannot pick that commit's looser settings."""
    return config_mod.load(repo, tip)


def run_checks(ctx, only=None):
    load_all()
    findings = []
    for name in ORDER:
        if only and name not in only and name != "tier":
            continue
        if name != "tier" and not ctx.cfg.enabled(name):
            continue
        findings.extend(REGISTRY[name](ctx))
    return findings


def cmd_check(args) -> int:
    kit_sha = args.kit_sha if args.kit_sha is not None else os.environ.get("PIV_KIT_SHA", "")
    kit_repo = args.kit_repository or os.environ.get("PIV_KIT_REPOSITORY", "")
    github = os.environ.get("GITHUB_ACTIONS") == "true"
    summary = os.environ.get("GITHUB_STEP_SUMMARY") if github else None
    repo = Repo(args.repo)
    try:
        head = repo.rev(args.head)
        tip = repo.rev(args.base)
        base = resolve_base(repo, tip, head)
    except GitError as exc:
        print(f"piv: {exc}", file=sys.stderr)
        return 2
    try:
        cfg = load_settings(repo, tip)
    except config_mod.ConfigError as exc:
        report([Finding("config", f"{exc} (read from the base commit)")], None, github=github, summary_path=summary)
        return 1
    if not kit_repo:
        report([Finding("workflow-pin", "the kit repository is empty. job.workflow_repository did not resolve.")],
               None, github=github, summary_path=summary)
        return 1
    cfg.kit_repository = kit_repo
    ctx = context_mod.Context(
        repo=repo, base=base, tip=tip, head=head, cfg=cfg, kit_dir=args.kit_dir or KIT_DIR,
        kit_sha=kit_sha, kit_repository=kit_repo,
        pr=context_mod.load_pr(args.event), comments=context_mod.load_comments(args.comments),
        release_shas=load_releases(args.releases), kit_self=args.kit_self,
    )
    findings = run_checks(ctx, only=set(args.only.split(",")) if args.only else None)
    report(findings, ctx.tier, github=github, summary_path=summary)
    return 1 if findings else 0


def main(argv) -> int:
    p = argparse.ArgumentParser(prog="piv", description="PIV kit runner")
    p.add_argument("--version", action="version", version=f"piv {VERSION}")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="run the rules on a base..head range")
    c.add_argument("--repo", default=".")
    c.add_argument("--base", required=True)
    c.add_argument("--head", required=True)
    c.add_argument("--event", help="GitHub event JSON file")
    c.add_argument("--comments", help="pull request comments JSON file")
    c.add_argument("--releases", help="`git ls-remote --tags` output of the kit")
    c.add_argument("--kit-dir")
    c.add_argument("--kit-sha")
    c.add_argument("--kit-repository")
    c.add_argument("--kit-self", action="store_true", help="the repository under review is the kit")
    c.add_argument("--only", help="comma-separated check names")
    c.set_defaults(fn=cmd_check)

    s = sub.add_parser("selftest", help="run every fixture")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=lambda a: __import__("pivkit.selftest", fromlist=["main"]).main(a))

    sc = sub.add_parser("scan", help="run gitleaks and osv-scanner on a base..head range")
    sc.add_argument("--repo", default=".")
    sc.add_argument("--base", required=True)
    sc.add_argument("--head", required=True)
    sc.add_argument("--work", required=True, help="empty folder outside the repository")
    sc.add_argument("--sarif", help="write a SARIF file here")
    sc.set_defaults(fn=lambda a: __import__("pivkit.scan", fromlist=["main"]).main(a))

    t = sub.add_parser("terms", help="check a clone against a private term list")
    t.add_argument("--list", required=True, help="path to the term list, outside every repository")
    t.add_argument("--repo", default=".")
    t.add_argument("--text", action="append", default=[], help="extra text file to check, such as a PR body")
    t.set_defaults(fn=lambda a: __import__("pivkit.terms", fromlist=["main"]).main(a))

    for name, helptext in (("sync", "open one sync pull request per selected repository"),
                           ("audit", "report ruleset drift, bypasses and fake checks")):
        x = sub.add_parser(name, help=helptext)
        x.add_argument("--owner", action="append", default=[], help="user or organisation to search")
        x.add_argument("--topic", default="piv")
        x.add_argument("--repo", action="append", default=[], help="a repository, instead of the search")
        x.add_argument("--login", required=True, help="refuse to run unless the active gh account is this one")
        x.add_argument("--kit-repository", default="anzellai/piv")
        if name == "sync":
            x.add_argument("--tag", required=True, help="kit release tag, such as v1.0.0")
            x.add_argument("--workdir", required=True, help="empty folder for fresh clones")
            x.add_argument("--author-name", required=True)
            x.add_argument("--author-email", required=True)
            x.add_argument("--dry-run", action="store_true", help="show the change, push nothing")
        else:
            x.add_argument("--limit", type=int, default=20, help="recent default-branch commits per repository")
            x.add_argument("--pr", type=int, help="check one open pull request before merge. Needs one --repo.")
        x.set_defaults(fn=lambda a, mod=name: __import__(f"pivkit.{mod}", fromlist=["main"]).main(a))

    m = sub.add_parser("merge", help="audit one pull request, then squash-merge it only when clean")
    m.add_argument("--login", required=True, help="refuse to run unless the active gh account is this one")
    m.add_argument("--repo", required=True)
    m.add_argument("--pr", type=int, required=True)
    m.add_argument("--kit-repository", default="anzellai/piv")
    m.set_defaults(fn=lambda a: __import__("pivkit.audit", fromlist=["merge"]).merge(a))

    args = p.parse_args(argv)
    return args.fn(args)
