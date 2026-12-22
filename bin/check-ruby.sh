#!/bin/sh
# Check a book's rubies against the page images with three models and write ruby-claude.tsv:
# index page -> Gemini (agy) -> Sonnet on what is left -> Opus where they differ -> two agreeing win.
# bin/build-epub.sh runs this for a new book. Answers are kept, so a rerun asks only what is missing.
# usage: bin/check-ruby.sh SOURCE.pdf SLUG [--start-page N] [--end-page N]
#   RUBY_CHECK_GEMINI  agy's model name (agy --model with a wrong name lists the valid ones)
set -eu

BIN=$(cd "$(dirname "$0")" && pwd)
DATA_ROOT=${DATA_ROOT:-$(dirname "$BIN")}
export DATA_ROOT
SOURCE=$1
SLUG=$2
shift 2
# Only the page range matters here; build-aozora-text.py's other arguments are dropped.
START=1
END=1000000
while [ $# -gt 0 ]; do
  case $1 in
    --start-page) START=$2; shift ;;
    --start-page=*) START=${1#*=} ;;
    --end-page) END=$2; shift ;;
    --end-page=*) END=${1#*=} ;;
  esac
  shift
done

PY=$DATA_ROOT/.venv-ndl/bin/python
GEMINI=${RUBY_CHECK_GEMINI:-Gemini Hydrogen (Medium)}
# The answers directory claude-ruby-index.py makes from the model name (dir_name).
FIRST=$(printf '%s' "$GEMINI" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9.]\{1,\}/-/g; s/^-*//; s/-*$//')

for c in agy claude; do
  command -v "$c" > /dev/null || { echo "ruby check needs $c" >&2; exit 1; }
done

# claude-ruby-index.py fails while places are unanswered; ask those once more.
ask() {
  "$PY" "$BIN/claude-ruby-index.py" "$SLUG" --batch 31 "$@" ||
    "$PY" "$BIN/claude-ruby-index.py" "$SLUG" --batch 31 "$@"
}

"$PY" "$BIN/build-ruby-index.py" "$DATA_ROOT/work/searchable/$SLUG" \
  "$DATA_ROOT/work/epub/$SLUG/ruby-aligned.tsv" "$DATA_ROOT/review/$SLUG-ruby-index" \
  --source "$SOURCE" --start-page "$START" --end-page "$END" --title "$SLUG ルビの一覧"
echo "[$(date +%T)] ruby check 1/3: $GEMINI"
ask --runner agy --model "$GEMINI" --parts 6
echo "[$(date +%T)] ruby check 2/3: sonnet"
ask --runner claude --model sonnet --confirm-of "$FIRST" --parts 4
echo "[$(date +%T)] ruby check 3/3: opus"
ask --runner claude --model opus --split-of "sonnet,$FIRST" --parts 4
"$PY" "$BIN/claude-ruby-index.py" "$SLUG" --vote "sonnet,$FIRST,opus" --write
