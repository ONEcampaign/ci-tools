#!/usr/bin/env python3
"""Check hook/prose_vale.py against a scratch repository that installs the package.

The scratch repository pins dist/Prose.zip by digest, commits a page with a
Core.Marketing error, and then adds lines. The check expects:

- `check` to sync the package, ignore the committed error, report an added warning
  and pass, then fail once an added line breaks a rule promoted to error;
- `claude-hook` to exit 2 with the alerts on lines changed since HEAD, and to stay
  silent in a repository with no .vale.ini;
- `run` to put the pinned Vale on PATH;
- the reusable workflows to default to the Vale version and digest the hook pins.

Usage, from the repository root (it downloads Vale into a scratch cache on first run):
    python3 scripts/check_hook.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from package import build  # noqa: E402

HOOK = ROOT / "hook" / "prose_vale.py"


def run(
    args: list[str], cwd: Path, stdin: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run a command and return its result without raising."""
    return subprocess.run(
        args, cwd=cwd, input=stdin, capture_output=True, text=True, check=False
    )


def git(repo: Path, *args: str) -> None:
    """Run git in repo and stop on failure."""
    run(["git", *args], repo).check_returncode()


def hook(repo: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    """Run the hook script in repo."""
    return run([sys.executable, str(HOOK), *args], repo, stdin)


def main() -> int:
    """Build a scratch repository, run each mode and return 1 on the first mismatch."""
    problems: list[str] = []
    sys.path.insert(0, str(HOOK.parent))
    from prose_vale import VALE_DIGESTS, VALE_VERSION

    linux = VALE_DIGESTS["Linux_64-bit.tar.gz"]
    for workflow in ("prose.yml", "pr-text.yml"):
        text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
        if f'default: "{VALE_VERSION}"' not in text or f"default: {linux}" not in text:
            problems.append(
                f"{workflow} defaults to a Vale other than the hook's {VALE_VERSION}"
            )

    def expect(label: str, ok: bool, result: subprocess.CompletedProcess[str]) -> None:
        if not ok:
            problems.append(
                f"{label}: exit {result.returncode}\n{result.stdout}{result.stderr}"
            )

    with tempfile.TemporaryDirectory() as scratch:
        os.environ.setdefault("PROSE_VALE_CACHE", str(Path(scratch) / "cache"))
        archive = Path(scratch) / "Prose.zip"
        digest = build(archive)
        repo = Path(scratch) / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        git(repo, "config", "user.email", "check@example.org")
        git(repo, "config", "user.name", "check")
        (repo / ".vale.ini").write_text(
            "StylesPath = .vale/styles\nMinAlertLevel = suggestion\n"
            f"Packages = {archive}#sha256:{digest}\nVocab = ProseDFO\n\n"
            "[*.md]\nBasedOnStyles = Core\nCore.Marketing = error\n",
            encoding="utf-8",
        )
        (repo / ".gitignore").write_text(".vale/\n", encoding="utf-8")
        page = repo / "page.md"
        page.write_text("# Samples\n\nThe tool is powerful.\n", encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "start")

        with page.open("a", encoding="utf-8") as handle:
            handle.write("\nIt is very small.\n")
        git(repo, "add", "page.md")
        result = hook(repo, "check", "page.md")
        expect(
            "check passes with an added warning",
            result.returncode == 0
            and "page.md:5:" in result.stdout
            and "Core.Filler" in result.stdout
            and "page.md:3:" not in result.stdout,
            result,
        )
        expect(
            "check synced the package",
            (repo / ".vale" / "styles" / "Core" / "Marketing.yml").is_file(),
            result,
        )

        result = hook(repo, "check")
        expect(
            "check with no files reads the staged files",
            result.returncode == 0 and "page.md:5:" in result.stdout,
            result,
        )

        with page.open("a", encoding="utf-8") as handle:
            handle.write("\nA seamless flow.\n")
        git(repo, "add", "page.md")
        result = hook(repo, "check", "page.md")
        expect(
            "check fails on an added error",
            result.returncode == 1
            and "page.md:7:" in result.stdout
            and "page.md:3:" not in result.stdout,
            result,
        )

        git(repo, "commit", "-qm", "more")
        with page.open("a", encoding="utf-8") as handle:
            handle.write("\nThe output is robust.\n")
        payload = json.dumps(
            {
                "tool_name": "Edit",
                "tool_input": {"file_path": str(page)},
                "cwd": str(repo),
            }
        )
        result = hook(repo, "claude-hook", stdin=payload)
        expect(
            "claude-hook reports lines changed since HEAD",
            result.returncode == 2
            and "page.md:9:" in result.stderr
            and "page.md:7:" not in result.stderr,
            result,
        )

        bare = Path(scratch) / "bare"
        bare.mkdir()
        git(bare, "init", "-q")
        (bare / "note.md").write_text("A powerful note.\n", encoding="utf-8")
        payload = json.dumps(
            {"tool_name": "Write", "tool_input": {"file_path": str(bare / "note.md")}}
        )
        result = hook(bare, "claude-hook", stdin=payload)
        expect(
            "claude-hook is silent without .vale.ini",
            result.returncode == 0 and not result.stdout and not result.stderr,
            result,
        )

        result = hook(repo, "run", "vale", "--version")
        expect("run uses the pinned Vale", "3.29.0" in result.stdout, result)

    for problem in problems:
        print(problem)
    print(f"Checked the prose-vale hook: {len(problems)} problems.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
