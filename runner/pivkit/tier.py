"""Tier from changed paths. The highest tier of any path wins. Nobody lowers it by hand."""

from dataclasses import dataclass

from . import globs
from .config import DEPENDENCY_BOTS, DEPENDENCY_FILES, HARD_R1, Config

R0, R1, R2 = 0, 1, 2
NAMES = {R0: "R0", R1: "R1", R2: "R2"}


@dataclass
class TierResult:
    tier: int
    reason: str
    per_path: dict

    @property
    def name(self) -> str:
        return NAMES[self.tier]


def path_tier(path: str, cfg: Config) -> int:
    if globs.match_any(path, cfg.r2):
        return R2
    if globs.match_any(path, HARD_R1):
        return R1
    if globs.match_any(path, cfg.r0):
        return R0
    return R1


def from_paths(paths, cfg: Config) -> TierResult:
    per_path = {}
    for p in paths:
        per_path[p] = path_tier(p, cfg)
    if not per_path:
        return TierResult(R0, "no changed paths", per_path)
    top = max(per_path.values())
    worst = sorted(p for p, t in per_path.items() if t == top)
    return TierResult(top, f"{NAMES[top]} from {worst[0]}", per_path)


def bot_only(author: str | None, commits) -> bool:
    """The pull request is from a bot, and every commit in it was authored by a bot."""
    return author in DEPENDENCY_BOTS and bool(commits) and all("[bot]@" in c.author_email for c in commits)


def is_dependency_bump(paths, author: str | None, commits=()) -> bool:
    if not bot_only(author, commits) or not paths:
        return False
    return all(globs.match_any(p, DEPENDENCY_FILES) for p in paths)



def _normalise_action_pins(text: bytes, kit_repository: str) -> bytes:
    import re
    kit = re.escape(kit_repository.encode())
    rx = re.compile(rb"^(\s*-?\s*uses:\s*)(?!" + kit + rb"/)([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)@[^\s#]+(\s*#.*)?$", re.M)
    return rx.sub(rb"\1\2@PIN", text)


def is_action_bump(ctx) -> bool:
    """A bot pull request that only moves action pins in workflow files. Kit pins never count."""
    if not bot_only(ctx.pr.author, ctx.commits()):
        return False
    changes = ctx.changes()
    if not changes:
        return False
    for ch in changes:
        if ch.status != "M" or not (ch.path.startswith(".github/workflows/") or ch.path.startswith(".github/actions/")):
            return False
        base = ctx.repo.show(ctx.base, ch.path) or b""
        head = ctx.repo.show(ctx.head, ch.path) or b""
        if _normalise_action_pins(base, ctx.cfg.kit_repository) != _normalise_action_pins(head, ctx.cfg.kit_repository):
            return False
    return True
