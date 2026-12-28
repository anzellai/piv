"""Check a clone against a private term list before a push.

The list lives outside every repository. It is never committed, not even hashed.
Matches are case-insensitive substrings. Output names the place and the term's line number in
the list, never the term itself. A path or ref name in the output can still hold the term, so keep it local.
"""

import os
import subprocess

MAX_FILE = 2 * 1024 * 1024


def load_terms(path: str) -> list[tuple[int, str]]:
    terms = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            t = line.strip()
            if t and not t.startswith("#"):
                terms.append((n, t.lower()))
    return terms


def _git(repo, *args) -> str:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True).stdout.decode(errors="replace")


def _inside(path: str, folder: str) -> bool:
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder + os.sep)


def scan(repo: str, terms, extra_texts=()) -> list[str]:
    hits = []

    def look(where: str, text: str):
        low = text.lower()
        for n, t in terms:
            if t in low:
                hits.append(f"{where}: term on list line {n}")

    for path in _git(repo, "ls-files", "-z").split("\0"):
        if not path:
            continue
        look(f"path {path}", path)
        full = os.path.join(repo, path)
        if os.path.isfile(full) and os.path.getsize(full) <= MAX_FILE:
            with open(full, "rb") as fh:
                look(f"file {path}", fh.read().decode(errors="replace"))
    for rec in _git(repo, "log", "--all", "--format=%H%x1f%an%x1f%ae%x1f%B%x1e").split("\x1e"):
        rec = rec.strip()
        if rec:
            sha, rest = rec.split("\x1f", 1)
            look(f"commit {sha[:12]}", rest)
    for ref in _git(repo, "for-each-ref", "--format=%(refname)").split():
        look(f"ref {ref}", ref)
    for path in extra_texts:
        with open(path, encoding="utf-8") as fh:
            look(f"text {os.path.basename(path)}", fh.read())
    return hits


def main(args) -> int:
    if _inside(args.list, args.repo):
        print("piv terms: the term list is inside the repository. Move it out first.")
        return 2
    terms = load_terms(args.list)
    if not terms:
        print("piv terms: the term list is empty. An empty list proves nothing.")
        return 2
    hits = scan(args.repo, terms, args.text)
    for h in hits:
        print(h)
    print(f"piv terms: {len(terms)} term(s), {len(hits)} hit(s)")
    return 1 if hits else 0


if __name__ == "__main__":
    import argparse
    import sys
    p = argparse.ArgumentParser(description="Check a clone against a private term list before a push.")
    p.add_argument("--list", required=True, help="path to the term list, outside every repository")
    p.add_argument("--repo", default=".")
    p.add_argument("--text", action="append", default=[], help="extra text file to check, such as a PR body")
    sys.exit(main(p.parse_args()))
