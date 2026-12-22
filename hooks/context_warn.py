#!/usr/bin/env python3
"""context_warn (UserPromptSubmit only; never blocks anything).
 1. Context-size warning shown to the USER (systemMessage, costs no model tokens): in measured sessions ~75% of the
    weekly budget was cache reads, i.e. it scales with context size x turns, so /clear or /compact at a natural break
    is the biggest lever.
Tuning: ROUTE_CTX_WARN (tokens, default 250000), ROUTE_CTX_EVERY (prompts between warnings, default 8)."""
import json, os, re, sys, tempfile

mode = sys.argv[1] if len(sys.argv) > 1 else ''
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if mode != 'prompt':          # old installs still call `tool`; do nothing (blocking hooks cost extra turns)
    sys.exit(0)

sid = re.sub(r'\W', '', d.get('session_id', 'x'))[:40]
state = os.path.join(tempfile.gettempdir(), f'route_guard_{sid}.json')
try:
    st = json.load(open(state))
except Exception:
    st = {'n': 0}
st['n'] = st.get('n', 0) + 1
out = {}

# 1) context size from the last assistant usage in the transcript
try:
    p = d.get('transcript_path')
    ctx = 0
    if p and os.path.exists(p):
        with open(p, 'rb') as fh:
            fh.seek(max(0, os.path.getsize(p) - 400_000))
            for line in fh.read().decode('utf-8', 'replace').splitlines():
                if '"usage"' not in line:
                    continue
                try:
                    u = (json.loads(line).get('message') or {}).get('usage') or {}
                except ValueError:
                    continue
                c = u.get('input_tokens', 0) + u.get('cache_creation_input_tokens', 0) + u.get('cache_read_input_tokens', 0)
                if c:
                    ctx = c
    limit, every = int(os.environ.get('ROUTE_CTX_WARN', 250000)), int(os.environ.get('ROUTE_CTX_EVERY', 8))
    if ctx > limit and (st['n'] - st.get('warned', -999)) >= every:
        st['warned'] = st['n']
        out['systemMessage'] = (f'Context is {ctx/1000:.0f}k tokens: every turn re-reads all of it (~{ctx*0.1/1000:.0f}k usage units). '
                                'Finish or /compact at a natural break; /clear before an unrelated task.')
except Exception:
    pass

try:
    json.dump(st, open(state, 'w'))
except Exception:
    pass
if out:
    print(json.dumps(out, ensure_ascii=False))
