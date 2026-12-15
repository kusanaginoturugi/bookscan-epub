#!/bin/sh
# Start bin/run-build-batch.sh in the background, detached from the terminal, for MACHINE's rows.
# usage: bin/start-batch.sh MACHINE [PHASE...]     e.g. bin/start-batch.sh gallsk   (phases 0 1 2)
#                                                       bin/start-batch.sh gallsk 0 1  (skip phase 2)
#   Extra settings (WAIT_SLUG, TIMEOUT) are passed through the environment.
#   Progress: tail -f work/batch/batch.log    Stop before the next book: touch work/batch/STOP
set -eu
cd "$(dirname "$0")/.."
[ $# -ge 1 ] || { sed -n '2,6p' "$0"; exit 2; }
machine=$1; shift
mkdir -p work/batch
rm -f work/batch/STOP
MACHINE=$machine setsid nohup bin/run-build-batch.sh "$@" > work/batch/nohup.log 2>&1 < /dev/null &
echo "batch for $machine started (pid $!); log: work/batch/batch.log"
