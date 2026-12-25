#!/usr/bin/env python3
"""Install claude-token-saver: the prompt_gate hook, settings, CLAUDE.md rules.
Idempotent. Backs up every file it changes (*.bak-token-saver). Use --dry-run to preview.
--cleanup-legacy also removes what older versions installed (route skill, route_guard, RTK and read-once hooks)."""
import argparse, json, shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLAUDE = Path.home() / '.claude'
MARK_A, MARK_B = '<!-- claude-token-saver:start -->', '<!-- claude-token-saver:end -->'
LEGACY_CMD = ('route_guard.py', 'rtk hook', 'read-once/')
OWN_OLD_CMD = ('context_warn.py', 'memory_nudge.py')  # earlier hooks of this project, removed after measurement


def say(msg): print(msg)


def backup(path, dry):
    """The first backup is the file as it was before this project: a second run must not overwrite it."""
    bak = Path(str(path) + '.bak-token-saver')
    if path.exists() and not bak.exists() and not dry:
        shutil.copy2(path, bak)


def write(path, text, dry):
    say(f'  write {path}')
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


def has_hook(groups, needle):
    return any(needle in h.get('command', '') for g in groups for h in g.get('hooks', []))


def strip_legacy(hooks, env, needles):
    for event in list(hooks):
        for g in hooks[event]:
            g['hooks'] = [h for h in g.get('hooks', []) if not any(k in h.get('command', '') for k in needles)]
        hooks[event] = [g for g in hooks[event] if g.get('hooks')]
        if not hooks[event]:
            hooks.pop(event)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--autocompact', type=int, metavar='PCT', help='set CLAUDE_AUTOCOMPACT_PCT_OVERRIDE (percent of YOUR context window, see README)')
    ap.add_argument('--cleanup-legacy', action='store_true', help='remove the route skill, route_guard, RTK and read-once hooks of older versions')
    ap.add_argument('--keep-auto-memory', action='store_true', help='leave Claude Code auto memory on')
    a = ap.parse_args(); dry = a.dry_run

    say('[1/4] hook files -> ~/.claude/hooks')
    for src, name in ((HERE / 'hooks/prompt_gate.py', 'prompt_gate.py'), (HERE / 'hooks/test_nudge.py', 'test_nudge.py'),
                      (HERE / 'hooks/project_init.py', 'project_init.py'),
                      (HERE / 'hooks/creds_allow.py', 'creds_allow.py'),
                      (HERE / 'hooks/project_map.py', 'project_map.py'), (HERE / 'hooks/ctx_profile.py', 'ctx_profile.py'),
                      (HERE / 'scripts/start-qwen.sh', 'start-qwen.sh')):
        say(f'  copy {src.relative_to(HERE)}')
        if not dry:
            (CLAUDE / 'hooks').mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, CLAUDE / 'hooks' / name)
            (CLAUDE / 'hooks' / name).chmod(0o755)
    for name in OWN_OLD_CMD:
        if not dry and (CLAUDE / 'hooks' / name).exists():
            (CLAUDE / 'hooks' / name).unlink()

    say('[2/4] ~/.claude/settings.json')
    sp = CLAUDE / 'settings.json'
    try:
        s = json.loads(sp.read_text())
    except FileNotFoundError:
        s = {}
    hooks, env = s.setdefault('hooks', {}), s.setdefault('env', {})
    strip_legacy(hooks, env, OWN_OLD_CMD + (LEGACY_CMD if a.cleanup_legacy else ()))
    if a.cleanup_legacy:
        env.pop('READ_ONCE_MODE', None)
    ups = hooks.setdefault('UserPromptSubmit', [])
    for needle, cmd, timeout in (('prompt_gate.py', f'python3 {CLAUDE / "hooks/prompt_gate.py"}', 45),
                              ('test_nudge.py', f'python3 {CLAUDE / "hooks/test_nudge.py"}', 5),
                              ('creds_allow.py', f'python3 {CLAUDE / "hooks/creds_allow.py"}', 5)):
        if not has_hook(ups, needle):
            ups.append({'hooks': [{'type': 'command', 'command': cmd, 'timeout': timeout}]})
    st = hooks.setdefault('Stop', [])  # warms the local Qwen in the background when the chat is long, so the next prompt does not wait for it
    if not has_hook(st, 'prompt_gate.py --warm'):
        st.append({'hooks': [{'type': 'command', 'command': f'python3 {CLAUDE / "hooks/prompt_gate.py"} --warm', 'timeout': 10}]})
    ss = hooks.setdefault('SessionStart', [])  # creates/refreshes the project map; prints nothing, Qwen part runs detached
    if not has_hook(ss, 'project_init.py'):
        ss.append({'hooks': [{'type': 'command', 'command': f'python3 {CLAUDE / "hooks/project_init.py"}', 'timeout': 15}]})
    for groups, timeout in ((ups, 10), (ss, 10)):  # "ctx full|slim": tool profile for new sessions
        if not has_hook(groups, 'ctx_profile.py'):
            groups.append({'hooks': [{'type': 'command', 'command': f'python3 {CLAUDE / "hooks/ctx_profile.py"}', 'timeout': timeout}]})
    if a.autocompact:
        env['CLAUDE_AUTOCOMPACT_PCT_OVERRIDE'] = str(a.autocompact)
    if not env:
        s.pop('env')
    if not a.keep_auto_memory:  # ~900 tokens on every call; Notes in the project CLAUDE.md replace it
        s['autoMemoryEnabled'] = False
        old = sorted(CLAUDE.glob('projects/*/memory/MEMORY.md'))
        if old:
            say(f'  auto memory off. {len(old)} old memory folder(s) are no longer loaded (files stay); move what you still need to Notes:')
            for f in old:
                say(f'    {f.parent}')
    backup(sp, dry)
    write(sp, json.dumps(s, indent=2, ensure_ascii=False), dry)
    mode = CLAUDE / 'cache/prompt_gate.mode'
    if not mode.exists():
        write(mode, 'block\n', dry)
    qcmd = CLAUDE / 'cache/prompt_gate.qwen_cmd'  # how prompt_gate starts Qwen in the background
    if not qcmd.exists():
        write(qcmd, f'{CLAUDE / "hooks/start-qwen.sh"}\n', dry)

    say('[3/4] ~/.claude/CLAUDE.md (rules between markers)')
    cp = CLAUDE / 'CLAUDE.md'
    old = cp.read_text() if cp.exists() else ''
    block = f'{MARK_A}\n{(HERE / "templates/CLAUDE.snippet.md").read_text().strip()}\n{MARK_B}'
    if MARK_A in old and MARK_B not in old.split(MARK_A, 1)[1]:
        raise SystemExit(f'{cp}: found {MARK_A} without {MARK_B}. Restore the end marker and run again; the file was not changed.')
    if MARK_A in old:
        pre_, rest = old.split(MARK_A, 1)
        new = pre_ + block + rest.split(MARK_B, 1)[1]
    else:
        new = old.rstrip() + ('\n\n' if old.strip() else '') + block + '\n'
    backup(cp, dry)
    write(cp, new, dry)

    say('[4/4] done. Restart Claude Code.')
    say('      prompt_gate warms the local Qwen in the background (Stop hook) once the chat is 40k+ tokens and stops it after 10 idle minutes (run scripts/download-qwen.sh once first);')
    say('      edit ~/.claude/cache/prompt_gate.qwen_cmd to use another start command. Without a working Qwen the hook lets every message through.')
    if a.cleanup_legacy:
        old_skill = CLAUDE / 'skills/route'
        say(f'      legacy: hooks removed from settings.json; delete {old_skill}, ~/.config/route, ~/.claude/read-once by hand if present.')


if __name__ == '__main__':
    main()
