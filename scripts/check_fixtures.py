#!/usr/bin/env python3
"""Check every Vale rule in the Prose package against its passing and failing samples.

Each rule `vale/Prose/styles/<Style>/<Rule>.yml` has a folder `fixtures/<Style>/<Rule>/`
with one or more `pass.*` files, one `fail.*` file and `expected.txt`. The samples may
be any format Vale reads, such as `fail.md` or `pass.py`; a rule that runs on code
comments has a `pass.py` or `pass.tsx` so that a false positive in code fails the check. `fail.*` has one line per token or
pattern of the rule, and `expected.txt` lists the strings Vale should match there, one
per line. The check fails when a file is missing, when a sample folder names no rule,
when the set of strings the rule matches in `fail.*` differs from `expected.txt` (so a
token dropped from a rule fails it), or when any `pass.*` raises an alert from its rule.
Other rules may fire on either sample. Matches compare case-insensitively.

Every rule runs at `suggestion` level or above, whatever level its file sets, so a
rule shipped as a suggestion is tested as strictly as an error.

Usage, from the repository root, with `vale` on PATH:
    python3 scripts/check_fixtures.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "vale" / "Prose" / "styles"
FIXTURES = ROOT / "fixtures"
NOT_STYLES = {"config"}


def config_text(styles: list[str]) -> str:
    """Return a .vale.ini that runs each style on its own samples only."""
    lines = [
        f"StylesPath = {STYLES}",
        "MinAlertLevel = suggestion",
        "Vocab = ProseDFO, ProseONE",
        "",
        "[formats]",
        "py = md",
        "ts = md",
        "tsx = md",
        "",
    ]
    for style in styles:
        lines += [f"[fixtures/{style}/**/*]", f"BasedOnStyles = {style}", ""]
    return "\n".join(lines)


def samples_of(folder: Path, stem: str, problems: list[str], label: str) -> list[Path]:
    """Return the `<stem>.*` files in a fixture folder, recording a wrong count."""
    found = sorted(folder.glob(f"{stem}.*"))
    if found and (stem == "pass" or len(found) == 1):
        return found
    wanted = "at least one" if stem == "pass" else "exactly one"
    problems.append(
        f"{label} needs {wanted} {stem}.* in {folder.relative_to(ROOT)}, found {len(found)}"
    )
    return []


def main() -> int:
    """Run Vale on every sample and compare its alerts with the expected ones."""
    vale = shutil.which("vale")
    if vale is None:
        print("vale is not on PATH; install the version the README names.")
        return 2

    styles = sorted(
        path.name
        for path in STYLES.iterdir()
        if path.is_dir() and path.name not in NOT_STYLES
    )
    rules = sorted(
        (style, path.stem)
        for style in styles
        for path in (STYLES / style).glob("*.yml")
    )
    problems: list[str] = []
    known = {f"{style}/{rule}" for style, rule in rules}
    for style_dir in sorted(p for p in FIXTURES.iterdir() if p.is_dir()):
        for folder in sorted(p for p in style_dir.iterdir() if p.is_dir()):
            key = f"{style_dir.name}/{folder.name}"
            if key not in known:
                problems.append(f"fixtures/{key}/ names no rule in vale/Prose/styles")

    samples: list[tuple[str, Path, bool]] = []
    expected: dict[str, set[str]] = {}
    for style, rule in rules:
        check = f"{style}.{rule}"
        folder = FIXTURES / style / rule
        if not folder.is_dir():
            problems.append(f"{check} has no fixture folder fixtures/{style}/{rule}/")
            continue
        for stem, should_fire in (("pass", False), ("fail", True)):
            for found in samples_of(folder, stem, problems, check):
                samples.append((check, found, should_fire))
        listing = folder / "expected.txt"
        if listing.is_file():
            expected[check] = {
                line.casefold()
                for line in listing.read_text(encoding="utf-8").splitlines()
                if line
            }
        else:
            problems.append(f"{check} has no {listing.relative_to(ROOT)}")

    with tempfile.NamedTemporaryFile(
        "w", suffix=".ini", encoding="utf-8", delete=False
    ) as handle:
        handle.write(config_text(styles))
        config = handle.name

    # Vale exits 1 when a sample raises an error-level alert, which the failing
    # samples do by design, so its exit code says nothing here; a failed run shows
    # as output that is not JSON.
    result = subprocess.run(
        [
            vale,
            f"--config={config}",
            "--output=JSON",
            *(str(s.relative_to(ROOT)) for _, s, _ in samples),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    Path(config).unlink()
    try:
        alerts = json.loads(result.stdout)
    except json.JSONDecodeError:
        print(f"vale did not return JSON:\n{result.stdout}{result.stderr}")
        return 2

    for check, path_obj, should_fire in samples:
        path = str(path_obj.relative_to(ROOT))
        matched = {
            a["Match"].casefold() for a in alerts.get(path, []) if a["Check"] == check
        }
        if not should_fire:
            if matched:
                problems.append(
                    f"{path} should raise no alert from {check}, raised {sorted(matched)}"
                )
        elif check in expected and matched != expected[check]:
            missing = sorted(expected[check] - matched)
            extra = sorted(matched - expected[check])
            problems.append(
                f"{path} matches differ from expected.txt for {check}: "
                f"missing {missing}, unexpected {extra}"
            )

    for problem in problems:
        print(problem)
    print(f"Checked {len(samples)} samples for {len(rules)} rules in {len(styles)} styles.")
    if not rules:
        print("No rules found in vale/Prose/styles.")
        return 1
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
