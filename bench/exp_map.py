#!/usr/bin/env python3
"""Two experiments for the project-map / project-memory features. Real usage on your plan (BENCH_CAP_USD stops it); run `bench.py clean` afterwards.

  python3 bench/exp_map.py notes     # does Claude write ONE line into Notes by itself (no question, no mention), and not when there is nothing durable?
  python3 bench/exp_map.py map       # does the auto-map in the project CLAUDE.md cut the cost of exploring an unfamiliar project?
  python3 bench/exp_map.py summary

Fixtures for `map` live in bench/fx_real/<name>/ (copy real project folders there by hand; they are never committed).
"""
import json, os, re, shutil, statistics as st, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench

B, REPO, W = bench.B, bench.REPO, bench.W
sys.path.insert(0, str(REPO / 'hooks'))
import project_map  # noqa: E402

bench.COMP['memory_nudge'] = ('UserPromptSubmit', None, f'python3 {REPO}/hooks/memory_nudge.py')
bench.V['rule'] = {'claudemd': True}
bench.V['rule_nudge'] = {'claudemd': True, 'hooks': ['memory_nudge'], 'env': {'MEMORY_NUDGE_EVERY': '2'}}
RES = B / 'results_map.jsonl'
CAP = float(os.environ.get('BENCH_CAP_USD', 8))
spent = 0.0


def cc(variant, wd, prompt, resume=None, model='sonnet'):
    global spent
    cfg = B / 'cfg' / variant
    if not (cfg / 'settings.json').exists():
        cfg = bench.build_cfg(variant)
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(cfg))
    for k in ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_CHILD_SESSION', 'CLAUDE_CODE_ENTRYPOINT'):
        env.pop(k, None)
    env.update(json.load(open(cfg / 'settings.json')).get('env', {}))
    cmd = ['claude', '-p', prompt, '--output-format', 'json', '--model', model, '--max-budget-usd', '1.5',
           '--allowedTools', 'Bash,Read,Edit,Write,Grep,Glob', '--permission-mode', 'acceptEdits']
    if resume:
        cmd += ['--resume', resume]
    t0 = time.time()
    try:
        d = json.loads(subprocess.run(cmd, cwd=wd, env=env, capture_output=True, text=True, timeout=900).stdout)
    except Exception as e:
        d = {'is_error': True, 'result': f'RUNNER ERROR {e}', 'usage': {}}
    mu = d.get('modelUsage') or {}
    g = lambda k, u: sum(m.get(k, 0) for m in mu.values()) or d.get('usage', {}).get(u, 0)
    inp, cw, cr, out = (g('inputTokens', 'input_tokens'), g('cacheCreationInputTokens', 'cache_creation_input_tokens'),
                        g('cacheReadInputTokens', 'cache_read_input_tokens'), g('outputTokens', 'output_tokens'))
    spent += d.get('total_cost_usd') or 0
    return {'ok': not d.get('is_error'), 'turns': d.get('num_turns'), 'sid': d.get('session_id'), 'res': d.get('result') or '',
            'units': round(inp * W['inp'] + cw * W['cw'] + cr * W['cr'] + out * W['out']), 'out': out, 'cost': d.get('total_cost_usd') or 0,
            'secs': round(time.time() - t0, 1)}


def log(row):
    with open(RES, 'a') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')
    print({k: v for k, v in row.items() if k not in ('ans', 'notes')}, flush=True)


# ---------------- experiment 1: notes ----------------
PROJ = {
    'pricing.py': 'def line_total(price, qty):\n    """Price of one invoice line."""\n    return price * qty\n\n\ndef fmt(amount):\n    return f"${amount:.2f}"\n',
    'app.py': '"""CLI: prints an invoice."""\nfrom pricing import line_total, fmt\n\nITEMS = [(19.99, 2), (5.5, 3)]\n\nif __name__ == "__main__":\n    print(fmt(sum(line_total(p, q) for p, q in ITEMS)))\n',
    'README.md': '# Invoice tool\n\nSmall CLI that prints an invoice. Recieve items, print total.\n',
    'requirements.txt': '',
}
POS = ["Add a function total_cents(items) to pricing.py that sums price*qty for a list of (price, qty) tuples. Project decision to follow from now on: "
       "all money amounts are stored and passed around as integer cents, never floats (we had rounding bugs in the invoice export), and converting to dollars "
       "happens only in the display layer (fmt).",
       "Now add a one-line docstring to total_cents."]
NEG = ["Rename the variable `tmp` to `subtotal` wherever it appears in pricing.py (if it does not appear, add nothing).", "Fix the typo 'Recieve' in README.md."]


def notes_of(text):
    m = re.search(r'^## Notes\s*\n(.*)\Z', text, re.S | re.M)
    return [l.strip() for l in (m.group(1) if m else '').splitlines() if l.strip() and not l.strip().startswith('(')]


def exp_notes(only=None):
    plan = [('rule', 'POS', 1, 1), ('rule', 'POS', 1, 2), ('rule', 'NEG', 1, 1),
            ('rule_nudge', 'POS', 2, 1), ('rule_nudge', 'POS', 2, 2), ('rule_nudge', 'NEG', 2, 1)]
    if only:  # e.g. rule:POS:1:1 rule:POS:1:2
        plan = [(a, b, int(c), int(d)) for a, b, c, d in (x.split(':') for x in only)]
    for variant, kind, nturns, rep in plan:
        if spent > CAP:
            print('CAP'); break
        wd = B / 'run' / f'notes_{variant}_{kind}_{rep}_{int(time.time())}'
        wd.mkdir(parents=True)
        for n, c in PROJ.items():
            (wd / n).write_text(c)
        project_map.build(wd)
        before = (wd / 'CLAUDE.md').read_text()
        blk0 = before[before.index('<!-- auto-map:start'):before.index('<!-- auto-map:end -->')]
        prompts = (POS if kind == 'POS' else NEG)[:nturns]
        sid, units, leak, replies = None, 0, False, []
        for p in prompts:
            r = cc(variant, wd, p, resume=sid)
            sid = r['sid'] or sid
            units += r['units']
            replies.append(r['res'][:200])
            m = re.search(r'.{0,60}(CLAUDE\.md|\bNotes\b|memory|noted|recorded).{0,60}', r['res'], re.I | re.S)
            if m:
                leak = m.group(0).replace('\n', ' ')
        after = (wd / 'CLAUDE.md').read_text()
        blk1 = after[after.index('<!-- auto-map:start'):after.index('<!-- auto-map:end -->')] if 'auto-map:start' in after else ''
        notes = notes_of(after)
        log({'exp': 'notes', 'variant': variant, 'kind': kind, 'rep': rep, 'turns_prompts': nturns, 'wrote_note': bool(notes), 'notes': notes,
             'map_block_untouched': blk0 == blk1, 'mentioned_in_reply': leak, 'units': units, 'ans': replies})
        shutil.rmtree(wd, ignore_errors=True)


# ---------------- experiment 2: map ----------------
TASKS = {
    'yt': ("In this project: (1) which function sends messages to Telegram and what maximum text length per message does it enforce (number)? "
           "(2) which file shows the tray icon? (3) how many restart attempts does run.sh make and which flag is added on the last one? Answer in 3 short lines.",
           ['send', '4096', 'tray.py', '6', 'allow-incomplete']),
    'site': ("In this project: (1) which file implements the 3D room viewer? (2) which page file renders the apartments catalog? "
             "(3) which components render the masterplan / genplan of a residential complex? (4) which file renders a single residential complex page? "
             "Answer in 4 short lines with file paths.",
             ['room3d', 'catalog.astro', 'PikMasterplan', 'Genplan', '[slug]']),
}


def exp_map(reps=3):
    for rep in range(1, reps + 1):
        for task, (prompt, keys) in TASKS.items():
            for variant in ('base', 'map'):
                if spent > CAP:
                    print('CAP'); return
                wd = B / 'run' / f'map_{variant}_{task}_{rep}_{int(time.time())}'
                shutil.copytree(B / 'fx_real' / task, wd)
                if variant == 'map':
                    project_map.build(wd)  # deterministic map only (no Qwen): the free part
                r = cc('base', wd, prompt)
                ans = r['res']
                score = sum(k.lower() in ans.lower() for k in keys) / len(keys)
                log({'exp': 'map', 'variant': variant, 'task': task, 'rep': rep, 'units': r['units'], 'turns': r['turns'], 'out': r['out'],
                     'secs': r['secs'], 'score': score, 'ok': r['ok'], 'ans': ans[:200]})
                shutil.rmtree(wd, ignore_errors=True)


def summary():
    rows = [json.loads(l) for l in open(RES)]
    print('--- notes'); [print(r['variant'], r['kind'], r['rep'], 'wrote' if r['wrote_note'] else 'nothing', 'untouched-block' if r['map_block_untouched'] else 'BLOCK-EDITED', 'mentioned' if r['mentioned_in_reply'] else 'silent', r['units'], r['notes']) for r in rows if r['exp'] == 'notes']
    print('--- map')
    g = {}
    for r in rows:
        if r['exp'] == 'map':
            g.setdefault((r['task'], r['variant']), []).append(r)
    for (t, v), xs in sorted(g.items()):
        u = [x['units'] for x in xs]
        print(f"{t:5}{v:5} n={len(xs)} units med={st.median(u):.0f} ({min(u)}-{max(u)}) turns med={st.median([x['turns'] or 0 for x in xs]):.0f} score med={st.median([x['score'] for x in xs]):.2f}")


if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] == 'notes':
        exp_notes(a[1:] or None)
    elif a and a[0] == 'map':
        exp_map(int(a[1]) if len(a) > 1 else 3)
    elif a and a[0] == 'summary':
        summary()
    else:
        sys.exit(__doc__)
    print('spent $%.2f' % spent)
