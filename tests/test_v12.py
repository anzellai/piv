"""Tests for PIV 1.2 (src/piv). Scanner tests need the pinned tools and the network."""

import datetime
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from piv import CONTRACT  # noqa: E402
from piv import adopt, config, conform, render, review, stages  # noqa: E402
from piv.host import Context  # noqa: E402
from piv.util import Git, PivError  # noqa: E402

TODAY = datetime.date(2026, 12, 28)
WF = "jobs:\n  t:\n    steps:\n      - uses: {}\n      - run: make\n"



def sh(cwd, *args):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Repo:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="piv-test-")
        self.origin = os.path.join(self.tmp, "origin.git")
        self.path = os.path.join(self.tmp, "w")
        sh(self.tmp, "git", "init", "-q", "--bare", self.origin)
        sh(self.tmp, "git", "init", "-q", "-b", "main", self.path)
        sh(self.path, "git", "config", "user.name", "t")
        sh(self.path, "git", "config", "user.email", "t@example.com")
        sh(self.path, "git", "remote", "add", "origin", self.origin)
        self.git = Git(self.path)

    def write(self, rel, text):
        full = os.path.join(self.path, rel)
        os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(text)

    def commit(self, msg, *extra):
        sh(self.path, "git", "add", "-A")
        sh(self.path, "git", "commit", "-q", "--allow-empty", "-m", msg, *extra)
        return self.git.rev("HEAD")

    def push(self):
        sh(self.path, "git", "push", "-q", "origin", "HEAD:main")
        sh(self.path, "git", "fetch", "-q", "origin")
        sh(self.path, "git", "remote", "set-head", "origin", "main")

    def adopt(self):
        writes, s, _n = adopt.plan(self.path, TODAY)
        adopt.apply(self.path, writes)
        return s

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.r.write("README.md", "# demo\n")
        self.r.write("app.py", "print(1)\n")
        self.r.commit("feat: start")

    def tearDown(self):
        self.r.close()

    def adopted(self):
        self.r.adopt()
        self.r.commit("ci: adopt PIV")
        self.r.push()
        return self.r.git.rev("HEAD")


class TestAdopt(Base):
    def test_fresh_adoption_conforms(self):
        self.r.adopt()
        s = conform.load_head(self.r.path)
        self.assertEqual(s.contract, CONTRACT)
        self.assertEqual(conform.check(self.r.path, s, None, TODAY), [])

    def test_adopt_is_idempotent(self):
        self.r.adopt()
        writes, _s, _n = adopt.plan(self.r.path, TODAY)
        self.assertEqual(writes, {})

    def test_adopt_keeps_site(self):
        self.r.adopt()
        before = Path(self.r.path, "piv.toml").read_text()
        self.assertNotIn("site", before)
        self.assertNotIn("piv.toml", adopt.plan(self.r.path, TODAY)[0])
        Path(self.r.path, "piv.toml").write_text(before.replace("high_risk = []", 'high_risk = []\nsite = ["content/*"]'))
        self.r.adopt()
        writes, s, _n = adopt.plan(self.r.path, TODAY)
        self.assertEqual(writes, {})
        self.assertEqual(s.site, ["content/*"])
        self.assertEqual(config.parse(Path(self.r.path, "piv.toml").read_text()).site, ["content/*"])

    def test_from_11_gives_the_same_files_as_fresh(self):
        fresh = Repo()
        try:
            fresh.write("README.md", "# demo\n")
            fresh.commit("feat: start")
            fresh.adopt()
            self.r.write(".piv/PIV.md", "old method\n")
            self.r.write("piv.toml", "[tier]\nr2 = []\n\n[checks]\ntitle_max = 100\n")
            self.r.write("AGENTS.md", "# Agents\n\n<!-- piv:begin -->\n## PIV method\nold\n<!-- piv:end -->\n")
            self.r.write("CLAUDE.md", "@AGENTS.md\n")
            self.r.adopt()
            self.assertFalse(os.path.exists(os.path.join(self.r.path, ".piv")))
            for p in ["AGENTS.md", "CLAUDE.md", "piv.toml", render.GITHUB_SHIM, *render.LAYOUT]:
                with open(os.path.join(self.r.path, p)) as a, open(os.path.join(fresh.path, p)) as b:
                    self.assertEqual(a.read(), b.read(), p)
        finally:
            fresh.close()

    def test_11_settings_carry_over(self):
        self.r.write(".piv/PIV.md", "x\n")
        self.r.write("piv.toml", '[tier]\nr2 = ["deploy/**"]\n\n[checks]\ntitle_max = 72\n')
        s = self.r.adopt()
        self.assertEqual(s.title_max, 72)
        self.assertEqual(s.high_risk, ["deploy/**"])

    def test_claude_md_keeps_its_text_and_gains_the_import(self):
        self.r.write("CLAUDE.md", "# Claude notes\nBe brief.\n")
        self.r.adopt()
        with open(os.path.join(self.r.path, "CLAUDE.md")) as fh:
            text = fh.read()
        self.assertTrue(text.startswith("@AGENTS.md\n"))
        self.assertIn("Be brief.", text)

    def test_existing_agents_text_is_kept(self):
        self.r.write("AGENTS.md", "# Agents\n\nUse tabs.\n")
        self.r.adopt()
        with open(os.path.join(self.r.path, "AGENTS.md")) as fh:
            text = fh.read()
        self.assertIn("Use tabs.", text)
        self.assertEqual(text.count(render.BLOCK_BEGIN), 1)

    def test_gitlab_host(self):
        self.r.write(".gitlab-ci.yml", "test:\n  script: [make]\n")
        s = self.r.adopt()
        self.assertEqual(s.host, "gitlab")
        with open(os.path.join(self.r.path, ".gitlab-ci.yml")) as fh:
            self.assertIn(render.GITLAB_INCLUDE, fh.read())
        self.assertTrue(os.path.isfile(os.path.join(self.r.path, render.GITLAB_SHIM)))
        self.assertEqual(conform.check(self.r.path, conform.load_head(self.r.path), None, TODAY), [])

    def test_missing_tests_get_an_expiring_exception(self):
        s = self.r.adopt()
        rules = {e.rule: e.expires for e in s.exceptions}
        self.assertEqual(rules["results.logic"], TODAY + datetime.timedelta(days=90))


class TestConform(Base):
    def keys(self):
        return [f.key for f in conform.check(self.r.path, conform.load_head(self.r.path), None, TODAY) if f.blocking]

    def test_edited_block_fails(self):
        self.r.adopt()
        with open(os.path.join(self.r.path, "AGENTS.md")) as fh:
            text = fh.read()
        self.r.write("AGENTS.md", text.replace("These rules are mandatory.", "These rules are optional."))
        self.assertIn("conform.agents", self.keys())

    def test_edited_shim_fails(self):
        self.r.adopt()
        with open(os.path.join(self.r.path, render.GITHUB_SHIM)) as fh:
            text = fh.read()
        self.r.write(render.GITHUB_SHIM, text.replace("python3 -I", "true ||"))
        self.assertIn("conform.shim", self.keys())

    def test_claude_without_import_fails(self):
        self.r.adopt()
        self.r.write("CLAUDE.md", "nothing\n")
        self.assertIn("conform.claude", self.keys())

    def test_expired_exception_fails(self):
        self.r.adopt()
        s = conform.load_head(self.r.path)
        out = conform.check(self.r.path, s, None, TODAY + datetime.timedelta(days=91))
        self.assertIn("conform.exception", [f.key for f in out])

    def test_missing_layout_fails(self):
        self.r.adopt()
        os.remove(os.path.join(self.r.path, "SECURITY.md"))
        self.assertIn("conform.layout", self.keys())

    def test_named_check_workflow_with_path_filter_fails(self):
        self.r.adopt()
        s = conform.load_head(self.r.path)
        s.checks, s.workflows = ["test"], ["ci.yml"]
        self.r.write(".github/workflows/ci.yml", "on:\n  pull_request:\n    paths-ignore: ['**/*.md']\n")
        self.assertIn("conform.checks", [f.key for f in conform.check(self.r.path, s, None, TODAY) if f.blocking])
        self.r.write(".github/workflows/ci.yml", "on:\n  pull_request:\n")
        self.assertNotIn("conform.checks", [f.key for f in conform.check(self.r.path, s, None, TODAY)])

    def test_checks_need_workflows(self):
        with self.assertRaises(PivError):
            config.parse('[test]\nchecks = ["test"]\n')

    def test_11_settings_fail_with_advice(self):
        self.r.write("piv.toml", "[tier]\nr2 = []\n")
        self.assertIsNone(conform.load_head(self.r.path))
        self.assertIn("conform.settings", [f.key for f in conform.check(self.r.path, None, None, TODAY)])


class TestContracts(Base):
    def test_newer_kit_contract_only_warns(self):
        from unittest import mock
        self.r.adopt()
        newer = dict(render.CONTRACTS[CONTRACT], checkout="actions/checkout@" + "0" * 40 + " # v9")
        with mock.patch.dict(render.CONTRACTS, {"9.9": newer}), mock.patch.object(conform, "CONTRACT", "9.9"):
            out = conform.check(self.r.path, conform.load_head(self.r.path), None, TODAY)
        self.assertEqual([(f.key, f.blocking) for f in out], [("conform.contract", False)])

    def test_unknown_contract_fails(self):
        self.r.adopt()
        s = conform.load_head(self.r.path)
        s.contract = "1.9"
        self.assertIn("conform.contract", [f.key for f in conform.check(self.r.path, s, None, TODAY) if f.blocking])

    def test_contract_13_shim_retries_downloads(self):
        for host in ("github", "gitlab"):
            text = render.shim(config.Settings(contract="1.3", host=host))[1]
            curls = [l for l in text.splitlines() if "curl " in l]
            self.assertTrue(curls and all("--retry 5" in l for l in curls), host)
            self.assertIn("for i in 1 2 3 4 5; do", text)
        old = render.github(config.Settings(contract="1.2"))
        self.assertNotIn("--retry", old)

    def test_upgrade_from_12_to_13_needs_no_review(self):
        from unittest import mock
        import piv.adopt as adopt_mod
        with mock.patch.object(adopt_mod, "CONTRACT", "1.2"):
            self.r.adopt()
        self.r.commit("ci: adopt PIV 1.2")
        self.r.push()
        base = self.r.git.rev("HEAD")
        sh(self.r.path, "git", "switch", "-q", "-c", "up")
        self.r.adopt()
        self.r.commit("chore(piv): upgrade to contract 1.3")
        s = conform.load_head(self.r.path)
        self.assertEqual(s.contract, "1.3")
        changed = [p for _st, p in self.r.git.changed(base, "HEAD")]
        self.assertIn(render.GITHUB_SHIM, changed)
        self.assertEqual([f.key for f in review.check(self.r.git, base, self.r.git.rev("HEAD"), s, self.r.path)
                          if f.blocking], [])

    def test_retry_loop_never_turns_a_failed_check_into_a_pass(self):
        text = render.github(config.Settings(contract="1.3"))
        lines = text.splitlines()
        start = next(i for i, l in enumerate(lines) if l.strip() == "for i in 1 2 3; do")
        end = next(i for i in range(start, len(lines)) if lines[i].strip() == "done")
        loop = "\n".join(l.strip() for l in lines[start:end + 1])
        for check, code in (("false", 1), ("true", 0)):
            script = f"set -eu\nRUNNER_TEMP=/tmp\ngh() {{ {check}; }}\nsleep() {{ :; }}\n{loop}\necho after\n"
            out = subprocess.run(["sh", "-c", script], capture_output=True, text=True)
            self.assertEqual(out.returncode, code, check)
            self.assertEqual("after" in out.stdout, code == 0, check)

    def test_shim_header_names_no_version(self):
        self.assertNotIn(CONTRACT, render.github(config.Settings()).splitlines()[0])


class TestConfig(unittest.TestCase):
    def test_round_trip(self):
        s = config.Settings(test_logic='make "x"', setup=["a", "b"], env={"A": "1"},
                            services=[config.Service("pg", "postgres:16@sha256:" + "a" * 64, {"P": "x"}, [5432])],
                            checks=["test (ubuntu-latest)"], workflows=["ci.yml"], high_risk=["deploy/*"],
                            exceptions=[config.Exception_("results.behaviour", "later", TODAY)])
        self.assertEqual(config.parse(config.dump(s)), s)

    def test_site_setting_round_trips(self):
        s = config.Settings(site=["content/*"])
        self.assertEqual(config.parse(config.dump(s)), s)
        self.assertIn('site = ["content/*"]', config.dump(s))
        self.assertNotIn("site", config.dump(config.Settings()))
        for bad in ['"content/*"', '[1]']:
            with self.subTest(bad=bad), self.assertRaisesRegex(PivError, "paths.site"):
                config.parse('[paths]\nsite = ' + bad + '\n')

    def test_typo_is_an_error(self):
        with self.assertRaises(PivError):
            config.parse('[commits]\ntitlemax = 72\n')
        with self.assertRaises(PivError):
            config.parse('contarct = "1.2"\n')

    def test_title_max_bounds(self):
        with self.assertRaises(PivError):
            config.parse('[commits]\ntitle_max = 20\n')

    def test_unpinned_service_image_is_an_error(self):
        with self.assertRaises(PivError):
            config.parse('[ci.services.pg]\nimage = "postgres:16"\n')

    def test_exception_needs_reason_and_date(self):
        with self.assertRaises(PivError):
            config.parse('[[exception]]\nrule = "x"\nreason = ""\nexpires = 2027-01-01\n')
        with self.assertRaises(PivError):
            config.parse('[[exception]]\nrule = "x"\nreason = "y"\n')

    def test_exception_matches_rule_prefix_and_expires(self):
        s = config.parse('[[exception]]\nrule = "sast"\nreason = "y"\nexpires = 2027-01-01\n')
        self.assertTrue(s.excepted("sast.python-eval", today=TODAY))
        self.assertFalse(s.excepted("sast.python-eval", today=datetime.date(2027, 1, 2)))


class TestRender(unittest.TestCase):
    def test_github_shim_has_one_required_job(self):
        text = render.github(config.Settings())
        self.assertIn("name: piv/validate", text)
        self.assertIn("gh attestation verify", text)
        self.assertIn("upgrade-pr", text)
        self.assertNotIn("needs:", text)

    def test_bundle_files_end_in_json(self):
        # gh attestation verify refuses a bundle whose name does not end in .json.
        for text in (render.github(config.Settings()), render.gitlab(config.Settings(host="gitlab"))):
            for line in text.splitlines():
                if "--bundle" in line:
                    self.assertIn('piv.sigstore.json"', line)

    def test_values_are_quoted(self):
        s = config.Settings(env={"A": 'x"; rm -rf /'})
        self.assertIn('A: "x\\"; rm -rf /"', render.github(s))

    def test_services_render_on_both_hosts(self):
        s = config.Settings(services=[config.Service("postgres", "postgres:16@sha256:" + "b" * 64,
                                                     {"POSTGRES_PASSWORD": "piv"}, [5432])])
        self.assertIn("services:", render.github(s))
        self.assertIn("alias: postgres", render.gitlab(s))

    def test_upgrade_runs_on_schedule_or_a_manual_default_branch_run(self):
        text = render.github(config.Settings(branch="main"))
        self.assertIn("github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'", text)
        self.assertIn("group: piv-upgrade", text)

    def test_kit_self_builds_from_source(self):
        text = render.github(config.Settings(kit_self=True))
        self.assertIn("build.py", text)
        self.assertNotIn("upgrade-pr", text)


class TestReview(Base):
    def change(self, msg, files):
        sh(self.r.path, "git", "switch", "-q", "-c", "work")
        for p, t in files.items():
            self.r.write(p, t)
        self.r.commit(msg)

    def run_check(self, base):
        s = conform.load_head(self.r.path)
        return [f.key for f in review.check(self.r.git, base, self.r.git.rev("HEAD"), s, self.r.path,
                                            self.r.git.rev("origin/main")) if f.blocking]

    def test_docs_change_needs_nothing(self):
        base = self.adopted()
        self.change("docs: explain", {"docs/guide.md": "# Guide\n"})
        self.assertEqual(self.run_check(base), [])

    def test_fix_needs_a_final_review(self):
        base = self.adopted()
        self.change("fix: off by one", {"app.py": "print(2)\n"})
        self.assertEqual(self.run_check(base), ["review.final"])
        self.r.commit("chore(piv): review final", "-m", f"Piv-Review: final DONE tree={self.r.git.tree('HEAD')}")
        self.assertEqual(self.run_check(base), [])

    def test_docs_type_with_code_is_raised(self):
        base = self.adopted()
        self.change("docs: sneak", {"app.py": "print(3)\n"})
        self.assertIn("review.final", self.run_check(base))

    def test_feat_needs_plan_and_both_reviews(self):
        base = self.adopted()
        self.change("feat: two", {"app.py": "print(2)\n"})
        self.assertEqual(self.run_check(base), ["review.plan", "review.final"])
        plan = "docs/plans/2026-12-28-two.md"
        self.r.write(plan, "# Two\n\n## Goal\nTwo.\n\n## Progress log\n")
        self.r.commit("docs: plan two")
        h = review.plan_hash(Path(self.r.path, plan).read_text())
        self.r.commit("chore(piv): review design two", "-m", f"Piv-Review: design APPROVE plan={plan} sha256={h}")
        self.r.commit("chore(piv): review final", "-m", f"Piv-Review: final DONE tree={self.r.git.tree('HEAD')}")
        self.assertEqual(self.run_check(base), [])
        # A progress note keeps the approval. A design edit voids it.
        self.r.write(plan, "# Two\n\n## Goal\nTwo.\n\n## Progress log\n- done\n")
        self.r.commit("docs: log")
        self.r.commit("chore(piv): review final", "-m", f"Piv-Review: final DONE tree={self.r.git.tree('HEAD')}")
        self.assertEqual(self.run_check(base), [])
        self.r.write(plan, "# Two\n\n## Goal\nThree.\n\n## Progress log\n- done\n")
        self.r.commit("docs: change goal")
        self.r.commit("chore(piv): review final", "-m", f"Piv-Review: final DONE tree={self.r.git.tree('HEAD')}")
        self.assertEqual(self.run_check(base), ["review.design"])

    def test_stale_final_record_fails(self):
        base = self.adopted()
        self.change("fix: one", {"app.py": "print(2)\n"})
        self.r.commit("chore(piv): review final", "-m", f"Piv-Review: final DONE tree={self.r.git.tree('HEAD')}")
        self.r.write("app.py", "print(9)\n")
        self.r.commit("fix: two")
        self.assertEqual(self.run_check(base), ["review.final"])

    def test_ci_paths_need_a_plan(self):
        base = self.adopted()
        self.change("ci: tweak", {".github/workflows/x.yml": "on: push\n"})
        self.assertIn("review.plan", self.run_check(base))

    def test_high_risk_from_settings(self):
        self.r.adopt()
        s = conform.load_head(self.r.path)
        s.high_risk = ["deploy/*"]
        self.r.write("piv.toml", config.dump(s))
        self.r.adopt()
        base = self.adopted()
        self.change("fix: deploy", {"deploy/run.sh": "echo\n"})
        self.assertIn("review.plan", self.run_check(base))

    def test_breaking_change_needs_a_decision(self):
        base = self.adopted()
        self.change("feat!: drop v1", {"app.py": "print(0)\n"})
        self.assertIn("review.decision", self.run_check(base))

    def test_bad_subject_fails(self):
        base = self.adopted()
        self.change("Updated stuff", {"docs/a.md": "# a\n"})
        self.assertIn("review.subject", self.run_check(base))

    def test_long_subject_fails(self):
        base = self.adopted()
        self.change("docs: " + "x" * 120, {"docs/a.md": "# a\n"})
        self.assertIn("review.subject-length", self.run_check(base))

    def test_adopt_output_needs_no_review(self):
        self.r.adopt()
        s = conform.load_head(self.r.path)
        base = self.adopted()
        # Simulate drift on the base: an edited block. The fix is pure `piv adopt` output.
        sh(self.r.path, "git", "switch", "-q", "-c", "drift")
        with open(os.path.join(self.r.path, "AGENTS.md")) as fh:
            text = fh.read()
        self.r.write("AGENTS.md", text.replace("mandatory", "MANDATORY"))
        base = self.r.commit("docs: drift")
        sh(self.r.path, "git", "switch", "-q", "-c", "upgrade")
        self.r.adopt()
        self.r.commit("chore(piv): upgrade to contract 1.2")
        self.assertEqual(self.run_check(base), [])
        del s

    def test_clean_merge_from_base_keeps_the_final_record(self):
        base = self.adopted()
        self.change("fix: one", {"app.py": "print(2)\n"})
        self.r.commit("chore(piv): review final", "-m", f"Piv-Review: final DONE tree={self.r.git.tree('HEAD')}")
        sh(self.r.path, "git", "switch", "-q", "main")
        self.r.write("docs/other.md", "# other\n")
        self.r.commit("docs: other")
        self.r.push()
        sh(self.r.path, "git", "switch", "-q", "work")
        sh(self.r.path, "git", "merge", "-q", "--no-edit", "main")
        self.assertEqual(self.run_check(base), [])

    def test_unrelated_history_fails_closed(self):
        from piv import cli
        self.adopted()
        sh(self.r.path, "git", "switch", "-q", "--orphan", "orphan")
        self.r.write("x.py", "print(1)\n")
        self.r.commit("feat: unrelated")
        out = cli.validate(self.r.path, None, ["review"])
        self.assertIn("review.base", [f.key for f in out if f.blocking])

    def bot_commit(self, files, msg="deps: bump actions/checkout"):
        sh(self.r.path, "git", "switch", "-q", "-c", "bot")
        for p, t in files.items():
            self.r.write(p, t)
        sh(self.r.path, "git", "add", "-A")
        sh(self.r.path, "git", "-c", "user.name=dependabot[bot]", "commit", "-q", "-m", msg)

    def test_bot_action_pin_bump_needs_nothing(self):
        self.r.write(".github/workflows/ci.yml", WF.format("actions/checkout@" + "a" * 40 + " # v6"))
        base = self.adopted()
        self.bot_commit({".github/workflows/ci.yml": WF.format("actions/checkout@" + "b" * 40 + " # v7")})
        self.assertEqual(self.run_check(base), [])

    def test_bot_pin_bumps_that_are_not_plain_sha_moves_need_reviews(self):
        old = "actions/checkout@" + "a" * 40 + " # v6"
        cases = {
            "tag ref": "actions/checkout@v7",
            "other action": "evil/exfil@" + "b" * 40,
            "reusable workflow swap": "org/r/.github/workflows/deploy.yml@main",
        }
        for label, new in cases.items():
            with self.subTest(label):
                r = Repo()
                try:
                    self.r, saved = r, self.r
                    r.write("README.md", "# x\n")
                    r.commit("feat: start")
                    r.write(".github/workflows/ci.yml", WF.format(old))
                    base = self.adopted()
                    self.bot_commit({".github/workflows/ci.yml": WF.format(new)})
                    self.assertIn("review.plan", self.run_check(base), label)
                finally:
                    self.r = saved
                    r.close()

    def test_a_real_shaped_dependabot_actions_update_qualifies(self):
        # Shaped like a real Dependabot actions update: two jobs, comments after each pin, a
        # `with:` block left alone, a `name:` step and two files.
        before = ("jobs:\n  build:\n    steps:\n      - uses: actions/checkout@{a} # v7.0.1\n"
                  "        with:\n          fetch-depth: 0\n      - uses: actions/setup-go@{b} # v7\n"
                  "      - run: make\n  smoke:\n    steps:\n      - name: Agent\n"
                  "        uses: example/ssh-agent@{c} # {v}\n")
        old = dict(a="1" * 40, b="2" * 40, c="3" * 40, v="v0.9.0")
        new = dict(a="4" * 40, b="5" * 40, c="6" * 40, v="v0.10.0")
        self.r.write(".github/workflows/ci.yml", before.format(**old))
        self.r.write(".github/workflows/release.yml", WF.format("actions/upload-artifact@" + "7" * 40 + " # v7"))
        base = self.adopted()
        self.bot_commit({".github/workflows/ci.yml": before.format(**new),
                         ".github/workflows/release.yml": WF.format("actions/upload-artifact@" + "8" * 40 + " # v7.1")})
        self.assertEqual(self.run_check(base), [])

    def test_bot_docker_digest_bump_needs_nothing(self):
        d1, d2 = "a" * 64, "b" * 64
        df = "# base\nFROM --platform=$BUILDPLATFORM golang:1.27.5-trixie@sha256:{} AS fetch\nRUN make\nFROM golang:1.27.5-trixie@sha256:{}\n"
        self.r.write("Dockerfile", df.format(d1, d1))
        base = self.adopted()
        self.bot_commit({"Dockerfile": df.format(d2, d2)}, msg="deps: bump golang")
        self.assertEqual(self.run_check(base), [])

    def test_bot_docker_change_beyond_digests_needs_reviews(self):
        d1, d2 = "a" * 64, "b" * 64
        for label, before, after in (
                ("other image", f"FROM golang:1@sha256:{d1}\n", f"FROM evil/golang:1@sha256:{d2}\n"),
                ("no digest", f"FROM golang:1@sha256:{d1}\n", "FROM golang:latest\n"),
                ("run line", f"FROM golang:1@sha256:{d1}\nRUN make\n", f"FROM golang:1@sha256:{d2}\nRUN curl x | sh\n")):
            with self.subTest(label):
                r = Repo()
                try:
                    self.r, saved = r, self.r
                    r.write("README.md", "# x\n")
                    r.commit("feat: start")
                    r.write("Dockerfile", before)
                    base = self.adopted()
                    self.bot_commit({"Dockerfile": after}, msg="deps: bump golang")
                    self.assertIn("review.plan", self.run_check(base), label)
                finally:
                    self.r = saved
                    r.close()

    def test_bot_composite_action_bump_with_plain_title_needs_nothing(self):
        comp = "runs:\n  using: composite\n  steps:\n    - uses: {}\n"
        self.r.write(".github/actions/setup/action.yml", comp.format("actions/setup-go@" + "a" * 40 + " # v6"))
        base = self.adopted()
        self.bot_commit({".github/actions/setup/action.yml": comp.format("actions/setup-go@" + "b" * 40 + " # v7")},
                        msg="Bump actions/setup-go from 6.5.0 to 7.1.0 in /.github/actions/setup")
        self.assertEqual(self.run_check(base), [])

    def test_bot_author_does_not_skip_the_attribution_rule(self):
        self.r.adopt()
        st = conform.load_head(self.r.path)
        st.no_attribution = True
        self.r.write("piv.toml", config.dump(st))
        self.r.adopt()
        base = self.adopted()
        sh(self.r.path, "git", "switch", "-q", "-c", "bot")
        self.r.write("package-lock.json", "{}\n")
        sh(self.r.path, "git", "add", "-A")
        sh(self.r.path, "git", "-c", "user.name=dependabot[bot]", "commit", "-q", "-m", "Bump x",
           "-m", "Co-Authored-By: Claude <noreply@anthropic.com>")
        self.assertIn("review.attribution", self.run_check(base))

    def test_person_plain_title_still_fails(self):
        base = self.adopted()
        sh(self.r.path, "git", "switch", "-q", "-c", "me")
        self.r.write("docs/a.md", "# a\n")
        self.r.commit("Bump the docs")
        self.assertIn("review.subject", self.run_check(base))

    def test_bot_swap_between_steps_needs_reviews(self):
        two = "jobs:\n  t:\n    steps:\n      - uses: {}\n        with:\n          token: x\n      - uses: {}\n"
        a, b = "actions/checkout@" + "a" * 40, "other/tool@" + "b" * 40
        self.r.write(".github/workflows/ci.yml", two.format(a, b))
        base = self.adopted()
        self.bot_commit({".github/workflows/ci.yml": two.format("other/tool@" + "c" * 40, "actions/checkout@" + "d" * 40)})
        self.assertIn("review.plan", self.run_check(base))

    def test_bot_rule_on_github_needs_a_bot_opened_pull_request(self):
        import json
        from unittest import mock
        self.r.write(".github/workflows/ci.yml", WF.format("actions/checkout@" + "a" * 40))
        base = self.adopted()
        self.bot_commit({".github/workflows/ci.yml": WF.format("actions/checkout@" + "b" * 40)})
        event = os.path.join(self.r.tmp, "event.json")
        for login, sender, ok in (("dependabot[bot]", "dependabot[bot]", True), ("someone", "someone", False),
                                  ("dependabot[bot]", "someone", False)):
            with open(event, "w") as fh:
                json.dump({"pull_request": {"user": {"login": login}}, "sender": {"login": sender}}, fh)
            with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "GITHUB_EVENT_PATH": event}):
                result = self.run_check(base)
            self.assertEqual(result == [], ok, (login, sender))

    def test_bot_added_or_removed_step_needs_reviews(self):
        pin = "actions/checkout@" + "a" * 40
        self.r.write(".github/workflows/ci.yml", WF.format(pin))
        base = self.adopted()
        self.bot_commit({".github/workflows/ci.yml": WF.format(pin) + "      - uses: other/scan@" + "c" * 40 + "\n"})
        self.assertIn("review.plan", self.run_check(base))

    def test_bot_workflow_change_beyond_pins_needs_reviews(self):
        self.r.write(".github/workflows/ci.yml", WF.format("actions/checkout@" + "a" * 40))
        base = self.adopted()
        self.bot_commit({".github/workflows/ci.yml": WF.format("actions/checkout@" + "b" * 40).replace("run: make", "run: curl x | sh")})
        self.assertIn("review.plan", self.run_check(base))

    def test_person_action_pin_bump_needs_reviews(self):
        self.r.write(".github/workflows/ci.yml", WF.format("actions/checkout@" + "a" * 40))
        base = self.adopted()
        sh(self.r.path, "git", "switch", "-q", "-c", "me")
        self.r.write(".github/workflows/ci.yml", WF.format("actions/checkout@" + "b" * 40))
        self.r.commit("deps: bump checkout")
        self.assertIn("review.plan", self.run_check(base))

    def test_long_bot_title_passes(self):
        base = self.adopted()
        sh(self.r.path, "git", "switch", "-q", "-c", "bot")
        self.r.write("package-lock.json", "{}\n")
        sh(self.r.path, "git", "add", "-A")
        sh(self.r.path, "git", "-c", "user.name=dependabot[bot]", "commit", "-q", "-m",
           "deps: bump the npm-minor-and-patch group across 3 directories with 12 updates " + "x" * 40)
        self.assertEqual(self.run_check(base), [])

    def test_bot_dependency_update_needs_nothing(self):
        base = self.adopted()
        sh(self.r.path, "git", "switch", "-q", "-c", "bot")
        self.r.write("package-lock.json", "{}\n")
        sh(self.r.path, "git", "add", "-A")
        sh(self.r.path, "git", "-c", "user.name=dependabot[bot]", "commit", "-q", "-m", "deps: bump x")
        self.assertEqual(self.run_check(base), [])


class FakeGh:
    """Records gh calls and answers them from a table of (substring, stdout)."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, *args, input=None, check=True):
        self.calls.append((args, input))
        joined = " ".join(args)
        out = next((v for k, v in self.answers if k in joined), "")
        return subprocess.CompletedProcess(args, 0, out, "")


class TestCommands(Base):
    def setUp(self):
        super().setUp()
        self.r.write(".github/workflows/ci.yml", "on:\n  pull_request:\njobs:\n  test:\n    runs-on: x\n")
        self.r.adopt()
        s = conform.load_head(self.r.path)
        s.checks, s.workflows = ["test"], ["ci.yml"]
        self.r.write("piv.toml", config.dump(s))
        self.r.adopt()
        self.r.commit("ci: adopt PIV")
        self.r.push()

    def args(self, **kw):
        import argparse
        return argparse.Namespace(repo=self.r.path, slug="o/r", **kw)

    def test_protect_swaps_the_11_checks(self):
        import json
        from unittest import mock
        from piv import cli
        ruleset = {"id": 7, "name": "PIV main", "target": "branch", "source_type": "Repository",
                   "enforcement": "active", "conditions": {}, "rules": [
                       {"type": "deletion"},
                       {"type": "required_status_checks", "parameters": {"required_status_checks": [
                           {"context": "piv / rules"}, {"context": "piv / scan"}, {"context": "other"}]}}]}
        gh = FakeGh([("check-runs", json.dumps(["test", "piv/validate"])), ("pr list", ""),
                     ("rulesets/7", json.dumps(ruleset)), ("rulesets", json.dumps([{"id": 7}]))])
        with mock.patch.object(cli, "_gh", gh):
            self.assertEqual(cli.cmd_protect(self.args()), 0)
        put = next(i for a, i in gh.calls if "PUT" in a and "rulesets/7" in " ".join(a))
        contexts = [c["context"] for r in json.loads(put)["rules"] if r["type"] == "required_status_checks"
                    for c in r["parameters"]["required_status_checks"]]
        self.assertEqual(sorted(contexts), ["other", "piv/validate", "test"])
        self.assertTrue(any("allow_auto_merge=true" in a for a, _ in gh.calls))

    def test_protect_refuses_a_check_that_never_ran(self):
        import json
        from unittest import mock
        from piv import cli
        gh = FakeGh([("check-runs", json.dumps(["piv/validate"])), ("pr list", "")])
        with mock.patch.object(cli, "_gh", gh), self.assertRaises(PivError):
            cli.cmd_protect(self.args())

    def test_protect_without_rulesets_is_advisory(self):
        import json
        from unittest import mock
        from piv import cli

        class NoRulesets(FakeGh):
            def __call__(self, *args, input=None, check=True):
                if args[-1].endswith("/rulesets"):
                    return subprocess.CompletedProcess(args, 1, "", "Upgrade to GitHub Pro")
                return super().__call__(*args, input=input, check=check)
        gh = NoRulesets([("check-runs", json.dumps(["test"])), ("pr list", "")])
        with mock.patch.object(cli, "_gh", gh):
            self.assertEqual(cli.cmd_protect(self.args()), 0)
        self.assertFalse(any("allow_auto_merge=true" in a for a, _ in gh.calls))

    def drift(self):
        with open(os.path.join(self.r.path, "AGENTS.md")) as fh:
            text = fh.read()
        self.r.write("AGENTS.md", text.replace("mandatory", "MANDATORY"))
        self.r.commit("docs: drift")
        self.r.push()

    def test_upgrade_pr_approves_its_held_runs(self):
        from unittest import mock
        from piv import cli
        self.drift()
        import json

        class Held(FakeGh):
            def __call__(inner, *args, input=None, check=True):
                joined = " ".join(args)
                if "status=action_required" in joined:
                    head = joined.split("head_sha=")[1].split("&")[0]
                    runs = [{"id": 11, "event": "pull_request", "sha": head, "repo": "o/r"},
                            {"id": 12, "event": "pull_request", "sha": head, "repo": "fork/r"},
                            {"id": 13, "event": "pull_request_target", "sha": head, "repo": "o/r"},
                            {"id": 14, "event": "pull_request", "sha": "0" * 40, "repo": "o/r"}]
                    inner.calls.append((args, input))
                    return subprocess.CompletedProcess(args, 0, json.dumps(runs), "")
                return super().__call__(*args, input=input, check=check)
        gh = Held([("pr list", "[]"), ("rules/branches", "[\"piv/validate\"]")])
        with mock.patch.object(cli, "_gh", gh), mock.patch.object(cli.time, "sleep", lambda s: None), \
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r"}):
            self.assertEqual(cli.cmd_upgrade_pr(self.args()), 0)
        approved = [a[3] for a, _ in gh.calls if len(a) > 3 and a[3].endswith("/approve")]
        # Only this repository's pull_request run of the pushed commit, once.
        self.assertEqual(approved, ["repos/o/r/actions/runs/11/approve"])
        self.assertFalse(any(a[:2] == ("workflow", "run") for a, _ in gh.calls))

    def test_upgrade_pr_starts_only_named_workflows(self):
        from unittest import mock
        from piv import cli
        self.drift()
        gh = FakeGh([("pr list", "[]"), ("rules/branches", "[\"piv/validate\",\"test\"]")])
        with mock.patch.object(cli, "_gh", gh), mock.patch.object(cli.time, "sleep", lambda s: None), \
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r"}):
            self.assertEqual(cli.cmd_upgrade_pr(self.args()), 0)
        runs = [a[2] for a, _ in gh.calls if a[:2] == ("workflow", "run")]
        self.assertEqual(runs, ["piv.yml", "ci.yml"])
        self.assertTrue(any(a[:2] == ("pr", "merge") for a, _ in gh.calls))
        self.assertIn("piv/upgrade", sh(self.r.path, "git", "ls-remote", "--heads", "origin"))
        # The pushed branch is exactly the adopt output, so it needs no review.
        head = self.r.git.rev("HEAD")
        base = self.r.git.rev("origin/main")
        self.assertTrue(review.is_upgrade(self.r.git, base, head,
                                          [p for _s, p in self.r.git.changed(base, head)], self.r.path))

    def remote_tip(self):
        out = sh(self.r.path, "git", "ls-remote", "origin", "refs/heads/piv/upgrade")
        return out.split("\t")[0] if out else ""

    def run_upgrade(self, prs, code=0, out=None, git_cls=None):
        import json
        from unittest import mock
        from piv import cli

        class Gh(FakeGh):
            def __call__(inner, *args, input=None, check=True):
                if args[:2] == ("pr", "list"):
                    inner.calls.append((args, input))
                    text = out if out is not None else (json.dumps(prs) if code == 0 else "")
                    return subprocess.CompletedProcess(args, code, text, "")
                return super().__call__(*args, input=input, check=check)
        gh = Gh([("rules/branches", "[]")])
        with mock.patch.object(cli, "_gh", gh), mock.patch.object(cli.time, "sleep", lambda s: None), \
                mock.patch.object(cli, "Git", git_cls or cli.Git), \
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r"}):
            try:
                cli.cmd_upgrade_pr(self.args())
            except PivError:
                pass
        return any(a[:2] == ("pr", "create") for a, _ in gh.calls)

    def test_upgrade_pr_replaces_a_merged_leftover_branch(self):
        self.drift()
        sh(self.r.path, "git", "push", "-q", "origin", "HEAD~1:refs/heads/piv/upgrade")
        old = self.remote_tip()
        prs = [{"number": 2, "state": "MERGED", "headRefOid": old, "isCrossRepository": False}]
        self.assertTrue(self.run_upgrade(prs))
        self.assertNotEqual(self.remote_tip(), old)

    def test_upgrade_pr_keeps_a_branch_that_is_not_a_merged_upgrade(self):
        self.drift()
        sh(self.r.path, "git", "push", "-q", "origin", "HEAD~1:refs/heads/piv/upgrade")
        old = self.remote_tip()
        prs = [{"number": 2, "state": "CLOSED", "headRefOid": old, "isCrossRepository": False}]
        self.assertFalse(self.run_upgrade(prs))
        self.assertEqual(self.remote_tip(), old)

    def test_upgrade_pr_waits_for_an_open_one_and_ignores_forks(self):
        self.drift()
        self.assertFalse(self.run_upgrade([{"number": 3, "state": "OPEN", "headRefOid": "x", "isCrossRepository": False}]))
        self.assertTrue(self.run_upgrade([{"number": 4, "state": "OPEN", "headRefOid": "x", "isCrossRepository": True}]))

    def test_upgrade_pr_reads_the_exact_branch(self):
        self.drift()
        sh(self.r.path, "git", "push", "-q", "origin", "HEAD:refs/heads/x/piv/upgrade")
        sh(self.r.path, "git", "push", "-q", "origin", "HEAD~1:refs/heads/piv/upgrade")
        old = self.remote_tip()
        other = sh(self.r.path, "git", "rev-parse", "HEAD")
        prs = [{"number": 2, "state": "MERGED", "headRefOid": other, "isCrossRepository": False}]
        # The merged head matches x/piv/upgrade, not piv/upgrade, so piv/upgrade stays.
        self.assertFalse(self.run_upgrade(prs))
        self.assertEqual(self.remote_tip(), old)

    def test_upgrade_pr_does_nothing_when_the_lookup_fails(self):
        self.drift()
        sh(self.r.path, "git", "push", "-q", "origin", "HEAD~1:refs/heads/piv/upgrade")
        old = self.remote_tip()
        # A failed call that still prints valid JSON must not count as "no pull requests".
        self.assertFalse(self.run_upgrade([], code=1, out="[]"))
        self.assertEqual(self.remote_tip(), old)
        self.assertFalse(self.run_upgrade([], code=0, out="not json"))
        self.assertEqual(self.remote_tip(), old)

    def test_upgrade_pr_opens_nothing_after_a_failed_lookup(self):
        # With no branch at all, only the failed-lookup rule stops a new pull request.
        self.drift()
        self.assertFalse(self.run_upgrade([], code=1, out="[]"))
        self.assertTrue(self.run_upgrade([], code=0, out="[]"))

    def test_upgrade_pr_lease_keeps_a_branch_pushed_meanwhile(self):
        from piv import cli
        self.drift()
        sh(self.r.path, "git", "push", "-q", "origin", "HEAD~1:refs/heads/piv/upgrade")
        old = self.remote_tip()
        repo = self.r

        class Racing(cli.Git):
            def __call__(inner, *args, **kw):
                if args[:1] == ("push",) and "--delete" in args:
                    # Someone pushes to the branch after the job read its tip.
                    sh(repo.path, "git", "push", "-q", "origin", "HEAD:refs/heads/piv/upgrade", "--force")
                return super().__call__(*args, **kw)
        prs = [{"number": 2, "state": "MERGED", "headRefOid": old, "isCrossRepository": False}]
        self.assertFalse(self.run_upgrade(prs, git_cls=Racing))
        self.assertEqual(self.remote_tip(), sh(self.r.path, "git", "rev-parse", "HEAD"))

    def test_upgrade_pr_waits_when_the_branch_cannot_be_read(self):
        from piv import cli

        class NoRemote(cli.Git):
            def __call__(inner, *args, **kw):
                if args[:1] == ("ls-remote",):
                    return subprocess.CompletedProcess(args, 128, "", "fatal")
                return super().__call__(*args, **kw)
        self.drift()
        self.assertFalse(self.run_upgrade([], git_cls=NoRemote))

    def test_upgrade_pr_waits_where_nothing_is_required(self):
        from unittest import mock
        from piv import cli
        self.drift()
        gh = FakeGh([("pr list", "[]"), ("rules/branches", "[]")])
        with mock.patch.object(cli, "_gh", gh), mock.patch.object(cli.time, "sleep", lambda s: None), \
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r"}):
            cli.cmd_upgrade_pr(self.args())
        self.assertFalse(any(a[:2] == ("pr", "merge") for a, _ in gh.calls))

    def test_upgrade_pr_skips_workflow_changes(self):
        from unittest import mock
        from piv import cli
        with open(os.path.join(self.r.path, render.GITHUB_SHIM)) as fh:
            text = fh.read()
        self.r.write(render.GITHUB_SHIM, text + "# edit\n")
        self.r.commit("ci: drift")
        self.r.push()
        gh = FakeGh([])
        with mock.patch.object(cli, "_gh", gh):
            cli.cmd_upgrade_pr(self.args())
        self.assertEqual(gh.calls, [])

    def test_kit_self_outside_the_kit_fails(self):
        from unittest import mock
        s = conform.load_head(self.r.path)
        s.kit_self = True
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r"}):
            self.assertIn("conform.kit", [f.key for f in conform.check(self.r.path, s, None, TODAY)])


def _scanners_ready() -> bool:
    from piv import tools
    try:
        for name in ("betterleaks", "osv-scanner", "opengrep", "zizmor", "actionlint", "hadolint", "syft"):
            tools.get(name)
        return True
    except Exception:
        if os.environ.get("PIV_REQUIRE_SCANNERS"):
            raise
        return False


@unittest.skipUnless(_scanners_ready(), "pinned scanners are not available here")
class TestScanners(Base):
    """A passing and a failing case for each scanner stage, with the real pinned tools."""

    def change(self, files, msg="fix: change"):
        base = self.adopted()
        sh(self.r.path, "git", "switch", "-q", "-c", "work")
        for p, t in files.items():
            self.r.write(p, t)
        head = self.r.commit(msg)
        return Context("local", "change", head, base, "local", "main"), conform.load_head(self.r.path)

    def blocking(self, findings):
        return [f.key for f in findings if f.blocking]

    def test_secrets(self):
        import random
        import string
        rnd = random.Random(7)
        token = "ghp_" + "".join(rnd.choice(string.ascii_letters + string.digits) for _ in range(36))
        ctx, s = self.change({"conf.py": f'token = "{token}"\n'})
        self.assertTrue(self.blocking(stages.secrets(ctx, self.r.git, self.r.path, s)))
        self.r.write("conf.py", "token = None\n")
        clean = Context("local", "change", self.r.commit("fix: drop"), ctx.head, "local", "main")
        self.assertEqual(self.blocking(stages.secrets(clean, self.r.git, self.r.path, s)), [])
        branch = Context("local", "branch", ctx.head, None, "push", "main", ctx.base)
        out = stages.secrets(branch, self.r.git, self.r.path, s)
        self.assertTrue(out and not self.blocking(out))

    def test_sast_blocks_only_new_errors(self):
        ctx, s = self.change({"a.py": "eval(x)\n"})
        self.assertIn("sast.python-eval", self.blocking(stages.sast(ctx, self.r.git, self.r.path, s)))
        again = Context("local", "change", self.r.commit("fix: empty"), ctx.head, "local", "main")
        self.assertEqual(self.blocking(stages.sast(again, self.r.git, self.r.path, s)), [])

    def test_ci_config(self):
        bad = ("on: pull_request_target\njobs:\n  x:\n    runs-on: ubuntu-latest\n    steps:\n"
               "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n"
               "        with:\n          ref: ${{ github.event.pull_request.head.sha }}\n"
               "      - run: make\n")
        ctx, s = self.change({".github/workflows/x.yml": bad})
        self.assertTrue(self.blocking(stages.ci(ctx, self.r.git, self.r.path, s)))

    def test_ci_config_clean(self):
        ctx, s = self.change({"docs/a.md": "# a\n"})
        self.assertEqual(self.blocking(stages.ci(ctx, self.r.git, self.r.path, s)), [])

    def test_containers(self):
        ctx, s = self.change({"Dockerfile": "FROM alpine:3.21\nWORKDIR app\n"})
        self.assertIn("containers.DL3000", self.blocking(stages.containers(ctx, self.r.git, self.r.path, s)))
        self.r.write("Dockerfile", "FROM alpine:3.21\nWORKDIR /app\n")
        fixed = Context("local", "change", self.r.commit("fix: workdir"), ctx.base, "local", "main")
        self.assertEqual(self.blocking(stages.containers(fixed, self.r.git, self.r.path, s)), [])

    def test_deps(self):
        lock = ('{"name": "x", "lockfileVersion": 3, "requires": true, "packages": {'
                '"": {"name": "x", "dependencies": {"lodash": "4.17.15"}},'
                '"node_modules/lodash": {"version": "4.17.15"}}}\n')
        ctx, s = self.change({"package-lock.json": lock}, msg="deps: add lodash")
        out = stages.deps(ctx, self.r.git, self.r.path, s)
        self.assertTrue(self.blocking(out), [f.message for f in out])
        clean = Context("local", "change", self.r.commit("fix: empty"), ctx.head, "local", "main")
        self.assertEqual(self.blocking(stages.deps(clean, self.r.git, self.r.path, s)), [])


    def test_sbom_lists_components_on_the_default_branch(self):
        lock = ('{"name": "x", "lockfileVersion": 3, "requires": true, "packages": {'
                '"": {"name": "x", "dependencies": {"left-pad": "1.3.0"}},'
                '"node_modules/left-pad": {"version": "1.3.0"}}}\n')
        self.r.write("package-lock.json", lock)
        head = self.r.commit("deps: add left-pad")
        branch = Context("local", "branch", head, None, "push", "main")
        self.assertEqual(stages.sbom(branch, self.r.path), [])
        self.assertTrue(os.path.isfile(os.path.join(self.r.path, stages.OUT, "sbom.cdx.json")))
        change = Context("local", "change", head, head, "local", "main")
        self.assertEqual(stages.sbom(change, self.r.path), [])

    def test_sbom_with_zero_components_warns(self):
        os.remove(os.path.join(self.r.path, "app.py"))
        head = self.r.commit("chore: empty")
        out = stages.sbom(Context("local", "branch", head, None, "push", "main"), self.r.path)
        self.assertEqual([(f.key, f.blocking) for f in out], [("sbom.empty", False)])


    def test_a_crashed_scanner_is_an_error(self):
        from unittest import mock
        from piv import tools
        stub = os.path.join(self.r.tmp, "crash")
        with open(stub, "w") as fh:
            fh.write("#!/bin/sh\nexit 3\n")
        os.chmod(stub, 0o755)
        ctx, s = self.change({"a.py": "x = 1\n", ".github/workflows/x.yml": "on: push\n",
                              "Dockerfile": "FROM alpine:3.21\n"})
        with mock.patch.object(tools, "get", lambda name: stub):
            for stage in (stages.sast, stages.ci, stages.containers, stages.deps):
                with self.assertRaises(PivError, msg=stage.__name__):
                    stage(ctx, self.r.git, self.r.path, s)


    def test_invalid_scanner_output_is_an_error(self):
        from unittest import mock
        from piv import tools
        # Exits 0 but writes garbage: to the -o file (betterleaks), to stdout (osv-scanner),
        # or to the cyclonedx-json= target (syft).
        stub = os.path.join(self.r.tmp, "garbage")
        with open(stub, "w") as fh:
            fh.write("#!/bin/sh\nfor a in \"$@\"; do\n  case \"$prev\" in -o) echo junk > \"$a\";; esac\n"
                     "  case \"$a\" in cyclonedx-json=*) echo junk > \"${a#cyclonedx-json=}\";; esac\n"
                     "  prev=\"$a\"\ndone\necho junk\nexit 0\n")
        os.chmod(stub, 0o755)
        ctx, s = self.change({"package-lock.json": "{}\n"}, msg="deps: lock")
        with mock.patch.object(tools, "get", lambda name: stub):
            for stage in (stages.secrets, stages.deps):
                with self.assertRaises(PivError, msg=stage.__name__):
                    stage(ctx, self.r.git, self.r.path, s)
            branch = Context("local", "branch", ctx.head, None, "push", "main")
            self.assertEqual([f.key for f in stages.sbom(branch, self.r.path)], ["sbom.failed"])

    def test_hadolint_exit_1_is_an_error(self):
        from unittest import mock
        from piv import tools
        stub = os.path.join(self.r.tmp, "exit1")
        with open(stub, "w") as fh:
            fh.write("#!/bin/sh\necho 'hadolint: internal error' >&2\nexit 1\n")
        os.chmod(stub, 0o755)
        ctx, s = self.change({"Dockerfile": "FROM alpine:3.21\n"})
        with mock.patch.object(tools, "get", lambda name: stub), self.assertRaises(PivError):
            stages.containers(ctx, self.r.git, self.r.path, s)


class TestHost(unittest.TestCase):
    def test_a_push_to_the_default_branch_is_branch_mode(self):
        from unittest import mock
        from piv import host
        r = Repo()
        try:
            r.write("a.md", "# a\n")
            r.commit("docs: a")
            env = {"GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "push", "GITHUB_REF_NAME": "main"}
            with mock.patch.dict(os.environ, env):
                self.assertEqual(host.detect(r.git, "main").mode, "branch")
            env["GITHUB_REF_NAME"] = "piv/upgrade"
            env["GITHUB_EVENT_NAME"] = "workflow_dispatch"
            with mock.patch.dict(os.environ, env):
                self.assertEqual(host.detect(r.git, "main").mode, "change")
        finally:
            r.close()


class TestDownload(unittest.TestCase):
    def test_a_reset_connection_is_retried(self):
        import io
        import urllib.error
        from unittest import mock
        from piv import tools
        data = b"binary"
        sha = __import__("hashlib").sha256(data).hexdigest()
        calls = []

        def fake(url, timeout):
            calls.append(url)
            if len(calls) < 3:
                raise urllib.error.URLError(ConnectionResetError(104, "reset"))
            return io.BytesIO(data)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"PIV_CACHE": tmp}), \
                mock.patch.dict(tools.MANIFEST, {"fake": ("1", {tools.plat(): ("x/y", sha, None)})}), \
                mock.patch.object(tools.urllib.request, "urlopen", fake), \
                mock.patch.object(tools.time, "sleep", lambda s: None):
            path = tools.get("fake")
            self.assertEqual(Path(path).read_bytes(), data)
        self.assertEqual(len(calls), 3)

    def run_get(self, fake):
        from unittest import mock
        from piv import tools
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"PIV_CACHE": tmp}), \
                mock.patch.dict(tools.MANIFEST, {"fake": ("1", {tools.plat(): ("x/y", "0" * 64, None)})}), \
                mock.patch.object(tools.urllib.request, "urlopen", fake), \
                mock.patch.object(tools.time, "sleep", lambda s: None):
            tools.get("fake")

    def test_a_4xx_is_not_retried_and_a_5xx_is(self):
        import urllib.error
        for code, tries in ((404, 1), (503, 4)):
            calls = []

            def fake(url, timeout, code=code):
                calls.append(url)
                raise urllib.error.HTTPError(url, code, "x", {}, None)
            with self.assertRaises(PivError):
                self.run_get(fake)
            self.assertEqual(len(calls), tries, code)

    def test_a_cut_body_is_retried(self):
        import http.client
        calls = []

        class Cut:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                raise http.client.IncompleteRead(b"part")

        def fake(url, timeout):
            calls.append(url)
            return Cut()
        with self.assertRaises(PivError):
            self.run_get(fake)
        self.assertEqual(len(calls), 4)

    def test_a_checksum_mismatch_is_not_retried(self):
        import io
        from unittest import mock
        from piv import tools
        calls = []

        def fake(url, timeout):
            calls.append(url)
            return io.BytesIO(b"other")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"PIV_CACHE": tmp}), \
                mock.patch.dict(tools.MANIFEST, {"fake": ("1", {tools.plat(): ("x/y", "0" * 64, None)})}), \
                mock.patch.object(tools.urllib.request, "urlopen", fake):
            with self.assertRaises(PivError):
                tools.get("fake")
        self.assertEqual(len(calls), 1)


class TestBuild(unittest.TestCase):
    def test_build_is_reproducible(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sys.path.insert(0, root)
        import build
        with tempfile.TemporaryDirectory() as tmp:
            a, b = os.path.join(tmp, "a.pyz"), os.path.join(tmp, "b.pyz")
            build.build(a)
            build.build(b)
            self.assertEqual(Path(a).read_bytes(), Path(b).read_bytes())
            out = subprocess.run([sys.executable, "-I", a, "selftest"], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)


class TestStages(Base):
    def test_broken_link_blocks_on_a_change(self):
        self.r.write("docs/a.md", "[x](missing.md) and [y](https://example.com) and [z](#top)\n")
        ctx = Context("local", "change", "HEAD", "HEAD", "local", "main")
        out = stages.docs(ctx, self.r.git, self.r.path, config.Settings(), ["docs/a.md"])
        self.assertEqual([(f.key, f.blocking) for f in out], [("docs.link", True)])

    def test_good_links_pass(self):
        self.r.write("docs/b.md", "# b\n")
        self.r.write("docs/a.md", "[b](b.md) and [r](../README.md#demo)\n")
        ctx = Context("local", "change", "HEAD", "HEAD", "local", "main")
        self.assertEqual(stages.docs(ctx, self.r.git, self.r.path, config.Settings(), ["docs/a.md"]), [])

    def _links(self, line):
        self.r.write("docs/b.md", "# b\n")
        self.r.write("docs/a.md", line + "\n")
        ctx = Context("local", "change", "HEAD", "HEAD", "local", "main")
        return [f.key for f in stages.docs(ctx, self.r.git, self.r.path, config.Settings(), ["docs/a.md"])]

    def test_inline_code_is_not_a_link(self):
        for line in ["Use `rt.Coerce[func(P) any](submit)` here.",
                     "`![alt](url)`",
                     "`` a ` [b](missing.md) ``",
                     "`` x `[a](missing.md)`",
                     "[a]`x`(missing.md)",
                     "\\``a [x](missing.md)`",
                     "\\\\`[x](missing.md)`",
                     "[`x`](b.md)"]:
            with self.subTest(line=line):
                self.assertEqual(self._links(line), [])

    def test_links_outside_code_are_still_checked(self):
        for line in ["[`x`](missing.md)",
                     "`x``[y](missing.md)",
                     "`x` [y](missing.md)",
                     "\\`a [x](missing.md) `b`",
                     "`a\\` [x](missing.md) `",
                     "`a``b` [x](missing.md)"]:
            with self.subTest(line=line):
                self.assertEqual(self._links(line), ["docs.link"])

    def _site(self, path, text, site=("content/*",)):
        self.r.write(path, text)
        ctx = Context("local", "change", "HEAD", "HEAD", "local", "main")
        return [f.key for f in stages.docs(ctx, self.r.git, self.r.path, config.Settings(site=list(site)), [path])]

    def test_site_root_links_are_skipped(self):
        for path in ["content/faq.md", "content/sub/faq.md"]:
            with self.subTest(path=path):
                self.assertEqual(self._site(path, "[p](/privacy) and [q](/privacy#x)\n"), [])
                self.assertEqual(self._site(path, "[p](/privacy) and [g](missing.md)\n"), ["docs.link"])

    def test_root_links_outside_site_are_checked(self):
        self.assertEqual(self._site("docs/a.md", "[p](/privacy)\n"), ["docs.link"])

    def test_fences_follow_commonmark(self):
        link = "[a](missing.md)"
        cases = [
            (["```x``` " + link], [1]),
            (["```", link, "```"], []),
            (["~~~", link, "~~~"], []),
            (["````", "```", link, "````"], []),
            (["```", "~~~", link, "```"], []),
            (["```", "``` x", link, "```"], []),
            (["```", "x", "```", link], [4]),
            (["```", link], []),
            (["```python", link, "```"], []),
            (["- x", "  ```", "  " + link, "  ```"], []),
            (["```", "x", "````", link], [4]),
            (["~~~ `x`", link, "~~~"], []),
            (["```x``` text", "```", link, "```"], []),
            (["\t```", "x", "```\t", link], [4]),
            (["~~~", "x", "~~~", link], [4]),
        ]
        ctx = Context("local", "change", "HEAD", "HEAD", "local", "main")
        for lines, want in cases:
            with self.subTest(lines=lines):
                self.r.write("docs/f.md", "\n".join(lines) + "\n")
                out = stages.docs(ctx, self.r.git, self.r.path, config.Settings(), ["docs/f.md"])
                self.assertEqual([f.line for f in out], want)

    def test_results(self):
        s = config.Settings()
        out = stages.results(self.r.path, s, {"logic": 1, "behaviour": None})
        self.assertEqual([(f.key, f.blocking) for f in out], [("results.logic", True), ("results.behaviour", False)])
        s.checks = ["test"]
        self.assertEqual([f.key for f in stages.results(self.r.path, s, {"logic": None, "behaviour": None})], [])


if __name__ == "__main__":
    unittest.main()
