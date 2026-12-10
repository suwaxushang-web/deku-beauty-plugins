"""Wire huopan_diag and six-dimension score into private transaction. No online actions."""
from pathlib import Path
import json,sys,subprocess,os,shutil,datetime
HERE=Path(__file__).resolve().parent

def enrich(cfg,cfgp,out,root,rules):
    out=Path(out);root=Path(root);it=out/'stage/internal';fr=out/'stage/franchisee';aux=out/'_huopan_private';aux.mkdir(exist_ok=True)
    positioning=cfg.get('positioning') or {'confirmed':bool(cfg.get('shop_type_confirmed')),'类型':cfg.get('shop_type','综合美妆店'),
        '依据':'门店配置；店型未确认按综合美妆店','商圈客群':cfg.get('addr','待确认'),'气候季节':str(cfg.get('climate',''))+' '+str(cfg.get('season','')),
        '主力板块':['彩妆护肤','个护家清'],'辅助板块':['日用百货','服饰穿搭'],'补充板块':['时尚潮玩','礼品玩具','3C数码','成人用品']}
    # Values are unchanged existing WA08 defaults (not a rules revision).
    thresholds=cfg.get('huopan_thresholds') or {'偏多_pp':5,'偏少_pp':-5,'主力偏少_pp':-3,'条码覆盖率下限':0.5,'热销_国贸月销':10,'热销重点_国贸月销':30,'热销_多店标签':['★S','★A'],'最缺品类_取前':3,'得库货盘_过期天数':7,'最缺品类_最少热销SPU':10}
    cc={k:cfg[k] for k in ('store_full','store_short','city','mt_id','date8')}
    cc.update(products=str(Path(cfg['raw'])/'products_all.xlsx'),store_cfg=cfgp,positioning=positioning,thresholds=thresholds,
              dashboard_html=str(it/(cfg['store_short']+'_运营看板.html')))
    prov=json.loads((root/'catalogue_provenance.json').read_text(encoding='utf-8')) if (root/'catalogue_provenance.json').exists() else {}
    if (prov.get('deku') or {}).get('取数日'):cc['deku_date']=prov['deku']['取数日']
    cp=aux/'huopan_config.json';cp.write_text(json.dumps(cc,ensure_ascii=False,indent=1),encoding='utf-8')
    r=subprocess.run([sys.executable,str(HERE/'wa07/huopan_diag.py'),str(cp),str(aux)],cwd=HERE,check=False)
    if r.returncode:raise RuntimeError('货盘诊断脚本失败，不出包')
    import openpyxl
    xp=next(aux.glob('*货盘诊断*.xlsx'))
    wb=openpyxl.load_workbook(xp,read_only=True,data_only=True)
    rename={'①平台类目Top60':'①平台类目','④最缺细类Top15':'④最缺细类','阈值_待定':'阈值'}
    data={rename.get(ws.title,ws.title):list(ws.values) for ws in wb};wb.close()
    (it/'货盘诊断.json').write_text(json.dumps(data,ensure_ascii=False,indent=1,default=str),encoding='utf-8')
    import pandas as pd
    _fx=next(aux.glob('*货盘体检*加盟商*.xlsx'))
    _exec={}
    for _sn,_key in [('建议补货','建议补货'),('建议重新上架','建议重新上架'),('建议补充的商品','建议补充商品')]:
        _d=pd.read_excel(_fx,sheet_name=_sn,header=1)
        _exec[_key]=json.loads(_d.to_json(orient='records',force_ascii=False))
    if (cfg.get('newprod') or {}).get('source_kind')=='XP03':
        # Diagnostic references may remain legacy comparisons; every NEW item suggestion must be XP03.
        xp=next((out/'新品推荐').glob('*XP03*.xlsx'))
        rec=pd.read_excel(xp,sheet_name='推荐汇总').rename(columns={'规格':'规格名称'})
        diagstats=json.loads(next(aux.glob('货盘诊断_stats_*.json')).read_text(encoding='utf-8'))
        selected=rec[rec['板块'].isin(diagstats.get('最缺品类',[]))].copy()
        selected['说明']='本店最缺品类专题的XP03已去重候选；与新品推荐分区交叉展示，不重复计新品款数；上架前核实物/资质/供货'
        _exec['建议补充商品']=json.loads(selected.to_json(orient='records',force_ascii=False))
        _exec['_新货来源说明']='仅锁定XP03且E8全量未命中的真实推荐；原参考货盘仅用于结构对比，不直接作为新品执行行'
    from hotdb_v1 import is_v1 as _isv1, load_catalog as _lc, V1_DEFAULT as _V1
    _hot=cfg.get('hot_db') or _V1
    if _isv1(_hot):
        # WA08·2026-11-09（Suwa t133u/t284u）：常规补充推荐一律按锁定货盘结构比例，从小新可用版有价货盘出；不再用XP03旧候选或旧国贸货盘。
        from supplement_wa08 import build as _sup_build
        from activity_wa08 import load_e8 as _le8
        _e8all,_=_le8(str(root))
        _xb=set()
        if cfg.get('sv_activity_pick'):
            from sv_pick_wa08 import picked_barcodes as _pb
            from hotdb_v1 import load_supervalue as _ls
            _xb=_pb(_ls(_hot),_e8all,cfg['sv_activity_pick'])
        import newprod_v1_wa08 as _NV1
        _xn=None
        if _NV1.on(cfg):_xb,_xn=_NV1.supplement_excludes(cfg,_e8all)   # 补充品不与超值单品区、小新新品可用重复
        _sup,_supstats=_sup_build(_e8all,_lc(_hot),int(cfg.get('supplement_total',100)),exclude_bars=_xb,exclude_modules=cfg.get('supplement_exclude_modules'),exclude_names=_xn)
        _sup=_sup.rename(columns={'原因':'说明'})
        _exec['建议补充商品']=json.loads(_sup.to_json(orient='records',force_ascii=False))
        _exec['_新货来源说明']='常规补充推荐：'+__import__('hotdb_v1').version_label(_hot)+'（只含有采购价商品），按锁定结构40/20/15/10/5/5/3/1/1配额；推荐前按本店已售条码/品牌+规格/品牌+品名去重；共享版无热度数据，顺序≠热度；候选不足如实写缺口，不跨板块补位'
        _exec['_补充推荐统计']=_supstats
    (it/'货盘执行建议.json').write_text(json.dumps(_exec,ensure_ascii=False,indent=1),encoding='utf-8')
    hp=json.loads((out/'inputs/huopan_score_wa07.json').read_text(encoding='utf-8'))
    sp=json.loads((out/'inputs/store_score_wa07.json').read_text(encoding='utf-8'))
    (it/'货盘评分.json').write_text(json.dumps(hp,ensure_ascii=False,indent=1),encoding='utf-8')
    # Reference note only: obey a real current-store decision; never append rule bodies.
    for _p in it.glob('*纪律引用说明.md'):_p.unlink()
    (it/'依据名称引用说明.md').write_text('依据名称：平台主从；改价；双确认；活动优化诊断；货盘诊断与评分；数据完整性；最终查验。\n只建议，未改线上。\n',encoding='utf-8')
    stats=json.loads(next(aux.glob('货盘诊断_stats_*.json')).read_text(encoding='utf-8'))
    # Keep approved diagnostics positioning with full internal card; external card only true shop numbers, no thresholds/source.
    card=next(aux.glob('*看板_货盘诊断板块*.html')).read_text(encoding='utf-8')
    body=card[card.index('<body>')+6:card.rindex('</body>')]
    for aud,base in [('internal',it),('franchisee',fr)]:
        p=base/f'{cfg["store_short"]}_运营看板.html';s=p.read_text(encoding='utf-8')
        if aud=='internal':
            block=body+'<div class="card s12"><h3>来源与时效</h3>'+''.join('<p>'+k+'：'+Path(v['file']).name+'；取数日 '+v['取数日']+'；'+str(v['行数'])+'行；'+v['状态']+'；'+v['日期依据']+'</p>' for k,v in prov.items())+'</div>'
        else:
            st=stats['三态'];block=f'<div class="card s12"><h3>货盘体检</h3><p>本店有货{st["在售"]}规格；库存为0 {st["库存为0"]}规格；已下架{st["已下架"]}规格。</p><p>连锁热销本店覆盖{stats["覆盖率"]*100:.1f}%；建议补货{stats["需补货"]}款；建议重新上架{stats["建议重新上架"]}款。具体商品及原因见待执行明细3/8表。只建议，未改线上。</p></div>'
        if aud=='internal':
            # WA08·2026-11-09：单包由internal生成，补上加盟商可读的「货盘体检」事实卡和「接下来要做的事（为什么）」卡（内容复用，不改版式）
            st=stats['三态'];block+=f'<div class="card s12"><h3>货盘体检</h3><p>本店有货{st["在售"]}规格；库存为0 {st["库存为0"]}规格；已下架{st["已下架"]}规格。</p><p>连锁热销本店覆盖{stats["覆盖率"]*100:.1f}%；建议补货{stats["需补货"]}款；建议重新上架{stats["建议重新上架"]}款。具体商品及原因见待执行明细3/8表。只建议，未改线上。</p></div>'
            if '为什么' not in s:
                _fp=fr/f'{cfg["store_short"]}_运营看板.html'
                _ft=_fp.read_text(encoding='utf-8') if _fp.exists() else ''
                import re as _re
                _m=_re.search(r'<div class="card s12"[^>]*><h3>接下来要做的事',_ft)
                if _m:
                    _i=_m.start();_d=0;_j=_i
                    for _t in _re.finditer(r'<div\b|</div>',_ft[_i:]):
                        _d+=1 if _t.group().startswith('<div') else -1
                        if _d==0:_j=_i+_t.end();break
                    block+=_ft[_i:_j]
        s=s.replace('</body>',block+'</body>');p.write_text(s,encoding='utf-8')
    histp=Path(cfg.get('score_history_path',f'/cursor/stores/store-769d212c-e669-44c1-8aa8-1b32be09a23d/knowledge/门店诊断包/{cfg["store_short"]}/评分历史.json'))
    old=json.loads(histp.read_text(encoding='utf-8')) if histp.exists() else []
    if isinstance(old,dict):old=old.get('items',[])
    hist=[x for x in old if not (x.get('mt_id')==str(cfg['mt_id']) and x.get('date8')==cfg['date8'])]
    hist.append({'mt_id':str(cfg['mt_id']),'date8':cfg['date8'],'口径版本':hp.get('口径版本'),'店铺综合评分':sp.get('总分'),'货盘评分':hp.get('总分'),
                 '各项得分率':{'店铺':sp.get('维度'),'货盘':hp.get('维度')}})
    (it/'评分历史.json').write_text(json.dumps(hist,ensure_ascii=False,indent=1),encoding='utf-8')
