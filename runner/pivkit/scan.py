"""`piv scan`: gitleaks on base..head and osv-scanner on changed lock files.

Scanner settings come from the base commit. The head copies are never read.
"""

import json
import os
import shutil
import subprocess

from . import globs
from .gitio import Repo

LOCK_FILES = (
    "Cargo.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "go.mod", "go.sum",
    "poetry.lock", "uv.lock", "Pipfile.lock", "Gemfile.lock", "composer.lock", "mix.lock",
    "requirements*.txt", "Package.resolved", "pubspec.lock", "packages.lock.json", "bun.lock",
)
KIT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _write(path: str, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def gitleaks(repo: Repo, base: str, head: str, work: str, tip: str | None = None) -> list[dict]:
    tip = tip or base  # Configs come from the base tip. The log starts at the fork point.
    if base == head:
        return []
    cfg = os.path.join(work, "gitleaks.toml")
    base_cfg = repo.show(tip, ".gitleaks.toml")
    if base_cfg is not None:
        _write(cfg, base_cfg)
    else:
        shutil.copy(os.path.join(KIT_DIR, "scan", "gitleaks-default.toml"), cfg)
    ignore = os.path.join(work, "gitleaksignore")
    _write(ignore, repo.show(tip, ".gitleaksignore") or b"")
    report = os.path.join(work, "gitleaks.json")
    # The log options stop the repository's own .gitattributes from hiding added lines.
    proc = subprocess.run([
        "gitleaks", "git", repo.path, "--log-opts", f"--text --no-textconv --no-ext-diff --diff-merges=first-parent {base}..{head}", "--redact", "--no-banner",
        "--config", cfg, "--gitleaks-ignore-path", ignore,
        "--report-format", "json", "--report-path", report, "--exit-code", "0",
    ], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"gitleaks failed: {proc.stderr.strip()[-400:]}")
    with open(report, encoding="utf-8") as fh:
        data = json.load(fh) or []
    # Keep only what is safe to print. The secret itself is redacted, but drop it anyway.
    return [{"tool": "gitleaks", "rule": d.get("RuleID", "?"), "path": d.get("File"),
             "line": d.get("StartLine"), "id": d.get("Fingerprint", "")} for d in data]


def osv_ids(report: dict) -> set[tuple[str, str]]:
    out = set()
    for result in report.get("results") or []:
        for pkg in result.get("packages") or []:
            name = (pkg.get("package") or {}).get("name", "?")
            for v in pkg.get("vulnerabilities") or []:
                out.add((name, v.get("id", "?")))
            for g in pkg.get("groups") or []:
                for vid in g.get("ids") or []:
                    out.add((name, vid))
    return out


def new_vulns(base_report: dict | None, head_report: dict) -> list[tuple[str, str]]:
    before = osv_ids(base_report or {})
    return sorted(osv_ids(head_report) - before)


def _osv_scan(lock: str, cfg: str) -> dict:
    cmd = ["osv-scanner", "scan", "source", "--config", cfg, "--format", "json", "-L", lock]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    # Exit 1 means vulnerabilities found. 128 means no packages. Anything else is a failure.
    if proc.returncode not in (0, 1, 128):
        raise RuntimeError(f"osv-scanner failed on {lock}: {proc.stderr.strip()[-400:]}")
    # Fail closed. A lock file with content that osv cannot read must not pass as clean.
    if proc.returncode == 128:
        if os.path.getsize(lock) > 0:
            raise RuntimeError(f"osv-scanner found no packages in {os.path.basename(lock)}")
        return {}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"osv-scanner output for {os.path.basename(lock)} is not JSON") from exc


def osv(repo: Repo, base: str, head: str, work: str, tip: str | None = None) -> list[dict]:
    tip = tip or base
    changed = [c.path for c in repo.changes(base, head) if c.status != "D"]
    locks = [p for p in changed if globs.match_any(p, LOCK_FILES)]
    if not locks:
        return []
    # Always pass a config, so no copy in the scanned tree is ever read.
    cfg = os.path.join(work, "osv-scanner.toml")
    base_cfg = repo.show(tip, "osv-scanner.toml")
    if base_cfg is not None:
        _write(cfg, base_cfg)
    else:
        shutil.copy(os.path.join(KIT_DIR, "scan", "osv-scanner-default.toml"), cfg)
    findings = []
    for path in locks:
        head_file = os.path.join(work, "head", path)
        _write(head_file, repo.show(head, path) or b"")
        head_report = _osv_scan(head_file, cfg)
        base_report = None
        old = repo.show(base, path)
        if old is not None:
            base_file = os.path.join(work, "base", path)
            _write(base_file, old)
            base_report = _osv_scan(base_file, cfg)
        for name, vid in new_vulns(base_report, head_report):
            findings.append({"tool": "osv-scanner", "rule": vid, "path": path, "line": 1, "id": f"{name}:{vid}",
                             "package": name})
    return findings


def sarif(findings: list[dict]) -> dict:
    results = []
    for f in findings:
        text = f"{f['tool']} {f['rule']}" + (f" in {f['package']}" if f.get("package") else "")
        results.append({
            "ruleId": f"{f['tool']}/{f['rule']}", "level": "error", "message": {"text": text},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": f["path"] or "."},
                                                "region": {"startLine": max(int(f.get("line") or 1), 1)}}}],
        })
    return {"version": "2.1.0", "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
            "runs": [{"tool": {"driver": {"name": "piv-scan", "informationUri": "https://github.com/anzellai/piv"}},
                      "results": results}]}


def main(args) -> int:
    repo = Repo(args.repo)
    head = repo.rev(args.head)
    tip = repo.rev(args.base)
    base = repo.merge_base(tip, head)
    os.makedirs(args.work, exist_ok=True)
    findings = gitleaks(repo, base, head, args.work, tip) + osv(repo, base, head, args.work, tip)
    github = os.environ.get("GITHUB_ACTIONS") == "true"
    for f in findings:
        what = f"{f['tool']} {f['rule']}" + (f" in {f['package']}" if f.get("package") else "")
        if github:
            print(f"::error file={f['path']},line={f.get('line') or 1},title=piv scan::new finding: {what}")
        else:
            print(f"[scan] {f['path']}:{f.get('line') or 1}: new finding: {what}")
    if args.sarif:
        with open(args.sarif, "w", encoding="utf-8") as fh:
            json.dump(sarif(findings), fh)
    print(f"piv scan: {len(findings)} new finding(s)")
    return 1 if findings else 0
