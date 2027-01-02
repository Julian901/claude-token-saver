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
| `hooks/prompt_gate.py` | Chat is 20k+ tokens (without the fixed base) and the new message is an unrelated task: stops it (0 model tokens) and suggests `/clear`. Prefix `!!` to send anyway. A local Qwen decides (95–98% right on 42 examples) and runs only for the check. |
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
| `prompt_gate` + local model | yes | no |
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

### Local Qwen (only for `prompt_gate`)

NVIDIA GPU; tested on RTX 4070 12 GB, 32 GB RAM, ~57 GB of disk.

```bash
scripts/download-qwen.sh     # Qwen4-35B-A3B and llama.cpp into ~/qwen4, sha256 checked
scripts/start-qwen.sh        # optional manual start: the hook warms it up (Stop hook, chat 15k+) and stops it after 10 idle min; timeouts and starts are logged in ~/.claude/cache/prompt_gate.jsonl
```

## Tried and removed

Measured on 2026-12-21 and dropped because they saved nothing or cost more: the `route` skill and its workers (−11%…+22%), RTK (+42% on noisy commands), read-once (+24% in the read–edit–read loop), a context-size warning, gpt / Nvidia NIM workers.

Numbers and method: [docs/benchmark-2026-12-21.md](docs/benchmark-2026-12-21.md).

## Limitations

- Sonnet, synthetic tasks, 2–6 runs per variant: treat differences under ~10% as noise.
- `bench/` copies your Claude login into `bench/cfg`: run `python3 bench/bench.py clean` afterwards.
- The `/clear` hook relies on a small model and is wrong about 5% of the time, hence `!!`.

Hook modes and internals: [docs/details.ru.md](docs/details.ru.md) (Russian).

## License

[MIT](LICENSE). The comparison method comes from [caveman](https://github.com/JuliusBrussee/caveman); the code is written from scratch.
