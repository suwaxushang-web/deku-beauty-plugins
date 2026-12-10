"""WA08 11-07 单包适配：旧 profile 仅作私有中间计算，最终一店一包。"""
from pathlib import Path
import shutil,zipfile,re,json

def package_name(cfg, gaps=False):
    suffix='_缺口版' if gaps else ''
    if cfg.get('supplement_v2') or cfg.get('supplement_version')==2:suffix+='_补采v2'
    return f'{cfg["store_short"]}_整套包_{cfg["date8"]}{suffix}'

def finalize_stage(out,cfg):
    """保留成本完整的内部源；算法及明细证据只留私有目录，不随包。"""
    from wa08_cleanup import html_clean,external
    out=Path(out);stage=out/'stage';single=stage/'single';source=stage/'internal'
    evidence=out/'_internal_evidence';evidence.mkdir(exist_ok=True)
    if single.exists():raise RuntimeError('整套包stage已存在，拒绝复用')
    # 旧profile两版仅私有中间产物，最终不保留两套stage或两个zip。
    for p in source.rglob('*'):
        if p.is_file() and (p.suffix.lower() in {'.json','.py','.mm','.opml','.docx'} or re.search(r'执行纪律|脑图|阈值|算法|README_重跑',p.name)):
            dest=evidence/p.relative_to(source);dest.parent.mkdir(parents=True,exist_ok=True);shutil.move(p,dest)

    # t238u事实可进包：仅投影公开事实／得分结果，内部方法原件仍保留私有底稿。
    public=source/'数据';public.mkdir(exist_ok=True)
    def clean_fact(v):
        if isinstance(v,dict):
            return {k:clean_fact(x) for k,x in v.items() if not re.search(r'阈值|角色结构_内部|权重|满分|公式|分界|封顶|相似度|目标占比|参数|分档|距离|权重词|原型',str(k))}
        if isinstance(v,list):return [clean_fact(x) for x in v]
        if isinstance(v,str):return external(v)
        return v
    names=['货盘诊断','货盘评分','评分历史','货盘执行建议','零元福利不改价审计','活动与报价_A1_A2_A3']
    for name in names:
        paths=list(evidence.rglob('*'+name+'*.json'))
        if not paths:continue
        data=clean_fact(json.loads(paths[0].read_text()))
        if name=='货盘诊断':
            for k,rows in list(data.items()):
                if not isinstance(rows,list) or not rows or not isinstance(rows[0],list):continue
                rows=[r for r in rows if not (isinstance(r,list) and r and isinstance(r[0],str) and r[0].startswith('【'))]
                if not rows:continue
                keep=[i for i,h in enumerate(rows[0]) if not re.search(r'阈值|相似度|^层$|目标占比|规则',str(h))]
                data[k]=[[r[i] if i<len(r) else None for i in keep] for r in rows]
                if k in ('②定位对比_板块','②定位对比_价格带','④最缺品类'):
                    data[k]=[[('定位待确认，仅列事实' if isinstance(v,str) and v.startswith(('偏多','偏少')) else v) for v in r] for r in data[k]]
            data['店型']='待确认（按综合美妆店参考）'
        if name=='货盘评分' and isinstance(data,dict):
            data={k:v for k,v in data.items() if k in ('店型','店型备注','总分','等级','货盘评分','口径版本','维度','日期','门店ID','门店名称')}
            data['维度']={k:{a:b for a,b in v.items() if a in ('得分','得分率')} if isinstance(v,dict) else v for k,v in data.get('维度',{}).items()}
        (public/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')

    # 引用仅写名称，不携版本号、正文、权重或条款号。
    for p in source.glob('*纪律引用说明.md'):p.unlink()
    (source/'依据名称引用说明.md').write_text('依据名称：平台主从；改价；双确认；活动优化诊断；推广建议；配送优化；货盘诊断与评分；数据完整性；最终查验。\n只建议，未改线上。\n',encoding='utf-8')
    # 旧版截图/注入HTML可能带推导，只留私有底稿；后续重新渲染单包。
    for p in (out/'review').iterdir():
        if p.is_file() and p.suffix.lower() in {'.html','.pdf','.png'}:
            dest=evidence/'legacy_review'/p.name;dest.parent.mkdir(exist_ok=True);shutil.move(p,dest)
    # 规则附件不入单包；源脚本留私有证据，避免其它文件夹漏带。
    for p in list(source.rglob('*')):
        if not p.is_file():continue
        if p.suffix.lower()=='.pdf':p.unlink();continue # t244u不出PDF，清理旧中间产物
        if p.suffix.lower()=='.html':html_clean(p,True)
        elif p.suffix.lower() in {'.txt','.md','.csv'}:p.write_text(external(p.read_text(encoding='utf-8')),encoding='utf-8')
    # 只引导一张九板块表，删除旧版对照说明与复现脚本指南。
    for p in source.glob('和*不同*'):p.unlink()
    (source/'README.txt').write_text(f'{cfg["store_short"]}整套包｜只建议，未改线上\n九板块待执行明细：报名、活动价复核、商品优化统一逐行确认。供货价、供应商和他店参照数据公开；内部方法资料不随包。\n所有动作均待店长/加盟商确认及Suwa终审；只改活动价，不改标价。\n',encoding='utf-8')
    # 单包确认入口是九表逐行待Suwa双确认；旧微信页带中间阶段匹配数，不能再次混入成品。
    # 保留旧页私有证据，不删除经营事实，也不放宽匹配/脱敏扫描。
    legacy=source/'请微信回复确认.html'
    if legacy.exists():
        dest=evidence/'legacy_confirmation'/legacy.name;dest.parent.mkdir(exist_ok=True);shutil.move(legacy,dest)
    source.rename(single)
    if (stage/'franchisee').exists():shutil.rmtree(stage/'franchisee')
    for p in out.glob('*.zip'):p.unlink()
    return single

def zip_single(out,cfg,gaps=False):
    out=Path(out);base=out/'stage/single'
    if sorted(p.name for p in (out/'stage').iterdir())!=['single']:raise RuntimeError('只允许单一stage')
    for p in out.glob('*.zip'):p.unlink()
    if list(base.rglob('*.pdf')):raise RuntimeError('Suwa t244u：不出PDF，拒绝打包')
    name=package_name(cfg,gaps);zp=out/(name+'.zip')
    with zipfile.ZipFile(zp,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(base.rglob('*')):
            if p.is_file():z.write(p,name+'/'+p.relative_to(base).as_posix())
    return str(zp)

def verify_single_zip(work):
    work=Path(work);zz=list(work.glob('*.zip'));base=work/'stage/single'
    if len(zz)!=1 or '_整套包_' not in zz[0].name:raise RuntimeError('必须仅一个店铺整套包zip')
    if not base.is_dir() or sorted(p.name for p in (work/'stage').iterdir())!=['single']:raise RuntimeError('单包stage异常')
    with zipfile.ZipFile(zz[0]) as z:
        if z.testzip():raise RuntimeError('zip CRC校验失败')
        names=[n for n in z.namelist() if not n.endswith('/')];files=[p for p in base.rglob('*') if p.is_file()]
        if len(names)!=len(files) or len(set(names))!=len(names):raise RuntimeError('zip数量/重复条目异常')
        root=zz[0].stem
        for p in files:
            n=root+'/'+p.relative_to(base).as_posix()
            if n not in names or z.read(n)!=p.read_bytes():raise RuntimeError('zip字节与最终stage不一致：'+str(p))
    return zz[0]
