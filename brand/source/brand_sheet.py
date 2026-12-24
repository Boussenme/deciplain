#!/usr/bin/env python3
"""Renders brand/deciplain-brand-sheet.png from the generated SVGs. Run after build_brand.py."""
import os, shutil, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); BRAND = os.path.abspath(os.path.join(HERE, '..'))
S = lambda name: f'../svg/deciplain-{name}.svg'

html = f'''<!doctype html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0;padding:0}} body{{width:1536px;height:1024px;background:#14141A;color:#F0EEF1;
font-family:'Hanken Grotesk','Noto Sans',sans-serif;font-weight:600;overflow:hidden}}
.row{{display:flex;align-items:center;justify-content:center;gap:70px;margin:0 72px;border-bottom:1px solid #3B3B48}}
.top{{height:372px}} .mid{{height:358px;gap:110px}} .low{{height:294px;border:0;gap:120px}}
.role{{display:flex;align-items:center;gap:36px;font-size:52px}}
.list{{display:grid;gap:22px;font-size:32px}} .list div{{display:flex;align-items:center;gap:26px}}
.rule{{width:1px;height:170px;background:#3B3B48}}
</style></head><body>
<div class="row top"><img src="{S('logo-on-dark')}" width="900"><img src="{S('app-icon')}" width="226"></div>
<div class="row mid"><span class="role"><img src="{S('guide')}" width="220">Guide</span><span class="role"><img src="{S('architect')}" width="220">Architect</span></div>
<div class="row low"><div class="list"><div><img src="{S('guide')}" width="68">Guide</div><div><img src="{S('architect')}" width="68">Architect</div></div>
<span class="rule"></span><img src="{S('logo-on-dark')}" width="490"></div>
</body></html>'''

with open(os.path.join(HERE, 'sheet.html'), 'w') as handle:
    handle.write(html)
tmp = tempfile.mkdtemp(prefix='sheet')
subprocess.run(['google-chrome', '--headless=new', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1', f'--screenshot={BRAND}/deciplain-brand-sheet.png',
                '--window-size=1536,1024', f'--user-data-dir={tmp}', 'file://' + os.path.join(HERE, 'sheet.html')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
shutil.rmtree(tmp, ignore_errors=True); print('sheet written')
