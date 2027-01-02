#!/usr/bin/env bash
# Start llama-server with Qwen3.5-4B instead of Qwen4-35B (~2.7 GB VRAM, cold start ~5 s) for prompt_gate and project_map.
# Layout produced by scripts/download-small.sh. CTX / GPU_LAYERS / NO_MMPROJ set by the hook for Qwen4 are ignored.
set -euo pipefail
SMALL_HOME="${SMALL_HOME:-$HOME/qwen-small}"
LLAMA="${LLAMA_DIR:-$SMALL_HOME/llama-b13146}"
export LD_LIBRARY_PATH="${CUDART_DIR:-$SMALL_HOME/cudart-llama-b13146-bin-ubuntu-cuda-12.8-x64}:$LLAMA:${LD_LIBRARY_PATH:-}"
# LoRA for prompt_gate (scripts/download-small.sh). The default LOGIT_BIAS is its threshold correction; set your own for another adapter.
LORA=()
if [ -f "$SMALL_HOME/gate-lora.gguf" ]; then
  LORA=(--lora "$SMALL_HOME/gate-lora.gguf")
  LORA+=(--logit-bias "${LOGIT_BIAS:-19969+1.6}")
fi
exec "$LLAMA/llama-server" -m "$SMALL_HOME/Qwen3.5-4B-Q4_K_M.gguf" "${LORA[@]}" \
  --alias argus-local --host 127.0.0.1 --port "${MODEL_PORT:-${QWEN_PORT:-18742}}" --offline --no-webui --jinja \
  -c 4096 -np 1 -ngl "${SMALL_GPU_LAYERS:-28}" -ub 128 -b 512 --fit off -fa on
