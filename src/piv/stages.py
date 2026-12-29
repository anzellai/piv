"""The stages of `piv validate` after conform: docs, secrets, deps, sast, ci, containers, sbom,
dast and results. On a change they block only on findings that are new against the base. On
the default branch they report, so old findings never turn every build red."""

import contextlib
import importlib.resources
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from . import tools
from .config import Settings
from .host import Context
from .review import match
from .util import Finding, Git, PivError

OUT = "piv-out"


@contextlib.contextmanager
def base_tree(git: Git, base: str):
    tmp = tempfile.mkdtemp(prefix="piv-base-")
    work = os.path.join(tmp, "w")
    try:
        git("worktree", "add", "--detach", "--quiet", work, base)
        yield work
    finally:
        git("worktree", "remove", "--force", work, check=False)
        shutil.rmtree(tmp, ignore_errors=True)


def _tool(name: str, findings: list[Finding], stage: str) -> str | None:
    try:
        return tools.get(name)
    except (PivError, OSError) as e:
        findings.append(Finding(stage, "tool", f"{name} is unavailable: {e}", blocking=False))
        return None


def _json(proc, name: str, ok: tuple[int, ...]):
    """The tool's JSON output. A crash, an unknown exit code or empty output is an error."""
    if proc.returncode not in ok or not (proc.stdout or "").strip():
        raise PivError(f"{name} failed (exit {proc.returncode}): {(proc.stderr or '').strip()[-300:]}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise PivError(f"{name} printed no valid JSON") from e


def _new_only(ctx: Context, git: Git, root: str, scan, stage: str) -> list[Finding]:
    """Run `scan(dir) -> {key: Finding}` at head, and at base on a change. Keep what is new."""
    head = scan(root)
    if ctx.mode != "change" or not ctx.base:
        for f in head.values():
            f.blocking = False
        return list(head.values())
    with base_tree(git, ctx.base) as work:
        old = scan(work)
    out = []
    for k, f in head.items():
        if k in old:
            continue
        out.append(f)
    return out


# docs ---------------------------------------------------------------------------------------

LINK = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def strip_code_spans(line: str) -> str:
    """Replace inline code spans with a space, as CommonMark reads them on one line."""
    out, i = [], 0
    while i < len(line):
        c = line[i]
        if c == "\\":
            out.append(line[i:i + 2])
            i += 2
            continue
        if c != "`":
            out.append(c)
            i += 1
            continue
        j = i
        while j < len(line) and line[j] == "`":
            j += 1
        run = j - i
        k = j
        close = -1
        while k < len(line):
            if line[k] != "`":
                k += 1
                continue
            m = k
            while m < len(line) and line[m] == "`":
                m += 1
            if m - k == run:
                close = m
                break
            k = m
        if close < 0:
            out.append(line[i:j])
            i = j
        else:
            out.append(" ")
            i = close
    return "".join(out)


FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")


def fence(line: str) -> tuple[str, int] | None:
    """The character and run length of a line that opens a code fence, or None."""
    m = FENCE.match(line)
    if not m or (m.group(1)[0] == "`" and "`" in m.group(2)):
        return None
    return m.group(1)[0], len(m.group(1))


def closes(line: str, opened: tuple[str, int]) -> bool:
    m = FENCE.match(line)
    return bool(m) and m.group(1)[0] == opened[0] and len(m.group(1)) >= opened[1] \
        and not m.group(2).strip(" \t")


def docs(ctx: Context, git: Git, root: str, s: Settings, changed: list[str]) -> list[Finding]:
    out = []
    files = changed if ctx.mode == "change" else [p for p in git.ls("HEAD")]
    for path in files:
        if not path.endswith(".md") or not os.path.isfile(os.path.join(root, path)):
            continue
        site = match(path, s.site)
        with open(os.path.join(root, path), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        opened = None
        for n, line in enumerate(text.splitlines(), 1):
            if opened:
                if closes(line, opened):
                    opened = None
                continue
            opened = fence(line)
            if opened:
                continue
            for target in LINK.findall(strip_code_spans(line)):
                if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
                    continue
                rel = target.split("#", 1)[0]
                if not rel or (site and rel.startswith("/")):
                    continue
                full = os.path.normpath(os.path.join(root, os.path.dirname(path), rel)) if not rel.startswith("/") \
                    else os.path.join(root, rel.lstrip("/"))
                if not os.path.exists(full):
                    out.append(Finding("docs", "link", f"broken relative link to {target}", path, n,
                                       blocking=ctx.mode == "change"))
    return out


# secrets ------------------------------------------------------------------------------------

def secrets(ctx: Context, git: Git, root: str, s: Settings) -> list[Finding]:
    out: list[Finding] = []
    if ctx.mode == "change" and ctx.base:
        rng = f"{ctx.base}..{ctx.head}"
    elif ctx.before and git.rev(ctx.before):
        rng = f"{ctx.before}..{ctx.head}"
    else:
        rng = f"{ctx.head}~1..{ctx.head}" if git.rev(f"{ctx.head}~1") else ctx.head
    exe = _tool("betterleaks", out, "secrets")
    if not exe:
        return out
    with tempfile.TemporaryDirectory(prefix="piv-bl-") as tmp:
        report = os.path.join(tmp, "r.json")
        proc = subprocess.run([exe, "git", root, "--revision", rng, "-o", report, "--redact",
                               "--no-banner", "-s", "--exit-code", "0"], capture_output=True, text=True)
        if proc.returncode != 0 or not os.path.exists(report):
            raise PivError(f"betterleaks failed: {proc.stderr.strip()[-400:]}")
        try:
            with open(report, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as e:
            raise PivError("betterleaks wrote no valid report") from e
    for f in data.get("findings") or []:
        loc = f.get("location") or {}
        path = loc.get("path")
        key = f"secrets.{f.get('rule_id', '?')}"
        if s.excepted(key, path):
            continue
        sha = (f.get("attributes") or {}).get("git.sha", "")[:7]
        out.append(Finding("secrets", f.get("rule_id", "?"), f"possible secret in commit {sha}; rotate it, then rewrite the branch",
                           path, loc.get("start_line"), blocking=ctx.mode == "change"))
    return out


# deps ---------------------------------------------------------------------------------------

def _osv(exe: str, where: str) -> dict:
    proc = subprocess.run([exe, "scan", "source", "-r", "--format", "json", "--allow-no-lockfiles", where],
                          capture_output=True, text=True)
    if proc.returncode not in (0, 1) or not proc.stdout.strip():
        if "no package sources found" in (proc.stderr + proc.stdout).lower():
            return {}
        raise PivError(f"osv-scanner failed: {proc.stderr.strip()[-400:]}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise PivError("osv-scanner printed no valid JSON") from e
    found = {}
    for res in data.get("results") or []:
        src = os.path.relpath((res.get("source") or {}).get("path", ""), where)
        for pkg in res.get("packages") or []:
            name = (pkg.get("package") or {}).get("name", "?")
            sev = {}
            for g in pkg.get("groups") or []:
                for i in g.get("ids") or []:
                    sev[i] = g.get("max_severity") or ""
            for v in pkg.get("vulnerabilities") or []:
                vid = v.get("id", "?")
                try:
                    score = float(sev.get(vid) or 0)
                except ValueError:
                    score = 0.0
                found[(name, vid)] = (src, score)
    return found


def deps(ctx: Context, git: Git, root: str, s: Settings) -> list[Finding]:
    out: list[Finding] = []
    exe = _tool("osv-scanner", out, "deps")
    if not exe:
        return out

    def scan(where):
        res = {}
        for (name, vid), (src, score) in _osv(exe, where).items():
            if s.excepted(f"deps.{vid}"):
                continue
            res[(name, vid)] = Finding("deps", vid, f"{name} has {vid} (severity {score or 'unknown'})", src,
                                       blocking=score >= 7.0)
        return res
    return out + _new_only(ctx, git, root, scan, "deps")


# sast ---------------------------------------------------------------------------------------

def sast(ctx: Context, git: Git, root: str, s: Settings) -> list[Finding]:
    out: list[Finding] = []
    exe = _tool("opengrep", out, "sast")
    if not exe:
        return out
    rules = importlib.resources.files("piv").joinpath("rules", "piv.yml").read_text("utf-8")
    with tempfile.TemporaryDirectory(prefix="piv-og-") as tmp:
        cfg = os.path.join(tmp, "piv.yml")
        with open(cfg, "w", encoding="utf-8") as fh:
            fh.write(rules)
        cmd = [exe, "scan", "--config", cfg, "--json", "--quiet", "--no-git-ignore"]
        if ctx.mode == "change" and ctx.base:
            cmd += ["--baseline-commit", ctx.base]
        # Scan a clean copy of the head. Test commands may have changed the working tree.
        with base_tree(git, ctx.head) as work:
            proc = subprocess.run(cmd + ["."], cwd=work, capture_output=True, text=True)
    data = _json(proc, "opengrep", ok=(0, 1))
    for e in data.get("errors") or []:
        if (e.get("level") or "error") == "error":
            out.append(Finding("sast", "error", f"opengrep could not scan: {str(e.get('message', ''))[:200]}",
                               ((e.get("spans") or [{}])[0]).get("file"), blocking=False))
    for r in data.get("results") or []:
        rule = r.get("check_id", "?").split(".")[-1]
        path = r.get("path")
        if s.excepted(f"sast.{rule}", path):
            continue
        sev = (r.get("extra") or {}).get("severity", "")
        out.append(Finding("sast", rule, (r.get("extra") or {}).get("message", "").strip(), path,
                           (r.get("start") or {}).get("line"),
                           blocking=ctx.mode == "change" and sev == "ERROR"))
    return out


# ci config ----------------------------------------------------------------------------------

def ci(ctx: Context, git: Git, root: str, s: Settings) -> list[Finding]:
    out: list[Finding] = []
    if not os.path.isdir(os.path.join(root, ".github", "workflows")):
        return out
    z = _tool("zizmor", out, "ci")
    a = _tool("actionlint", out, "ci")

    def scan(where):
        res = {}
        wf = os.path.join(where, ".github", "workflows")
        if not os.path.isdir(wf):
            return res
        if z:
            proc = subprocess.run([z, "--format", "json", "--no-online-audits", "--min-severity", "high",
                                   "--min-confidence", "medium", ".github/workflows"],
                                  capture_output=True, text=True, cwd=where)
            # zizmor exits 0 when clean and 10 or more when it has findings.
            items = _json(proc, "zizmor", ok=(0, *range(10, 20)))
            for it in items:
                loc = next((l for l in it.get("locations") or [] if (l.get("symbolic") or {}).get("kind") == "Primary"),
                           (it.get("locations") or [{}])[0])
                path = (((loc.get("symbolic") or {}).get("key") or {}).get("Local") or {}).get("verbatim_path", "")
                line = (((loc.get("concrete") or {}).get("location") or {}).get("start_point") or {}).get("row", 0) + 1
                ident = it.get("ident", "?")
                if s.excepted(f"ci.{ident}", path):
                    continue
                res[("zizmor", ident, path)] = Finding("ci", ident, it.get("desc", ""), path, line)
        if a:
            proc = subprocess.run([a, "-format", "{{json .}}"], capture_output=True, text=True, cwd=where)
            items = _json(proc, "actionlint", ok=(0, 1))
            for it in items:
                path = it.get("filepath", "")
                kind = it.get("kind", "?")
                if s.excepted(f"ci.{kind}", path):
                    continue
                res[("actionlint", kind, path, it.get("message", ""))] = Finding("ci", kind, it.get("message", ""), path, it.get("line"))
        return res
    return out + _new_only(ctx, git, root, scan, "ci")


# containers ---------------------------------------------------------------------------------

def containers(ctx: Context, git: Git, root: str, s: Settings) -> list[Finding]:
    out: list[Finding] = []
    files = [p for p in git.ls("HEAD") if match(p, ("Dockerfile", "*.Dockerfile", "Dockerfile.*", "Containerfile"))]
    if not files:
        return out
    exe = _tool("hadolint", out, "containers")
    if not exe:
        return out

    def scan(where):
        res = {}
        for p in files:
            full = os.path.join(where, p)
            if not os.path.isfile(full):
                continue
            proc = subprocess.run([exe, "-f", "json", "--no-fail", full], capture_output=True, text=True)
            # With --no-fail hadolint exits 0, and reports a file it cannot parse as DL1000.
            for it in _json(proc, "hadolint", ok=(0,)):
                if it.get("level") != "error" or s.excepted(f"containers.{it.get('code')}", p):
                    continue
                res[(p, it.get("code"), it.get("message"))] = Finding("containers", it.get("code", "?"), it.get("message", ""), p, it.get("line"))
        return res
    return out + _new_only(ctx, git, root, scan, "containers")


# sbom ---------------------------------------------------------------------------------------

def sbom(ctx: Context, root: str) -> list[Finding]:
    out: list[Finding] = []
    if ctx.mode != "branch":
        return out
    exe = _tool("syft", out, "sbom")
    if not exe:
        return out
    os.makedirs(os.path.join(root, OUT), exist_ok=True)
    target = os.path.join(root, OUT, "sbom.cdx.json")
    proc = subprocess.run([exe, "scan", f"dir:{root}", "-o", f"cyclonedx-json={target}", "-q",
                           "--exclude", f"./{OUT}"], capture_output=True, text=True)
    if proc.returncode != 0:
        out.append(Finding("sbom", "failed", f"syft failed: {proc.stderr.strip()[-300:]}", blocking=False))
        return out
    try:
        with open(target, encoding="utf-8") as fh:
            components = json.load(fh).get("components") or []
    except (OSError, json.JSONDecodeError):
        return [Finding("sbom", "failed", "syft wrote no valid SBOM", blocking=False)]
    if not components:
        out.append(Finding("sbom", "empty", f"{OUT}/sbom.cdx.json lists zero components", blocking=False))
    return out


# dast ---------------------------------------------------------------------------------------

ZAP = "ghcr.io/zaproxy/zaproxy:stable"


def dast(ctx: Context, root: str, s: Settings) -> list[Finding]:
    if not s.dast_url or ctx.event != "schedule":
        return []
    if not tools.docker():
        return [Finding("dast", "docker", "DAST needs Docker on the runner; skipped", blocking=False)]
    os.makedirs(os.path.join(root, OUT), exist_ok=True)
    proc = subprocess.run(["docker", "run", "--rm", "-v", f"{os.path.join(root, OUT)}:/zap/wrk:rw", ZAP,
                           "zap-baseline.py", "-t", s.dast_url, "-J", "zap.json", "-I"],
                          capture_output=True, text=True, timeout=1800)
    if proc.returncode not in (0, 2):
        return [Finding("dast", "failed", f"ZAP baseline failed: {proc.stderr.strip()[-300:]}", blocking=False)]
    return [Finding("dast", "report", f"ZAP baseline report written to {OUT}/zap.json", blocking=False)]


# results ------------------------------------------------------------------------------------

def results(root: str, s: Settings, ran: dict[str, int | None]) -> list[Finding]:
    """Test outcomes. A failed command blocks. A stage with no command warns until excepted."""
    out: list[Finding] = []
    for stage, code in ran.items():
        key = f"results.{stage}"
        if code is None:
            if not s.excepted(key) and not s.checks:
                out.append(Finding("results", stage, f"no {stage} test command in piv.toml [test]", blocking=False))
        elif code != 0:
            out.append(Finding("results", stage, f"{stage} tests failed (exit {code})"))
    junit = os.path.join(root, OUT)
    if os.path.isdir(junit):
        for name in sorted(os.listdir(junit)):
            if not name.endswith(".xml"):
                continue
            try:
                tree = ET.parse(os.path.join(junit, name))
            except ET.ParseError:
                out.append(Finding("results", "junit", f"{OUT}/{name} is not valid JUnit XML", blocking=False))
                continue
            suites = [tree.getroot()] if tree.getroot().tag == "testsuite" else tree.getroot().findall("testsuite")
            total = sum(int(x.get("tests", 0) or 0) for x in suites)
            if total == 0:
                out.append(Finding("results", "zero", f"{OUT}/{name} holds zero tests", blocking=False))
    return out
