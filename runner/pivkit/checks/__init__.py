"""Check registry. Each check takes a Context and returns a list of Findings."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    check: str
    message: str
    path: str | None = None
    line: int | None = None


REGISTRY = {}
ORDER = []


def check(name: str):
    def wrap(fn):
        REGISTRY[name] = fn
        ORDER.append(name)
        return fn
    return wrap


def load_all():
    # Import order is run order. `tier` must run first because other checks read its result.
    from . import tier_check, commit_title, managed, pin, plan, review, secrets, suppression, mail, attribution, prose  # noqa: F401
    return REGISTRY
