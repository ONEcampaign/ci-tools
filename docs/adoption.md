# Adopting the prose checks

A repository adopts the checks with a `.vale.ini`, a caller workflow and two lines in `.gitignore`. Pull requests then get review comments on the lines they add, and fail only on rules the repository has promoted to `error`. Text a pull request does not touch never fails it.

## 1. Add `.vale.ini`

Copy the release's `Packages` line from its notes on the [releases page](https://github.com/ONEcampaign/ci-tools/releases). The digest after `#sha256:` makes `vale sync` refuse an archive that differs from the one released.

A DFO repository with Markdown docs, Python and a Next.js front end:

```ini
StylesPath = .vale/styles
MinAlertLevel = suggestion
Packages = https://github.com/ONEcampaign/ci-tools/releases/download/prose-vX.Y.Z/Prose.zip#sha256:<digest>
Vocab = ProseDFO, Local
Grammars = python, tsx

[formats]
py = md

[*.{md,mdx}]
BasedOnStyles = Core, DFO

[src/**/*.py]
BasedOnStyles = Core, DFO

[src/**/*.tsx]
BasedOnStyles = Core, DFO
View = TSXCopy

[CHANGELOG.md]
Core.EditRelative = NO
Core.Still = NO

[pr-body.md]
BasedOnStyles = Core, DFO
```

A ONE repository uses `Core, ONE` and `Vocab = ProseONE, Local`. `py = md` reads comments and docstrings as Markdown, so code spans and lists in them are skipped the way they are in a page. `TSXCopy` reads the copy in components, and `TSXCopyAndComments` reads their comments as well. [tsx-spike.md](tsx-spike.md) says what each reads.

Keep the repository's own words, such as product names, in `.vale/styles/config/vocabularies/Local/accept.txt`, one per line. Do not name a vocabulary or a style `Core`, `DFO`, `ONE`, `ProseDFO` or `ProseONE`: `vale sync` replaces a style or vocabulary with the package's copy of the same name.

## 2. Ignore the synced styles

```gitignore
.vale/styles/*
!.vale/styles/config/
.vale/styles/config/*
!.vale/styles/config/vocabularies/
.vale/styles/config/vocabularies/*
!.vale/styles/config/vocabularies/Local/
```

Everything under `.vale/styles` comes from `vale sync` except `Local`, which the repository keeps.

## 3. Add the caller workflow

`.github/workflows/prose.yml`:

```yaml
name: Prose

on:
  pull_request:
    types: [opened, edited, synchronize, reopened, ready_for_review]
  workflow_dispatch:

permissions:
  contents: read
  pull-requests: write
  checks: write

jobs:
  prose:
    uses: ONEcampaign/ci-tools/.github/workflows/prose.yml@<commit sha>
    with:
      mode: ${{ github.event_name == 'workflow_dispatch' && 'report' || 'review' }}

  pr-text:
    if: github.event_name == 'pull_request'
    uses: ONEcampaign/ci-tools/.github/workflows/pr-text.yml@<commit sha>
```

Pin both lines to the same commit of `ci-tools`. The caller grants `pull-requests: write` and `checks: write`, since a reusable workflow cannot raise them. `edited` re-checks a pull request after its title or body changes. Running the workflow by hand (`workflow_dispatch`) runs the report.

A pull request is checked against the base branch's `.vale.ini` and the vocabularies it tracks, so a pull request that loosens a rule is still judged by the rule it loosens. The job summary says when a pull request changes the rules. One result follows: the pull request that adds `.vale.ini` passes, and its summary says the base branch has no rules. Once a rule change merges, every open pull request meets it at its next push or edit. The base branch's `.vale.ini` must name a `StylesPath` inside the repository.

The caller workflow itself runs from the pull request's branch, so a pull request could still edit it. Put `.github/workflows/` and `.vale.ini` under a code owner and require code-owner review on the default branch:

```text
/.github/workflows/ @org/maintainers
/.vale.ini          @org/maintainers
```

`pr-text` checks the title against Conventional Commits (`type(scope): lower-case summary`, at most 72 characters, no full stop) and runs Vale on the body under the base branch's `[pr-body.md]` section. A `.vale.ini` outside the repository root needs `workdir` on both jobs. Inputs change the allowed types (`types`), the length (`max-length`) and whether a scope is required (`require-scope`).

## 4. Promote rules to `error`

Every rule ships as a `warning` or a `suggestion`. Run the workflow by hand: the report lists the alerts per rule across the whole repository and the rules with none. Promote a clean rule under each section where it is clean:

```ini
[*.{md,mdx}]
BasedOnStyles = Core, DFO
Core.Spelling = error
DFO.EmDash = error
```

From then on, a pull request that adds a line breaking that rule fails. Fix old alerts and promote more rules as the report shows them clean. Alerts are per line, so an edit to one word of a long Markdown paragraph brings that paragraph's other alerts into the pull request.

## 5. Check before you push

[local.md](local.md) adds the same check to commits, through pre-commit, husky or lint-staged, and to Claude Code, through a hook that hands Claude the alerts on the lines it edits. Both run the Vale version the workflow runs, on the lines a change adds.

To keep quoted text as written, such as a UI message, turn a rule off around it in Markdown:

```markdown
<!-- vale DFO.Holds = NO -->

Studio says "The table holds no rows".
<!-- vale DFO.Holds = YES -->
```

## 6. Update

Every release publishes `prose-manifest.json`, which names the package URL and digest, the commit the workflows, the pre-commit hook and `uvx` pin to, and the Vale version. From the repository root:

```bash
uvx --from git+https://github.com/ONEcampaign/ci-tools@prose-vX.Y.Z prose-vale pin prose-vX.Y.Z
```

The command moves the `Packages` line in every tracked `.vale.ini`, the `uses:` lines in `.github/workflows/`, the pre-commit `rev` and the commit in `.claude/settings.json`, `.husky/pre-commit`, `package.json` and the `.lintstagedrc` and `lint-staged.config` files, and lists each file it changed. It adds the `claude-pre` hook to a `.claude/settings.json` that runs `claude-hook` without it, which a repository adopted before `prose-v0.3.0` needs. It names, by file and line, any ci-tools reference it cannot move, such as one pinned to a tag, and exits 0 when every pin is current. `--manifest path` reads a downloaded manifest. Dependabot updates none of these pins, since the digest is not a version it reads.

The release workflow publishes only a tag `prose-vX.Y.Z` whose version matches `pyproject.toml` and whose commit is on `main`. `prose-vale` pins the Vale version, and the workflows refuse a `vale-version` input that differs from it. Keep any other CI job that installs Vale on the same version.

## Requiring the check

Both organisations are on GitHub Team. On Team, an organisation ruleset cannot require a workflow: the "Require workflows to pass before merging" rule is part of GitHub Enterprise Cloud. A Team ruleset can require a status check, and can target repositories by a custom property. So the organisation-wide route is:

1. An organisation owner adds a custom property, such as `prose-lint` (true or false).
2. Each repository that adopts the checks sets `prose-lint` to true.
3. An organisation ruleset on the default branch of repositories with `prose-lint = true` requires the status check `prose / review`.

A repository can also require `prose / review` in its own ruleset. Require it only after the caller workflow is on the default branch, or every pull request waits for a check that never runs.

## Forks and drafts

A pull request from a fork gets a read-only token, so the workflow cannot post review comments, and alerts appear as annotations on the run. GitHub shows at most 10 warnings and 10 errors as annotations per step. The job summary lists every alert, and the job fails on an `error` either way. The workflow runs on draft pull requests unless the caller skips them with `if: github.event.pull_request.draft != true`.
