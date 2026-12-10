#!/usr/bin/env python3
"""WA08·2026-11-10 格式锁定门禁（Suwa pt297u「没按照原来的格式，为什么老是出这样的问题」）。
最终 HTML 必须沿用锁定模板的结构／类名／LOGO／样式，与模板比对不通过就不出包。锁定模板（只读，不改）：
- 新品推荐页：04_样板交付示例/WA08_标准样张_20261105/泰安万达店_新品推荐看板_货盘评分标准样张_20261105.html（Suwa 11-05 确认）
- 运营看板：  04_样板交付示例/WA08_标准样张_20261105/泰安万达店_整店运营看板_评分标准样张_20261105.html（同上；VI 源自 03_格式模板VI与导出代码/xinluo-bento-dashboard-template.html）
比对项全部从模板文件现场读取（类名、<style> 指纹），不在代码里另写一套版式。本门禁不涉及、不改动铁律 2.1–2.3 与 5.18 文字。"""
from __future__ import annotations
import hashlib, re
from pathlib import Path

KN = Path('/cursor/stores/store-769d212c-e669-44c1-8aa8-1b32be09a23d/knowledge/执行纪律与格式资料_WA08')
SAMPLE = KN / '04_样板交付示例' / 'WA08_标准样张_20261105'
TPL = {'newprod': SAMPLE / '泰安万达店_新品推荐看板_货盘评分标准样张_20261105.html',
       'dashboard': SAMPLE / '泰安万达店_整店运营看板_评分标准样张_20261105.html'}
VI_TEMPLATE = KN / '03_格式模板VI与导出代码' / 'xinluo-bento-dashboard-template.html'
# 结构类（与数据无关）；每一个都必须在锁定模板里真实存在，否则门禁自身报错
REQ = {'newprod': ['wrap', 'vi', 'np-card', 'mod-h', 'sc-wrap', 'sc-hero', 'sc-dims', 'sc-d', 'sc-bar', 'sc-tip', 'bd-grid', 'bd', 'bn', 'bc', 'bu', 'bdx', 'note'],
       'dashboard': ['wrap', 'vi', 'grid', 'card', 's12', 'lbl', 'sc-wrap', 'sc-hero', 'sc-dims', 'sc-d', 'sc-bar', 'sc-tip', 'todo-grid', 'bd-grid', 'bd', 'bn', 'bc', 'bu', 'bdx', 'ft', 'sv-conv']}
LOGO_ALT = 'DEKU得库 AI智能运营'
LIME = '#C8F33D'


def classes(s):
    return {c for k in re.findall(r'class="([^"]*)"', s) for c in k.split()}


def styles(s):
    return [hashlib.sha1(x.encode()).hexdigest()[:12] for x in re.findall(r'<style>.*?</style>', s, re.S)]


def _template(kind):
    t = TPL[kind].read_text(encoding='utf-8')
    miss = [c for c in REQ[kind] if c not in classes(t)]
    if miss: raise RuntimeError(f'锁定模板 {TPL[kind].name} 缺结构类 {miss}（门禁配置错误，不放行）')
    return t


def _block(s, start):
    """从 start 处的 <div 开始，按 div 配对取完整块。"""
    depth = 0
    for t in re.finditer(r'<div\b|</div>', s[start:]):
        depth += 1 if t.group().startswith('<div') else -1
        if depth == 0: return s[start:start + t.end()]
    return s[start:]


def check(html, kind):
    """返回问题清单；空清单＝与锁定模板一致。"""
    t = _template(kind); bad = []
    c = classes(html)
    miss = [x for x in REQ[kind] if x not in c]
    if miss: bad.append(f'缺锁定模板结构类 {miss}')
    ts, hs = styles(t), styles(html)
    core = ts[:2]  # 模板前两段 <style>＝版式与表格样式，必须逐字一致
    if not all(x in hs for x in core): bad.append('版式 <style> 与锁定模板不一致')
    if len(hs) < len(ts): bad.append(f'<style> 段数 {len(hs)} < 模板 {len(ts)}')
    m = re.search(r'<div class="vi"[^>]*>', html)
    vi = _block(html, m.start()) if m else ''
    if not (vi and re.search(r'<img\b[^>]*alt="' + re.escape(LOGO_ALT) + '"', vi) and re.search(r'src="data:image/(?:jpeg|png);base64,[A-Za-z0-9+/=]{5000,}"', vi)):
        bad.append('LOGO（DEKU得库 AI智能运营，base64 内嵌）缺失或不在 vi 区')
    if LIME.lower() not in html.lower(): bad.append('缺青柠 #C8F33D')
    if re.search(r'<(?:script|link|img|iframe)\b[^>]*(?:src|href)="(?:https?:)?//', html, re.I) or re.search(r'@import\s+url\(\s*["\']?(?:https?:)?//', html, re.I):
        bad.append('引用外网资源，离线打不开')
    if 'font-family:sans-serif' in html.replace(' ', '') and 'max-width:1280px' in html.replace(' ', ''):
        bad.append('出现白底大表格兜底版式（v2 事故形态）')
    w = re.search(r'<body[^>]*>\s*(?:<div[^>]*>[^<]*</div>)?\s*<div class="wrap"', html)
    if not w: bad.append('<body> 首个容器不是 .wrap（模块漂到版心外）')
    # 八大板块折叠明细：每块 summary 必须是 bn+bc+bu，正文在 bdx
    det = re.findall(r'<details class="bd"[^>]*><summary>(.*?)</summary>\s*<div class="bdx">', html, re.S)
    if not det: bad.append('无板块折叠明细（details.bd/summary/bdx）')
    elif not all(all(f'class="{k}"' in d for k in ('bn', 'bc', 'bu')) for d in det): bad.append('板块 summary 未按 bn/bc/bu 结构')
    if kind == 'newprod':
        order = [html.find(x) for x in ('class="vi"', '<h1>', '执照提醒（统一说明）', 'class="np-card"', '怎么挑的', 'class="bd-grid"')]
        if -1 in order or order != sorted(order): bad.append('模块顺序与锁定样张不一致（LOGO→标题→执照提醒→货盘评分→怎么挑的→板块明细）')
        wrap = _block(html, html.find('<div class="wrap"')) if '<div class="wrap"' in html else ''
        if 'class="np-card"' not in wrap: bad.append('货盘评分不在版心 .wrap 内')
        if '店铺综合评分' in html: bad.append('新品页出现店铺综合评分')
    else:
        if not re.search(r'<header>\s*<div class="vi"', html): bad.append('看板 header 未以 LOGO 开头')
        card = re.search(r'<div class="card s12"><div class="lbl">新品推荐', html)
        if not card or 'class="bd-grid"' not in _block(html, card.start()): bad.append('看板新品推荐卡缺八大板块网格（bd-grid）')
        if not all(x in html for x in ('店铺综合评分', '货盘评分')): bad.append('看板缺双评分')
        # WA08·t438s2254：独立新区块须在「在售底数 · 活动」之后；旧区块版式仍对齐 20261105 样张
        pos_act = html.find('在售底数 · 活动')
        msv = re.search(r'<div class="[^"]*sv-conv[^"]*"', html)
        pos_sv = msv.start() if msv else -1
        if pos_act < 0: bad.append('看板缺「在售底数 · 活动」')
        elif pos_sv < 0: bad.append('看板缺锁定新区块 sv-conv（现有超值单品转化与替换）')
        elif pos_sv < pos_act: bad.append('sv-conv 新区块须位于「在售底数 · 活动」之后')
        if '现有超值单品转化与替换' not in html: bad.append('看板新区块缺标题「现有超值单品转化与替换」')
        if '有销日转化率' not in html or '建议替换款' not in html: bad.append('看板新区块缺锁定列名（有销日转化率／建议替换款）')
    return bad


def check_dir(stage):
    stage = Path(stage); res = {}
    for kind, pat in (('newprod', '新品推荐*.html'), ('dashboard', '*运营看板.html')):
        fs = sorted(stage.glob(pat))
        if not fs: res[pat] = ['文件缺失']
        for f in fs: res[f.name] = check(f.read_text(encoding='utf-8'), kind)
    return res


if __name__ == '__main__':
    import json, sys
    for d in sys.argv[1:]:
        print(d, json.dumps(check_dir(d), ensure_ascii=False, indent=1))
