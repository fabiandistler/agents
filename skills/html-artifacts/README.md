# HTML Artifacts: example pages

This README is for people browsing the repository who want to see what the
`html-artifacts` skill produces. Agents read [SKILL.md](SKILL.md) and
[references/matching-your-style.md](references/matching-your-style.md); they do
not load this file or the examples.

Each page in [examples/](examples/) shows one kind of page from the list
[Rules per kind of page](SKILL.md#rules-per-kind-of-page). Every page is a
single self-contained HTML file: no network requests, no build step. All of
them use the default look from `references/matching-your-style.md`.

## Viewing the examples

GitHub shows an `.html` file as source code. To see the page, open the file in
a browser from a local clone (`xdg-open` on Linux, `open` on macOS), or
download it with the *Download raw file* button and open the download.

## The examples

| Example page | Kind of page | What it shows |
| --- | --- | --- |
| [exploration-and-planning.html](examples/exploration-and-planning.html) | Options side by side | Three options in columns with the same structure, a pro/con table and metrics each, and a recommendation |
| [code-review-and-pr.html](examples/code-review-and-pr.html) | Diff, review or PR writeup | An annotated diff: margin notes pinned to lines, severity tags, jump links, collapsible files |
| [design-and-prototypes.html](examples/design-and-prototypes.html) | Animation prototype | An animation prototype: sliders, an easing-curve graph, replay, and live CSS to copy |
| [diagrams-and-illustrations.html](examples/diagrams-and-illustrations.html) | Diagram | A hand-placed SVG flowchart with a highlighted happy path, a legend, click-to-expand details, and Copy SVG |
| [reports-and-research.html](examples/reports-and-research.html) | Explainer, report or post-mortem | A post-mortem: impact summary, minute-by-minute timeline with log excerpts, root cause, action items with owners |
| [decks.html](examples/decks.html) | Deck | A 16:9 slide deck: arrow keys, buttons and swipe, slide counter, fullscreen, presenter notes, light/dark switch |
| [custom-editors.html](examples/custom-editors.html) | Board or other editor | A triage board: drag or keyboard moves, a capacity warning, saved state, export as markdown or JSON |

One kind can cover several shapes (*Explainer, report or post-mortem*, for
example); the example shows one of them.

## The examples are illustrations, not specifications

The examples are written by hand and are not generated from `SKILL.md` or
checked against it. When a rule changes, its example may lag behind. Where the
two disagree, `SKILL.md` wins. All names, numbers and events in the examples
are made up.

## Credits

Adapted from [dogum/html-artifacts](https://github.com/dogum/html-artifacts)
(Apache-2.0), which builds on Thariq Shihipar's essay *The Unreasonable
Effectiveness of HTML*. This version modifies the frontmatter, uses
agent-neutral instructions, adds hand-offs to neighboring skills, and replaces
seven reference pages with one line of rules per kind of page.
