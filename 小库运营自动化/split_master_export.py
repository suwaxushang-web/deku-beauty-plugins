#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""总账号报表按门店拆分（执行纪律 WA05 5.10.1）。
只处理本地已下载的文件：不登录、不访问美团或任何网站、不修改线上。
用法：
  python3 split_master_export.py --src <总账号导出文件.csv|.xlsx> --outroot /workspace --date 20261104 \
      [--col 门店ID] [--map 门店ID=目录名 ...]
  - 自动识别门店列（门店ID／门店id／门店编号／POI ID／门店名称／门店名）；识别不到 → 退出码 3，按 5.10.1 改为单店下载
  - 每个门店写到 <outroot>/<目录名>_<date>/exports/<原文件名去扩展>__<门店>.csv（UTF-8-SIG），并在同目录写 split_log.md
  - --map 未给出的门店用门店列原值作目录名
"""
import argparse, os, sys, re
import pandas as pd
CANDS=['门店ID','门店id','门店Id','门店编号','POI ID','poi_id','门店POI','门店名称','门店名','门店']
def read_any(p):
    if p.lower().endswith(('.xlsx','.xls')): return pd.read_excel(p,dtype=str)
    for enc in ('utf-8-sig','gbk','gb18030'):
        try: return pd.read_csv(p,dtype=str,encoding=enc)
        except UnicodeDecodeError: continue
    raise SystemExit('无法识别编码：'+p)
def main():
    ap=argparse.ArgumentParser(description='总账号报表按门店拆分（只读本地文件）')
    ap.add_argument('--src',required=True); ap.add_argument('--outroot',required=True); ap.add_argument('--date',required=True)
    ap.add_argument('--col'); ap.add_argument('--map',nargs='*',default=[])
    a=ap.parse_args()
    df=read_any(a.src); df.columns=[str(c).strip() for c in df.columns]
    col=a.col or next((c for c in CANDS if c in df.columns),None)
    if not col or col not in df.columns:
        print('未找到门店列（已有列：'+'、'.join(df.columns[:30])+'）→ 本表按 5.10.1 记为「必须单店下」'); sys.exit(3)
    mp=dict(m.split('=',1) for m in a.map)
    base=re.sub(r'\.(csv|xlsx|xls)$','',os.path.basename(a.src),flags=re.I)
    vals=df[col].fillna('').astype(str).str.strip()
    empty=int((vals=='').sum()); total=len(df); out_rows=0
    lines=[f'# 总账号报表拆分记录\n\n- 源文件：{a.src}\n- 门店列：{col}\n- 总行数：{total}；门店列为空：{empty}\n\n| 门店 | 目录 | 行数 | 文件 |\n|---|---|---|---|']
    for v,g in df[vals!=''].groupby(vals[vals!='']):
        d=os.path.join(a.outroot,f'{mp.get(v,v)}_{a.date}','exports'); os.makedirs(d,exist_ok=True)
        fn=os.path.join(d,f'{base}__{v}.csv'); g.to_csv(fn,index=False,encoding='utf-8-sig'); out_rows+=len(g)
        lines.append(f'| {v} | {d} | {len(g)} | {os.path.basename(fn)} |')
    lines.append(f'\n- 拆分合计 {out_rows} 行 ＋ 空门店 {empty} 行 ＝ {out_rows+empty}（源 {total}）：{"一致" if out_rows+empty==total else "不一致，须核对"}')
    lines.append('- 拆分后各店按门店 ID 核对；拆不出本店数据的按执行纪律 5.3 记缺口')
    log=os.path.join(a.outroot,f'split_log_{base}_{a.date}.md'); open(log,'w',encoding='utf-8').write('\n'.join(lines)+'\n')
    print('\n'.join(lines)); print('记录：',log)
    sys.exit(0 if out_rows+empty==total else 4)
if __name__=='__main__': main()
