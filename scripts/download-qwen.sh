#!/usr/bin/env bash
# Download Qwen4-35B-A3B (pinned revision) + llama.cpp b13146 (CUDA 12.8, Linux x64). ~57 GB, resumable.
set -euo pipefail
DEST="${QWEN_HOME:-$HOME/qwen4}"; mkdir -p "$DEST"; cd "$DEST"
REV=5ad37d0645bfce69cab202c1077fad1243e25bed
HF="https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/$REV"
GH="https://github.com/ggml-org/llama.cpp/releases/download/b13146"
get() { # url out sha256
  if [ ! -f "$2" ]; then curl -L -C - --fail -o "$2.part" "$1" && mv "$2.part" "$2"; fi
  if [ -n "${3:-}" ]; then echo "$3  $2" | sha256sum -c -; fi
}
get "$HF/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf" model-00001-of-00002.gguf 6c9edd5ee7913f23bb57160408b0f9c7acf9d92354b84dcaba7bdbc0a0e5b033
# the n-gram table is loaded by llama.cpp as part 2 of the split model, hence the rename
get "$HF/ngram/Qwen4-35B-A3B-ngram-BF16.gguf" model-00002-of-00002.gguf 7acac59cc1bc60d702b85cb99bee81f9912a011b91e6051f836af5d45f70ad49
get "$HF/mmproj-Qwen4-35B-A3B-BF16.gguf" mmproj.gguf 93d26db1c905ea7fe0635cd85ff7622c477b94dc5d6fbe3f9926a14ad123d69a
for pair in "llama-b13146-bin-ubuntu-cuda-12.8-x64:llama-b13146" "cudart-llama-b13146-bin-ubuntu-cuda-12.8-x64:cudart-llama-b13146-bin-ubuntu-cuda-12.8-x64"; do
  asset="${pair%%:*}"; dir="${pair##*:}"
  [ -d "$dir" ] || { curl -L --fail -o "$asset.tar.gz" "$GH/$asset.tar.gz" && tar xzf "$asset.tar.gz" && rm "$asset.tar.gz"; }
done
ls -d */ ; echo "done. start: $(dirname "$0")/start-qwen.sh"
