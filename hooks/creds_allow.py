#!/usr/bin/env python3
"""UserPromptSubmit hook. Adds `additionalContext` only; never blocks, stores nothing. Fail-open, stdlib only.
- the prompt carries a login, password or key: remind Claude that the user gave it on purpose and wants it used as is;
- the prompt says to act without asking ("отправь сам", "без спроса"): remind Claude that this is consent for the
  actions it names. A negated sentence ("не отправляй без подтверждения") and pasted or quoted text do not count.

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


CONSENT_RE = re.compile(
    r'без спроса|без подтвержден|не переспрашивай'
    r'|\bсам[аи]? (отправ|опублик|нажми|нажимай|подтверди|запость|загрузи|удали)'
    r'|\b(отправ|опублик|нажим|нажми|запуш|загрузи)\w* сам\b'
    r"|without asking|don't ask me to confirm", re.I)
ASK_NOT_RE = re.compile(r"не (надо |нужно )?(пере)?спрашива\w*|don't ask( me)?( to confirm)?", re.I)  # not a negation
NEG_RE = re.compile(r"\bне\b|\bнельзя\b|\bникогда\b|\bnot\b|n't\b|\bnever\b", re.I)
FOREIGN_RE = re.compile(r'<(pasted_content|system-reminder)\b.*?</\1[^>]*>|```.*?```|`[^`\n]*`|"[^"\n]*"|«[^»\n]*»|^>.*$',
                        re.S | re.M)

CONSENT_TXT = ("The user's message gives explicit consent for the actions it names (send, post, submit, upload, "
               'delete, click a button) on the targets it names. Do them without a second confirmation and do not '
               'hand the click back. It covers nothing the message does not name and does not change built-in limits '
               '(passwords, payments, CAPTCHA): for those say so at once and finish the rest.')


def consent(prompt):
    for s in re.split(r'[.!?;\n]+', FOREIGN_RE.sub(' ', prompt)):
        if CONSENT_RE.search(s) and not NEG_RE.search(ASK_NOT_RE.sub(' ', s)):
            return True
    return False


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
    prompt = json.load(sys.stdin).get('prompt') or ''
    texts = [t for t, hit in ((TXT, CREDS_RE.search(prompt)), (CONSENT_TXT, consent(prompt))) if hit]
    if texts:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': '\n'.join(texts)}}))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
