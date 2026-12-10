#!/usr/bin/env python3
"""WA07·5.14 核心数据必须拿全：下载后核对，不齐/不对则硬停，不出包。
用法:
  python3 validate_core_exports.py --exports /path/to/exports [--mt-id 32454665] [--store 肥东店]
  退出码 0=通过；2=核心表缺或校验失败（硬门禁）。
也可: from validate_core_exports import validate; ok, issues, detail = validate(ex_dir, mt_id=..., store=...)
"""
from __future__ import annotations
import argparse, glob, hashlib, os, re, sys
from datetime import datetime, timedelta

try:
    import pandas as pd
except ImportError:
    pd = None

# 核心槽位：E3/E4/E5 作为流量组，至少要有 E4 分天 + E5 渠道（流水线实际依赖）
CORE_SLOTS = [
    ('E1', '门店财务明细', [
        '门店财务明细*.csv', 'E1_财务*.csv', 'E1_*财务*.csv', '*财务明细*.csv',
    ]),
    ('E2', '订单商品数据', [
        '商品数据_*.csv', 'E2_订单商品数据*.csv', '*订单商品数据*.csv', 'E2_*.csv',
    ]),
    ('E4', '流量明细(新·分天)', [
        '流量明细数据_分天_*.csv', 'E4_*.csv', '*流量明细*分天*.csv', '*流量明细新*.csv',
    ]),
    ('E5', '流量渠道明细(新·分天)', [
        '流量渠道明细数据_分天_*.csv', 'E5_*.csv', '*流量渠道*.csv',
    ]),
    ('E6', '商品热销', [
        '*商品热销*.csv', 'E6_*.csv',
    ]),
    ('E7', '评价分析明细', [
        '*评价分析明细*.csv', 'E7_*.csv',
    ]),
    ('E8', '商品全量表', [
        'products_all.xlsx', 'E8_*.xlsx', '*商品列表*.xlsx', '*全部商品*.xlsx',
    ]),
]

E2_REQUIRED_COLS = ('订单编号', '下单时间')
# E2 候选里排除明显不是订单表的命名
E2_EXCLUDE_SUBSTR = ('热销', '分类', '误下', '销售明细')


def _enc_read_csv(path, nrows=None):
    last = None
    for enc in ('utf-8-sig', 'gb18030', 'gbk'):
        try:
            kw = dict(dtype=str, encoding=enc, keep_default_na=False)
            if nrows is not None:
                kw['nrows'] = nrows
            d = pd.read_csv(path, **kw)
            d.columns = [str(c).strip() for c in d.columns]
            return d, enc
        except Exception as e:
            last = e
            continue
    raise RuntimeError(f'无法读取 {os.path.basename(path)}: {last}')


def _file_sha256(path, chunk=1024 * 1024):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _pick(ex_dir, patterns, slot=None):
    """按模式找文件；E2 额外排除热销/分类/误下命名，并优先含订单编号表头的。"""
    hits = []
    for pat in patterns:
        for p in glob.glob(os.path.join(ex_dir, pat)):
            bn = os.path.basename(p)
            if bn.startswith('~') or bn.endswith('.md'):
                continue
            if slot == 'E2' and any(x in bn for x in E2_EXCLUDE_SUBSTR):
                continue
            if slot == 'E6' and '误下' in bn:
                continue
            hits.append(p)
    # 去重保序
    seen, uniq = set(), []
    for p in hits:
        rp = os.path.realpath(p)
        if rp in seen:
            continue
        seen.add(rp)
        uniq.append(p)
    if not uniq:
        return None
    if slot == 'E2' and pd is not None:
        # 优先真正带订单编号的
        scored = []
        for p in uniq:
            try:
                d, _ = _enc_read_csv(p, nrows=2)
                ok = all(c in d.columns for c in E2_REQUIRED_COLS)
                scored.append((0 if ok else 1, -os.path.getsize(p), p))
            except Exception:
                scored.append((2, -os.path.getsize(p), p))
        scored.sort()
        return scored[0][2]
    if slot == 'E8':
        return max(uniq, key=os.path.getsize)
    return uniq[0]


def _parse_ymd(s):
    s = str(s).strip()
    if not s or s in ('--', 'null', 'None', 'nan'):
        return None
    s = s.replace('/', '').replace('-', '').replace('.', '')[:8]
    if not re.fullmatch(r'\d{8}', s):
        return None
    try:
        return datetime.strptime(s, '%Y%m%d')
    except ValueError:
        return None


def _date_range_ok(dates, label):
    """起止日期合理：至少 3 天、跨度 ≤ 60 天、结束日距今不太远（≤ 90 天）。"""
    parsed = [d for d in (_parse_ymd(x) for x in dates) if d]
    if len(parsed) < 3:
        return False, f'{label}: 有效日期行 <3（{len(parsed)}）'
    lo, hi = min(parsed), max(parsed)
    span = (hi - lo).days + 1
    if span < 3:
        return False, f'{label}: 日期跨度过短 {lo.date()}~{hi.date()}（{span}天）'
    if span > 60:
        return False, f'{label}: 日期跨度过长 {lo.date()}~{hi.date()}（{span}天）'
    # 结束日不宜太旧
    if hi < datetime.now() - timedelta(days=90):
        return False, f'{label}: 结束日 {hi.date()} 距今超过 90 天'
    return True, f'{label}: {lo.date()}~{hi.date()}（{span}天）'


def _store_match(df, path, mt_id=None, store=None):
    """文件内门店名/ID 或文件名命中本店。"""
    bn = os.path.basename(path)
    reasons = []
    if mt_id and str(mt_id) in bn:
        return True, f'文件名含门店ID {mt_id}'
    if store:
        short = store.replace('新罗印象美妆集合店', '').strip('（）()')
        if store in bn or (short and short in bn):
            return True, f'文件名含门店名'
    if df is None or df.empty:
        # xlsx 全量商品通常无门店列；E8 靠文件名/存在性
        if path.lower().endswith(('.xlsx', '.xls')):
            return True, 'E8 全量表无门店列，按文件存在计'
        return False, '无表头可核对且文件名未命中门店'
    id_cols = [c for c in df.columns if c in ('商家ID', '店铺ID', '门店ID', '门店id')]
    name_cols = [c for c in df.columns if c in ('商家名称', '店铺名称', '门店名称', '门店名')]
    if mt_id and id_cols:
        for c in id_cols:
            vals = set(df[c].astype(str).str.strip().head(50))
            if str(mt_id) in vals:
                return True, f'列 {c} 含 {mt_id}'
            reasons.append(f'{c}样例={list(vals)[:3]}')
    if store and name_cols:
        short = store.replace('新罗印象美妆集合店', '').strip('（）()')
        for c in name_cols:
            vals = df[c].astype(str)
            if vals.str.contains(re.escape(store), regex=True).any() or (
                short and vals.str.contains(re.escape(short), regex=True).any()
            ):
                return True, f'列 {c} 含门店名'
    # 财务/流量单店导出常只有本店，文件名带 E1_ 也接受（无门店列冲突时）
    if not id_cols and not name_cols:
        return True, '表无门店列（单店导出）'
    if mt_id or store:
        return False, '门店名/ID 未命中（' + ';'.join(reasons[:2]) + '）'
    return True, '未要求核对门店'


def validate(ex_dir, mt_id=None, store=None):
    """返回 (ok:bool, issues:list[str], detail:dict)。"""
    issues = []
    detail = {'exports': ex_dir, 'files': {}, 'hashes': {}}
    if not os.path.isdir(ex_dir):
        return False, [f'exports 目录不存在: {ex_dir}'], detail
    if pd is None:
        return False, ['缺少 pandas'], detail

    chosen = {}
    for slot, label, pats in CORE_SLOTS:
        p = _pick(ex_dir, pats, slot=slot)
        if not p:
            issues.append(f'缺 {slot} {label}')
            detail['files'][slot] = None
            continue
        chosen[slot] = p
        detail['files'][slot] = os.path.basename(p)

    # 空文件
    for slot, p in list(chosen.items()):
        sz = os.path.getsize(p)
        if sz <= 0:
            issues.append(f'{slot} 文件大小为 0: {os.path.basename(p)}')
            continue
        detail.setdefault('sizes', {})[slot] = sz

    # 字节级互不相同
    hashes = {}
    for slot, p in chosen.items():
        h = _file_sha256(p)
        hashes[slot] = h
        detail['hashes'][slot] = h[:16]
    by_hash = {}
    for slot, h in hashes.items():
        by_hash.setdefault(h, []).append(slot)
    for h, slots in by_hash.items():
        if len(slots) > 1:
            issues.append(f'核心表字节级重复: {"=".join(slots)}（同一文件内容）')

    # 逐表内容校验
    for slot, p in chosen.items():
        bn = os.path.basename(p)
        try:
            if p.lower().endswith(('.xlsx', '.xls')):
                df = pd.read_excel(p, header=None, dtype=str, nrows=5)
                # 非空
                if df is None or df.empty:
                    issues.append(f'{slot} 表为空: {bn}')
                    continue
                ok_s, msg_s = _store_match(None, p, mt_id=mt_id, store=store)
                if not ok_s:
                    issues.append(f'{slot} 门店核对失败: {msg_s} ({bn})')
                detail.setdefault('store_check', {})[slot] = msg_s
                continue

            df, enc = _enc_read_csv(p)
            detail.setdefault('encoding', {})[slot] = enc
            if df is None or len(df) == 0:
                issues.append(f'{slot} 无数据行: {bn}')
                continue

            # E2 表头
            if slot == 'E2':
                miss = [c for c in E2_REQUIRED_COLS if c not in df.columns]
                if miss:
                    issues.append(
                        f'E2 表头不对（缺 {",".join(miss)}；现有列如 {list(df.columns)[:6]}）→ 不是订单商品表: {bn}'
                    )
                # 与 E6 列集合高度相似也拦（即使字节不同）
                if 'E6' in chosen:
                    try:
                        d6, _ = _enc_read_csv(chosen['E6'], nrows=2)
                        if set(df.columns) == set(d6.columns) and '订单编号' not in df.columns:
                            issues.append(f'E2 与 E6 列集合相同且无订单编号，疑似下成热销表: {bn}')
                    except Exception:
                        pass

            ok_s, msg_s = _store_match(df, p, mt_id=mt_id, store=store)
            detail.setdefault('store_check', {})[slot] = msg_s
            if not ok_s:
                issues.append(f'{slot} 门店核对失败: {msg_s} ({bn})')

            # 日期（E2 优先下单时间，避免「日期」列被平台写成单日）
            date_col = None
            cands = ('下单时间', '开始时间', '评价提交日期', '日期') if slot == 'E2' else ('开始时间', '日期', '下单时间', '评价提交日期')
            for cand in cands:
                if cand in df.columns:
                    date_col = cand
                    break
            if date_col:
                # 下单时间可能是 datetime 字符串，取前 8/10 位
                series = df[date_col].astype(str)
                if date_col == '下单时间':
                    series = series.str.replace(r'[^0-9]', '', regex=True).str[:8]
                ok_d, msg_d = _date_range_ok(series.tolist(), f'{slot}.{date_col}')
                detail.setdefault('date_check', {})[slot] = msg_d
                if not ok_d:
                    issues.append(f'{slot} 日期不合理: {msg_d} ({bn})')
            elif slot != 'E8':
                detail.setdefault('date_check', {})[slot] = '无日期列（跳过）'
        except Exception as e:
            issues.append(f'{slot} 读取/校验异常: {bn}: {e}')

    # 流量组说明：E3 可选，不单独要求
    ok = not issues
    detail['ok'] = ok
    detail['issues'] = issues
    return ok, issues, detail


def main():
    ap = argparse.ArgumentParser(description='WA07 5.14 核心导出硬门禁')
    ap.add_argument('--exports', required=True)
    ap.add_argument('--mt-id', default=None)
    ap.add_argument('--store', default=None)
    ap.add_argument('--json-out', default=None)
    a = ap.parse_args()
    ok, issues, detail = validate(a.exports, mt_id=a.mt_id, store=a.store)
    print(f"[5.14] exports={a.exports}")
    for slot, bn in (detail.get('files') or {}).items():
        print(f"  {slot}: {bn or '缺'}")
    if ok:
        print('[5.14] PASS 核心表齐且校验通过')
        rc = 0
    else:
        print('[5.14] FAIL 核心表不齐或校验失败 → 不出包')
        for i in issues:
            print(f'  - {i}')
        rc = 2
    if a.json_out:
        import json
        json.dump(detail, open(a.json_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    sys.exit(rc)


if __name__ == '__main__':
    main()
