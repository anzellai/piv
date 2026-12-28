"""Everything `piv adopt` writes. `conform` compares a repository with these renders."""

import importlib.resources
import json

from . import CHANNEL, DIST_BRANCH, KIT_REPO, SIGNER_WORKFLOW
from .config import Settings

BLOCK_BEGIN = "<!-- piv:begin"
BLOCK_END = "<!-- piv:end -->"
CLAUDE = "@AGENTS.md\n"
CLAUDE_IMPORT = "@AGENTS.md"
GITHUB_SHIM = ".github/workflows/piv.yml"
GITLAB_SHIM = ".gitlab/piv.yml"
GITLAB_INCLUDE = "- local: .gitlab/piv.yml"

# Each supported contract keeps its own block template and pins. A repository is compared with
# the render of the contract it declares, so a new contract never turns an older one red. A new
# pin or block text means a new contract version, with the old entry kept until the floor moves.
CONTRACTS = {
    "1.2": {
        "block": "agents-block-1.2.md",
        "checkout": "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
        "upload": "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2",
        "gitlab_image": "python:3.12-bookworm@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3",
        "cosign": ("3.1.7", "51c91de4d1a42872db0067b48518175e8cb08f6c1d53c21bdc8cb1c552f53afe"),
        "retry": False,
    },
    # 1.3: every download in the shim retries, because a runner's network drops now and then.
    "1.3": {
        "block": "agents-block-1.3.md",
        "checkout": "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
        "upload": "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2",
        "gitlab_image": "python:3.12-bookworm@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3",
        "cosign": ("3.1.7", "51c91de4d1a42872db0067b48518175e8cb08f6c1d53c21bdc8cb1c552f53afe"),
        "retry": True,
    },
}

# The download command up to and including its output flag. 1.2 keeps its exact text.
RETRY_CURL = "curl -fsSL --retry 5 --retry-all-errors --retry-delay 3 --connect-timeout 20 -o"
PLAIN_CURL = "curl -fsSLo"


def _rev(indent: str, retry: bool) -> list[str]:
    cmd = f'git ls-remote https://github.com/{KIT_REPO} refs/heads/{DIST_BRANCH} | cut -f1'
    if not retry:
        return [f'{indent}rev="$({cmd})"']
    return [
        f'{indent}rev=""',
        f'{indent}for i in 1 2 3 4 5; do',
        f'{indent}  rev="$({cmd})" && [ -n "$rev" ] && break',
        f'{indent}  [ "$i" = 5 ] || sleep 5',
        f'{indent}done',
        f'{indent}[ -n "$rev" ]',
    ]


def pins(s: Settings) -> dict:
    if s.contract not in CONTRACTS:
        raise KeyError(s.contract)
    return CONTRACTS[s.contract]
CRON = "17 5 * * 1"

# Layout files `piv adopt` creates when missing. Their text is the repository's after that.
LAYOUT = {
    "docs/plans/README.md": "layout-plans.md",
    "docs/decisions/README.md": "layout-decisions.md",
    "CHANGELOG.md": "layout-changelog.md",
    "SECURITY.md": "layout-security.md",
}


def template(name: str) -> str:
    return importlib.resources.files("piv").joinpath("templates", name).read_text("utf-8")


def block(s: Settings) -> str:
    text = template(pins(s)["block"])
    ci = ("the CI checks " + ", ".join(f"`{c}`" for c in s.checks)) if s.checks else ""
    values = {
        "CONTRACT": s.contract,
        "TEST_LOGIC": f"`{s.test_logic}`" if s.test_logic else (ci or "the command in `piv.toml` `[test] logic`"),
        "TEST_BEHAVIOUR": f"`{s.test_behaviour}`" if s.test_behaviour else (ci or "the command in `piv.toml` `[test] behaviour`"),
        "BEHAVIOUR_DIR": s.behaviour_dir + "/",
        "TITLE_MAX": str(s.title_max),
    }
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def split_block(text: str) -> tuple[str, str | None, str]:
    """(before, block or None, after). The block includes both markers."""
    start = text.find(BLOCK_BEGIN)
    if start < 0:
        return text, None, ""
    stop = text.find(BLOCK_END, start)
    if stop < 0:
        return text, None, ""
    stop += len(BLOCK_END)
    if stop < len(text) and text[stop] == "\n":
        stop += 1
    return text[:start], text[start:stop], text[stop:]


def agents(current: str | None, s: Settings) -> str:
    new = block(s)
    if not current:
        return "# Agents\n\n" + new
    before, old, after = split_block(current)
    if old is None:
        return current.rstrip("\n") + "\n\n" + new
    return before + new + after


def claude_ok(text: str | None) -> bool:
    return text is not None and any(line.strip() == CLAUDE_IMPORT for line in text.splitlines())


def claude(current: str | None) -> str:
    if not current or not current.strip():
        return CLAUDE
    if claude_ok(current):
        return current
    return CLAUDE + "\n" + current


def _y(v: str) -> str:
    # JSON strings are valid YAML scalars, so values cannot break the document.
    return json.dumps(v)


def _ys(v: str) -> str:
    # A single-quoted string for a GitHub expression. Branch names hold no quote.
    return "'" + v.replace("'", "''") + "'"


def _fetch_github(retry: bool = False) -> list[str]:
    curl = RETRY_CURL if retry else PLAIN_CURL
    out = [
        "      - name: Fetch and verify piv",
        "        env:",
        "          GH_TOKEN: ${{ github.token }}",
        "        run: |",
        "          set -eu",
        *_rev("          ", retry),
        f'          url="https://raw.githubusercontent.com/{KIT_REPO}/$rev/{CHANNEL}"',
        f'          {curl} "$RUNNER_TEMP/piv.pyz" "$url/piv.pyz"',
        f'          {curl} "$RUNNER_TEMP/piv.sigstore.json" "$url/piv.pyz.sigstore.json"',
    ]
    verify = [
        'gh attestation verify "$RUNNER_TEMP/piv.pyz" --bundle "$RUNNER_TEMP/piv.sigstore.json" \\',
        f"  --repo {KIT_REPO} --signer-workflow {KIT_REPO}/{SIGNER_WORKFLOW} \\",
        "  --source-ref refs/heads/main",
    ]
    if not retry:
        return out + ["          " + verify[0], "            " + verify[1].lstrip(), "            " + verify[2].lstrip()]
    # The check itself fetches signing roots over the network. A tampered file fails every try.
    return out + [
        "          for i in 1 2 3; do",
        "            if " + verify[0],
        "              " + verify[1].lstrip(),
        "              " + verify[2].lstrip() + "; then break; fi",
        '            [ "$i" = 3 ] && exit 1',
        "            sleep 5",
        "          done",
    ]


def _build_self() -> list[str]:
    return [
        "      - name: Build piv from this commit",
        "        run: python3 -I build.py \"$RUNNER_TEMP/piv.pyz\"",
    ]


def github(s: Settings) -> str:
    pin = pins(s)
    CHECKOUT, UPLOAD = pin["checkout"], pin["upload"]
    fetch = _build_self() if s.kit_self else _fetch_github(pins(s).get("retry", False))
    out = [
        "# PIV. Rendered by `piv adopt` from piv.toml. Do not edit: `piv validate` checks it.",
        "# The required check is `piv/validate`. Settings live in piv.toml.",
        "name: piv",
        "on:",
        "  pull_request:",
        "  push:",
        f"    branches: [{_y(s.branch)}]",
        "  schedule:",
        f'    - cron: "{CRON}"',
        "  workflow_dispatch:",
        "permissions: {}",
        "jobs:",
        "  validate:",
        "    name: piv/validate",
        "    runs-on: ubuntu-latest",
        f"    timeout-minutes: {s.timeout}",
        "    permissions:",
        "      contents: read",
    ]
    if s.env:
        out.append("    env:")
        out += [f"      {k}: {_y(v)}" for k, v in sorted(s.env.items())]
    if s.services:
        out.append("    services:")
        for svc in s.services:
            out += [f"      {svc.name}:", f"        image: {_y(svc.image)}"]
            if svc.env:
                out.append("        env:")
                out += [f"          {k}: {_y(v)}" for k, v in sorted(svc.env.items())]
            if svc.ports:
                out.append("        ports:")
                out += [f'          - "{p}:{p}"' for p in svc.ports]
    out += [
        "    steps:",
        f"      - uses: {CHECKOUT}",
        "        with:",
        "          fetch-depth: 0",
        "          persist-credentials: false",
        "          ref: ${{ github.event.pull_request.head.sha || github.sha }}",
        *fetch,
        "      - name: Run tests and validate",
        '        run: python3 -I "$RUNNER_TEMP/piv.pyz" run',
        f"      - uses: {UPLOAD}",
        "        if: always()",
        "        with:",
        "          name: piv-out",
        "          path: piv-out",
        "          if-no-files-found: ignore",
    ]
    if not s.kit_self:
        out += [
            "  # Weekly, or on a manual run of the default branch: open an upgrade pull request when",
            "  # the repository's PIV files drift.",
            "  upgrade:",
            f"    if: github.event_name == 'schedule' || (github.event_name == 'workflow_dispatch' && github.ref == {_ys('refs/heads/' + s.branch)})",
            "    concurrency:",
            "      group: piv-upgrade",
            "      cancel-in-progress: false",
            "    runs-on: ubuntu-latest",
            "    timeout-minutes: 10",
            "    permissions:",
            "      contents: write",
            "      pull-requests: write",
            "      actions: write",
            "    steps:",
            f"      - uses: {CHECKOUT}",
            "        with:",
            "          fetch-depth: 0",
            "          persist-credentials: true # zizmor: ignore[artipacked] it pushes the upgrade branch",
            *fetch,
            "      - name: Open the upgrade pull request",
            "        env:",
            "          GH_TOKEN: ${{ github.token }}",
            '        run: python3 -I "$RUNNER_TEMP/piv.pyz" upgrade-pr',
        ]
    return "\n".join(out) + "\n"


def _cosign_verify(retry: bool) -> list[str]:
    cmd = [
        '"$tmp/cosign" verify-blob-attestation --bundle "$tmp/piv.sigstore.json" --new-bundle-format \\',
        "  --type https://slsa.dev/provenance/v1 \\",
        "  --certificate-oidc-issuer https://token.actions.githubusercontent.com \\",
        f"  --certificate-identity https://github.com/{KIT_REPO}/{SIGNER_WORKFLOW}@refs/heads/main \\",
        '  "$tmp/piv.pyz"',
    ]
    if not retry:
        return ["      " + cmd[0]] + ["      " + c for c in cmd[1:]]
    # The check fetches signing roots over the network. A tampered file fails every try.
    return (["      for i in 1 2 3; do", "        if " + cmd[0]]
            + ["          " + c.lstrip() for c in cmd[1:-1]]
            + ["          " + cmd[-1].lstrip() + "; then break; fi",
               '        [ "$i" = 3 ] && exit 1', "        sleep 5", "      done"])


def gitlab(s: Settings) -> str:
    pin = pins(s)
    ver, sha = pin["cosign"]
    GITLAB_IMAGE = pin["gitlab_image"]
    retry = pin.get("retry", False)
    curl = RETRY_CURL if retry else PLAIN_CURL
    out = [
        "# PIV. Rendered by `piv adopt` from piv.toml. Do not edit: `piv validate` checks it.",
        "# Include it from .gitlab-ci.yml. Settings live in piv.toml.",
        "piv/validate:",
        f"  image: {_y(GITLAB_IMAGE)}",
        f"  timeout: {s.timeout}m",
        "  variables:",
        '    GIT_DEPTH: "0"',
    ]
    out += [f"    {k}: {_y(v)}" for k, v in sorted(s.env.items())]
    if s.services:
        out.append("  services:")
        for svc in s.services:
            out += [f"    - name: {_y(svc.image)}", f"      alias: {svc.name}"]
            if svc.env:
                out.append("      variables:")
                out += [f"        {k}: {_y(v)}" for k, v in sorted(svc.env.items())]
    out += [
        "  rules:",
        '    - if: $CI_PIPELINE_SOURCE == "merge_request_event"',
        "    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH",
        '    - if: $CI_PIPELINE_SOURCE == "schedule"',
        "  script:",
        "    - |",
        "      set -eu",
        '      tmp="$(mktemp -d)"',
        f'      {curl} "$tmp/cosign" "https://github.com/sigstore/cosign/releases/download/v{ver}/cosign-linux-amd64"',
        f'      echo "{sha}  $tmp/cosign" | sha256sum -c -',
        '      chmod +x "$tmp/cosign"',
        *_rev("      ", retry),
        f'      url="https://raw.githubusercontent.com/{KIT_REPO}/$rev/{CHANNEL}"',
        f'      {curl} "$tmp/piv.pyz" "$url/piv.pyz"',
        f'      {curl} "$tmp/piv.sigstore.json" "$url/piv.pyz.sigstore.json"',
        *_cosign_verify(retry),
        '      python3 -I "$tmp/piv.pyz" run',
        "  artifacts:",
        "    when: always",
        "    paths: [piv-out/]",
        "    reports:",
        "      junit: piv-out/*.xml",
    ]
    return "\n".join(out) + "\n"


def shim(s: Settings) -> tuple[str, str]:
    if s.host == "gitlab":
        return GITLAB_SHIM, gitlab(s)
    return GITHUB_SHIM, github(s)
