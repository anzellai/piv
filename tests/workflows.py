"""Structure rules for the kit workflows and the caller template. Standard library only.

Run: python3 -I tests/workflows.py
"""

import os
import re
import sys

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REUSABLE = [".github/workflows/piv.yml"]
CALLERS = ["templates/caller-public.yml", "templates/caller-private.yml"]
ALL = REUSABLE + CALLERS + [".github/workflows/ci.yml"]
SHA_USES = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")


def jobs(text: str) -> dict[str, list[str]]:
    """Map job id to its lines, by indentation under `jobs:`."""
    out, current, inside = {}, None, False
    for line in text.splitlines():
        if re.match(r"^jobs:\s*$", line):
            inside = True
            continue
        if inside and re.match(r"^\S", line):
            inside = False
        if not inside:
            continue
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if m:
            current = m.group(1)
            out[current] = []
        elif current:
            out[current].append(line)
    return out


def check(texts: dict | None = None) -> list[str]:
    """Check the kit files. `texts` maps a path to replacement text, for tests."""
    problems = []
    for rel in ALL:
        if texts and rel in texts:
            text = texts[rel]
        else:
            with open(os.path.join(KIT, rel), encoding="utf-8") as fh:
                text = fh.read()
        for n, line in enumerate(text.splitlines(), 1):
            m = SHA_USES.match(line)
            if not m:
                continue
            ref = m.group(1)
            if ref.startswith("./") or ref.startswith("anzellai/piv/"):
                continue
            if not re.search(r"@[0-9a-f]{40}$", ref) or "#" not in line:
                problems.append(f"{rel}:{n}: `{ref}` is not pinned to a full SHA with a version comment")
        # No job may write to the repository, so no job can push a branch or mint a tag.
        for n, line in enumerate(text.splitlines(), 1):
            m = re.match(r"^\s+([a-z-]+):\s*write\s*$", line)
            if (m and m.group(1) != "security-events") or re.search(r"\bwrite-all\b", line):
                problems.append(f"{rel}:{n}: only `security-events` may be granted write")
        if rel in REUSABLE:
            # The caller job decides the token. Any block here would narrow it further.
            if re.search(r"(?m)^\s*permissions:", text):
                problems.append(f"{rel}: a reusable workflow sets no permissions. The caller job grants them")
            if re.search(r"(?m)^\s+(paths|paths-ignore|branches|branches-ignore):", text):
                problems.append(f"{rel}: a trigger filter can stop the check from reporting")
            if re.search(r"(?m)^  workflow_call:\s*\n\s+inputs:", text):
                problems.append(f"{rel}: reusable workflows take no inputs")
            for job, lines in jobs(text).items():
                if any(re.match(r"^    if:", l) for l in lines):
                    problems.append(f"{rel}: job `{job}` has a job-level `if:`, so it can skip")
        if rel in CALLERS or rel.endswith("ci.yml"):
            for job, lines in jobs(text).items():
                if not any(re.match(r"^    permissions:", l) for l in lines):
                    problems.append(f"{rel}: job `{job}` sets no permissions of its own")
            needed = ("contents: read", "pull-requests: read", "issues: read")
            for job, lines in jobs(text).items():
                if any("anzellai/piv/" in l or "./.github/workflows/piv.yml" in l for l in lines):
                    body = "\n".join(lines)
                    for want in needed:
                        if want not in body:
                            problems.append(f"{rel}: job `{job}` must grant `{want}` to the kit")
        if rel in CALLERS:
            if re.search(r"(?m)^\s+(paths|paths-ignore):", text):
                problems.append(f"{rel}: a path filter can stop the required check from reporting")
            if "pull_request_target" in text:
                problems.append(f"{rel}: pull_request_target is blocked by default in public repositories")
            if not re.search(r"(?m)^permissions: \{\}$", text):
                problems.append(f"{rel}: top-level `permissions: {{}}` is missing")
            found = jobs(text)
            if list(found) != ["piv"]:
                problems.append(f"{rel}: the caller must hold exactly one job, named `piv`")
            for job, lines in found.items():
                if any(re.match(r"^    if:", l) for l in lines):
                    problems.append(f"{rel}: job `{job}` has a job-level `if:`")
            if "security-events: write" in text and rel.endswith("private.yml"):
                problems.append(f"{rel}: private callers do not upload SARIF")
    return problems


def main() -> int:
    problems = check()
    for p in problems:
        print(p)
    print(f"workflows: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
