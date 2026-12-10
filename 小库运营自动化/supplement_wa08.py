#!/usr/bin/env python3
"""常规补充推荐（新货盘·锁定结构比例）WA08·2026-11-09。
- 源：hotdb_v1.load_catalog（只含有采购价商品）；
- 配额：hotdb_v1.LOCKED_STRUCTURE（40/20/15/10/5/5/3/1/1），总数 cfg['supplement_total']（默认100），最大余数法；
- 去重（推荐前按门店已售品牌+规格去重）：本店E8（含已下架）①条码命中 ②规范化品牌+规格相同 且 品名相似度≥0.6
  ③规范化品牌+品名相同 → 剔除；
- 排序：共享版无热度 → hotdb_v1.fallback_order（写明顺序≠热度）；同品牌每板块≤2款；
- 某板块候选不足：如实写缺口，不跨板块补位、不造数据。超值 50/30/20 只用于活动区，不在此使用。"""
from __future__ import annotations
import re, difflib
import pandas as pd
import hotdb_v1 as H


import brand_block_wa08 as _BB


def _n(s):
    s = str(s or '')
    s = re.sub(r'[【\[][^】\]]*[】\]]|[（(][^）)]*[）)]', '', s)
    return re.sub(r'[\s/·•,，。.\-_]+', '', s).lower()


def _brand(s):
    s = str(s or '')
    parts = re.split(r'[（()）]', s)
    return _n(parts[0]) if parts else _n(s)


def build(store_e8: pd.DataFrame, catalog: pd.DataFrame, total: int = 100, exclude_bars=None, exclude_modules=None, exclude_names=None):
    """exclude_bars：已进超值活动区的条码（不重复推）；exclude_modules：{板块: 原因}，本轮不推、名额如实留缺口，不跨板块补位。"""
    exclude_bars = set(exclude_bars or ()); exclude_modules = dict(exclude_modules or {}); exclude_names = [x for x in (exclude_names or []) if x]
    bars = set()
    for v in store_e8.get('条形码(upc/ean等)', pd.Series(dtype=str)):
        bars.update(H.bars(v))
    names = [(_n(x), _n(y)) for x, y in zip(store_e8.get('商品名称', []), store_e8.get('规格名称', []))]
    store_text = [n for n, _ in names]
    store_specs = {}
    for n, sp in names:
        store_specs.setdefault(sp, []).append(n)
    q = H.quota(total)
    cat = H.fallback_order(catalog)
    out = []; gaps = {}; dropped = {'进口一二线美妆品牌（t323）': 0, '条码已在店': 0, '品牌+规格已在店': 0, '品牌+品名已在店': 0, '同品牌超2款': 0, '已进超值活动区': 0}
    excluded = {}
    for mod, need in q.items():
        if mod in exclude_modules:
            gaps[mod] = need; excluded[mod] = exclude_modules[mod]; continue
        sub = cat.loc[cat['模块'].eq(mod)]
        picked = []; brand_n = {}
        for _, r in sub.iterrows():
            if len(picked) >= need: break
            if _BB.row_hit(r):  # WA08 5.9 Suwa t323：进口一二线美妆不推（含小样/旅行装），货盘已移也再过滤一遍
                dropped['进口一二线美妆品牌（t323）'] += 1; continue
            if any(b in bars for b in H.bars(r.get('69条码')) + H.bars(r.get('备用条码'))):
                dropped['条码已在店'] += 1; continue
            if any(b in exclude_bars for b in H.bars(r.get('69条码'))):
                dropped['已进超值活动区'] += 1; continue
            if exclude_names and any(difflib.SequenceMatcher(None, _n(r.get('品名')), x).ratio() >= 0.6 for x in exclude_names):
                dropped['与新品可用重复'] = dropped.get('与新品可用重复', 0) + 1; continue
            bn = _brand(r.get('品牌')); nm = _n(r.get('品名')); sp = _n(r.get('规格'))
            if bn and any(bn in t and nm[:8] in t for t in store_text if nm):
                dropped['品牌+品名已在店'] += 1; continue
            if bn and sp and any(bn in t and difflib.SequenceMatcher(None, nm, t).ratio() >= 0.6 for t in store_specs.get(sp, [])):
                dropped['品牌+规格已在店'] += 1; continue
            if brand_n.get(bn, 0) >= 2:
                dropped['同品牌超2款'] += 1; continue
            brand_n[bn] = brand_n.get(bn, 0) + 1
            picked.append(r)
        for r in picked:
            out.append({'分区': '常规补充推荐（新货盘·锁定结构）', '板块': mod, '商品名称': r.get('品名'), '规格名称': r.get('规格'),
                        '品牌': r.get('品牌'), '条形码': r.get('69条码'), '参考供货价': r.get('得库供货价_num'),
                        '供货价来源': r.get('供货价来源'), '参考零售价': r.get('参考零售价_num'), '零售价来源': r.get('零售价来源'),
                        '迷你橙4320码': r.get('迷你橙4320码'), '采购渠道': r.get('采购渠道'),
                        '数据来源': (r.get('_货盘标签') or '小新热销品库v1可用版20261109') + '（有采购价）；' + H.HEAT_NOTE + (('；' + r.get('价格标注')) if r.get('价格标注') else ''),
                        '原因': f'本店未上架同条码/同品牌同规格；按锁定货盘结构{mod}配额{need}款补充',
                        '待执行动作': '上架前核品牌规格、资质与实物供货；有价不代表已核正品或可立即下单'})
        if len(picked) < need:
            gaps[mod] = need - len(picked)
    stats = {'total_target': total, 'quota': q, 'picked': {m: sum(1 for x in out if x['板块'] == m) for m in q},
             'gaps': gaps, 'dropped': dropped, 'excluded_modules': excluded, 'picked_total': len(out), 'heat': H.HEAT_NOTE, 'catalog_rows': int(len(catalog))}
    return pd.DataFrame(out), stats
