"""Run Vale, with a repository's .vale.ini, on the lines a change adds.

One script serves every place the Prose package is checked:

    prose-vale check [FILE ...]   commit gate for pre-commit, husky or lint-staged
    prose-vale claude-pre         Claude Code PreToolUse hook: snapshot the file
    prose-vale claude-hook        Claude Code PostToolUse hook: check the edit
    prose-vale pr                 pull request gate in the prose workflow
    prose-vale text FILE          check a whole text, such as a pull request body
    prose-vale run CMD [ARG ...]  run a command with the pinned Vale on PATH
    prose-vale pin [TAG]          move a repository's pins to a ci-tools release

Every mode applies one rule: a diagnostic counts when any line its match covers is
added. Vale reports a match by its first line, and a match that crosses a line break
keeps the newline, so the match covers lines Line to Line plus its newline count.

`check` reads the staged contents of each file and the staged diff, both from the
index, so a fix left unstaged cannot hide a staged error. `claude-hook` compares the
file with the snapshot `claude-pre` took before the edit, so it reports only what the
edit added. `pr` and `text` judge a pull request by the base branch's .vale.ini and
the styles it tracks, so a pull request cannot loosen the rules it is checked by.

The script downloads Vale VALE_VERSION from its GitHub release, checks the archive
against the digest below and caches it, so every machine runs the version CI runs.
"""

from __future__ import annotations

import argparse
import codecs
import difflib
import hashlib
import io
import json
import os
import platform
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

VALE_VERSION = "3.29.0"
# Archive digests from the release's vale_3.29.0_checksums.txt.
VALE_DIGESTS = {
    "macOS_arm64.tar.gz": "62b0eb911aa9255ad4520afa5284d0b8a27f11eea5ffe40390a1eaaca9baab73",
    "macOS_64-bit.tar.gz": "5c983d634074ea0a7a9b40e6450dff1035f2b406a3f79b130ec4cddd8ff14675",
    "Linux_64-bit.tar.gz": "00356ae1bacd1160aa415664f3ed0d34ce9ef5319c61d31123a97366ea1a2f64",
    "Linux_arm64.tar.gz": "ffff63b3aaf97ca3c7e0a0c5226a8ddf7c21f21f1695e40461b0037d2189ba74",
    "Windows_64-bit.zip": "5977efcb833248b69c870759c74d368cdaf8845103ac59b986cad1467affc1a0",
    "Windows_arm64.zip": "139641ed5ef31b6a4b05b93570aa1be4246e64816c55fe20724abd07821d2c7c",
}
LEVELS = ("suggestion", "warning", "error")
RANK = {level: index for index, level in enumerate(LEVELS)}
RANK["none"] = len(LEVELS)
HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")
RELEASES = "https://github.com/ONEcampaign/ci-tools/releases"
SNAPSHOT_MAX_AGE = 24 * 3600
# File names Vale reads as configuration.
CONFIG_NAMES = {".vale.ini", "_vale.ini", ".vale", "_vale", "vale.ini"}

Added = Optional[set]  # added line numbers, or None when every line counts


class ProseError(Exception):
    """A failure that stops the check, such as a failed download or sync."""


# Vale binary


def cache_dir() -> Path:
    """Return the folder that holds downloaded Vale binaries."""
    if "PROSE_VALE_CACHE" in os.environ:
        return Path(os.environ["PROSE_VALE_CACHE"])
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "prose-vale"


def vale_binary() -> Path:
    """Return the pinned Vale, downloading and verifying it on first use."""
    system, machine = platform.system(), platform.machine().lower()
    os_name = {"Darwin": "macOS", "Linux": "Linux", "Windows": "Windows"}.get(system)
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "64-bit", "amd64": "64-bit"}
    suffix = (
        f"{os_name}_{arch.get(machine)}{'.zip' if system == 'Windows' else '.tar.gz'}"
    )
    if suffix not in VALE_DIGESTS:
        raise ProseError(f"no Vale {VALE_VERSION} build for {system} {machine}")
    digest = VALE_DIGESTS[suffix]
    folder = cache_dir() / VALE_VERSION / suffix.split(".")[0]
    binary = folder / ("vale.exe" if system == "Windows" else "vale")
    if binary.is_file():
        return binary

    name = f"vale_{VALE_VERSION}_{suffix}"
    url = f"https://github.com/vale-cli/vale/releases/download/v{VALE_VERSION}/{name}"
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
    except OSError as error:
        raise ProseError(f"could not download {url}: {error}") from error
    if hashlib.sha256(data).hexdigest() != digest:
        raise ProseError(f"{name} does not match its published SHA-256 digest")

    folder.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(dir=folder.parent))
    try:
        if name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                archive.extract(binary.name, staging)
        else:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
                extracted = archive.extractfile(archive.getmember(binary.name))
                if extracted is None:
                    raise ProseError(f"{name} holds no {binary.name}")
                (staging / binary.name).write_bytes(extracted.read())
        (staging / binary.name).chmod(0o755)
        try:
            staging.rename(folder)
        except OSError:
            if not binary.is_file():
                raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return binary


# Git


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    """Run git in root and return the result, as text, without raising."""
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.quotePath=false", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def git_show(root: Path, spec: str) -> Optional[bytes]:
    """Return the bytes of a blob such as `:path` or `<rev>:path`, or None."""
    shown = subprocess.run(
        ["git", "-C", str(root), "show", spec], capture_output=True, check=False
    )
    return shown.stdout if shown.returncode == 0 else None


def repo_root(start: Path) -> Optional[Path]:
    """Return the work tree that holds start, or None outside git."""
    while not start.is_dir():
        start = start.parent
    found = git(start, "rev-parse", "--show-toplevel")
    return Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def git_path(root: Path, name: str) -> Optional[Path]:
    """Return a path inside the work tree's own git folder, or None outside git."""
    found = git(root, "rev-parse", "--git-path", name)
    return (root / found.stdout.strip()) if found.returncode == 0 else None


# Diffs and the line rule


def unquote(path: str) -> str:
    """Undo git's C-style quoting of a path that holds special characters."""
    if len(path) > 1 and path.startswith('"') and path.endswith('"'):
        return codecs.escape_decode(path[1:-1].encode("utf-8"))[0].decode("utf-8")
    return path


def parse_diff(text: str) -> dict:
    """Return {path: set of added lines} for every file a zero-context diff names.

    A renamed file with no content change maps to an empty set, so a rename adds
    nothing. A deleted file is left out.
    """
    files: dict = {}
    current: Optional[str] = None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            current = None
        elif line.startswith("rename to "):
            current = unquote(line[len("rename to ") :])
            files.setdefault(current, set())
        elif line.startswith("+++ "):
            target = unquote(line[4:])
            current = None if target == "/dev/null" else target[2:]
            if current is not None:
                files.setdefault(current, set())
        elif current is not None:
            hunk = HUNK.match(line)
            if hunk:
                start, count = int(hunk.group(1)), int(hunk.group(2) or "1")
                files[current].update(range(start, start + count))
    return files


def git_diff(root: Path, *revisions: str) -> dict:
    """Return the added lines per file of a diff, with renames detected."""
    diff = git(
        root,
        "diff",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "-U0",
        "-M",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        *revisions,
    )
    if diff.returncode != 0:
        raise ProseError(f"git diff failed: {diff.stderr.strip()}")
    return parse_diff(diff.stdout)


def added_between(old: bytes, new: bytes) -> set:
    """Return the lines of new that are not in old, numbered from 1."""
    before = old.decode("utf-8", "replace").splitlines()
    after = new.decode("utf-8", "replace").splitlines()
    added: set = set()
    matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    for tag, _, _, start, end in matcher.get_opcodes():
        if tag in ("replace", "insert"):
            added.update(range(start + 1, end + 1))
    return added


def locate(alert: dict, added: Added) -> Optional[int]:
    """Return the line to report an alert on, or None when it covers no added line."""
    first = int(alert["Line"])
    last = first + str(alert.get("Match", "")).count("\n")
    if added is None:
        return first
    for line in range(first, last + 1):
        if line in added:
            return line
    return None


# Configuration and sync


def global_value(config: str, key: str) -> Optional[str]:
    """Return a key's value from the global section of a .vale.ini."""
    for line in config.splitlines():
        if line.lstrip().startswith("["):
            break
        name, _, value = line.partition("=")
        if name.strip() == key and value.strip():
            return value.strip()
    return None


def with_styles_path(config: str, styles: Path) -> str:
    """Return config with its StylesPath set to an absolute folder."""
    lines = config.splitlines()
    for index, line in enumerate(lines):
        if line.lstrip().startswith("["):
            break
        if line.partition("=")[0].strip() == "StylesPath":
            lines[index] = f"StylesPath = {styles}"
            return "\n".join(lines) + "\n"
    return f"StylesPath = {styles}\n" + config


def styles_dir(vale: Path, config_dir: Path, config: str) -> Path:
    """Return the StylesPath a .vale.ini names, read before the folder exists."""
    named = global_value(config, "StylesPath")
    if named:
        return (config_dir / named).resolve()
    listed = subprocess.run(
        [str(vale), "ls-config"],
        cwd=config_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return Path(json.loads(listed.stdout)["Paths"][-1])
    except (json.JSONDecodeError, KeyError, IndexError) as error:
        raise ProseError(
            f"vale ls-config failed: {listed.stdout}{listed.stderr}"
        ) from error


def needs_sync(config: str) -> bool:
    """Return whether a .vale.ini asks `vale sync` for packages or grammars."""
    return bool(global_value(config, "Packages") or global_value(config, "Grammars"))


def vale_sync(vale: Path, config_dir: Path) -> None:
    """Run `vale sync` and raise when it fails."""
    synced = subprocess.run(
        [str(vale), "sync"], cwd=config_dir, capture_output=True, text=True, check=False
    )
    if synced.returncode != 0:
        raise ProseError(f"vale sync failed:\n{synced.stdout}{synced.stderr}")


def installed_files(styles: Path, root: Optional[Path]) -> list:
    """Return the files under styles that git does not track, relative to styles."""
    tracked: set = set()
    if root is not None:
        listed = git(root, "ls-files", "-z", "--", str(styles))
        tracked = {
            str((root / name).resolve().relative_to(styles))
            for name in listed.stdout.split("\0")
            if name
        }
    found = []
    for path in styles.rglob("*"):
        if path.is_file():
            relative = str(path.relative_to(styles))
            if relative not in tracked and relative != ".prose-vale-sync":
                found.append(relative)
    return sorted(found)


def ensure_synced(vale: Path, config_dir: Path) -> Path:
    """Sync when .vale.ini changed or any installed file is missing; return StylesPath.

    The stamp lists every file the last sync installed, so a `git clean` that removes
    them makes the next run sync again even though tracked files keep StylesPath.
    """
    config = (config_dir / ".vale.ini").read_text(encoding="utf-8")
    styles = styles_dir(vale, config_dir, config)
    if not needs_sync(config):
        return styles
    root = repo_root(config_dir)
    key = hashlib.sha256(f"{VALE_VERSION}\0{config_dir}\0{config}".encode()).hexdigest()
    stamp = (root and git_path(root, "prose-vale-sync.json")) or (
        styles / ".prose-vale-sync"
    )
    try:
        recorded = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        recorded = {}
    files = recorded.get("files") or []
    if (
        recorded.get("key") == key
        and files
        and all((styles / name).is_file() for name in files)
    ):
        return styles
    vale_sync(vale, config_dir)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(
        json.dumps({"key": key, "files": installed_files(styles, root)}),
        encoding="utf-8",
    )
    return styles


# Linting


def run_vale(
    vale: Path, cwd: Path, paths: list, min_level: str, config: Optional[Path] = None
) -> dict:
    """Run Vale on paths relative to cwd and return its JSON alerts by path."""
    if not paths:
        return {}
    options = [f"--config={config}"] if config else []
    run = subprocess.run(
        [str(vale), *options, "--output=JSON", f"--minAlertLevel={min_level}", *paths],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        found = json.loads(run.stdout) if run.stdout.strip() else {}
    except json.JSONDecodeError as error:
        raise ProseError(f"vale failed:\n{run.stdout}{run.stderr}") from error
    if not isinstance(found, dict) or (run.returncode > 1 and not found):
        raise ProseError(f"vale failed:\n{run.stdout}{run.stderr}")
    return found


def lint_snapshot(
    vale: Path, config: str, styles: Path, files: dict, min_level: str
) -> dict:
    """Lint file contents under a .vale.ini, laid out in a scratch tree.

    The scratch tree holds the .vale.ini, with StylesPath made absolute, and each
    file at its path relative to it, so the section globs match as in the repository.
    A Vale configuration among the files is left out, so the files being checked
    cannot replace the rules they are checked by.
    """
    with tempfile.TemporaryDirectory() as scratch:
        tree = Path(scratch)
        ini = tree / ".vale.ini"
        ini.write_text(with_styles_path(config, styles), encoding="utf-8")
        names = []
        for name, data in files.items():
            if posixpath.basename(name) in CONFIG_NAMES:
                continue
            target = tree / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            names.append(name)
        return run_vale(vale, tree, sorted(names), min_level, config=ini)


def collect(found: dict, added_for: Callable[[str], Added]) -> list:
    """Return the findings the line rule keeps, sorted by path and line."""
    findings = []
    for path, alerts in found.items():
        added = added_for(path)
        for alert in alerts:
            line = locate(alert, added)
            if line is None:
                continue
            span = alert.get("Span") or [1]
            column = span[0] if line == alert["Line"] and isinstance(span, list) else 1
            findings.append(
                {
                    "path": path,
                    "line": line,
                    "column": column,
                    "severity": alert["Severity"],
                    "check": alert["Check"],
                    "message": alert["Message"],
                    "link": alert.get("Link") or "",
                }
            )
    return sorted(findings, key=lambda f: (f["path"], f["line"], f["column"]))


def describe(finding: dict) -> str:
    """Format one finding as path:line:column: severity [Rule] message."""
    return (
        f"{finding['path']}:{finding['line']}:{finding['column']}: "
        f"{finding['severity']} [{finding['check']}] {finding['message']}"
    )


def counts(findings: list) -> str:
    """Summarise findings by level, such as `1 error and 2 warnings`."""
    parts = []
    for level in reversed(LEVELS):
        number = sum(f["severity"] == level for f in findings)
        if number:
            parts.append(f"{number} {level}{'' if number == 1 else 's'}")
    return " and ".join(parts) if parts else "no alerts"


# Commit gate


def check(args: argparse.Namespace) -> int:
    """Lint the staged contents of files; return 1 when an error is on an added line."""
    root = repo_root(Path.cwd())
    if root is None:
        raise ProseError("prose-vale check runs inside a git work tree")
    if not (root / ".vale.ini").is_file():
        return 0
    vale = vale_binary()
    styles = ensure_synced(vale, root)
    config = (root / ".vale.ini").read_text(encoding="utf-8")
    added = git_diff(root, "--cached")
    if args.files:
        names = [os.path.relpath(Path(p).resolve(), root) for p in args.files]
    else:
        staged = git(
            root, "diff", "--cached", "--name-only", "-M", "-z", "--diff-filter=AMR"
        )
        names = [name for name in staged.stdout.split("\0") if name]
    files = {}
    for name in names:
        blob = git_show(root, f":{name}")
        if blob is not None:
            files[name] = blob
    found = lint_snapshot(vale, config, styles, files, args.min_alert_level)
    findings = collect(found, lambda p: None if args.all_lines else added.get(p))
    for finding in findings:
        print(describe(finding))
    errors = [f for f in findings if f["severity"] == "error"]
    if findings:
        print(f"prose: {counts(findings)} on added lines. Errors block the commit.")
    return 1 if errors else 0


# Claude Code hooks


def snapshot_file(root: Path, payload: dict, file_path: Path) -> Path:
    """Return where claude-pre keeps the file as it was before one edit."""
    folder = git_path(root, "prose-vale-snapshots") or cache_dir() / "snapshots"
    key = f"{payload.get('session_id', '')}\0{file_path}"
    return folder / hashlib.sha256(key.encode()).hexdigest()


def hook_target(payload: dict) -> Optional[tuple]:
    """Return (root, file path) for a hook payload in a repository with .vale.ini."""
    try:
        file_path = Path(payload["tool_input"]["file_path"])
    except (KeyError, TypeError):
        return None
    if not file_path.is_absolute():
        file_path = Path(payload.get("cwd") or Path.cwd()) / file_path
    file_path = file_path.resolve()
    root = repo_root(file_path.parent)
    if root is None or not (root / ".vale.ini").is_file():
        return None
    if os.path.relpath(file_path, root).startswith(".."):
        return None
    return root, file_path


def claude_pre(args: argparse.Namespace) -> int:
    """Save the file an edit is about to change. Never blocks the edit."""
    try:
        payload = json.load(sys.stdin)
        target = hook_target(payload)
        if target is None:
            return 0
        root, file_path = target
        snapshot = snapshot_file(root, payload, file_path)
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        cutoff = time.time() - SNAPSHOT_MAX_AGE
        for old in snapshot.parent.iterdir():
            if old.stat().st_mtime < cutoff:
                old.unlink()
        before = file_path.read_bytes() if file_path.is_file() else b""
        snapshot.write_bytes(
            json.dumps({"exists": file_path.is_file()}).encode() + b"\n" + before
        )
    except Exception as error:  # noqa: BLE001 - a snapshot failure must not block an edit
        print(f"prose-vale could not snapshot the file: {error}", file=sys.stderr)
        return 1
    return 0


def claude_hook(args: argparse.Namespace) -> int:
    """Lint what an edit added; exit 2 to hand the findings to Claude."""
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    target = hook_target(payload)
    if target is None:
        return 0
    root, file_path = target
    relative = os.path.relpath(file_path, root)
    snapshot = snapshot_file(root, payload, file_path)
    if not snapshot.is_file():
        print(
            f"prose-vale has no snapshot of {relative} from before the edit; add the "
            "`prose-vale claude-pre` PreToolUse hook to .claude/settings.json.",
            file=sys.stderr,
        )
        return 1
    header, _, before = snapshot.read_bytes().partition(b"\n")
    snapshot.unlink()
    if not file_path.is_file():
        return 0
    after = file_path.read_bytes()
    added: Added = (
        added_between(before, after) if json.loads(header).get("exists") else None
    )
    if added is not None and not added:
        return 0
    try:
        vale = vale_binary()
        ensure_synced(vale, root)
        found = run_vale(vale, root, [relative], args.min_alert_level)
    except ProseError as error:
        print(f"prose-vale could not check {relative}: {error}", file=sys.stderr)
        return 1
    findings = collect(found, lambda _: None if args.all_lines else added)
    if not findings:
        return 0
    print(
        f"Vale found {counts(findings)} in the lines this edit added to {relative}, "
        "checked against this repository's .vale.ini. Fix them, or keep the text and "
        "say why if it quotes something.",
        file=sys.stderr,
    )
    for finding in findings:
        print(describe(finding), file=sys.stderr)
    return 2


# Pull requests


def base_policy(repo: Path, ref: str, workdir: str, scratch: Path) -> Optional[tuple]:
    """Rebuild the .vale.ini and tracked styles of ref, sync them, return (config, styles).

    Returns None when ref has no .vale.ini in workdir.
    """
    ini_name = posixpath.normpath(posixpath.join(workdir, ".vale.ini"))
    blob = git_show(repo, f"{ref}:{ini_name}")
    if blob is None:
        return None
    config = blob.decode("utf-8")
    named = global_value(config, "StylesPath")
    if not named:
        raise ProseError(f"{ini_name} at {ref} names no StylesPath")
    styles_name = posixpath.normpath(posixpath.join(workdir, named))
    if styles_name.startswith("..") or posixpath.isabs(styles_name):
        raise ProseError(f"StylesPath {named} lies outside the repository")
    styles = scratch / "styles"
    styles.mkdir()
    listed = git(repo, "ls-tree", "-r", "-z", "--name-only", ref, "--", styles_name)
    for name in listed.stdout.split("\0"):
        if not name:
            continue
        data = git_show(repo, f"{ref}:{name}")
        target = styles / posixpath.relpath(name, styles_name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data or b"")
    policy = scratch / "policy"
    policy.mkdir()
    (policy / ".vale.ini").write_text(
        with_styles_path(config, styles), encoding="utf-8"
    )
    if needs_sync(config):
        vale_sync(vale_binary(), policy)
    return config, styles


def write_summary(path: Optional[str], title: str, notes: list, findings: list) -> None:
    """Append a Markdown table of every finding to the job summary."""
    if not path:
        return
    lines = [f"### {title}", "", *notes, ""]
    if findings:
        lines += ["| Location | Level | Rule | Message |", "| --- | --- | --- | --- |"]
        for f in findings:
            message = f["message"].replace("|", "\\|")
            lines.append(
                f"| `{f['path']}:{f['line']}` | {f['severity']} | {f['check']} | {message} |"
            )
    else:
        lines.append("No alerts.")
    with open(path, "a", encoding="utf-8") as summary:
        summary.write("\n".join(lines) + "\n")


def write_rdjsonl(path: Optional[str], findings: list) -> None:
    """Write findings in reviewdog's rdjsonl format."""
    if not path:
        return
    severity = {"error": "ERROR", "warning": "WARNING", "suggestion": "INFO"}
    with open(path, "w", encoding="utf-8") as out:
        for f in findings:
            diagnostic = {
                "message": f["message"],
                "location": {
                    "path": f["path"],
                    "range": {"start": {"line": f["line"], "column": f["column"]}},
                },
                "severity": severity[f["severity"]],
                "source": {"name": "vale"},
                "code": {"value": f["check"], "url": f["link"]},
            }
            out.write(json.dumps(diagnostic) + "\n")


def pull_request(args: argparse.Namespace) -> int:
    """Lint the lines a pull request adds under the base branch's rules."""
    repo = repo_root(Path.cwd())
    if repo is None:
        raise ProseError("prose-vale pr runs inside a git work tree")
    workdir = posixpath.normpath(args.workdir)
    merge_base = git(repo, "merge-base", args.base, args.head)
    if merge_base.returncode != 0:
        raise ProseError(f"no merge base for {args.base} and {args.head}")
    start = merge_base.stdout.strip()
    title = "Prose on added lines"
    with tempfile.TemporaryDirectory() as scratch:
        policy = base_policy(repo, args.base, workdir, Path(scratch))
        if policy is None:
            note = (
                f"The base branch has no `{workdir}/.vale.ini`, so there are no rules "
                "to check against. The check applies after this .vale.ini merges."
            )
            print(note)
            write_summary(args.summary, title, [note], [])
            return 0
        config, styles = policy
        added = git_diff(repo, start, args.head)
        prefix = "" if workdir == "." else workdir + "/"
        files = {}
        for name in added:
            if name.startswith(prefix):
                blob = git_show(repo, f"{args.head}:{name}")
                if blob is not None:
                    files[name[len(prefix) :]] = blob
        found = lint_snapshot(
            vale_binary(), config, styles, files, args.min_alert_level
        )
    findings = collect(found, lambda p: added.get(prefix + p))
    for finding in findings:
        finding["path"] = prefix + finding["path"]
    notes = [
        (
            f"Rules from `.vale.ini` and the styles it tracks at the base, "
            f"{args.base[:7]}. {counts(findings)} on added lines."
        )
    ]
    policy_paths = [posixpath.join(workdir, ".vale.ini")]
    named = global_value(config, "StylesPath")
    if named:
        policy_paths.append(posixpath.normpath(posixpath.join(workdir, named)))
    changed = git(repo, "diff", "--quiet", start, args.head, "--", *policy_paths)
    if changed.returncode == 1:
        notes.append(
            "This pull request changes the rules. They apply to pull requests after "
            "it merges. Run the workflow by hand on this branch for a report under them."
        )
    for finding in findings:
        print(describe(finding))
    print(" ".join(notes))
    write_summary(args.summary, title, notes, findings)
    write_rdjsonl(args.rdjson, findings)
    failing = [f for f in findings if RANK[f["severity"]] >= RANK[args.fail_level]]
    return 1 if failing else 0


def text(args: argparse.Namespace) -> int:
    """Lint a whole text, such as a pull request body, under the base branch's rules."""
    repo = repo_root(Path.cwd())
    if repo is None:
        raise ProseError("prose-vale text runs inside a git work tree")
    data = Path(args.file).read_bytes()
    workdir = posixpath.normpath(args.workdir)
    title = f"Prose in {args.as_name}"
    with tempfile.TemporaryDirectory() as scratch:
        policy = base_policy(repo, args.base, workdir, Path(scratch))
        if policy is None:
            note = (
                f"The base branch has no `{workdir}/.vale.ini`, so there are no rules."
            )
            print(note)
            write_summary(args.summary, title, [note], [])
            return 0
        config, styles = policy
        found = lint_snapshot(
            vale_binary(), config, styles, {args.as_name: data}, args.min_alert_level
        )
    findings = collect(found, lambda _: None)
    kinds = {"error": "error", "warning": "warning", "suggestion": "notice"}
    for finding in findings:
        print(describe(finding))
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(
                f"::{kinds[finding['severity']]} title={finding['check']}::"
                f"{args.as_name} line {finding['line']}: {finding['message']}"
            )
    write_summary(args.summary, title, [f"{counts(findings)}."], findings)
    failing = [f for f in findings if RANK[f["severity"]] >= RANK[args.fail_level]]
    return 1 if failing else 0


# Other commands


def config_dir(start: Path) -> Optional[Path]:
    """Return the nearest folder from start up to the work tree root with .vale.ini."""
    root = repo_root(start)
    current = start.resolve()
    while True:
        if (current / ".vale.ini").is_file():
            return current
        if current == root or current.parent == current:
            return None
        current = current.parent


def run(args: argparse.Namespace) -> int:
    """Run a command with the pinned Vale first on PATH, after syncing the styles."""
    if not args.command:
        print("prose-vale run needs a command, such as `prose-vale run vale .`.")
        return 2
    vale = vale_binary()
    found = config_dir(Path.cwd())
    if found is not None:
        ensure_synced(vale, found)
    # The command belongs to the calling repository, so it leaves the hook's own
    # virtual environment, which pre-commit exports, behind.
    env = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    env["PATH"] = f"{vale.parent}{os.pathsep}{env.get('PATH', '')}"
    command = list(args.command)
    if command[0] == "vale":
        command[0] = str(vale)
    return subprocess.run(command, env=env, check=False).returncode


PIN_PATTERNS = (
    (
        re.compile(
            r"https://github\.com/ONEcampaign/ci-tools/releases/download/[^/\s]+"
            r"/Prose\.zip#sha256:[0-9a-f]{64}"
        ),
        "{package}",
    ),
    (
        re.compile(
            r"ONEcampaign/ci-tools/\.github/workflows/(prose|pr-text)\.yml@[0-9a-f]{40}"
            r"(?: # \S+)?"
        ),
        r"ONEcampaign/ci-tools/.github/workflows/\1.yml@{commit} # {tag}",
    ),
    (
        re.compile(
            r"(repo: https://github\.com/ONEcampaign/ci-tools\s*\n\s*rev: )"
            r"[0-9a-f]{40}(?: # frozen: \S+)?"
        ),
        r"\g<1>{commit} # frozen: {tag}",
    ),
    (
        re.compile(r"git\+https://github\.com/ONEcampaign/ci-tools@[0-9a-f]{40}"),
        "git+https://github.com/ONEcampaign/ci-tools@{commit}",
    ),
)
PIN_FILES = (
    ".vale.ini",
    ".pre-commit-config.yaml",
    ".claude/settings.json",
    ".husky/pre-commit",
    "package.json",
    ".lintstagedrc",
    ".lintstagedrc.json",
)


def pin(args: argparse.Namespace) -> int:
    """Move every ci-tools pin in a repository to the release a manifest names."""
    if args.manifest:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    else:
        url = (
            f"{RELEASES}/download/{args.tag}/prose-manifest.json"
            if args.tag
            else f"{RELEASES}/latest/download/prose-manifest.json"
        )
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                manifest = json.loads(response.read())
        except OSError as error:
            raise ProseError(f"could not download {url}: {error}") from error
    values = {
        "package": f"{manifest['package']['url']}#sha256:{manifest['package']['sha256']}",
        "commit": manifest["commit"],
        "tag": manifest["tag"],
    }
    root = repo_root(Path.cwd()) or Path.cwd()
    candidates = [root / name for name in PIN_FILES]
    candidates += sorted((root / ".github" / "workflows").glob("*.y*ml"))
    listed = git(root, "ls-files", "-z", "--", "*.vale.ini", ".vale.ini")
    candidates += [root / name for name in listed.stdout.split("\0") if name]
    changed = 0
    for path in dict.fromkeys(candidates):
        if not path.is_file():
            continue
        before = path.read_text(encoding="utf-8")
        after = before
        for pattern, template in PIN_PATTERNS:
            replacement = template
            for key, value in values.items():
                replacement = replacement.replace("{" + key + "}", value)
            after = pattern.sub(replacement, after)
        if after != before:
            path.write_text(after, encoding="utf-8")
            changed += 1
            print(f"pinned {path.relative_to(root)} to {manifest['tag']}")
    print(f"prose-vale pin: {changed} files moved to {manifest['tag']}.")
    return 0 if changed else 1


def main(argv: Optional[list] = None) -> int:
    """Parse the command line and run one subcommand."""
    parser = argparse.ArgumentParser(
        prog="prose-vale", description=__doc__.split("\n")[0]
    )
    commands = parser.add_subparsers(dest="name", required=True)

    def levels(sub: argparse.ArgumentParser, fail: bool = False) -> None:
        sub.add_argument("--min-alert-level", choices=LEVELS, default="warning")
        if fail:
            sub.add_argument("--fail-level", choices=(*LEVELS, "none"), default="error")

    sub = commands.add_parser("check", help="lint staged lines")
    levels(sub)
    sub.add_argument("--all-lines", action="store_true", help="report every line")
    sub.add_argument("files", nargs="*")
    sub.set_defaults(handler=check)

    sub = commands.add_parser("claude-pre", help="Claude Code PreToolUse hook")
    sub.set_defaults(handler=claude_pre)

    sub = commands.add_parser("claude-hook", help="Claude Code PostToolUse hook")
    levels(sub)
    sub.add_argument("--all-lines", action="store_true", help="report every line")
    sub.set_defaults(handler=claude_hook)

    for name, handler in (("pr", pull_request), ("text", text)):
        sub = commands.add_parser(name)
        levels(sub, fail=True)
        sub.add_argument("--base", required=True, help="the commit whose rules apply")
        sub.add_argument("--workdir", default=".")
        sub.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"))
        sub.set_defaults(handler=handler)
    commands.choices["pr"].add_argument("--head", default="HEAD")
    commands.choices["pr"].add_argument("--rdjson", help="write findings for reviewdog")
    commands.choices["text"].add_argument("--as", dest="as_name", required=True)
    commands.choices["text"].add_argument("file")

    sub = commands.add_parser("run", help="run a command with the pinned Vale")
    sub.add_argument("command", nargs=argparse.REMAINDER)
    sub.set_defaults(handler=run)

    sub = commands.add_parser("pin", help="move ci-tools pins to a release")
    sub.add_argument(
        "tag", nargs="?", help="a release tag; the latest release if omitted"
    )
    sub.add_argument("--manifest", help="read the manifest from a file")
    sub.set_defaults(handler=pin)

    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except ProseError as error:
        print(f"prose-vale: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
