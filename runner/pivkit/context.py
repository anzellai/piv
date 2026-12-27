"""Everything a check may read. Built once per run."""

import json
import os
from dataclasses import dataclass, field

from . import config as config_mod
from . import globs
from .gitio import Repo


MANAGED_METHOD = ".piv/PIV.md"


@dataclass
class PullRequest:
    number: int | None = None
    title: str = ""
    body: str = ""
    author: str | None = None


@dataclass
class Comment:
    author: str
    association: str
    body: str
    edited: bool = False


@dataclass
class Context:
    repo: Repo
    base: str  # the fork point. Diffs, commits and added lines start here.
    head: str
    cfg: config_mod.Config
    kit_dir: str
    kit_sha: str
    kit_repository: str
    pr: PullRequest = field(default_factory=PullRequest)
    comments: list = field(default_factory=list)
    release_shas: dict = field(default_factory=dict)  # sha -> tag, for sync pull requests
    kit_self: bool = False  # the repository under review is the kit itself
    tier: object = None
    cache: dict = field(default_factory=dict)
    tip: str = ""  # the base branch tip. Settings and the current pin are read here.

    def __post_init__(self):
        self.tip = self.tip or self.base

    def changes(self):
        if "changes" not in self.cache:
            self.cache["changes"] = self.repo.changes(self.base, self.head)
        return self.cache["changes"]

    def changed_paths(self) -> list[str]:
        paths = []
        for ch in self.changes():
            paths.append(ch.path)
            if ch.old_path:
                paths.append(ch.old_path)
        return sorted(set(paths))

    def added_lines(self):
        if "added" not in self.cache:
            self.cache["added"] = self.repo.added_lines(self.base, self.head)
        return self.cache["added"]

    def commits(self):
        if "commits" not in self.cache:
            self.cache["commits"] = self.repo.commits(self.base, self.head)
        return self.cache["commits"]

    def head_tree(self) -> str:
        return self.repo.tree(self.head)

    def skip_suppression_scan(self, path: str) -> bool:
        """`scan-suppression` skips excluded paths and the managed copy of the method.

        `.piv/PIV.md` names scanner suppressions to explain the rule. The copy is skipped only
        while it equals the kit's own file, which `managed-files` also checks.
        """
        if globs.match_any(path, self.cfg.text_exclude):
            return True
        # In the kit itself the method is the root `PIV.md`, so no copy is skipped there.
        return (not self.kit_self and path == MANAGED_METHOD
                and self.repo.show(self.head, path) == self.kit_file("PIV.md"))

    def kit_file(self, rel: str) -> bytes:
        with open(os.path.join(self.kit_dir, rel), "rb") as fh:
            return fh.read()


def load_pr(event_path: str | None) -> PullRequest:
    if not event_path:
        return PullRequest()
    with open(event_path, encoding="utf-8") as fh:
        event = json.load(fh)
    pr = event.get("pull_request") or {}
    return PullRequest(
        number=pr.get("number"),
        title=pr.get("title") or "",
        body=pr.get("body") or "",
        author=(pr.get("user") or {}).get("login"),
    )


def load_comments(path: str | None) -> list[Comment]:
    if not path:
        return []
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    # `gh api --paginate --slurp` gives a list of pages. A plain list is one page.
    if data and isinstance(data[0], list):
        data = [c for page in data for c in page]
    return [
        Comment(
            author=(c.get("user") or {}).get("login") or "",
            association=c.get("author_association") or "NONE",
            body=c.get("body") or "",
            edited=bool(c.get("updated_at")) and c.get("updated_at") != c.get("created_at"),
        )
        for c in data
    ]
