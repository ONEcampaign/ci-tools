# Adopting the prose checks

A repository adopts the checks with a `.vale.ini`, a caller workflow and two lines in `.gitignore`. Pull requests then get review comments on the lines they add, and fail only on rules the repository has promoted to `error`. Text a pull request does not touch never fails it.

## 1. Add `.vale.ini`

Copy the release's `Packages` line from its notes on the [releases page](https://github.com/ONEcampaign/ci-tools/releases). The digest after `#sha256:` makes `vale sync` refuse an archive that differs from the one released.

A DFO repository with Markdown docs, Python and a Next.js front end:

```ini
StylesPath = .vale/styles
MinAlertLevel = suggestion
Packages = https://github.com/ONEcampaign/ci-tools/releases/download/prose-v0.1.0/Prose.zip#sha256:<digest>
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

`pr-text` checks the title against Conventional Commits (`type(scope): lower-case summary`, at most 72 characters, no full stop) and runs Vale on the body under the `[pr-body.md]` section. Inputs change the allowed types (`types`), the length (`max-length`) and whether a scope is required (`require-scope`).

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

Install Vale 3.29.0 or later (`brew install vale`), then from the repository root:

```bash
vale sync
```

```bash
vale .
```

Local runs show suggestions too, since `.vale.ini` sets `MinAlertLevel = suggestion`. Pull requests show warnings and errors only.

The pre-commit hook runs the same check on staged files. `verbose: true` prints warnings and suggestions even when the commit goes through. Only an `error` stops it. The hook builds Vale from source, and a source build cannot tell which release to fetch grammars from, so the sync entry names it in `VALE_GRAMMARS_URL`:

```yaml
- repo: https://github.com/vale-cli/vale
  rev: v3.29.0
  hooks:
    - id: vale
      alias: vale-sync
      name: vale sync
      entry: env VALE_GRAMMARS_URL=https://github.com/vale-cli/vale/releases/download/v3.29.0 vale sync
      pass_filenames: false
      always_run: true
    - id: vale
      types_or: [markdown, python, tsx]
      verbose: true
```

Editors read the same `.vale.ini`: the Vale extension for VS Code and the Vale language server for other editors show alerts as you type.

To keep quoted text as written, such as a UI message, turn a rule off around it in Markdown:

```markdown
<!-- vale DFO.Holds = NO -->

Studio says "The table holds no rows".
<!-- vale DFO.Holds = YES -->
```

## 6. Update

A new release of the package changes the URL and the digest in `Packages`. A new commit of the workflows changes the two `uses:` lines. Dependabot updates neither, since the digest is not a version it reads. Keep the Vale version the same in the workflow input `vale-version`, any CI job that installs Vale, and the pre-commit `rev`. The workflow refuses a version older than 3.29.0, which would install a package without checking its digest.

## Requiring the check

Both organisations are on GitHub Team. On Team, an organisation ruleset cannot require a workflow: the "Require workflows to pass before merging" rule is part of GitHub Enterprise Cloud. A Team ruleset can require a status check, and can target repositories by a custom property. So the organisation-wide route is:

1. An organisation owner adds a custom property, such as `prose-lint` (true or false).
2. Each repository that adopts the checks sets `prose-lint` to true.
3. An organisation ruleset on the default branch of repositories with `prose-lint = true` requires the status check `prose / review`.

A repository can also require `prose / review` in its own ruleset. Require it only after the caller workflow is on the default branch, or every pull request waits for a check that never runs.

## Forks and drafts

A pull request from a fork gets a read-only token, so the workflow cannot post review comments, and alerts appear as annotations on the run. The workflow runs on draft pull requests unless the caller skips them with `if: github.event.pull_request.draft != true`.
