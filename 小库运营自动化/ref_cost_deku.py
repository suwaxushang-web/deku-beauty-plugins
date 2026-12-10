# -*- coding: utf-8 -*-
"""WA07 5.15：加盟店无本店采购价时，套用得库国贸店货盘采购价作参考成本。
匹配：①真条码 ②品牌＋商品名＋规格。
活动定价不考虑毛利率（参考成本只展示）；新品推荐才算毛利率（暂不设门槛，仅显示（Suwa 11-07 定））。
"""
from __future__ import annotations
import os, re
import pandas as pd
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DEKU = os.path.join(HERE, 'data', 'deku_guomao_门店商品_26241217.xlsx')
# fallback：小新附件路径（5.9 同源）
_FALLBACK = '/cursor/stores/store-c8755e52-e959-488e-8acc-16f2f15ec5f0/grok-bot/agents/4c52ad7f-64e8-4b71-9853-5cdd1851b40f/attachments/01M6GWY2KHE52GE70N59V7HY36.xlsx'
_KBFALL = '/cursor/stores/store-769d212c-e669-44c1-8aa8-1b32be09a23d/knowledge/得库货盘标准库/得库_深圳国贸店_门店商品_26241217.xlsx'

COST_LABEL = '参考成本（得库货盘）'
UNMATCHED = '待核成本'


def deku_path(override=None):
    for p in (override, DEFAULT_DEKU, _KBFALL, _FALLBACK):
        if p and os.path.isfile(p):
            return p
    raise FileNotFoundError('找不到得库国贸店门店商品表（5.15 标准库）')


def _num(s):
    return pd.to_numeric(
        pd.Series(s).astype(str).str.replace(',', '', regex=False).str.replace('¥', '', regex=False).str.strip(),
        errors='coerce')


def _realbars(bc, sku=None):
    out = []
    for p in re.split(r'[,，;；/\s]+', str(bc or '')):
        if re.fullmatch(r'\d{8,14}', p) and p != sku:
            out.append(p)
    return out


def _norm_name(s):
    s = str(s or '')
    s = re.sub(r'[【\[][^】\]]*[】\]]', '', s)
    s = re.sub(r'[（(][^）)]*[）)]', '', s)
    s = re.sub(r'\s+', '', s)
    return s.lower().strip()


def _key_bns(brand, name, spec):
    return (_norm_name(brand), _norm_name(name), _norm_name(spec))


def load_deku(path=None):
    path = deku_path(path)
    G = pd.read_excel(path, '门店商品', dtype=str)
    G['商品名称'] = G['商品名称'].fillna('').str.strip()
    G['规格名称'] = G['规格名称'].fillna('').astype(str)
    G['品牌名称'] = G['品牌名称'].fillna('').astype(str)
    G['SKUID'] = G['SKUID'].fillna('').astype(str)
    G['商品条码'] = G['商品条码'].fillna('').astype(str)
    G['采购价n'] = _num(G['采购价'])
    G['SKU顶替条码'] = G['商品条码'] == G['SKUID']
    G['真条码'] = G.apply(lambda r: [] if r['SKU顶替条码'] else _realbars(r['商品条码'], r['SKUID']), axis=1)
    # only rows with valid cost
    G = G[G['采购价n'].notna() & (G['采购价n'] >= 0)].copy()
    return G, path


def build_indexes(G):
    by_bar = {}
    for _, r in G.iterrows():
        cost = float(r['采购价n'])
        for b in r['真条码']:
            if b not in by_bar:
                by_bar[b] = cost
    by_bns = {}
    for _, r in G.iterrows():
        k = _key_bns(r['品牌名称'], r['商品名称'], r['规格名称'])
        if k[1]:  # need name
            by_bns.setdefault(k, float(r['采购价n']))
    return by_bar, by_bns


def match_one(barcodes, brand, name, spec, by_bar, by_bns):
    bars = barcodes if isinstance(barcodes, (list, tuple, set)) else _realbars(barcodes)
    for b in bars:
        if b in by_bar:
            return by_bar[b], '条码'
    k = _key_bns(brand, name, spec)
    if k in by_bns:
        return by_bns[k], '品牌+品名+规格'
    # try name+spec without brand
    k2 = ('', k[1], k[2])
    for kk, vv in by_bns.items():
        if kk[1] == k[1] and kk[2] == k[2] and k[1]:
            return vv, '品名+规格'
    return None, ''


def attach_ref_cost(df, *, name_col='商品名称', spec_col='规格名称', brand_col=None,
                    bar_col=None, bars_col=None, deku=None):
    """Add columns: 参考成本, 成本标签, 匹配方式. Returns (df, stats)."""
    G, path = load_deku(deku)
    by_bar, by_bns = build_indexes(G)
    costs, ways = [], []
    for _, r in df.iterrows():
        bars = r[bars_col] if bars_col and bars_col in df.columns else (r[bar_col] if bar_col and bar_col in df.columns else '')
        brand = r[brand_col] if brand_col and brand_col in df.columns else ''
        # try extract brand from name if empty
        c, w = match_one(bars, brand, r.get(name_col, ''), r.get(spec_col, ''), by_bar, by_bns)
        costs.append(c)
        ways.append(w)
    out = df.copy()
    out['参考成本'] = costs
    out['匹配方式'] = ways
    out['成本标签'] = [COST_LABEL if c is not None else UNMATCHED for c in costs]
    n = len(out)
    n_ok = sum(c is not None for c in costs)
    stats = {
        'deku_path': path,
        'deku_rows_with_cost': int(len(G)),
        'n': n,
        'matched': n_ok,
        'unmatched': n - n_ok,
        'match_rate': round(n_ok / n, 4) if n else 0.0,
        'by_bar': sum(w == '条码' for w in ways),
        'by_bns': sum(w in ('品牌+品名+规格', '品名+规格') for w in ways),
    }
    return out, stats


def suggest_chaozhi(cost, list_price=None):
    """超值建议活动价。有参考成本→0.01+可执行=是；参考成本只展示，不限价。无匹配→待核."""
    if cost is None or (isinstance(cost, float) and np.isnan(cost)):
        return UNMATCHED, '否（无参考成本）', '未匹配得库货盘'
    cost = float(cost)
    return 0.01, '是', f'超值报0.01；{COST_LABEL}¥{cost:g}（活动不考虑毛利，只展示）'


def suggest_zhixiao(cost, list_price):
    """滞销建议：标价5折；有参考成本→可执行=是；参考成本只展示，破成本不拦截。"""
    if cost is None or (isinstance(cost, float) and np.isnan(cost)):
        return UNMATCHED, '否（无参考成本）', '未匹配得库货盘'
    try:
        lp = float(list_price)
    except Exception:
        lp = None
    cost = float(cost)
    sug = round(lp * 0.5, 2) if lp and lp > 0 else round(cost, 2)
    note = f'{COST_LABEL}¥{cost:g}（活动不考虑毛利，只展示）'
    if lp and sug < cost:
        note += f'；建议¥{sug:g}低于参考成本（不拦截）'
    return sug, '是', note


def newprod_margin(cost, sell_price):
    """新品推荐毛利率 = (预计售价-参考成本)/预计售价。暂不设门槛，仅显示（Suwa 11-07 定），调用方只展示/排序/标旗，不剔款。"""
    try:
        c = float(cost); sp = float(sell_price)
    except Exception:
        return None
    if sp <= 0 or c != c:  # NaN
        return None
    return (sp - c) / sp
