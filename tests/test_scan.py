import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runner"))

from pivkit import scan  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
