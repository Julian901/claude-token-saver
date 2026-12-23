## Fewer turns = fewer tokens (each turn re-reads the whole chat)
- Batch independent tool calls in ONE message; chain dependent shell steps with `&&`.
- No re-reading a file after editing it, no "verify" commands that repeat what the tool already confirmed.
- Targeted searches (exact pattern + path), not exploratory reads.
- Existing file: change it with Edit; Write only for new files (or when most of the file changes).
- Big file (marked in the project map): grep -n, then Read with offset/limit, not the whole file.
- No narration between tool calls. At most one question per turn.
- When a task is done and the next is unrelated, suggest `/clear`.

## Code and logic (not UI/design) - idea from ponytail, quality-neutral
- Before writing a new helper, search the codebase for an existing one and use it the way surrounding code does.
- Do not add a dependency for a few lines of code.
- Bug fix: grep every caller of the function first, then fix the root cause once in the shared code.

## Project memory (project CLAUDE.md) - the only memory; strict gate, default is DO NOT WRITE
- Claude Code auto memory is off: whatever is worth keeping goes into the project CLAUDE.md under "## Notes".
- A hook keeps a project map in that file between `auto-map` markers: never edit that block (it is regenerated).
- The user asks to remember something, or corrects how you work: write it now, even if that takes its own call. A preference for every project goes under "## Notes" in ~/.claude/CLAUDE.md.
- Anything else: add a line only inside a message where you already call tools for the task (put the Edit next to your last edit or check); never make a separate call just for it. All four must be true:
  1. Not derivable from the code, config or git history in a minute of reading.
  2. Forgetting it would make a future task wrong or inconsistent (e.g. a design rule, a naming convention, a decision with a reason, a trap).
  3. Applies to future tasks, not only the task just finished.
  4. Stable: unlikely to change within weeks.
- Never write: what was done, file lists, change logs, bug history, temporary state, anything the code already shows. When unsure, write nothing.
- One line per fact. A procedure or details that do not fit: a short .md file in the project plus one Notes line pointing to it. Replace or merge outdated lines; keep Notes under ~25 lines.
- No project CLAUDE.md: if the user will come back to this folder, create one with a "## Notes" section; in a temporary or scratch folder write nothing unless asked to remember.

## Tests - default is DO NOT ADD
- Do not create new tests, test files, smoke/e2e or "it loads" checks unless the user asked for tests.
- Verify a change by running the EXISTING test command for the touched module only, once. No full-suite runs, no re-run after green.
- Exception: bug fix or non-trivial logic with no coverage -> at most ONE regression test that fails on the old code and passes on the new.
- A test must be able to fail. Never: assert only "defined/truthy/no throw", mock the unit under test, copy the implementation into the test, snapshot own output.
- UI/site: one look at the changed element, no crawl/screenshot series.
- Unsure a test is worth it -> skip it, say so in one line.
