#!/usr/bin/env python3
"""UserPromptSubmit hook: periodic project-memory check. Fail-open, stdlib only, 0 model calls.

The gate rule in the CLAUDE.md snippet says: when a task finishes and all four conditions hold, Claude edits ONE line into the project's
"## Notes" itself. A rule that depends on Claude noticing "the task is finished" is rarely applied (the chat often just ends), so this
hook supplies the moment: on every EVERY-th (default 10th) prompt of a session, if the project has a CLAUDE.md, it adds ONE short line of context
to that turn: look over the recent messages, and if they left a durable fact, Edit one line into Notes without asking. No user-visible message,
no block, no model call here. The recent messages are already in the chat, so the check reads nothing extra.
The text stays in the transcript until /clear (~55 tokens per reminder). Prompts starting with / or !! are not counted.
Off: MEMORY_NUDGE_MODE=off or file ~/.claude/cache/memory_nudge.mode containing "off". Interval: MEMORY_NUDGE_EVERY.
"""
import json, os, re, sys
from pathlib import Path

HOME = Path.home()
CACHE = HOME / '.claude/cache'
EVERY = max(1, int(os.environ.get('MEMORY_NUDGE_EVERY', 10)))
TXT = ('Memory check: look over the recent messages. If they left a fact that a future task would get wrong without it (not derivable from the code, stable, applies later), '
       'Edit ONE line into the project CLAUDE.md "## Notes" now, without asking. Otherwise do nothing and say nothing about it.')


def off():
    if os.environ.get('MEMORY_NUDGE_MODE') == 'off':
        return True
    try:
        return (CACHE / 'memory_nudge.mode').read_text().strip() == 'off'
    except Exception:
        return False


def has_project_md(cwd):
    for p in [cwd, *cwd.parents][:8]:
        if p == HOME or p == p.parent:
            break
        if (p / 'CLAUDE.md').is_file():
            return True
    return False


def main():
    if off():
        return
    data = json.load(sys.stdin)
    prompt = (data.get('prompt') or '').strip()
    if not prompt or prompt.startswith(('/', '!!')):
        return
    cwd = Path(data.get('cwd') or os.getcwd()).resolve()
    if not has_project_md(cwd):
        return
    sid = re.sub(r'[^\w-]', '', str(data.get('session_id') or 'nosession'))[:64]
    CACHE.mkdir(parents=True, exist_ok=True)
    sf = CACHE / f'memory_nudge.{sid}.json'
    try:
        st = json.loads(sf.read_text())
    except Exception:
        st = {'n': 0, 'last': -10**9}
    st['n'] += 1
    send = st['n'] % EVERY == 0
    try:
        sf.write_text(json.dumps(st))
    except Exception:
        pass
    if send:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': TXT}}, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
