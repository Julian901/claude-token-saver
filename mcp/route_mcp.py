#!/usr/bin/env python3
"""route MCP server: exposes route.py as one native tool `route_delegate` (stdio, no dependencies).
Idea borrowed from JuliusBrussee/caveman agents/delegate (caveman-delegate-mcp, Apache-2.0): one bounded
subtask -> cheap worker -> compact report. Register: claude mcp add -s user route -- python3 /path/to/route_mcp.py"""
import json, subprocess, sys
from pathlib import Path

ROUTE = Path.home() / '.claude/skills/route/route.py'
TOOL = {
    'name': 'route_delegate',
    'description': ('Offload a token-heavy READ/SEARCH/EXTRACT subtask (many files, big logs, screenshots/OCR) to a free worker '
                    '(local Qwen4, Nvidia NIM). Returns a compact report. NEVER for core logic, design or writing project code.'),
    'inputSchema': {
        'type': 'object',
        'properties': {
            'prompt': {'type': 'string', 'description': 'Exact brief: goal, paths, output format (e.g. "path:line list, max 20 lines")'},
            'cwd': {'type': 'string', 'description': 'Working directory the worker may read'},
            'worker': {'type': 'string', 'enum': ['qwen', 'nim'], 'default': 'qwen'},
            'files': {'type': 'array', 'items': {'type': 'string'}},
            'images': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Image paths (qwen only)'},
            'private': {'type': 'boolean', 'description': 'Never fall back to cloud workers'},
        },
        'required': ['prompt', 'cwd'],
    },
}


def call(args):
    cmd = [sys.executable, str(ROUTE), args.get('worker', 'qwen'), args['prompt'], '--cwd', args['cwd'], '--timeout', '120']
    if args.get('files'): cmd += ['--files', *args['files']]
    if args.get('images'): cmd += ['--image', *args['images']]
    if args.get('private'): cmd.append('--private')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    meta = (r.stderr.strip().splitlines() or [''])[-1]
    if r.returncode != 0:
        return f'route failed: {r.stderr.strip()[-600:] or r.stdout.strip()[-600:]}', True
    return f'{r.stdout.strip()}\n{meta}', False


def reply(i, result=None, error=None):
    msg = {'jsonrpc': '2.0', 'id': i}
    msg.update({'error': error} if error else {'result': result})
    sys.stdout.write(json.dumps(msg) + '\n'); sys.stdout.flush()


for line in sys.stdin:
    try:
        m = json.loads(line)
    except ValueError:
        continue
    i, method = m.get('id'), m.get('method')
    if method == 'initialize':
        v = (m.get('params') or {}).get('protocolVersion', '2024-11-05')
        reply(i, {'protocolVersion': v, 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'route', 'version': '1.0.0'}})
    elif method == 'tools/list':
        reply(i, {'tools': [TOOL]})
    elif method == 'tools/call':
        p = m.get('params') or {}
        if p.get('name') != 'route_delegate':
            reply(i, error={'code': -32602, 'message': 'unknown tool'}); continue
        try:
            text, err = call(p.get('arguments') or {})
        except Exception as e:  # keep the server alive
            text, err = f'route error: {e}', True
        reply(i, {'content': [{'type': 'text', 'text': text}], 'isError': err})
    elif method == 'ping':
        reply(i, {})
    elif i is not None:
        reply(i, error={'code': -32601, 'message': f'method not found: {method}'})
