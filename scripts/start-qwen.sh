#!/usr/bin/env bash
# Start llama-server with Qwen4-35B-A3B (IQ3_XXS) + vision. Run by hand (hooks/prompt_gate.py talks to it on 127.0.0.1:18742).
# Layout produced by scripts/download-qwen.sh. Override with env vars.
set -euo pipefail
QWEN_HOME="${QWEN_HOME:-$HOME/qwen4}"
LLAMA="${LLAMA_DIR:-$QWEN_HOME/llama-b13146}"
export LD_LIBRARY_PATH="${CUDART_DIR:-$QWEN_HOME/cudart-llama-b13146-bin-ubuntu-cuda-12.8-x64}:$LLAMA:${LD_LIBRARY_PATH:-}"
# NO_MMPROJ=1 skips the vision projector (prompt_gate is text only: faster start, less memory). prompt_gate also sets CTX=16384.
MM=(--mmproj "$QWEN_HOME/mmproj.gguf" --no-mmproj-offload)
[ "${NO_MMPROJ:-0}" = 1 ] && MM=()
exec "$LLAMA/llama-server" \
  -m "$QWEN_HOME/model-00001-of-00002.gguf" "${MM[@]}" \
  --alias qwen4-local --host 127.0.0.1 --port "${QWEN_PORT:-18742}" --offline --no-webui --jinja \
  --reasoning-format deepseek \
  --chat-template-kwargs '{"reasoning_effort":"high","preserve_thinking":true}' \
  --reasoning-budget "${REASONING_BUDGET:-4096}" \
  --reasoning-budget-message $'\n\nI have thought enough. Final answer now.\n' \
  -c "${CTX:-65536}" --cache-ram 2048 -np 1 -fa on -ctk q8_0 -ctv q8_0 \
  --fit on --fit-target 1024 -b 512 -ub 256 -t "${THREADS:-8}" \
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0
