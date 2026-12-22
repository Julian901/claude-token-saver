#!/usr/bin/env python3
"""Edit-vs-followup and clear-vs-carry measurement via multi-turn `claude -p --resume` chains (base config, no hooks).
chain.py SCENARIO ARM REP ; results -> chain.jsonl (units per turn)."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import bench

B = bench.B
CFG = B / 'cfg' / 'base'
W = bench.W
LATER = ["What is the value of SETTING_010 in config.py? One line.", "Is there any SETTING_ name containing 999? One line.",
         "Which file did you change or read first in this session? One line.", "Reply with exactly: ok",
         "What is SETTING_100 in config.py? One line.", "How many lines does config.py have? One line."]

# scenario: fixture, first prompt, followup prompt, merged prompt, second-task prompt (for clear test)
SC = {
 'S': dict(fx='f5',
           t1="In config.py set SETTING_010 to 1010.",
           t2="Also set SETTING_050 to 1050 in config.py and append a line '# tuned' at the end.",
           merged="In config.py set SETTING_010 to 1010, set SETTING_050 to 1050 and append a line '# tuned' at the end."),
 'L': dict(fx='f1',
           t1="Read every file in pkg_0/ and give a one-line summary of each module.",
           t2="Also do the same for every file in pkg_1/.",
           merged="Read every file in pkg_0/ and pkg_1/ and give a one-line summary of each module."),
}

def call(prompt, wd, resume=None):
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(CFG))
    for k in ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_CHILD_SESSION', 'CLAUDE_CODE_ENTRYPOINT'):
        env.pop(k, None)
    cmd = ['claude', '-p', prompt, '--output-format', 'json', '--model', 'sonnet', '--max-budget-usd', '1.5',
           '--allowedTools', 'Bash,Read,Edit,Write,Grep,Glob', '--permission-mode', 'acceptEdits']
    if resume: cmd += ['--resume', resume]
    d = json.loads(subprocess.run(cmd, cwd=wd, env=env, capture_output=True, text=True, timeout=900).stdout)
    mu = d.get('modelUsage') or {}
    g = lambda k, u: sum(m.get(k, 0) for m in mu.values()) or d['usage'].get(u, 0)
    i, cw, cr, o = g('inputTokens', 'input_tokens'), g('cacheCreationInputTokens', 'cache_creation_input_tokens'), g('cacheReadInputTokens', 'cache_read_input_tokens'), g('outputTokens', 'output_tokens')
    return d['session_id'], dict(units=round(i * W['inp'] + cw * W['cw'] + cr * W['cr'] + o * W['out']), cw=cw, cr=cr, out=o, i=i, cost=d.get('total_cost_usd'))

def main(sc, arm, rep):
    if not (CFG / 'settings.json').exists():
        bench.build_cfg('base')
    s = SC[sc]
    wd = B / 'run' / f'chain_{sc}_{arm}_{rep}_{int(time.time())}'
    shutil.copytree(B / 'fx_src' / s['fx'], wd)
    turns, sid = [], None
    seq = [s['t1'], s['t2']] if arm == 'followup' else [s['merged']]
    for k, p in enumerate(seq):
        sid, u = call(p, wd, sid); u['label'] = 'task%d' % (k + 1); turns.append(u)
    for k, p in enumerate(LATER):
        sid, u = call(p, wd, sid); u['label'] = 'later%d' % (k + 1); turns.append(u)
    cum = 0
    for t in turns:
        cum += t['units']; t['cum'] = cum
    with open(B / 'chain.jsonl', 'a') as f:
        f.write(json.dumps({'sc': sc, 'arm': arm, 'rep': rep, 'turns': turns}) + '\n')
    shutil.rmtree(wd, ignore_errors=True)
    print(sc, arm, rep, [t['cum'] for t in turns], flush=True)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]))
