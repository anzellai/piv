import os
import re
import sys
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KIT, "runner"))

from pivkit.checks.review import parse_records  # noqa: E402

# The fields each record kind must carry for the review-record check to bind it.
NEEDED = {"final": {"verdict", "tree", "tier"}, "design": {"verdict", "plan", "blob", "tier"}}


class Prompts(unittest.TestCase):
    """A reviewer who follows a prompt word for word must post a record the check accepts."""

    def test_prompt_blocks_carry_the_bound_fields(self):
        seen = set()
        for name in ("final-review.md", "design-review.md"):
            with open(os.path.join(KIT, "prompts", name), encoding="utf-8") as fh:
                text = fh.read()
            blocks = re.findall(r"```\n(piv-review:.*?)```", text, re.S)
            self.assertTrue(blocks, name)
            for rec in parse_records("\n".join(f"```\n{b}```" for b in blocks)):
                missing = NEEDED[rec["kind"]] - set(rec)
                self.assertFalse(missing, f"{name}: {rec['kind']} block lacks {sorted(missing)}")
                seen.add(rec["kind"])
        self.assertEqual(seen, set(NEEDED))


class Docs(unittest.TestCase):
    def test_readme_states_the_owner_token_limit(self):
        with open(os.path.join(KIT, "README.md"), encoding="utf-8") as fh:
            self.assertIn("Enforcement does not bind the owner's token.", fh.read())


class RunnerSafety(unittest.TestCase):
    """The workflow runs the kit from outside the workspace in isolated mode."""

    def test_runner_is_isolated_and_outside_the_workspace(self):
        with open(os.path.join(KIT, ".github", "workflows", "piv.yml"), encoding="utf-8") as fh:
            text = fh.read()
        runs = re.findall(r"python3\s+(\S+)\s+(\S+/runner/piv)", text)
        self.assertTrue(runs)
        for flag, path in runs:
            self.assertEqual(flag, "-I")
            self.assertTrue(path.startswith('"$RUNNER_TEMP/piv-kit'), path)
        self.assertNotIn("pull_request_target", text)


class KitSettings(unittest.TestCase):
    def test_kit_enforcement_paths_are_r2(self):
        import tomllib
        with open(os.path.join(KIT, "piv.toml"), "rb") as fh:
            r2 = tomllib.load(fh)["tier"]["r2"]
        for path in ("runner/**", "scan/**", "templates/**", "prompts/**", "tests/**", "PIV.md"):
            self.assertIn(path, r2)



class SuppressionSkip(unittest.TestCase):
    def test_only_the_suppression_check_skips_the_method_copy(self):
        folder = os.path.join(KIT, "runner", "pivkit", "checks")
        users = [n for n in sorted(os.listdir(folder)) if n.endswith(".py")
                 and "skip_suppression_scan" in open(os.path.join(folder, n), encoding="utf-8").read()]
        self.assertEqual(users, ["suppression.py"])


if __name__ == "__main__":
    unittest.main()
