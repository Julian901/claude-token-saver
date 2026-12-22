#!/usr/bin/env python3
"""Deterministic synthetic fixtures F1..F5 under bench/fx_src/. Needles have known answers (see ANSWERS in bench.py)."""
import random, os, subprocess, textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

R = random.Random(42)
ROOT = Path(__file__).parent / 'fx_src'
import shutil
shutil.rmtree(ROOT, ignore_errors=True)

WORDS = 'order invoice ledger cache queue worker retry batch audit tenant session token render parse index shard replica stream'.split()


def filler(n, r):
    out = []
    for i in range(n):
        a, b, c = r.choice(WORDS), r.choice(WORDS), r.choice(WORDS)
        out.append(f'    {a}_{i} = self.{b}.get("{c}", {r.randint(1, 999)})  # {a} {b} {c} step {i}')
    return '\n'.join(out)


# ---------- F1: 40-file repo with 5 needles
f1 = ROOT / 'f1'
mods = [f'{w}_{k}' for w in WORDS for k in range(3)][:40]
needles = {
    3: 'INVOICE_SYNC_TIMEOUT_MS = 4180  # invoice-sync worker hard timeout',
    11: 'def loyalty_discount_cap(tier):  # computes the loyalty discount cap\n    return {"gold": 0.17, "silver": 0.09}.get(tier, 0.0)',
    19: 'EXPORT_BUCKET_ENV = "ACME_EXPORTS_S3_BUCKET"  # env var naming the S3 bucket for exports',
    27: 'def handle_418(request):  # the only HTTP 418 handler in the project\n    return Response("teapot", status=418)',
    35: 'AUDIT_API_DEFAULT_PAGE_SIZE = 37  # default page size of the audit API',
}
for i, m in enumerate(mods):
    d = f1 / ('pkg_%d' % (i // 8))
    d.mkdir(parents=True, exist_ok=True)
    body = f'"""Module {m}."""\n\n\nclass {m.title().replace("_", "")}:\n  def run(self):\n{filler(70, R)}\n'
    if i in needles:
        body += '\n\n' + needles[i] + '\n'
    (d / f'{m}.py').write_text(body)
(f1 / 'README.md').write_text('# acme service\nInternal service. See pkg_* modules.\n')

# ---------- F2: 400KB log, 3 anomalies
f2 = ROOT / 'f2'; f2.mkdir(parents=True)
lines = []
hosts = [f'app-{i:02d}' for i in range(1, 9)]
for i in range(4200):
    t = 1000 + i
    h = R.choice(hosts)
    lines.append(f'2026-12-10T{(t//3600)%24:02d}:{(t//60)%60:02d}:{t%60:02d}Z {h} INFO req={R.randint(10**7, 10**8-1)} GET /api/v1/items/{R.randint(1,9999)} 200 {R.randint(3,90)}ms')
lines[1337] = '2026-12-10T00:22:17Z app-03 ERROR req=55501234 POST /api/v1/orders 500 DB deadlock detected on table orders_lock'
lines[2901] = '2026-12-10T00:48:21Z app-06 FATAL kernel: Out of memory: Killed process 8812 (java) at 00:48:21Z'
lines[3333] = '2026-12-10T00:55:33Z app-07 WARN clock skew detected: local time differs from NTP by 41s'
(f2 / 'app.log').write_text('\n'.join(lines) + '\n')

# ---------- F3: screenshot with text
f3 = ROOT / 'f3'; f3.mkdir(parents=True)
img = Image.new('RGB', (900, 420), (30, 30, 36)); dr = ImageDraw.Draw(img)
fnt = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf', 20)
txt = ['$ deploy --env staging', 'Deploying build 8f3a91c ...', 'ERROR E-7731: certificate for api.acme.test expired 2026-12-02',
       'Hint: renew with `certbot renew --cert-name acme-api`', 'Retries left: 3 / ticket OPS-4492', 'Exit code 74']
for k, l in enumerate(txt):
    dr.text((20, 20 + k * 40), l, fill=(220, 230, 220), font=fnt)
img.save(f3 / 'shot.png')

# ---------- F4: noisy commands + git history
f4 = ROOT / 'f4'; f4.mkdir(parents=True)
(f4 / 'run_tests.sh').write_text(textwrap.dedent('''\
    #!/bin/bash
    for i in $(seq 1 600); do echo "PASS tests/unit/test_module_$i.py::test_case_$i [  0.0$((i%9))s ] collected fixtures ok"; done
    echo "FAIL tests/integration/test_billing.py::test_refund_rounding - AssertionError: expected 10.05 got 10.04"
    for i in $(seq 1 200); do echo "PASS tests/integration/test_x_$i.py ok"; done
    echo "FAIL tests/integration/test_auth.py::test_token_expiry - TimeoutError: token store unreachable"
    echo "2 failed, 800 passed"
    exit 1
'''))
(f4 / 'build.sh').write_text('#!/bin/bash\nfor i in $(seq 1 400); do echo "[build] compiling unit_$i (opt level 2) warning: unused variable tmp_$i"; done\necho "[build] WARNING deprecated API used in unit_77: use v2 client"\necho BUILD OK\n')
os.chmod(f4 / 'run_tests.sh', 0o755); os.chmod(f4 / 'build.sh', 0o755)
env = dict(os.environ, GIT_AUTHOR_DATE='2026-01-01T00:00:00', GIT_COMMITTER_DATE='2026-01-01T00:00:00')
def git(*a): subprocess.run(['git', *a], cwd=f4, env=env, check=True, capture_output=True)
git('init', '-q'); git('config', 'user.email', 'x@x'); git('config', 'user.name', 'x')
for i in range(120):
    (f4 / 'log.txt').write_text(f'change {i}\n')
    who = ['Alice Ng', 'Bob Ruiz', 'Carol Wei'][i % 3]
    git('add', '-A'); git('-c', f'user.name={who}', 'commit', '-q', '-m', f'change {i}: ' + ('fix rounding in refund flow' if i == 77 else f'misc update {i}'))

# ---------- F5: config file for edit loop
f5 = ROOT / 'f5'; f5.mkdir(parents=True)
(f5 / 'config.py').write_text('\n'.join(f'SETTING_{i:03d} = {i}  # default {i}' for i in range(260)) + '\n')
print('ok', sum(1 for _ in ROOT.rglob('*') if _.is_file()), 'files')
