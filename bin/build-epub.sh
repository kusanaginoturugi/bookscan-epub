#!/bin/sh
# Build a vertical EPUB 3 from work/searchable/SLUG/lines.tsv via Aozora Bunko text and AozoraEpub3.
# usage: bin/build-epub.sh SOURCE.pdf SLUG [extra args for build-aozora-text.py]
# With no extra args, the args recorded for SLUG in data/epub-books.tsv are used.
set -eu
UNCHECKED=

BIN=$(cd "$(dirname "$0")" && pwd)
DATA_ROOT=${DATA_ROOT:-$(dirname "$BIN")}
SOURCE=$1
SLUG=$2
shift 2
if [ $# -eq 0 ]; then
  # shellcheck disable=SC2046
  set -- $(awk -F'\t' -v s="$SLUG" '$2 == s { print $3 }' "$BIN/../data/epub-books.tsv")
fi

PY=$DATA_ROOT/.venv-ndl/bin/python
WORK=$DATA_ROOT/work/searchable/$SLUG
EPUB_WORK=$DATA_ROOT/work/epub/$SLUG
OUT=$DATA_ROOT/output/epub
JAR=$DATA_ROOT/vendor/AozoraEpub3/AozoraEpub3.jar
# AozoraEpub3.jar needs Java 21+ (class file 65); the system default may be older.
if [ -z "${JAVA:-}" ]; then
  JAVA=java
  [ -x /usr/lib/jvm/java-21-openjdk/bin/java ] && JAVA=/usr/lib/jvm/java-21-openjdk/bin/java
fi

[ -e "$WORK/lines.tsv" ] || { echo "missing $WORK/lines.tsv" >&2; exit 1; }
[ -e "$JAR" ] || { echo "missing $JAR" >&2; exit 1; }

TITLE=$(awk -F'\t' -v s="$SOURCE" '$1 == s { print $2 (($3 != "") ? " - " $3 : "") }' \
  "$BIN/../data/bookscan-catalog.tsv")
[ -n "$TITLE" ] || { echo "not in catalog: $SOURCE" >&2; exit 1; }
if [ -f "$DATA_ROOT/output/selected/$TITLE.json" ]; then
  echo "protected edition: $TITLE; build under a separate DATA_ROOT" >&2
  exit 1
fi

mkdir -p "$EPUB_WORK" "$OUT"
TXT=$EPUB_WORK/$TITLE.txt
COVER=$EPUB_WORK/cover.jpg
RUBY=$EPUB_WORK/ruby.tsv
# SKIP_RUBY=1 keeps the ruby.tsv already extracted (rebuilding only the text).
if [ -z "${SKIP_RUBY:-}" ]; then
  echo "[$(date +%T)] extract ruby: $TITLE"
  # The ruby step's LLM needs the GPU: unload what llama-server has loaded and load it
  # again when done (KEEP_MODELS=1 leaves the models alone).
  gpu_models() {
    "$PY" "$BIN/gpu-models.py" "$1" "$EPUB_WORK/gpu-models.tmp" --url http://127.0.0.1:8080/v1 \
      --llm dahara1/gemma-4-12B-it-qat-UD-japanese-imatrix:Q4_K_XL || true
  }
  trap 'gpu_models restore' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  gpu_models free
  "$PY" "$BIN/extract-ruby.py" "$WORK" "$RUBY" --source "$SOURCE"
  gpu_models restore
  trap - EXIT INT TERM
fi
if [ -e "$RUBY" ]; then
  # Join split ruby blocks and fix their bases on the dictionary's readings.
  "$PY" -W ignore "$BIN/align-ruby.py" "$WORK" "$RUBY" "$EPUB_WORK/ruby-aligned.tsv" --source "$SOURCE" \
    --device "$(cat "$WORK/device" 2>/dev/null || echo cpu)"
  RUBY=$EPUB_WORK/ruby-aligned.tsv
  # A new book's rubies (nobody has decided any yet) are checked against the page images by
  # models. RUBY_CHECK=1 checks any book, SKIP_RUBY_CHECK=1 none; a failed check leaves the
  # ePub with the machine's rubies.
  if [ -z "${SKIP_RUBY_CHECK:-}" ] && { [ -n "${RUBY_CHECK:-}" ] || { [ -z "${SKIP_RUBY:-}" ] &&
      [ ! -e "$EPUB_WORK/ruby-claude.tsv" ] && [ ! -e "$EPUB_WORK/ruby-human.tsv" ]; }; }; then
    echo "[$(date +%T)] check ruby: $TITLE"
    "$BIN/check-ruby.sh" "$SOURCE" "$SLUG" "$@" || UNCHECKED=1
  fi
  # Tie a person's (ruby-human.tsv) and the models' (ruby-claude.tsv) rubies to their places.
  "$PY" "$BIN/import-ruby-decisions.py" "$EPUB_WORK"
  set -- --ruby "$RUBY" --ruby-decisions "$EPUB_WORK/ruby-decisions.tsv" "$@"
fi

echo "[$(date +%T)] build aozora text: $TITLE"
"$PY" "$BIN/build-aozora-text.py" "$WORK" "$TXT" --source "$SOURCE" --cover-out "$COVER" "$@"

# AozoraEpub3's XHTML templates set only xml:lang; add lang="ja" too so readers that check
# only lang pick Japanese glyphs over Chinese ones. vendor/ is untracked, so patch on each build.
for vm in "$DATA_ROOT"/vendor/AozoraEpub3/template/item/xhtml/*.vm; do
  grep -qE '^ ?xml:lang="ja"$' "$vm" && sed -i -E 's/^( ?)xml:lang="ja"$/\1lang="ja" xml:lang="ja"/' "$vm" || true
done

# Image-only pages are horizontal, but a reader that forces html and body vertical (yomikake)
# leaves the image's max-width:100% without a width to refer to, and its left edge is cut off.
# Set the direction on .main too, so the image always fits the page's width. (Some image
# pages have no p-image class, only .hltr; .main.vrtl is a centred page of vertical text.)
CSS=$DATA_ROOT/vendor/AozoraEpub3/template/item/style/book-style.css
if [ -e "$CSS" ] && ! grep -q 'bookscan-epub: image pages' "$CSS"; then
  cat >> "$CSS" <<'EOF'

/* bookscan-epub: image pages stay horizontal and fit the page */
body.p-image .main,
.hltr .main:not(.vrtl) {
  -webkit-writing-mode: horizontal-tb;
  -epub-writing-mode:   horizontal-tb;
  writing-mode:         horizontal-tb;
}
body.p-image .fit,
.hltr .fit {
  max-height: 100vh;
}
EOF
fi

echo "[$(date +%T)] run AozoraEpub3"
(
  cd "$DATA_ROOT/vendor/AozoraEpub3"
  "$JAVA" -cp AozoraEpub3.jar AozoraEpub3 -enc UTF-8 -i "$BIN/../data/aozoraepub3.ini" -c "$COVER" -of -d "$OUT" "$TXT"
)
echo "[$(date +%T)] done: $OUT/$TITLE.epub"
[ -z "${UNCHECKED:-}" ] ||
  echo "warning: ruby check did not finish; rubies are the machine's. Run again with RUBY_CHECK=1 SKIP_RUBY=1" >&2
