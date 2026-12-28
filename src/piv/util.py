"""Small helpers: processes, git, findings and the report."""

import dataclasses
import os
import subprocess
import sys


class PivError(Exception):
    """A setup problem. It fails the run with a clear message."""


@dataclasses.dataclass
class Finding:
    stage: str
    rule: str
    message: str
    path: str | None = None
    line: int | None = None
    blocking: bool = True

    @property
    def key(self) -> str:
        return f"{self.stage}.{self.rule}"


def run(cmd, cwd=None, check=True, env=None, input=None, text=True):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=text, env=env, input=input)
    if check and proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "")
        if not text:
            err = err.decode("utf-8", "replace")
        raise PivError(f"{cmd[0]} failed ({proc.returncode}): {err.strip()[-600:]}")
    return proc


# Git reads the repository as data. Its own config must not run hooks, filters or pagers.
GIT_SAFE = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "diff.external=",
            "-c", "core.pager=cat", "-c", "protocol.file.allow=user"]


class Git:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)

    def __call__(self, *args, check=True, text=True, input=None):
        return run(["git", *GIT_SAFE, "-C", self.path, *args], check=check, text=text, input=input)

    def out(self, *args) -> str:
        return self("--no-pager", *args).stdout.strip()

    def ok(self, *args) -> bool:
        return self(*args, check=False).returncode == 0

    def rev(self, ref: str) -> str | None:
        p = self("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
        return p.stdout.strip() if p.returncode == 0 else None

    def tree(self, ref: str) -> str:
        return self.out("rev-parse", f"{ref}^{{tree}}")

    def show(self, ref: str, path: str) -> bytes | None:
        p = self("cat-file", "blob", f"{ref}:{path}", check=False, text=False)
        return p.stdout if p.returncode == 0 else None

    def changed(self, base: str, head: str) -> list[tuple[str, str]]:
        """(status, path) for base...head, without rename detection, so renames count as adds."""
        out = self.out("diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--name-status",
                       "-z", f"{base}...{head}")
        parts = [p for p in out.split("\0") if p]
        return [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2)]

    def numstat(self, base: str, head: str) -> int:
        out = self.out("diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--numstat",
                       f"{base}...{head}")
        total = 0
        for line in out.splitlines():
            a, d, *_ = line.split("\t")
            total += (int(a) if a.isdigit() else 0) + (int(d) if d.isdigit() else 0)
        return total

    def commits(self, base: str, head: str) -> list[dict]:
        """Commits in base..head, oldest first, with subject, body, author and parents."""
        sep = "\x1e"
        fmt = "%H%x1f%P%x1f%an%x1f%ae%x1f%T%x1f%B" + sep
        out = self("log", "--reverse", f"--format={fmt}", f"{base}..{head}").stdout
        result = []
        for raw in out.split(sep):
            raw = raw.strip("\n")
            if not raw:
                continue
            sha, parents, name, mail, tree, body = raw.split("\x1f", 5)
            result.append({"sha": sha, "parents": parents.split(), "author": name, "mail": mail,
                           "tree": tree, "message": body, "subject": body.split("\n", 1)[0]})
        return result

    def ls(self, ref: str) -> list[str]:
        out = self("ls-tree", "-r", "-z", "--name-only", ref).stdout
        return [p for p in out.split("\0") if p]


def in_ci() -> bool:
    return bool(os.environ.get("GITHUB_ACTIONS") or os.environ.get("GITLAB_CI"))


def report(findings: list[Finding], out=sys.stdout) -> None:
    github = bool(os.environ.get("GITHUB_ACTIONS"))
    for f in findings:
        where = f"{f.path}:{f.line}: " if f.path and f.line else (f"{f.path}: " if f.path else "")
        level = "error" if f.blocking else "warning"
        if github:
            props = [f"title=piv {f.key}"]
            if f.path:
                props.insert(0, f"file={f.path}")
                if f.line:
                    props.insert(1, f"line={f.line}")
            msg = f.message.replace("%", "%25").replace("\n", "%0A")
            print(f"::{level} {','.join(props)}::{msg}", file=out)
        else:
            print(f"{level.upper():7} [{f.key}] {where}{f.message}", file=out)
    blocking = sum(1 for f in findings if f.blocking)
    print(f"piv: {blocking} blocking, {len(findings) - blocking} warning(s)", file=out)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("### piv/validate\n\n")
            if not findings:
                fh.write("All checks pass.\n")
            for f in findings:
                mark = "error" if f.blocking else "warning"
                where = f" `{f.path}`" if f.path else ""
                fh.write(f"- **{mark}** `{f.key}`{where}: {f.message}\n")
