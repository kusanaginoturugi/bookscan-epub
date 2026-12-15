#!/bin/sh
# Start (or stop) the Stockmark-OCR server for bin/stockmark-read.py: vLLM in
# Docker, as the model card runs it, on 127.0.0.1:8000. It takes about 6GB of
# VRAM (--gpu-memory-utilization of a 12GB card); stop it before the local LLM
# of the バ/パ and judge steps needs the GPU.
#
# usage: bin/stockmark-server.sh [stop]
#   STOCKMARK_GPU_UTIL  share of the GPU's memory for vLLM (default 0.5)
set -eu
NAME=stockmark-ocr
if [ "${1:-}" = stop ]; then
  docker stop "${2:-$NAME}" > /dev/null 2>&1 || true
  exit 0
fi
if ! docker ps -q -f name="^$NAME$" | grep -q .; then
  CONTAINER=$(docker run -d --rm --name "$NAME" --gpus all --ipc=host -p 127.0.0.1:8000:8000 \
    -v "$HOME/.cache/huggingface:/root/.cache/huggingface" vllm/vllm-openai:v0.26.0 \
    stockmark/Stockmark-OCR --served-model-name Stockmark-OCR --dtype bfloat16 \
    --max-model-len 16384 --gpu-memory-utilization "${STOCKMARK_GPU_UTIL:-0.5}" --max-num-seqs 8 \
    --limit-mm-per-prompt '{"image": 1, "video": 0}')
  # Only the caller that actually created this container owns its cleanup.
  [ -z "${STOCKMARK_OWNER_FILE:-}" ] || printf '%s\n' "$CONTAINER" > "$STOCKMARK_OWNER_FILE"
fi
i=0
until curl -sf -m 5 http://127.0.0.1:8000/v1/models > /dev/null; do
  docker ps -q -f name="^$NAME$" | grep -q . || { echo "stockmark-ocr exited; see docker logs" >&2; exit 1; }
  i=$((i + 1)); [ "$i" -lt 600 ] || { echo "stockmark-ocr not ready after 10 minutes" >&2; exit 1; }
  sleep 1
done
echo "Stockmark-OCR ready at http://127.0.0.1:8000/v1"
