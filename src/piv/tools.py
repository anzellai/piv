"""Scanners: pinned by version and SHA-256, fetched on first use, cached by digest."""

import hashlib
import http.client
import io
import os
import platform
import shutil
import stat
import tarfile
import time
import urllib.error
import urllib.request

from .util import PivError

GH = "https://github.com"
# tool -> (version, {platform: (url path, sha256, member in archive or None)})
MANIFEST = {
    "betterleaks": ("2.0.3", {
        "linux-x64": ("betterleaks/betterleaks/releases/download/v2.0.3/betterleaks_2.0.3_linux_x64.tar.gz",
                      "08300905d9c526a19712779ba05084a734ed9fdcc633da72a8ec4a708a6ba2ac", "betterleaks"),
        "darwin-arm64": ("betterleaks/betterleaks/releases/download/v2.0.3/betterleaks_2.0.3_darwin_arm64.tar.gz",
                         "66b4ee570aeb0a8183503c89f39c5f619a526756ddc07ceaf67e7903754b7fce", "betterleaks"),
    }),
    "opengrep": ("2.2.0", {
        "linux-x64": ("opengrep/opengrep/releases/download/v2.2.0/opengrep_linux_x86",
                      "c5c4eaa125fb86348107e90faedee4fb8dfcd69b02eede3d035a7dd798e73a74", None),
        "darwin-arm64": ("opengrep/opengrep/releases/download/v2.2.0/opengrep_osx_arm64",
                         "d7883ca87e3f6370cf3c86719ac478c688bbc91a6a959b52ed513b4e55f26618", None),
    }),
    "osv-scanner": ("2.8.1", {
        "linux-x64": ("google/osv-scanner/releases/download/v2.8.1/osv-scanner_linux_amd64",
                      "57f5f728d1d2e5fe74c38e9e900d3ce707316b206360cfc3a798eb997d183b1f", None),
        "darwin-arm64": ("google/osv-scanner/releases/download/v2.8.1/osv-scanner_darwin_arm64",
                         "93c32a5854767fe0d99a5065ee082d9d9f62a20499b3dae2d0d7d21e62d84fe5", None),
    }),
    "zizmor": ("1.33.1", {
        "linux-x64": ("zizmorcore/zizmor/releases/download/v1.33.1/zizmor-x86_64-unknown-linux-gnu.tar.gz",
                      "3e6a301c7a820a2501915f5a9de8c0486da82bdec7965f068477538a98743d43", "zizmor"),
        "darwin-arm64": ("zizmorcore/zizmor/releases/download/v1.33.1/zizmor-aarch64-apple-darwin.tar.gz",
                         "68516d45723aac36e9c87c47d56e8418009fcb919c6ceb44514d85b9d0c1c011", "zizmor"),
    }),
    "actionlint": ("1.7.12", {
        "linux-x64": ("rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz",
                      "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8", "actionlint"),
        "darwin-arm64": ("rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_darwin_arm64.tar.gz",
                         "aba9ced2dee8d27fecca3dc7feb1a7f9a52caefa1eb46f3271ea66b6e0e6953f", "actionlint"),
    }),
    "hadolint": ("2.17.0", {
        "linux-x64": ("hadolint/hadolint/releases/download/v2.17.0/hadolint-linux-x86_64",
                      "f6b18723466c74b16396a3d9a7018a7822592978a7246ddb6f4e2de1357706b3", None),
        "darwin-arm64": ("hadolint/hadolint/releases/download/v2.17.0/hadolint-macos-arm64",
                         "bb33421eb8104943f62039656aeb8396a2fbc129a3f83f658217c54ca10c04f2", None),
    }),
    "syft": ("1.58.0", {
        "linux-x64": ("anchore/syft/releases/download/v1.58.0/syft_1.58.0_linux_amd64.tar.gz",
                      "8bf6b1b9f1cd0b9eaca595f8f4b45f5d2815850a5b0f78d31fac0023772d24e8", "syft"),
        "darwin-arm64": ("anchore/syft/releases/download/v1.58.0/syft_1.58.0_darwin_arm64.tar.gz",
                         "24818be31c9473ad791e80802412e0942da8a2747facb53432b0c3053a699053", "syft"),
    }),
}


def plat() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(machine, machine)
    return f"{system}-{arch}"


def cache_dir() -> str:
    base = os.environ.get("PIV_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "piv")
    os.makedirs(base, exist_ok=True)
    return base


def get(name: str) -> str:
    """The path of a verified scanner binary. Raises when the platform has no pinned build."""
    version, builds = MANIFEST[name]
    p = plat()
    if p not in builds:
        raise PivError(f"{name} {version} has no pinned build for {p}")
    url, sha, member = builds[p]
    target = os.path.join(cache_dir(), f"{name}-{sha[:16]}")
    if os.path.isfile(target):
        # Check the cached file again, so a changed cache cannot swap a scanner.
        with open(target, "rb") as fh:
            cached = fh.read()
        if not member and hashlib.sha256(cached).hexdigest() == sha:
            return target
        if member and os.path.isfile(target + ".sha256"):
            with open(target + ".sha256", encoding="utf-8") as fh:
                if fh.read().strip() == hashlib.sha256(cached).hexdigest():
                    return target
        os.remove(target)
    mirror = os.environ.get("PIV_MIRROR", GH).rstrip("/")
    # A runner's network drops now and then. Retry the download, never a checksum mismatch.
    for attempt in range(4):
        try:
            with urllib.request.urlopen(f"{mirror}/{url}", timeout=60) as resp:
                data = resp.read()
            break
        except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
            # A 4xx answer will not change on a retry.
            if attempt == 3 or (isinstance(e, urllib.error.HTTPError) and e.code < 500):
                raise PivError(f"{name} {version}: download failed: {e}") from e
            time.sleep(2 ** attempt * 3)
    got = hashlib.sha256(data).hexdigest()
    if got != sha:
        raise PivError(f"{name} {version}: SHA-256 mismatch, got {got}")
    if member:
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            entry = next((m for m in tar.getmembers() if m.isfile() and m.name.split("/")[-1] == member), None)
            if entry is None:
                raise PivError(f"{name}: {member} missing from the archive")
            data = tar.extractfile(entry).read()
    tmp = target + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.chmod(tmp, os.stat(tmp).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    os.replace(tmp, target)
    if member:
        with open(target + ".sha256", "w", encoding="utf-8") as fh:
            fh.write(hashlib.sha256(data).hexdigest())
    return target


def available(name: str) -> bool:
    return plat() in MANIFEST[name][1]


def docker() -> bool:
    return shutil.which("docker") is not None
