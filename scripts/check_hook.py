#!/usr/bin/env python3
"""Check hook/prose_vale.py against scratch repositories that install the package.

Each case builds a repository whose .vale.ini pins dist/Prose.zip by digest, with
`Core.Marketing` and `Core.EditRelative` promoted to error, and checks one behaviour:

- check: an added warning passes and an added error fails, an old error stays out,
  the staged contents count when a fix is left unstaged, a pure rename adds nothing,
  a match that starts on an old line and ends on an added one counts, and a sync
  runs again after `git clean` removes the installed styles;
- claude-pre and claude-hook: only what an edit added is reported, a staged error
  elsewhere in the file stays out, and a repository with no .vale.ini stays silent;
- pr and text: the base branch's rules apply even when the pull request loosens
  them, in a subfolder workdir, and reviewdog input lands on added lines;
- run, pin, and the workflows' default Vale version.

Usage, from the repository root (it downloads Vale into a scratch cache on first run):
    python3 scripts/check_hook.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "hook"))

from package import build  # noqa: E402
from prose_vale import VALE_VERSION  # noqa: E402

HOOK = ROOT / "hook" / "prose_vale.py"
PROBLEMS: list[str] = []


def run(args: list[str], cwd: Path, stdin: str = "") -> subprocess.CompletedProcess:
    """Run a command and return its result without raising."""
    return subprocess.run(
        args, cwd=cwd, input=stdin, capture_output=True, text=True, check=False
    )


def git(repo: Path, *args: str) -> None:
    """Run git in repo and stop on failure."""
    run(["git", *args], repo).check_returncode()


def hook(repo: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
    """Run the hook script in repo."""
    return run([sys.executable, str(HOOK), *args], repo, stdin)


def expect(label: str, ok: bool, result: subprocess.CompletedProcess) -> None:
    """Record a problem when ok is false."""
    if not ok:
        PROBLEMS.append(
            f"{label}: exit {result.returncode}\n{result.stdout}{result.stderr}"
        )


def append(path: Path, text: str) -> None:
    """Append text to a file."""
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)


def init(repo: Path) -> None:
    """Create an empty repository on main with a committer."""
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "check@example.org")
    git(repo, "config", "user.name", "check")


def new_repo(
    scratch: Path, name: str, archive: Path, digest: str, sub: str = ""
) -> Path:
    """Create a committed repository with .vale.ini and page.md in sub."""
    repo = scratch / name
    base = repo / sub
    base.mkdir(parents=True)
    init(repo)
    (base / ".vale.ini").write_text(
        "StylesPath = .vale/styles\nMinAlertLevel = suggestion\n"
        f"Packages = {archive}#sha256:{digest}\nVocab = ProseDFO, Local\n\n"
        "[*.md]\nBasedOnStyles = Core\nCore.Marketing = error\n"
        "Core.EditRelative = error\n",
        encoding="utf-8",
    )
    local = base / ".vale" / "styles" / "config" / "vocabularies" / "Local"
    local.mkdir(parents=True)
    (local / "accept.txt").write_text("Samples\n", encoding="utf-8")
    (repo / ".gitignore").write_text(
        "**/.vale/styles/*\n!**/.vale/styles/config/\n**/.vale/styles/config/*\n"
        "!**/.vale/styles/config/vocabularies/\n",
        encoding="utf-8",
    )
    (base / "page.md").write_text(
        "# Samples\n\nThe tool is powerful.\n\nThe endpoint is no\n", encoding="utf-8"
    )
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "start")
    return repo


def check_commit_gate(scratch: Path, archive: Path, digest: str) -> None:
    """Check the check command."""
    repo = new_repo(scratch, "gate", archive, digest)
    page = repo / "page.md"

    append(page, "longer here.\n\nIt is very small.\n")
    git(repo, "add", "page.md")
    result = hook(repo, "check", "page.md")
    expect(
        "check reports a match that ends on an added line",
        result.returncode == 1
        and "page.md:6:1: error [Core.EditRelative]" in result.stdout,
        result,
    )
    expect(
        "check reports an added warning and leaves the old error out",
        "page.md:8:" in result.stdout
        and "Core.Filler" in result.stdout
        and "page.md:3:" not in result.stdout,
        result,
    )
    expect(
        "check synced the package",
        (repo / ".vale" / "styles" / "Core" / "Marketing.yml").is_file(),
        result,
    )

    page.write_text(page.read_text().replace("no\nlonger here.", "gone."))
    git(repo, "add", "page.md")
    result = hook(repo, "check")
    expect(
        "check with no files passes on a staged warning",
        result.returncode == 0 and "page.md:7:" in result.stdout,
        result,
    )

    append(page, "\nA seamless flow.\n")
    git(repo, "add", "page.md")
    page.write_text(page.read_text().replace("A seamless flow.", "A short flow."))
    result = hook(repo, "check", "page.md")
    expect(
        "check reads the staged error, not the unstaged fix",
        result.returncode == 1 and "Core.Marketing" in result.stdout,
        result,
    )
    git(repo, "reset", "-q", "--hard", "HEAD")

    git(repo, "mv", "page.md", "moved.md")
    result = hook(repo, "check")
    expect(
        "check passes a pure rename of a page with an old error",
        result.returncode == 0 and "moved.md" not in result.stdout,
        result,
    )
    git(repo, "commit", "-qm", "rename")

    shutil.rmtree(repo / ".vale" / "styles" / "Core")
    append(repo / "moved.md", "\nIt is very small.\n")
    git(repo, "add", "moved.md")
    result = hook(repo, "check")
    expect(
        "check syncs again after the installed styles are removed",
        result.returncode == 0
        and (repo / ".vale" / "styles" / "Core" / "Marketing.yml").is_file()
        and "Core.Filler" in result.stdout,
        result,
    )
    git(repo, "commit", "-qm", "small")

    (repo / "moved.md").chmod(0o755)
    git(repo, "add", "moved.md")
    result = hook(repo, "check", "moved.md")
    expect(
        "check passes a mode change of a page with an old error",
        result.returncode == 0 and "moved.md:3:" not in result.stdout,
        result,
    )
    git(repo, "commit", "-qm", "mode")

    spaced = repo / "my page.md"
    spaced.write_text("The tool is powerful.\n", encoding="utf-8")
    git(repo, "add", "my page.md")
    git(repo, "commit", "-qm", "spaced")
    append(spaced, "\nIt is short.\n")
    git(repo, "add", "my page.md")
    result = hook(repo, "check")
    expect(
        "check keeps an old error out of a path with a space",
        result.returncode == 0 and "my page.md:1:" not in result.stdout,
        result,
    )

    (repo / "--glob=*.txt").write_text("", encoding="utf-8")
    append(spaced, "\nA seamless flow.\n")
    git(repo, "add", "--", "--glob=*.txt", "my page.md")
    result = hook(repo, "check")
    expect(
        "check treats a file named like a Vale flag as a path",
        result.returncode == 1 and "my page.md:5:" in result.stdout,
        result,
    )

    ini = repo / ".vale.ini"
    ini.write_text(
        ini.read_text().replace("Core.Marketing = error", "Core.Marketing = NO")
    )
    result = hook(repo, "check")
    expect(
        "check refuses rules with unstaged changes",
        result.returncode == 2 and "unstaged" in result.stderr,
        result,
    )
    git(repo, "reset", "-q", "--hard", "HEAD")

    nested = new_repo(scratch, "gate-site", archive, digest, sub="site")
    append(nested / "site" / "page.md", "\nA seamless flow.\n")
    git(nested, "add", ".")
    result = hook(nested, "check")
    expect(
        "check finds the .vale.ini in a subfolder",
        result.returncode == 1 and "site/page.md:7:" in result.stdout,
        result,
    )


def check_claude(scratch: Path, archive: Path, digest: str) -> None:
    """Check the Claude Code hook pair."""
    repo = new_repo(scratch, "claude", archive, digest)
    page = repo / "page.md"
    append(page, "\nA seamless flow.\n")
    git(repo, "add", "page.md")

    payload = json.dumps(
        {
            "session_id": "s1",
            "tool_name": "Edit",
            "tool_input": {"file_path": str(page)},
        }
    )
    result = hook(repo, "claude-pre", stdin=payload)
    expect("claude-pre exits 0", result.returncode == 0 and not result.stdout, result)
    append(page, "\nThe output is robust.\n")
    result = hook(repo, "claude-hook", stdin=payload)
    expect(
        "claude-hook reports only what the edit added",
        result.returncode == 2
        and "page.md:9:" in result.stderr
        and "page.md:7:" not in result.stderr
        and "page.md:3:" not in result.stderr,
        result,
    )

    hook(repo, "claude-pre", stdin=payload)
    append(page, "\nThe output is short.\n")
    result = hook(repo, "claude-hook", stdin=payload)
    expect(
        "claude-hook passes a clean edit beside a staged error",
        result.returncode == 0 and not result.stderr,
        result,
    )

    result = hook(repo, "claude-hook", stdin=payload)
    expect(
        "claude-hook asks for claude-pre when no snapshot exists",
        result.returncode == 1 and "claude-pre" in result.stderr,
        result,
    )

    git(repo, "reset", "-q", "--hard", "HEAD")
    page.write_text("# Samples\n\nIntro\x0ctext.\n", encoding="utf-8")
    git(repo, "commit", "-qam", "form feed")
    hook(repo, "claude-pre", stdin=payload)
    append(page, "A seamless flow.\n")
    result = hook(repo, "claude-hook", stdin=payload)
    expect(
        "claude-hook numbers lines as git does after a form feed",
        result.returncode == 2 and "page.md:4:" in result.stderr,
        result,
    )

    nested = new_repo(scratch, "claude-site", archive, digest, sub="site")
    site_page = nested / "site" / "page.md"
    site_payload = json.dumps(
        {
            "session_id": "s2",
            "tool_name": "Edit",
            "tool_input": {"file_path": str(site_page)},
        }
    )
    hook(nested, "claude-pre", stdin=site_payload)
    append(site_page, "\nA seamless flow.\n")
    result = hook(nested, "claude-hook", stdin=site_payload)
    expect(
        "claude-hook finds the .vale.ini in a subfolder",
        result.returncode == 2 and "Core.Marketing" in result.stderr,
        result,
    )

    bare = scratch / "bare"
    init(bare)
    note = bare / "note.md"
    note.write_text("A powerful note.\n", encoding="utf-8")
    payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(note)}})
    pre = hook(bare, "claude-pre", stdin=payload)
    result = hook(bare, "claude-hook", stdin=payload)
    expect(
        "both Claude hooks are silent without .vale.ini",
        pre.returncode == 0 and result.returncode == 0 and not result.stderr,
        result,
    )


def check_pull_request(scratch: Path, archive: Path, digest: str) -> None:
    """Check the pr and text commands against base rules."""
    repo = new_repo(scratch, "pr", archive, digest, sub="site")
    site = repo / "site"
    git(repo, "checkout", "-q", "-b", "change")
    ini = site / ".vale.ini"
    ini.write_text(
        ini.read_text().replace("Core.Marketing = error", "Core.Marketing = NO")
    )
    append(site / "page.md", "longer here.\n\nA seamless flow.\n")
    (site / "my page.md").write_text("A seamless page.\n", encoding="utf-8")
    (site / "--glob=*.txt").write_text("", encoding="utf-8")
    (site / "evil.ini").write_text("[*.md]\nBasedOnStyles =\n", encoding="utf-8")
    (site / "--config=evil.ini").write_text("", encoding="utf-8")
    git(repo, "add", "--", ".")
    git(repo, "commit", "-qm", "loosen")
    rdjson = scratch / "pr.rdjsonl"
    summary = scratch / "summary.md"
    result = hook(
        repo,
        "pr",
        "--base",
        "main",
        "--workdir",
        "site",
        "--rdjson",
        str(rdjson),
        "--summary",
        str(summary),
    )
    diagnostics = (
        [json.loads(line) for line in rdjson.read_text().splitlines()]
        if rdjson.is_file()
        else []
    )
    located = {
        (
            d["location"]["path"],
            d["location"]["range"]["start"]["line"],
            d["code"]["value"],
        )
        for d in diagnostics
    }
    expect(
        "pr applies the base rules in a subfolder",
        result.returncode == 1
        and ("site/page.md", 8, "Core.Marketing") in located
        and ("site/page.md", 6, "Core.EditRelative") in located
        and ("site/my page.md", 1, "Core.Marketing") in located
        and not any(line == 3 for _, line, _ in located)
        and summary.is_file()
        and "changes the rules" in summary.read_text(),
        result,
    )

    body = scratch / "body.md"
    body.write_text("This change is seamless.\n", encoding="utf-8")
    result = hook(
        repo,
        "text",
        "--base",
        "main",
        "--workdir",
        "site",
        "--as",
        "pr-body.md",
        str(body),
    )
    expect(
        "text fails a body under the base rules",
        result.returncode == 1 and "Core.Marketing" in result.stdout,
        result,
    )

    empty = scratch / "empty"
    init(empty)
    git(empty, "commit", "-q", "--allow-empty", "-m", "start")
    result = hook(empty, "pr", "--base", "main", "--summary", "")
    expect(
        "pr passes when the base has no .vale.ini",
        result.returncode == 0 and "has no `.vale.ini`" in result.stdout,
        result,
    )


def check_pin_and_versions(scratch: Path) -> None:
    """Check pin and the workflows' default Vale version."""
    repo = scratch / "pin"
    init(repo)
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".claude").mkdir()
    old, new = "0" * 40, "1" * 40
    releases = "https://github.com/ONEcampaign/ci-tools/releases/download"
    files = {
        ".vale.ini": f"Packages = {releases}/prose-v0.1.0/Prose.zip#sha256:{'a' * 64}\n",
        ".github/workflows/prose.yml": (
            f"    uses: ONEcampaign/ci-tools/.github/workflows/prose.yml@{old}"
            " # prose-v0.1.0\n"
        ),
        ".pre-commit-config.yaml": (
            "  - repo: https://github.com/ONEcampaign/ci-tools\n"
            f"    rev: {old} # frozen: prose-v0.1.0\n"
        ),
        ".claude/settings.json": (
            '{"command": "uvx --from '
            f'git+https://github.com/ONEcampaign/ci-tools@{old} prose-vale"}}\n'
        ),
    }
    for name, content in files.items():
        (repo / name).write_text(content, encoding="utf-8")
    git(repo, "add", ".")
    manifest = scratch / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "tag": "prose-v9.9.9",
                "commit": new,
                "package": {
                    "url": f"{releases}/prose-v9.9.9/Prose.zip",
                    "sha256": "b" * 64,
                },
            }
        )
    )
    result = hook(repo, "pin", "--manifest", str(manifest))
    texts = "".join((repo / name).read_text() for name in files)
    expect(
        "pin moves every pin",
        result.returncode == 0
        and old not in texts
        and "prose-v0.1.0" not in texts
        and texts.count(new) == 3
        and f"prose-v9.9.9/Prose.zip#sha256:{'b' * 64}" in texts
        and "left alone" not in result.stdout,
        result,
    )

    settings = repo / ".claude" / "settings.json"
    settings.write_text(
        json.dumps(
            {
                "hooks": {
                    "PostToolUse": [
                        {
                            "matcher": "Edit|Write|MultiEdit",
                            "hooks": [
                                {
                                    "type": "command",
                                    "command": "uvx -q --from git+https://github.com/"
                                    f"ONEcampaign/ci-tools@{old} prose-vale claude-hook",
                                }
                            ],
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    (repo / ".husky").mkdir()
    (repo / ".husky" / "pre-commit").write_text(
        "uvx --from git+https://github.com/ONEcampaign/ci-tools@prose-v0.1.0 prose-vale check\n",
        encoding="utf-8",
    )
    result = hook(repo, "pin", "--manifest", str(manifest))
    pre = json.loads(settings.read_text())["hooks"].get("PreToolUse") or [{}]
    expect(
        "pin adds claude-pre beside claude-hook and names a tag pin it left",
        result.returncode == 0
        and f"ci-tools@{new} prose-vale claude-pre" in json.dumps(pre)
        and "left alone .husky/pre-commit:1" in result.stdout,
        result,
    )
    result = hook(repo, "pin", "--manifest", str(manifest))
    expect(
        "pin passes when every pin is current",
        result.returncode == 0 and "0 files moved" in result.stdout,
        result,
    )

    result = hook(scratch, "run", "vale", "--version")
    expect("run uses the pinned Vale", VALE_VERSION in result.stdout, result)

    for workflow in ("prose.yml", "pr-text.yml"):
        text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
        if (
            f'default: "{VALE_VERSION}"' not in text
            or f'"$VALE_VERSION" != "{VALE_VERSION}"' not in text
        ):
            PROBLEMS.append(f"{workflow} defaults to a Vale other than {VALE_VERSION}")


def main() -> int:
    """Run every case and return 1 when any expectation fails."""
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp).resolve()
        os.environ.setdefault("PROSE_VALE_CACHE", str(scratch / "cache"))
        archive = scratch / "Prose.zip"
        digest = build(archive)
        check_commit_gate(scratch, archive, digest)
        check_claude(scratch, archive, digest)
        check_pull_request(scratch, archive, digest)
        check_pin_and_versions(scratch)
    for problem in PROBLEMS:
        print(problem)
    print(f"Checked the prose-vale hook: {len(PROBLEMS)} problems.")
    return 1 if PROBLEMS else 0


if __name__ == "__main__":
    sys.exit(main())
