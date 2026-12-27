import fnmatch
import re

from .. import globs
from ..config import MAIL_SAFE_DOMAINS, MAIL_SAFE_SUFFIXES
from . import Finding, check

MAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._%+-]+)@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
SAFE_LOCAL = {"git", "noreply", "no-reply", "donotreply", "do-not-reply"}


def is_personal(local: str, domain: str, allow) -> bool:
    address = f"{local}@{domain}".lower()
    domain = domain.lower()
    if local.lower() in SAFE_LOCAL:
        return False
    if any(domain == d or domain.endswith("." + d) for d in MAIL_SAFE_DOMAINS):
        return False
    if domain.endswith(MAIL_SAFE_SUFFIXES) or domain in {"example", "test", "invalid"}:
        return False
    if any(fnmatch.fnmatchcase(address, p.lower()) for p in allow):
        return False
    return True


@check("personal-mail")
def run(ctx):
    findings = []
    for path, lines in ctx.added_lines().items():
        if globs.match_any(path, ctx.cfg.text_exclude):
            continue
        for line_no, text in lines:
            for m in MAIL_RE.finditer(text):
                if is_personal(m.group(1), m.group(2), ctx.cfg.mail_allow):
                    # Never print the address. The log of a public repository is public.
                    findings.append(Finding(
                        "personal-mail", "added line holds a mail address that is not an example or "
                        "noreply address. Use an example domain, or add it to `mail.allow`.", path, line_no,
                    ))
    return findings
