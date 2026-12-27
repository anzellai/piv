"""Read-only git access. The repository under review is data, never code."""

import subprocess
from dataclasses import dataclass


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"

# The repository must not change how git shows it. `--attr-source` with the empty tree makes git
# ignore the repository's own .gitattributes, so `-diff` or a textconv driver cannot hide lines.
SAFE_GIT = (
    "-c", "core.quotepath=off", "-c", "core.attributesFile=/dev/null",
    "-c", "diff.external=", "--attr-source=" + EMPTY_TREE,
)
DIFF_FLAGS = ("--no-renames", "--text", "--no-ext-diff", "--no-textconv", "--no-color", "--ignore-submodules=none")


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class Change:
    status: str  # A, M, D, R, C, T
    path: str
    old_path: str | None = None


@dataclass(frozen=True)
class Commit:
    sha: str
    parents: tuple
    message: str
    author_email: str


class Repo:
    def __init__(self, path: str):
        self.path = path

    def _run(self, *args: str, input_bytes: bytes | None = None, check: bool = True) -> bytes:
        cmd = ["git", "-C", self.path, *SAFE_GIT, *args]
        proc = subprocess.run(cmd, input=input_bytes, capture_output=True)
        if check and proc.returncode != 0:
            raise GitError(f"git {' '.join(args[:2])} failed: {proc.stderr.decode(errors='replace').strip()}")
        return proc.stdout

    def rev(self, rev: str) -> str:
        return self._run("rev-parse", "--verify", rev + "^{commit}").decode().strip()

    def tree(self, rev: str) -> str:
        return self._run("rev-parse", "--verify", rev + "^{tree}").decode().strip()

    def show(self, rev: str, path: str) -> bytes | None:
        proc = subprocess.run(
            ["git", "-C", self.path, *SAFE_GIT, "cat-file", "blob", f"{rev}:{path}"], capture_output=True
        )
        return proc.stdout if proc.returncode == 0 else None

    def blob_id(self, rev: str, path: str) -> str | None:
        proc = subprocess.run(
            ["git", "-C", self.path, *SAFE_GIT, "rev-parse", "--verify", "-q", f"{rev}:{path}"], capture_output=True
        )
        return proc.stdout.decode().strip() if proc.returncode == 0 else None

    def files(self, rev: str) -> list[str]:
        out = self._run("ls-tree", "-r", "-z", "--name-only", rev)
        return [p for p in out.decode().split("\0") if p]

    def changes(self, base: str, head: str) -> list[Change]:
        out = self._run("diff", *DIFF_FLAGS, "--name-status", "-z", base, head)
        parts = out.decode().split("\0")
        result = []
        i = 0
        while i < len(parts) and parts[i]:
            status = parts[i][0]
            if status in ("R", "C"):
                result.append(Change(status, parts[i + 2], parts[i + 1]))
                i += 3
            else:
                result.append(Change(status, parts[i + 1]))
                i += 2
        return result

    def added_lines(self, base: str, head: str) -> dict[str, list[tuple[int, str]]]:
        out = self._run("diff", *DIFF_FLAGS, "-U0", base, head)
        result: dict[str, list[tuple[int, str]]] = {}
        path = None
        line_no = 0
        for raw in out.decode(errors="replace").split("\n"):
            if raw.startswith("+++ "):
                target = raw[4:]
                path = target[2:] if target.startswith("b/") else None
                if path is not None:
                    result.setdefault(path, [])
            elif raw.startswith("@@"):
                plus = raw.split(" ")[2]
                start = plus[1:].split(",")[0]
                line_no = int(start)
            elif raw.startswith("+") and path is not None:
                result[path].append((line_no, raw[1:]))
                line_no += 1
        return result

    def commits(self, base: str, head: str) -> list[Commit]:
        fmt = "%H%x1f%P%x1f%ae%x1f%B%x1e"
        out = self._run("log", "--reverse", f"--format={fmt}", f"{base}..{head}")
        result = []
        for rec in out.decode(errors="replace").split("\x1e"):
            rec = rec.lstrip("\n")
            if not rec:
                continue
            sha, parents, email, message = rec.split("\x1f", 3)
            result.append(Commit(sha, tuple(parents.split()), message.rstrip("\n"), email))
        return result

    def blob(self, blob_id: str) -> bytes | None:
        proc = subprocess.run(["git", "-C", self.path, *SAFE_GIT, "cat-file", "blob", blob_id], capture_output=True)
        return proc.stdout if proc.returncode == 0 else None

    def merge_base(self, a: str, b: str) -> str:
        """The fork point of a pull request. Diffs start here, so a branch that is behind its
        base does not show the base's newer changes in reverse."""
        return self._run("merge-base", a, b).decode().strip()

    def is_ancestor(self, a: str, b: str) -> bool:
        proc = subprocess.run(["git", "-C", self.path, *SAFE_GIT, "merge-base", "--is-ancestor", a, b], capture_output=True)
        return proc.returncode == 0

    def patch_id(self, a: str, b: str) -> str | None:
        diff = self._run("diff", *DIFF_FLAGS, "--full-index", "--binary", a, b)
        if not diff:
            return None
        out = self._run("patch-id", "--verbatim", input_bytes=diff)
        return out.decode().split()[0] if out.strip() else None

    def blobs_in_range(self, base: str, head: str, path: str) -> set[str]:
        """Blob ids that `path` had at base or at any commit in base..head."""
        blobs = set()
        b = self.blob_id(base, path)
        if b:
            blobs.add(b)
        out = self._run("rev-list", f"{base}..{head}")
        for sha in out.decode().split():
            b = self.blob_id(sha, path)
            if b:
                blobs.add(b)
        return blobs
