---
name: route
description: Universal token-saving toolkit - model routing. Delegate token-heavy, low-risk work (reading/searching many files, long logs/docs, summaries, boilerplate edits, drafts, screenshot reading) to free workers (local Qwen4, Nvidia NIM via Free Claude Code) to save subscription tokens. Use proactively before reading more than ~3 files or any large output, and for image/OCR extraction. Never for core logic, core design, security-sensitive work, or final verification.
---

# route: offload to free workers

Run `python3 ~/.claude/skills/route/route.py WORKER "PROMPT" [--cwd DIR] [--files F...] [--image IMG...] [--rw] [--model M] [--thinking L] [--private]` (PROMPT or `-` for stdin). The worker gets read-only tools (read/grep/find/ls) in `--cwd` and returns compact text. `--rw` adds edit/write inside cwd. Workers never get a shell.

## Workers
| worker | use for | notes |
|---|---|---|
| `qwen` | DEFAULT when configured. Reading/grep/summaries, **images/screenshots/OCR**, private files | local Qwen4-35B-A3B via llama-server, free, unlimited, offline. Context 64k. Optional auto-start + auto-stop after idle. |
| `nim` | Bulk work, big context, or when no local GPU | Nvidia NIM via Free Claude Code, ~40 req/min shared. `--model glm\|step\|kimi\|minimax\|qwen-cloud` or a full id. Sends content to Nvidia. |

Failover is automatic: error, empty answer, `UNSURE`, timeout (120 s), 429/quota -> next worker in the chain (qwen -> nim, nim -> qwen). Cooldown 15 min after a limit, 2 min after a timeout. `--private` = never leave the machine. `--rw` and `--image` never hop. All failed -> Claude does it itself.

## Delegate
- Locate/read/summarize across many files, logs, docs, diffs: ask for `file:line` + 1-line findings, not file dumps.
- Extract text/data from screenshots: `qwen --image`.
- Mechanical edits and boilerplate (`--rw`, narrow cwd), translations, first-pass review.
- Independent jobs: run several in parallel in the background, then merge.

## Keep on Claude
ANY core logic and ANY core design (UI/UX, app logic, architecture, algorithms, data models, writing project code), root-cause debugging, security/auth/crypto, migrations, anything destructive, the final answer, and tiny tasks (<~2k tokens: delegation overhead exceeds the gain).

## Rules
1. Brief = goal + exact paths + output format ("list of path:line, max 20 lines"). Workers have no chat memory.
2. Never trust blindly: open 1-2 cited file:line before relying; `UNSURE:` counts as a miss.
3. `nim` sees file contents: never send secrets (.env, keys, tokens, private data). Use `qwen` or `--private`.
4. After `--rw`, review `git diff` before reporting done.
5. `route.py status` (what is up), `route.py stats` (calls, saved tokens, % of weekly limit), `route.py stop` (free the GPU), `route.py calibrate <weekly % shown in the app>`.
