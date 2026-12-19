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

## Project memory (project CLAUDE.md) - strict gate, default is DO NOT WRITE
- At the end of a task, propose at most ONE line (never write silently; ask the user "add to CLAUDE.md?"), only if ALL four are true:
  1. Not derivable from the code, config or git history in a minute of reading.
  2. Forgetting it would make a future task wrong or inconsistent (e.g. a design rule, a naming convention, a decision with a reason, a trap).
  3. Applies to future tasks, not only the task just finished.
  4. Stable: unlikely to change within weeks.
- Never write: what was done, file lists, change logs, bug history, temporary state, anything the code already shows. When unsure, do not propose.
- Replace or merge an outdated line instead of appending. Keep the project CLAUDE.md under ~60 lines; if over, propose removing lines first.
