#!/bin/sh
# Build one searchable PDF:
# prepare (background cleanup + deskew, angles saved) -> NDLOCR-Lite on the
# unrotated original -> margin re-recognition -> YomiToku -> Stockmark-OCR ->
# バ/パ pairs settled by word-crop margins, the local LLM for pairs the image
# leaves open, and the human choices (review page), plus the hiragana バ行/パ行
# kana Stockmark-OCR reads otherwise, settled by image and LLM -> remaining
# NDLOCR-Lite/YomiToku disagreements judged by a local LLM and the human
# verdicts (review page) -> text layer rotated with each deskewed page
# (margin30, --min-height 400, --fix-dashes, --fix-brackets, voicing glossary,
# LLM/human corrections, optional char map) -> finalize -> the same voicing,
# judge and text layer steps without any human input (WORK/machine/, to score
# machine processing alone) -> a proofreading sample of 200 body lines (review
# page; with WORK/proofread-human.tsv every stage is scored).
#
# OCR, margin and YomiToku are skipped when done. The voicing, judge and text
# layer steps rerun when their inputs change (content hash, not file times);
# a finished PDF that would change is overwritten.
# After reviewing, save the page TSVs as WORK/voicing-human.tsv and
# WORK/judge-human.tsv and run again. Review voicing before judge: a new
# glossary changes the text the judge's verdicts were made on.
#
# usage: bin/build-searchable-book.sh SOURCE.pdf SLUG [GLOSSARY.tsv]
#   GLOSSARY   older LLM glossary: use it for --fix-variants and skip the voicing
#              and judge steps (the final gets " 辞書補正")
#   DATA_ROOT  checkout holding input/, output/, work/, review/, .venv-ndl, vendor/ (default: repo)
#   MAX_PAGES  trial with the first N pages
#   NDLOCR_DEVICE  cpu (default) or cuda for OCR, margin re-recognition, YomiToku
#              and word crops; cuda needs onnxruntime-gpu[cuda,cudnn] in .venv-ndl
#   YOMITOKU   yomitoku command (default: DATA_ROOT/vendor/.venv-yomitoku/bin/yomitoku)
#   LLM_URL    OpenAI-compatible server (default http://127.0.0.1:8080/v1), LLM_MODEL,
#              JUDGE_PROMPT (v1+v2 default: v1 decides, v2 with context can veto)
#   STOCKMARK_URL  Stockmark-OCR server for the バ/パ step (default http://127.0.0.1:8000/v1).
#              With none running, bin/stockmark-server.sh starts one (Docker, about 6GB of
#              VRAM) and it is stopped once the pages are read, before the LLM needs the GPU
#   SKIP_STOCKMARK=1  leave Stockmark-OCR out of the バ/パ step (any book, any time)
#   SKIP_YOMITOKU=1, SKIP_JUDGE=1  turn those stages off on purpose; without them
#              a missing YomiToku or LLM stops the build. YomiToku off also turns
#              the judge off; judge off also keeps the LLM out of the バ/パ step. A book keeps the stages it was started with.
#   VOCAB_FROM  comma-separated SLUGs of finished books of the same series: their
#              katakana words (3+ characters, 2+ times) help the judge's book-word rule
#   WORK/char-map.tsv  (from, to) characters this book prints differently, e.g. 掴 摑
#   WORK/punctuation.txt  the comma and period the book prints, e.g. ，． (horizontal
#              technical books); OCR commas and periods next to Japanese text become
#              these, and the judge does not ask about comma or period forms
#   WORK/skip-pages.txt  pages left out of both reviews, e.g. 312-322 (back-matter
#              catalogs are found automatically; the text layer keeps all pages)
#   KEEP_MODELS=1  do not unload the models loaded in llama-server (they are otherwise
#              unloaded while a stage needs the GPU and loaded again at the end)
#   UPGRADE=1  run the new stages on a work dir made before them (it is otherwise
#              left as it was)
set -eu

BIN=$(cd "$(dirname "$0")" && pwd)
DATA_ROOT=${DATA_ROOT:-$(dirname "$BIN")}
SOURCE=$1
SLUG=$2
GLOSSARY=${3:-}
PY=$DATA_ROOT/.venv-ndl/bin/python
export BOOKSCAN_PDF_DIR=${BOOKSCAN_PDF_DIR:-$DATA_ROOT/input/bookscan-downloads}
export NDLOCR_SRC=${NDLOCR_SRC:-$DATA_ROOT/vendor/ndlocr-lite/src}
WORK=$DATA_ROOT/work/searchable/$SLUG${MAX_PAGES:+-first$MAX_PAGES}
OUT=$DATA_ROOT/output/searchable
mkdir -p "$WORK" "$OUT"

TITLE=$(awk -F'\t' -v s="$SOURCE" '$1 == s { print $2 (($3 != "") ? " - " $3 : "") }' \
  "$BIN/../data/bookscan-catalog.tsv")
[ -n "$TITLE" ] || { echo "not in catalog: $SOURCE" >&2; exit 1; }
if [ -z "${MAX_PAGES:-}$GLOSSARY" ] && [ -f "$DATA_ROOT/output/selected/$TITLE.json" ]; then
  echo "protected edition: $TITLE; build under a separate DATA_ROOT" >&2
  exit 1
fi

ORIGINAL=$BOOKSCAN_PDF_DIR/$SOURCE
SOURCE_KEY=$("$PY" -c 'import hashlib, sys
with open(sys.argv[1], "rb") as f: print(hashlib.file_digest(f, "sha256").hexdigest())' "$ORIGINAL")
if [ -e "$WORK/source.sha256" ] && [ "$(cat "$WORK/source.sha256")" != "$SOURCE_KEY" ]; then
  echo "source PDF changed for $WORK; use a new SLUG to keep OCR and human decisions together" >&2
  exit 1
fi
printf '%s\n' "$SOURCE_KEY" > "$WORK/source.sha256.tmp"
mv "$WORK/source.sha256.tmp" "$WORK/source.sha256"
SANITIZED=$WORK/sanitized.pdf
if [ -n "${MAX_PAGES:-}" ]; then
  ORIGINAL=$WORK/original-head.pdf
  [ -e "$ORIGINAL" ] || "$PY" -c 'import sys
from pypdf import PdfReader, PdfWriter
r = PdfReader(sys.argv[1]); w = PdfWriter()
for p in r.pages[:int(sys.argv[3])]: w.add_page(p)
w.write(sys.argv[2])' "$BOOKSCAN_PDF_DIR/$SOURCE" "$ORIGINAL" "$MAX_PAGES"
  set -- --max-pages "$MAX_PAGES"
else
  set --
fi
# ocr.py names per-page files after the PDF it reads.
OCR_STEM=$(basename "${ORIGINAL%.pdf}")

# CPU and CUDA read about 2% of lines differently, so one book keeps the device
# of its first OCR run. Work started before NDLOCR_DEVICE existed ran on the CPU.
DEVICE=${NDLOCR_DEVICE:-cpu}
if [ -e "$WORK/device" ]; then
  STARTED=$(cat "$WORK/device")
elif [ -e "$WORK/ocr.done" ]; then
  STARTED=cpu
else
  STARTED=$DEVICE
  echo "$DEVICE" > "$WORK/device"
fi
[ "$STARTED" = "$DEVICE" ] || { echo "$WORK was started with NDLOCR_DEVICE=$STARTED" >&2; exit 1; }

LLM_URL=${LLM_URL:-http://127.0.0.1:8080/v1}
LLM_MODEL=${LLM_MODEL:-dahara1/gemma-4-12B-it-qat-UD-japanese-imatrix:Q4_K_XL}
fail() { echo "$*" >&2; exit 1; }
# Models loaded in llama-server leave no room for CUDA OCR, Stockmark-OCR or the judge's
# LLM: each stage that needs the GPU unloads them first, and they are loaded again at the end.
GPU_STATE=$WORK/gpu-models.tmp
free_gpu() {  # [--keep MODEL]
  "$PY" "$BIN/gpu-models.py" free "$GPU_STATE" --url "$LLM_URL" --llm "$LLM_MODEL" "$@" || true
}
STOCKMARK_OWNER_FILE=$WORK/stockmark-owner.tmp
cleanup_stockmark() {
  if [ -s "$STOCKMARK_OWNER_FILE" ]; then
    "$BIN/stockmark-server.sh" stop "$(cat "$STOCKMARK_OWNER_FILE")"
    rm -f "$STOCKMARK_OWNER_FILE"
  fi
}
cleanup() {
  cleanup_stockmark || true
  [ ! -e "$GPU_STATE" ] ||
    "$PY" "$BIN/gpu-models.py" restore "$GPU_STATE" --url "$LLM_URL" --llm "$LLM_MODEL" || true
}

# Stage inputs, required outputs and completion policy are defined in bookscan.pipeline.
stage_state() {
  "$PY" "$BIN/pipeline-state.py" "$1" "$2" --work "$WORK" --bin "$BIN" \
    --review "${REVIEW:-$DATA_ROOT/review/$(basename "$WORK")}" \
    --text "${TEXT:-$WORK/text-unfinalized.pdf}" --final "${FINAL:-$OUT/$TITLE.pdf}" \
    --original "$ORIGINAL" --ndl-src "$NDLOCR_SRC" --glossary "$GLOSSARY" \
    --judge "${USE_JUDGE:-on}" --yomitoku "${USE_YOMITOKU:-on}" --stockmark "$STOCKMARK_ENABLED" \
    --model "$LLM_MODEL" --url "$LLM_URL" --prompt "${JUDGE_PROMPT:-v1+v2}" \
    --series "${VOCAB_FROM:-}" --title "$TITLE"
}
stage_needed() {
  state=$(stage_state needed "$1") || fail "cannot inspect stage $1"
  [ "$state" = run ]
}
STOCKMARK_ENABLED=on
[ -z "${SKIP_STOCKMARK:-}" ] && [ -z "$GLOSSARY" ] || STOCKMARK_ENABLED=off

rm -f "$STOCKMARK_OWNER_FILE"
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "[$(date +%T)] prepare $TITLE"
if stage_needed prepare; then
  "$PY" "$BIN/prepare-trial-pdf.py" "$SOURCE" "$SANITIZED" \
    --angles "$WORK/angles.tsv" "$@" > "$WORK/prepare.log"
  stage_state record prepare
fi
PAGES=$("$PY" -c 'import sys; from pypdf import PdfReader; print(len(PdfReader(sys.argv[1]).pages))' "$SANITIZED")

echo "[$(date +%T)] ocr $PAGES pages"
if stage_needed ocr; then
  [ "$DEVICE" = cpu ] || free_gpu
  mkdir -p "$WORK/ocr"
  "$PY" "$NDLOCR_SRC/ocr.py" --sourcepdf "$ORIGINAL" --output "$WORK/ocr" \
    --pdf-output "$WORK/original-ocr.pdf" --pdf-render-dpi 300 --device "$DEVICE" > "$WORK/ocr.log" 2>&1
  # ocr.py exits 0 even on errors, so count the per-page JSON files.
  FOUND=$(find "$WORK/ocr" -name "${OCR_STEM}_*.json" | wc -l)
  [ "$FOUND" -eq "$PAGES" ] || { echo "OCR wrote $FOUND/$PAGES pages; see $WORK/ocr.log" >&2; exit 1; }
  # Without a usable GPU, ocr.py only warns and falls back to the CPU.
  ! grep -q 'CUDAExecutionProvider が利用できない' "$WORK/ocr.log" ||
    { echo "OCR fell back to the CPU; see $WORK/ocr.log" >&2; exit 1; }
  stage_state record ocr
fi

echo "[$(date +%T)] margin re-recognition"
if stage_needed margin; then
  [ "$DEVICE" = cpu ] || free_gpu
  rm -f "$WORK/margin.tsv"
  "$PY" "$BIN/margin-recognize.py" "$WORK/margin.tsv" --pdf "$ORIGINAL" \
    --ocr-dir "$WORK/ocr" --ocr-stem "$OCR_STEM" --device "$DEVICE" > "$WORK/margin.log" 2>&1 ||
    { echo "margin re-recognition failed; see $WORK/margin.log" >&2; exit 1; }
  stage_state record margin
fi

TEXT=$WORK/text-unfinalized.pdf
LOG=$WORK/rebuild.log
FINAL=$OUT/$TITLE.pdf
[ -z "${MAX_PAGES:-}" ] || FINAL=$WORK/trial-$MAX_PAGES.pdf
if [ -n "$GLOSSARY" ]; then
  TEXT=$WORK/text-unfinalized-glossary.pdf
  LOG=$WORK/rebuild-glossary.log
  FINAL="${FINAL%.pdf} 辞書補正.pdf"
fi

# Work made before the YomiToku/LLM stages has a text layer but no stages file;
# it is left exactly as it was unless UPGRADE=1.
OLDER=
for f in "$WORK"/text-unfinalized*.pdf; do [ ! -e "$f" ] || OLDER=1; done
if [ ! -e "$WORK/stages" ] && [ -n "$OLDER" ] && [ -z "${UPGRADE:-}" ]; then
  echo "[$(date +%T)] older work dir: YomiToku, voicing and judge stages not run (UPGRADE=1 to run them)"
  [ -e "$FINAL" ] || "$PY" "$BIN/finalize-trial-pdf.py" "$SANITIZED" "$TEXT" "$FINAL" --catalog-source "$SOURCE"
  echo "[$(date +%T)] done: $FINAL"
  exit 0
fi

USE_YOMITOKU=on; USE_JUDGE=on
[ -z "${SKIP_YOMITOKU:-}" ] || { USE_YOMITOKU=off; USE_JUDGE=off; }
[ -z "${SKIP_JUDGE:-}" ] || USE_JUDGE=off
STAGES="yomitoku=$USE_YOMITOKU judge=$USE_JUDGE"
if [ -e "$WORK/stages" ]; then
  [ "$(cat "$WORK/stages")" = "$STAGES" ] || fail "$WORK was started with stages: $(cat "$WORK/stages")"
else
  echo "$STAGES" > "$WORK/stages"
fi
YOMITOKU=${YOMITOKU:-$DATA_ROOT/vendor/.venv-yomitoku/bin/yomitoku}
JUDGE_PROMPT=${JUDGE_PROMPT:-v1+v2}
REVIEW=$DATA_ROOT/review/$(basename "$WORK")

if [ "$USE_YOMITOKU" = on ] && stage_needed yomitoku; then
  echo "[$(date +%T)] yomitoku"
  [ -x "$YOMITOKU" ] || fail "YomiToku not found at $YOMITOKU (set YOMITOKU, or SKIP_YOMITOKU=1)"
  [ "$DEVICE" = cpu ] || free_gpu
  mkdir -p "$WORK/yomitoku"
  "$YOMITOKU" "$ORIGINAL" -f json -o "$WORK/yomitoku" -d "$DEVICE" --dpi 300 --ignore_ruby \
    > "$WORK/yomitoku.log" 2>&1 || fail "YomiToku failed; see $WORK/yomitoku.log"
  FOUND=$(find "$WORK/yomitoku" -name '*_p*.json' | wc -l)
  [ "$FOUND" -eq "$PAGES" ] || fail "YomiToku wrote $FOUND/$PAGES pages; see $WORK/yomitoku.log"
  stage_state record yomitoku
fi
YOMI_ARGS=
[ "$USE_YOMITOKU" = off ] || YOMI_ARGS="--yomitoku-dir $WORK/yomitoku"

# Stockmark-OCR: a third reading whose バ/パ disagreements become candidates.
# Its own text never goes in (it rewrites wording and modernizes old kanji).
STOCKMARK_URL=${STOCKMARK_URL:-http://127.0.0.1:8000/v1}
STOCK_ARGS=
if [ -z "${SKIP_STOCKMARK:-}" ] && [ -z "$GLOSSARY" ]; then
  if stage_needed stockmark; then
    echo "[$(date +%T)] stockmark"
    # With no server running, start one here and stop it after reading: it
    # and the local LLM do not fit on a 12GB card together.
    if ! curl -sf -m 10 "$STOCKMARK_URL/models" > /dev/null; then
      # The EXIT trap also covers startup: readiness failure may leave a container up.
      export STOCKMARK_OWNER_FILE
      free_gpu
      "$BIN/stockmark-server.sh" > "$WORK/stockmark.log" 2>&1 ||
        fail "no Stockmark-OCR server at $STOCKMARK_URL and bin/stockmark-server.sh failed (set STOCKMARK_URL, or SKIP_STOCKMARK=1)"
      STOCKMARK_STARTED=1
    fi
    "$PY" "$BIN/stockmark-read.py" "$ORIGINAL" "$WORK/stockmark" --url "$STOCKMARK_URL/chat/completions" \
      >> "$WORK/stockmark.log" 2>&1 || fail "Stockmark-OCR failed; see $WORK/stockmark.log"
    if [ -n "${STOCKMARK_STARTED:-}" ]; then
      cleanup_stockmark
    fi
    stage_state record stockmark
  fi
  STOCK_ARGS="--stockmark-dir $WORK/stockmark"
fi

# The margin re-read skips a clause now and then: put back what another engine also read there.
if [ "$USE_YOMITOKU" = on ]; then
  echo "[$(date +%T)] restore dropped text"
  "$PY" "$BIN/restore-dropped-text.py" "$WORK" > "$WORK/restore.log" ||
    fail "restoring dropped text failed; see $WORK/restore.log"
  grep '^restored lines' "$WORK/restore.log"
fi

# Back-matter catalogs are left out of both reviews (detected, plus WORK/skip-pages.txt).
SKIP_ARGS=--skip-catalog
[ ! -e "$WORK/skip-pages.txt" ] || SKIP_ARGS="$SKIP_ARGS --skip-pages $(tr -d ' \n' < "$WORK/skip-pages.txt")"

# バ/パ: word-crop margins decide pairs, the LLM (with the judge stage on)
# the pairs no place decides by image; human choices win.
VOICING_GLOSSARY=${GLOSSARY:-$WORK/voicing-glossary.tsv}
if [ -z "$GLOSSARY" ]; then
  VOICING_LLM=
  [ "$USE_JUDGE" = off ] ||
    VOICING_LLM="--llm-url $LLM_URL/chat/completions --llm-model $LLM_MODEL --llm-history $WORK/voicing-llm.tsv"
  if stage_needed voicing; then
    echo "[$(date +%T)] voicing"
    [ -z "$VOICING_LLM" ] || curl -sf -m 10 "$LLM_URL/models" > /dev/null ||
      fail "no LLM server at $LLM_URL (start llama-server, set LLM_URL, or SKIP_JUDGE=1)"
    [ "$DEVICE" = cpu ] && [ -z "$VOICING_LLM" ] || free_gpu
    # shellcheck disable=SC2086
    "$PY" "$BIN/build-voicing-review.py" "$ORIGINAL" "$WORK/ocr" "$REVIEW-voicing" --ocr-stem "$OCR_STEM" \
      --recognized "$WORK/margin.tsv" $YOMI_ARGS $STOCK_ARGS $SKIP_ARGS --auto-crop --device "$DEVICE" $VOICING_LLM \
      --human "$WORK/voicing-human.tsv" --glossary-out "$VOICING_GLOSSARY" \
      --corrections-out "$WORK/voicing-corrections.tsv" --machine-out "$WORK/machine" \
      --title "$TITLE 濁点・半濁点レビュー" > "$WORK/voicing.log" 2>&1 ||
      fail "voicing step failed; see $WORK/voicing.log"
    stage_state record voicing
  fi
  grep -E '^[0-9]+組|^corrections:|^warning:|^Stockmark' "$WORK/voicing.log" || true
fi

if [ -n "${VOCAB_FROM:-}" ]; then
  # Katakana words of reviewed books in the series, from their text layers.
  echo "$VOCAB_FROM" | tr ',' '\n' | while read -r slug; do
    echo "$DATA_ROOT/work/searchable/$slug/text-unfinalized.pdf"
  done | "$PY" -c 'import re, sys, collections
from pypdf import PdfReader
counts = collections.Counter()
for path in sys.stdin.read().split():
    for page in PdfReader(path).pages:
        counts.update(re.findall(r"[ァ-ヺー]{3,}", page.extract_text() or ""))
print("word\tcount")
for word, n in counts.most_common():
    if n >= 2:
        print(f"{word}\t{n}")' > "$WORK/vocabulary.tsv" || fail "could not read VOCAB_FROM books"
fi
VOCAB_ARGS=
[ ! -e "$WORK/vocabulary.tsv" ] || VOCAB_ARGS="--vocabulary $WORK/vocabulary.tsv"
# Verdicts a person made inside katakana words of the earlier books apply here too.
for slug in $(echo "${VOCAB_FROM:-}" | tr ',' ' '); do
  VOCAB_ARGS="$VOCAB_ARGS --series $DATA_ROOT/work/searchable/$slug"
done
WORD_ARGS=
[ ! -e "$WORK/voicing-corrections.tsv" ] || [ -n "$GLOSSARY" ] || WORD_ARGS="--word-corrections $WORK/voicing-corrections.tsv"

# Remaining disagreements: a local LLM decides, human verdicts win.
CORRECTIONS=
if [ "$USE_JUDGE" = on ] && [ -z "$GLOSSARY" ]; then
  CORRECTIONS=$WORK/judge/corrections.tsv
  OVR_ARGS=
  [ ! -e "$WORK/overrides.tsv" ] || OVR_ARGS="--overrides $WORK/overrides.tsv"
  PUNCT_ARGS=
  [ ! -e "$WORK/punctuation.txt" ] || PUNCT_ARGS="--punctuation $WORK/punctuation.txt"
  if stage_needed judge; then
    echo "[$(date +%T)] judge"
    curl -sf -m 10 "$LLM_URL/models" > /dev/null ||
      fail "no LLM server at $LLM_URL (start llama-server, set LLM_URL, or SKIP_JUDGE=1)"
    free_gpu --keep "$LLM_MODEL"
    "$PY" "$BIN/judge-ocr-disagreements.py" "$ORIGINAL" "$WORK/ocr" "$WORK/yomitoku" "$WORK/judge" \
      "$REVIEW-judge" --ocr-stem "$OCR_STEM" --recognized "$WORK/margin.tsv" \
      --glossary "$VOICING_GLOSSARY" --human "$WORK/judge-human.tsv" $SKIP_ARGS $WORD_ARGS $VOCAB_ARGS $OVR_ARGS $PUNCT_ARGS \
      --diacritic-margins "$WORK/judge/diacritic-margins.tsv" \
      --tcy-markers "$WORK/judge/tcy-markers.tsv" \
      --url "$LLM_URL/chat/completions" --model "$LLM_MODEL" --prompt "$JUDGE_PROMPT" \
      --title "$TITLE LLM判断のレビュー" \
      > "$WORK/judge.log" 2>&1 || fail "judge step failed; see $WORK/judge.log"
    stage_state record judge
  fi
  grep -E '^unreviewed' "$WORK/judge.log" || true
fi

set -- --glossary "$VOICING_GLOSSARY" --fix-variants
# shellcheck disable=SC2086
[ -z "$WORD_ARGS" ] || set -- "$@" $WORD_ARGS
[ -z "$CORRECTIONS" ] || set -- "$@" --corrections "$CORRECTIONS"
[ ! -e "$WORK/char-map.tsv" ] || set -- "$@" --char-map "$WORK/char-map.tsv"
[ ! -e "$WORK/punctuation.txt" ] || set -- "$@" --punctuation "$WORK/punctuation.txt"
[ ! -e "$WORK/overrides.tsv" ] || set -- "$@" --overrides "$WORK/overrides.tsv"
echo "[$(date +%T)] text layer"
if stage_needed text; then
  [ ! -e "$TEXT" ] || mv -f "$TEXT" "$TEXT.prev"
  "$PY" "$BIN/rebuild-text-layer.py" "$SANITIZED" "$WORK/ocr" "$TEXT" \
    --ocr-stem "$OCR_STEM" --recognized "$WORK/margin.tsv" --column margin30 \
    --min-height 400 --fix-dashes --fix-brackets --angles "$WORK/angles.tsv" \
    --dump-lines "$WORK/lines.tsv" "$@" > "$LOG"
  cat "$LOG"
  stage_state record text
fi

if stage_needed final; then
  "$PY" "$BIN/finalize-trial-pdf.py" "$SANITIZED" "$TEXT" "$FINAL" --catalog-source "$SOURCE" --replace
  stage_state record final
fi
# Machine processing only: the voicing step's choices without the person's,
# the judge without verdicts (its LLM answers come from the same history) and
# the text layer without the char map, WORK/punctuation.txt, the series data or
# WORK/skip-pages.txt.
# Only the per-line readings are kept, to score them on the proofread lines.
M=$WORK/machine
if [ -z "$GLOSSARY" ] && [ -e "$M/voicing-glossary.tsv" ]; then
  set -- --glossary "$M/voicing-glossary.tsv" --fix-variants --word-corrections "$M/voicing-corrections.tsv"
  if [ "$USE_JUDGE" = on ]; then
    if stage_needed machine-judge; then
      echo "[$(date +%T)] judge (machine only)"
      free_gpu --keep "$LLM_MODEL"
      "$PY" "$BIN/judge-ocr-disagreements.py" "$ORIGINAL" "$WORK/ocr" "$WORK/yomitoku" "$M/judge" "$M/judge-review" \
        --ocr-stem "$OCR_STEM" --recognized "$WORK/margin.tsv" --glossary "$M/voicing-glossary.tsv" \
        --word-corrections "$M/voicing-corrections.tsv" --skip-catalog --history "$WORK/judge/history.tsv" \
        --diacritic-margins "$WORK/judge/diacritic-margins.tsv" \
        --tcy-markers "$WORK/judge/tcy-markers.tsv" \
        --no-review --url "$LLM_URL/chat/completions" --model "$LLM_MODEL" --prompt "$JUDGE_PROMPT" \
        > "$M/judge.log" 2>&1 || fail "machine-only judge failed; see $M/judge.log"
      stage_state record machine-judge
    fi
    set -- "$@" --corrections "$M/judge/corrections.tsv"
  fi
  if stage_needed machine-text; then
    echo "[$(date +%T)] text layer (machine only)"
    rm -f "$M/text.pdf"
    "$PY" "$BIN/rebuild-text-layer.py" "$SANITIZED" "$WORK/ocr" "$M/text.pdf" \
      --ocr-stem "$OCR_STEM" --recognized "$WORK/margin.tsv" --column margin30 \
      --min-height 400 --fix-dashes --fix-brackets --angles "$WORK/angles.tsv" \
      --dump-lines "$M/lines.tsv" "$@" > "$M/text.log" || fail "machine-only text layer failed; see $M/text.log"
    rm -f "$M/text.pdf"
    stage_state record machine-text
  fi
fi

# Proofreading sample: 200 random body lines, drawn once and kept (sample.tsv);
# the page is redrawn when the text changes. A saved WORK/proofread-human.tsv
# is scored for every stage, with and without human input.
PROOF=$REVIEW-proofread
if [ -z "$GLOSSARY" ] && stage_needed proofread; then
  echo "[$(date +%T)] proofreading sample"
  set -- --human "$WORK/proofread-human.tsv" --ocr-dir "$WORK/ocr" --ocr-stem "$OCR_STEM"
  [ ! -e "$WORK/skip-pages.txt" ] || set -- "$@" --skip-pages "$(tr -d ' \n' < "$WORK/skip-pages.txt")"
  "$PY" "$BIN/build-proofread-sample.py" "$ORIGINAL" "$WORK/lines.tsv" "$WORK/yomitoku" "$PROOF" "$@" \
    --title "$TITLE 抜き取り検査" > "$WORK/proofread.log" 2>&1 || fail "proofreading sample failed; see $WORK/proofread.log"
  if [ -e "$WORK/proofread-human.tsv" ]; then
    MACHINE_ARGS=
    [ ! -e "$M/lines.tsv" ] || MACHINE_ARGS="--machine-lines $M/lines.tsv"
    # shellcheck disable=SC2086
    "$PY" "$BIN/build-proofread-sample.py" "$ORIGINAL" "$WORK/lines.tsv" "$WORK/yomitoku" "$PROOF" "$@" \
      --score $MACHINE_ARGS > "$WORK/proofread-score.txt" 2>&1 || fail "scoring failed; see $WORK/proofread-score.txt"
  fi
  stage_state record proofread
fi
[ ! -e "$WORK/proofread-score.txt" ] || sed -n '1,/^$/p' "$WORK/proofread-score.txt" | sed '/^$/d'
[ -n "$GLOSSARY" ] || echo "review: $REVIEW-voicing/index.html -> save as $WORK/voicing-human.tsv"
[ "$USE_JUDGE" = off ] || [ -n "$GLOSSARY" ] || echo "review: $REVIEW-judge/index.html -> save as $WORK/judge-human.tsv"
[ -n "$GLOSSARY" ] || echo "review: $PROOF/index.html -> save as $WORK/proofread-human.tsv"
echo "[$(date +%T)] done: $FINAL"
