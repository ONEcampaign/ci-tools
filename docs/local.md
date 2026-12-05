# Checking prose before it reaches GitHub

Two local checks run the prose workflow's rules on your own machine, from the nearest `.vale.ini` above each file. The workflow judges a pull request by the base branch's `.vale.ini`, so the two agree unless the branch changes the rules:

- The commit gate runs on every commit, whoever or whatever wrote the text. It fails on an `error` in a line the commit adds and prints warnings. When Claude Code runs `git commit`, it reads the failure and fixes the text.
- The Claude Code hook runs around every edit Claude makes and hands the alerts on the lines that edit changed back to Claude, which corrects them in the same turn.

Both run `prose-vale` from this repository. It downloads Vale 3.29.0 from its GitHub release, checks the archive against the published SHA-256 digest, caches it, and runs `vale sync` whenever `.vale.ini` changes. So every collaborator and CI run the same Vale and the same rules, with nothing to install but Python for pre-commit or [uv](https://docs.astral.sh/uv/) for the rest. Homebrew cannot pin a Vale version, and a Vale built from source by pre-commit's `golang` hooks cannot fetch the grammars that comment and TSX checks need.

Like the workflow, both checks keep only the alerts on lines the change adds, so old text never blocks a commit or an edit. An alert whose match spans several lines counts when any of those lines is added. A renamed file counts only its changed lines. The commit gate reads each file from the index, the snapshot `git commit` records, so an unstaged fix cannot hide a staged error. It refuses to run while `.vale.ini` or the files tracked under its `StylesPath` have unstaged changes, since the commit would carry rules other than the ones it was checked by. A file with no staged change is checked whole, which is what `pre-commit run --all-files` does.

Pin `ci-tools` to the same commit in the workflow, the commit gate and the Claude Code hook. `prose-vale pin` moves all of them at once ([adoption.md](adoption.md#6-update)).

## Commit gate with pre-commit

For repositories that use [pre-commit](https://pre-commit.com), add to `.pre-commit-config.yaml`:

```yaml
- repo: https://github.com/ONEcampaign/ci-tools
  rev: <commit sha> # frozen: prose-vX.Y.Z
  hooks:
    - id: prose
```

The hook passes every staged text file to Vale, and `.vale.ini` decides which ones it checks. Add `files:` to narrow it further. `args: [--min-alert-level=suggestion]` prints suggestions as well.

A script that runs Vale itself, such as a check of front matter, gets the pinned Vale on its `PATH` through `prose-vale run`:

```yaml
- id: prose
  alias: prose-home
  name: prose (home block)
  entry: prose-vale run uv run python scripts/check_home_text.py
  files: ^content/hub/index\.md$
  pass_filenames: false
```

## Commit gate with husky or lint-staged

For pnpm repositories, add one line to `.husky/pre-commit`. With no file arguments, `prose-vale check` reads the staged files itself:

```bash
uvx -q --from git+https://github.com/ONEcampaign/ci-tools@<commit sha> prose-vale check
```

A repository that already runs lint-staged can add an entry to its configuration instead:

```json
{
  "*.{md,mdx,tsx}": "uvx -q --from git+https://github.com/ONEcampaign/ci-tools@<commit sha> prose-vale check"
}
```

## Claude Code hook

Commit `.claude/settings.json` with two hooks, so everyone who opens the repository in Claude Code gets them. Keep personal settings in `.claude/settings.local.json`.

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit",
        "hooks": [
          {
            "type": "command",
            "command": "command -v uvx >/dev/null 2>&1 || exit 0; uvx -q --from git+https://github.com/ONEcampaign/ci-tools@<commit sha> prose-vale claude-pre",
            "timeout": 60
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit",
        "hooks": [
          {
            "type": "command",
            "command": "command -v uvx >/dev/null 2>&1 || { echo 'prose: install uv (https://docs.astral.sh/uv/) to check prose as Claude edits' >&2; exit 1; }; uvx -q --from git+https://github.com/ONEcampaign/ci-tools@<commit sha> prose-vale claude-hook",
            "timeout": 120
          }
        ]
      }
    ]
  }
}
```

`claude-pre` saves the file as it stands before the edit, in the repository's git folder. `claude-hook` compares the file after the edit with that copy, runs Vale with the repository's `.vale.ini`, and keeps the alerts on the lines the edit added. Alerts on text that was there before the edit, staged or not, stay out. With alerts, the hook exits 2 and lists them on stderr, which Claude Code passes to Claude. `claude-pre` never blocks an edit.

A file that no `.vale.ini` section covers gets no alerts, so `.vale.ini` decides where the hook applies. Each file is checked under the nearest `.vale.ini` above it in the repository, so a repository whose `.vale.ini` sits in `site/` checks only files under `site/`. Both hooks stay silent for a file with no `.vale.ini` above it. When `claude-hook` cannot run, or finds no saved copy because `claude-pre` is missing, it prints one line to the user and lets Claude carry on. The first run in a repository downloads Vale and syncs the package, in about two seconds; later runs take about 0.2 s.

A repository whose `.gitignore` ignores `.claude/` needs an exception, since git cannot re-include a file inside an ignored folder:

```gitignore
.claude/*
!.claude/settings.json
```

## A full check

To see every alert in the repository, suggestions included, run Vale through the same script:

```bash
uvx -q --from git+https://github.com/ONEcampaign/ci-tools@<commit sha> prose-vale run vale --minAlertLevel=suggestion .
```

The workflow's report mode, run by hand from the Actions tab, gives the same counts per rule.
