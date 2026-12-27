from .. import globs
from ..config import SECRET_FILES
from . import Finding, check


@check("tracked-secrets")
def run(ctx):
    findings = []
    for ch in ctx.changes():
        if ch.status not in ("A", "R", "C"):
            continue
        if globs.match_any(ch.path, SECRET_FILES) and not globs.match_any(ch.path, ctx.cfg.secret_allow):
            findings.append(Finding(
                "tracked-secrets",
                "this path looks like a secrets file. Remove it, or add it to `secrets.allow` "
                "in piv.toml on the default branch first.",
                ch.path,
            ))
    return findings
