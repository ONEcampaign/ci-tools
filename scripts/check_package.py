#!/usr/bin/env python3
"""Build dist/Prose.zip and check that a repository can install and use it.

The check makes a scratch repository whose .vale.ini pins the archive by digest, runs
`vale sync`, and lints one sample per style; each sample must raise the rule it was
written for, which shows that the archive's folder layout and vocabularies load. It
lints fixtures/views/copy.tsx through each TSX View and compares the lines that raise
DFO.EmDash with the lines that hold copy. It then pins a wrong digest and expects
`vale sync` to refuse the archive.

Usage, from the repository root, with `vale` 3.29.0 or later on PATH:
    python3 scripts/check_package.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from package import build  # noqa: E402

SAMPLES = {
    "core.md": ("Core.Marketing", "# Samples\n\nThe tool is powerful.\n"),
    "dfo.md": ("DFO.Holds", "# Samples\n\nThe table holds three rows.\n"),
    "one.md": ("ONE.Policymaker", "# Samples\n\nA policy maker spoke.\n"),
    "code.py": ("Core.Marketing", '"""Return a robust guess."""\n'),
}

# Lines of fixtures/views/copy.tsx with an em dash in copy, per View. Line 3 is a
# class name and line 7 a thrown error, so neither View reads them.
VIEW_LINES = {
    "TSXCopy": {2, 4, 5, 9, 10, 11, 12},
    "TSXCopyAndComments": {1, 2, 4, 5, 9, 10, 11, 12},
}


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run a command and return its result without raising."""
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)


def main() -> int:
    """Build, install and lint; return 1 on the first problem."""
    vale = shutil.which("vale")
    if vale is None:
        print("vale is not on PATH.")
        return 2
    archive = ROOT / "dist" / "Prose.zip"
    digest = build(archive)
    with tempfile.TemporaryDirectory() as scratch:
        repo = Path(scratch)
        ini = repo / ".vale.ini"
        template = (
            "StylesPath = .vale/styles\n"
            "MinAlertLevel = suggestion\n"
            "Packages = {archive}#sha256:{digest}\n"
            "Vocab = ProseDFO, ProseONE\nGrammars = python, tsx\n\n"
            "[formats]\npy = md\n\n"
            "[core.md]\nBasedOnStyles = Core\n\n"
            "[dfo.md]\nBasedOnStyles = DFO\n\n"
            "[one.md]\nBasedOnStyles = ONE\n\n"
            "[code.py]\nBasedOnStyles = Core\n\n"
            "[TSXCopy.tsx]\nBasedOnStyles = DFO\nView = TSXCopy\n\n"
            "[TSXCopyAndComments.tsx]\nBasedOnStyles = DFO\nView = TSXCopyAndComments\n"
        )
        ini.write_text(template.format(archive=archive, digest=digest), encoding="utf-8")
        for name, (_, text) in SAMPLES.items():
            (repo / name).write_text(text, encoding="utf-8")
        tsx = (ROOT / "fixtures" / "views" / "copy.tsx").read_text(encoding="utf-8")
        for view in VIEW_LINES:
            (repo / f"{view}.tsx").write_text(tsx, encoding="utf-8")

        synced = run([vale, "sync", "--plain-progress"], repo)
        if synced.returncode != 0:
            print(f"vale sync failed:\n{synced.stdout}{synced.stderr}")
            return 1
        views = [f"{view}.tsx" for view in VIEW_LINES]
        linted = run([vale, "--output=JSON", *SAMPLES, *views], repo)
        try:
            alerts = json.loads(linted.stdout)
        except json.JSONDecodeError:
            print(f"vale did not return JSON:\n{linted.stdout}{linted.stderr}")
            return 1
        problems = [
            f"{name} raised no {check}"
            for name, (check, _) in SAMPLES.items()
            if check not in {a["Check"] for a in alerts.get(name, [])}
        ]
        for view, wanted in VIEW_LINES.items():
            found = {
                a["Line"]
                for a in alerts.get(f"{view}.tsx", [])
                if a["Check"] == "DFO.EmDash"
            }
            if found != wanted:
                problems.append(
                    f"View {view} read em dashes on lines {sorted(found)}, "
                    f"expected {sorted(wanted)}"
                )

        ini.write_text(
            template.format(archive=archive, digest="0" * 64), encoding="utf-8"
        )
        shutil.rmtree(repo / ".vale", ignore_errors=True)
        refused = run([vale, "sync"], repo)
        if refused.returncode == 0 or "digest" not in refused.stdout + refused.stderr:
            problems.append("vale sync installed an archive pinned to a wrong digest")

    for problem in problems:
        print(problem)
    print(f"Prose.zip sha256:{digest}; checked {len(SAMPLES)} samples and {len(VIEW_LINES)} Views.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
