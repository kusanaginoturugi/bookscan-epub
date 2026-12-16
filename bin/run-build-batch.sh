#!/bin/sh
# Build every todo row of data/build-assignments.tsv assigned to this machine, one book at a time.
# usage: bin/run-build-batch.sh [PHASE...]    (default: all phases, in order)
#   WAIT_SLUG=SLUG   first wait until another run of SLUG ends (its usage-report.md unchanged for 10 min,
#                    or nothing under work/*/SLUG changed for 60 min)
#   TIMEOUT=4h       wall-clock limit per book
#   MACHINE=NAME     this machine's name in the TSV (default: hostname)
#   touch work/batch/STOP to stop before the next book.
# Earlier work/searchable/SLUG and work/epub/SLUG are moved to work/batch/prev/ so every book starts fresh.
# Each agent runs non-interactively (BATCH=1 bin/run-build-prompt.sh). The result of each book goes to
# work/batch/results.tsv and its log to work/batch/ORDER.log; the status column of the TSV is updated.
set -u
cd "$(dirname "$0")/.." || exit 1
. bin/build-bench.sh
host=${MACHINE:-$(cat /etc/hostname 2>/dev/null || uname -n)}
export MACHINE=$host
batch_paths "$host"
if [ -n "${BENCH:-}" ]; then
  [ $# -gt 0 ] || { echo "specify a bench phase" >&2; exit 2; }
  [ -z "${WAIT_SLUG:-}" ] || { echo "WAIT_SLUG only supports normal builds" >&2; exit 2; }
fi
mkdir -p "$dir" || exit 1
timeout=${TIMEOUT:-4h}
log() { echo "$(date '+%F %T') $*" | tee -a "$dir/batch.log"; }

set_status() {  # ORDER STATUS NOTE
  awk -F'\t' -v OFS='\t' -v o="$1" -v s="$2" -v n="$3" '!/^#/ && $1 == o { $11 = s; $13 = n } 1' "$tsv" > "$dir/tsv.tmp" &&
    cat "$dir/tsv.tmp" > "$tsv" && rm -f "$dir/tsv.tmp"
}

quiet_for() {  # MINUTES PATH...: true if no file under PATHs changed in MINUTES
  m=$1; shift
  [ -z "$(find "$@" -newermt "-$m minutes" -print -quit 2>/dev/null)" ]
}

if [ -n "${WAIT_SLUG:-}" ]; then
  log "waiting for $WAIT_SLUG to finish"
  while :; do
    r=work/epub/$WAIT_SLUG/usage-report.md
    if [ -f "$r" ] && quiet_for 10 "$r" "work/epub/$WAIT_SLUG/build-result.txt"; then break; fi
    if quiet_for 60 "work/searchable/$WAIT_SLUG" "work/epub/$WAIT_SLUG"; then log "$WAIT_SLUG idle for 60 min"; break; fi
    sleep 60
  done
  log "$WAIT_SLUG finished"
fi

[ -f "$dir/results.tsv" ] || printf 'order\tmodel\teffort\tslug\tstart\tend\texit\tresult\tdetail\n' > "$dir/results.tsv"
phases=${*:-0 1 2}
for phase in $phases; do
  for order in $(awk -F'\t' -v h="$host" -v p="$phase" '!/^#/ && $2 == p && $3 == h && $11 == "todo" { print $1 }' "$tsv"); do
    if [ -e "$dir/STOP" ]; then log "STOP found, quitting"; exit 0; fi
    row=$(awk -F'\t' -v o="$order" '!/^#/ && $1 == o' "$tsv")
    model=$(echo "$row" | cut -f5); effort=$(echo "$row" | cut -f6); slug=$(echo "$row" | cut -f8)
    root=. run_dir=$dir
    if [ -n "${BENCH:-}" ]; then
      bench_root "$host" "$model" "$effort" "$slug"
      root=$DATA_ROOT run_dir=$DATA_ROOT/batch
    fi
    result_file=$root/work/epub/$slug/build-result.txt
    for kind in searchable epub; do
      d=$root/work/$kind/$slug
      if [ -e "$d" ]; then
        prev=$run_dir/prev/$(date +%Y%m%d-%H%M%S)/work/$kind
        mkdir -p "$prev" && mv "$d" "$prev/" || exit 1
        log "moved $d to $prev/"
      fi
    done
    set_status "$order" running "batch $(date '+%F %T')"
    start=$(date '+%F %T'); log "start $order $model $effort $slug"
    BATCH=1 timeout --kill-after=5m "$timeout" bin/run-build-prompt.sh "$order" < /dev/null > "$run_dir/$order.log" 2>&1
    code=$?; end=$(date '+%F %T')
    if [ "$code" = 124 ] || [ "$code" = 137 ]; then result="timeout"; detail="stopped after $timeout"
    elif [ -n "${BENCH:-}" ] && [ "$code" != 0 ]; then result=failure; detail="agent exited with $code"
    elif [ -f "$result_file" ]; then result=$(sed -n 1p "$result_file"); detail=$(sed -n 2p "$result_file")
    else result=no-result; detail="agent exited without build-result.txt"; fi
    if [ -n "${BENCH:-}" ] && [ "$result" = success ]; then
      if ! python3 bin/book-editions.py select "$tsv" "$order" "$root" >> "$run_dir/$order.log" 2>&1; then
        result=selection-failed
        detail="check $run_dir/$order.log"
      fi
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$order" "$model" "$effort" "$slug" "$start" "$end" "$code" "$result" "$detail" >> "$dir/results.tsv"
    if [ "$result" = success ]; then set_status "$order" "done" "batch $start - $end"
    else set_status "$order" stopped "batch $result (exit $code): $detail"; fi
    log "end $order exit=$code result=$result"
  done
done
log "batch finished"
