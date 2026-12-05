# CI tools

Shared CI for the repositories of ONE and the Development Finance Observatory. It has one check today: a prose linter built on [Vale](https://vale.sh), which runs on Markdown, MDX, Python docstrings and comments, website copy in TSX, and pull request text.

- `vale/Prose/` is the Vale package, released as `Prose.zip` with a SHA-256 digest. It has three styles: `Core` for both organisations, `DFO` and `ONE`.
- `.github/workflows/prose.yml` is a reusable workflow that comments on the lines a pull request adds, or reports alert counts for a whole repository.
- `.github/workflows/pr-text.yml` is a reusable workflow that checks a pull request title against Conventional Commits and lints its body.
- `hook/prose_vale.py` (`prose-vale`) runs the same check before code reaches GitHub: as a pre-commit hook (`.pre-commit-hooks.yaml`), from husky or lint-staged, and as a pair of Claude Code hooks around each edit.
- `terms/one-house-terms.json` lists ONE's house terms for these rules and for the prose check in the data.one.org CMS.

[docs/adoption.md](docs/adoption.md) shows how to add the checks to a repository, and [docs/local.md](docs/local.md) how to run them on commits and in Claude Code. [docs/rules.md](docs/rules.md) lists every rule with its level, its source and the alerts it raised on the pilot repositories. [docs/tsx-spike.md](docs/tsx-spike.md) compares two ways to lint website copy.

## Changing a rule

Each rule `vale/Prose/styles/<Style>/<Rule>.yml` has samples in `fixtures/<Style>/<Rule>/`: one or more `pass.*` files that must raise no alert from the rule, a `fail.*` file, and `expected.txt`, which lists every string the rule must match in `fail.*`. ONE's house-term rules come from `terms/one-house-terms.json`. Edit the JSON and run `python3 scripts/build_terms.py`.

With Vale 3.29.0 on your path:

```bash
python3 scripts/build_terms.py --check
```

```bash
python3 scripts/check_fixtures.py
```

```bash
python3 scripts/check_package.py
```

Open pull requests against `dev`. [CONTRIBUTING.md](CONTRIBUTING.md) has the branch and commit conventions. `python3 scripts/check_hook.py` checks `prose-vale` against a scratch repository. CI runs these four, plus actionlint and Vale on this repository's docs. A change that adds a rule records it in `docs/rules.md`, with the alerts it raises on the pilot repositories.

## Releasing

Releases merge `dev` into `main` through a release pull request, then tag the merge commit `prose-vX.Y.Z`. [CONTRIBUTING.md](CONTRIBUTING.md) has the steps. The release workflow refuses a tag whose version differs from `pyproject.toml` or whose commit is not on `main`. It checks the rules and the hook, builds `Prose.zip` (the same bytes for the same tree), and publishes it with `prose-manifest.json`, which lists the package digest and the commit every pin should name. `prose-vale pin` reads the manifest ([docs/adoption.md](docs/adoption.md#6-update)).
