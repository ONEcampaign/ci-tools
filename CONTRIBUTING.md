# Contributing

Issues and pull requests are welcome. The ONE Data team maintains this repository. For a new rule, a change to a rule's level, or a new workflow input, open an issue first, since the change reaches every repository that adopts the checks.

Report security problems through GitHub private vulnerability reporting (the "Report a vulnerability" button under the Security tab), and keep them out of public issues.

## Setup

The checks need Python 3.9 or later and Vale 3.29.0. `python3 hook/prose_vale.py run vale --version` downloads the pinned Vale, checks its digest and runs it. The README lists the checks CI runs ("Changing a rule").

## Branches and commits

Open pull requests against `dev`, the default branch, from a branch named `feat/<slug>`, `fix/<slug>`, `chore/<slug>` or `docs/<slug>`. Pull requests are squash-merged, so the title becomes the commit subject on `dev`. Write it as a Conventional Commit, such as `fix(prose): pass paths to Vale after --`. CI runs on pull requests and pushes to `dev` and `main`, and skips draft pull requests until they are marked ready for review.

## What a pull request needs

- Passing CI: the `rules` and `workflows` jobs, and the self-test jobs when it changes a workflow, the hook or `selftest/`.
- A new or changed rule has samples in `fixtures/` and an entry in `docs/rules.md`.
- A change to `hook/prose_vale.py` has a case in `scripts/check_hook.py` that fails without it.

## Releases

`main` holds released code, and every adopting repository pins a commit of it. To release:

1. Set `version` in `pyproject.toml` on `dev`.
2. Branch `release/<yyyy-mm-dd>` from `dev` and open a pull request into `main` titled `release: ci-tools <sha7> to main`. It needs one approval and merges with a merge commit.
3. Tag the merge commit `prose-vX.Y.Z` and push the tag. The release workflow publishes `Prose.zip` and `prose-manifest.json`, and refuses a tag whose version differs from `pyproject.toml` or whose commit is not on `main`.

Release tags cannot be moved or deleted.
