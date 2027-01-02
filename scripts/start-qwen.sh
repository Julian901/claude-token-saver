#!/usr/bin/env bash
# Start llama-server with Qwen4-35B-A3B (IQ3_XXS) + vision. Run by hand (hooks/prompt_gate.py talks to it on 127.0.0.1:18742).
# If 18742 is taken and MODEL_PORT is not set, any free port is used (see the "listening on" log line).
# Layout produced by scripts/download-qwen.sh. Override with env vars.
set -euo pipefail
QWEN_HOME="${QWEN_HOME:-$HOME/qwen4}"
LLAMA="${LLAMA_DIR:-$QWEN_HOME/llama-b13146}"
export LD_LIBRARY_PATH="${CUDART_DIR:-$QWEN_HOME/cudart-llama-b13146-bin-ubuntu-cuda-12.8-x64}:$LLAMA:${LD_LIBRARY_PATH:-}"
# NO_MMPROJ=1 skips the vision projector (prompt_gate is text only: faster start, less memory). prompt_gate also sets CTX=16384.
MM=(--mmproj "$QWEN_HOME/mmproj.gguf" --no-mmproj-offload)
[ "${NO_MMPROJ:-0}" = 1 ] && MM=()
# GPU_LAYERS=N keeps only N layers on the GPU (prompt_gate sets 8: ~3 GB); unset = take all free memory but 1 GB.
FIT=(--fit on --fit-target 1024)
[ -n "${GPU_LAYERS:-}" ] && FIT=(--fit off -ngl "$GPU_LAYERS")
PORT="${MODEL_PORT:-${QWEN_PORT:-$(python3 -c '
import socket
for want in (18742, 0):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", want))
    except OSError:
        continue
    print(s.getsockname()[1])
    break
')}"
exec "$LLAMA/llama-server" \
  -m "$QWEN_HOME/model-00001-of-00002.gguf" "${MM[@]}" \
  --alias argus-local --host 127.0.0.1 --port "$PORT" --offline --no-webui --jinja \
  --reasoning-format deepseek \
  --chat-template-kwargs '{"reasoning_effort":"high","preserve_thinking":true}' \
  --reasoning-budget "${REASONING_BUDGET:-4096}" \
  --reasoning-budget-message $'\n\nI have thought enough. Final answer now.\n' \
  -c "${CTX:-65536}" --cache-ram 2048 -np 1 -fa on -ctk q8_0 -ctv q8_0 \
  "${FIT[@]}" -b 512 -ub 256 -t "${THREADS:-8}" \
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0
