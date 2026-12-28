"""PIV: plan, implement, validate. One checker for every repository."""

VERSION = "1.2.0"
# The contract is what a repository holds: the PIV block, CLAUDE.md, piv.toml and the CI shim.
CONTRACT = "1.2"
# The oldest contract this program still validates. Older ones must run `piv adopt` first.
FLOOR = "1.2"
KIT_REPO = "anzellai/piv"
CHANNEL = "v1"
DIST_BRANCH = "dist"
SIGNER_WORKFLOW = ".github/workflows/publish.yml"


def contract_key(value: str) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in value.split("."))
    except ValueError:
        return (0,)
