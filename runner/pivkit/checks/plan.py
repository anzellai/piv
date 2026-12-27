import re

from .. import tier as tier_mod
from . import Finding, check

R1_SECTIONS = (
    "Goal", "Discovery facts", "Consumers and blast radius", "Reversibility and rollout",
    "Pre-mortem", "Trade-offs", "Slices", "Done criteria", "Progress log",
)
R2_SECTIONS = R1_SECTIONS + ("Threat model", "Spikes")
PLAN_LINE_RE = re.compile(r"^Plan:\s*`?([^\s`]+\.md)`?\s*$", re.M | re.I)


def headings(text: str) -> list[str]:
    out = []
    fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        elif not fence and line.startswith("## "):
            out.append(line[3:].strip().lower())
    return out


def missing_sections(text: str, tier: int) -> list[str]:
    want = R2_SECTIONS if tier >= tier_mod.R2 else R1_SECTIONS
    have = headings(text)
    return [s for s in want if not any(h.startswith(s.lower()) for h in have)]


def plan_paths(ctx) -> list[str]:
    prefix = ctx.cfg.plan_dir + "/"
    paths = [
        ch.path for ch in ctx.changes()
        if ch.status != "D" and ch.path.startswith(prefix) and ch.path.endswith(".md")
    ]
    for m in PLAN_LINE_RE.finditer(ctx.pr.body or ""):
        p = m.group(1).lstrip("./")
        if p.startswith(prefix) and p not in paths:
            paths.append(p)
    return paths


@check("plan")
def run(ctx):
    if ctx.tier.tier < tier_mod.R1 or ctx.pr.number is None:
        return []
    paths = plan_paths(ctx)
    if not paths:
        return [Finding(
            "plan", f"{ctx.tier.name} needs a plan in {ctx.cfg.plan_dir}/. Add one, or put "
            f"`Plan: {ctx.cfg.plan_dir}/<file>.md` in the pull request body.",
        )]
    findings = []
    best = None
    for path in paths:
        text = ctx.repo.show(ctx.head, path)
        if text is None:
            findings.append(Finding("plan", f"plan {path} does not exist at head", path))
            continue
        gaps = missing_sections(text.decode(errors="replace"), ctx.tier.tier)
        if best is None or len(gaps) < len(best[1]):
            best = (path, gaps)
    if best is None:
        return findings
    path, gaps = best
    if gaps:
        return [Finding("plan", f"plan {path} lacks sections: {', '.join(gaps)}", path)]
    ctx.cache["plan_path"] = path
    return []
