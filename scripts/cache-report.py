#!/usr/bin/env python3
"""cache-report: measure instead of believe. Reads Claude Code transcripts (~/.claude/projects/**/*.jsonl) and prints,
per session: turns, prompt-cache hit ratio, cache "breaks" (a later turn that re-writes a big chunk of the prefix),
weighted usage units (input 1, cache-write 1.25, cache-read 0.1, output 5 - community estimate) and how often the
token-saver hooks blocked a tool call. Usage: cache-report.py [--since YYYY-MM-DD] [--top N] [--min-turns N]"""
import argparse, datetime as dt, glob, json, os
from pathlib import Path

W_IN, W_CW, W_CR, W_OUT = 1.0, 1.25, 0.1, 5.0
MARKS = ('ROUTE GUARD', 'read-once:')


def sessions(since):
    for f in glob.glob(str(Path.home() / '.claude/projects/**/*.jsonl'), recursive=True):
        if dt.datetime.fromtimestamp(os.path.getmtime(f)) < since:
            continue
        seen, turns, blocks, first = set(), [], 0, None
        for line in open(f, errors='replace'):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            m = d.get('message')
            if not isinstance(m, dict):
                continue
            if isinstance(m.get('content'), list):
                for c in m['content']:
                    if isinstance(c, dict) and c.get('type') == 'tool_result':
                        txt = json.dumps(c.get('content', ''))
                        if any(k in txt for k in MARKS):
                            blocks += 1
            u = m.get('usage')
            if not u or m.get('model') == '<synthetic>' or m.get('id') in seen:
                continue
            seen.add(m.get('id'))
            ts = d.get('timestamp', '')
            first = first or ts
            turns.append((u.get('input_tokens', 0), u.get('cache_creation_input_tokens', 0),
                          u.get('cache_read_input_tokens', 0), u.get('output_tokens', 0)))
        if turns:
            yield f, first, turns, blocks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', default=(dt.date.today() - dt.timedelta(days=7)).isoformat())
    ap.add_argument('--top', type=int, default=15)
    ap.add_argument('--min-turns', type=int, default=5)
    a = ap.parse_args()
    since = dt.datetime.fromisoformat(a.since)
    rows, tot = [], [0, 0, 0, 0, 0, 0]
    for f, first, turns, blocks in sessions(since):
        i = sum(t[0] for t in turns); cw = sum(t[1] for t in turns); cr = sum(t[2] for t in turns); o = sum(t[3] for t in turns)
        # break = a non-first turn that writes >25k tokens while reading much less than it wrote
        breaks = sum(1 for t in turns[1:] if t[1] > 25000 and t[2] < t[1])
        units = i * W_IN + cw * W_CW + cr * W_CR + o * W_OUT
        hit = cr / (cr + cw + i) if (cr + cw + i) else 0
        mx = max(x[0]+x[1]+x[2] for x in turns)
        rows.append((units, len(turns), hit, breaks, blocks, (first or '')[:16], Path(f).parent.name[-24:], mx))
        for k, v in enumerate((units, len(turns), breaks, blocks, cr, cw + i)):
            tot[k] += v
    rows.sort(reverse=True)
    print(f'{"units":>12} {"turns":>5} {"hit%":>5} {"breaks":>6} {"blocks":>6} {"maxctx":>8}  started          project')
    for r in rows[:a.top]:
        if r[1] >= a.min_turns:
            print(f'{r[0]:>12,.0f} {r[1]:>5} {r[2]*100:>5.1f} {r[3]:>6} {r[4]:>6} {r[7]:>8,}  {r[5]}  {r[6]}')
    n = len(rows)
    print(f'\nsessions={n} turns={tot[1]} units={tot[0]:,.0f} overall hit={tot[4]/max(1,tot[4]+tot[5])*100:.1f}% '
          f'cache-breaks={tot[2]} hook-blocks={tot[3]}')
    print('hit% high (>90) = cache works. breaks = turns that re-wrote a big prefix: see code.claude.com/docs/en/prompt-caching')


if __name__ == '__main__':
    main()
