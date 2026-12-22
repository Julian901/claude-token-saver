#!/usr/bin/env python3
"""UserPromptSubmit hook: ask local Qwen whether the new prompt starts a NEW unrelated task (-> /clear) or
continues the current one. Fail-open: any error/timeout/server down = allow.
Measured 2026-12-21: editing the previous message instead of sending a follow-up saves ~0, so FOLLOWUP is not flagged;
a long context is what costs (~0.1 x context per model call), so NEW is flagged only when context >= PROMPT_GATE_MIN_CTX tokens
(default 50000, real usage taken from the transcript).  `block` costs 0 model tokens; start the prompt with `!!` to send anyway.

Mode (env PROMPT_GATE_MODE or ~/.claude/cache/prompt_gate.mode): block (default) | warn | off
Log: ~/.claude/cache/prompt_gate.jsonl  (review it to tune; blocked text is saved there too)
"""
import json, os, sys, time, urllib.request
from pathlib import Path

HOME = Path.home()
CACHE = HOME / '.claude/cache'
URL = 'http://127.0.0.1:18742'
TIMEOUT = 8  # hook timeout in settings must be larger
MIN_PRIOR = 1  # need at least this many earlier user prompts to judge

SYS = """You classify a developer's NEW message to a coding assistant relative to the PREVIOUS one.
Answer with exactly one word:
FOLLOWUP - new message is a small addition/correction/afterthought to the previous request (should have been in the same message).
NEW - new message starts a different, unrelated task or topic.
CONTINUE - new message is a normal next step, answer, question about the result, or approval on the same task.
Questions, short confirmations ("ok", "да", "делай") and anything unclear = CONTINUE."""


def mode():
    m = os.environ.get('PROMPT_GATE_MODE')
    if not m:
        try:
            m = (CACHE / 'prompt_gate.mode').read_text().strip()
        except Exception:
            m = 'block'
    return m


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return ' '.join(b.get('text', '') for b in content if isinstance(b, dict) and b.get('type') == 'text')
    return ''


def read_transcript(path):
    users, last_asst, size = [], '', 0
    ctx_tok = 0
    try:
        size = os.path.getsize(path)
        for line in open(path, encoding='utf-8'):
            try:
                e = json.loads(line)
            except Exception:
                continue
            if e.get('isSidechain') or e.get('isMeta'):
                continue
            msg = e.get('message') or {}
            if e.get('type') == 'user':
                t = text_of(msg.get('content')).strip()
                if t and not t.startswith(('<', '[Request interrupted')):
                    users.append((t, e.get('timestamp', '')))
            elif e.get('type') == 'assistant':
                u = msg.get('usage') or {}
                c_ = u.get('input_tokens', 0) + u.get('cache_creation_input_tokens', 0) + u.get('cache_read_input_tokens', 0)
                if c_:
                    ctx_tok = c_
                t = text_of(msg.get('content')).strip()
                if t:
                    last_asst = t
    except Exception:
        pass
    return users, last_asst, ctx_tok or size // 4


def ask(prompt_txt):
    body = {
        'model': 'qwen4-local',
        'messages': [{'role': 'system', 'content': SYS}, {'role': 'user', 'content': prompt_txt}],
        'max_tokens': 8, 'temperature': 0,
        'chat_template_kwargs': {'enable_thinking': False, 'reasoning_effort': 'off'},
    }
    req = urllib.request.Request(URL + '/v1/chat/completions', json.dumps(body).encode(),
                                 {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        out = json.load(r)['choices'][0]['message'].get('content') or ''
    out = out.strip().upper()
    for k in ('FOLLOWUP', 'NEW', 'CONTINUE'):
        if k in out:
            return k
    return 'CONTINUE'


def main():
    m = mode()
    if m == 'off':
        return
    data = json.load(sys.stdin)
    prompt = (data.get('prompt') or '').strip()
    if not prompt or prompt.startswith(('/', '!!')):
        return
    users, last_asst, ctx_tok = read_transcript(data.get('transcript_path', ''))
    # transcript may already contain the current prompt; drop it
    if users and users[-1][0] == prompt:
        users = users[:-1]
    if len(users) < MIN_PRIOR:
        return
    prev = users[-1][0][:700]
    if ctx_tok < int(os.environ.get('PROMPT_GATE_MIN_CTX', 50000)):
        return  # small context: clearing would save little, skip the Qwen call entirely
    # server down -> allow immediately (cold start is too slow for a hook)
    try:
        urllib.request.urlopen(URL + '/health', timeout=0.7).read()
    except Exception:
        return
    ctx = (f"PREVIOUS user message:\n{prev}\n\nAssistant's last reply (truncated):\n{last_asst[:400]}\n\n"
           f"NEW user message:\n{prompt[:700]}")
    t0 = time.time()
    try:
        verdict = ask(ctx)
    except Exception:
        return
    ms = int((time.time() - t0) * 1000)
    approx_tok = ctx_tok
    CACHE.mkdir(parents=True, exist_ok=True)
    with open(CACHE / 'prompt_gate.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps({'ts': time.time(), 'mode': m, 'verdict': verdict, 'ms': ms, 'ctx_tok': approx_tok,
                            'prev': prev[:200], 'new': prompt[:2000]}, ensure_ascii=False) + '\n')
    min_ctx = int(os.environ.get('PROMPT_GATE_MIN_CTX', 50000))
    if verdict != 'NEW' or approx_tok < min_ctx:
        return
    tip = f'новая задача, а в контексте уже ~{approx_tok // 1000}k токенов (каждый ход перечитывает их) → лучше /clear или новый чат'
    if m == 'block':
        print(json.dumps({'decision': 'block',
                          'reason': f'prompt-gate: {tip}. Текст сохранён в ~/.claude/cache/prompt_gate.jsonl. '
                                    f'Отправить всё равно: начни сообщение с "!!"'}, ensure_ascii=False))
    else:
        print(json.dumps({'systemMessage': f'prompt-gate [{verdict}, {ms}ms]: {tip}'}, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
