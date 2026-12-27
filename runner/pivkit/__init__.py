"""PIV kit runner. Python 3.11 standard library only."""

VERSION = "1.0.0"


def version_key(tag: str | None) -> tuple:
    """Sort key for a `vX.Y.Z` tag. Anything else sorts first."""
    parts = (tag or "").removeprefix("v").split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return (-1, -1, -1)
    return tuple(int(p) for p in parts)
