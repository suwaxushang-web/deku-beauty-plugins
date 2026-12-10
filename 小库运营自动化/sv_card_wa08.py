#!/usr/bin/env python3
"""WA08·2026-11-09 正式包：看板加「超值单品活动区」卡（只读第4表已算结果，不另算、不改模板版式）。"""
from __future__ import annotations
import glob, html, json
from pathlib import Path
import pandas as pd


def apply(out, cfg, nine_result=None):
    pk = cfg.get('sv_activity_pick')
    if not pk: return {'applied': False}
    out = Path(out); it = out / 'stage' / 'internal'
    xs = sorted(glob.glob(str(it / '**' / '*九板块*.xlsx'), recursive=True))
    if not xs: return {'applied': False, 'reason': 'no xlsx'}
    d = pd.read_excel(xs[0], sheet_name='4_超值与折扣待执行', dtype=str)
    sv = d.loc[d['区块'] == '超值单品']
    st = ((nine_result or {}).get('sheet4_rules') or {}).get('sv_pick') or {}
    rows = ''.join(f'<tr><td>{i+1}</td><td>{html.escape(str(r["板块"]))}</td><td>{html.escape(str(r["商品名称"]))}</td><td>¥{html.escape(str(r["原价"]))}</td>'
                   f'<td>{html.escape(str(r["超值单品（申报价）"]))}</td><td>{html.escape(str(r["折扣"]))}</td><td>{html.escape(str(r["每单限购"]))}</td></tr>'
                   for i, (_, r) in enumerate(sv.iterrows()))
    q = pk.get('quota') or {}
    cnt = sv['板块'].value_counts().to_dict()
    head = '、'.join(f'{k} {cnt.get(k,0)}/{v}' for k, v in q.items())
    card = (f'<div class="card s12"><div class="lbl">超值单品活动区 · 本轮推荐 {len(sv)} 款（{html.escape(head)}）</div>'
            '<p>从小新可用版货盘「超值单品推荐区」60款中挑选：采购价≤20元，小容量/旅行装优先，同品牌最多2个规格，允许负毛利引流；'
            '本店已在售同条码/同品牌同规格已去掉；服饰、成人用品、其他不进。以上商品本店未在售，先上架再报名。申报价与折扣均为建议，待Suwa定；只改活动价不改标价。</p>'
            '<div style="overflow:auto"><table><tr><th>#</th><th>品类</th><th>商品</th><th>参考零售价</th><th>建议申报价</th><th>折扣</th><th>限购</th></tr>' + rows + '</table></div>'
            '<p class="note">逐款采购价、负毛利提示、数据来源见九板块第4表；上架清单见第3表。只建议，未报名、未改线上。</p></div>')
    done = {}
    for p in it.glob('*运营看板.html'):
        s = p.read_text(encoding='utf-8')
        k = s.find('<div class="card s12"><div class="lbl">新品推荐 · ')
        if k < 0: k = s.rfind('</body>')
        if k < 0: continue
        p.write_text(s[:k] + card + s[k:], encoding='utf-8'); done[p.name] = len(sv)
    (out / '_internal_evidence').mkdir(exist_ok=True)
    (out / '_internal_evidence' / 'sv_activity_pick.json').write_text(json.dumps({'cards': done, 'pick_stats': st}, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    return {'applied': True, 'files': done}
