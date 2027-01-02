#!/usr/bin/env python3
"""SessionStart hook: make sure a real project has a CLAUDE.md with an auto-generated map. Fail-open, stdlib only, prints NOTHING
(SessionStart stdout would be added to the context), 0 Claude tokens, never waits for the local model (it runs in a detached background process).

Project = nearest folder upward from the session cwd that has .git; else the cwd itself, if it looks like a project
(a marker file such as package.json / manifest.json / pyproject.toml / requirements.txt / go.mod ..., or >= 3 source files in its root).
Skipped: anything outside your home folder, the home folder itself, Downloads/Desktop/Documents roots, the app's scratch workspaces, ~/.claude, folders with AGENTS.md.
A CLAUDE.md that you wrote yourself (no auto-map markers) is never touched. See hooks/project_map.py for what the block contains.
Off: PROJECT_MAP_MODE=off or file ~/.claude/cache/project_map.mode containing "off". Re-checked at most once per 10 minutes per project.
"""
import hashlib, json, os, subprocess, sys, time
from pathlib import Path

HOME = Path.home()
CACHE = HOME / '.claude/cache'
MARKERS = ('package.json', 'manifest.json', 'pyproject.toml', 'requirements.txt', 'go.mod', 'Cargo.toml', 'composer.json', 'Gemfile', 'pom.xml', 'build.gradle', 'Makefile')
SRC = {'.py', '.js', '.mjs', '.ts', '.tsx', '.jsx', '.astro', '.vue', '.html', '.css', '.sh', '.ps1', '.go', '.rs', '.php', '.rb', '.java', '.kt', '.c', '.cpp', '.cs'}
SKIP_ROOTS = {'Downloads', 'Загрузки', 'Desktop', 'Рабочий стол', 'Documents', 'Документы', 'Projects', 'projects'}


def off():
    if os.environ.get('PROJECT_MAP_MODE') == 'off':
        return True
    try:
        return (CACHE / 'project_map.mode').read_text().strip() == 'off'
    except Exception:
        return False


def find_root(cwd):
    p = cwd
    while p != HOME and p != p.parent and HOME in p.parents:
        if (p / '.git').exists():
            return p
        p = p.parent
    return cwd


def looks_like_project(root):
    if any((root / m).exists() for m in MARKERS):
        return True
    try:
        n = sum(1 for e in root.iterdir() if e.is_file() and e.suffix.lower() in SRC)
    except OSError:
        return False
    return n >= 3


def main():
    if off():
        return
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    cwd = Path(data.get('cwd') or os.getcwd()).resolve()
    s = str(cwd)
    if (cwd == HOME or HOME not in cwd.parents or '/scratch-workspaces/' in s or '/.claude' in s
            or '/.config/' in s or '/.cache/' in s or '/node_modules/' in s):
        return
    root = find_root(cwd)
    if root == HOME or root.parent == HOME and root.name in SKIP_ROOTS or (root / 'AGENTS.md').exists():
        return
    if not (root / '.git').exists() and not looks_like_project(root):
        return
    cm = root / 'CLAUDE.md'
    if cm.exists() and 'auto-map:start' not in cm.read_text(encoding='utf-8', errors='ignore')[:20000]:
        return  # user-owned
    stamp = CACHE / ('project_map.' + hashlib.sha1(str(root).encode()).hexdigest()[:10] + '.stamp')
    try:
        if stamp.exists() and time.time() - stamp.stat().st_mtime < 600 and cm.exists():
            return
        CACHE.mkdir(parents=True, exist_ok=True)
        stamp.write_text(str(root))
    except OSError:
        pass
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    import project_map
    if project_map.build(root):
        project_map.spawn_enrich(root)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
