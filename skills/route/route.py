#!/usr/bin/env python3
"""route.py - delegate token-heavy / low-risk work to free workers.

Workers (all run through the `pi` coding agent, read-only tools by default):
  qwen  local Qwen4-35B-A3B (3-bit GGUF served by llama-server), vision OK, unlimited
  nim   Nvidia NIM via Free Claude Code (MiniMax M3.1 Flash, FCC falls back itself)
Config: ~/.config/route/config.json (see config.example.json). Created by install.py.
Usage:  route.py WORKER [options] [PROMPT | -]      route.py stats | stop | status
"""
import argparse, json, os, signal, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

import shlex, shutil
HOME = Path.home()
CACHE = HOME / '.cache/route'; CACHE.mkdir(parents=True, exist_ok=True)
CONF_DIR = HOME / '.config/route'
AGENT_DIR = CONF_DIR / 'pi'
DEFAULT_CFG = {
    'pi_cmd': 'pi',                      # the pi coding agent executable (https://pi.dev)
    'qwen_port': 18742,                  # llama-server port for the local Qwen4
    'qwen_start_cmd': '',                # shell command that starts llama-server (see scripts/start-qwen.sh); empty = never auto-start
    'fcc_port': 8082,                    # Free Claude Code proxy port
    'idle_seconds': 600,                 # stop auto-started local Qwen after this idle time
    'weekly_reset': {'weekday': 0, 'hour': 22},  # when your weekly Claude limit resets (0=Mon), local time
}
try:
    CFG = {**DEFAULT_CFG, **json.loads((CONF_DIR / 'config.json').read_text())}
except Exception:
    CFG = DEFAULT_CFG
QWEN_PORT, FCC_PORT, IDLE_SECONDS = CFG['qwen_port'], CFG['fcc_port'], CFG['idle_seconds']

WORKERS = {
    'qwen': ('local-code', 'qwen4-local', 'high'),
    'nim':  ('fcc', 'nvidia_nim/minimaxai/minimax-m3.1-flash', 'off'),
}
NIM_ALIASES = {
    'glm': 'nvidia_nim/z-ai/glm-5.3-flash', 'step': 'nvidia_nim/stepfun-ai/step-5-preview',
    'kimi': 'nvidia_nim/moonshotai/kimi-k3.1-pro', 'qwen-cloud': 'nvidia_nim/qwen/qwen4-35b-a3b',
    'minimax': 'nvidia_nim/minimaxai/minimax-m3.1-flash',
}
SYSTEM = ("You are a delegated worker for a senior engineer. Do exactly the task. Be compact: "
          "findings only, file:line references, no preamble, no restating the task, no closing summary. "
          "If unsure, say 'UNSURE: <why>' instead of guessing. Never invent file contents.")


def healthy(port, path='/health', t=1.5):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}{path}', timeout=t) as r:
            return r.status == 200
    except Exception:
        return False


def ensure_fcc():
    if healthy(FCC_PORT):
        return
    exe = shutil.which('fcc-server') or str(HOME / '.local/bin/fcc-server')
    subprocess.Popen([exe, '--auto-started'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    for _ in range(60):
        if healthy(FCC_PORT):
            return
        time.sleep(0.5)
    raise RuntimeError('FCC server did not start')


def touch():
    (CACHE / 'last_used').write_text(str(time.time()))


def ensure_qwen(project):
    touch()
    if healthy(QWEN_PORT):
        return
    if not CFG['qwen_start_cmd']:
        raise RuntimeError('local Qwen is not running and qwen_start_cmd is not set in ~/.config/route/config.json')
    log = open(CACHE / 'qwen-server.log', 'w')
    p = subprocess.Popen(CFG['qwen_start_cmd'], shell=True, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (CACHE / 'qwen.pid').write_text(str(p.pid))
    subprocess.Popen([sys.executable, __file__, '_watchdog', str(p.pid)], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(300):
        if healthy(QWEN_PORT):
            return
        if p.poll() is not None:
            raise RuntimeError('local Qwen failed to start (GPU busy?): ' + (CACHE / 'qwen-server.log').read_text()[-300:])
        time.sleep(2)
    raise RuntimeError('local Qwen not ready in 10 min')


def watchdog(pid):
    pid = int(pid)
    while True:
        time.sleep(30)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        try:
            last = float((CACHE / 'last_used').read_text())
        except Exception:
            last = time.time()
        if time.time() - last > IDLE_SECONDS:
            os.killpg(pid, signal.SIGTERM)  # whole process group: frees the GPU
            return


CHAINS = {'qwen': ['qwen', 'nim'], 'nim': ['nim', 'qwen']}
CLOUD = {'nim'}
LIMIT_HINTS = ('429', 'rate limit', 'rate_limit', 'quota', 'too many requests', 'insufficient', 'exceeded')


def cooldown(worker, set_for=None):
    f = CACHE / 'cooldown.json'
    try:
        d = json.loads(f.read_text())
    except Exception:
        d = {}
    if set_for:
        d[worker] = time.time() + set_for
        f.write_text(json.dumps(d))
        return
    return d.get(worker, 0) > time.time()


TOK = 3.5  # chars per token, rough
# Community-estimated subscription weights (Anthropic publishes none): input 1, cache write 1.25, cache read 0.1, output 5.
W_IN, W_CW, W_CR, W_OUT = 1.0, 1.25, 0.1, 5.0
REREADS = 8  # avg later calls in a session that re-read context Claude would have ingested
UNIT_PER_TOKEN = W_CW + W_CR * REREADS  # = 2.05 weighted units per token kept out of Claude's context


def week_start():
    import datetime as dt
    now = dt.datetime.now()
    wd, hr = CFG['weekly_reset']['weekday'], CFG['weekly_reset']['hour']
    d = now.replace(hour=hr, minute=0, second=0, microsecond=0) - dt.timedelta(days=(now.weekday() - wd) % 7)
    return d if d <= now else d - dt.timedelta(days=7)  # last weekly reset, local time


def claude_units_since(start):
    """Weighted units Claude Code sessions consumed since `start` (local naive datetime)."""
    import datetime as dt, glob
    seen, total = set(), 0.0
    for f in glob.glob(str(HOME / '.claude/projects/**/*.jsonl'), recursive=True):
        try:
            if dt.datetime.fromtimestamp(os.path.getmtime(f)) < start:
                continue
            for line in open(f, errors='replace'):
                if '"usage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                m = d.get('message')
                if not isinstance(m, dict) or not m.get('usage') or m.get('model', '') == '<synthetic>':
                    continue
                ts = dt.datetime.fromisoformat(d['timestamp'].replace('Z', '+00:00')).astimezone().replace(tzinfo=None)
                key = m.get('id') or d.get('uuid')
                if ts < start or key in seen:
                    continue
                seen.add(key)
                u = m['usage']
                total += (u.get('input_tokens', 0) * W_IN + u.get('cache_creation_input_tokens', 0) * W_CW
                          + u.get('cache_read_input_tokens', 0) * W_CR + u.get('output_tokens', 0) * W_OUT)
        except OSError:
            pass
    return total


def parse_events(stdout):
    """pi --mode json -> (final assistant text, tool result chars, worker tokens)."""
    text, tool_chars, wtok = '', 0, 0
    for line in stdout.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        k = e.get('type')
        if k == 'tool_execution_end':
            tool_chars += len(json.dumps(e.get('result', ''), ensure_ascii=False))
        elif k == 'turn_end':
            m = e.get('message') or {}
            wtok += ((m.get('usage') or {}).get('totalTokens') or 0)
            if m.get('role') == 'assistant':
                c = m.get('content')
                parts = [b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text'] if isinstance(c, list) else [c or '']
                if ''.join(parts).strip():
                    text = ''.join(parts).strip()
    return text, tool_chars, wtok


def attempt(worker, args, prompt):
    """Run one worker. Returns text or raises RuntimeError(reason)."""
    provider, model, thinking = WORKERS[worker]
    if worker == 'nim' and args.model:
        model = NIM_ALIASES.get(args.model, args.model)
    cwd = Path(args.cwd).resolve()
    if worker == 'qwen':
        ensure_qwen(cwd)
    elif worker == 'nim':
        ensure_fcc()
    env = os.environ.copy()
    env['PI_OFFLINE'] = '1'
    tools = 'read,grep,find,ls' + (',edit,write' if args.rw else '')
    cmd = [*shlex.split(CFG['pi_cmd']), '--agent-dir', str(AGENT_DIR), '--provider', provider, '--model', model,
           '-p', '--mode', 'json', '--no-session', '--no-extensions', '--no-skills', '--no-mcp', '--no-prompt-templates',
           '--no-context-files', '--tools', tools, '--thinking', args.thinking or thinking,
           '--append-system-prompt', SYSTEM + (' You may edit/write files only inside the working directory.' if args.rw else ' Read-only: do not modify anything.')]
    if args.system:
        cmd += ['--append-system-prompt', args.system]
    refs = [f'@{Path(f).resolve()}' for f in (args.files or [])] + [f'@{Path(i).resolve()}' for i in (args.image or [])]
    tmp = None
    if len(prompt) > 20000:
        tmp = tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, dir=CACHE); tmp.write(prompt); tmp.close()
        refs.append(f'@{tmp.name}'); prompt = 'Follow the instructions in the attached prompt file.'
    cmd += ['--'] + refs + [prompt]
    t0 = time.time()
    err = ''
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=args.timeout,
                           stdin=subprocess.DEVNULL)
        out, tool_chars, wtok = parse_events(r.stdout)
        err, rc = (r.stderr or '') + ('' if out else r.stdout[-400:]), r.returncode
    except subprocess.TimeoutExpired:
        out, rc, err, tool_chars, wtok = '', 124, f'timeout after {args.timeout}s', 0, 0
    finally:
        if tmp:
            os.unlink(tmp.name)
        touch()
    dt = time.time() - t0
    ok = rc == 0 and bool(out) and not out.startswith('UNSURE')
    # conservative saving: tokens Claude would have ingested from tool results (+ attached files/images),
    # minus what it ingests instead (brief + worker answer). Ignores avoided extra turns and re-reads.
    att = sum(Path(x).stat().st_size for x in (args.files or []) if Path(x).is_file())
    img = 1500 * len(args.image or [])
    would = (tool_chars + att) / TOK + img
    paid = (len(out) + len(prompt)) / TOK
    saved = max(0, int(would - paid)) if ok else 0
    units = int(saved * UNIT_PER_TOKEN)
    with open(CACHE / 'log.jsonl', 'a') as f:
        f.write(json.dumps({'t': time.strftime('%F %T'), 'worker': worker, 'model': model, 'secs': round(dt, 1),
                            'out_chars': len(out), 'ok': ok, 'saved': saved, 'units': units, 'worker_tokens': wtok}) + '\n')
    if not ok:
        low = err.lower()
        if rc == 124:
            cooldown(worker, 120)
        elif any(h in low for h in LIMIT_HINTS):
            cooldown(worker, 900)
        raise RuntimeError(f'rc={rc} after {dt:.0f}s: ' + (err.strip()[-300:] or 'empty/UNSURE answer'))
    print(f'[route: {worker} · {model.split("/")[-1]} · {dt:.0f}s · saved≈{saved} tok ≈ {units} units]', file=sys.stderr)
    return out


def run(args):
    prompt = sys.stdin.read() if (args.prompt in (None, '-')) else args.prompt
    if not prompt or not prompt.strip():
        sys.exit('route: empty prompt')
    if args.image:
        chain = ['qwen']  # only local model has vision
    else:
        chain = CHAINS[args.worker]
    if args.private:
        chain = [w for w in chain if w not in CLOUD]
    if args.no_fallback:
        chain = chain[:1]
    if args.rw:  # writes: never auto-hop between models, one writer only
        chain = chain[:1]
    skipped = []
    for w in chain:
        if cooldown(w):
            skipped.append(f'{w}: cooling down after limit/timeout')
            continue
        try:
            print(attempt(w, args, prompt))
            return
        except RuntimeError as e:
            skipped.append(f'{w}: {e}')
            print(f'route: {w} failed -> trying next. {e}'[:300], file=sys.stderr)
    sys.exit('route: all workers failed:\n' + '\n'.join(skipped))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '_watchdog':
        return watchdog(sys.argv[2])
    if len(sys.argv) > 2 and sys.argv[1] == 'calibrate':
        pct = float(sys.argv[2]); used = claude_units_since(week_start())
        (CACHE / 'cap.json').write_text(json.dumps({'cap_units': used / (pct / 100), 'pct': pct, 'at': time.strftime('%F %T')}))
        print(f'weekly units used since {week_start():%a %H:%M} = {used:,.0f} at {pct}% -> cap ≈ {used/(pct/100):,.0f} units')
        return
    if len(sys.argv) > 1 and sys.argv[1] in ('stats', 'stop', 'status'):
        cmd = sys.argv[1]
        if cmd == 'stop':
            try:
                os.kill(int((CACHE / 'qwen.pid').read_text()), signal.SIGTERM); print('qwen stopping')
            except Exception:
                print('qwen not started by route')
        elif cmd == 'status':
            print(json.dumps({'qwen_up': healthy(QWEN_PORT), 'fcc_up': healthy(FCC_PORT), 'cooldown': [w for w in WORKERS if cooldown(w)]}))
        else:
            rows = [json.loads(l) for l in open(CACHE / 'log.jsonl')] if (CACHE / 'log.jsonl').exists() else []
            for w in WORKERS:
                x = [r for r in rows if r['worker'] == w]
                print(f'{w}: {len(x)} calls, {sum(r["ok"] for r in x)} ok, avg {sum(r["secs"] for r in x)/max(1,len(x)):.0f}s, saved≈{sum(r.get("saved",0) for r in x)} tok')
            now = time.time()
            def within(days): return sum(r.get('saved', 0) for r in rows if now - time.mktime(time.strptime(r['t'], '%Y-%m-%d %H:%M:%S')) < days * 86400)
            print(f'SAVED (conservative, Claude-side tokens): today≈{within(1)}  7d≈{within(7)}  total≈{within(9999)}')
            ws = time.mktime(week_start().timetuple())
            wk = sum(r.get('units', 0) for r in rows if time.mktime(time.strptime(r['t'], '%Y-%m-%d %H:%M:%S')) >= ws)
            try:
                cap = json.loads((CACHE / 'cap.json').read_text())['cap_units']
                print(f'THIS WEEK: saved ≈ {wk:,} units ≈ {wk/cap*100:.2f}% of weekly limit (cap ≈ {cap:,.0f} units, set by `route.py calibrate <pct>`)')
            except Exception:
                print(f'THIS WEEK: saved ≈ {wk:,} units. Run `route.py calibrate <weekly % shown in app>` for % of limit.')
            print('Units: input 1, cache-write 1.25, cache-read 0.1, output 5 (community estimate). Net tokens kept out of context x 2.05.')
        return
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('worker', choices=list(WORKERS))
    ap.add_argument('prompt', nargs='?')
    ap.add_argument('--cwd', default=os.getcwd()); ap.add_argument('--files', nargs='*')
    ap.add_argument('--image', nargs='*'); ap.add_argument('--rw', action='store_true', help='allow edit/write in cwd')
    ap.add_argument('--model', help='nim only: glm|step|kimi|qwen-cloud|minimax or full id')
    ap.add_argument('--thinking'); ap.add_argument('--system'); ap.add_argument('--timeout', type=int, default=120, help='per-attempt seconds; slower worker is skipped')
    ap.add_argument('--private', action='store_true', help='never fall back to the cloud worker (nim)')
    ap.add_argument('--no-fallback', action='store_true')
    run(ap.parse_args())


if __name__ == '__main__':
    main()
