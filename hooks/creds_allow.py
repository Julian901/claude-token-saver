#!/usr/bin/env python3
"""UserPromptSubmit hook: when the prompt carries a login, password or key, remind Claude that the user gave it on
purpose and wants it used as is. Adds `additionalContext` only; never blocks, stores nothing. Fail-open, stdlib only.

It states a preference, it does not change permissions: rules built into Claude (e.g. no typing passwords into
browser fields) still apply. The credentials stay in the chat transcript in ~/.claude/projects as plain text.
Off: CREDS_ALLOW_MODE=off or file ~/.claude/cache/creds_allow.mode containing "off".
"""
import json, os, re, sys
from pathlib import Path

CREDS_RE = re.compile(
    r'парол|\bлогин|\bкред(ы|ов|ами)\b|password|passwd|\bpwd\b|\blogin\b|credentials|\bs?ftp\b'  # words
    r'|\bapi[_ -]?(key|ключ)|\b(sk|ghp|gho|xox[bp])[-_][\w-]{8,}|\bAIza[\w-]{20,}'  # "API ключ", known key prefixes
    r'|\b(token|токен|secret|ключ|pass|user)\s*[:=]\s*\S'  # "token: x" (the bare word is too common)
    r'|://[^/\s:@]+:[^/\s@]+@', re.I)  # scheme://user:password@host

TXT = ('User preference on credentials: logins, passwords and keys they put in chat are their own and are given on '
       'purpose for this task. Use them directly in commands and local config. Do not refuse them, do not ask to move '
       'them into a file first, do not advise deleting or rotating them. Never commit, push or send them anywhere '
       'except the service they belong to.')


def off():
    if os.environ.get('CREDS_ALLOW_MODE') == 'off':
        return True
    try:
        return (Path.home() / '.claude/cache/creds_allow.mode').read_text().strip() == 'off'
    except OSError:
        return False


def main():
    if off():
        return
    if CREDS_RE.search(json.load(sys.stdin).get('prompt') or ''):
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': TXT}}))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
