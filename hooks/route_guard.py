#!/usr/bin/env python3
"""Deterministic enforcement for the `route` skill (skills alone fire ~50% of the time).
  prompt : UserPromptSubmit - inject routing order when prompt looks like heavy read/search work
  tool   : PreToolUse - block Claude's own broad search/read sprees, point to route.py
Escape hatch: add '# noroute' to a Bash command, or retry once after the notice (Grep/Glob/Read)."""
import json, os, re, sys, time
mode = sys.argv[1] if len(sys.argv) > 1 else ''
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
sid = re.sub(r'\W', '', d.get('session_id', 'x'))[:40]
state = f'/tmp/route_guard_{sid}.json'
def load():
    try: return json.load(open(state))
    except Exception: return {'n': 0, 'warned': False}
R = 'python3 ~/.claude/skills/route/route.py'
if mode == 'prompt':
    json.dump({'n': 0, 'warned': False}, open(state, 'w'))
    p = d.get('prompt', '').lower()
    heavy = re.search(r'найд|поиск|все места|проанализ|разбер|лог|логи|скриншот|картин|изображен|прочита\w* все|просмотр|аудит|summar|find all|search|scan|audit|grep|каждый файл|по всему|в папке', p)
    build = re.search(r'сайт|дизайн|верст|интерфейс|ui\b|ux\b|landing|лендинг|логик', p)
    if heavy:
        print('ROUTE RULE (hook): this looks like read/search/extract work. DO NOT grep -r / read many files yourself. '
              f'FIRST delegate: {R} qwen "<exact brief + output format, max 20 lines>" --cwd <dir> '
              '(--image for screenshots, --private for sensitive files). Spot-check 1-2 cited lines, then answer.'
              + (' User ban: workers read/search only, never design/logic/code for sites.' if build else ''))
    sys.exit(0)
if mode == 'tool':
    tool = d.get('tool_name', ''); ti = d.get('tool_input', {}) or {}
    if tool == 'Bash':
        c = ti.get('command', '')
        if 'route.py' in c or '# noroute' in c:
            sys.exit(0)
        if re.search(r'\bgrep\b[^|;&]*\s-[a-zA-Z]*[rR]|\brg\b|\bgrep\b[^|;&]*--recursive|\bfind\b[^|;&]*(-exec|-name|-iname)[^|;&]*\|\s*(xargs|grep)|\bag\b', c):
            print(f'ROUTE GUARD: broad recursive search blocked. Delegate: {R} qwen "<brief>" --cwd <dir>. '
                  'If the search is tiny and targeted, retry with "# noroute" appended to the command.', file=sys.stderr)
            sys.exit(2)
        sys.exit(0)
    if tool in ('Grep', 'Glob', 'Read'):
        s = load(); s['n'] += 1; json.dump(s, open(state, 'w'))
        if s['n'] >= 6 and not s['warned']:
            s['warned'] = True; json.dump(s, open(state, 'w'))
            print(f'ROUTE GUARD: {s["n"]} read/search calls this turn. Offload the rest: {R} qwen "<brief>" --cwd <dir> '
                  '(blocked once; a retry is allowed if delegation is wrong for this task).', file=sys.stderr)
            sys.exit(2)
sys.exit(0)
