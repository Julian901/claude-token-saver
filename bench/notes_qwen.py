#!/usr/bin/env python3
"""Who writes better Notes lines: Claude (the in-chat gate rule) or the local Qwen in the background (0 Claude tokens)?

  python3 bench/notes_corpus.py          # first: cut real transcripts into segments
  python3 bench/notes_qwen.py label      # gold labels, one headless Opus call (check them by eye afterwards)
  python3 bench/notes_qwen.py claude     # Sonnet applies the same rule to each segment
  python3 bench/notes_qwen.py qwen       # Qwen applies the same rule (qwen_think: with reasoning)
  python3 bench/notes_qwen.py judge      # Opus grades every written line against the chat
  python3 bench/notes_qwen.py summary    # precision / recall per writer

All files live in bench/fx_real/_notes/ (git-ignored: your own chat history).
"""
import json, re, subprocess, sys, tempfile
from pathlib import Path

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B))
import bench  # noqa: E402
import exp_memory as em  # noqa: E402
import map_variants as mv  # noqa: E402

D = mv.FX / '_notes'
GATE = (B.parent / 'templates/CLAUDE.snippet.md').read_text(encoding='utf-8')
GATE = GATE[GATE.index('## Project memory'):GATE.index('## Tests')]
WRITER = ('You keep the "## Notes" of a project memory file that every future chat of this project reads. Rules:\n' + GATE +
          '\nBelow is a part of a chat in this project. Reply with exactly one line: "NOTE: <the fact>" (in the language of the chat, '
          'max 35 words) if it left a fact that passes all four conditions, otherwise exactly "NONE". Default is NONE.')


def segments():
    return [json.loads(l) for l in open(D / 'segments.jsonl', encoding='utf-8')]


def load(name):
    f = D / f'{name}.json'
    return json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}


def save(name, data):
    (D / f'{name}.json').write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')


def claude(system, user, model):
    cfg = em.config()
    env = dict(em.ENV, CLAUDE_CONFIG_DIR=str(cfg), CLAUDE_CODE_DISABLE_AUTO_MEMORY='1')
    cmd = ['claude', '-p', '--output-format', 'json', '--model', model, '--system-prompt', system, '--tools', '',
           '--strict-mcp-config', '--max-budget-usd', '2']
    with tempfile.TemporaryDirectory() as t:
        d = json.loads(subprocess.run(cmd, cwd=t, env=env, input=user, capture_output=True, text=True, timeout=900).stdout)
    if d.get('is_error'):
        raise SystemExit(f"claude error: {str(d.get('result'))[:300]}")
    with open(D / 'cost.log', 'a') as f:
        f.write(f"{model} {d.get('total_cost_usd')}\n")
    return d['result'].strip()


def json_in(text):
    return json.loads(re.search(r'\[.*\]', text, re.S).group(0))


def label():
    system = ('You are labelling a test set. Project memory rules:\n' + GATE +
              '\nFor every chat segment decide strictly whether it left a fact that passes all four conditions. Reply with a JSON '
              'array only: [{"id": "...", "durable": true|false, "fact": "<the fact(s) worth keeping, in the chat language, or empty>"}]')
    user = '\n\n'.join(f"### id={s['id']} project={s['project']}\n{s['text']}" for s in segments())
    save('gold', {x['id']: x for x in json_in(claude(system, user, 'opus'))})
    for i, x in load('gold').items():
        print(i, 'YES' if x['durable'] else 'no ', x['fact'][:140])


def write(writer):
    out = load(writer)
    todo = [s for s in segments() if s['id'] not in out]

    def one(s, call):
        r = call(f"Project: {s['project']}\n\n{s['text']}")
        m = re.search(r'NOTE:\s*(.+)', r)
        out[s['id']] = m.group(1).strip()[:300] if m else ''
        save(writer, out)
        print(s['id'], out[s['id']][:120] or 'NONE', flush=True)

    if writer == 'claude':
        for s in todo:
            one(s, lambda u: claude(WRITER, u, 'sonnet'))
        return
    think = writer == 'qwen_think'

    def qwen(u):
        if not think:
            return mv.ask(WRITER, u, 150)
        body = {'model': 'qwen4-local', 'messages': [{'role': 'system', 'content': WRITER}, {'role': 'user', 'content': u}],
                'max_tokens': 3000, 'temperature': 0, 'chat_template_kwargs': {'enable_thinking': True, 'reasoning_effort': 'high'}}
        _, raw = mv.pg._http('POST', '/v1/chat/completions', json.dumps(body).encode(), timeout=900)
        return json.loads(raw)['choices'][0]['message'].get('content') or ''

    with mv.Qwen():
        for s in todo:
            one(s, qwen)


def judge():
    writers = [w for w in ('claude', 'qwen', 'qwen_think') if (D / f'{w}.json').exists()]
    lines = {w: load(w) for w in writers}
    blocks = []
    for s in segments():
        cand = {f'{w}': lines[w][s['id']] for w in writers if lines[w].get(s['id'])}
        if cand:
            gold = load('gold')[s['id']]['fact'] or '(nothing expected)'
            blocks.append(f"### id={s['id']}\n{s['text']}\nREFERENCE: {gold}\nCANDIDATES: {json.dumps(cand, ensure_ascii=False)}")
    system = ('Grade candidate project-memory lines. Rules:\n' + GATE + '\nA candidate is "good" only if the chat supports it (nothing '
              'invented or distorted) AND it passes all four conditions; it may differ from REFERENCE. Otherwise "bad". Reply with a JSON '
              'array only: [{"id": "...", "grades": {"<writer>": "good"|"bad"}}]')
    save('grades', {x['id']: x['grades'] for x in json_in(claude(system, '\n\n'.join(blocks), 'opus'))})
    summary()


def summary():
    gold, grades = load('gold'), load('grades')
    pos = [i for i, x in gold.items() if x['durable']]
    print(f'segments {len(gold)}, with a durable fact {len(pos)}')
    for w in ('claude', 'qwen', 'qwen_think'):
        out = load(w)
        if not out:
            continue
        wrote = [i for i, v in out.items() if v]
        good = [i for i in wrote if grades.get(i, {}).get(w) == 'good']
        hit = [i for i in good if i in pos]
        print(f'{w:11} wrote {len(wrote):>2}  good {len(good):>2}  precision {len(good) / max(1, len(wrote)):.2f}  '
              f'recall {len(hit) / max(1, len(pos)):.2f}  false lines on empty segments {sum(i not in pos for i in wrote)}')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd in ('claude', 'qwen', 'qwen_think'):
        write(cmd)
    elif cmd in ('label', 'judge', 'summary'):
        {'label': label, 'judge': judge, 'summary': summary}[cmd]()
    else:
        sys.exit(__doc__)
