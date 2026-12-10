#!/usr/bin/env python3
"""WA08·2026-11-09（Suwa t284u 决定F）：新品货盘本轮未提供时，包内新品区如实披露，不让旧候选冒充本轮新品推荐。
只改内容，不改看板/新品页模板版式（模板恢复仍待 Suwa 确认格式，见交付说明H）。"""
from __future__ import annotations
import re, json, html
from pathlib import Path

STATUS = '本轮未提供新品货盘'
NOTE = '本轮未提供新品货盘：小新2026-11-09可用版货盘不含新品推荐；旧候选不作为本轮新品推荐，新品货盘到后另出。'


def _replace_card(s: str, label_pat: str, new_html: str) -> tuple[str, int]:
    m = re.search(r'<div class="card[^"]*">\s*<div class="lbl">\s*' + label_pat, s)
    if not m: return s, 0
    i = m.start(); depth = 0; j = i
    for t in re.finditer(r'<div\b|</div>', s[i:]):
        depth += 1 if t.group().startswith('<div') else -1
        if depth == 0:
            j = i + t.end(); break
    return s[:i] + new_html + s[j:], 1


def apply(out, cfg, supplement_stats=None):
    if (cfg.get('newprod') or {}).get('round_status') != STATUS:
        return {'applied': False}
    out = Path(out); it = out / 'stage' / 'internal'; done = {}
    sup = ''
    if supplement_stats:
        q = supplement_stats.get('quota', {}); pk = supplement_stats.get('picked', {})
        sup = '<p>常规补充推荐（新货盘·锁定结构）：' + '、'.join(f'{html.escape(k)} {pk.get(k,0)}/{v}' for k, v in q.items()) + \
              '；具体商品见九表第3表「货盘建议补充商品」分区。共享版无热度数据，顺序≠热度排名。' + \
              ''.join(f'{html.escape(k)}本轮不推：{html.escape(str(v))}。' for k, v in (supplement_stats.get('excluded_modules') or {}).items()) + '</p>'
    card = (f'<div class="card s12"><div class="lbl">新品推荐 · {STATUS}</div><p class="warn"><b>{html.escape(NOTE)}</b></p>{sup}'
            '<p>只建议，未改线上。</p></div>')
    for p in it.glob('*运营看板.html'):
        s = p.read_text(encoding='utf-8')
        s2, n = _replace_card(s, r'新品推荐', card)
        if n: p.write_text(s2, encoding='utf-8')
        done[p.name] = n
    subs = [(r'新品推荐\s*\d+\s*款（[^）]*）', '新品推荐：' + STATUS + '（旧候选不作为本轮新品推荐）'),
            (r'八板块候选数量按实列示；执照提醒\s*\d+\s*款', '新品货盘到后另出；常规补充推荐见第3表「货盘建议补充商品」'),
            ('优先按新品推荐补当季和平价热销款', '优先按货盘建议补充商品补当季和平价热销款'),
            ('候选已核对本店全量商品；上架前仍需复核规格、资质和供货。', STATUS + '：本项得分沿用旧候选库与本店去重结果，仅供参考，新品货盘到后重算。'),
            ('逐款问题见库存与新品明细', '逐款问题见库存与补充商品明细')]
    for p in list(it.glob('*.html')) + list(it.glob('*.md')):
        if p.name.startswith('新品推荐'): continue
        s = p.read_text(encoding='utf-8'); s2 = s
        for a, b in subs: s2 = re.sub(a, b, s2)
        if s2 != s: p.write_text(s2, encoding='utf-8'); done[p.name + '#text'] = 'old_newprod_wording_replaced'
    for p in it.glob('新品推荐*.html'):
        s = p.read_text(encoding='utf-8')
        head = s[:s.index('<body')] if '<body' in s else '<html><head><meta charset="utf-8"></head>'
        body = (f'<body><div class="wrap" style="max-width:1100px;margin:24px auto;font-family:sans-serif">'
                f'<h1>新品推荐（{html.escape(cfg.get("store_short",""))}）</h1>'
                f'<div style="background:#fff4e5;border:2px solid #b36b00;padding:16px;font-size:18px"><b>{STATUS}</b><br/>{html.escape(NOTE)}</div>'
                f'{sup}<p>只建议，未改线上。</p></div></body></html>')
        p.write_text(head + body, encoding='utf-8')
        done[p.name] = 'replaced_with_disclosure'
    (out / '_internal_evidence').mkdir(exist_ok=True)
    (out / '_internal_evidence' / 'newprod_round_status.json').write_text(json.dumps({'status': STATUS, 'note': NOTE, 'files': done}, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'applied': True, 'files': done}
