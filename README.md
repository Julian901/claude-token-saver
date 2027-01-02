<p align="center">
  <img src="docs/banner.png" alt="claude-token-saver" width="640">
</p>

<p align="center"><b>English</b> | <a href="README.ru.md">Русский</a></p>

<p align="center"><b>Spend less of your Claude Code limit. Only measures that survived an A/B test.</b></p>

<p align="center">
  <img alt="Claude Code" src="https://img.shields.io/badge/Claude_Code-hooks-blueviolet?style=flat-square">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.9+-blue?style=flat-square">
  <img alt="OS" src="https://img.shields.io/badge/Linux_|_macOS-supported-blue?style=flat-square">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green?style=flat-square">
</p>

<p align="center"><a href="#why">Why</a> · <a href="#what-is-inside">What is inside</a> · <a href="#install">Install</a> · <a href="#tried-and-removed">Removed</a> · <a href="#limitations">Limits</a></p>

---

## Why

Every turn Claude re-reads the whole chat, so cost grows as **context size × number of turns**. The biggest lever is not dragging a long chat into an unrelated task.

Unofficial project, not affiliated with Anthropic. Savings are in estimated usage units: Anthropic does not publish the exact formula.

## What is inside

| Part | What it does |
|---|---|
| `hooks/prompt_gate.py` | Chat is 20k+ tokens (without the fixed base) and the new message is an unrelated task: stops it (0 model tokens) and suggests `/clear`. Prefix `!!` to send anyway. [Argus](#local-model-argus-full-version-only), a small local model, decides. |
| Argus: `scripts/download-small.sh`, `start-small.sh` | The local model (Qwen3.5-4B, ~3 GB of VRAM) behind `prompt_gate` and the one-line summary in the project map. Full version only. |
| `templates/CLAUDE.snippet.md` | Rules: batch tool calls, no re-read after edit, targeted search, no tests unless asked, strict project-memory gate. |
| `hooks/test_nudge.py` | Short reminder about tests when your message says "verify", "make sure" and the like. Effect not proven yet. |
| `hooks/creds_allow.py` | A message that says to act without asking ("send it without asking", "отправь сам"): tells Claude this is consent for the actions it names. Message with a login, password or key: tells Claude you gave it on purpose, so it uses it from chat instead of asking for a file or a rotation. A preference, not a permission change: built-in limits (e.g. typing passwords into browser fields) stay. The secret remains in the transcript as plain text. Off: `echo off > ~/.claude/cache/creds_allow.mode`. |
| `hooks/project_init.py`, `project_map.py` | Keeps a project map (files and their function/class names) in the project's `CLAUDE.md`: −23% projected cost of finding a place in unfamiliar code ([measurement](docs/benchmark-memory.md)). |
| Auto memory off, Notes only | The installer sets `autoMemoryEnabled: false` (~900 tokens less on every call); durable facts go to `## Notes` in the project `CLAUDE.md`. Keep it with `--keep-auto-memory`. |
| caveman style | A `UserPromptSubmit` line installed in every version: short answers ([caveman](https://github.com/JuliusBrussee/caveman)): −32% units on explanatory answers, same quality. Say "stop caveman" to drop it in a chat. |
| `scripts/context-audit.py`, `cache-report.py` | Read-only: unused skills / plugins / MCPs, cache hits and usage per session. |
| `bench/` | A/B runner to check any new idea on numbers. |

## Versions

| Part | Full (`install.py`) | Limited (`install.py --limited`) |
|---|---|---|
| `prompt_gate` (new task → `/clear`) | yes | no |
| Local model Argus (Qwen3.5-4B) | yes | no |
| Project map | yes | no |
| Notes instead of auto memory | yes | yes |
| `context-audit.py`, `cache-report.py` | yes | no |
| `CLAUDE.md` rules | yes | yes, without the map parts |
| `test_nudge`, `creds_allow`, `ctx_profile`, caveman | yes | yes |
| Tool profile | unchanged (`ctx full\|slim`) | `slim` |

The limited version needs no GPU and downloads nothing. Running `install.py --limited` over a full install removes its extra hooks.

## Install

Linux or macOS, Python 3.9+, [Claude Code](https://code.claude.com/docs/en/setup).

```bash
git clone https://github.com/Julian901/claude-token-saver && cd claude-token-saver
python3 install.py --dry-run              # see what will change
python3 install.py --cleanup-legacy       # install and remove hooks of older versions
python3 install.py --autocompact 300000   # optional: auto-compact window in tokens (default 250000, capped at the model window, all versions)
```

Then restart Claude Code. The installer backs up your settings (`*.bak-token-saver`) and is safe to re-run.

### Local model: Argus (full version only)

Argus is Qwen3.5-4B (Q4_K_M) served by llama.cpp. It does two jobs: decides whether a message starts a new task, and writes the one-line summary in the project map (the rest of the map is built by code). NVIDIA GPU with ~3 GB of free VRAM, ~3.5 GB of disk; tested on RTX 4070 12 GB.

```bash
scripts/download-small.sh    # Qwen3.5-4B, its LoRA and llama.cpp into ~/qwen-small, sha256 checked
python3 install.py           # connects it (a start command of your own is kept)
```

It is not kept in memory: every check and every project summary starts it and stops it right after, so no VRAM is held in between; a check takes 2–5 s.

Accuracy on 160 real message pairs of one user, 39 of them new tasks:

| Model | New tasks found | False alarms |
|---|---|---|
| Argus as shipped (with its LoRA) | 33 | 6 |
| Qwen3.5-4B without the LoRA | 23 | 17 |
| Qwen4-35B (previous default) | 20 | 9 |

The LoRA ([release argus-v1](https://github.com/Julian901/claude-token-saver/releases/tag/argus-v1), 85 MB) was trained on the chats of that same user and published by their decision; accuracy on other people's chats is not measured. A file already at `~/qwen-small/gate-lora.gguf` is kept (set `LOGIT_BIAS` to its own threshold correction). Installed before the LoRA was published: run both commands again.

Qwen4-35B still works: run `scripts/download-qwen.sh` (~57 GB), then write the path of `scripts/start-qwen.sh` into `~/.claude/cache/prompt_gate.model_cmd`.

## Tried and removed

Measured on 2026-12-21 and dropped because they saved nothing or cost more: the `route` skill and its workers (−11%…+22%), RTK (+42% on noisy commands), read-once (+24% in the read–edit–read loop), a context-size warning, gpt / Nvidia NIM workers.

Numbers and method: [docs/benchmark-2026-12-21.md](docs/benchmark-2026-12-21.md).

## Limitations

- Sonnet, synthetic tasks, 2–6 runs per variant: treat differences under ~10% as noise.
- `bench/` copies your Claude login into `bench/cfg`: run `python3 bench/bench.py clean` afterwards.
- The `/clear` hook relies on a small model and can be wrong (see the numbers above), hence `!!`.

Hook modes and internals: [docs/details.ru.md](docs/details.ru.md) (Russian).

## License

[MIT](LICENSE). The comparison method comes from [caveman](https://github.com/JuliusBrussee/caveman); the code is written from scratch.
