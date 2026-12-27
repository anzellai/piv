import os
import re
import tomllib
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAN = os.path.join(KIT, "docs", "plans", "2026-12-27-piv-1-0.md")


def plan_threat_count() -> int:
    """Count the numbered items under `## Threat model` in the plan, so the two cannot drift."""
    with open(PLAN, encoding="utf-8") as fh:
        text = fh.read()
    section = text.split("## Threat model", 1)[1].split("\n## ", 1)[0]
    return len(re.findall(r"(?m)^\d+\. ", section))


class Threats(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(KIT, "tests", "threats.toml"), "rb") as fh:
            self.threats = tomllib.load(fh)["threats"]

    def test_every_threat_has_evidence(self):
        numbers = sorted(int(k.split("-")[0][1:]) for k in self.threats)
        self.assertEqual(numbers, list(range(1, plan_threat_count() + 1)))
        for name, evidence in self.threats.items():
            self.assertTrue(evidence, name)

    def test_every_named_test_exists(self):
        loader = unittest.TestLoader()
        for name, evidence in self.threats.items():
            for item in evidence:
                kind, ref = item.split(":", 1)
                if kind == "fixture":
                    path = os.path.join(KIT, "tests", "fixtures", ref + ".toml")
                    self.assertTrue(os.path.isfile(path), f"{name}: {item}")
                elif kind == "file":
                    self.assertTrue(os.path.isfile(os.path.join(KIT, ref)), f"{name}: {item}")
                elif kind == "test":
                    suite = loader.loadTestsFromName(ref)
                    self.assertEqual(suite.countTestCases(), 1, f"{name}: {item}")
                    self.assertFalse(loader.errors, f"{name}: {item}")
                else:
                    self.fail(f"{name}: unknown kind in {item}")


if __name__ == "__main__":
    unittest.main()
