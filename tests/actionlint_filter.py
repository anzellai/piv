"""Run actionlint and allow exactly two known false errors.

actionlint 1.7.12 does not know `job.workflow_sha` or `job.workflow_repository`. GitHub sets
both. Any other message fails.

Run: python3 -I tests/actionlint_filter.py <path to actionlint>
"""

import os
import re
import subprocess
import sys

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLOWED = re.compile(r'property "(workflow_sha|workflow_repository)" is not defined in object type \{check_run_id')


def main() -> int:
    tool = sys.argv[1] if len(sys.argv) > 1 else "actionlint"
    files = sorted(
        os.path.join(KIT, ".github", "workflows", f)
        for f in os.listdir(os.path.join(KIT, ".github", "workflows")) if f.endswith((".yml", ".yaml"))
    )
    proc = subprocess.run([tool, "-oneline", "-shellcheck=", "-pyflakes=", *files], capture_output=True, text=True)
    bad = [l for l in proc.stdout.splitlines() if l.strip() and not ALLOWED.search(l)]
    for l in bad:
        print(l)
    if proc.returncode not in (0, 1) or proc.stderr.strip():
        print(proc.stderr.strip())
        return 1
    print(f"actionlint: {len(bad)} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
