import os
import subprocess
import sys
import tempfile
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIV = os.path.join(KIT, "runner", "piv")
ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "PATH": os.environ.get("PATH", ""),
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "HOME": os.devnull}


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True, capture_output=True)


class Terms(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        with open(os.path.join(self.repo, "a.txt"), "w") as fh:
            fh.write("plain text\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "docs: plain")
        self.list = os.path.join(self.tmp.name, "terms.txt")

    def tearDown(self):
        self.tmp.cleanup()

    def run_terms(self, terms: str):
        with open(self.list, "w") as fh:
            fh.write(terms)
        return subprocess.run([sys.executable, "-I", PIV, "terms", "--list", self.list, "--repo", self.repo],
                              capture_output=True, text=True)

    def test_clean_repo_passes(self):
        self.assertEqual(self.run_terms("# private\nzebracorn\n").returncode, 0)

    def test_empty_list_fails(self):
        self.assertEqual(self.run_terms("# only comments\n\n").returncode, 2)

    def test_branch_name_hit_fails_without_printing_term(self):
        git(self.repo, "branch", "feat/ZebraCorn-thing")
        proc = self.run_terms("zebracorn\n")
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn("zebracorn", proc.stdout.lower().replace("feat/zebracorn-thing", ""))

    def test_commit_message_hit_fails(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "fix: for Zebracorn")
        self.assertEqual(self.run_terms("zebracorn\n").returncode, 1)

    def test_list_inside_repo_is_refused(self):
        self.list = os.path.join(self.repo, "terms.txt")
        self.assertEqual(self.run_terms("zebracorn\n").returncode, 2)


if __name__ == "__main__":
    unittest.main()
