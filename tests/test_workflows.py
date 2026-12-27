import os
import sys
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KIT, "tests"))

import workflows  # noqa: E402


def read(rel):
    with open(os.path.join(KIT, rel), encoding="utf-8") as fh:
        return fh.read()


class Structure(unittest.TestCase):
    """Each structure rule must fire on a workflow that breaks it."""

    def broken(self, rel, old, new):
        text = read(rel)
        self.assertIn(old, text)
        return workflows.check({rel: text.replace(old, new, 1)})

    def test_kit_files_pass(self):
        self.assertEqual(workflows.check(), [])

    def test_job_if_fails(self):
        self.assertTrue(self.broken(".github/workflows/piv.yml", "    runs-on: ubuntu-latest\n",
                                    "    if: false\n    runs-on: ubuntu-latest\n", ))

    def test_unpinned_action_fails(self):
        self.assertTrue(self.broken(".github/workflows/ci.yml", "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
                                    "actions/checkout@v7"))

    def test_write_grant_fails(self):
        self.assertTrue(self.broken("templates/caller-private.yml", "contents: read", "contents: write"))

    def test_permissions_in_reusable_fail(self):
        self.assertTrue(self.broken(".github/workflows/piv.yml", "jobs:\n", "permissions: {}\njobs:\n"))

    def test_second_caller_job_fails(self):
        self.assertTrue(self.broken("templates/caller-private.yml", "jobs:\n",
                                    "jobs:\n  other:\n    permissions: {}\n    runs-on: ubuntu-latest\n    steps:\n      - run: exit 0\n"))

    def test_caller_without_permissions_fails(self):
        text = read("templates/caller-private.yml")
        start = text.index("    permissions:")
        end = text.index("    uses:")
        self.assertTrue(workflows.check({"templates/caller-private.yml": text[:start] + text[end:]}))



class ActionlintFilter(unittest.TestCase):
    def test_only_the_two_known_properties_are_allowed(self):
        import actionlint_filter
        line = 'x.yml:1:2: property "{}" is not defined in object type {{check_run_id: number}} [expression]'
        self.assertTrue(actionlint_filter.ALLOWED.search(line.format("workflow_sha")))
        self.assertTrue(actionlint_filter.ALLOWED.search(line.format("workflow_repository")))
        self.assertFalse(actionlint_filter.ALLOWED.search(line.format("workflow_ref")))
        self.assertFalse(actionlint_filter.ALLOWED.search(line.format("workflow_sha_x")))


if __name__ == "__main__":
    unittest.main()
