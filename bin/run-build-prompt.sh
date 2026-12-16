#!/bin/sh
# Start the agent for one row of data/build-assignments.tsv with its prompt file (prompts/NN-*.md).
# usage: bin/run-build-prompt.sh ORDER [extra args for the agent CLI]
#   ORDER is the order column (0a, 0b, 1, 2, ...). Set FORCE=1 to run a row assigned to another machine,
#   or MACHINE=NAME when this machine's hostname is not its name in the TSV.
#   BATCH=1 runs the agent non-interactively with every permission check bypassed (bin/run-build-batch.sh).
set -eu
cd "$(dirname "$0")/.."
[ $# -ge 1 ] || { sed -n '2,4p' "$0"; exit 2; }
order=$1; shift
. bin/build-bench.sh
host=${MACHINE:-$(cat /etc/hostname 2>/dev/null || uname -n)}
batch_paths "$host"
row=$(awk -F'\t' -v o="$order" '!/^#/ && $1 == o' "$tsv")
[ -n "$row" ] || { echo "no row with order $order" >&2; exit 1; }
machine=$(printf '%s\n' "$row" | cut -f3)
agent=$(printf '%s\n' "$row" | cut -f4)
model=$(printf '%s\n' "$row" | cut -f5)
effort=$(printf '%s\n' "$row" | cut -f6)
if [ "$host" != "$machine" ] && [ "${FORCE:-}" != 1 ]; then
  echo "row $order is for $machine, this is $host (FORCE=1 to run anyway)" >&2; exit 1
fi
if [ -n "${BENCH:-}" ]; then
  slug=$(printf '%s\n' "$row" | cut -f8)
  bench_root "$host" "$model" "$effort" "$slug"
  prompt=$DATA_ROOT/batch/$order.md
  bin/make-build-prompts.py --bench-row "$tsv" "$order" > "$prompt"
else
  case $order in *[a-z]) num=$(printf '%03s' "$order" | tr ' ' 0) ;; *) num=$(printf '%02d' "$order") ;; esac
  prompt=$(ls prompts/"$num"-*.md)
fi
[ "$effort" = - ] && effort=
echo "$prompt -> $agent $model ${effort:-default}" >&2
if [ "${BATCH:-}" = 1 ]; then
  case $agent in
    claude) exec claude -p --dangerously-skip-permissions --model "$model" ${effort:+--effort "$effort"} "$@" "$(cat "$prompt")" ;;
    agy) exec agy --dangerously-skip-permissions --model "$model${effort:+-$effort}" "$@" -p "$(cat "$prompt")" ;;
    codex) exec codex exec --dangerously-bypass-approvals-and-sandbox -m "$model" ${effort:+-c model_reasoning_effort="$effort"} "$@" "$(cat "$prompt")" ;;
  esac
else
  case $agent in
    claude) exec claude --model "$model" ${effort:+--effort "$effort"} "$@" "$(cat "$prompt")" ;;
    agy) exec agy --model "$model${effort:+-$effort}" "$@" -i "$(cat "$prompt")" ;;
    codex) exec codex -m "$model" ${effort:+-c model_reasoning_effort="$effort"} "$@" "$(cat "$prompt")" ;;
  esac
fi
echo "unknown agent $agent" >&2; exit 1
