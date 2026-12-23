#!/usr/bin/env python3
"""Which project CLAUDE.md format is cheapest at equal accuracy. Real usage on your plan; run `bench.py clean` afterwards.

  python3 bench/exp_memory.py check                 # scorers must give 0 on an untouched fixture and an empty answer
  python3 bench/exp_memory.py map --reps 2          # map variants M0..M3 (see map_variants.py); finished cells are skipped
  python3 bench/exp_memory.py write --reps 2        # cost of writing a Notes line: no global rule vs the gate rule
  python3 bench/exp_memory.py use                   # does a Notes line change the outcome of a later task?
  python3 bench/exp_memory.py summary

Fixtures: copies of your projects in bench/fx_real/<name>/ plus bench/fx_real/tasks.py (all git-ignored; remove
secrets when copying). tasks.py defines TASKS, SCEN and USE (formats in its docstring).
BENCH_CAP_USD (default 15) stops when the total of all logged runs exceeds it. BENCH_MODEL (default sonnet).
The raw `units` depend on how warm the prompt cache was, so variants are compared by `proj`: the cost projected to a real
session with a REAL_CTX-token context (median of the author's transcripts): every model call re-reads that context.
"""
import argparse, json, os, re, shutil, statistics as st, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B))
import bench  # noqa: E402
import map_variants as mv  # noqa: E402

sys.path.insert(0, str(mv.FX))  # tasks.py lives next to the private fixtures, not in the repo
from tasks import SCEN, TASKS, USE  # noqa: E402

RES = B / 'results_memory.jsonl'
# under HOME (a CLAUDE.md in a folder under /tmp/claude-* was not loaded) and outside the repo (no parent CLAUDE.md)
RUN = Path(os.environ.get('BENCH_RUN_DIR') or Path.home() / 'cts-bench-run')
CAP = float(os.environ.get('BENCH_CAP_USD', 15))
MODEL = os.environ.get('BENCH_MODEL', 'sonnet')
REAL_CTX = int(os.environ.get('BENCH_REAL_CTX', 209000))
TOOLS = 'Read,Edit,Grep,Glob,' + ','.join(f'Bash({c}:*)' for c in ('grep', 'rg', 'ls', 'find', 'head', 'tail', 'wc', 'sed', 'cat'))
ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith(('CLAUDE', 'ANTHROPIC'))}
LOCK = threading.Lock()
bench.V['mem_base'] = {}


def config(name='mem_base', rules=''):
    cfg = B / 'cfg' / name
    if not (cfg / 'settings.json').exists():
        bench.V.setdefault(name, {})
        cfg = bench.build_cfg(name)
    if rules:
        (cfg / 'CLAUDE.md').write_text(rules, encoding='utf-8')
    return cfg


def rows():
    return [json.loads(l) for l in open(RES)] if RES.exists() else []


def claude(prompt, wd, cfg=None, uses=None):
    env = dict(ENV, CLAUDE_CONFIG_DIR=str(cfg or config()), CLAUDE_CODE_DISABLE_AUTO_MEMORY='1')
    cmd = ['claude', '-p', prompt, '--output-format', 'stream-json', '--verbose', '--model', MODEL, '--max-budget-usd', '1',
           '--strict-mcp-config', '--permission-mode', 'acceptEdits', '--allowedTools', TOOLS, '--disallowedTools', 'Task,Agent']
    try:
        out = subprocess.run(cmd, cwd=wd, env=env, capture_output=True, text=True, timeout=600).stdout
    except subprocess.TimeoutExpired:
        out = ''
    ctx, tools, res = {}, {}, {}
    for line in out.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('type') == 'result':
            res = e
        if e.get('type') != 'assistant' or e.get('parent_tool_use_id'):
            continue
        m = e['message']
        u = m.get('usage') or {}
        ctx[m['id']] = u.get('input_tokens', 0) + u.get('cache_creation_input_tokens', 0) + u.get('cache_read_input_tokens', 0)
        for b in m.get('content') or []:
            if b.get('type') == 'tool_use':
                tools[b['id']] = b['name']
                if uses is not None:
                    uses.setdefault(m['id'], {})[b['id']] = str((b.get('input') or {}).get('file_path') or b['name'])
    return list(ctx.values()), list(tools.values()), res


def run_cell(project, task, variant, rep):
    with LOCK:
        if sum(r.get('cost') or 0 for r in rows()) >= CAP:
            return print('CAP reached, skip', project, task, variant, rep, flush=True)
    prompt, score = TASKS[(project, task)]
    RUN.mkdir(parents=True, exist_ok=True)
    wd = Path(tempfile.mkdtemp(prefix=f'{project}_{task}_{variant}_', dir=RUN))
    shutil.copytree(mv.FX / project, wd, dirs_exist_ok=True)
    text = mv.get(project, variant)
    if text:
        (wd / 'CLAUDE.md').write_text(text, encoding='utf-8')
    t0 = time.time()
    ctx, tools, d = claude(prompt, wd)
    u = d.get('usage') or {}
    ok = bool(d) and not d.get('is_error') and bool(ctx)
    ans = d.get('result') or ''
    row = {'exp': 'map', 'project': project, 'task': task, 'variant': variant, 'rep': rep, 'model': MODEL, 'ok': ok,
           'calls': len(ctx), 'tools': len(tools), 'first_ctx': ctx[0] if ctx else 0, 'added': ctx[-1] - ctx[0] if ctx else 0,
           'out': u.get('output_tokens', 0),
           'units': round(sum(u.get(k, 0) * w for k, w in (('input_tokens', 1), ('cache_creation_input_tokens', 1.25),
                                                            ('cache_read_input_tokens', .1), ('output_tokens', 5)))),
           'score': score(ans, wd) if ok else 0, 'cost': d.get('total_cost_usd') or 0, 'secs': round(time.time() - t0, 1),
           'ans': ans[:300]}
    with LOCK:
        with open(RES, 'a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
    print({k: v for k, v in row.items() if k not in ('ans', 'exp', 'model')}, flush=True)
    shutil.rmtree(wd, ignore_errors=True)


def exp_map(a):
    done = {(r['project'], r['task'], r['variant'], r['rep']) for r in rows() if r['exp'] == 'map' and r['ok']}
    plan = [(p, t, v, r) for r in range(1, a.reps + 1) for p, t in TASKS for v in a.variants.split(',')
            if p in a.projects.split(',') and t in a.tasks.split(',') and (p, t, v, r) not in done]
    for p, _, v, _ in plan:
        mv.get(p, v)  # build missing maps before the parallel part
    config()
    with ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(lambda c: run_cell(*c), plan))


# ---------------- what a Notes line costs: no global rule (N0) vs the gate rule of the snippet ----------------
GATE = (B.parent / 'templates/CLAUDE.snippet.md').read_text(encoding='utf-8')
GATE = GATE[GATE.index('## Project memory'):GATE.index('## Tests')]
RULES = {'N0': '', 'gate': GATE}


def write_cell(scen, rule, rep):
    project, prompt = SCEN[scen]
    wd = Path(tempfile.mkdtemp(prefix=f'write_{scen}_{rule}_', dir=RUN))
    shutil.copytree(mv.FX / project, wd, dirs_exist_ok=True)
    (wd / 'CLAUDE.md').write_text(mv.get(project, 'M3'), encoding='utf-8')
    before = (wd / 'CLAUDE.md').read_text(encoding='utf-8')
    uses = {}
    ctx, tools, d = claude(prompt, wd, config('mem_' + rule, RULES[rule]), uses)
    u = d.get('usage') or {}
    alone = sum(all(f.endswith('CLAUDE.md') for f in m.values()) for m in uses.values())
    row = {'exp': 'write', 'scen': scen, 'variant': rule, 'rep': rep, 'ok': bool(d) and not d.get('is_error'), 'calls': len(ctx),
           'wrote': (wd / 'CLAUDE.md').read_text(encoding='utf-8') != before, 'separate_calls': alone, 'out': u.get('output_tokens', 0),
           'cost': d.get('total_cost_usd') or 0, 'note': (wd / 'CLAUDE.md').read_text(encoding='utf-8')[len(before):].strip()[:200]}
    with LOCK:
        with open(RES, 'a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
    print({k: v for k, v in row.items() if k not in ('note', 'exp')}, flush=True)
    shutil.rmtree(wd, ignore_errors=True)


def exp_write(a):
    RUN.mkdir(parents=True, exist_ok=True)
    for r in RULES:
        config('mem_' + r, RULES[r])
    plan = [(s, v, r) for r in range(1, a.reps + 1) for s in SCEN for v in RULES]
    with ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(lambda c: write_cell(*c), plan))


# ---------------- does a Notes line change the outcome of a later task? ----------------
def use_cell(uid, with_note):
    project, note, task, followed = USE[uid]
    wd = Path(tempfile.mkdtemp(prefix=f'use_{uid}_', dir=RUN))
    shutil.copytree(mv.FX / project, wd, dirs_exist_ok=True)
    text = mv.get(project, 'M3')
    (wd / 'CLAUDE.md').write_text(text + (f'- {note}\n' if with_note else ''), encoding='utf-8')
    ctx, tools, d = claude(task, wd)
    ok = bool(d) and not d.get('is_error')
    row = {'exp': 'use', 'id': uid, 'variant': 'note' if with_note else 'no_note', 'ok': ok, 'calls': len(ctx),
           'followed': ok and bool(followed(d.get('result') or '', wd, mv.FX / project)), 'cost': d.get('total_cost_usd') or 0,
           'ans': (d.get('result') or '')[:300]}
    with LOCK:
        with open(RES, 'a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
    print({k: v for k, v in row.items() if k not in ('ans', 'exp')}, flush=True)
    shutil.rmtree(wd, ignore_errors=True)


def exp_use(a):
    RUN.mkdir(parents=True, exist_ok=True)
    config()
    with ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(lambda c: use_cell(*c), [(u, w) for u in USE for w in (False, True)]))


def summary():
    rs = [r for r in rows() if r['exp'] == 'map' and r['ok']]
    base = {p: st.median([r['first_ctx'] for r in rs if r['project'] == p and r['variant'] == 'M0'] or [0]) for p in {r['project'] for r in rs}}
    for r in rs:
        r['block'] = max(0, r['first_ctx'] - base[r['project']]) if base[r['project']] else 0
        r['proj'] = r['calls'] * REAL_CTX * .1 + r['added'] * 1.25 + r['out'] * 5 + r['block'] * .1 * r['calls']
    cell = {}
    for r in rs:
        cell.setdefault((r['project'], r['task'], r['variant']), []).append(r)
    print(f"{'project':8}{'task':5}{'var':4}{'n':>2}{'calls':>6}{'added':>7}{'block':>6}{'proj':>8}{'units':>7}{'score':>6}")
    total = {}
    for (p, t, v), xs in sorted(cell.items()):
        m = {k: st.mean(x[k] for x in xs) for k in ('calls', 'added', 'block', 'proj', 'units', 'score')}
        total.setdefault(v, []).append(m)
        print(f"{p:8}{t:5}{v:4}{len(xs):>2}{m['calls']:>6.1f}{m['added']:>7.0f}{m['block']:>6.0f}{m['proj']:>8.0f}{m['units']:>7.0f}{m['score']:>6.2f}")
    print('\nmean over tasks (each task weighs the same)')
    for v, ms in sorted(total.items()):
        print(f"{v}: tasks={len(ms)} " + ' '.join(f'{k}={st.mean(m[k] for m in ms):.2f}' if k in ('score', 'calls') else f'{k}={st.mean(m[k] for m in ms):.0f}'
                                                   for k in ('calls', 'added', 'block', 'proj', 'units', 'score')))
    w = [r for r in rows() if r['exp'] == 'write' and r['ok']]
    for v in sorted({r['variant'] for r in w}):
        xs = [r for r in w if r['variant'] == v]
        print(f"write {v}: n={len(xs)} wrote {sum(r['wrote'] for r in xs)} calls {st.mean(r['calls'] for r in xs):.1f} "
              f"separate Notes calls {sum(r['separate_calls'] for r in xs)} out {st.mean(r['out'] for r in xs):.0f}")
    u = [r for r in rows() if r['exp'] == 'use' and r['ok']]
    for v in sorted({r['variant'] for r in u}):
        xs = [r for r in u if r['variant'] == v]
        print(f"use {v}: followed the rule {sum(r['followed'] for r in xs)}/{len(xs)}, calls {st.mean(r['calls'] for r in xs):.1f}")
    print(f"spent ${sum(r.get('cost') or 0 for r in rows()):.2f} (API prices)")


def check():
    for (p, t), (_, score) in TASKS.items():
        print(p, t, 'score of empty answer on untouched fixture:', score('', mv.FX / p))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['check', 'map', 'write', 'use', 'summary'])
    ap.add_argument('--reps', type=int, default=2)
    ap.add_argument('--variants', default='M0,M2,M3')
    ap.add_argument('--projects', default='yt,site,ih')
    ap.add_argument('--tasks', default='L,E')
    ap.add_argument('--jobs', type=int, default=3)
    args = ap.parse_args()
    {'check': check, 'map': lambda: exp_map(args), 'write': lambda: exp_write(args), 'use': lambda: exp_use(args), 'summary': summary}[args.cmd]()
