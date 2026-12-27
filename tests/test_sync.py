import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runner"))

from pivkit import sync  # noqa: E402
from pivkit.checks.managed import agents_outside_block, normalise_pins  # noqa: E402

KIT = "anzellai/piv"
OLD = "3" * 40
NEW = "4" * 40


class Render(unittest.TestCase):
    def test_caller_moves_only_the_pin(self):
        before = f"jobs:\n  piv:\n    uses: {KIT}/.github/workflows/piv.yml@{OLD} # v1.0.0\n"
        after = sync.render_caller(before, "", KIT, NEW, "v1.1.0")
        self.assertIn(f"@{NEW} # v1.1.0", after)
        self.assertEqual(normalise_pins(before.encode(), KIT), normalise_pins(after.encode(), KIT))

    def test_agents_text_outside_block_is_kept(self):
        before = b"# Agents\n\nOwn rules.\n\n<!-- piv:begin -->\nold\n<!-- piv:end -->\n\nMore.\n"
        after = sync.render_agents(before, b"new block\n")
        self.assertIn(b"new block", after)
        self.assertEqual(agents_outside_block(before), agents_outside_block(after))

    def test_agents_block_is_appended_once(self):
        after = sync.render_agents(b"# Agents\n", b"block\n")
        self.assertEqual(after.count(b"<!-- piv:begin -->"), 1)
        self.assertEqual(sync.render_agents(after, b"block\n"), after)


if __name__ == "__main__":
    unittest.main()
