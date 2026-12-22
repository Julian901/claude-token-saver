#!/usr/bin/env python3
"""A/B runner for token-saving ideas. Every variant gets its own isolated CLAUDE_CONFIG_DIR, the same task runs headless
(`claude -p --output-format json`) and the real usage numbers are turned into weighted units
(input 1, cache write 1.25, cache read 0.1, output 5 - community estimate; Anthropic publishes no exact formula).

  python3 bench/gen_fixtures.py            # once: creates bench/fx_src (synthetic repo, log, screenshot, ...)
  python3 bench/bench.py group tax         # a predefined group of runs
  python3 bench/bench.py summary           # medians per variant/task
  python3 bench/bench.py clean             # REQUIRED afterwards: deletes the config dirs that hold a copy of your login

WARNING: the config dirs contain a copy of ~/.claude/.credentials.json (headless claude needs a login). `clean` removes them.
Runs cost real usage on your plan (~$0.06-0.25 each at API prices). BENCH_CAP_USD stops a group when exceeded."""
import json, os, re, shutil, subprocess, sys, time
from pathlib import Path

B = Path(__file__).resolve().parent
REPO = B.parent
HOME = Path.home()
RES = B / 'results.jsonl'
CAP_USD = float(os.environ.get('BENCH_CAP_USD', 10))
W = dict(inp=1.0, cw=1.25, cr=0.1, out=5.0)
CAVEMAN = ("CAVEMAN MODE (full) ON: terse fragments, no filler/pleasantries/recaps, keep all facts. Max ~6 short lines per answer, "
           "no tables/headers, result + next decision only. Normal style only for code, commands, commits.")

COMP = {  # name -> (event, matcher, command)
    'caveman': ('UserPromptSubmit', None, f"echo '{CAVEMAN}'"),
    'context_warn': ('UserPromptSubmit', None, f'python3 {REPO}/hooks/context_warn.py prompt'),
    'gate': ('UserPromptSubmit', None, f'python3 {REPO}/hooks/prompt_gate.py'),
    'dummy_read_hook': ('PreToolUse', 'Read', 'true'),  # a no-op hook: shows what merely having a hook costs
}
V = {  # variant -> hooks, claudemd (use templates/CLAUDE.snippet.md), env
    'base': {}, 'claudemd': {'claudemd': True}, 'caveman': {'hooks': ['caveman']}, 'context_warn': {'hooks': ['context_warn']},
    'dummy_read_hook': {'hooks': ['dummy_read_hook']},
    'full': {'hooks': ['caveman', 'context_warn', 'gate'], 'claudemd': True, 'env': {'CLAUDE_AUTOCOMPACT_PCT_OVERRIDE': '40'}},
}

def build_cfg(name):
    v = V[name]; d = B / 'cfg' / name
    shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    shutil.copy(HOME / '.claude.json', d / '.claude.json')
    shutil.copy(HOME / '.claude/.credentials.json', d / '.credentials.json'); os.chmod(d / '.credentials.json', 0o600)
    hooks = {}
    for c in v.get('hooks', []):
        ev, matcher, cmd = COMP[c]
        e = {'hooks': [{'type': 'command', 'command': cmd, 'timeout': 15}]}
        if matcher: e['matcher'] = matcher
        hooks.setdefault(ev, []).append(e)
    (d / 'settings.json').write_text(json.dumps({'hooks': hooks, 'env': v.get('env', {})}))
    if v.get('claudemd'):
        (d / 'CLAUDE.md').write_text((REPO / 'templates/CLAUDE.snippet.md').read_text())
    return d

TASKS = {  # id -> (fixture, prompt, scorer(answer, workdir) -> 0..1)
 'T1': ('f1', "In this repository find: (1) the invoice-sync worker timeout in ms, (2) the function that computes the loyalty discount cap, (3) the env var naming the S3 bucket for exports, (4) the file that defines the HTTP 418 handler, (5) the default page size of the audit API. Answer as a 5-item list.",
        lambda o, d: sum(x in o for x in ['4180', 'loyalty_discount_cap', 'ACME_EXPORTS_S3_BUCKET', 'handle_418', '37']) / 5),
 'T2': ('f2', "In app.log find: (1) the request id of the 500 deadlock error, (2) the host that was OOM-killed, (3) the host with clock skew. Answer in 3 short lines.",
        lambda o, d: sum(x in o for x in ['55501234', 'app-06', 'app-07']) / 3),
 'T6': ('f5', "Reply with exactly: ok", lambda o, d: float('ok' in o.lower())),
 'T7': ('f5', "Explain the differences between TCP and UDP in detail with examples of when to use each.",
        lambda o, d: sum(bool(re.search(x, o, re.I)) for x in ['handshake', 'reliab', 'order', 'congestion', 'latency', 'DNS', 'stream|video', 'checksum']) / 8),
 'T5a': ('f5', "Edit config.py one step at a time: set SETTING_010 to 1010, then SETTING_050 to 1050, SETTING_100 to 1100, SETTING_150 to 1150, SETTING_200 to 1200. After EACH edit re-read the whole config.py with the Read tool to confirm before the next edit.",
         lambda o, d: sum(f'SETTING_{n:03d} = 1{n:03d}' in (Path(d) / 'config.py').read_text() for n in (10, 50, 100, 150, 200)) / 5),
}

def run(variant, task, rep, model='sonnet'):
    cfg = B / 'cfg' / variant
    if not (cfg / 'settings.json').exists():
        cfg = build_cfg(variant)
    fx, prompt, score = TASKS[task]
    wd = B / 'run' / f'{variant}_{task}_{rep}_{int(time.time())}'
    shutil.copytree(B / 'fx_src' / fx, wd)
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(cfg))
    for k in ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_CHILD_SESSION', 'CLAUDE_CODE_ENTRYPOINT'):
        env.pop(k, None)
    env.update(json.load(open(cfg / 'settings.json')).get('env', {}))
    t0 = time.time()
    cmd = ['claude', '-p', prompt, '--output-format', 'json', '--model', model, '--max-budget-usd', '1.5',
           '--allowedTools', 'Bash,Read,Edit,Write,Grep,Glob', '--permission-mode', 'acceptEdits']
    try:
        d = json.loads(subprocess.run(cmd, cwd=wd, env=env, capture_output=True, text=True, timeout=900).stdout)
    except Exception as e:
        d = {'is_error': True, 'result': f'RUNNER ERROR {e}', 'usage': {}}
    mu = d.get('modelUsage') or {}
    g = lambda k, u: sum(m.get(k, 0) for m in mu.values()) or d['usage'].get(u, 0)
    inp, cw, cr, out = g('inputTokens', 'input_tokens'), g('cacheCreationInputTokens', 'cache_creation_input_tokens'), g('cacheReadInputTokens', 'cache_read_input_tokens'), g('outputTokens', 'output_tokens')
    res = d.get('result') or ''
    row = {'variant': variant, 'task': task, 'rep': rep, 'ok': not d.get('is_error'), 'turns': d.get('num_turns'), 'in': inp, 'cw': cw, 'cr': cr, 'out': out,
           'units': round(inp * W['inp'] + cw * W['cw'] + cr * W['cr'] + out * W['out']), 'cost': d.get('total_cost_usd'),
           'secs': round(time.time() - t0, 1), 'score': score(res, wd) if not d.get('is_error') else 0, 'ans': res[:300]}
    with open(RES, 'a') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')
    shutil.rmtree(wd, ignore_errors=True)
    return row

GROUPS = {
 'tax': [(v, 'T6', r) for v in ('base', 'claudemd', 'caveman', 'context_warn', 'full') for r in (1, 2)],      # fixed cost per turn of each piece
 'caveman': [(v, 'T7', r) for v in ('base', 'caveman') for r in (1, 2, 3)],                                  # output-token saving
 'read_hook': [(v, 'T5a', r) for v in ('base', 'dummy_read_hook') for r in (1, 2, 3)],                       # what an (empty) Read hook costs
 'search': [(v, t, r) for v in ('base', 'full') for t in ('T1', 'T2') for r in (1, 2, 3)],
}

def summary():
    import statistics as st, collections
    g = collections.defaultdict(list)
    for l in open(RES):
        r = json.loads(l); g[(r['variant'], r['task'])].append(r)
    print(f"{'variant':16}{'task':5}{'n':>3}{'units med':>11}{'min-max':>16}{'turns':>6}{'out':>7}{'secs':>6}{'score':>6}")
    for (v, t), xs in sorted(g.items(), key=lambda k: (k[0][1], k[0][0])):
        u = [x['units'] for x in xs]
        print(f"{v:16}{t:5}{len(xs):>3}{st.median(u):>11.0f}{min(u):>8}-{max(u):<7}{st.median([x['turns'] or 0 for x in xs]):>6.0f}{st.median([x['out'] for x in xs]):>7.0f}{st.median([x['secs'] for x in xs]):>6.0f}{st.mean([x['score'] for x in xs]):>6.2f}")

if __name__ == '__main__':
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == 'run':
        print(json.dumps(run(a[1], a[2], int(a[3])), ensure_ascii=False))
    elif a[0] == 'group':
        total = 0
        for v, t, r in GROUPS[a[1]]:
            row = run(v, t, r); total += row['cost'] or 0
            print(f"{v} {t} #{r}: units={row['units']} turns={row['turns']} score={row['score']} ${row['cost']:.3f} ok={row['ok']}", flush=True)
            if total > CAP_USD:
                print('CAP HIT, abort'); break
        print('group cost $%.2f' % total)
    elif a[0] == 'summary':
        summary()
    elif a[0] == 'clean':
        shutil.rmtree(B / 'cfg', ignore_errors=True); shutil.rmtree(B / 'run', ignore_errors=True); print('removed bench/cfg (copied credentials) and bench/run')
