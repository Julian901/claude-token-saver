#!/usr/bin/env python3
"""Install claude-token-saver: route skill, route_guard hook, settings, pi worker config.
Idempotent. Backs up every file it changes (*.bak-token-saver). Use --dry-run to preview."""
import argparse, json, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
CLAUDE = HOME / '.claude'
CONF = HOME / '.config/route'
MARK_A, MARK_B = '<!-- claude-token-saver:start -->', '<!-- claude-token-saver:end -->'


def say(msg): print(msg)


def backup(path, dry):
    if path.exists() and not dry:
        shutil.copy2(path, str(path) + '.bak-token-saver')


def write(path, text, dry):
    say(f"  write {path}")
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


def has_hook(groups, needle):
    return any(needle in h.get('command', '') for g in groups for h in g.get('hooks', []))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--qwen-port', type=int, default=18742)
    ap.add_argument('--fcc-port', type=int, default=8082)
    ap.add_argument('--with-mcp', action='store_true', help='also register the route MCP server (off by default: see README)')
    ap.add_argument('--autocompact', type=int, metavar='PCT', help='set CLAUDE_AUTOCOMPACT_PCT_OVERRIDE (percent of YOUR context window, see README)')
    a = ap.parse_args(); dry = a.dry_run
    say('[1/6] skill + hook files')
    for src, dst in ((HERE / 'skills/route', CLAUDE / 'skills/route'),):
        say(f'  copy {src} -> {dst}')
        if not dry:
            shutil.copytree(src, dst, dirs_exist_ok=True)
    say(f'  copy hooks/route_guard.py -> {CLAUDE / "hooks/route_guard.py"}')
    if not dry:
        (CLAUDE / 'hooks').mkdir(parents=True, exist_ok=True)
        shutil.copy2(HERE / 'hooks/route_guard.py', CLAUDE / 'hooks/route_guard.py')
        (CLAUDE / 'skills/route/route.py').chmod(0o755)

    say('[2/6] ~/.claude/settings.json (hooks, env)')
    sp = CLAUDE / 'settings.json'
    try:
        s = json.loads(sp.read_text())
    except FileNotFoundError:
        s = {}
    guard = f'python3 {CLAUDE / "hooks/route_guard.py"}'
    hooks = s.setdefault('hooks', {})
    ups = hooks.setdefault('UserPromptSubmit', [])
    if not has_hook(ups, 'route_guard.py prompt'):
        ups.append({'hooks': [{'type': 'command', 'command': f'{guard} prompt', 'timeout': 5}]})
    # migration: older versions registered a blocking PreToolUse hook; blocks cost an extra turn, so remove it
    pre = hooks.get('PreToolUse', [])
    for g in pre:
        g['hooks'] = [h for h in g.get('hooks', []) if 'route_guard.py' not in h.get('command', '')]
    hooks['PreToolUse'] = [g for g in pre if g.get('hooks')]
    if not hooks['PreToolUse']:
        hooks.pop('PreToolUse')
    if a.autocompact:
        s.setdefault('env', {})['CLAUDE_AUTOCOMPACT_PCT_OVERRIDE'] = str(a.autocompact)
    backup(sp, dry)
    write(sp, json.dumps(s, indent=2, ensure_ascii=False), dry)

    say('[3/6] ~/.claude/CLAUDE.md (routing rules between markers)')
    cp = CLAUDE / 'CLAUDE.md'
    old = cp.read_text() if cp.exists() else ''
    block = f'{MARK_A}\n{(HERE / "templates/CLAUDE.snippet.md").read_text().strip()}\n{MARK_B}'
    if MARK_A in old:
        pre_, rest = old.split(MARK_A, 1)
        new = pre_ + block + rest.split(MARK_B, 1)[1]
    else:
        new = old.rstrip() + ('\n\n' if old.strip() else '') + block + '\n'
    backup(cp, dry)
    write(cp, new, dry)

    say('[4/6] ~/.config/route (config + pi worker models)')
    if not (CONF / 'config.json').exists():
        cfg = json.loads((HERE / 'templates/config.example.json').read_text())
        cfg.update(qwen_port=a.qwen_port, fcc_port=a.fcc_port, qwen_start_cmd='')
        write(CONF / 'config.json', json.dumps(cfg, indent=2), dry)
    models = (HERE / 'templates/pi-models.json').read_text().replace('__QWEN_PORT__', str(a.qwen_port)).replace('__FCC_PORT__', str(a.fcc_port))
    write(CONF / 'pi/models.json', models, dry)
    for name, body in (('auth.json', '{}'), ('models-store.json', '{}'),
                       ('settings.json', json.dumps({'defaultProvider': 'fcc', 'defaultModel': 'nvidia_nim/minimaxai/minimax-m3.1-flash',
                                                     'enableAnalytics': False}, indent=2))):
        if not (CONF / 'pi' / name).exists():
            write(CONF / 'pi' / name, body, dry)

    say('[5/6] MCP server (optional, native tool route_delegate)')
    mcp_dst = CLAUDE / 'mcp/route_mcp.py'
    if not a.with_mcp:
        say('  skipped (opt-in: --with-mcp)')
    else:
        say(f'  copy mcp/route_mcp.py -> {mcp_dst}')
        if not dry:
            mcp_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(HERE / 'mcp/route_mcp.py', mcp_dst)
        cmd = ['claude', 'mcp', 'add', '-s', 'user', 'route', '--', 'python3', str(mcp_dst)]
        if shutil.which('claude') and not dry:
            r = subprocess.run(cmd, capture_output=True, text=True)
            say('  registered' if r.returncode == 0 else f'  already registered or failed ({r.stderr.strip()[:120]}); manual: {" ".join(cmd)}')
        else:
            say(f'  register manually: {" ".join(cmd)}')

    say('[6/6] done. Restart Claude Code. Next (see README): install pi, Free Claude Code + Nvidia key,')
    say('      optional: trim-2 launcher scripts/claude-trim.sh, RTK, read-once hook, local Qwen4 (set "qwen_start_cmd" in ~/.config/route/config.json).')
    say('      Check: python3 ~/.claude/skills/route/route.py status')


if __name__ == '__main__':
    main()
