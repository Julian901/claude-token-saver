#!/usr/bin/env python3
"""Context profiles: choose how many tools and skills a NEW session starts with. 0 Claude tokens, stdlib only, fail-open.

  full - nothing is turned off
  slim - page publishing (Artifact), ScheduleWakeup, plugin/skill suggestions are off, a few rarely used skills keep only their name

Claude Code reads the tool list when a session is created, so a switch applies to the next session, not the current one.
Use: type "ctx slim" as a chat message (UserPromptSubmit hook blocks it, so it costs nothing), then open a new chat,
or run: python3 ctx_profile.py slim. "ctx" alone shows the current profile.
The profile is global: writes ~/.claude/settings.json (backup: *.bak-ctx) and removes only what it added itself.
"""
import json, re, shutil, sys
from pathlib import Path

SETTINGS = Path.home() / '.claude/settings.json'
STATE = Path.home() / '.claude/cache/ctx_profile.json'
SLIM_DENY = ['Artifact', 'ScheduleWakeup', 'mcp__claude-artifacts', 'SearchPlugins', 'SuggestPluginInstall', 'SuggestSkills']
NAME_ONLY = ['artifact-capabilities', 'claude-approvals', 'plugin-authoring', 'eval-builder',
             'anthropic-skills:iphone-widget-builder', 'anthropic-skills:android-widget-builder', 'anthropic-skills:skill-creator']
PROFILES = {'full': ([], []), 'slim': (SLIM_DENY, NAME_ONLY)}


def state():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {'profile': 'full', 'deny': [], 'skills': []}


def apply(profile):
    path = SETTINGS
    s = json.loads(path.read_text()) if path.exists() else {}  # broken JSON raises: never overwrite it
    old, (deny, names) = state(), PROFILES[profile]
    perms, skills = s.setdefault('permissions', {}), s.setdefault('skillOverrides', {})
    kept = [d for d in perms.get('deny', []) if d not in old['deny']]
    added = [d for d in deny if d not in kept]
    perms['deny'] = kept + added
    for n in old['skills']:
        if skills.get(n) == 'name-only':
            del skills[n]
    mine = [n for n in names if n not in skills]
    skills.update({n: 'name-only' for n in mine})
    if not perms['deny']:
        del perms['deny']
    for k in ('permissions', 'skillOverrides'):
        if not s[k]:
            del s[k]
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, str(path) + '.bak-ctx')
    path.write_text(json.dumps(s, indent=2, ensure_ascii=False) + '\n')
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({'profile': profile, 'deny': added, 'skills': mine}))


def main():
    if len(sys.argv) > 1:  # command line
        if sys.argv[1] not in PROFILES:
            sys.exit('usage: ctx_profile.py full|slim')
        apply(sys.argv[1])
        print(f'{sys.argv[1]} (applies to new sessions)')
        return
    data = json.load(sys.stdin)
    if data.get('hook_event_name') == 'SessionStart':  # systemMessage is shown to the user only, not added to the context
        print(json.dumps({'systemMessage': f"Context profile: {state()['profile']}. Change: send 'ctx full|slim', then open a new chat."}))
        return
    m = re.fullmatch(r'\s*ctx(?:\s+(full|slim))?\s*', data.get('prompt') or '', re.I)
    if not m:
        return
    if m.group(1):
        apply(m.group(1).lower())
        reason = f'Profile {m.group(1).lower()} saved. Open a NEW chat to use it.'
    else:
        reason = f"Current profile: {state()['profile']}. Options: ctx full | ctx slim."
    print(json.dumps({'decision': 'block', 'reason': reason}))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(f'ctx_profile: {e}', file=sys.stderr)
        sys.exit(1)  # non-blocking error: the message goes through
