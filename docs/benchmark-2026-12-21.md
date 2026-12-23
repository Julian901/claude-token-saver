# Benchmark 2026-12-21: what actually saves tokens

Method: `claude -p` (Sonnet), each variant with its own isolated `CLAUDE_CONFIG_DIR`, identical synthetic tasks, usage taken from the JSON response. Units: input ×1, cache write ×1.25, cache read ×0.1, output ×5 (community estimate, Anthropic does not publish the formula). 2-6 runs per cell, a single model, small tasks: treat differences under ~10% as noise. Test rig: `bench/`.

## What stayed in the project and why

| What | Measurement | Verdict |
|---|---|---|
| Caveman style (short answers) | explanatory answer 26.4k → 18.0k units (−32%), output tokens 2178 → 458, same quality | works, keep |
| Per-turn tax of CLAUDE.md and hooks | with a warm cache +0.0…0.5k units per turn (≈1-3%) | negligible |
| "New task → /clear" hook in `block` mode | 0 model calls, 0 tokens; Qwen classifier: 40-41 of 42 examples correct (95-98%), 0.37 s | keep: a clean chat is the biggest lever (the context tail costs ≈0.1 × context size on every model call: 35k → 3.3k units per turn, 200k → ≈20k) |
| Same hook in `warn` mode | only the human sees the message; Claude did the task anyway (4 turns on a ~35k context) | saves nothing, hence `block` by default |

## What was tested and removed

| What | Measurement | Verdict |
|---|---|---|
| `route` skill (reading and search delegated to a local Qwen) | Claude did not call it once in 53 runs. After a rework (a hook suggests the command) it calls it 3 of 3 times, but there are no savings: fact search in a 210 KB repo −11%, search in a 320 KB log +22%, summary of 16 files −10%, of 40 files +8%, of 25 long notes −6% (and 1 wrong answer out of 6), +30-100 s | removed. Claude already reads selectively (grep, head); delegation adds a turn, a brief and a check (~+5k units even when there is no gain) |
| `route` savings counter | "saved 93k units" on a task Claude solves by itself for 22k | the counter overstated at least 4x, removed together with `route` |
| gpt and nim workers (Free Claude Code, Nvidia NIM) | gpt crashed after 1.5 s on every call; minimax, glm, step and kimi models on the NIM free tier hung for >45 s (only qwen4-35b and nemotron answered) | removed |
| RTK (command output compression) | noisy commands 33.1k → 47.0k (+42%, large spread, never better); 5k tokens saved over the author's whole history | removed |
| read-once (blocks repeated reads) | three reads in a row without edits: 47.1k → 32.3k (−31%). "Edit → re-read" cycle: 86.3k → 106.9k (+24%). An empty `true` hook on `Read` gives the same 106.6k | removed: the loss comes not from the hook's logic but from having a hook on Read at all, so it cannot be fixed |
| Hint "better edit the old message than send a follow-up" | sending a new message costs +10.3k units once, then the context tail adds +0.3k (small task) … +2k (large) per turn; editing a message makes the model redo all the work | saves ≈0, removed |
| MCP version of `route` | the tool definition goes into the system prompt of every request | removed |
| AST/LSP "code outline" (Serena etc.) | the "50-98%" figures come only from the projects themselves | not adopted |
| Blocking hook on `grep -r` and read series | every block costs a turn | removed back in the first version |

## How to reproduce
```bash
python3 bench/gen_fixtures.py
python3 bench/bench.py group tax        # tax of each element on an empty turn
python3 bench/bench.py group caveman    # output tokens
python3 bench/bench.py group read_hook  # cost of an empty hook on Read
python3 bench/bench.py summary
python3 bench/bench.py clean            # delete the login copy from bench/cfg
python3 bench/gate_eval.py              # classifier accuracy (needs a running Qwen)
```

## Removed later: chat size warning (`context_warn`)
It showed the user a line when the context exceeded 250k. With early auto-compaction (≈400k) and the `/clear` hook (from 50k), it covered only a narrow 250-400k band within a single task; the benefit depended on whether the human would run `/compact`, and was not measurable. It fired once during its whole lifetime. Removed as redundant.
