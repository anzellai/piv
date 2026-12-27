import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runner"))

from pivkit import scan  # noqa: E402
from pivkit.gitio import Repo  # noqa: E402


def report(*pairs):
    return {"results": [{"packages": [
        {"package": {"name": name}, "vulnerabilities": [{"id": vid}]} for name, vid in pairs
    ]}]}


class NewVulns(unittest.TestCase):
    def test_only_new_findings_count(self):
        base = report(("requests", "GHSA-1"))
        head = report(("requests", "GHSA-1"), ("django", "PYSEC-2"))
        self.assertEqual(scan.new_vulns(base, head), [("django", "PYSEC-2")])

    def test_new_lock_file_reports_all(self):
        self.assertEqual(scan.new_vulns(None, report(("a", "X"))), [("a", "X")])

    def test_fixed_finding_is_not_reported(self):
        self.assertEqual(scan.new_vulns(report(("a", "X")), report()), [])


class Sarif(unittest.TestCase):
    def test_sarif_has_no_secret_field(self):
        doc = scan.sarif([{"tool": "gitleaks", "rule": "github-pat", "path": "a.py", "line": 3, "id": "fp"}])
        text = repr(doc)
        self.assertIn("gitleaks/github-pat", text)
        self.assertNotIn("Secret", text)
        self.assertEqual(doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["region"]["startLine"], 3)


REAL_RUN = subprocess.run


def git(root, *args):
    env = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "HOME": os.devnull,
           "PATH": os.environ.get("PATH", ""), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    return subprocess.run(["git", "-C", root, *args], env=env, check=True, capture_output=True,
                          text=True).stdout.strip()


class Configs(unittest.TestCase):
    """A pull request that adds a permissive scanner config must not change the scan."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "repo")
        self.work = os.path.join(self.tmp.name, "work")
        os.makedirs(self.work)
        git(self.tmp.name, "init", "-q", "-b", "main", self.root)
        self.commit({"README.md": "x\n"})
        self.base = git(self.root, "rev-parse", "HEAD")
        self.commit({".gitleaks.toml": "[allowlist]\npaths = ['.*']\n", "osv-scanner.toml": "[[IgnoredVulns]]\nid = 'X'\n",
                     ".gitleaksignore": "everything\n", "requirements.txt": "requests==2.19.0\n"})
        self.head = git(self.root, "rev-parse", "HEAD")
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, files):
        for path, text in files.items():
            with open(os.path.join(self.root, path), "w") as fh:
                fh.write(text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "chore: t")

    def fake_run(self, cmd, **kw):
        if cmd[0] not in ("gitleaks", "osv-scanner"):
            return REAL_RUN(cmd, **kw)
        self.calls.append(cmd)
        if cmd[0] == "gitleaks":
            with open(cmd[cmd.index("--report-path") + 1], "w") as fh:
                json.dump([], fh)
        return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")

    def arg(self, cmd, flag):
        with open(cmd[cmd.index(flag) + 1]) as fh:
            return fh.read()

    def test_gitleaks_uses_kit_default_and_redacts(self):
        with mock.patch.object(scan.subprocess, "run", self.fake_run):
            scan.gitleaks(Repo(self.root), self.base, self.head, self.work)
        cmd = self.calls[0]
        self.assertIn("--redact", cmd)
        self.assertIn("useDefault", self.arg(cmd, "--config"))
        self.assertEqual(self.arg(cmd, "--gitleaks-ignore-path"), "")

    def test_osv_uses_kit_default_not_head_config(self):
        with mock.patch.object(scan.subprocess, "run", self.fake_run):
            scan.osv(Repo(self.root), self.base, self.head, self.work)
        self.assertTrue(self.calls)
        for cmd in self.calls:
            self.assertNotIn("IgnoredVulns", self.arg(cmd, "--config"))
            self.assertFalse(cmd[cmd.index("-L") + 1].startswith(self.root))


# CI sets PIV_REQUIRE_SCANNERS=1, so there a missing gitleaks fails instead of skipping.
@unittest.skipUnless(shutil.which("gitleaks") or os.environ.get("PIV_REQUIRE_SCANNERS") == "1",
                     "gitleaks is not installed")
class GitleaksAttributes(unittest.TestCase):
    """A `* -diff` attribute must not hide an added secret from gitleaks."""

    def test_diff_attribute_does_not_hide_a_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, work = os.path.join(tmp, "repo"), os.path.join(tmp, "work")
            os.makedirs(work)
            git(tmp, "init", "-q", "-b", "main", root)
            git(root, "commit", "-q", "--allow-empty", "-m", "chore: start")
            base = git(root, "rev-parse", "HEAD")
            with open(os.path.join(root, ".gitattributes"), "w") as fh:
                fh.write("* -diff\n")
            with open(os.path.join(root, "conf.txt"), "w") as fh:
                fh.write('token = "ghp_' + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8" + '"\n')
            git(root, "add", "-A")
            git(root, "commit", "-q", "-m", "chore: add")
            found = scan.gitleaks(Repo(root), base, git(root, "rev-parse", "HEAD"), work)
            self.assertEqual(len(found), 1, found)


    def test_lines_added_in_a_merge_are_seen(self):
        """An evil merge adds a line in neither parent. First-parent diffs show it."""
        with tempfile.TemporaryDirectory() as tmp:
            root, work = os.path.join(tmp, "repo"), os.path.join(tmp, "work")
            os.makedirs(work)
            git(tmp, "init", "-q", "-b", "main", root)
            git(root, "commit", "-q", "--allow-empty", "-m", "chore: start")
            base = git(root, "rev-parse", "HEAD")
            git(root, "checkout", "-q", "-b", "side")
            git(root, "commit", "-q", "--allow-empty", "-m", "chore: side")
            git(root, "checkout", "-q", "main")
            git(root, "commit", "-q", "--allow-empty", "-m", "chore: main")
            git(root, "merge", "-q", "--no-ff", "--no-commit", "side")
            with open(os.path.join(root, "conf.txt"), "w") as fh:
                fh.write('token = "ghp_' + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8" + '"\n')
            git(root, "add", "-A")
            git(root, "commit", "-q", "-m", "chore: merge side")
            found = scan.gitleaks(Repo(root), base, git(root, "rev-parse", "HEAD"), work)
            self.assertEqual(len(found), 1, found)


@unittest.skipUnless(shutil.which("osv-scanner") or os.environ.get("PIV_REQUIRE_SCANNERS") == "1",
                     "osv-scanner is not installed")
class OsvReal(unittest.TestCase):
    """The real osv-scanner reports a vulnerability that is new at head, and only that one."""

    def test_old_finding_stays_quiet_and_new_one_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, work = os.path.join(tmp, "repo"), os.path.join(tmp, "work")
            os.makedirs(work)
            git(tmp, "init", "-q", "-b", "main", root)
            with open(os.path.join(root, "requirements.txt"), "w") as fh:
                fh.write("requests==2.19.0\n")
            git(root, "add", "-A")
            git(root, "commit", "-q", "-m", "chore: start")
            base = git(root, "rev-parse", "HEAD")
            with open(os.path.join(root, "requirements.txt"), "w") as fh:
                fh.write("requests==2.19.0\ndjango==3.2.0\n")
            git(root, "add", "-A")
            git(root, "commit", "-q", "-m", "chore: add django")
            found = scan.osv(Repo(root), base, git(root, "rev-parse", "HEAD"), work)
            packages = {f["package"] for f in found}
            self.assertEqual(packages, {"django"}, found)

    def test_lock_file_with_no_dependencies_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = os.path.join(tmp, "package-lock.json")
            with open(lock, "w") as fh:
                fh.write('{"name": "x", "lockfileVersion": 3, "requires": true, "packages": {"": {"name": "x"}}}\n')
            cfg = os.path.join(scan.KIT_DIR, "scan", "osv-scanner-default.toml")
            self.assertEqual(scan._osv_scan(lock, cfg), {})

    def test_unreadable_lock_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = os.path.join(tmp, "package-lock.json")
            with open(lock, "w") as fh:
                fh.write("this is not a lock file\n")
            cfg = os.path.join(scan.KIT_DIR, "scan", "osv-scanner-default.toml")
            with self.assertRaises(RuntimeError):
                scan._osv_scan(lock, cfg)


if __name__ == "__main__":
    unittest.main()
