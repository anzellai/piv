"""Build piv.pyz from src/piv. The output is byte-for-byte reproducible.

Usage: python3 -I build.py [output path]
"""

import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src", "piv")
STAMP = (2020, 1, 1, 0, 0, 0)
MAIN = b"import runpy\nrunpy.run_module('piv', run_name='__main__', alter_sys=True)\n"


def build(out: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    files = []
    for dirpath, dirs, names in os.walk(SRC):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for n in sorted(names):
            if n.endswith((".pyc", ".pyo")):
                continue
            full = os.path.join(dirpath, n)
            files.append((os.path.relpath(full, os.path.dirname(SRC)).replace(os.sep, "/"), full))
    tmp = out + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED) as z:
            info = zipfile.ZipInfo("__main__.py", STAMP)
            info.external_attr = 0o644 << 16
            z.writestr(info, MAIN, zipfile.ZIP_DEFLATED)
            for arc, full in files:
                info = zipfile.ZipInfo(arc, STAMP)
                info.external_attr = 0o644 << 16
                with open(full, "rb") as src:
                    z.writestr(info, src.read(), zipfile.ZIP_DEFLATED)
    os.chmod(tmp, 0o755)
    os.replace(tmp, out)
    return out


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "dist", "piv.pyz")))
