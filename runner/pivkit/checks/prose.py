"""Opt-in prose rules for added Markdown lines: no em dash, no semicolon, short sentences."""

import re

from .. import globs
from . import Finding, check

MAX_WORDS = 30
INLINE_CODE_RE = re.compile(r"`[^`]*`")
LINK_TARGET_RE = re.compile(r"\]\([^)]*\)")
SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+")


def prose_lines(text: str):
    """Yield (line_no, text) for lines outside code fences, tables and HTML comments."""
    fence = False
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s.startswith("```") or s.startswith("~~~"):
            fence = not fence
            continue
        if fence or s.startswith("|") or s.startswith("<!--") or line.startswith("    "):
            continue
        yield i, line


def clean(line: str) -> str:
    return LINK_TARGET_RE.sub("]", INLINE_CODE_RE.sub("CODE", line))


@check("prose")
def run(ctx):
    if not ctx.cfg.enabled("prose"):
        return []
    findings = []
    for path, added in ctx.added_lines().items():
        if not path.endswith(".md") or globs.match_any(path, ctx.cfg.text_exclude):
            continue
        text = (ctx.repo.show(ctx.head, path) or b"").decode(errors="replace")
        added_nos = {n for n, _ in added}
        lines = dict(prose_lines(text))
        for n in sorted(added_nos & set(lines)):
            line = clean(lines[n])
            if "\u2014" in line:
                findings.append(Finding("prose", "em dash. Use a full stop or a comma.", path, n))
            if ";" in line:
                findings.append(Finding("prose", "semicolon. Split the sentence.", path, n))
        # Sentence length, per paragraph that holds an added line.
        para, para_lines = [], []
        for n, line in list(lines.items()) + [(None, "")]:
            if n is not None and line.strip() and not line.lstrip().startswith("#"):
                para.append(clean(line.strip().lstrip("-*0123456789. ")))
                para_lines.append(n)
                continue
            if para and added_nos & set(para_lines):
                for sentence in SENTENCE_END_RE.split(" ".join(para)):
                    words = len(sentence.split())
                    if words > MAX_WORDS:
                        findings.append(Finding(
                            "prose", f"sentence of {words} words. The limit is {MAX_WORDS}.", path, para_lines[0],
                        ))
            para, para_lines = [], []
    return findings
