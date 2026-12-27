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

import re
import sys

from . import gh, version_key

REQUIRED = ("piv / rules", "piv / scan")
ACTIONS_APP = 15368
CALLER = ".github/workflows/piv.yml"


def _pin_at(repo: str, sha: str, kit: str) -> str | None:
    meta = gh.api(f"repos/{repo}/contents/{CALLER}?ref={sha}", accept_404=True)
    if not meta or "content" not in meta:
        return None
    import base64
    text = base64.b64decode(meta["content"]).decode(errors="replace")
    m = re.search(re.escape(kit) + r"/\.github/workflows/piv\.yml@([0-9a-f]{40})", text)
    return m.group(1) if m else None


def audit_rulesets(repo: str, visibility: str) -> list[str]:
    problems = []
    rulesets = gh.api(f"repos/{repo}/rulesets?includes_parents=true", paginate=True, accept_404=True)
    if rulesets is None:
        return ["rulesets API not available. Checks are advisory here."]
    branch = [gh.api(f"repos/{repo}/rulesets/{r['id']}") for r in rulesets if r.get("target") == "branch"]
    active = [r for r in branch if r.get("enforcement") == "active"]
    if not active:
        return ["no active branch ruleset. The piv checks are not required."]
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
    suites = gh.api(f"repos/{repo}/rulesets/rule-suites?rule_suite_result=bypass&time_period=month",
                    paginate=True, accept_404=True) or []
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
    if run.get("path") != CALLER:
        problems.append(f"check came from `{run.get('path')}`, not {CALLER}")
    refs = run.get("referenced_workflows") or []
    want = {f"{kit}/.github/workflows/piv.yml"}
    got = {r["path"].split("@", 1)[0] for r in refs}
    if got != want:
        problems.append(f"run calls {sorted(got) or 'nothing'}, not exactly the kit")
    for r in refs:
        if r["path"].startswith(kit + "/") and r.get("sha") not in allowed:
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


def audit_pr(repo: str, pr: dict, kit: str, releases: dict) -> list[str]:
    """The checks on the pull request head must come from the real caller and the real kit."""
    problems = []
    head, base = pr["head"]["sha"], pr["base"]["sha"]
    allowed = allowed_pins(_pin_at(repo, base, kit), _pin_at(repo, head, kit), releases)
    runs = gh.api(f"repos/{repo}/commits/{head}/check-runs?per_page=100")["check_runs"]
    for name in REQUIRED:
        named = [r for r in runs if r["name"] == name]
        if not named:
            problems.append(f"PR {pr['number']}: no `{name}` check on head {head[:12]}")
            continue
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


def audit_commits(repo: str, branch: str, kit: str, releases: dict, limit: int) -> list[str]:
    problems = []
    for c in gh.api(f"repos/{repo}/commits?sha={branch}&per_page={limit}"):
        sha = c["sha"]
        pulls = [p for p in gh.api(f"repos/{repo}/commits/{sha}/pulls") if p.get("merged_at")]
        if not pulls:
            problems.append(f"commit {sha[:12]} reached {branch} with no merged pull request")
            continue
        problems += audit_pr(repo, pulls[0], kit, releases)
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
        problems = audit_pr(repo, gh.api(f"repos/{repo}/pulls/{args.pr}"), kit, releases)
        for p in problems:
            print(f"  - {p}")
        print(f"piv audit: {repo} PR {args.pr}, {len(problems)} finding(s)")
        return 1 if problems else 0
    repos = args.repo or gh.selected_repos(args.owner, args.topic)
    total = 0
    for repo in repos:
        meta = gh.api(f"repos/{repo}")
        vis = meta.get("visibility", "private")
        problems = []
        problems += audit_rulesets(repo, vis)
        problems += audit_bypasses(repo)
        problems += audit_fork_policy(repo, vis)
        problems += audit_commits(repo, meta["default_branch"], kit, releases, args.limit)
        print(f"{repo} ({vis}): {len(problems)} finding(s)")
        for p in problems:
            print(f"  - {p}")
        total += len(problems)
    print(f"piv audit: {len(repos)} repositories, {total} finding(s)")
    return 1 if total else 0
