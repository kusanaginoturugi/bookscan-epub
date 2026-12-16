#!/bin/sh
# Copy the work of each book and output/ between this machine and Google Drive;
# selected books use model priority, other files use timestamps. Run `pull` before starting work and
# `push` after, so both machines see the files Git cannot hold (book text).
#
# - work/searchable and work/epub, plus the verdict dirs (eval, judge,
#   judge-bench, format-triage). Older study dirs stay local.
# - ocr/ and yomitoku/ go as one ocr.tar.gz / yomitoku.tar.gz per book (thousands
#   of page files, fixed once *.done exists); pull unpacks them for books
#   that have no ocr/ or yomitoku/ here yet.
# - Work PDFs (sanitized, text layers, *.prev) are left out: the pipeline remakes
#   them from the original PDF and ocr/.
# - review/ only with REVIEW=1: it is thousands of images and can be rebuilt.
#
# usage: [REVIEW=1] bin/sync-drive.sh pull|push [rclone options, e.g. --dry-run]
set -eu

cd "$(dirname "$0")/.."
REMOTE=${BOOKSCAN_DRIVE:-gdrive:bookscan-epub}
WORK_DIRS='searchable epub eval judge judge-bench format-triage'
PY=${SYNC_PYTHON:-python3}

case ${1:-} in
  pull|push) WAY=$1; shift ;;
  *) echo "usage: $0 pull|push [rclone options]" >&2; exit 2 ;;
esac
DRY=
STAGED=
for a in "$@"; do case $a in -n|--dry-run) DRY=1 ;; esac; done

remote_exists() {
  rc=0; err=$(rclone lsf --max-depth 1 "$1" 2>&1 > /dev/null) || rc=$?
  [ "$rc" -eq 0 ] || [ "$rc" -eq 3 ] || { printf '%s\n' "$err" >&2; exit "$rc"; }
  [ "$rc" -eq 0 ]
}

copy() {  # copy DIR [rclone options]
  d=$1; shift
  if [ "$WAY" = pull ]; then src=$REMOTE/$d dst=$d; else src=$d dst=$REMOTE/$d; fi
  if [ "$WAY" = pull ]; then
    # Skip a dir Drive does not have yet (rclone exit 3); stop on any other error,
    # such as no network or an expired login, so a stale copy is never pushed.
    remote_exists "$src" || return 0
  else
    [ -d "$src" ] || return 0
  fi
  echo "[$(date +%T)] $WAY $d"
  rclone copy --update --stats-one-line --stats 0 --exclude '__pycache__/**' "$src" "$dst" "$@"
}

# Pack OCR output that is done and newer than its archive.
pack() {
  for w in work/searchable/*/; do
    for s in ocr yomitoku; do
      t=$w$s.tar.gz
      [ -e "$w$s.done" ] && [ -d "$w$s" ] || continue
      [ ! -e "$t" ] || [ "$w$s.done" -nt "$t" ] || continue
      echo "[$(date +%T)] pack $t"
      [ -z "$DRY" ] || continue
      tar -czf "$t.tmp" -C "$w" "$s" || { rm -f "$t.tmp"; exit 1; }
      mv "$t.tmp" "$t"
    done
  done
}

# Existing directories have already been checked against the incoming archives.
unpack() {
  for w in work/searchable/*/; do
    for s in ocr yomitoku; do
      t=$w$s.tar.gz
      [ -e "$t" ] || continue
      [ ! -d "$w$s" ] || continue
      echo "[$(date +%T)] unpack $t"
      [ -z "$DRY" ] || continue
      rm -rf "$w.$s.tmp" && mkdir "$w.$s.tmp"
      tar -xzf "$t" -C "$w.$s.tmp"
      mv "$w.$s.tmp/$s" "$w$s" && rmdir "$w.$s.tmp"
    done
  done
}

if [ "$WAY" = pull ] && [ -z "$DRY" ]; then
  # Stage only archives. A conflict must stop before lines.tsv, keys or done
  # markers are copied; otherwise a build could combine two OCR generations.
  "$PY" bin/ocr-archive.py work/searchable work/searchable
  if remote_exists "$REMOTE/work/searchable"; then
    STAGED=$(mktemp -d)
    trap 'rm -rf "$STAGED"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    echo "[$(date +%T)] check incoming OCR archives"
    rclone copy --stats 0 --include '/*/ocr.tar.gz' --include '/*/yomitoku.tar.gz' \
      "$REMOTE/work/searchable" "$STAGED" "$@"
    "$PY" bin/ocr-archive.py work/searchable "$STAGED"
    # Install exactly the checked archives, then exclude them from the metadata
    # transfer so it cannot fetch a different generation a second time.
    rclone copy --update --stats 0 "$STAGED" work/searchable
  fi
elif [ "$WAY" = push ]; then
  pack
  [ -n "$DRY" ] || "$PY" bin/ocr-archive.py work/searchable work/searchable
fi
for d in $WORK_DIRS; do
  if [ "$d" = searchable ] && [ -n "${STAGED:-}" ]; then
    copy "work/$d" --exclude '*.pdf' --exclude '*.prev' --exclude '/*/ocr/**' \
      --exclude '/*/yomitoku/**' --exclude '/*/.ocr.tmp/**' --exclude '/*/.yomitoku.tmp/**' \
      --exclude '*.tmp' --exclude '/*/ocr.tar.gz' --exclude '/*/yomitoku.tar.gz' "$@"
  else
    copy "work/$d" --exclude '*.pdf' --exclude '*.prev' --exclude '/*/ocr/**' \
      --exclude '/*/yomitoku/**' --exclude '/*/.ocr.tmp/**' --exclude '/*/.yomitoku.tmp/**' --exclude '*.tmp' "$@"
  fi
done
if [ "$WAY" = pull ]; then
  "$PY" bin/book-editions.py sync "$REMOTE/output" output "$@"
elif [ -d output ]; then
  "$PY" bin/book-editions.py sync output "$REMOTE/output" "$@"
fi
[ -z "${REVIEW:-}" ] || copy review "$@"
[ "$WAY" = push ] || unpack
