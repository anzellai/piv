"""An added inline suppression turns a scanner off for that line. Only a base allow list may do that."""

import re

from .. import globs
from . import Finding, check

SUPPRESS_RE = re.compile(r"gitleaks:allow|osv-scanner:\s*ignore|nosec\b|noqa:\s*S\d|semgrep:\s*ignore|codeql\[", re.I)


@check("scan-suppression")
def run(ctx):
    findings = []
    for path, lines in ctx.added_lines().items():
        if globs.match_any(path, ctx.cfg.text_exclude):
            continue
        for line_no, text in lines:
            if SUPPRESS_RE.search(text):
                findings.append(Finding(
                    "scan-suppression", "added line turns a scanner off. Fix the finding, or add the "
                    "path to `text.exclude` on the default branch first.", path, line_no,
                ))
    return findings
