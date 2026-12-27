"""Break each rule once on purpose. The selftest must fail for every mutant.

Run: python3 -I tests/mutants.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CK = "runner/pivkit/checks/"

# (rule, file, original text, broken text). One or more per check.
MUTANTS = [
    ("tier", "runner/pivkit/tier.py", "    top = max(per_path.values())", "    top = min(per_path.values())"),
    ("tier", "runner/pivkit/config.py", '    ".github/**",\n', ""),
    ("tier", CK + "tier_check.py", "    if ctx.kit_sha not in ctx.release_shas:\n        return False\n", ""),
    ("config", "runner/pivkit/config.py", "    raw = repo.show(base, CONFIG_PATH)", "    raw = repo.show(\"HEAD\", CONFIG_PATH)"),
    ("commit-title", "runner/pivkit/config.py", "DEFAULT_TITLE_MAX = 100", "DEFAULT_TITLE_MAX = 150"),
    ("commit-title", "runner/pivkit/config.py", "    cfg.title_max = title_max", "    cfg.title_max = DEFAULT_TITLE_MAX"),
    ("config", "runner/pivkit/config.py", "not 50 <= title_max <= 200", "not 50 <= title_max"),
    ("config", "runner/pivkit/config.py", "not 50 <= title_max <= 200", "not 49 <= title_max <= 200"),
    ("config", "runner/pivkit/config.py", "not 50 <= title_max <= 200", "not 50 < title_max < 200"),
    ("commit-title", CK + "commit_title.py", "        p = problem(ctx.pr.title, ctx.cfg.title_max)", "        p = problem(ctx.pr.title, 100)"),
    ("config", "runner/pivkit/config.py", "    if not isinstance(title_max, int) or not", "    if not"),
    ("commit-title", CK + "commit_title.py", '    title = SQUASH_SUFFIX_RE.sub("", title)', "    pass"),
    ("commit-title", CK + "commit_title.py", "    if ctx.pr.number is not None:\n        p = problem(ctx.pr.title, ctx.cfg.title_max)", "    if False:\n        p = problem(ctx.pr.title, ctx.cfg.title_max)"),
    ("managed-files", CK + "managed.py", "    elif piv != ctx.kit_file(\"PIV.md\"):", "    elif False:"),
    ("managed-files", CK + "managed.py", "    if begins != 1 or ends != 1:", "    if begins > 9:"),
    ("workflow-pin", CK + "pin.py", '    if not SHA_RE.match(ctx.kit_sha or ""):', "    if False:"),
    ("workflow-pin", CK + "pin.py", "                elif ref != ctx.kit_sha:", "                elif False:"),
    ("workflow-pin", CK + "pin.py", '            if "@" not in ref or not SHA_RE.match(', '            if False and not SHA_RE.match('),
    ("workflow-pin", CK + "pin.py", "    if not ctx.kit_self and ctx.kit_sha not in ctx.release_shas:", "    if False:"),
    ("tier", "runner/pivkit/tier.py", "        if _normalise_action_pins(base, ctx.cfg.kit_repository) != _normalise_action_pins(", "        if False and _normalise_action_pins(base, ctx.cfg.kit_repository) != _normalise_action_pins("),
    ("tier", "runner/pivkit/tier.py", '(?!" + kit + rb"/)', '(?:)'),
    ("plan", CK + "plan.py", "    want = R2_SECTIONS if tier >= tier_mod.R2 else R1_SECTIONS", "    want = R1_SECTIONS"),
    ("plan", CK + "plan.py", "    if not paths:\n        return [Finding(", "    if False:\n        return [Finding("),
    ("review-record", CK + "review.py", '    return rec.get("tree") == ctx.head_tree() and', '    return True or'),
    ("review-record", CK + "review.py", "    if comment.edited:\n        return False\n", ""),
    ("review-record", CK + "review.py", "    return comment.association in TRUSTED_ASSOCIATIONS or", "    return True or"),
    ("review-record", CK + "review.py", "    last = matching[-1]", "    last = matching[0]"),
    ("review-record", CK + "review.py", "        findings += _judge(ctx, \"design\", _bound_design)\n", ""),
    ("tracked-secrets", CK + "secrets.py", '        if ch.status not in ("A", "R", "C"):', '        if ch.status not in ("M",):'),
    # Both defences against a repository's own .gitattributes go at once. Each alone is enough.
    ("git", "runner/pivkit/gitio.py",
     '"-c", "diff.external=", "--attr-source=" + EMPTY_TREE,\n)\nDIFF_FLAGS = ("--no-renames", "--text", ',
     '"-c", "diff.external=",\n)\nDIFF_FLAGS = ("--no-renames", '),
    ("git", "runner/pivkit/gitio.py", 'DIFF_FLAGS = ("--no-renames", ', 'DIFF_FLAGS = ("-M", '),
    ("scan-suppression", CK + "suppression.py", "gitleaks:allow|", "gitleaks:never|"),
    ("scan-suppression", "runner/pivkit/context.py", "\n                and self.repo.show(self.head, path) == self.kit_file(\"PIV.md\")", ""),
    ("scan-suppression", "runner/pivkit/context.py", "        return (not self.kit_self and path == MANAGED_METHOD", "        return (False and path == MANAGED_METHOD"),
    ("scan-suppression", "runner/pivkit/context.py", "        return (not self.kit_self and path == MANAGED_METHOD", "        return (path == MANAGED_METHOD"),
    ("scan-suppression", "runner/pivkit/context.py", "        return (not self.kit_self and path == MANAGED_METHOD", "        return (not self.kit_self and path.endswith(\"PIV.md\")"),
    ("personal-mail", CK + "mail.py", "    return True\n", "    return False\n"),
    ("no-ai-attribution", CK + "attribution.py", "    return sorted({why for rx, why in PATTERNS", "    return sorted({why for rx, why in PATTERNS[:0]"),
    ("prose", CK + "prose.py", 'if ";" in line:', 'if "§" in line:'),
    ("prose", CK + "prose.py", "MAX_WORDS = 30", "MAX_WORDS = 300"),
    ("review-record", CK + "review.py", "    if path not in plan_paths(ctx):", "    if False:"),
    ("tier", CK + "tier_check.py", "            if any(globs.match_any(p, ctx.cfg.r2) for p in paths):\n                result = tier_mod.TierResult(tier_mod.R1, \"exact", "            if False:\n                result = tier_mod.TierResult(tier_mod.R1, \"exact"),
    ("managed-files", CK + "managed.py", "        if caller != want:", "        if False:"),
    ("tier", "runner/pivkit/cli.py", "    return repo.merge_base(base_tip, head)", "    return base_tip"),
    ("managed-files", "runner/pivkit/cli.py", "if parts[0] not in out or version_key(tag) > version_key(out[parts[0]]):", "if parts[0] not in out:"),
    ("tier", "runner/pivkit/tier.py", "    if globs.match_any(path, HARD_R1):\n        return R1\n", ""),
    ("tier", CK + "tier_check.py", "            if any(globs.match_any(p, ctx.cfg.r2) for p in paths):\n                result = tier_mod.TierResult(tier_mod.R1, \"dependency", "            if False:\n                result = tier_mod.TierResult(tier_mod.R1, \"dependency"),
    ("audit", "runner/pivkit/audit.py", "                if suite not in newest or", "                if True or"),
    ("review-record", "runner/pivkit/cli.py", "    return config_mod.load(repo, tip)", "    return config_mod.load(repo, repo.merge_base(tip, \"HEAD\"))"),
    ("workflow-pin", CK + "pin.py", "if old_tag and version_key(new_tag) < version_key(old_tag):", "if False:"),
    # The rules below are proven by unit tests, so their mutants run the unit tests.
    ("audit", "runner/pivkit/audit.py", '    if run.get("path") != path:', "    if False:"),
    ("audit", "runner/pivkit/audit.py", "    if _file(repo, CALLER, head) != want:", "    if False:"),
    ("audit", "runner/pivkit/audit.py", "        latest = named[-1]", "        latest = named[0]"),
    ("audit", "runner/pivkit/audit.py", '    if (pr.get("base") or {}).get("ref") != default_branch:', "    if False:"),
    ("audit", "runner/pivkit/audit.py", "    if got != want:", "    if False:"),
    ("audit", "runner/pivkit/audit.py", ">= version_key(releases[base_pin])", ">= (-9,)"),
    ("audit", "runner/pivkit/audit.py", "            if app != ACTIONS_APP:", "            if False:"),
    ("audit", "runner/pivkit/audit.py", '        if r.get("bypass_actors"):', "        if False:"),
    ("audit", "runner/pivkit/audit.py", '"--squash", "--match-head-commit", head]', '"--squash"]'),
    ("audit", "runner/pivkit/audit.py", "            break\n", "            pass\n"),
    ("audit", "runner/pivkit/audit.py", 'KIT_REQUIRED = REQUIRED + ("test",)', "KIT_REQUIRED = REQUIRED"),
    ("audit", "runner/pivkit/gh.py", '    return cmp.get("status") in ("identical", "ahead")', "    return True"),
    ("scan", "runner/pivkit/scan.py", '"--redact", ', ""),
    ("scan", "runner/pivkit/scan.py", '"--text --no-textconv --no-ext-diff --diff-merges=first-parent {base}', '"--text --no-textconv --no-ext-diff {base}'),
    ("scan", "runner/pivkit/scan.py", 'base_cfg = repo.show(tip, "osv-scanner.toml")', 'base_cfg = repo.show(head, "osv-scanner.toml")'),
    ("scan", "runner/pivkit/scan.py", 'base_cfg = repo.show(tip, ".gitleaks.toml")', 'base_cfg = repo.show(head, ".gitleaks.toml")'),
]
UNIT_RULES = {"audit", "scan"}


def run_one(rule, rel, old, new) -> str | None:
    with tempfile.TemporaryDirectory(prefix="piv-mutant-") as tmp:
        for item in ("runner", "tests", "templates", "scan", "PIV.md", "README.md"):
            src = os.path.join(KIT, item)
            dst = os.path.join(tmp, item)
            (shutil.copytree if os.path.isdir(src) else shutil.copy)(src, dst)
        path = os.path.join(tmp, rel)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if text.count(old) != 1:
            return f"mutant for {rule} does not apply once in {rel}"
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, new))
        if rule in UNIT_RULES:
            cmd = [sys.executable, "-I", "-m", "unittest", "discover", "-s", "tests", "-t", "."]
        else:
            cmd = [sys.executable, "-I", os.path.join(tmp, "runner", "piv"), "selftest"]
        proc = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True)
        if proc.returncode == 0:
            return f"mutant for {rule} in {rel} survived: the fixtures did not catch it"
    return None


def main() -> int:
    sys.path.insert(0, os.path.join(KIT, "runner"))
    from pivkit.checks import REGISTRY, load_all
    load_all()
    from_checks = set(REGISTRY)
    covered = {m[0] for m in MUTANTS}
    problems = [f"no mutant for check {c}" for c in sorted(from_checks - covered)]
    for m in MUTANTS:
        err = run_one(*m)
        if err:
            problems.append(err)
    for p in problems:
        print(p)
    print(f"mutants: {len(MUTANTS)} run, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
