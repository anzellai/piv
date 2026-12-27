import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runner"))

from pivkit import audit, gh  # noqa: E402

KIT = "anzellai/piv"
REPO = "o/r"
V1 = "1" * 40
V2 = "2" * 40
FORK = "9" * 40
RELEASES = {V1: "v1.0.0", V2: "v1.1.0"}


TEMPLATE = "jobs:\n  piv:\n    uses: anzellai/piv/.github/workflows/piv.yml@{{KIT_SHA}} # {{KIT_TAG}}\n"


def b64(text):
    return {"content": base64.b64encode(text.encode()).decode()}


def caller(pin, extra=""):
    tag = RELEASES.get(pin, "v9.9.9")
    return b64(TEMPLATE.replace("{{KIT_SHA}}", pin).replace("{{KIT_TAG}}", tag) + extra)


def run(path=".github/workflows/piv.yml", refs=None):
    if refs is None:
        refs = [{"path": f"{KIT}/.github/workflows/piv.yml@{V1}", "sha": V1}]
    return {"workflow_runs": [{"path": path, "referenced_workflows": refs}]}


class FakeApi:
    def __init__(self, base_pin=V1, head_pin=V1, runs=None, names=audit.REQUIRED, app=audit.ACTIONS_APP,
                 extra="", conclusion="success"):
        self.routes = {
            f"repos/{REPO}/contents/{audit.CALLER}?ref=base": caller(base_pin),
            f"repos/{REPO}/contents/{audit.CALLER}?ref=head": caller(head_pin, extra),
            f"repos/{REPO}/commits/head/check-runs?filter=all&per_page=100": [
                {"name": n, "app": {"id": app}, "check_suite": {"id": i}, "conclusion": conclusion}
                for i, n in enumerate(names)
            ],
        }
        for pin in RELEASES:
            self.routes[f"repos/{KIT}/contents/templates/caller.yml?ref={pin}"] = b64(TEMPLATE)
        for i, _ in enumerate(names):
            self.routes[f"repos/{REPO}/actions/runs?check_suite_id={i}"] = runs or run()

    def __call__(self, path, accept_404=False, **_):
        if accept_404 and path not in self.routes:
            return None
        return self.routes[path]


PR = {"number": 7, "head": {"sha": "head"}, "base": {"sha": "base"}}


class AuditPr(unittest.TestCase):
    def check(self, api):
        old = gh.api
        gh.api = api
        try:
            return audit.audit_pr(REPO, PR, KIT, RELEASES, "private")
        finally:
            gh.api = old

    def test_real_caller_passes(self):
        self.assertEqual(self.check(FakeApi()), [])

    def test_fake_caller_calling_a_local_workflow_fails(self):
        refs = [{"path": f"{REPO}/.github/workflows/fake.yml@head", "sha": "head"}]
        problems = self.check(FakeApi(runs=run(refs=refs)))
        self.assertTrue(any("PR 7: `piv / rules` run calls" in p for p in problems), problems)

    def test_second_workflow_with_the_same_check_name_fails(self):
        problems = self.check(FakeApi(runs=run(path=".github/workflows/other.yml")))
        self.assertTrue(any("check came from `.github/workflows/other.yml`" in p for p in problems), problems)

    def test_extra_job_in_the_real_caller_fails(self):
        extra = "  fake:\n    name: piv / rules\n    runs-on: ubuntu-latest\n    steps:\n      - run: exit 0\n"
        problems = self.check(FakeApi(extra=extra))
        self.assertTrue(any("differs from the caller template" in p for p in problems), problems)

    def test_newest_suite_decides_and_every_suite_is_audited(self):
        api = FakeApi(names=("piv / rules", "piv / rules", "piv / scan"))
        runs = api.routes[f"repos/{REPO}/commits/head/check-runs?filter=all&per_page=100"]
        for i, r in enumerate(runs):
            r["id"] = 10 + i
        old = gh.api
        gh.api = api
        try:
            self.assertEqual(audit.audit_pr(REPO, PR, KIT, RELEASES, "private"), [])
            runs[1]["conclusion"] = "failure"  # the newest suite of `piv / rules` failed
            problems = audit.audit_pr(REPO, PR, KIT, RELEASES, "private")
            self.assertTrue(any("`piv / rules` concluded failure" in p for p in problems), problems)
            runs[1]["conclusion"], runs[0]["conclusion"] = "success", "failure"  # an older suite failed
            self.assertEqual(audit.audit_pr(REPO, PR, KIT, RELEASES, "private"), [])
        finally:
            gh.api = old

    def test_failed_conclusion_fails(self):
        problems = self.check(FakeApi(conclusion="failure"))
        self.assertTrue(any("concluded failure" in p for p in problems), problems)

    def test_missing_check_fails(self):
        problems = self.check(FakeApi(names=("piv / rules",)))
        self.assertTrue(any("no `piv / scan` check" in p for p in problems), problems)

    def test_check_from_another_app_fails(self):
        problems = self.check(FakeApi(app=1))
        self.assertTrue(any("came from app 1" in p for p in problems), problems)

    def test_fork_only_sha_fails(self):
        refs = [{"path": f"{KIT}/.github/workflows/piv.yml@{FORK}", "sha": FORK}]
        problems = self.check(FakeApi(head_pin=FORK, runs=run(refs=refs)))
        self.assertTrue(any("not an allowed SHA" in p for p in problems), problems)

    def test_move_to_newer_release_passes(self):
        refs = [{"path": f"{KIT}/.github/workflows/piv.yml@{V2}", "sha": V2}]
        self.assertEqual(self.check(FakeApi(head_pin=V2, runs=run(refs=refs))), [])

    def test_move_back_to_older_release_fails(self):
        refs = [{"path": f"{KIT}/.github/workflows/piv.yml@{V1}", "sha": V1}]
        problems = self.check(FakeApi(base_pin=V2, head_pin=V1, runs=run(refs=refs)))
        self.assertTrue(any("not an allowed SHA" in p for p in problems), problems)


class Pins(unittest.TestCase):
    def test_allowed_pins(self):
        self.assertEqual(audit.allowed_pins(V1, V2, RELEASES), {V1, V2})
        self.assertEqual(audit.allowed_pins(V2, V1, RELEASES), {V2})
        self.assertEqual(audit.allowed_pins(None, V1, RELEASES), {V1})
        self.assertEqual(audit.allowed_pins(V1, FORK, RELEASES), {V1})


class Rulesets(unittest.TestCase):
    def rules(self, checks, bypass=()):
        rs = {"id": 1, "name": "main", "target": "branch", "enforcement": "active",
              "bypass_actors": list(bypass), "rules": [
                  {"type": "pull_request"}, {"type": "non_fast_forward"}, {"type": "deletion"},
                  {"type": "required_status_checks", "parameters": {"required_status_checks": [
                      {"context": c, "integration_id": audit.ACTIONS_APP} for c in checks]}}]}
        routes = {f"repos/{REPO}/rulesets?includes_parents=true": [rs], f"repos/{REPO}/rulesets/1": rs}
        old = gh.api
        gh.api = lambda path, **_: routes[path]
        try:
            return audit.audit_rulesets(REPO, "private")
        finally:
            gh.api = old

    def test_full_ruleset_passes(self):
        self.assertEqual(self.rules(audit.REQUIRED), [])

    def test_bypass_actor_is_reported(self):
        problems = self.rules(audit.REQUIRED, bypass=[{"actor_type": "RepositoryRole"}])
        self.assertTrue(any("bypass actors" in p for p in problems), problems)

    def test_missing_required_check_is_reported(self):
        problems = self.rules(("piv / rules",))
        self.assertTrue(any("`piv / scan`" in p for p in problems), problems)


class Classic(unittest.TestCase):
    def audit(self, prot):
        routes = {f"repos/{REPO}/rulesets?includes_parents=true": [],
                  f"repos/{REPO}/branches/main/protection": prot}
        old = gh.api
        gh.api = lambda path, **_: routes[path]
        try:
            return audit.audit_rulesets(REPO, "public", "main")
        finally:
            gh.api = old

    def test_classic_protection_with_both_checks_passes(self):
        prot = {"required_status_checks": {"checks": [
            {"context": n, "app_id": audit.ACTIONS_APP} for n in audit.REQUIRED]},
            "allow_force_pushes": {"enabled": False}, "allow_deletions": {"enabled": False}}
        self.assertEqual(self.audit(prot), [])

    def test_classic_protection_without_checks_fails(self):
        problems = self.audit({"required_status_checks": {"checks": []}})
        self.assertEqual(len(problems), 2, problems)

    def test_no_protection_at_all_fails(self):
        self.assertTrue(self.audit(None))


class KitSelf(unittest.TestCase):
    def test_kit_pull_request_uses_its_ci_and_needs_test(self):
        names = audit.KIT_REQUIRED
        checks = [{"name": n, "app": {"id": audit.ACTIONS_APP}, "check_suite": {"id": 0}, "conclusion": "success"}
                  for n in names]
        refs = [{"path": f"{KIT}/.github/workflows/piv.yml@{'5' * 40}", "sha": "5" * 40}]
        routes = {
            f"repos/{KIT}/contents/{audit.CALLER}?ref=base": None,
            f"repos/{KIT}/contents/{audit.CALLER}?ref=head": None,
            f"repos/{KIT}/commits/head/check-runs?filter=all&per_page=100": checks,
            f"repos/{KIT}/actions/runs?check_suite_id=0": {"workflow_runs": [
                {"path": audit.KIT_CI, "referenced_workflows": refs}]},
        }
        old = gh.api
        gh.api = lambda path, **_: routes[path]
        try:
            self.assertEqual(audit.audit_pr(KIT, PR, KIT, RELEASES, "public"), [])
            routes[f"repos/{KIT}/commits/head/check-runs?filter=all&per_page=100"] = checks[:2]
            problems = audit.audit_pr(KIT, PR, KIT, RELEASES, "public")
            self.assertTrue(any("no `test` check" in p for p in problems), problems)
        finally:
            gh.api = old


class Merge(unittest.TestCase):
    def test_merge_needs_an_open_pull_request_on_the_default_branch(self):
        ok = {"number": 7, "state": "open", "base": {"ref": "main"}}
        self.assertEqual(audit.merge_preconditions(ok, "main"), [])
        self.assertTrue(audit.merge_preconditions(dict(ok, state="closed"), "main"))
        self.assertTrue(audit.merge_preconditions(dict(ok, base={"ref": "x"}), "main"))

    def test_merge_binds_the_audited_head(self):
        cmd = audit.merge_command(REPO, 7, "a" * 40)
        self.assertEqual(cmd[cmd.index("--match-head-commit") + 1], "a" * 40)
        self.assertNotIn("--admin", cmd)


class Walk(unittest.TestCase):
    def test_walk_stops_at_adoption(self):
        commits = [{"sha": "c2", "parents": [{"sha": "c1"}]}, {"sha": "c1", "parents": [{"sha": "c0"}]},
                   {"sha": "c0", "parents": []}]
        seen = []
        routes = {f"repos/{REPO}/commits?sha=main&per_page=20": commits,
                  f"repos/{REPO}/contents/{audit.CALLER}?ref=c1": caller(V1),
                  f"repos/{REPO}/contents/{audit.CALLER}?ref=c0": None}
        for sha in ("c2", "c1", "c0"):
            routes[f"repos/{REPO}/commits/{sha}/pulls"] = [{"merged_at": "x", "number": sha}]
        old_api, old_pr = gh.api, audit.audit_pr
        gh.api = lambda path, **_: routes[path]
        audit.audit_pr = lambda repo, pr, *a: seen.append(pr["number"]) or []
        try:
            audit.audit_commits(REPO, "main", KIT, RELEASES, 20, "private")
        finally:
            gh.api, audit.audit_pr = old_api, old_pr
        self.assertEqual(seen, ["c2", "c1"])


class Tags(unittest.TestCase):
    def test_two_tags_on_one_commit_keep_the_highest(self):
        refs = [{"ref": "refs/tags/v1.1.0", "object": {"sha": V1, "type": "commit"}},
                {"ref": "refs/tags/v1.0.0", "object": {"sha": V1, "type": "commit"}}]
        old = gh.api
        gh.api = lambda path, **_: {"status": "ahead"} if "/compare/" in path else refs
        try:
            self.assertEqual(gh.release_shas(KIT), {V1: "v1.1.0"})
        finally:
            gh.api = old

    def test_tag_off_main_is_no_release(self):
        refs = [{"ref": "refs/tags/v1.0.0", "object": {"sha": V1, "type": "commit"}},
                {"ref": "refs/tags/v1.1.0", "object": {"sha": V2, "type": "commit"}}]
        status = {V1: "ahead", V2: "diverged"}
        old = gh.api
        gh.api = lambda path, **_: {"status": status[path.split("/compare/")[1][:40]]} if "/compare/" in path else refs
        try:
            self.assertEqual(gh.release_shas(KIT), {V1: "v1.0.0"})
        finally:
            gh.api = old


class Reruns(unittest.TestCase):
    def test_a_rerun_in_one_suite_is_not_a_duplicate(self):
        api = FakeApi()
        runs = api.routes[f"repos/{REPO}/commits/head/check-runs?filter=all&per_page=100"]
        for i, r in enumerate(runs):
            r["id"] = 10 + i
        # An older failed attempt of `piv / rules` in the same suite as the newer success.
        runs.append({"name": "piv / rules", "app": {"id": audit.ACTIONS_APP}, "check_suite": {"id": 0},
                     "conclusion": "failure", "id": 1})
        old = gh.api
        gh.api = api
        try:
            self.assertEqual(audit.audit_pr(REPO, PR, KIT, RELEASES, "private"), [])
        finally:
            gh.api = old


class Forbidden(unittest.TestCase):
    def test_403_on_rulesets_is_advisory(self):
        def api(path, **_):
            raise gh.Forbidden("HTTP 403")
        old = gh.api
        gh.api = api
        try:
            problems = audit.audit_rulesets(REPO, "private", "main")
            self.assertEqual(len(problems), 1)
            self.assertIn("advisory", problems[0])
            self.assertEqual(audit.audit_bypasses(REPO), [])
        finally:
            gh.api = old


if __name__ == "__main__":
    unittest.main()
