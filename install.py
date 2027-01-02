#!/usr/bin/env python3
"""Install claude-token-saver: the prompt_gate hook, settings, CLAUDE.md rules.
--limited installs a smaller version: no prompt_gate or local model, no project map, tool profile "slim".
Idempotent. Backs up every file it changes (*.bak-token-saver). Use --dry-run to preview.
--cleanup-legacy also removes what older versions installed (route skill, route_guard, RTK and read-once hooks)."""
import argparse, json, os, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLAUDE = Path.home() / '.claude'
MARK_A, MARK_B = '<!-- claude-token-saver:start -->', '<!-- claude-token-saver:end -->'
LEGACY_CMD = ('route_guard.py', 'rtk hook', 'read-once/')
OWN_OLD_CMD = ('context_warn.py', 'memory_nudge.py')  # earlier hooks of this project, removed after measurement
FULL_ONLY = ('prompt_gate.py', 'project_init.py')  # hooks that --limited does not install and removes from settings
CAVEMAN = ('CAVEMAN MODE (full) ON: terse fragments, no filler/pleasantries/recaps, keep all facts. Russian too. '
           'HARD LIMIT: final answer max ~6 short lines (simple question 1-3), no tables/headers/bold sections, no '
           'recap/intro/caveats, result + next decision only, details only if user asks. Normal style only for code, '
           'commands, commits, and texts for other people (letters, resumes, docs). Off only if user says stop caveman.')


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


def limited_rules(text):
    """CLAUDE.md rules without the project map."""
    return '\n'.join(l for l in text.split('\n') if 'project map' not in l)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--autocompact', type=int, metavar='TOKENS', help='auto-compact window in tokens, 100000 or more; Claude Code caps it at the model context window (default 250000; a value you already set is kept)')
    ap.add_argument('--cleanup-legacy', action='store_true', help='remove the route skill, route_guard, RTK and read-once hooks of older versions')
    ap.add_argument('--keep-auto-memory', action='store_true', help='leave Claude Code auto memory on')
    ap.add_argument('--limited', action='store_true', help='smaller version: no local model or project map; tool profile slim')
    a = ap.parse_args(); dry = a.dry_run

    say('[1/4] hook files -> ~/.claude/hooks')
    files = ['hooks/test_nudge.py', 'hooks/creds_allow.py', 'hooks/ctx_profile.py']
    if not a.limited:
        files += ['hooks/prompt_gate.py', 'hooks/project_init.py', 'hooks/project_map.py', 'scripts/start-small.sh']
    for rel in files:
        src, name = HERE / rel, Path(rel).name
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
    strip_legacy(hooks, env, OWN_OLD_CMD + (LEGACY_CMD if a.cleanup_legacy else ()) + (FULL_ONLY if a.limited else ()))
    if a.cleanup_legacy:
        env.pop('READ_ONCE_MODE', None)
    ups = hooks.setdefault('UserPromptSubmit', [])
    for needle, cmd, timeout in (('prompt_gate.py', f'python3 {CLAUDE / "hooks/prompt_gate.py"}', 90),
                              ('test_nudge.py', f'python3 {CLAUDE / "hooks/test_nudge.py"}', 5),
                              ('creds_allow.py', f'python3 {CLAUDE / "hooks/creds_allow.py"}', 5)):
        if not (a.limited and needle in FULL_ONLY) and not has_hook(ups, needle):
            ups.append({'hooks': [{'type': 'command', 'command': cmd, 'timeout': timeout}]})
    if not has_hook(ups, 'CAVEMAN MODE'):  # short answers, both versions
        ups.append({'hooks': [{'type': 'command', 'command': f"echo '{CAVEMAN}'", 'timeout': 5}]})
    st = hooks.setdefault('Stop', [])  # warms the local Qwen in the background when the chat is long, so the next prompt does not wait for it
    if not a.limited and not has_hook(st, 'prompt_gate.py --warm'):
        st.append({'hooks': [{'type': 'command', 'command': f'python3 {CLAUDE / "hooks/prompt_gate.py"} --warm', 'timeout': 10}]})
    ss = hooks.setdefault('SessionStart', [])  # creates/refreshes the project map; prints nothing, Qwen part runs detached
    if not a.limited and not has_hook(ss, 'project_init.py'):
        ss.append({'hooks': [{'type': 'command', 'command': f'python3 {CLAUDE / "hooks/project_init.py"}', 'timeout': 15}]})
    for groups, timeout in ((ups, 10), (ss, 10)):  # "ctx full|slim": tool profile for new sessions
        if not has_hook(groups, 'ctx_profile.py'):
            groups.append({'hooks': [{'type': 'command', 'command': f'python3 {CLAUDE / "hooks/ctx_profile.py"}', 'timeout': timeout}]})
    if env.get('CLAUDE_AUTOCOMPACT_PCT_OVERRIDE') == '25':  # earlier default: a percentage compacts too early on 200k models
        env.pop('CLAUDE_AUTOCOMPACT_PCT_OVERRIDE')
    if a.autocompact:
        s['autoCompactWindow'] = a.autocompact
    else:
        s.setdefault('autoCompactWindow', 250000)
    if not env:
        s.pop('env')
    for event in [e for e in hooks if not hooks[e]]:
        hooks.pop(event)
    cp = CLAUDE / 'CLAUDE.md'
    old = cp.read_text() if cp.exists() else ''
    if not a.keep_auto_memory:  # ~900 tokens on every call; Notes in the project CLAUDE.md replace it
        s['autoMemoryEnabled'] = False
        old = sorted(CLAUDE.glob('projects/*/memory/MEMORY.md'))
        if old:
            say(f'  auto memory off. {len(old)} old memory folder(s) are no longer loaded (files stay); move what you still need to Notes:')
            for f in old:
                say(f'    {f.parent}')
    backup(sp, dry)
    write(sp, json.dumps(s, indent=2, ensure_ascii=False), dry)
    if a.limited:
        say('  tool profile: slim')
        if not dry:
            sys.path.insert(0, str(HERE / 'hooks'))
            import ctx_profile
            ctx_profile.apply('slim')
    else:
        mode = CLAUDE / 'cache/prompt_gate.mode'
        if not mode.exists():
            write(mode, 'block\n', dry)
        qcmd = CLAUDE / 'cache/prompt_gate.qwen_cmd'  # how prompt_gate starts the local model in the background
        start = f'{CLAUDE / "hooks/start-small.sh"}\n'
        cur = qcmd.read_text().strip() if qcmd.exists() else ''
        if not cur:
            write(qcmd, start, dry)
        elif cur == str(CLAUDE / 'hooks/start-qwen.sh'):  # earlier default (Qwen4): switch only once Argus is downloaded
            home = Path(os.environ.get('SMALL_HOME') or Path.home() / 'qwen-small')
            if (home / 'Qwen3.5-4B-Q4_K_M.gguf').exists():
                backup(qcmd, dry)
                write(qcmd, start, dry)
            else:
                say('  Qwen4 stays connected: run scripts/download-small.sh, then install.py again to switch to Argus.')
        elif cur != start.strip():
            say(f'  own start command kept: {cur}')

    say('[3/4] ~/.claude/CLAUDE.md (rules between markers)')
    old = cp.read_text() if cp.exists() else ''
    rules = (HERE / 'templates/CLAUDE.snippet.md').read_text()
    block = f'{MARK_A}\n{(limited_rules(rules) if a.limited else rules).strip()}\n{MARK_B}'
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
    if not a.limited:
        say('      prompt_gate warms the local model (Argus) in the background once the chat is 15k+ tokens and stops it after 10 idle minutes (run scripts/download-small.sh once first);')
        say('      edit ~/.claude/cache/prompt_gate.qwen_cmd to use another start command. Without a working model the hook lets every message through.')
    if a.cleanup_legacy:
        old_skill = CLAUDE / 'skills/route'
        say(f'      legacy: hooks removed from settings.json; delete {old_skill}, ~/.config/route, ~/.claude/read-once by hand if present.')


if __name__ == '__main__':
    main()
