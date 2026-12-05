"""Run Vale, with a repository's .vale.ini, on the lines a change adds.

One script serves the local checks of every repository that adopts the Prose package:

    prose-vale check [FILE ...]   commit gate for pre-commit, husky or lint-staged
    prose-vale claude-hook        Claude Code PostToolUse hook on file edits
    prose-vale run CMD [ARG ...]  run a command with the pinned Vale on PATH

`check` lints the files given, or every staged file, and keeps the alerts on lines the
index adds, as the prose workflow keeps the lines a pull request adds. A file with no
staged change is linted whole. Errors fail the commit; warnings print.

`claude-hook` reads the hook payload on stdin and lints the edited file, keeping the
alerts on lines that differ from HEAD. It exits 2 with the alerts on stderr, which
Claude Code passes back to the model, and stays silent when the repository has no
.vale.ini.

The script downloads Vale VALE_VERSION from its GitHub release, checks the archive
against the digest below, and caches it, so every machine runs the version CI runs.
It runs `vale sync` when .vale.ini changes or the styles are missing.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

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
HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")


class ProseError(Exception):
    """A failure that stops the check, such as a failed download or sync."""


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
                member = archive.getmember(binary.name)
                extracted = archive.extractfile(member)
                assert extracted is not None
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


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run git in root and return the result without raising."""
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
    )


def repo_root(start: Path) -> Path:
    """Return the work tree that holds start, or start itself outside git."""
    found = git(start, "rev-parse", "--show-toplevel")
    return Path(found.stdout.strip()) if found.returncode == 0 else start


def styles_path(vale: Path, root: Path, config: str) -> Path:
    """Return the StylesPath that .vale.ini names.

    The global section is read directly, since `vale ls-config` refuses a StylesPath
    that does not exist yet, as in a fresh clone that ignores the synced styles.
    """
    for line in config.splitlines():
        if line.lstrip().startswith("["):
            break
        key, _, value = line.partition("=")
        if key.strip() == "StylesPath" and value.strip():
            return (root / value.strip()).resolve()
    listed = subprocess.run(
        [str(vale), "ls-config"], cwd=root, capture_output=True, text=True, check=False
    )
    try:
        return Path(json.loads(listed.stdout)["Paths"][-1])
    except (json.JSONDecodeError, KeyError, IndexError) as error:
        raise ProseError(
            f"vale ls-config failed: {listed.stdout}{listed.stderr}"
        ) from error


def ensure_synced(vale: Path, root: Path) -> None:
    """Run `vale sync` when .vale.ini changed or the styles are missing."""
    config = (root / ".vale.ini").read_bytes()
    stamp_text = hashlib.sha256(VALE_VERSION.encode() + b"\0" + config).hexdigest()
    styles = styles_path(vale, root, config.decode("utf-8", "replace"))
    git_path = git(root, "rev-parse", "--git-path", "prose-vale-sync")
    stamp = (
        root / git_path.stdout.strip()
        if git_path.returncode == 0
        else styles / ".prose-vale-sync"
    )
    if styles.is_dir() and stamp.is_file() and stamp.read_text().strip() == stamp_text:
        return
    synced = subprocess.run(
        [str(vale), "sync"], cwd=root, capture_output=True, text=True, check=False
    )
    if synced.returncode != 0:
        raise ProseError(f"vale sync failed:\n{synced.stdout}{synced.stderr}")
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(stamp_text + "\n")


def added_lines(root: Path, path: str, base: str | None) -> set[int] | None:
    """Return the lines of path that a diff adds, or None to keep every line.

    base None compares the index with HEAD (staged changes); "HEAD" compares the
    working tree with HEAD. A file the diff does not cover is checked whole.
    """
    if git(root, "rev-parse", "--verify", "--quiet", "HEAD").returncode != 0:
        return None
    if git(root, "ls-files", "--error-unmatch", "--", path).returncode != 0:
        return None
    args = ["diff", "--no-color", "--no-ext-diff", "-U0"]
    args += ["--cached"] if base is None else [base]
    diff = git(root, *args, "--", path)
    if diff.returncode != 0 or not diff.stdout:
        return None
    lines: set[int] = set()
    for line in diff.stdout.splitlines():
        hunk = HUNK.match(line)
        if hunk:
            start, count = int(hunk.group(1)), int(hunk.group(2) or "1")
            lines.update(range(start, start + count))
    return lines


def lint(
    root: Path, paths: list[str], base: str | None, min_level: str, all_lines: bool
) -> list[dict[str, object]]:
    """Run Vale on paths and return the alerts on added lines, each with its Path."""
    vale = vale_binary()
    ensure_synced(vale, root)
    if not paths:
        return []
    run = subprocess.run(
        [str(vale), "--output=JSON", f"--minAlertLevel={min_level}", *paths],
        cwd=root,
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
    alerts: list[dict[str, object]] = []
    for path, file_alerts in sorted(found.items()):
        keep = None if all_lines else added_lines(root, path, base)
        for alert in file_alerts:
            if keep is None or alert["Line"] in keep:
                alerts.append({**alert, "Path": path})
    return alerts


def describe(alert: dict[str, object]) -> str:
    """Format one alert as path:line:column: severity [Rule] message."""
    span = alert.get("Span") or [1]
    column = span[0] if isinstance(span, list) else 1
    return (
        f"{alert['Path']}:{alert['Line']}:{column}: {alert['Severity']} "
        f"[{alert['Check']}] {alert['Message']}"
    )


def staged_files(root: Path) -> list[str]:
    """Return the files the index adds or changes."""
    names = git(root, "diff", "--cached", "--name-only", "--diff-filter=AMR", "-z")
    return [name for name in names.stdout.split("\0") if name]


def check(args: argparse.Namespace) -> int:
    """Lint staged lines; return 1 when an error-level alert remains."""
    root = repo_root(Path.cwd())
    if not (root / ".vale.ini").is_file():
        return 0
    paths = args.files or staged_files(root)
    paths = [
        os.path.relpath(Path(p).resolve(), root) for p in paths if Path(p).is_file()
    ]
    alerts = lint(root, paths, None, args.min_alert_level, args.all_lines)
    for alert in alerts:
        print(describe(alert))
    errors = sum(alert["Severity"] == "error" for alert in alerts)
    if alerts:
        others = len(alerts) - errors
        print(
            f"prose: {errors} {'error' if errors == 1 else 'errors'} and {others} "
            f"{'other alert' if others == 1 else 'other alerts'} on added lines. "
            "Errors block the commit."
        )
    return 1 if errors else 0


def claude_hook(args: argparse.Namespace) -> int:
    """Lint the file a Claude Code edit touched; exit 2 to hand alerts to the model."""
    try:
        payload = json.load(sys.stdin)
        file_path = Path(payload["tool_input"]["file_path"])
    except (json.JSONDecodeError, KeyError, TypeError):
        return 0
    if not file_path.is_absolute():
        file_path = Path(payload.get("cwd") or Path.cwd()) / file_path
    file_path = file_path.resolve()
    if not file_path.is_file():
        return 0
    root = repo_root(file_path.parent)
    if not (root / ".vale.ini").is_file():
        return 0
    relative = os.path.relpath(file_path, root)
    if relative.startswith(".."):
        return 0
    try:
        alerts = lint(root, [relative], "HEAD", args.min_alert_level, args.all_lines)
    except ProseError as error:
        print(f"prose-vale could not check {relative}: {error}", file=sys.stderr)
        return 1
    if not alerts:
        return 0
    print(
        f"Vale found {len(alerts)} {'problem' if len(alerts) == 1 else 'problems'} "
        f"in the lines you changed in {relative}, "
        "checked against this repository's .vale.ini. Fix them, or keep the text and "
        "say why if it quotes something.",
        file=sys.stderr,
    )
    for alert in alerts:
        print(describe(alert), file=sys.stderr)
    return 2


def run(args: argparse.Namespace) -> int:
    """Run a command with the pinned Vale first on PATH, after syncing the styles."""
    if not args.command:
        print("prose-vale run needs a command, such as `prose-vale run vale .`.")
        return 2
    root = repo_root(Path.cwd())
    vale = vale_binary()
    if (root / ".vale.ini").is_file():
        ensure_synced(vale, root)
    # The command belongs to the calling repository, so it leaves the hook's own
    # virtual environment, which pre-commit exports, behind.
    env = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    env["PATH"] = f"{vale.parent}{os.pathsep}{env.get('PATH', '')}"
    command = list(args.command)
    if command[0] == "vale":
        command[0] = str(vale)
    return subprocess.run(command, env=env, check=False).returncode


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run one subcommand."""
    parser = argparse.ArgumentParser(
        prog="prose-vale", description=__doc__.split("\n")[0]
    )
    commands = parser.add_subparsers(dest="name", required=True)
    for name, handler in (("check", check), ("claude-hook", claude_hook)):
        sub = commands.add_parser(name)
        sub.add_argument("--min-alert-level", choices=LEVELS, default="warning")
        sub.add_argument(
            "--all-lines", action="store_true", help="report alerts on every line"
        )
        sub.set_defaults(handler=handler)
    commands.choices["check"].add_argument("files", nargs="*")
    sub = commands.add_parser("run")
    sub.add_argument("command", nargs=argparse.REMAINDER)
    sub.set_defaults(handler=run)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except ProseError as error:
        print(f"prose-vale: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
