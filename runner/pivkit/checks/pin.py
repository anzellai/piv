import re

from .. import version_key
from . import Finding, check
from .managed import VERSION_COMMENT_RE, caller_files, pins_in

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
USES_RE = re.compile(r"^\s*-?\s*uses:\s*['\"]?(?P<ref>[^\s'\"#]+)")


@check("workflow-pin")
def run(ctx):
    findings = []
    if not SHA_RE.match(ctx.kit_sha or ""):
        return [Finding("workflow-pin", "the kit SHA is empty or not a full SHA. job.workflow_sha did not resolve.")]
    kit = ctx.cfg.kit_repository
    if not ctx.kit_self and ctx.kit_sha not in ctx.release_shas:
        # A SHA can resolve to a commit that exists only in a fork of the kit. Only a commit
        # that a `v*` tag in the kit repository points at is trusted.
        findings.append(Finding("workflow-pin", f"kit SHA {ctx.kit_sha[:12]} is not the commit of a release tag in {kit}"))
    if not ctx.kit_self and ctx.kit_sha in ctx.release_shas:
        # A pull request must not move the pin back to an older release.
        new_tag = ctx.release_shas[ctx.kit_sha]
        for path in caller_files(ctx.repo, ctx.base, kit):
            for ref, _ in pins_in(ctx.repo.show(ctx.base, path), kit):
                old_tag = ctx.release_shas.get(ref)
                if old_tag and version_key(new_tag) < version_key(old_tag):
                    findings.append(Finding("workflow-pin", f"pin moves back from {old_tag} to {new_tag}", path))
    if not ctx.kit_self:
        callers = caller_files(ctx.repo, ctx.head, kit)
        if ctx.repo.show(ctx.head, "piv.toml") is not None and not callers:
            findings.append(Finding("workflow-pin", f"no workflow calls {kit}"))
        for path in callers:
            for ref, post in pins_in(ctx.repo.show(ctx.head, path), kit):
                if not SHA_RE.match(ref):
                    findings.append(Finding("workflow-pin", f"{kit} is pinned to `{ref}`, not a full SHA", path))
                elif ref != ctx.kit_sha:
                    findings.append(Finding(
                        "workflow-pin", f"pin {ref[:12]} differs from the running kit {ctx.kit_sha[:12]}", path,
                    ))
                if not VERSION_COMMENT_RE.match(post.encode()):
                    findings.append(Finding("workflow-pin", "kit pin needs a version comment such as `# v1.0.0`", path))
    # Every action added in a workflow must be pinned to a full SHA.
    for path, lines in ctx.added_lines().items():
        if not re.match(r"^\.github/(workflows/[^/]+\.ya?ml|actions/.+/action\.ya?ml)$", path):
            continue
        for line_no, text in lines:
            m = USES_RE.match(text)
            if not m:
                continue
            ref = m.group("ref")
            if ref.startswith("./") or ref.startswith("docker://"):
                continue
            if "@" not in ref or not SHA_RE.match(ref.rsplit("@", 1)[1]):
                findings.append(Finding("workflow-pin", f"`{ref}` is not pinned to a full SHA", path, line_no))
    return findings
