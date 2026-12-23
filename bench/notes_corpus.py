#!/usr/bin/env python3
"""Cut real transcripts into chat segments (user messages + assistant replies, no tool output) for the Notes experiment.
Writes bench/fx_real/_notes/segments.jsonl (git-ignored: it is your own chat history). Also prints how often each trigger
for a background writer would fire. Exclude a running session with BENCH_SKIP_SESSION=<id prefix>.
"""
import collections, json, os, random
from pathlib import Path

OUT = Path(__file__).resolve().parent / 'fx_real' / '_notes' / 'segments.jsonl'
N, SIZE, MIN = 30, 10, 3


def clip(s, n):
    s = ' '.join(s.split())
    return s if len(s) <= n else s[:n * 2 // 3] + ' … ' + s[-n // 3:]


def turns_of(path):
    turns, compacts, cwd = [], 0, ''
    for line in open(path, encoding='utf-8', errors='ignore'):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        cwd = cwd or e.get('cwd', '')
        if e.get('subtype') == 'compact_boundary':
            compacts += 1
        if e.get('isSidechain') or e.get('isMeta') or e.get('isCompactSummary') or e.get('type') not in ('user', 'assistant'):
            continue
        c = (e.get('message') or {}).get('content')
        blocks = [c] if isinstance(c, str) else [b.get('text', '') for b in c or [] if isinstance(b, dict) and b.get('type') == 'text']
        text = ' '.join(b for b in blocks if b and not b.lstrip().startswith(('<', '[Request interrupted'))).strip()
        if not text:
            continue
        if e['type'] == 'user':
            turns.append([text, ''])
        elif turns:
            turns[-1][1] = text  # keep the last reply of the turn
    return turns, compacts, cwd


def main():
    skip = os.environ.get('BENCH_SKIP_SESSION') or '\0'
    segs, stats = [], collections.Counter()
    for f in sorted(Path.home().glob('.claude/projects/*/*.jsonl')):
        if f.name.startswith(skip) or '-tmp-' in f.parent.name:
            continue
        turns, compacts, cwd = turns_of(f)
        if not turns:
            continue
        stats['sessions'] += 1
        stats['fires every 10th message'] += len(turns) // SIZE
        stats['fires on compaction'] += compacts
        stats['fires at session end'] += 1
        stats['fires when >=3 new messages'] += (len(turns) + SIZE - 3) // SIZE
        stats['sessions with >=10 messages'] += len(turns) >= SIZE
        stats['messages'] += len(turns)
        stats['messages never seen by the 10th-message trigger'] += len(turns) % SIZE
        for i in range(0, len(turns), SIZE):
            part = turns[i:i + SIZE]
            if len(part) >= MIN:
                text = '\n'.join(f'USER: {clip(u, 350)}\nASSISTANT: {clip(a, 300)}' for u, a in part)
                segs.append({'id': f'{f.stem[:8]}-{i // SIZE}', 'project': Path(cwd).name, 'text': text})
    random.seed(7)
    by = collections.defaultdict(list)
    for s in segs:
        by[s['project']].append(s)
    for v in by.values():
        random.shuffle(v)
    pick = []
    while len(pick) < min(N, len(segs)):  # round-robin over projects so one long chat does not dominate
        for v in by.values():
            if v and len(pick) < N:
                pick.append(v.pop())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(''.join(json.dumps(s, ensure_ascii=False) + '\n' for s in pick), encoding='utf-8')
    print(dict(stats))
    print(f'segments total {len(segs)}, picked {len(pick)}, projects {len(by)}, chars {sum(len(s["text"]) for s in pick)}')


if __name__ == '__main__':
    main()
