# claude-token-saver

Small set of measured token savers for Claude Code. Everything here passed an on/off A/B test on identical tasks; what did not save tokens was removed (numbers in `docs/benchmark-2026-12-21.md`, Russian). Unofficial; savings are in estimated usage units.

Key finding: every turn re-reads the whole chat, so cost ~ context size x turns. The biggest lever is not carrying a long chat into an unrelated task.

| Part | What it does | Why |
|---|---|---|
| `hooks/prompt_gate.py` | When the chat is already >=50k tokens and your new message is an unrelated task, it stops the message (0 model tokens) and suggests `/clear`; prefix `!!` to send anyway. A local Qwen classifies "new task or not" (95-98% right on 42 labelled examples). | The old chat costs ~0.1 x context on every model call (~20k units per call at 200k). Qwen is started in the background by the hook itself (at 35k tokens of context) and stopped after 15 idle minutes to free VRAM; the message that triggers the start passes unchecked. |
| `hooks/context_warn.py` | Shows YOU a warning when context > 250k (never blocks, no model tokens). | Reminds you to `/compact` or `/clear`. |
| `templates/CLAUDE.snippet.md` | Rules: batch tool calls, no re-read after edit, targeted search, no dependency for a few lines, strict project-memory gate. | Fewer wasted turns; ~0 fixed cost. |
| caveman style (optional) | Short answers. | -32% units on explanatory answers, same quality. |
| `install.py --autocompact PCT` (optional) | Earlier auto-compact. | Keeps chats from ballooning; not separately measured. |
| `scripts/download-qwen.sh`, `start-qwen.sh` | Local Qwen4-35B-A3B (3-bit, NVIDIA GPU, 12 GB VRAM). | Answers the gate hook. |
| `scripts/context-audit.py`, `scripts/cache-report.py` | Read-only: unused skills/plugins/MCPs in context; per-session cache hits and usage. | Measure instead of believe. |
| `bench/` | A/B runner with isolated configs, follow-up vs merged-message chains, classifier eval. | Test new ideas on numbers. Run `python3 bench/bench.py clean` afterwards (it copies your login into `bench/cfg`). |

Removed after measurement: the `route` skill and its workers (called 3/3 after redesign but -11%..+22%, 1 wrong answer in 6, +30-100 s), RTK (+42% on noisy commands), read-once (-31% on identical re-reads but +24% in the read-edit-read loop; even an empty Read hook costs the same), the "edit the old message instead of following up" hint (~0), gpt/Nvidia NIM workers, the MCP version.

Install: `git clone ... && cd claude-token-saver && python3 install.py --dry-run && python3 install.py --cleanup-legacy`, then restart Claude Code. Full steps, Qwen setup and hook modes: [README.md](README.md). MIT licensed.
