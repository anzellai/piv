import re

from . import Finding, check

CALLER_PATH = ".github/workflows/piv.yml"
PIV_PATH = ".piv/PIV.md"
AGENTS_PATH = "AGENTS.md"
BLOCK_BEGIN = b"<!-- piv:begin -->"
BLOCK_END = b"<!-- piv:end -->"
AGENTS_BLOCK = "templates/agents-block.md"


def pin_re(kit_repository: str) -> re.Pattern:
    return re.compile(
        rb"^(?P<pre>\s*-?\s*uses:\s*)" + re.escape(kit_repository.encode())
        + rb"/\.github/workflows/(?P<wf>[A-Za-z0-9_.-]+\.ya?ml)@(?P<ref>\S+)(?P<post>.*)$",
        re.M,
    )


VERSION_COMMENT_RE = re.compile(rb"^\s*#\s*v(\d+\.\d+\.\d+)\s*$")


def pins_in(text: bytes, kit_repository: str) -> list[tuple[str, str]]:
    """(ref, trailing text) for every kit `uses:` line."""
    return [
        (m.group("ref").decode(), m.group("post").decode())
        for m in pin_re(kit_repository).finditer(text)
    ]


def normalise_pins(text: bytes, kit_repository: str) -> bytes:
    return pin_re(kit_repository).sub(rb"\g<pre>KIT/\g<wf>@PIN", text)


def caller_files(repo, rev: str, kit_repository: str) -> list[str]:
    out = []
    for path in repo.files(rev):
        if not re.match(r"^\.github/workflows/[^/]+\.ya?ml$", path):
            continue
        text = repo.show(rev, path) or b""
        if pins_in(text, kit_repository):
            out.append(path)
    return out


def split_block(text: bytes | None):
    """Return (outside, inside, error). Inside is None when there is no block."""
    if text is None:
        return b"", None, None
    begins = text.count(BLOCK_BEGIN)
    ends = text.count(BLOCK_END)
    if begins == 0 and ends == 0:
        return text, None, None
    if begins != 1 or ends != 1:
        return text, None, "AGENTS.md must hold exactly one piv block"
    start = text.index(BLOCK_BEGIN)
    stop = text.index(BLOCK_END)
    if stop < start:
        return text, None, "AGENTS.md piv block ends before it begins"
    inside = text[start + len(BLOCK_BEGIN):stop]
    outside = text[:start] + BLOCK_BEGIN + BLOCK_END + text[stop + len(BLOCK_END):]
    return outside, inside, None


def agents_outside_block(text: bytes | None) -> bytes:
    return split_block(text)[0]


@check("managed-files")
def run(ctx):
    findings = []
    if ctx.kit_self:
        return findings  # The kit is the source of the managed files.
    if ctx.repo.show(ctx.head, "piv.toml") is None:
        return findings  # Not adopted at head. Nothing is managed.
    piv = ctx.repo.show(ctx.head, PIV_PATH)
    if piv is None:
        findings.append(Finding("managed-files", f"{PIV_PATH} is missing", PIV_PATH))
    elif piv != ctx.kit_file("PIV.md"):
        findings.append(Finding(
            "managed-files", f"{PIV_PATH} differs from the kit at {ctx.kit_sha[:12]}. "
            "Edit it in the kit, then sync.", PIV_PATH,
        ))
    tag = ctx.release_shas.get(ctx.kit_sha)
    if tag:  # When the pin is no release, workflow-pin reports it.
        caller = ctx.repo.show(ctx.head, CALLER_PATH)
        wants = [
            ctx.kit_file(f"templates/caller-{kind}.yml").replace(b"{{KIT_SHA}}", ctx.kit_sha.encode())
            .replace(b"{{KIT_TAG}}", tag.encode()) for kind in ("public", "private")
        ]
        if caller not in wants:
            findings.append(Finding(
                "managed-files", f"{CALLER_PATH} differs from the kit caller template. Run `piv sync`.", CALLER_PATH,
            ))
    _, inside, err = split_block(ctx.repo.show(ctx.head, AGENTS_PATH))
    if err:
        findings.append(Finding("managed-files", err, AGENTS_PATH))
    elif inside is None:
        findings.append(Finding("managed-files", "AGENTS.md has no piv pointer block", AGENTS_PATH))
    elif inside.strip() != ctx.kit_file(AGENTS_BLOCK).strip():
        findings.append(Finding("managed-files", "AGENTS.md piv block differs from the kit", AGENTS_PATH))
    return findings
