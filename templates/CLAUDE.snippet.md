## Token-saving routing (claude-token-saver)
- Use the `route` skill (`~/.claude/skills/route/SKILL.md`) in every project to offload token-heavy, low-risk work (reading >3 files, large logs/docs/diffs, text from screenshots, mechanical edits, first-pass reviews) to free workers instead of burning subscription tokens.
- HARD BAN: never delegate ANY core logic or ANY core design (UI/UX, app logic, architecture, algorithms, writing project code) to route workers. Workers = read/search/extract only.
- Keep on Claude: design, hard debugging, security, destructive actions, final verification, small tasks. Spot-check worker output before relying on it. Never send secrets to cloud workers.

## Fewer turns = fewer tokens (each turn re-reads the whole chat)
- Batch independent tool calls in ONE message; chain dependent shell steps with `&&`.
- No re-reading a file after editing it, no "verify" commands that repeat what the tool already confirmed.
- Targeted searches (exact pattern + path), not exploratory reads.
- No narration between tool calls. At most one question per turn.
- When a task is done and the next is unrelated, suggest `/clear`.

## Code and logic (not UI/design) - idea from ponytail, quality-neutral
- Before writing a new helper, search the codebase for an existing one and use it the way surrounding code does.
- Do not add a dependency for a few lines of code.
- Bug fix: grep every caller of the function first, then fix the root cause once in the shared code.
