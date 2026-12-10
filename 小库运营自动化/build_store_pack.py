#!/usr/bin/env python3
# 门店诊断数据包 · 通用构建入口（只读本地文件，不碰美团/迷你橙任何页面；只统计与建议，不改线上）
# 由首店 v4（build_hh.py / newprod_hh.py / check_exports.py / check_promo.py）参数化而来。
# 流程：预检原始数据 → check_exports → check_promo → newprod_dedup（WA04 5.9 三层去重）→ 执行门店 profile（看板/缺口包/加盟商包/PDF/zip/自检）→ 汇总自检
# 用法：python3 build_store_pack.py --config configs/<店>_<日期>.json --raw /workspace/<店拼音>_<日期>/ --out /workspace/out_<店拼音>/ [--inputs <已有页面读数json目录>]
import argparse, json, os, sys, glob, shutil, subprocess, importlib.util, re
HERE=os.path.dirname(os.path.abspath(__file__))
# 标准导出清单（WA04 5.7／8.6）：E1–E7 报表下载，E8 商品全量表，E9/E10 服务分析；exports2 = 推广/账户流水（5.8 常设授权）
EXPECT_EXPORTS=[('E1 门店财务明细','exports/门店财务明细_*.csv'),('E2 订单明细(商品数据)','exports/商品数据_*.csv'),('E3 门店流量明细','exports/门店流量明细_*.csv'),
 ('E4 流量明细分天','exports/流量明细数据_分天_*.csv'),('E5 流量渠道明细分天','exports/流量渠道明细数据_分天_*.csv'),('E6 商品热销','exports/*商品热销*.csv'),
 ('E7 评价分析明细','exports/*评价分析明细*.csv'),('E8 商品全量表','products_all.xlsx'),('E9 服务分析指标明细','exports/*服务分析*.csv'),
 ('推广/账户流水','exports2/*.xlsx'),('采集笔记','notes.md'),('导出清单','exports/export_index.md')]
NEED_INPUTS=['backend.json','wx.json']   # 页面读数（经营/流量/今日）＋天气；page_reads（config 指定）＝5.8 一次取齐的页面读数

def preflight(raw,out,cfg):
    miss=[]
    for n,p in EXPECT_EXPORTS:
        if n=='推广/账户流水': p=cfg.get('promo_glob',p)
        hit=glob.glob(os.path.join(raw,p)); print(f"  {'✓' if hit else '✗'} {n}: {os.path.basename(hit[0]) if hit else '缺'}")
        if not hit: miss.append(n)
    for f in NEED_INPUTS+[cfg['page_reads']]:
        ok=os.path.exists(os.path.join(out,'inputs',f)); print(f"  {'✓' if ok else '✗'} inputs/{f}")
        if not ok: miss.append('inputs/'+f)
    return miss

def main():
    ap=argparse.ArgumentParser(description='门店诊断数据包通用构建（只读本地文件）')
    ap.add_argument('--config',required=True); ap.add_argument('--raw',required=True,help='原始采集目录 /workspace/<店拼音>_<日期>/')
    ap.add_argument('--out',required=True,help='输出目录（会清空 stage/）'); ap.add_argument('--inputs',default=None,help='把这个目录下的页面读数 json 复制到 <out>/inputs/')
    ap.add_argument('--readme',default=None,help='随包的重跑说明（默认 scripts/README.md）')
    ap.add_argument('--deku',default=None); ap.add_argument('--sumf',default=None); ap.add_argument('--rules-dir',default=None,help='执行纪律包目录（默认 knowledge/执行纪律与格式资料_WA04/，只读）')
    ap.add_argument('--preflight-only',action='store_true')
    a=ap.parse_args()
    cfg=json.load(open(a.config,encoding='utf-8'))
    review_staging=bool(cfg.get('_review_staging_only')) and os.environ.get('WA08_REVIEW_STAGING')=='1' and os.environ.get('WA08_TRANSACTION')=='1'
    if os.environ.get('WA08_TRANSACTION') != '1':
        from run_wa07_store import run_transaction
        cfg.update(raw=a.raw, out=a.out)
        if a.preflight_only:
            from gates_wa08 import audit
            root=a.raw.rstrip('/')
            if root.endswith('pipeline_raw'): root=os.path.dirname(root)
            rep=audit(root,a.out,cfg,phase='inputs')
            print(json.dumps(rep,ensure_ascii=False,indent=1,default=str))
            raise SystemExit(0 if rep['ok'] else 2)
        raise SystemExit(run_transaction(cfg, os.path.abspath(a.config)))

    raw=a.raw.rstrip('/')+'/'; out=a.out.rstrip('/')+'/'
    os.makedirs(out+'inputs',exist_ok=True)
    if a.inputs:
        for f in glob.glob(os.path.join(a.inputs,'*.json')):
            if os.path.basename(f) not in ('exports_check.json','promo_check.json'): shutil.copy(f,out+'inputs/')
    print(f"[1/5] 预检 {cfg['store_full']}（美团 {cfg['mt_id']}）{raw}")
    # WA08·5.16 全量硬门禁（含 5.14 E 表）
    from validate_all_inputs import validate_all as _vall
    _store_root = raw.rstrip('/')
    if _store_root.endswith('pipeline_raw'):
        _store_root = os.path.dirname(_store_root)
    _ok, _issues, _det = _vall(
        _store_root,
        mt_id=str(cfg.get('mt_id') or ''),
        store=cfg.get('store_full') or cfg.get('store_short'),
        e10_nodata_ok=bool(cfg.get('e10_missing')),
    )
    print(f"  [5.16] {'PASS' if _ok else 'FAIL'} 全量门禁（{_store_root}）")
    if not _ok and not review_staging:
        for _i in _issues: print('    -', _i)
        raise SystemExit('WA08·5.16 诊断数据未齐/校验失败，不出包')
    miss=preflight(raw,out,cfg)
    if miss: print('  缺：'+'、'.join(miss)+' → 按 WA04 5.3 记缺口；页面读数 json 缺失时 profile 无法运行')
    if a.preflight_only: return
    env=dict(os.environ,DIAG_RAW=raw,DIAG_OUT=out,DIAG_MT=str(cfg['mt_id']),DIAG_CFG=os.path.abspath(a.config))
    print('[2/5] check_exports（表格 vs 页面读数，以表格为准）'); subprocess.run([sys.executable,os.path.join(HERE,'check_exports.py')],env=env,check=True,stdout=subprocess.DEVNULL)
    if glob.glob(raw+cfg.get('promo_glob','exports2/*.xlsx')):
        print('[3/5] check_promo（推广费流水 vs 推广页）'); subprocess.run([sys.executable,os.path.join(HERE,'check_promo.py')],env=env,check=True,stdout=subprocess.DEVNULL)
    else: print(f"[3/5] 无 {cfg.get('promo_glob','exports2/*.xlsx')} 推广流水 → 跳过（profile 需要 promo_check.json 的，记缺口）")
    print('[4/5] newprod_dedup（WA04 5.9：真条码→品牌+品名+规格→相似度 85/70）')
    sys.path.insert(0,HERE)
    if (cfg.get('newprod') or {}).get('source_kind')=='XP03':
        import newprod_xp03 as ND
    else:
        import newprod_dedup as ND
    ns=ND.run(cfg['store_full'],cfg['store_short'],cfg.get('np_label',cfg['city']),cfg['mt_id'],raw+'products_all.xlsx',out+'新品推荐/',cfg['date8'],a.deku,a.sumf,opts=cfg.get('newprod'))
    for _k,_v in vars(ND).items():   # 模块级函数/常量（c13、board 等）也挂到结果上，profile 按 NPM.xxx 访问
        if not _k.startswith('__') and not hasattr(ns,_k): setattr(ns,_k,_v)
    print(f"  推荐 {ns.STATS['推荐合计']} 款，其中执照提醒 {ns.STATS['推荐中执照提醒合计']}；疑似 {ns.STATS['疑似']}；十三类剔除 {ns.STATS['十三类排除']}、打假剔除 {ns.STATS['打假排除']}")
    prof=os.path.join(HERE,cfg['profile'])
    CFG=dict(cfg,raw=raw,out=out,NPM=ns,np_write=ND.write_all,rules_dir=a.rules_dir,readme=a.readme or os.path.join(HERE,'README.md'),
             ship_scripts=[os.path.abspath(__file__),prof,os.path.join(HERE,'newprod_dedup.py'),os.path.join(HERE,'check_exports.py'),os.path.join(HERE,'check_promo.py'),os.path.abspath(a.config)])
    CFG.setdefault('expect',{})
    print(f'[5/5] 执行门店 profile：{cfg["profile"]}')
    g={'__name__':'__store_profile__','__file__':prof,'CFG':CFG}
    exec(compile(open(prof,encoding='utf-8').read(),prof,'exec'),g)
    rep=glob.glob(out+f"review/自检结果_{cfg['date8']}.txt")
    if not rep: raise SystemExit('自检文件缺失，不出包')
    if rep:
        L=[l for l in open(rep[0],encoding='utf-8').read().splitlines() if l.startswith(('PASS','FAIL'))]
        nf=sum(l.startswith('FAIL') for l in L); print(f'自检：{len(L)} 项，PASS {len(L)-nf}，FAIL {nf}（{rep[0]}）')
        if nf and not review_staging: sys.exit(2)
        if nf and review_staging: print("REVIEW STAGING: self-check failures retained, no publish permitted")
if __name__=='__main__': main()
