#!/usr/bin/env python3
"""CLAUDE.md map variants for exp_memory.py. Text is cached in bench/fx_real/_maps/<project>.<variant>.md.

  M0  no CLAUDE.md
  (M1, the map measured before 2026-12-23 as "current", is hooks/project_map.py at commit 073c80d)
  M2  detailed map: local Qwen describes every source file
  M3  current hooks/project_map.py: symbol index made by script (file -> names, no line numbers) + one Qwen sentence

  python3 bench/map_variants.py            # build every variant for every fixture (both need the local Qwen)
"""
import json, os, re, shutil, sys, tempfile, time
from pathlib import Path

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B.parent / 'hooks'))
import project_map as pm  # noqa: E402
import prompt_gate as pg  # noqa: E402

FX = B / 'fx_real'
MAPS = FX / '_maps'
def wrap(name, block):
    return f'# {name}\n\n{block}\n\n## Notes\n(durable facts only, one line each; written by Claude under the memory gate)\n'


def m3(root):
    """The map the hook builds now: script facts, symbol index, one Qwen sentence."""
    with tempfile.TemporaryDirectory() as t:
        wd = Path(t) / root.name
        shutil.copytree(root, wd)
        pm.build(wd)
        pm.enrich(wd)
        return (wd / 'CLAUDE.md').read_text(encoding='utf-8')


SYS2 = ('You describe one source file for an AI coding assistant. Reply with ONE line, max 25 words: what the file does and '
        'where its key logic is (function names from the list). Write in Russian. Only facts visible in the text. No markdown.')


def ask(system, user, max_tokens):
    body = {'model': 'argus-local', 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
            'max_tokens': max_tokens, 'temperature': 0, 'chat_template_kwargs': {'enable_thinking': False, 'reasoning_effort': 'off'}}
    _, raw = pg._http('POST', '/v1/chat/completions', json.dumps(body).encode(), timeout=600)
    return (json.loads(raw)['choices'][0]['message'].get('content') or '').strip()


class Qwen:
    def __enter__(self):
        self.proc = None
        if not pg.model_up():
            self.proc = pg.start_model(pg.PORT)
            if self.proc is None:
                raise SystemExit('no Qwen start command')
            deadline = time.time() + 180
            while time.time() < deadline and self.proc.poll() is None and not pg.model_up():
                time.sleep(0.5)
            if not pg.model_up():
                raise SystemExit('Qwen did not start')
        return self

    def __exit__(self, *a):
        if self.proc:
            pg.stop_model(self.proc)


def m2(root):
    summary = (pm.parse_block(get(root.name, 'M3')) or ('',))[0]
    F = pm.facts(root)
    files = pm.sources(root, list(pm.walk(root)))
    F['symbols'] = []
    head = pm.render(F, summary, pm.signature(F)).replace('\n' + pm.END, '')
    lines = ['Files (detailed):']
    with Qwen():
        for rel, p in files:
            text = p.read_text(encoding='utf-8', errors='ignore')
            d = ask(SYS2, f"File: {rel}\nNames: {', '.join(pm.symbols(p)[:30])}\n---\n{text[:3500]}", 120)
            d = pm.one_line(d, 220)
            lines.append(f'- {rel}' + (f' - {d}' if d else ''))
            print(f'  M2 {root.name} {rel}', flush=True)
    return wrap(root.name, '\n'.join([head, *lines, pm.END]))


def get(name, variant):
    """CLAUDE.md text of a variant ('' for M0); built once, then read from the cache."""
    if variant == 'M0':
        return ''
    f = MAPS / f'{name}.{variant}.md'
    if not f.exists():
        MAPS.mkdir(parents=True, exist_ok=True)
        f.write_text({'M2': m2, 'M3': m3}[variant](FX / name), encoding='utf-8')
    return f.read_text(encoding='utf-8')


def fixtures():
    return sorted(p.name for p in FX.iterdir() if p.is_dir() and not p.name.startswith('_'))


if __name__ == '__main__':
    for name in fixtures():
        for v in ('M3', 'M2'):
            t0 = time.time()
            text = get(name, v)
            print(f'{name} {v}: {len(text)} chars, {time.time() - t0:.0f} s', flush=True)
