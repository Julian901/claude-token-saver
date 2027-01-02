#!/usr/bin/env bash
# Download Argus: Qwen3.5-4B Q4_K_M (pinned revision), its LoRA (release argus-v1) + llama.cpp b13146 (CUDA 12.8, Linux x64). ~3.5 GB, resumable.
set -euo pipefail
DEST="${SMALL_HOME:-$HOME/qwen-small}"; mkdir -p "$DEST"; cd "$DEST"
REV=e87f176479d0855a907a41277aca2f8ee7a09523
HF="https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/$REV"
GH="https://github.com/ggml-org/llama.cpp/releases/download/b13146"
M=Qwen3.5-4B-Q4_K_M.gguf
if [ ! -f "$M" ]; then curl -L -C - --fail -o "$M.part" "$HF/$M" && mv "$M.part" "$M"; fi
echo "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4  $M" | sha256sum -c -
# Argus LoRA for prompt_gate; a gate-lora.gguf that is already there (your own) is kept.
L=gate-lora.gguf
if [ ! -f "$L" ]; then
  curl -L --fail -o "$L.part" "https://github.com/Julian901/claude-token-saver/releases/download/argus-v1/$L"
  echo "6ab02545485321cf7ef898c3f508c856e15831a0afe056f194e4be2d6efd5180  $L.part" | sha256sum -c -
  mv "$L.part" "$L"
fi
for pair in "llama-b13146-bin-ubuntu-cuda-12.8-x64:llama-b13146" "cudart-llama-b13146-bin-ubuntu-cuda-12.8-x64:cudart-llama-b13146-bin-ubuntu-cuda-12.8-x64"; do
  asset="${pair%%:*}"; dir="${pair##*:}"
  [ -d "$dir" ] || { curl -L --fail -o "$asset.tar.gz" "$GH/$asset.tar.gz" && tar xzf "$asset.tar.gz" && rm "$asset.tar.gz"; }
done
echo "done. connect: python3 install.py"
