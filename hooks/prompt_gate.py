#!/usr/bin/env python3
"""UserPromptSubmit hook: ask local Qwen whether the new prompt starts a NEW unrelated task (-> /clear) or
continues the current one. Fail-open: any error/timeout/server down = allow.
Measured 2026-12-21: editing the previous message instead of sending a follow-up saves ~0, so FOLLOWUP is not flagged;
a long chat is what costs (~0.1 x context per model call), so NEW is flagged only when the CHAT part of the context >= PROMPT_GATE_MIN_CTX
tokens (default 20000). Chat = last call's context minus the first call of the session (system prompt + tools + CLAUDE.md, which /clear
does not free); after /compact it is the compact_boundary postTokens, not the stale pre-compact usage.  `block` costs 0 model tokens; start the prompt with `!!` to send anyway.
Qwen is only needed for prompts with context >= PROMPT_GATE_MIN_CTX and >= 20 chars. Loading a 50+ GB model can take 25-30 s
when the page cache is cold, so it is WARMED UP instead of started on demand:
  * `prompt_gate.py --warm` is the Stop hook: when the chat is >= PROMPT_GATE_WARM_CTX tokens (default 15000) it starts Qwen detached
    (no waiting), so it is up by the time you type the next prompt;
  * a detached watcher (`--watch PID`) stops Qwen after PROMPT_GATE_IDLE seconds (default 600) without a prompt/Stop;
  * if Qwen is still not up after PROMPT_GATE_START_WAIT seconds (default 60) the prompt passes unchecked and Qwen is NOT killed:
    it keeps loading, so the next prompt gets a verdict.
A Qwen you started yourself is never touched. Everything is logged to ~/.claude/cache/prompt_gate.jsonl as {"event": ...}
(warm_start, warm_stop, timeout, start_failed); verdict lines have no "event" key. Server log: ~/.claude/cache/qwen-server.log
(appended, trimmed at 2 MB). Start command: env PROMPT_GATE_QWEN_CMD or ~/.claude/cache/prompt_gate.qwen_cmd (default ~/qwen4/start-qwen.sh);
the hook starts it light (CTX=16384, NO_MMPROJ=1: text only, GPU_LAYERS=8: ~3 GB of VRAM), start-qwen.sh run by hand keeps the full setup.
"""
import fcntl, http.client, json, os, signal, socket, subprocess, sys, time
from pathlib import Path

HOME = Path.home()
CACHE = HOME / '.claude/cache'
PORT = 18742  # preferred; if something else holds it, a free one is picked and remembered in STATE
TIMEOUT = 20  # per request; START_WAIT + TIMEOUT must stay below the hook timeout in settings
START_WAIT = 60  # cold start alone takes 23-30 s
MIN_CTX = 20000  # chat part of the context (without the fixed base)
WARM_CTX = 15000
# injected by the app or by other agents, not typed by the user: never judge or block these
SERVICE = ('<agent-message', '<side-sessions-event', '<ci-monitor-event', '<task-notification', '<system-reminder')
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
    total = base = 0  # total = context of the last model call; base = first call of the session (system prompt + tools + CLAUDE.md)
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
            if e.get('type') == 'system' and e.get('subtype') == 'compact_boundary':
                # after /compact the last assistant usage is STALE (pre-compact size) until the next model call:
                # context is now base + the compacted messages (postTokens)
                post = (e.get('compactMetadata') or {}).get('postTokens')
                if post:
                    total = base + post
                continue
            if e.get('type') == 'user' and not e.get('isCompactSummary'):
                t = text_of(msg.get('content')).strip()
                if t and not t.startswith(('<', '[Request interrupted')):
                    users.append((t, e.get('timestamp', '')))
            elif e.get('type') == 'assistant':
                u = msg.get('usage') or {}
                c_ = u.get('input_tokens', 0) + u.get('cache_creation_input_tokens', 0) + u.get('cache_read_input_tokens', 0)
                if c_:
                    total = c_
                    base = base or c_
                t = text_of(msg.get('content')).strip()
                if t:
                    last_asst = t
    except Exception:
        pass
    # what /clear actually frees is the chat part, not the fixed base (system prompt, tool schemas, CLAUDE.md)
    chat = max(0, total - base) if base else size // 4
    return users, last_asst, chat, base


def pick_port():
    """The preferred port if nothing is listening on it, else any free one."""
    for want in (PORT, 0):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(('127.0.0.1', want))
            except OSError:
                continue
            return s.getsockname()[1]


def _http(method, path, body=None, timeout=8, port=None):
    c = http.client.HTTPConnection('127.0.0.1', port or (read_state() or {}).get('port') or PORT, timeout=timeout)
    try:
        c.request(method, path, body=body, headers={'Content-Type': 'application/json'} if body else {})
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()  # client closes first: otherwise the server's port sits in TIME_WAIT ~60 s and a quick restart of Qwen fails


def ask(prompt_txt):
    body = {
        'model': 'qwen4-local',
        'messages': [{'role': 'system', 'content': SYS}, {'role': 'user', 'content': prompt_txt}],
        'max_tokens': 8, 'temperature': 0,
        'chat_template_kwargs': {'enable_thinking': False, 'reasoning_effort': 'off'},
    }
    st, raw = _http('POST', '/v1/chat/completions', json.dumps(body).encode(), timeout=TIMEOUT)
    out = json.loads(raw)['choices'][0]['message'].get('content') or ''
    out = out.strip().upper()
    for k in ('FOLLOWUP', 'NEW', 'CONTINUE'):
        if k in out:
            return k
    return 'CONTINUE'


def qwen_up(port=None):
    try:
        return _http('GET', '/health', timeout=0.7, port=port)[0] == 200
    except Exception:
        return False


def qwen_cmd():
    c = os.environ.get('PROMPT_GATE_QWEN_CMD')
    if not c:
        try:
            c = (CACHE / 'prompt_gate.qwen_cmd').read_text().strip()
        except Exception:
            c = ''
    if not c:
        sh = HOME / 'qwen4/start-qwen.sh'
        c = str(sh) if sh.exists() else ''
    return c


STATE = CACHE / 'qwen_warm.json'  # {"pid", "pstart", "port", "started", "last_used"}: Qwen started by this hook
IDLE = int(os.environ.get('PROMPT_GATE_IDLE', 600))


def log_event(event, **kw):
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        with open(CACHE / 'prompt_gate.jsonl', 'a', encoding='utf-8') as f:
            f.write(json.dumps({'ts': time.time(), 'event': event, **kw}, ensure_ascii=False) + '\n')
    except Exception:
        pass


HOLD = CACHE / 'qwen.hold'  # youtube_digest holds a lock on it while running: it needs the whole GPU


def gpu_held():
    try:
        with open(HOLD) as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)  # released on close
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def start_qwen(port=None):
    """Start the local Qwen detached (light profile: small context, no vision, few GPU layers); returns the Popen (or None if there is no start command)."""
    cmd = qwen_cmd()
    if not cmd or gpu_held():
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    lp = CACHE / 'qwen-server.log'
    try:
        if lp.stat().st_size > 2_000_000:
            lp.replace(CACHE / 'qwen-server.log.1')
    except OSError:
        pass
    log = open(lp, 'a')
    log.write(f'\n=== start {time.strftime("%Y-%m-%d %H:%M:%S")} ===\n')
    log.flush()
    env = dict(os.environ)
    env.setdefault('CTX', '16384')
    env.setdefault('NO_MMPROJ', '1')
    env.setdefault('GPU_LAYERS', '8')  # a one-word verdict does not need the whole GPU
    port = port or pick_port()
    env['QWEN_PORT'] = str(port)
    proc = subprocess.Popen(['bash', '-c', 'exec ' + cmd], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            start_new_session=True, env=env)
    proc.port = port
    return proc


def stop_qwen(proc):
    try:
        proc.terminate()  # launch.py / llama-server free the VRAM on SIGTERM
    except ProcessLookupError:
        pass


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, TypeError):
        return False


def proc_start(pid):
    """Kernel start time of a process: tells our Qwen from an unrelated process that got the same pid after a reboot."""
    try:
        return Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def read_state():
    try:
        st = json.loads(STATE.read_text())
        return st if pid_alive(st.get('pid')) and st.get('pstart') == proc_start(st['pid']) else None
    except Exception:
        return None


def touch_state(pid=None):
    st = read_state()
    if st and (pid is None or st['pid'] == pid):
        st['last_used'] = time.time()
        STATE.write_text(json.dumps(st))


def register(proc):
    """Remember a Qwen we started and spawn the detached idle watcher that will stop it."""
    now = time.time()
    STATE.write_text(json.dumps({'pid': proc.pid, 'pstart': proc_start(proc.pid), 'port': proc.port, 'started': now, 'last_used': now}))
    subprocess.Popen([sys.executable, os.path.abspath(__file__), '--watch', str(proc.pid)], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def warm_up(port, seconds=120):
    """The first request after a load reads the CPU-side weights and outlasts TIMEOUT: spend it here, not on a real prompt."""
    body = {'model': 'qwen4-local', 'messages': [{'role': 'system', 'content': SYS}, {'role': 'user', 'content': 'NEW user message:\nhello'}],
            'max_tokens': 1, 'temperature': 0, 'chat_template_kwargs': {'enable_thinking': False, 'reasoning_effort': 'off'}}
    deadline = time.time() + seconds
    while time.time() < deadline:
        if qwen_up(port):
            try:
                _http('POST', '/v1/chat/completions', json.dumps(body).encode(), timeout=seconds, port=port)
            except Exception:
                pass
            return
        time.sleep(1)


def watch(pid):
    """Stop Qwen `pid` after IDLE seconds without use. Exits when the process is gone or someone else owns the state."""
    st = read_state()
    if st and st['pid'] == pid:
        warm_up(st['port'])
    while True:
        time.sleep(15)
        st = read_state()
        if not st or st['pid'] != pid:
            return
        if time.time() - st['last_used'] > IDLE:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
            log_event('warm_stop', pid=pid, up_s=int(time.time() - st['started']))
            STATE.unlink(missing_ok=True)
            return


def wait_up(proc, seconds):
    """Wait until Qwen answers /health. proc = our Popen (to notice an immediate crash) or None."""
    t0 = time.time()
    st = read_state()
    while time.time() - t0 < seconds:
        if qwen_up():
            return True
        if proc is not None and proc.poll() is not None:
            return False
        if proc is None and not (st and pid_alive(st['pid'])):
            return False
        time.sleep(0.3)
    return qwen_up()


def classify(ctx):
    """(verdict, cold). Qwen is expected to be warm; if not it is started (and kept loading even if we stop waiting)."""
    cold = False
    if not qwen_up():
        cold = True
        t0 = time.time()
        st = read_state()
        proc = None
        if not st:  # nobody is loading it yet
            proc = start_qwen()
            if proc is None:
                return None, cold
            register(proc)
        wait = int(os.environ.get('PROMPT_GATE_START_WAIT', START_WAIT))
        if not wait_up(proc, wait):
            alive = proc.poll() is None if proc else True
            log_event('timeout' if alive else 'start_failed', waited_s=round(time.time() - t0, 1), warm=bool(st),
                      note='left loading, next prompt should get a verdict' if alive else 'start command exited')
            return None, cold
    touch_state()
    return ask(ctx), cold


def warm():
    """Stop hook: start Qwen in the background when the chat is long enough that the next prompt will need a verdict."""
    if mode() == 'off':
        return
    data = json.load(sys.stdin)
    users, _, ctx_tok, _ = read_transcript(data.get('transcript_path', ''))
    if len(users) < MIN_PRIOR or ctx_tok < int(os.environ.get('PROMPT_GATE_WARM_CTX', WARM_CTX)):
        return
    if qwen_up() or read_state():
        touch_state()
        return
    proc = start_qwen()
    if proc is None:
        return
    register(proc)
    log_event('warm_start', pid=proc.pid, ctx_tok=ctx_tok)


def main():
    m = mode()
    if m == 'off':
        return
    data = json.load(sys.stdin)
    prompt = (data.get('prompt') or '').strip()
    if not prompt or prompt.startswith(('/', '!!') + SERVICE):
        return
    users, last_asst, ctx_tok, base_tok = read_transcript(data.get('transcript_path', ''))
    # transcript may already contain the current prompt; drop it
    if users and users[-1][0] == prompt:
        users = users[:-1]
    if len(users) < MIN_PRIOR:
        return
    prev = users[-1][0][:700]
    if ctx_tok < int(os.environ.get('PROMPT_GATE_MIN_CTX', MIN_CTX)) or len(prompt) < 20:
        return  # small context (clearing saves little) or a short reply ("ok", "да, делай"): no need to wake Qwen
    ctx = (f"PREVIOUS user message:\n{prev}\n\nAssistant's last reply (truncated):\n{last_asst[:400]}\n\n"
           f"NEW user message:\n{prompt[:700]}")
    t0 = time.time()
    try:
        verdict, cold = classify(ctx)
        reason = 'qwen not available'
    except Exception as e:
        verdict, cold, reason = None, None, type(e).__name__
    if verdict is None:  # fail open, but say so: a silent pass looks like "not a new task"
        log_event('unchecked', reason=reason, ctx_tok=ctx_tok)
        print(json.dumps({'systemMessage': 'prompt-gate: Qwen не ответил, это сообщение не проверено на новую задачу'}, ensure_ascii=False))
        return
    ms = int((time.time() - t0) * 1000)
    approx_tok = ctx_tok
    CACHE.mkdir(parents=True, exist_ok=True)
    with open(CACHE / 'prompt_gate.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps({'ts': time.time(), 'mode': m, 'verdict': verdict, 'ms': ms, 'ctx_tok': approx_tok, 'base_tok': base_tok,
                            'cold': cold, 'prev': prev[:200], 'new': prompt[:2000]}, ensure_ascii=False) + '\n')
    min_ctx = int(os.environ.get('PROMPT_GATE_MIN_CTX', MIN_CTX))
    if verdict != 'NEW' or approx_tok < min_ctx:
        return
    tip = f'новая задача, а в чате уже ~{approx_tok // 1000}k токенов (+~{base_tok // 1000}k базовых; каждый ход перечитывает их) → лучше /clear или новый чат'
    if m == 'block':
        print(json.dumps({'decision': 'block',
                          'reason': f'prompt-gate: {tip}. Текст сохранён в ~/.claude/cache/prompt_gate.jsonl. '
                                    f'Отправить всё равно: начни сообщение с "!!"'}, ensure_ascii=False))
    else:
        print(json.dumps({'systemMessage': f'prompt-gate [{verdict}, {ms}ms]: {tip}'}, ensure_ascii=False))


if __name__ == '__main__':
    try:
        if '--watch' in sys.argv:
            watch(int(sys.argv[sys.argv.index('--watch') + 1]))
        elif '--warm' in sys.argv:
            warm()
        else:
            main()
    except Exception:
        pass
