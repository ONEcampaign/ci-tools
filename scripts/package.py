#!/usr/bin/env python3
"""Build dist/Prose.zip from vale/Prose and print its SHA-256 digest.

The archive is byte-for-byte reproducible: entries are sorted, every timestamp is
1980-01-01 and every mode is 0644, and entries are stored uncompressed so zlib versions cannot differ, so the same tree always gives the same digest. A
repository pins the package with that digest in its .vale.ini:

    Packages = https://github.com/ONEcampaign/ci-tools/releases/download/<tag>/Prose.zip#sha256:<digest>

The grammars directory that `vale sync` writes into a StylesPath is left out.

Usage, from the repository root:
    python3 scripts/package.py [--out dist/Prose.zip]
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "vale" / "Prose"
SKIP_PARTS = {"grammars", ".DS_Store", "__pycache__"}
EPOCH = (1980, 1, 1, 0, 0, 0)


def build(out: Path) -> str:
    """Write the archive and return its SHA-256 digest."""
    files = sorted(
        path
        for path in PACKAGE.rglob("*")
        if path.is_file() and not SKIP_PARTS.intersection(path.relative_to(PACKAGE).parts)
    )
    if not files:
        raise SystemExit(f"no files under {PACKAGE}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as archive:
        for path in files:
            name = str(Path("Prose") / path.relative_to(PACKAGE))
            info = zipfile.ZipInfo(name, date_time=EPOCH)
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_STORED
            archive.writestr(info, path.read_bytes())
    print(f"{len(files)} files in {out}", file=sys.stderr)
    return hashlib.sha256(out.read_bytes()).hexdigest()


def main() -> int:
    """Build the archive and print the digest on stdout."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "Prose.zip")
    args = parser.parse_args()
    print(build(args.out.resolve()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
