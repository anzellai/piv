"""`piv audit`: read-only drift and bypass report for the selected repositories.

For each repository:
- the branch ruleset must require `piv / rules` and `piv / scan` from GitHub Actions, a pull
  request, no force push and no deletion
- rule-suite bypasses are reported
- public repositories must require approval for runs from all outside contributors
- each recent commit on the default branch must come from a merged pull request, and that pull
  request's head must carry both required checks from a run of `.github/workflows/piv.yml` that
  calls exactly the kit at an allowed SHA

`--pr <n>` runs the last check on one open pull request. Run it before each merge, because a
fake caller replaces the very job that would catch it.
"""

import base64
import re
import subprocess
import sys

from . import gh, version_key

REQUIRED = ("piv / rules", "piv / scan")
# The kit calls its own workflow locally from its CI, and adds its own test job.
KIT_CI = ".github/workflows/ci.yml"
KIT_REQUIRED = REQUIRED + ("test",)
ACTIONS_APP = 15368
CALLER = ".github/workflows/piv.yml"


def _pin_at(repo: str, sha: str, kit: str) -> str | None:
    text = _file(repo, CALLER, sha)
    if text is None:
        return None
    m = re.search(re.escape(kit) + r"/\.github/workflows/piv\.yml@([0-9a-f]{40})", text)
    return m.group(1) if m else None


def audit_classic(repo: str, branch: str) -> list[str]:
    """Classic branch protection, used until a ruleset is proven."""
    prot = gh.api(f"repos/{repo}/branches/{branch}/protection", accept_404=True)
    if not prot:
        return ["no active branch ruleset and no branch protection. The piv checks are not required."]
    problems = []
    checks = {(c.get("context"), c.get("app_id")) for c in (prot.get("required_status_checks") or {}).get("checks", [])}
    for name in REQUIRED:
        if (name, ACTIONS_APP) not in checks:
            problems.append(f"branch protection does not require `{name}` from GitHub Actions")
    if (prot.get("allow_force_pushes") or {}).get("enabled"):
        problems.append("branch protection allows force pushes")
    if (prot.get("allow_deletions") or {}).get("enabled"):
        problems.append("branch protection allows deletion")
    return problems


def audit_rulesets(repo: str, visibility: str, branch: str = "main") -> list[str]:
    problems = []
    try:
        rulesets = gh.api(f"repos/{repo}/rulesets?includes_parents=true", paginate=True, accept_404=True)
    except gh.Forbidden:
        rulesets = None
    if rulesets is None:
        return ["rulesets API not available. Checks are advisory here."]
    rules_on_branch = [gh.api(f"repos/{repo}/rulesets/{r['id']}") for r in rulesets if r.get("target") == "branch"]
    active = [r for r in rules_on_branch if r.get("enforcement") == "active"]
    if not active:
        return audit_classic(repo, branch)
    rules = [rule for r in active for rule in r.get("rules", [])]
    types = {r["type"] for r in rules}
    for t in ("pull_request", "non_fast_forward", "deletion", "required_status_checks"):
        if t not in types:
            problems.append(f"branch ruleset lacks the `{t}` rule")
    checks = {
        (c["context"], c.get("integration_id"))
        for r in rules if r["type"] == "required_status_checks"
        for c in r["parameters"].get("required_status_checks", [])
    }
    for name in REQUIRED:
        if (name, ACTIONS_APP) not in checks:
            problems.append(f"required check `{name}` from GitHub Actions is missing")
    for r in active:
        if r.get("bypass_actors"):
            problems.append(f"ruleset `{r['name']}` has bypass actors")
    return problems


def audit_bypasses(repo: str) -> list[str]:
    try:
        suites = gh.api(f"repos/{repo}/rulesets/rule-suites?rule_suite_result=bypass&time_period=quarter",
                        paginate=True, accept_404=True) or []
    except gh.Forbidden:
        return []
    return [f"bypass by {s.get('actor_name')} on {s.get('ref')} at {s.get('pushed_at')}" for s in suites]


def audit_fork_policy(repo: str, visibility: str) -> list[str]:
    if visibility != "public":
        return []
    policy = gh.api(f"repos/{repo}/actions/permissions/fork-pr-contributor-approval", accept_404=True) or {}
    if policy.get("approval_policy") != "all_external_contributors":
        return [f"fork run approval is `{policy.get('approval_policy')}`, not all_external_contributors"]
    return []


def audit_run(repo: str, run: dict, kit: str, allowed: set) -> list[str]:
    problems = []
    kit_self = repo == kit
    path = KIT_CI if kit_self else CALLER
    if run.get("path") != path:
        problems.append(f"check came from `{run.get('path')}`, not {path}")
    refs = run.get("referenced_workflows") or []
    want = {f"{kit}/.github/workflows/piv.yml"}
    got = {r["path"].split("@", 1)[0] for r in refs}
    if got != want:
        problems.append(f"run calls {sorted(got) or 'nothing'}, not exactly the kit")
    for r in refs:
        # The kit runs its own head, so any SHA of the kit's own workflow is its own.
        if not kit_self and r["path"].startswith(kit + "/") and r.get("sha") not in allowed:
            problems.append(f"run calls the kit at {str(r.get('sha'))[:12]}, which is not an allowed SHA")
    return problems


def allowed_pins(base_pin, head_pin, releases: dict) -> set:
    """The base pin is allowed. A pull request may move the pin to a newer release only."""
    allowed = {base_pin} if base_pin in releases else set()
    if head_pin in releases and (
        base_pin not in releases or version_key(releases[head_pin]) >= version_key(releases[base_pin])
    ):
        allowed.add(head_pin)
    return allowed


def _file(repo: str, path: str, ref: str) -> str | None:
    meta = gh.api(f"repos/{repo}/contents/{path}?ref={ref}", accept_404=True)
    if not meta or "content" not in meta:
        return None
    return base64.b64decode(meta["content"]).decode(errors="replace")


def audit_caller(repo: str, head: str, kit: str, releases: dict, visibility: str) -> list[str]:
    """The head caller must be the kit template at the pinned release, byte for byte.

    The ruleset matches checks by name only. Any other job in the caller could report a
    required name, so the caller may hold nothing but the template.
    """
    pin = _pin_at(repo, head, kit)
    if pin not in releases:
        return [f"{CALLER} does not pin a release of {kit}"]
    template = _file(kit, "templates/caller.yml", pin)
    if template is None:
        return [f"the kit at {releases[pin]} has no caller template"]
    want = template.replace("{{KIT_SHA}}", pin).replace("{{KIT_TAG}}", releases[pin])
    if _file(repo, CALLER, head) != want:
        return [f"{CALLER} differs from the caller template of {releases[pin]}"]
    return []


def audit_pr(repo: str, pr: dict, kit: str, releases: dict, visibility: str) -> list[str]:
    """The checks on the pull request head must come from the real caller and the real kit."""
    head, base = pr["head"]["sha"], pr["base"]["sha"]
    kit_self = repo == kit
    problems = [] if kit_self else [
        f"PR {pr['number']}: {p}" for p in audit_caller(repo, head, kit, releases, visibility)]
    allowed = allowed_pins(_pin_at(repo, base, kit), _pin_at(repo, head, kit), releases)
    runs = gh.api(f"repos/{repo}/commits/{head}/check-runs?filter=all&per_page=100", paginate=True)
    for name in (KIT_REQUIRED if kit_self else REQUIRED):
        # Each workflow run is its own check suite. A rerun adds a run to a suite. An edit or a
        # reopen adds a suite. Every suite's newest run must come from the real caller and kit.
        # The newest run of all decides the verdict.
        newest = {}
        for r in runs:
            if r["name"] == name:
                suite = r["check_suite"]["id"]
                if suite not in newest or r.get("id", 0) > newest[suite].get("id", 0):
                    newest[suite] = r
        named = sorted(newest.values(), key=lambda r: r.get("id", 0))
        if not named:
            problems.append(f"PR {pr['number']}: no `{name}` check on head {head[:12]}")
            continue
        latest = named[-1]
        if latest.get("conclusion") != "success":
            problems.append(f"PR {pr['number']}: `{name}` concluded {latest.get('conclusion') or 'nothing yet'}")
        for cr in named:
            app = (cr.get("app") or {}).get("id")
            if app != ACTIONS_APP:
                problems.append(f"PR {pr['number']}: `{name}` came from app {app}")
                continue
            suite = cr["check_suite"]["id"]
            wf_runs = gh.api(f"repos/{repo}/actions/runs?check_suite_id={suite}")["workflow_runs"]
            if not wf_runs:
                problems.append(f"PR {pr['number']}: `{name}` has no workflow run")
            for run in wf_runs:
                problems += [f"PR {pr['number']}: `{name}` {p}" for p in audit_run(repo, run, kit, allowed)]
    return problems


def audit_commits(repo: str, branch: str, kit: str, releases: dict, limit: int, visibility: str) -> list[str]:
    problems = []
    for c in gh.api(f"repos/{repo}/commits?sha={branch}&per_page={limit}"):
        sha = c["sha"]
        if not c.get("parents"):
            break  # The root commit comes before any pull request.
        pulls = [p for p in gh.api(f"repos/{repo}/commits/{sha}/pulls") if p.get("merged_at")]
        if not pulls:
            problems.append(f"commit {sha[:12]} reached {branch} with no merged pull request")
            continue
        for pr in pulls:
            problems += audit_pr(repo, pr, kit, releases, visibility)
        # Stop at adoption. A commit whose parent had no caller came before the kit.
        parents = c.get("parents") or []
        if repo != kit and (not parents or _pin_at(repo, parents[0]["sha"], kit) is None):
            break
    return sorted(set(problems))


def main(args) -> int:
    gh.require_login(args.login)
    kit = args.kit_repository
    releases = gh.release_shas(kit)
    if args.pr is not None:
        if len(args.repo) != 1:
            print("piv audit: --pr needs exactly one --repo")
            return 2
        repo = args.repo[0]
        vis = gh.api(f"repos/{repo}").get("visibility", "private")
        problems = audit_pr(repo, gh.api(f"repos/{repo}/pulls/{args.pr}"), kit, releases, vis)
        for p in problems:
            print(f"  - {p}")
        print(f"piv audit: {repo} PR {args.pr}, {len(problems)} finding(s)")
        return 1 if problems else 0
    repos = args.repo or gh.selected_repos(args.owner, args.topic)
    total = 0
    for repo in repos:
        problems = []
        vis = "?"
        try:
            meta = gh.api(f"repos/{repo}")
            vis = meta.get("visibility", "private")
            problems += audit_rulesets(repo, vis, meta["default_branch"])
            problems += audit_bypasses(repo)
            problems += audit_fork_policy(repo, vis)
            problems += audit_commits(repo, meta["default_branch"], kit, releases, args.limit, vis)
        except gh.GhError as exc:
            # One repository must not stop the audit of the others.
            problems.append(f"audit failed: {exc}")
        print(f"{repo} ({vis}): {len(problems)} finding(s)")
        for p in problems:
            print(f"  - {p}")
        total += len(problems)
    print(f"piv audit: {len(repos)} repositories, {total} finding(s)")
    return 1 if total else 0


def merge_preconditions(pr: dict, default_branch: str | None) -> list[str]:
    problems = []
    if pr.get("state") != "open":
        problems.append(f"PR {pr.get('number')} is {pr.get('state')}, not open")
    if (pr.get("base") or {}).get("ref") != default_branch:
        problems.append(f"PR {pr.get('number')} targets {(pr.get('base') or {}).get('ref')}, not {default_branch}")
    return problems


def merge_command(repo: str, number: int, head: str) -> list[str]:
    """Merge only the head that was audited. A push after the audit makes GitHub refuse."""
    return ["gh", "pr", "merge", str(number), "--repo", repo, "--squash", "--match-head-commit", head]


def merge(args) -> int:
    """`piv merge`: run `audit --pr`, then squash-merge only when it finds nothing.

    It never passes `--admin`, so a red required check still blocks the merge.
    """
    gh.require_login(args.login)
    kit = args.kit_repository
    releases = gh.release_shas(kit)
    meta = gh.api(f"repos/{args.repo}")
    vis = meta.get("visibility", "private")
    pr = gh.api(f"repos/{args.repo}/pulls/{args.pr}")
    problems = merge_preconditions(pr, meta.get("default_branch"))
    for status in ("queued", "in_progress"):
        busy = gh.api(f"repos/{args.repo}/actions/runs?head_sha={pr['head']['sha']}&status={status}")
        if (busy or {}).get("total_count"):
            problems.append(f"PR {args.pr} has a workflow run {status.replace('_', ' ')}. Wait for it.")
    problems += audit_pr(args.repo, pr, kit, releases, vis)
    for p in problems:
        print(f"  - {p}")
    if problems:
        print(f"piv merge: {args.repo} PR {args.pr} not merged, {len(problems)} finding(s)")
        return 1
    proc = subprocess.run(merge_command(args.repo, args.pr, pr["head"]["sha"]), capture_output=True, text=True)
    print(proc.stdout.strip() or proc.stderr.strip())
    return proc.returncode
