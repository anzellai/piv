"""Run actionlint and allow exactly two known false errors.

actionlint 1.7.12 does not know `job.workflow_sha` or `job.workflow_repository`. GitHub sets
both. Any other message fails.

Run: python3 -I tests/actionlint_filter.py <path to actionlint>
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLOWED = re.compile(r'property "(workflow_sha|workflow_repository)" is not defined in object type \{check_run_id')


def main() -> int:
    tool = sys.argv[1] if len(sys.argv) > 1 else "actionlint"
    files = sorted(
        os.path.join(KIT, ".github", "workflows", f)
        for f in os.listdir(os.path.join(KIT, ".github", "workflows")) if f.endswith((".yml", ".yaml"))
    )
    # The caller templates are workflows too. Lint them with a dummy pin filled in.
    tmp = tempfile.mkdtemp(prefix="piv-actionlint-")
    os.makedirs(os.path.join(tmp, ".github", "workflows"))
    for name in ("caller.yml",):
        with open(os.path.join(KIT, "templates", name), encoding="utf-8") as fh:
            text = fh.read().replace("{{KIT_SHA}}", "0" * 40).replace("{{KIT_TAG}}", "v1.0.0")
        dest = os.path.join(tmp, ".github", "workflows", name)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(text)
        files.append(dest)
    # actionlint skips shellcheck without a word when it is missing, so require it.
    shellcheck = shutil.which("shellcheck")
    if not shellcheck:
        print("actionlint: shellcheck is not installed, so the shell in `run:` blocks would go unchecked")
        return 1
    proc = subprocess.run([tool, "-oneline", "-pyflakes=", f"-shellcheck={shellcheck}", *files],
                          capture_output=True, text=True)
    shutil.rmtree(tmp)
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
