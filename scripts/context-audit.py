#!/usr/bin/env python3
"""context-audit: find skills / plugins / MCP servers that sit in the context every turn but are never used.

Read-only. Changes nothing. Token numbers are estimates (chars / 4).
Why: independent measurement (arXiv 2609.22114) found that removing tool/skill definitions the agent never needs
is the only reproducibly positive saving: it is a fixed block re-read on every turn, and it cannot lower answer
quality because the removed items are never invoked.

Usage: python3 scripts/context-audit.py [--days 30]
"""
import argparse, collections, glob, json, os, re, time

HOME = os.path.expanduser('~')
CL = os.path.join(HOME, '.claude')


def frontmatter(path):
    try:
        t = open(path, encoding='utf-8', errors='replace').read()
    except OSError:
        return None
    m = re.match(r'---\s*\n(.*?)\n---', t, re.S)
    if not m:
        return None
    fm = m.group(1)
    name = re.search(r'^name:\s*(.+)$', fm, re.M)
    d = re.search(r'^description:\s*(.*?)(?=^\w[\w-]*:|\Z)', fm, re.M | re.S)
    desc = re.sub(r'^[>|][-+]?\s*', '', d.group(1).strip()) if d else ''
    desc = re.sub(r'\s+', ' ', desc.strip('\'"'))
    return (name.group(1).strip() if name else os.path.basename(os.path.dirname(path))), desc


def usage(days):
    """Count Skill tool calls and MCP tool calls in recent transcripts."""
    skills, mcp, since = collections.Counter(), collections.Counter(), time.time() - days * 86400
    for f in glob.glob(os.path.join(CL, 'projects', '*', '*.jsonl')):
        if os.path.getmtime(f) < since:
            continue
        for line in open(f, errors='ignore'):
            if '"tool_use"' not in line:
                continue
            try:
                blocks = (json.loads(line).get('message') or {}).get('content') or []
            except ValueError:
                continue
            for b in blocks:
                if not (isinstance(b, dict) and b.get('type') == 'tool_use'):
                    continue
                n = b.get('name', '')
                if n == 'Bash':  # skills that are run as scripts (e.g. route) are not invoked via the Skill tool
                    for m in re.finditer(r'skills/([\w.-]+)/', (b.get('input') or {}).get('command', '')):
                        skills[m.group(1)] += 1
                elif n == 'Skill':
                    s = (b.get('input') or {}).get('skill', '')
                    skills[s] += 1
                    skills[s.split(':')[-1]] += 1
                elif n.startswith('mcp__'):
                    mcp[n.split('__')[1]] += 1
    return skills, mcp


def load_json(p):
    try:
        return json.load(open(p))
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=30)
    days = ap.parse_args().days
    skills_used, mcp_used = usage(days)
    settings = load_json(os.path.join(CL, 'settings.json'))
    enabled = {k for k, v in (settings.get('enabledPlugins') or {}).items() if v}
    overrides = settings.get('skillOverrides') or {}
    rows = []  # (tokens, kind, name, used, how_to_remove)

    # user skills
    for f in glob.glob(os.path.join(CL, 'skills', '*', 'SKILL.md')):
        fm = frontmatter(f)
        if fm and overrides.get(fm[0]) not in ('off', 'user-invocable-only', 'name-only'):
            rows.append(((len(fm[0]) + len(fm[1])) // 4, 'skill', fm[0], skills_used[fm[0]],
                         f'settings.json: "skillOverrides": {{"{fm[0]}": "name-only"}}  (or "off")'))

    # plugins: skills + agents are listed to the model every turn
    plugin_tokens = collections.defaultdict(lambda: [0, 0, 0])  # tokens, items, used items
    inst = load_json(os.path.join(CL, 'plugins', 'installed_plugins.json')).get('plugins', {})
    for pid, entries in inst.items():
        if pid not in enabled or not entries:
            continue
        root = entries[0].get('installPath', '')
        pname = pid.split('@')[0]
        for f in glob.glob(os.path.join(root, 'skills', '*', 'SKILL.md')) + glob.glob(os.path.join(root, 'agents', '*.md')):
            fm = frontmatter(f)
            if not fm:
                continue
            tok = (len(fm[0]) + len(fm[1])) // 4
            plugin_tokens[pid][0] += tok
            plugin_tokens[pid][1] += 1
            if skills_used[fm[0]] or skills_used[f'{pname}:{fm[0]}']:
                plugin_tokens[pid][2] += 1
    for pid, (tok, n, used) in plugin_tokens.items():
        # a plugin is "unused" when almost none of its skills/agents were ever invoked
        rows.append((tok, 'plugin', f'{pid} ({used} of {n} skills/agents ever used)', 0 if used <= max(1, n // 10) else used,
                     f'/plugin uninstall {pid}   (skillOverrides does NOT work on plugin skills)'))

    # user-level MCP servers (tool names/schemas; deferred by tool search, but still listed)
    cj = load_json(os.path.join(HOME, '.claude.json'))
    for name in (cj.get('mcpServers') or {}):
        rows.append((300, 'mcp', name, mcp_used[name], f'claude mcp remove {name} -s user   (~300 tok is a rough guess)'))

    # always-loaded instruction files
    for p in (os.path.join(CL, 'CLAUDE.md'),):
        if os.path.exists(p):
            rows.append((os.path.getsize(p) // 4, 'CLAUDE.md', p.replace(HOME, '~'), -1,
                         'keep short: move rarely needed rules into a skill'))

    rows.sort(key=lambda r: -r[0])
    print(f'Context audit, usage window: last {days} days. Tokens = chars/4 estimate, paid on EVERY turn (cache-read price).\n')
    unused = 0
    for tok, kind, name, used, how in rows:
        flag = 'always on' if used < 0 else (f'used {used}x' if used else 'UNUSED')
        print(f'{tok:>6} tok  {kind:<9} {name}  [{flag}]')
        if used == 0:
            unused += tok
            print(f'            -> {how}')
    print(f'\nRemovable with no behaviour change (never used): ~{unused} tok per turn.')
    print('Not visible to this script: skills/connectors supplied by the desktop app or claude.ai '
          '(turn them off in the app settings / connectors menu) and built-in tools.')


if __name__ == '__main__':
    main()
