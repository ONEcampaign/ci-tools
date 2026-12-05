# Website copy in TSX

The DFO website keeps its reader-facing copy in `.tsx` components. Two ways to lint that copy were measured on `DevelopmentFinanceObservatory/website` at `57f3ac50` with Vale 3.29.0 and the `DFO` style. The source View is the one to use: it covers every component, reports the source line a pull request changed, and runs in under a second.

## Linting the source

`vale/Prose/styles/config/views/TSXCopy.yml` reads, from each `.tsx` file:

- the text between JSX tags (`jsx_text`)
- the attributes `alt`, `title`, `aria-label`, `aria-description`, `placeholder`, `label`, `description` and `summary`
- the `title`, `description`, `absolute`, `default` and `template` values of a `metadata` object
- strings that start with a capital and run to three or more words, held as object values, ternary or `&&` branches, constants and array items

Other string literals, such as class names, keys and the text of a thrown `Error`, are code and stay out. `TSXCopyAndComments.yml` adds the file's comments, parsed as Markdown.

Results on 278 `.tsx` files:

| Measure                                                            |       Copy only |                     Copy and comments |
| ------------------------------------------------------------------ | --------------: | ------------------------------------: |
| Run time                                                           |           0.2 s |                                 0.4 s |
| Alerts, first version of the View (JSX text, attributes, metadata) |  99 in 49 files |                    1,642 in 224 files |
| Alerts, with sentence-shaped strings added                         | 124 in 60 files |                                       |
| Sampled alerts on code or an identifier                            |         0 of 30 | 1 of 30 (a comment read as a heading) |

Every alert carries the source file, line and column, so reviewdog's `filter_mode: added` comments on the lines a pull request adds. The sentence-shaped string queries added 22 alerts, all in copy such as `'This version of the dataset is no longer available.'` and the share modal's descriptions, with no duplicates and none lost. 94% of the alerts with comments on come from comments. A pull request sees only those on lines it adds.

Seven of the 30 sampled copy alerts raise a question of policy, not of the View: `artifact` (the Library's product noun, which `Core.Spelling` turns into `artefact`) and `StatVar` (which `DFO.Terms` turns into `indicator`). The website decides these by adding the word to its `Local` vocabulary or by changing the copy.

Copy the View still misses: strings built with template literals around expressions, props outside the attribute list (`copyLabel=`), and strings of fewer than three words held in objects.

## Linting the built HTML

`pnpm build` succeeds with no secrets in 32 s and writes 8 HTML files to `.next/server/app`. They cover 6 of the 26 pages. Studio, the Library, the Graph Explorer, sign-in, sharing and every other dynamic page render per request and are absent. Vale finds 51 alerts in 0.05 s, 28 of 30 sampled in copy and 2 from animated headings whose text the markup repeats.

The HTML is minified, so every alert reports line 30, or line 1 for `<title>`. Nothing maps an alert to its source file, so it cannot be filtered to a pull request's changed lines, and a person finds the source by searching `src/` for the quoted text. The built HTML does catch copy assembled from data arrays that the source View reads only in part (the publications page: 8 alerts against 1).

## Choice

Lint the source in the prose workflow, with `View = TSXCopy` for a first rollout and `TSXCopyAndComments` once the team wants comments checked on the lines it touches. Linting the built HTML can run later as a summary in the website's existing build job, where it costs nothing extra, but it cannot gate a pull request.
