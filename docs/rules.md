# Rules

The Prose package has three styles. `Core` has the rules both organisations share. `DFO` has the Development Finance Observatory's terms and phrasing. `ONE` has ONE's house terms and number forms. A repository turns styles on with `BasedOnStyles = Core, DFO` or `BasedOnStyles = Core, ONE`.

Every rule is a regular expression or word list, so the same text always gets the same alerts. Rules that need a reader's judgement, such as whether a sentence leads with the point or whether a hedge has a reason, stay in the agent guidance (`AGENTS.md`, `CLAUDE.md` and the writing-voice skill) and in human review.

## Levels

A rule ships at one of two levels:

- `warning`: the rule tests a fixed form, and an alert is almost always a real fault. Pull requests show warnings as review comments on added lines.
- `suggestion`: the rule points at text to read again, and some alerts are fine as written. Suggestions show in local runs, the pre-commit hook and the report job. Pull requests leave them out.

A repository promotes a rule to `error` in its `.vale.ini` once the report job shows no alerts for it, for example `Core.Spelling = error` under `[*.md]`. The prose workflow fails a pull request only on an `error` in an added line.

## Sources

The rules come from five places:

- dfo-docs `styles/DFO` and `docs/style-guide.md` (`DevelopmentFinanceObservatory/docs`): thirteen rules with fixtures, which this package moved here.
- ONE's `writing.md`, the writing guide for data.one.org stories.
- `HOUSE_TERMS`, the house-style terms the data.one.org CMS checks with Harper before a story is published.
- The writing rules in the DFO website's `AGENTS.md` and the maintainers' agent guidance.
- Decisions recorded below where those sources disagree.

## `Core`

### `Core.EditRelative`

Flags phrases that describe a change from an earlier version: `no longer`, `previously`, `formerly`, `anymore`, `as of`, `from now on`, and `now` before `supports`, `returns`, `includes`, `accepts`, `offers` or `requires`. Bare `now` passes, since a tutorial says "Now run the script". Level `warning`. Sources: dfo-docs `DFO.EditRelative` and website `AGENTS.md`.

### `Core.Marketing`

Flags 28 marketing and hype words, such as `powerful`, `seamless`, `really`, `crucial`, `unprecedented` and `a testament to`. The statistical senses `robust to`, `robust standard errors` and `powerful test` pass. Level `warning`. Source: dfo-docs `DFO.Marketing` and the hype list in `writing.md` ("What to cut").

### `Core.Filler`

Flags 51 hedges, fillers and intensifiers, such as `basically`, `just`, `very`, `in order to` and `note that`. Level `warning`. Source: dfo-docs `DFO.Filler`, without `rather than`, which `Core.Negation` covers.

### `Core.Spelling`

Replaces US spellings with British ones, with every inflection (`analyze`, `color`, `catalog`, `toward`, `percent` excluded). The match is case-sensitive, so a proper noun such as "World Health Organization" passes. Level `warning`. Sources: dfo-docs `DFO.Spelling` and both style guides ask for British spelling.

### `Core.Headings`

Flags a heading that is not in sentence case. Proper nouns in a vocabulary pass. Level `warning`. Sources: dfo-docs `DFO.Headings` and `writing.md` ("Titles and subtitles take sentence case").

### `Core.Emoji`

Flags pictographs, symbols and dingbats. The check and cross marks (U+2713 to U+2718) and arrows pass, since tables and steps use them. Level `warning`. Sources: website `AGENTS.md` and `writing.md` ("emoji").

### `Core.Semicolon`

Flags a semicolon in a sentence that has no comma. Both guides allow a semicolon only between list items that contain commas, and a list like that always has a comma. Level `warning`. Sources: website `AGENTS.md` and `writing.md`.

### `Core.Colon`

Flags a colon followed, in the same sentence, by a clause with no comma: "The answer is clear: we act." A colon that ends a paragraph, opens a quotation or an inline list, or follows a label of up to three words at the start of a line passes, which covers "Testing:" and Google-style docstring lines. Level `suggestion`, because a short clause after a colon is sometimes a list of one. Sources: website `AGENTS.md` and `writing.md`.

### `Core.Negation`

Flags `rather than`, `instead of`, "not X but Y" and a ", never" tail. These often frame a claim by what it is not. A contrast stays when readers believe the other view. Level `suggestion`. Sources: website `AGENTS.md` and `writing.md` ("Saying what a thing is not").

### `Core.Still`

Flags bare `still`, which often reads relative to a change ("the API still returns rows"). `still image`, `standing still` and `still water` pass. Level `suggestion`, since "still" also means "even so". Source: website `AGENTS.md`.

### `Core.SentenceLength`

Flags a sentence over 35 words. Level `suggestion`. Source: dfo-docs `DFO.SentenceLength`.

## `DFO`

The DFO rules link to the dfo-docs style guide, which explains each one.

### `DFO.EmDash`

Flags every em dash. Level `warning`. Sources: dfo-docs `DFO.EmDash` and website `AGENTS.md`.

### `DFO.Terms`

Replaces words that name a DFO concept two ways: `figures` with numbers or data, `series` with indicator, `donor` with provider, `quota` and `allowance` with limit, `edition` with version or release, `statvar` with indicator. `DAC donor code` passes. Level `warning`. Source: dfo-docs `DFO.Terms`.

### `DFO.Holds`

Flags `holds`, `carries` and `lives in`, used of data and files. Level `warning`. Source: dfo-docs `DFO.Holds`.

### `DFO.Personify`

Flags a thing that names, says, knows, decides or wants, such as "the page says". Models, Studio, agents and the DFO pass. Level `warning`. Source: dfo-docs `DFO.Personify`.

### `DFO.VerbNo`

Flags a verb followed by "no", such as "needs no account". "Has no", "is no" and "with no" pass. Level `warning`. Source: dfo-docs `DFO.VerbNo`.

### `DFO.Own`

Flags `own`. Level `warning`. Source: dfo-docs `DFO.Own`.

### `DFO.Each`

Flags `each`, where a plural or "every" often reads better. Level `suggestion`. Source: dfo-docs `DFO.Each`.

## `ONE`

### ONE house terms

`ONE.SubSaharan`, `ONE.IncomeGroups`, `ONE.Policymaker` and `ONE.DecisionMaker` ask for "sub-Saharan Africa" (never "SSA", and "Sub-Saharan" only at the start of a sentence), hyphenated income groups such as "lower-middle-income countries", "policymaker" as one word and "decision-maker" with a hyphen. Level `warning`.

`scripts/build_terms.py` writes these four rules and the `ProseONE` vocabulary from `terms/one-house-terms.json`. Each entry has the code the CMS prose check uses (`house/policymaker`), a pattern valid in JavaScript and in Vale, whether case matters, the forms allowed anywhere and at the start of a sentence, a message and a fix, so the CMS can build its `HOUSE_TERMS` from the same file. Edit the JSON, run the script, and CI fails if the rules and the JSON differ. Sources: the CMS prose check's `HOUSE_TERMS` and word list, and `writing.md` ("Spelling and terms").

### `ONE.EmDash`

Flags a paragraph with more than two em dashes. `writing.md` allows one pair in a piece. Vale counts per paragraph, the nearest unit it has. Level `warning`. Source: `writing.md` ("Punctuation and capitals").

### `ONE.PerCent`

Flags `percent` and a number followed by "per cent": write "25%" with a number and "per cent" in words. "Percent-encoding" passes. Level `warning`. Source: `writing.md` ("Numbers and units").

### `ONE.Currency`

Flags `USD 25`, `25 USD`, `$25` and euro amounts in words, which `writing.md` writes as "US$25 million" and "€25 million". Level `suggestion`.

### `ONE.Millions`

Flags `25bn`, `3 mn`, `4.5M` and similar after a number. Level `suggestion`.

### `ONE.SmallNumbers`

Flags a digit from 1 to 9 before a plural word ("3 countries"). A digit that labels a thing ("step 1", "code 2"), a digit before a verb, and units pass. Level `suggestion`.

### `ONE.NumberStart`

Flags a sentence that opens with a digit. Code comments and table cells are left out, since a wrapped comment line or a cell often opens with a number. Level `suggestion`.

### `ONE.Thousands`

Flags a number of five or more digits with no thousands separator. Quoted codes pass. Level `suggestion`.

The number and currency rules come from `writing.md` ("Numbers and units", "Currency"), which governs story text. In a code repository they meet codes, parameters and units, so they ship as suggestions.

## Decisions where the sources disagree

- Em dashes: the DFO bans them and `writing.md` allows one pair, so each layer has its own `EmDash` rule and `Core` has none.
- Bare "still" and "now": the agent guidance sweeps for both, while dfo-docs checks neither, because tutorials say "Now run". `Core.Still` flags "still" as a suggestion, and `Core.EditRelative` flags "now" only before a verb of change.
- "Rather than": dfo-docs banned it as filler, while the agent guidance treats it as a negation to read again. It moved from `Core.Filler` to `Core.Negation`, a suggestion.
- Contractions: the docs-writing guidance uses them and `writing.md` quotes them, while dfo-docs says nothing. No rule checks them.
- "Donor": the DFO calls a donor a provider, and ONE writes "donors". The swap stays in `DFO.Terms`. A DFO repository that quotes OECD terms, such as the skills' `crs-named-donor-total`, turns `DFO.Terms` off for those files in its `.vale.ini`.
- `each` and `own`: only dfo-docs has these rules, so they stay in `DFO`.

## Measured on the pilot repositories

Alert counts with every rule on and `MinAlertLevel = suggestion`.

`ONEcampaign/oda_reader` at `148170a`, 17 Markdown files and 41 Python files under `README.md`, `docs/` and `src/`, with `Core` and `ONE`:

| Rule                  | Level      | Alerts | Notes                                                                |
| --------------------- | ---------- | -----: | -------------------------------------------------------------------- |
| `Core.Negation`       | suggestion |     92 |                                                                      |
| `Core.Headings`       | warning    |     88 | title-case headings in `docs/` and `src/oda_reader/_cache/README.md` |
| `Core.SentenceLength` | suggestion |     82 |                                                                      |
| `Core.Semicolon`      | warning    |     76 | clauses joined by a semicolon, mostly in docstrings                  |
| `Core.Still`          | suggestion |     56 |                                                                      |
| `Core.Filler`         | warning    |     55 |                                                                      |
| `Core.Spelling`       | warning    |     33 |                                                                      |
| `Core.Colon`          | suggestion |     20 | down from 323 before docstring labels passed                         |
| `Core.Marketing`      | warning    |     19 |                                                                      |
| `Core.EditRelative`   | warning    |     14 |                                                                      |
| `ONE.SmallNumbers`    | suggestion |     10 | all match the rule ("7 days", "4 bytes")                             |
| `Core.Emoji`          | warning    |      5 | `✅` in a cache README                                                 |
| `ONE.Thousands`       | suggestion |      5 | 3 are purpose codes, 2 are "604800 seconds"                          |
| `ONE.NumberStart`     | suggestion |      1 |                                                                      |
| `ONE.SubSaharan`      | warning    |      1 | the OECD region name                                                 |
| `ONE.Currency`        | suggestion |      1 | a quoted column header                                               |
| `ONE.PerCent`         | warning    |      0 | 9 hits on `percent-encode` before the exception                         |

`DevelopmentFinanceObservatory/docs` at `ba6bf8e`, 32 hub pages under `content/hub`, with `Core` and `DFO`: `Core.EditRelative` 2 (inside `DFO.EditRelative = NO` comments, which need the new name `Core.EditRelative`), `Core.Still` 2, `Core.Colon` 1, `Core.Headings` 1, `DFO.Each` 1.
