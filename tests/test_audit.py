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


def caller(pin):
    text = f"jobs:\n  piv:\n    uses: {KIT}/.github/workflows/piv.yml@{pin} # v1\n"
    return {"content": base64.b64encode(text.encode()).decode()}


def run(path=".github/workflows/piv.yml", refs=None):
    if refs is None:
        refs = [{"path": f"{KIT}/.github/workflows/piv.yml@{V1}", "sha": V1}]
    return {"workflow_runs": [{"path": path, "referenced_workflows": refs}]}


class FakeApi:
    def __init__(self, base_pin=V1, head_pin=V1, runs=None, names=audit.REQUIRED, app=audit.ACTIONS_APP):
        self.routes = {
            f"repos/{REPO}/contents/{audit.CALLER}?ref=base": caller(base_pin),
            f"repos/{REPO}/contents/{audit.CALLER}?ref=head": caller(head_pin),
            f"repos/{REPO}/commits/head/check-runs?per_page=100": {"check_runs": [
                {"name": n, "app": {"id": app}, "check_suite": {"id": i}} for i, n in enumerate(names)
            ]},
        }
        for i, _ in enumerate(names):
            self.routes[f"repos/{REPO}/actions/runs?check_suite_id={i}"] = runs or run()

    def __call__(self, path, **_):
        return self.routes[path]


PR = {"number": 7, "head": {"sha": "head"}, "base": {"sha": "base"}}


class AuditPr(unittest.TestCase):
    def check(self, api):
        old = gh.api
        gh.api = api
        try:
            return audit.audit_pr(REPO, PR, KIT, RELEASES)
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


if __name__ == "__main__":
    unittest.main()
