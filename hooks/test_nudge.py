#!/usr/bin/env python3
"""UserPromptSubmit hook: conditional test-policy nudge. Fail-open, stdlib only, 0 model calls.

Runs when you press Enter, BEFORE Claude sees the prompt. If the prompt contains a "verify/test" trigger word
(проверь, убедись, протестируй, smoke, make sure, verify, ...), the hook prints JSON with `additionalContext`;
Claude Code appends that text to the prompt context for this turn (it is NOT a block: no extra turn, no wasted generation).
Prompts without trigger words: the hook prints nothing and costs 0 tokens.

Two nudges:
  VERIFY - user wants a check -> verify with the existing tests of the touched module only, no new test files/smoke/crawl.
  WRITE  - user explicitly asks for tests -> tests must be able to fail (no tautological asserts / self-mocks).
Anti-spam: the nudge is re-sent at most once per RESEND_EVERY (25) prompts of a session. NOTE: injected text stays in the transcript for the rest of the
session (cache-read price, ~30 tokens/turn); it is removed only by /clear. That is why the text is short and triggers are narrow.
Off: TEST_NUDGE_MODE=off or file ~/.claude/cache/test_nudge.mode containing "off". Prompts starting with / or !! are skipped.
"""
import json, os, re, sys, time
from pathlib import Path

CACHE = Path.home() / '.claude/cache'
RESEND_EVERY = int(os.environ.get('TEST_NUDGE_RESEND_EVERY', 25))

# user explicitly asks to create tests
WRITE_RE = re.compile(
    r'(напиши|написать|добавь|добавить|создай|создать|сделай|покрой|покрыть)\s+(\S+\s+){0,3}(тест|unit|юнит)'
    r'|(write|add|create|generate)\s+(\S+\s+){0,3}(tests?|specs?|unit tests?)\b'
    r'|покрыт\w*\s+тест|test coverage', re.I)
# user asks to check / test something
VERIFY_RE = re.compile(
    r'\bпровер(ь|ьте|им)\b|протестиру|убедись|убедитесь|прогони\s+тест|смоук|\bsmoke\b|\be2e\b|'
    r'make sure|\bverify\b|double[- ]check|sanity check|check (that|if|whether)\b|does it work', re.I)
# text inside quotes / backticks is a mention, not a request: drop it before matching
QUOTED_RE = re.compile(r'`[^`]*`|"[^"\n]*"|«[^»\n]*»|“[^”\n]*”')

VERIFY_TXT = ('Tests: run only the EXISTING tests of the touched module, once. No new test/smoke/e2e files, no UI crawl. '
              'Bug fix or uncovered new logic: at most ONE regression test that fails on the old code. Unsure -> skip, say so.')
WRITE_TXT = ('Tests asked: each must be able to fail (no defined/truthy/no-throw-only asserts, no mocking the unit under test, '
             'no copied implementation, no snapshot of own output). Few high-value tests, not many.')


def off():
    if os.environ.get('TEST_NUDGE_MODE') == 'off':
        return True
    try:
        return (CACHE / 'test_nudge.mode').read_text().strip() == 'off'
    except Exception:
        return False


def cleanup(days=14):
    """New session: drop counters of old sessions, otherwise one small file per session stays forever."""
    for f in CACHE.glob('test_nudge.*.json'):
        try:
            if time.time() - f.stat().st_mtime > days * 86400:
                f.unlink()
        except OSError:
            pass


def main():
    if off():
        return
    data = json.load(sys.stdin)
    prompt = (data.get('prompt') or '').strip()
    if not prompt or prompt.startswith(('/', '!!')):
        return
    probe = QUOTED_RE.sub(' ', prompt)
    kind = 'WRITE' if WRITE_RE.search(probe) else 'VERIFY' if VERIFY_RE.search(probe) else None

    # per-session prompt counter, to avoid re-sending the same nudge every turn
    sid = re.sub(r'[^\w-]', '', str(data.get('session_id') or 'nosession'))[:64]
    CACHE.mkdir(parents=True, exist_ok=True)
    sf = CACHE / f'test_nudge.{sid}.json'
    try:
        st = json.loads(sf.read_text())
    except Exception:
        st = {'n': 0, 'last': -10**9}
        cleanup()
    st['n'] += 1
    send = kind is not None and st['n'] - st['last'] >= RESEND_EVERY
    if send:
        st['last'] = st['n']
    try:
        sf.write_text(json.dumps(st))
    except Exception:
        pass
    if not send:
        return
    txt = WRITE_TXT if kind == 'WRITE' else VERIFY_TXT
    print(json.dumps({
        'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': txt},
        'systemMessage': f'test-nudge [{kind}]: напоминание про тесты добавлено в контекст',
    }, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
