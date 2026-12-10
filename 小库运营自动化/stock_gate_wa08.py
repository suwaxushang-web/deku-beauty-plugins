#!/usr/bin/env python3
"""WA08 5.19 出包门禁（Suwa 2026-11-10 02:00 亲自确认）：活动改价/报名只能落在本店在售且库存>0 的商品上。
- 第4表（超值与折扣）、第5表（平台活动报名）、第9表（滞销）及《活动改价待Suwa确认》清单：
  任何「待执行」改价/报名行，若在本店商品表（E8）找不到、售卖状态≠售卖中、或库存≤0 → 不通过、不出包。
- 第3表/新品推荐：本店未有的商品只能标「仅采购推荐，上架有货后再报」，不得给申报价、不得标本轮先报。
匹配顺序：店内码+规格 → 店内码 → 条码（多规格同条码须全部在售有货）。不读后台、不改任何数据。"""
from __future__ import annotations
import re
import pandas as pd

LABEL = '仅采购推荐，上架有货后再报'
NOT_PENDING = ('否', '不提报', '仅采购推荐', '已剔除')


def _c(v):
    v = '' if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()
    if v in ('nan', 'None'): return ''
    return re.sub(r'\.0$', '', v)


def _num(v):
    try: return float(re.match(r'-?[\d.]+', _c(v)).group())
    except Exception: return None


class Store:
    def __init__(self, e8: pd.DataFrame):
        e8 = e8.fillna('')
        self.cs, self.c, self.b = {}, {}, {}
        for _, r in e8.iterrows():
            c, b, s = _c(r.get('店内码/货号')), _c(r.get('条形码(upc/ean等)')), _c(r.get('规格名称'))
            rec = (_c(r.get('售卖状态')), _num(r.get('库存')))
            if c: self.cs.setdefault((c, s), []).append(rec); self.c.setdefault(c, []).append(rec)
            if b: self.b.setdefault(b, []).append(rec)

    def why_not(self, code, bar, spec):
        code, bar, spec = _c(code), _c(bar), _c(spec)
        rs = self.cs.get((code, spec)) or self.c.get(code) or self.b.get(bar) if (code or bar) else None
        if not rs: return '本店商品表无此商品（店里没有）'
        bad = [f'{s or "—"}/库存{"—" if k is None else f"{k:g}"}' for s, k in rs if s != '售卖中' or k is None or k <= 0]
        return ('未在售或库存≤0：' + '、'.join(bad)) if bad else ''


def _pending(v):
    v = _c(v)
    return bool(v) and not v.startswith(NOT_PENDING)


def _col(d, *names):
    for n in names:
        if n in d: return n
    return None


def check_rows(d: pd.DataFrame, st: Store, tag: str, pending_col='可执行', always=False):
    bad = []
    if d is None or not len(d): return bad
    cc, bc, sc = _col(d, '店内码', '店内码/货号'), _col(d, '条形码', '条码', '条形码(upc/ean等)'), _col(d, '规格名称', '规格')
    for i, r in d.iterrows():
        if not always and not _pending(r.get(pending_col)): continue
        w = st.why_not(r.get(cc) if cc else '', r.get(bc) if bc else '', r.get(sc) if sc else '')
        if w: bad.append(f'{tag}第{i+2}行「{_c(r.get(_col(d, "商品名称", "商品名")))[:20]}」{w}')
    return bad


def check_newprod(d3: pd.DataFrame, tag='第3表'):
    bad = []
    if d3 is None or not len(d3) or '分区' not in d3: return bad
    for i, r in d3.loc[d3['分区'].astype(str).str.startswith('新品推荐')].iterrows():
        first = _c(r.get('本轮先报超值')); price = _c(r.get('建议超值申报价')); act = _c(r.get('待执行动作'))
        if first.startswith('是') or (price and LABEL not in price) or (('报' in act) and LABEL not in act):
            bad.append(f'{tag}第{i+2}行「{_c(r.get("商品名称"))[:20]}」本店未有，只能标「{LABEL}」，不得先报/给申报价')
    return bad


def check_nine(tables: dict, e8: pd.DataFrame):
    """tables: {sheet_name: DataFrame}（九板块单包）。返回问题清单。"""
    st = Store(e8); bad = []
    for sn, d in tables.items():
        if sn.startswith('4_'): bad += check_rows(d, st, '第4表')
        elif sn.startswith('5_'): bad += check_rows(d, st, '第5表')
        elif sn.startswith('9_'): bad += check_rows(d, st, '第9表')
        elif sn.startswith('3_'): bad += check_newprod(d)
    return bad


def check_confirm(xlsx: str, e8: pd.DataFrame):
    """《活动改价待Suwa确认》清单：A/B/C/E 每行都是待执行，必须在售有货；D 只能是仅采购推荐、不提报。"""
    st = Store(e8); bad = []; x = pd.ExcelFile(xlsx)
    for sn in x.sheet_names:
        if sn[:2] in ('A_', 'B_', 'C_', 'E_') and '候选' not in sn:
            bad += check_rows(pd.read_excel(x, sn, dtype=str), st, sn, always=True)
        if sn.startswith('D_'):
            d = pd.read_excel(x, sn, dtype=str).fillna('')
            for i, r in d.iterrows():
                if _c(r.get('建议活动价')) or _c(r.get('活动ID/子活动ID')) not in ('不提报', '') or LABEL not in _c(r.get('备注')):
                    bad.append(f'{sn}第{i+2}行本店未有，只能「{LABEL}」')
    return bad


if __name__ == '__main__':
    import sys, json
    sys.path.insert(0, '/workspace/diag_sop/scripts')
    from activity_wa08 import load_e8
    e8, _ = load_e8(sys.argv[2])
    p = sys.argv[1]
    if '九板块' in p:
        x = pd.ExcelFile(p); r = check_nine({s: pd.read_excel(x, s, dtype=str) for s in x.sheet_names}, e8)
    else:
        r = check_confirm(p, e8)
    print(json.dumps({'ok': not r, 'n_bad': len(r), 'bad': r[:30]}, ensure_ascii=False, indent=1))
    sys.exit(0 if not r else 1)
