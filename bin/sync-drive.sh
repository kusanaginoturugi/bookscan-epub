#!/bin/sh
# Copy the work of each book and output/ between this machine and Google Drive;
# selected books use model priority, other files use timestamps. Run `pull` before starting work and
# `push` after, so both machines see the files Git cannot hold (book text).
#
# - work/searchable and work/epub, plus the verdict dirs (eval, judge,
#   judge-bench, format-triage). Older study dirs stay local.
# - ocr/ and yomitoku/ go as one ocr.tar.gz / yomitoku.tar.gz per book (thousands
#   of page files, fixed once *.done exists); pull unpacks them for books
#   that have no ocr/ or yomitoku/ here yet. Each archive has a manifest of its
#   contents in work/searchable/.ocr-manifests/SLUG.STAGE.tsv: pull compares
#   manifests and Drive's md5s and downloads only the archives it needs.
#   When the machines hold different OCR generations of a book, the newer one
#   wins: pull replaces an older local ocr/ (and the PDFs made from it), and an
#   older remote archive waits for the next push.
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
      # Same contents give the same bytes, so Drive's md5 can tell archives apart.
      tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner --format=gnu \
        -cf "$t.tar.tmp" -C "$w" "$s" && gzip -n < "$t.tar.tmp" > "$t.tmp" ||
        { rm -f "$t.tar.tmp" "$t.tmp"; exit 1; }
      rm -f "$t.tar.tmp"
      mv "$t.tmp" "$t"
      slug=$(basename "$w")
      "$PY" bin/ocr-archive.py manifest "$t" "$s" "work/searchable/.ocr-manifests/$slug.$s.tsv"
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
  "$PY" bin/ocr-archive.py local work/searchable
  if remote_exists "$REMOTE/work/searchable"; then
    TMP=$(mktemp -d)
    STAGED=$TMP/staged
    trap 'rm -rf "$TMP"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    mkdir "$STAGED" "$TMP/incoming"
    echo "[$(date +%T)] check incoming OCR archives"
    # Manifests and md5s only; an archive is downloaded when this machine lacks it
    # or, for an archive pushed before manifests existed, when its bytes differ.
    if remote_exists "$REMOTE/work/searchable/.ocr-manifests"; then
      rclone copy --stats 0 "$REMOTE/work/searchable/.ocr-manifests" "$TMP/incoming/.ocr-manifests"
    fi
    rclone lsf -R --files-only --format pth --separator "$(printf '\t')" \
      --include '/*/ocr.tar.gz' --include '/*/yomitoku.tar.gz' --include '/.ocr-manifests/*' \
      "$REMOTE/work/searchable" > "$TMP/remote.tsv"
    "$PY" bin/ocr-archive.py plan work/searchable "$TMP/incoming" "$TMP/remote.tsv" "$TMP/wanted"
    if [ -s "$TMP/wanted" ]; then
      echo "[$(date +%T)] download $(wc -l < "$TMP/wanted") OCR archives"
      rclone copy --stats 0 --files-from "$TMP/wanted" "$REMOTE/work/searchable" "$STAGED" "$@"
      while read -r name; do
        m=.ocr-manifests/$(dirname "$name").$(basename "$name" .tar.gz).tsv
        [ ! -e "$TMP/incoming/$m" ] || { mkdir -p "$STAGED/.ocr-manifests"; cp -p "$TMP/incoming/$m" "$STAGED/$m"; }
      done < "$TMP/wanted"
      "$PY" bin/ocr-archive.py verify work/searchable "$STAGED"
      # Install exactly the checked archives, then exclude them from the metadata
      # transfer so it cannot fetch a different generation a second time.
      rclone copy --update --stats 0 "$STAGED" work/searchable
      # Where a newer generation came in, drop the old one's expanded files and the
      # unsynced files made from it (PDFs, *.prev); unpack below expands the new
      # archive and the pipeline remakes the rest. Human verdict TSVs stay.
      while read -r name; do
        cmp -s "$STAGED/$name" "work/searchable/$name" || continue
        w=work/searchable/$(dirname "$name")
        s=$(basename "$name" .tar.gz)
        [ -d "$w/$s" ] || continue
        echo "[$(date +%T)] replace $w/$s with the newer generation"
        rm -rf "${w:?}/$s"
        find "$w" \( -name '*.pdf' -o -name '*.prev' \) -type f -delete
      done < "$TMP/wanted"
    fi
  fi
elif [ "$WAY" = push ]; then
  pack
  [ -n "$DRY" ] || "$PY" bin/ocr-archive.py local work/searchable
fi
for d in $WORK_DIRS; do
  if [ "$d" = searchable ] && [ -n "${STAGED:-}" ]; then
    copy "work/$d" --exclude '*.pdf' --exclude '*.prev' --exclude '/*/ocr/**' \
      --exclude '/*/yomitoku/**' --exclude '/*/.ocr.tmp/**' --exclude '/*/.yomitoku.tmp/**' \
      --exclude '*.tmp' --exclude '/*/ocr.tar.gz' --exclude '/*/yomitoku.tar.gz' \
      --exclude '/.ocr-manifests/**' "$@"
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
