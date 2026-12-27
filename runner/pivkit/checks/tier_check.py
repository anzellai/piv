import re

from .. import globs
from .. import tier as tier_mod
from . import Finding, check
from .managed import AGENTS_PATH, PIV_PATH, agents_outside_block, caller_files, normalise_pins, pins_in

REVERT_RE = re.compile(r"^This reverts commit ([0-9a-f]{40})\.?$", re.M)


def _exact_revert(ctx) -> bool:
    commits = [c for c in ctx.commits() if len(c.parents) == 1]
    if len(commits) != 1 or len(ctx.commits()) != 1:
        return False
    m = REVERT_RE.search(commits[0].message)
    if not m:
        return False
    target = m.group(1)
    try:
        ctx.repo.rev(target)
    except Exception:
        return False
    if not ctx.repo.is_ancestor(target, ctx.base):
        return False
    want = ctx.repo.patch_id(target, target + "^")
    got = ctx.repo.patch_id(ctx.base, ctx.head)
    return want is not None and want == got


def _sync(ctx) -> bool:
    """A sync pull request: only managed files change, and each equals the released kit output."""
    callers = set(caller_files(ctx.repo, ctx.head, ctx.cfg.kit_repository))
    allowed = {PIV_PATH, AGENTS_PATH} | callers
    paths = ctx.changed_paths()
    if not paths or any(p not in allowed for p in paths):
        return False
    if ctx.kit_sha not in ctx.release_shas:
        return False
    if PIV_PATH in paths and ctx.repo.show(ctx.head, PIV_PATH) != ctx.kit_file("PIV.md"):
        return False
    if AGENTS_PATH in paths:
        if agents_outside_block(ctx.repo.show(ctx.base, AGENTS_PATH)) != agents_outside_block(
            ctx.repo.show(ctx.head, AGENTS_PATH)
        ):
            return False
    for path in callers & set(paths):
        base = ctx.repo.show(ctx.base, path)
        head = ctx.repo.show(ctx.head, path)
        if base is None or head is None:
            return False
        if normalise_pins(base, ctx.cfg.kit_repository) != normalise_pins(head, ctx.cfg.kit_repository):
            return False
        if {sha for sha, _ in pins_in(head, ctx.cfg.kit_repository)} != {ctx.kit_sha}:
            return False
    return True


@check("tier")
def run(ctx):
    paths = ctx.changed_paths()
    result = tier_mod.from_paths(paths, ctx.cfg)
    if result.tier > tier_mod.R0:
        if tier_mod.is_dependency_bump(paths, ctx.pr.author, ctx.commits()):
            if any(globs.match_any(p, ctx.cfg.r2) for p in paths):
                result = tier_mod.TierResult(tier_mod.R1, "dependency bump by a bot on an R2 path", result.per_path)
            else:
                result = tier_mod.TierResult(tier_mod.R0, "dependency bump by a bot", result.per_path)
        elif _exact_revert(ctx):
            # A revert can undo a rule that was made stricter. A hard R2 path stays at least R1.
            if any(globs.match_any(p, ctx.cfg.r2) for p in paths):
                result = tier_mod.TierResult(tier_mod.R1, "exact revert of an R2 path", result.per_path)
            else:
                result = tier_mod.TierResult(tier_mod.R0, "exact revert", result.per_path)
        elif _sync(ctx):
            result = tier_mod.TierResult(tier_mod.R0, "sync to a released kit", result.per_path)
        elif result.tier == tier_mod.R2 and tier_mod.is_action_bump(ctx):
            result = tier_mod.TierResult(tier_mod.R1, "action pin bump by a bot", result.per_path)
    ctx.tier = result
    return []
