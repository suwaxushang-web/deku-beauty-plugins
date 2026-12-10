#!/usr/bin/env python3
"""WA08·2026-11-09（Suwa＋小新确认口径）超值单品活动区精选：从新货盘「超值单品推荐区」60款（22/21/17）为门店挑 N 款。
cfg['sv_activity_pick'] = {"total":20,"quota":{"个护家清":10,"彩妆护肤":6,"日用百货":4},"cost_max":20,"brand_max":2,
                           "exclude_modules":["服饰穿搭","成人用品","其他"]}
规则：
- 只从推荐区挑；服饰/成人/其他（待分类）不进；采购价＞cost_max 不进；
- 门店已在售（E8 售卖中）同条码、或同品牌同规格 → 去掉（不重复推）；
- 排序：小容量/旅行装优先 → 推荐区「推荐排序」（小新给的顺序；共享版已去掉热度/排名/品牌榜原始数据，用推荐排序代替“热度高、品牌榜优先”）；
- 同一品牌每店最多 brand_max 个规格（按规范品牌计，含本店已在售超值）；
- 某品类不够：如实写缺口，不跨品类补位。
不设价格段分档。只挑选，不定价（定价见 pricing_wa08，标“建议，待Suwa定”）。"""
from __future__ import annotations
import re, difflib
import pandas as pd
import hotdb_v1 as H
from supplement_wa08 import _n, _brand
import brand_block_wa08 as _BB

SMALL_RE = re.compile(r'旅行|小样|中样|便携|迷你|次抛|试用|独立包装|随身')


def _cap(text):
    """容量（ml/g），取最小一个；解析不到返回 None。"""
    vals = []
    for m in re.finditer(r'(\d+(?:\.\d+)?)\s*(ml|毫升|g|克)(?![a-z])', str(text), re.I):
        vals.append(float(m.group(1)))
    return min(vals) if vals else None


def is_small(r):
    t = str(r.get('品名', ''))   # 只看品名：规格列常是包装毛重（如卫生巾“30克/包”），不当容量
    if SMALL_RE.search(t): return True, '旅行装/小样/便携'
    c = _cap(t)
    if c is not None and c <= 50: return True, f'小容量（{c:g}ml/g）'
    return False, ''


def _store_on_sale(e8):
    d = e8.copy()
    if '售卖状态' in d: d = d.loc[d['售卖状态'].astype(str).eq('售卖中')]
    bars = set()
    for v in d.get('条形码(upc/ean等)', pd.Series(dtype=str)): bars.update(H.bars(v))
    texts = [(_n(a), _n(b)) for a, b in zip(d.get('商品名称', []), d.get('规格名称', []))]
    return bars, texts


LABEL_519 = '仅采购推荐，上架有货后再报'


def first_report_unlisted(cfg) -> bool:
    """WA08 5.19（Suwa 2026-11-10 02:00）：本店没有的商品不得报名/设活动。默认关闭「超值活动区先报店里还没有的商品」；
    仅当 config.sv_activity_pick.unlisted_first_report 显式为 true 时才开（现行纪律下不应再开）。"""
    conf = (cfg or {}).get('sv_activity_pick') or {}
    return bool(conf) and conf.get('unlisted_first_report') is True


def pick(svd: pd.DataFrame, e8: pd.DataFrame, conf: dict):
    q = dict(conf.get('quota') or {'个护家清': 10, '彩妆护肤': 6, '日用百货': 4})
    cost_max = float(conf.get('cost_max', 20)); bmax = int(conf.get('brand_max', 2))
    excl = set(conf.get('exclude_modules') or ['服饰穿搭', '成人用品', '其他'])
    bars, texts = _store_on_sale(e8)
    d = svd.copy()
    d['_rank'] = pd.to_numeric(d.get('推荐排序'), errors='coerce')
    sm = d.apply(is_small, axis=1)
    d['_small'] = [x[0] for x in sm]; d['_small_why'] = [x[1] for x in sm]
    d = d.sort_values(['_small', '_rank'], ascending=[False, True], kind='stable')
    dropped = {'进口一二线美妆品牌（t323）': 0, '服饰/成人/其他不进': 0, '采购价超过上限': 0, '本店已在售同条码': 0, '本店已在售同品牌同规格': 0, '同品牌超上限': 0, '品类名额已满': 0}
    dropped_rows = []
    picked = []; brand_n = {}; mod_n = {}
    for _, r in d.iterrows():
        mod = str(r.get('模块')); bn = _brand(r.get('规范品牌') or r.get('品牌')); nm = _n(r.get('品名')); sp = _n(r.get('规格'))
        why = None
        if _BB.row_hit(r): why = '进口一二线美妆品牌（t323）'  # WA08 5.9 Suwa t323
        elif mod in excl or mod not in q: why = '服饰/成人/其他不进'
        elif r.get('得库供货价_num') is None or pd.isna(r.get('得库供货价_num')) or float(r['得库供货价_num']) > cost_max: why = '采购价超过上限'
        elif any(b in bars for b in H.bars(r.get('69条码')) + H.bars(r.get('备用条码'))): why = '本店已在售同条码'
        elif bn and any(bn in t and ((sp and sp in (s or '') or sp in t) or difflib.SequenceMatcher(None, nm, t).ratio() >= 0.6) for t, s in texts): why = '本店已在售同品牌同规格'
        elif brand_n.get(bn, 0) >= bmax: why = '同品牌超上限'
        elif mod_n.get(mod, 0) >= q[mod]: why = '品类名额已满'
        if why:
            dropped[why] += 1; dropped_rows.append({'推荐排序': r.get('推荐排序'), '模块': mod, '品名': r.get('品名'), '去掉原因': why}); continue
        brand_n[bn] = brand_n.get(bn, 0) + 1; mod_n[mod] = mod_n.get(mod, 0) + 1
        picked.append(r)
    out = pd.DataFrame(picked)
    gaps = {m: n - mod_n.get(m, 0) for m, n in q.items() if mod_n.get(m, 0) < n}
    stats = {'source_rows': int(len(svd)), 'source_module': svd['模块'].value_counts().to_dict(), 'quota': q, 'picked': {m: mod_n.get(m, 0) for m in q},
             'total': int(len(out)), 'gaps': gaps, 'dropped': dropped, 'dropped_rows': dropped_rows,
             'order_note': '小容量/旅行装优先，其次按推荐区「推荐排序」；共享版无热度/品牌榜原始数据，未编造热度'}
    return out, stats


def picked_barcodes(svd, e8, conf):
    out, _ = pick(svd, e8, conf)
    s = set()
    for _, r in out.iterrows(): s.update(H.bars(r.get('69条码')))
    return s
