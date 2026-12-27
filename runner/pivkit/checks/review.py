"""Review records are pull request comments with a verdict block.

A final record binds the head tree hash. Adding the record does not change the tree.
A design record binds a plan file blob that existed at base or in the pull request.
"""

import re

from .. import tier as tier_mod
from ..config import TRUSTED_ASSOCIATIONS
from . import Finding, check

BLOCK_RE = re.compile(r"^```[a-z]*\s*\npiv-review:\s*(?P<kind>[a-z]+)\s*\n(?P<body>.*?)^```", re.M | re.S)
FIELD_RE = re.compile(r"^(?P<key>[a-z-]+):\s*(?P<value>.*?)\s*$")
POSITIVE = {"final": "DONE", "design": "APPROVE"}


def parse_records(body: str) -> list[dict]:
    out = []
    for m in BLOCK_RE.finditer(body.replace("\r\n", "\n")):
        rec = {"kind": m.group("kind")}
        for line in m.group("body").splitlines():
            f = FIELD_RE.match(line)
            if f:
                rec[f.group("key")] = f.group("value")
        out.append(rec)
    return out


def trusted(comment, cfg) -> bool:
    # An edited comment keeps its author, but anyone with write access can edit it. Ignore it.
    if comment.edited:
        return False
    return comment.association in TRUSTED_ASSOCIATIONS or comment.author in cfg.trusted


def records(ctx, kind: str) -> list[dict]:
    out = []
    for c in ctx.comments:
        if not trusted(c, ctx.cfg):
            continue
        out.extend(r for r in parse_records(c.body) if r["kind"] == kind)
    return out


def _bound_final(ctx, rec) -> bool:
    return rec.get("tree") == ctx.head_tree() and rec.get("tier") == ctx.tier.name


def _bound_design(ctx, rec) -> bool:
    path = rec.get("plan", "")
    blob = rec.get("blob", "")
    if not path or not re.fullmatch(r"[0-9a-f]{40}", blob):
        return False
    from .plan import plan_paths  # The record must name this pull request's own plan.
    if path not in plan_paths(ctx):
        return False
    if rec.get("tier") != ctx.tier.name or blob not in ctx.repo.blobs_in_range(ctx.base, ctx.head, path):
        return False
    # The approved plan must still be the plan. Only a new line in the progress log may follow.
    head = ctx.repo.show(ctx.head, path)
    approved = ctx.repo.blob(blob)
    return head is not None and approved is not None and _above_log(head) == _above_log(approved)


def _above_log(text: bytes) -> bytes:
    return text.split(b"\n## Progress log", 1)[0]


def _judge(ctx, kind, bound) -> list[Finding]:
    matching = [r for r in records(ctx, kind) if bound(ctx, r)]
    want = POSITIVE[kind]
    if not matching:
        what = "the head tree " + ctx.head_tree()[:12] if kind == "final" else "a plan blob in this pull request"
        return [Finding(
            "review-record", f"{ctx.tier.name} needs a `piv-review: {kind}` record from a trusted author "
            f"bound to {what} with `tier: {ctx.tier.name}`. Re-run this job after posting it.",
        )]
    last = matching[-1]
    if last.get("verdict") != want:
        return [Finding("review-record", f"latest {kind} review says {last.get('verdict') or 'nothing'}, not {want}")]
    return []


@check("review-record")
def run(ctx):
    if ctx.tier.tier < tier_mod.R1 or ctx.pr.number is None:
        return []
    findings = []
    if ctx.tier.tier >= tier_mod.R2:
        findings += _judge(ctx, "design", _bound_design)
    findings += _judge(ctx, "final", _bound_final)
    return findings
