#!/usr/bin/env python3
"""project_map: create / refresh the auto-generated map block in a project's CLAUDE.md. stdlib only, 0 Claude tokens.

  project_map.py ROOT            build or refresh the deterministic block (fast), then spawn --enrich in the background if Qwen can add text
  project_map.py ROOT --enrich   ask the local Qwen for a one-sentence summary; rewrite only the auto-map block

The block lives between <!-- auto-map:start sig=... --> and <!-- auto-map:end --> and is the ONLY part this script ever touches.
The rest of the file ("## Notes", one line per durable fact) is written by Claude itself under the memory-gate rule in the snippet.
A CLAUDE.md that exists without the markers is user-owned and is never touched. Any error = silent exit.
Qwen is optional: without it the map still has stack, commands, entry points, big files and the symbol index (file -> names).
"""
import hashlib, json, os, re, socket, subprocess, sys, tempfile, time
from pathlib import Path

HOME = Path.home()
CACHE = HOME / '.claude/cache'
START_RE = re.compile(r'<!-- auto-map:start sig=(\w+) -->')
END = '<!-- auto-map:end -->'
IGNORE = {'.git', 'node_modules', '.venv', 'venv', 'env', '__pycache__', 'dist', 'build', '.next', '.astro', '.cache', '.idea', '.vscode',
          'target', 'coverage', '.pytest_cache', '.mypy_cache', 'vendor', '.claude', '.svelte-kit', '.turbo', 'out', '.parcel-cache', 'tmp'}
SRC_EXT = {'.py', '.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx', '.astro', '.vue', '.svelte', '.html', '.css', '.scss', '.sh', '.ps1', '.go', '.rs', '.php', '.rb', '.java', '.kt', '.swift', '.c', '.cpp', '.cs', '.md'}
SKIP_NAMES = {'package-lock.json', 'pnpm-lock.yaml', 'yarn.lock', 'CLAUDE.md', 'AGENTS.md', 'LICENSE'}
STACK_KEYS = {'astro': 'Astro', 'react': 'React', 'vue': 'Vue', 'svelte': 'Svelte', 'next': 'Next.js', 'nuxt': 'Nuxt', 'vite': 'Vite', 'tailwindcss': 'Tailwind',
              'three': 'three.js', 'gsap': 'GSAP', 'express': 'Express', 'typescript': 'TypeScript', 'playwright': 'Playwright', 'electron': 'Electron',
              'flask': 'Flask', 'django': 'Django', 'fastapi': 'FastAPI', 'aiogram': 'aiogram', 'python-telegram-bot': 'python-telegram-bot',
              'pytelegrambotapi': 'pyTelegramBotAPI', 'selenium': 'Selenium', 'numpy': 'NumPy', 'pandas': 'pandas', 'torch': 'PyTorch',
              'beautifulsoup4': 'BeautifulSoup', 'requests': 'requests', 'yt-dlp': 'yt-dlp', 'pillow': 'Pillow', 'opencv-python': 'OpenCV'}
ENTRY_CANDIDATES = ['manifest.json', 'index.html', 'src/main.js', 'src/main.ts', 'src/index.js', 'src/index.ts', 'src/main.py', 'main.py', 'app.py', 'bot.py',
                    'server.js', 'index.js', 'background.js', 'content.js', 'popup.html', 'src/pages/index.astro', 'run.sh', 'install.py']
MAX_ENTRIES, LARGE_LINES = 4000, 400
CODE_EXT = SRC_EXT - {'.md'}
SKIP_DIRS = {'backup', 'old', 'vendor'}
MAX_FILES, MAX_SYMS, MAX_CHARS = 60, 12, 6000  # symbol index limits: files, names per file, characters of the whole list
JS_EXT = ('.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx', '.astro', '.vue', '.svelte')
SYM_PY = r'^(?:async )?def ([A-Za-z]\w+)|^class (\w+)|^([A-Z][A-Z_]{4,}) *='
SYM_SH = r'^(?:function )?(\w+) *\(\)'
SYM_JS = (r'^(?:export )?(?:default )?(?:async )?function\*? (\w+)|^(?:export )?class (\w+)'
          r'|^(?:export )?const (\w+) *= *(?:async )?(?:\(|function|\w+ *=>)|^(?:export )?const ([A-Z][A-Z_]{3,}) *=')


def off():
    if os.environ.get('PROJECT_MAP_MODE') == 'off':
        return True
    try:
        return (CACHE / 'project_map.mode').read_text().strip() == 'off'
    except Exception:
        return False


def walk(root, maxdepth=3):
    n = 0
    for dp, dns, fns in os.walk(root):
        rel = os.path.relpath(dp, root)
        depth = 0 if rel == '.' else rel.count(os.sep) + 1
        dns[:] = sorted(d for d in dns if d not in IGNORE and not d.startswith('.')) if depth < maxdepth else []
        for f in sorted(fns):
            n += 1
            if n > MAX_ENTRIES:
                return
            yield os.path.join(dp, f), depth


def first_line(path):
    """One-line purpose from a docstring / leading comment / heading / <title>. Only for known source types, never .env or data."""
    ext = path.suffix.lower()
    if ext not in SRC_EXT:
        return ''
    try:
        head = path.read_text(encoding='utf-8', errors='ignore')[:2500]
    except OSError:
        return ''
    if ext == '.md':
        m = re.search(r'^#\s+(.+)$', head, re.M)
        return m.group(1).strip()[:90] if m else ''
    if ext == '.html':
        m = re.search(r'<title>\s*([^<]{3,90})', head, re.I)
        return m.group(1).strip() if m else ''
    if ext == '.py':
        m = re.search(r'^(?:#![^\n]*\n)?(?:#[^\n]*\n)*\s*(?:"""|\'\'\')\s*(.+)', head)
        if m:
            return m.group(1).strip().strip('"\'')[:90]
    m = re.match(r'(?:#![^\n]*\n)?\s*(?:/\*\*?\s*\n?\s*\*?\s*|//\s*|#\s*|<#\s*)([^\n]{6,100})', head)
    if m:
        s = m.group(1).strip(' */#')
        if s and not s.lower().startswith(('eslint', 'prettier', '@ts-', 'use strict', 'usr/bin', '-*-', 'set -', 'copyright')):
            return s[:90]
    return ''


def nlines(path):
    try:
        with open(path, 'rb') as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def symbols(path):
    """Top-level function / class / constant names of one source file (names only: no values, no line numbers)."""
    ext = path.suffix.lower()
    pat = SYM_JS if ext in JS_EXT else {'.py': SYM_PY, '.sh': SYM_SH}.get(ext)
    if not pat:
        return []
    try:
        text = path.read_text(encoding='utf-8', errors='ignore')[:600_000]
    except OSError:
        return []
    return list(dict.fromkeys(next(g for g in m.groups() if g) for m in re.finditer(pat, text, re.M)))


def sources(root, files):
    out = []
    for fp, _ in files:
        p = Path(fp)
        rel = p.relative_to(root)
        try:
            if (p.suffix.lower() in CODE_EXT and p.name not in SKIP_NAMES and not p.name.endswith(('.min.js', '.min.css'))
                    and not SKIP_DIRS & set(rel.parts[:-1]) and p.stat().st_size > 0):
                out.append((p.stat().st_size, rel.as_posix(), p))
        except OSError:
            pass
    return [(rel, p) for _, rel, p in sorted(out, key=lambda t: (-t[0], t[1]))[:MAX_FILES]]


def index(root, files):
    """One line per source file, largest first: its names, or its one-line purpose when it has none."""
    lines, size = [], 0
    for rel, p in sources(root, files):
        s = symbols(p)
        body = ', '.join(s[:MAX_SYMS]) + (' …' if len(s) > MAX_SYMS else '') if s else first_line(p)
        ln = f'- {rel}' + (f': {body}' if body else '')
        if size + len(ln) > MAX_CHARS:
            break
        lines.append(ln)
        size += len(ln)
    return lines


def facts(root):
    root = Path(root)
    F = {'name': root.name, 'stack': [], 'cmds': [], 'entry': [], 'items': [], 'symbols': [], 'large': [], 'readme': '', 'desc': ''}
    stack = []
    pj = root / 'package.json'
    if pj.is_file():
        try:
            p = json.loads(pj.read_text(encoding='utf-8'))
            F['name'] = p.get('name') or F['name']
            F['desc'] = (p.get('description') or '')[:200]
            deps = {**(p.get('dependencies') or {}), **(p.get('devDependencies') or {})}
            for k, v in STACK_KEYS.items():
                if k in deps or any(d.startswith('@' + k + '/') for d in deps):
                    stack.append(v)
            sc = p.get('scripts') or {}
            F['cmds'] = [f'npm run {k}' for k in ('dev', 'start', 'build', 'preview', 'test', 'lint') if k in sc]
            if not stack:
                stack.append('Node.js')
        except Exception:
            stack.append('Node.js')
    mf = root / 'manifest.json'
    if mf.is_file():
        try:
            m = json.loads(mf.read_text(encoding='utf-8'))
            if 'manifest_version' in m:
                stack.insert(0, f"Browser extension (MV{m['manifest_version']})")
                F['desc'] = F['desc'] or (m.get('description') or '')[:200]
                F['name'] = m.get('name') if isinstance(m.get('name'), str) and not m['name'].startswith('__') else F['name']
        except Exception:
            pass
    req = [root / 'requirements.txt', root / 'pyproject.toml']
    txt = ''
    for r in req:
        if r.is_file():
            try:
                txt += r.read_text(encoding='utf-8', errors='ignore').lower()
            except OSError:
                pass
    if txt:
        stack.append('Python')
        for k, v in STACK_KEYS.items():
            if re.search(r'(^|[\s"\'\[,])' + re.escape(k) + r'([\s"\'=<>~\],;]|$)', txt):
                stack.append(v)
    for fn, label in (('go.mod', 'Go'), ('Cargo.toml', 'Rust'), ('composer.json', 'PHP'), ('Gemfile', 'Ruby')):
        if (root / fn).is_file():
            stack.append(label)
    files = list(walk(root))
    ext_count = {}
    for fp, _ in files:
        e = os.path.splitext(fp)[1].lower()
        ext_count[e] = ext_count.get(e, 0) + 1
    if not stack:
        names = {'.py': 'Python', '.js': 'JavaScript', '.ts': 'TypeScript', '.html': 'HTML/CSS/JS site', '.ps1': 'PowerShell', '.sh': 'Shell', '.go': 'Go', '.rs': 'Rust'}
        top = sorted(((c, e) for e, c in ext_count.items() if e in names), reverse=True)[:2]
        stack = [names[e] for _, e in top]
    elif (root / 'index.html').is_file() and not pj.is_file() and not mf.is_file():
        stack.append('static HTML')
    seen = set()
    F['stack'] = [s for s in stack if not (s in seen or seen.add(s))][:6]
    if not F['cmds'] and (root / 'run.sh').is_file():
        F['cmds'] = ['./run.sh']
    F['entry'] = [e for e in ENTRY_CANDIDATES if (root / e).is_file()][:4]
    for rd in ('README.md', 'readme.md', 'README.rst', 'README.txt'):
        if (root / rd).is_file():
            try:
                F['readme'] = (root / rd).read_text(encoding='utf-8', errors='ignore')[:1500]
            except OSError:
                pass
            break
    # items: root-level source files (largest first) and top-level dirs
    items = []
    for e in sorted(os.listdir(root)):
        p = root / e
        if e.startswith('.') or e in IGNORE or e in SKIP_NAMES:
            continue
        if p.is_dir():
            cnt, exts = 0, {}
            for fp, _ in walk(p):
                cnt += 1
                x = os.path.splitext(fp)[1].lower()
                exts[x] = exts.get(x, 0) + 1
            if cnt:
                tops = ', '.join(x for x, _ in sorted(exts.items(), key=lambda t: -t[1])[:3] if x)
                items.append({'name': e + '/', 'kind': 'dir', 'size': cnt * 1000, 'purpose': '', 'fallback': f'{cnt} files ({tops})' if tops else f'{cnt} files'})
        elif p.suffix.lower() in SRC_EXT and p.is_file() and p.stat().st_size > 0:  # is_file: a broken symlink must not kill the whole map
            items.append({'name': e, 'kind': 'file', 'size': p.stat().st_size, 'purpose': first_line(p), 'fallback': ''})
    items.sort(key=lambda i: (-i['size']))
    F['items'] = items[:14]
    F['symbols'] = index(root, files)
    big = []
    for fp, _ in files:
        pth = Path(fp)
        if pth.suffix.lower() in SRC_EXT - {'.md'} and pth.name not in SKIP_NAMES and not pth.name.endswith(('.min.js', '.min.css')):
            try:
                if pth.stat().st_size > 12000:
                    n = nlines(pth)
                    if n >= LARGE_LINES:
                        big.append((n, os.path.relpath(fp, root)))
            except OSError:
                pass
    F['large'] = [f'{p} ({n} lines)' for n, p in sorted(big, reverse=True)[:5]]
    return F


def signature(F):
    core = {'stack': F['stack'], 'cmds': F['cmds'], 'entry': F['entry'], 'symbols': F['symbols'], 'large': [l.split(' (')[0] for l in F['large']]}
    return hashlib.sha1(json.dumps(core, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8]


def one_line(s, n=110):
    return re.sub(r'\s+', ' ', s or '').strip()[:n]


def render(F, summary, sig):
    L = [f'<!-- auto-map:start sig={sig} -->', '## Project map (auto-generated; do not edit this block, put facts under Notes)']
    if summary:
        L.append('Summary: ' + one_line(summary, 220))
    if F['stack']:
        L.append('Stack: ' + ', '.join(F['stack']))
    if F['cmds']:
        L.append('Run: ' + ' | '.join(f'`{c}`' for c in F['cmds']))
    if F['entry']:
        L.append('Entry: ' + ', '.join(F['entry']))
    if F['large']:
        L.append('Big files (grep -n, then Read offset/limit; do not Read whole): ' + ', '.join(F['large']))
    if F['symbols']:
        L.append('Symbols (file: main names; use grep -n to find the line):')
        L += F['symbols']
    L.append(END)
    return '\n'.join(L)


def parse_block(text):
    """-> (summary, sig) from an existing block, or None."""
    m = START_RE.search(text)
    if not m or END not in text[m.end():]:
        return None
    summ = re.search(r'^Summary: (.+)$', text[m.end():text.index(END, m.end())], re.M)
    return (summ.group(1) if summ else ''), m.group(1)


def atomic_write(path, text):
    path = Path(os.path.realpath(path))  # a symlinked CLAUDE.md stays a symlink
    mode = path.stat().st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix='.CLAUDE.md.')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    os.chmod(tmp, mode)  # mkstemp creates 0600: without this every refresh takes away group/other read access
    os.replace(tmp, path)


def spawn_enrich(root):
    try:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(root), '--enrich'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception:
        pass


def build(root):
    """Create or refresh the block. Returns True if Qwen enrichment is worth starting."""
    root = Path(root)
    cm = root / 'CLAUDE.md'
    F = facts(root)
    sig = signature(F)
    if cm.exists():
        old = cm.read_text(encoding='utf-8', errors='ignore')
        pb = parse_block(old)
        if pb is None:
            return False  # user-owned file: never touch
        summary, osig = pb
        if osig == sig:
            return not summary
        block = render(F, summary, sig)
        new = old[:START_RE.search(old).start()] + block + old[old.index(END, START_RE.search(old).end()) + len(END):]
        atomic_write(cm, new)
        return not summary
    block = render(F, '', sig)
    body = f"# {F['name']}\n\n{block}\n\n## Notes\n(durable facts only, one line each; written by Claude under the memory gate)\n"
    try:
        fd = os.open(cm, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return False
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(body)
    return True


# ---------- Qwen enrichment (optional) ----------
SYS = """You describe a project for an AI coding assistant, from the facts given.
Reply with EXACTLY this line and nothing else:
SUMMARY: <one sentence, max 25 words: what the project is and does>
Write in the language of the README (English if there is none). Do not invent features that are not in the facts."""


def enrich(root):
    root = Path(root)
    cm = root / 'CLAUDE.md'
    if not cm.exists():
        return
    old = cm.read_text(encoding='utf-8', errors='ignore')
    pb = parse_block(old)
    if pb is None:
        return
    summary, sig = pb
    if summary:
        return
    F = facts(root)
    lock = CACHE / ('project_map.' + hashlib.sha1(str(root).encode()).hexdigest()[:10] + '.lock')
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        if lock.exists() and time.time() - lock.stat().st_mtime < 600:
            return
        lock.write_text(str(os.getpid()))
    except OSError:
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import prompt_gate as pg
    except Exception:
        lock.unlink(missing_ok=True)
        return
    proc = port = None
    try:
        if not pg.qwen_up():
            if pg.read_state():  # prompt_gate's copy holds the default port but does not answer yet: run a second one on a free port
                with socket.socket() as s:
                    s.bind(('127.0.0.1', 0))
                    port = s.getsockname()[1]
            proc = pg.start_qwen(port)
            if proc is None:
                return
            deadline = time.time() + int(os.environ.get('PROJECT_MAP_START_WAIT', 90))
            while time.time() < deadline and proc.poll() is None and not pg.qwen_up(port):
                time.sleep(0.5)
            if not pg.qwen_up(port):
                return
        lines = [f"Project: {F['name']}", f"Stack: {', '.join(F['stack'])}"]
        if F['desc']:
            lines.append('Description: ' + F['desc'])
        if F['readme']:
            lines.append('README (start):\n' + F['readme'])
        lines.append('Items:\n' + '\n'.join(f"- {i['name']} ({i['fallback'] or str(i['size']) + ' bytes'})" + (f": {i['purpose']}" if i['purpose'] else '') for i in F['items']))
        body = {'model': 'qwen4-local', 'messages': [{'role': 'system', 'content': SYS}, {'role': 'user', 'content': '\n'.join(lines)[:6000]}],
                'max_tokens': 400, 'temperature': 0, 'chat_template_kwargs': {'enable_thinking': False, 'reasoning_effort': 'off'}}
        st, raw = pg._http('POST', '/v1/chat/completions', json.dumps(body).encode(), timeout=120, port=port)
        out = json.loads(raw)['choices'][0]['message'].get('content') or ''
    except Exception:
        return
    finally:
        if proc and os.environ.get('PROMPT_GATE_KEEP') != '1':
            pg.stop_qwen(proc)
        lock.unlink(missing_ok=True)
    new_sum = ''
    for ln in out.splitlines():
        ln = ln.strip().lstrip('-* ').replace('**', '')
        if ln.upper().startswith('SUMMARY:'):
            x = ln.split(':', 1)[1].strip()
            if 8 <= len(x) <= 300:
                new_sum = x
    if not new_sum:
        return
    cur = cm.read_text(encoding='utf-8', errors='ignore')  # re-read: Claude may have edited Notes meanwhile
    m = START_RE.search(cur)
    if not m or END not in cur[m.end():] or m.group(1) != sig:
        return
    block = render(F, new_sum, sig)
    atomic_write(cm, cur[:m.start()] + block + cur[cur.index(END, m.end()) + len(END):])


def main():
    if off() or len(sys.argv) < 2:
        return
    root = sys.argv[1]
    if '--enrich' in sys.argv:
        enrich(root)
    elif build(root):
        spawn_enrich(root)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
