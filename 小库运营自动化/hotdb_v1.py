#!/usr/bin/env python3
"""小新「热销品库_v1_可用版_20261109_小库共享版.xlsx」统一读取适配器（WA08·2026-11-09）。

契约（成本 / 超值活动区 / 常规补充推荐 / provenance / 门禁 共用同一适配器，不再按 mtime 猜文件、不读 sheet0）：
- 货盘：sheet「货盘（有采购价）」，第1/2行为说明，第3行为表头（header=2）；中间「模块 | N款」标题行、空行剔除；
  只保留 商品ID 非空 且 得库供货价 为正数 的行；同一商品ID 重复出现只计一次（表内存在模块示例重复行）。
- 列名映射：参考零售价 → 内部字段「建议零售价」（旧脚本口径）；品名 → 商品名称（保留原列）。
- 热度：本共享版已脱去「热度指数/热度档/排名」。**不编造热度数值**；排序兜底规则见 fallback_order()，
  输出中一律写明「共享版无热度数据，顺序≠热度排名」。
- 超值单品推荐区：sheet「超值单品推荐区」，同样 header=2，保留「推荐排序」；仅用于活动区（50/30/20）。
- 常规结构：锁定比例（Suwa t133u 2026-11-09）：彩妆护肤40 日用百货20 个护家清15 服饰穿搭10 3C数码5 礼品玩具5 时尚潮玩3 成人用品1 其他1。
- 文件为内部资料；按 Suwa 2026-11-09 决定，诊断包仍维持「货盘信息公开」（采购价/供货价/来源可进包），只脱内部打分法。
"""
from __future__ import annotations
import hashlib, re, datetime
from pathlib import Path
import pandas as pd

V1_DEFAULT = '/workspace/hot_db/db/热销品库_v1_可用版_20261109_小库共享版.xlsx'   # 旧默认保留（洣江已出包可复现）；新店须在 config.hot_db 显式指定
V1_20261110 = '/workspace/hot_db/db/热销品库_v1_可用版_20261110_小库共享版.xlsx'   # 小新 2026-11-10 新版（Suwa 已批准同步）
# 2026-11-10：显式「上一版」登记（不按 mtime 猜）；用于标出本版新增款（新增款价格为近似参考，须单独标注）
V1_20261110_V2 = '/workspace/hot_db/db/热销品库_v1_可用版_20261110_v2_小库共享版.xlsx'   # 小新 2026-11-10 v2（t147u/t148u 移出进口一二线585款；8157款有价、超值区59款）
PREDECESSOR = {Path(V1_20261110).name: V1_DEFAULT, Path(V1_20261110_V2).name: V1_20261110}
NEW_APPROX_NOTE = '本版新增款·价格为近似参考（小新20261110）'   # 20261110 版自身的新增款标注（洣江后首个新版）


def new_approx_note(path):
    """本版新增款标注（按版本标签生成，不写死）。"""
    return f'本版新增款·价格为近似参考（{version_label(path).replace("小新热销品库v1可用版", "小新")}）'


def carried_approx_note(prev_path):
    """上一版新增、本版沿用的款：价格仍为近似参考（不因换版丢标注）。"""
    return f'上一版新增款·价格为近似参考（{version_label(prev_path).replace("小新热销品库v1可用版", "小新")}新增，本版沿用）'
SHEET_MAIN = '货盘（有采购价）'
SHEET_SV = '超值单品推荐区'
SHEET_STRUCT = '货盘结构对照'
LOCKED_STRUCTURE = {'彩妆护肤': 0.40, '日用百货': 0.20, '个护家清': 0.15, '服饰穿搭': 0.10, '3C数码': 0.05,
                    '礼品玩具': 0.05, '时尚潮玩': 0.03, '成人用品': 0.01, '其他': 0.01}
SV_STRUCTURE = {'个护家清': 0.50, '彩妆护肤': 0.30, '日用百货': 0.20}   # 仅活动区
HEAT_NOTE = '共享版无热度数据（已脱敏），顺序≠热度排名；未编造热度值'


def num(v):
    try:
        if v is None: return None
        s = str(v).replace('¥', '').replace('￥', '').replace(',', '').strip()
        if s in ('', 'nan', 'None', '—', '-', '待查'): return None
        x = float(s)
        return x if x == x else None
    except Exception:
        return None


def is_v1(path) -> bool:
    try:
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True)
        ok = SHEET_MAIN in wb.sheetnames
        wb.close()
        return ok
    except Exception:
        return False


def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def version_label(path) -> str:
    """由文件名取版本标签（如「小新热销品库v1可用版20261110」），不再在各处写死 20261109。"""
    m = re.search(r'可用版_(20\d{6})(_v\d+)?', Path(str(path)).name)
    return '小新热销品库v1可用版' + ((m.group(1) + (m.group(2) or '')) if m else '')


import functools


@functools.lru_cache(maxsize=8)
def _prev_ids_cached(prev, sheet):
    p = pd.read_excel(prev, sheet_name=sheet, header=2, dtype=object)
    p.columns = [str(c).strip() for c in p.columns]
    return frozenset(p['商品ID'].astype(str).str.strip())


def _prev_ids(path, sheet):
    prev = PREDECESSOR.get(Path(str(path)).name)
    if not prev or not Path(prev).is_file():
        return None
    return _prev_ids_cached(str(prev), sheet)


@functools.lru_cache(maxsize=8)
def _own_new_ids(path):
    """该版相对其显式登记的上一版新增的商品ID（无上一版登记→空集）。"""
    prev = PREDECESSOR.get(Path(str(path)).name)
    if not prev or not Path(prev).is_file():
        return frozenset()
    cur = _prev_ids_cached(str(path), SHEET_MAIN)
    return frozenset(cur - _prev_ids_cached(str(prev), SHEET_MAIN))


def _read_block(path, sheet):
    d = pd.read_excel(path, sheet_name=sheet, header=2, dtype=object)
    d.columns = [str(c).strip() for c in d.columns]
    d = d.dropna(how='all')
    ids = d['商品ID'].astype(str).str.strip()
    title = ids.str.contains(r'\|\s*\d+\s*款') | ids.isin(['', 'nan', 'None'])
    d = d.loc[~title].copy()
    # 2026-11-10 版超值推荐区去掉了「推荐排序」列：按小新文件内顺序（模块内 1..n）生成，并写明口径，不编造热度
    if sheet == SHEET_SV and '推荐排序' not in d.columns:
        d['推荐排序'] = d.groupby(d['模块'].fillna('其他').astype(str)).cumcount() + 1
        d['推荐排序口径'] = '本版无推荐排序列，按小新文件内顺序'
    d['得库供货价_num'] = d['得库供货价'].map(num)
    d = d.loc[d['得库供货价_num'].map(lambda x: x is not None and x > 0)].copy()
    d = d.drop_duplicates(subset=['商品ID'], keep='first').reset_index(drop=True)
    d['建议零售价'] = d.get('参考零售价')           # 旧口径别名
    d['参考零售价_num'] = d['参考零售价'].map(num)
    d['商品名称'] = d['品名']
    d['模块'] = d['模块'].fillna('其他').astype(str).replace({'其他/待分类': '其他'})
    d['热度指数'] = None                              # 明确缺失，不编造
    d['_货盘标签'] = version_label(path)
    # 本版新增款（相对显式登记的上一版）：价格为近似参考，单独标注
    prev = _prev_ids(path, sheet if sheet == SHEET_MAIN else SHEET_MAIN)
    if prev is not None:
        _id = d['商品ID'].astype(str).str.strip()
        isnew = ~_id.isin(prev)
        _pp = PREDECESSOR.get(Path(str(path)).name)
        carried = _id.isin(_own_new_ids(_pp)) & ~isnew      # 上一版新增、本版沿用 → 价格仍近似参考
        _nn = NEW_APPROX_NOTE if Path(str(path)).name == Path(V1_20261110).name else new_approx_note(path)
        _cn = carried_approx_note(_pp)
        d['本版新增'] = isnew.map(lambda x: '是' if x else '')
        d['价格标注'] = [(_nn if a else (_cn if b else '')) for a, b in zip(isnew, carried)]
    else:
        d['本版新增'] = ''
        d['价格标注'] = ''
    return d


def load_catalog(path=V1_DEFAULT):
    return _read_block(path, SHEET_MAIN)


def load_supervalue(path=V1_DEFAULT):
    d = _read_block(path, SHEET_SV)
    # WA08 5.9 Suwa t323：超值推荐区仅作推荐源，进口一二线美妆（含小样/旅行装）在源头再过滤一遍，剔除明细留 attrs
    import brand_block_wa08 as _BB
    d, _rm = _BB.filter_df(d); d = d.reset_index(drop=True); d.attrs['brand_block_removed'] = _rm
    if '推荐排序' in d:
        d['推荐排序_num'] = d['推荐排序'].map(num)
        d = d.sort_values(['模块', '推荐排序_num'], kind='stable').reset_index(drop=True)
    return d


def bars(v):
    s = str(v if v is not None else '')
    if s.endswith('.0') and s[:-2].isdigit(): s = s[:-2]
    return [p for p in re.split(r'[,，;；/、\s]+', s) if re.fullmatch(r'\d{8,14}', p)]


def fallback_order(d: pd.DataFrame) -> pd.DataFrame:
    """无热度时的确定性排序（写明不是热度）：①有69码（可核验）②有迷你橙4320码（现供应链可下单）
    ③有参考零售价 ④商品ID 字典序（稳定）。"""
    d = d.copy()
    d['_k1'] = d['69条码'].map(lambda v: 0 if bars(v) else 1)
    d['_k2'] = d['迷你橙4320码'].map(lambda v: 0 if str(v or '').strip() not in ('', 'nan', 'None') else 1)
    d['_k3'] = d['参考零售价_num'].map(lambda v: 0 if v is not None else 1)
    d = d.sort_values(['_k1', '_k2', '_k3', '商品ID'], kind='stable').drop(columns=['_k1', '_k2', '_k3'])
    return d.reset_index(drop=True)


def quota(total: int, ratios=LOCKED_STRUCTURE) -> dict:
    """最大余数法分配，合计=total。"""
    raw = {k: total * v for k, v in ratios.items()}
    q = {k: int(x) for k, x in raw.items()}
    rest = total - sum(q.values())
    for k in sorted(raw, key=lambda k: raw[k] - q[k], reverse=True)[:rest]:
        q[k] += 1
    return q


def provenance(path=V1_DEFAULT) -> dict:
    d = load_catalog(path); sv = load_supervalue(path)
    m = re.search(r'(20\d{6})', Path(path).name)
    day = datetime.datetime.strptime(m.group(1), '%Y%m%d').date().isoformat() if m else None
    _pv = {'file': str(path), 'sha256': sha256(path), '取数日': day, '行数': int(len(d)), 'sheet': SHEET_MAIN, 'header_row': 3,
            '模块款数': {k: int(v) for k, v in d['模块'].value_counts().items()},
            '超值推荐区': int(len(sv)), '超值推荐区模块': {k: int(v) for k, v in sv['模块'].value_counts().items()},
            '热度': HEAT_NOTE, '使用范围': '内部资料；诊断包按Suwa 2026-11-09决定维持货盘信息公开，只脱内部打分法；原文件不进包',
            '版本标签': version_label(path), '上一版': PREDECESSOR.get(Path(str(path)).name),
            '本版新增款数': int((d['本版新增'] == '是').sum()), '本版新增款说明': (NEW_APPROX_NOTE if Path(str(path)).name == Path(V1_20261110).name else new_approx_note(path)) if (d['本版新增'] == '是').any() else None,
            '上一版新增沿用近似价款数': int(d['价格标注'].astype(str).str.startswith('上一版新增').sum())}
    _pv['超值区进口一二线品牌过滤剔除'] = len(sv.attrs.get('brand_block_removed') or []); return _pv


if __name__ == '__main__':
    import json, sys
    print(json.dumps(provenance(sys.argv[1] if len(sys.argv) > 1 else V1_DEFAULT), ensure_ascii=False, indent=1))
