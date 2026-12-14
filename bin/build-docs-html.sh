#!/bin/sh
# Render the Markdown docs to HTML for local browsing. Links to .md files become
# links to the .html written here, so artifacts.html never opens raw Markdown.
# Mermaid code blocks become inline SVG drawn by mmdc (mermaid-cli).
#
# usage: bin/build-docs-html.sh
set -eu

cd "$(dirname "$0")/.."
LUA=bin/md-links-to-html.lua
MERMAID=bin/mermaid-svg.lua  # needs mmdc (mermaid-cli); without it charts stay as code

pandoc -s --toc -M lang=ja -M title=検索可能PDFとレビューの目次 --lua-filter "$LUA" --lua-filter "$MERMAID" \
  artifacts.md -o artifacts.html
for md in README.md docs/usage.md docs/history.md docs/progress.md docs/epub-plan.md docs/ocr-engines.md data/summer-door-note-candidates.md; do
  pandoc -s --toc -M lang=ja --metadata pagetitle="$(sed -n '1s/^# //p' "$md")" \
    --lua-filter "$LUA" --lua-filter "$MERMAID" "$md" -o "${md%.md}.html"
done
