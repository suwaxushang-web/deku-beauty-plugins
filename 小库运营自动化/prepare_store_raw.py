#!/usr/bin/env python3
"""准备门店 raw：E8→products_all.xlsx（多列可读）、E9 按门店ID拆分、缺口笔记。
用法: python3 prepare_store_raw.py --raw /workspace/<拼音>_20261105 --mt-id 23668682 [--e9 /path/to/全店服务分析.csv]
"""
import argparse, glob, os, shutil, json
import pandas as pd

def convert_e8(raw):
    xs = glob.glob(os.path.join(raw, 'exports', '*.xlsx'))
    xs = [p for p in xs if not os.path.basename(p).startswith('~')]
    if not xs:
        raise SystemExit(f'无 E8 xlsx in {raw}/exports')
    src = max(xs, key=os.path.getsize)  # 商品全量通常最大
    print(f'  E8 source: {os.path.basename(src)}')
    df = pd.read_excel(src, header=None, dtype=str)
    # 第0行字段名，第1行说明
    cols = [str(c).strip() if pd.notna(c) else f'col{i}' for i, c in enumerate(df.iloc[0])]
    body = df.iloc[1:].copy()
    body.columns = cols
    # 保留说明行（与历史 products_all 一致：header + 说明 + 数据）—— profile 用 .iloc[1:]
    # 重新组装：行0=字段名已作 header；写文件时再插入说明行
    desc = {c: (str(df.iloc[1][i]) if i < len(df.columns) and pd.notna(df.iloc[1][i]) else '') for i, c in enumerate(cols)}
    data = body.iloc[1:].copy()  # 跳过说明行
    # 写出：先说明行再数据，pandas 以 cols 为 header
    out = os.path.join(raw, 'products_all.xlsx')
    # 用两行 header 风格：写一个临时 frame = 说明行 + 数据
    desc_row = pd.DataFrame([{c: desc.get(c, '') for c in cols}])
    full = pd.concat([desc_row, data], ignore_index=True)
    full.to_excel(out, index=False)
    print(f'  products_all.xlsx rows={len(full)} (含1行说明) cols={len(cols)} on_sale≈{(data["售卖状态"]=="售卖中").sum() if "售卖状态" in data.columns else "?"}')
    return out, len(full), int((data['售卖状态']=='售卖中').sum()) if '售卖状态' in data.columns else None

def split_e9(raw, mt_id, e9_path=None):
    cands = [e9_path] if e9_path else []
    cands += glob.glob(os.path.join(raw, 'exports', '*服务分析*.csv'))
    # 也可能在同级其他店目录
    if not cands or not any(c and os.path.exists(c) for c in cands):
        for p in glob.glob('/workspace/*_20261105/exports/*服务分析*.csv'):
            cands.append(p)
    src = next((c for c in cands if c and os.path.exists(c)), None)
    if not src:
        print('  E9: 未找到服务分析全店文件')
        return None
    for enc in ('utf-8-sig', 'gb18030', 'gbk'):
        try:
            df = pd.read_csv(src, dtype=str, encoding=enc); break
        except Exception:
            df = None
    if df is None:
        raise SystemExit('E9 编码失败')
    df.columns = [c.strip() for c in df.columns]
    for c in df.columns:
        df[c] = df[c].astype(str).str.replace('\t', '', regex=False).str.strip()
    idcol = '门店ID' if '门店ID' in df.columns else None
    if not idcol:
        print('  E9: 无门店ID列'); return None
    sub = df[df[idcol] == str(mt_id)].copy()
    out = os.path.join(raw, 'exports', f'E9_服务分析_门店{mt_id}.csv')
    sub.to_csv(out, index=False, encoding='utf-8-sig')
    print(f'  E9 split → {os.path.basename(out)} rows={len(sub)} (from {os.path.basename(src)})')
    # 若原全店文件在本店 exports，保留；拆分副本供单店核对
    return out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--raw', required=True); ap.add_argument('--mt-id', required=True)
    ap.add_argument('--e9', default=None); a = ap.parse_args()
    raw = a.raw.rstrip('/')
    os.makedirs(os.path.join(raw, 'exports'), exist_ok=True)
    print(f'[prepare] {raw} mt={a.mt_id}')
    convert_e8(raw)
    split_e9(raw, a.mt_id, a.e9)
    # 缺口笔记
    note = os.path.join(raw, 'notes.md')
    if not os.path.exists(note):
        open(note, 'w', encoding='utf-8').write(
            f'# {raw} 采集笔记 2026-11-05\n\n本轮仅下载导出表，未做页面读数（配送设置、活动待报名、违规、站内信、资质、门店等级、商品管家分页、推广页）。\n'
            f'推广账户流水：平台下载专区点「下载账单」未产生新任务（全店同）。\n'
            f'店型未确认 → 按综合美妆店，标「店型待确认」。\n成本价缺失 → 活动价「待核成本」，需小新补采购价。\n')
        print('  notes.md 已写')
    print('[prepare] done')

if __name__ == '__main__':
    main()
