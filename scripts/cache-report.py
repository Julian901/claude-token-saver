#!/usr/bin/env python3
"""cache-report: measure instead of believe. Reads Claude Code transcripts (~/.claude/projects/**/*.jsonl) and prints,
per session: turns, prompt-cache hit ratio, cache "breaks" (a later turn that re-writes a big chunk of the prefix),
weighted usage units (input 1, cache-write 1.25, cache-read 0.1, output 5 - community estimate), the share of units
spent on turns with more than 200k context and the chat title. prompt_gate blocks come from its own log. Usage: cache-report.py [--since YYYY-MM-DD] [--top N] [--min-turns N]"""
import argparse, datetime as dt, glob, json, os
from pathlib import Path

W_IN, W_CW, W_CR, W_OUT = 1.0, 1.25, 0.1, 5.0
BIG_CTX = 200_000
GATE_LOG = Path.home() / '.claude/cache/prompt_gate.jsonl'


def weigh(t):
    return t[0] * W_IN + t[1] * W_CW + t[2] * W_CR + t[3] * W_OUT


def gate_blocks(since):
    n = 0
    try:
        for line in GATE_LOG.open(errors='replace'):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            n += d.get('verdict') == 'NEW' and d.get('mode') == 'block' and d.get('ts', 0) >= since.timestamp()
    except OSError:
        pass
    return n


def sessions(since):
    for f in glob.glob(str(Path.home() / '.claude/projects/**/*.jsonl'), recursive=True):
        if dt.datetime.fromtimestamp(os.path.getmtime(f)) < since:
            continue
        seen, turns, first, title = set(), [], None, ''
        for line in open(f, errors='replace'):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get('type') in ('ai-title', 'custom-title'):
                title = d.get('customTitle') or d.get('aiTitle') or title
            m = d.get('message')
            if not isinstance(m, dict):
                continue
            u = m.get('usage')
            if not u or m.get('model') == '<synthetic>' or m.get('id') in seen:
                continue
            seen.add(m.get('id'))
            ts = d.get('timestamp', '')
            first = first or ts
            turns.append((u.get('input_tokens', 0), u.get('cache_creation_input_tokens', 0),
                          u.get('cache_read_input_tokens', 0), u.get('output_tokens', 0)))
        if turns:
            if not title:  # subagent transcripts and untitled chats: folder name
                title = 'subagent' if '/subagents/' in f else Path(f).parent.name[-24:]
            yield first, turns, title


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', default=(dt.date.today() - dt.timedelta(days=7)).isoformat())
    ap.add_argument('--top', type=int, default=15)
    ap.add_argument('--min-turns', type=int, default=5)
    a = ap.parse_args()
    since = dt.datetime.fromisoformat(a.since)
    rows, tot = [], [0, 0, 0, 0, 0, 0]
    for first, turns, title in sessions(since):
        i = sum(t[0] for t in turns); cw = sum(t[1] for t in turns); cr = sum(t[2] for t in turns)
        # break = a non-first turn that writes >25k tokens while reading much less than it wrote
        breaks = sum(1 for t in turns[1:] if t[1] > 25000 and t[2] < t[1])
        units = sum(weigh(t) for t in turns)
        big = sum(weigh(t) for t in turns if sum(t[:3]) > BIG_CTX)
        hit = cr / (cr + cw + i) if (cr + cw + i) else 0
        mx = max(sum(t[:3]) for t in turns)
        rows.append((units, len(turns), hit, breaks, big / units if units else 0, (first or '')[:16], title[:50], mx))
        for k, v in enumerate((units, len(turns), breaks, big, cr, cw + i)):
            tot[k] += v
    rows.sort(reverse=True)
    print(f'{"units":>12} {"turns":>5} {"hit%":>5} {"breaks":>6} {">200k%":>6} {"maxctx":>8}  {"started":<16}  chat')
    for r in rows[:a.top]:
        if r[1] >= a.min_turns:
            print(f'{r[0]:>12,.0f} {r[1]:>5} {r[2]*100:>5.1f} {r[3]:>6} {r[4]*100:>6.0f} {r[7]:>8,}  {r[5]:<16}  {r[6]}')
    print(f'\nsessions={len(rows)} turns={tot[1]} units={tot[0]:,.0f} overall hit={tot[4]/max(1,tot[4]+tot[5])*100:.1f}% '
          f'cache-breaks={tot[2]} units>200k={tot[3]/max(1,tot[0])*100:.0f}% prompt_gate-blocks={gate_blocks(since)}')
    print('hit% high (>90) = cache works. breaks = turns that re-wrote a big prefix: see code.claude.com/docs/en/prompt-caching')


if __name__ == '__main__':
    main()
