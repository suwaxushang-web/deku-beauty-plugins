#!/usr/bin/env python3
"""WA08 71-item fail-closed audit. No unknown/skip/pass-by-default.
Input evidence contract documented in WA08_GATE_INPUTS.md. Gate != authenticity oracle:
physical proofs are checked for decodable image + referenced store/file hash; semantic accuracy still needs source collection.
"""
from __future__ import annotations
from pathlib import Path
import json,re,hashlib,sys,datetime,glob,zipfile
import pandas as pd
from PIL import Image
from validate_all_inputs import validate_all,_load_page_items,_find_exports,_find_activity_dir,_a3_match_counts
from validate_core_exports import _enc_read_csv,validate as core_validate
from wa08_text import extract,scan
from nine_sheets import NINE,DISCOUNT_SHEETS,_num,zhe,CostBasis,_fr_clean_text
HERE=Path(__file__).resolve().parent
DEFAULT_RULES=Path('/workspace/wa08_build/执行纪律与格式资料_WA08')

def load(p,default=None):
    try: return json.loads(Path(p).read_text(encoding='utf-8'))
    except Exception: return default

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def good(v):
    if v is None:return False
    if isinstance(v,(list,dict)):return bool(v)
    return str(v).strip().lower() not in {'','nan','none','null','待查','待核','未取','未读','—','-'}
def known_field(v):
    if isinstance(v,str) and re.search(r'未找到|无法确认|未显示|未展开|未读取|待补',v):return False
    if isinstance(v,dict):return bool(v) and all(known_field(x) for x in v.values())
    if isinstance(v,list):return all(known_field(x) for x in v)
    return good(v) or v in (0,False,[])
def image_proof(base,v):
    paths=v if isinstance(v,list) else re.split(r'[；;]',str(v or ''))
    if not paths:return False
    for rel in paths:
        p=(Path(base)/str(rel).strip()).resolve()
        if not str(p).startswith(str(Path(base).resolve())+'/'):return False
        if p.suffix.lower() not in {'.png','.jpg','.jpeg','.webp'} or not p.is_file():return False
        try:
            with Image.open(p) as im:
                im.verify()
            with Image.open(p) as im:
                if min(im.size)<100:return False
        except Exception:return False
    return True

def df(p,s=0):
    if not p:return pd.DataFrame()
    p=Path(p)
    if p.suffix=='.csv':return _enc_read_csv(str(p))[0]
    import openpyxl
    # Some Meituan xlsx dimensions incorrectly say 1 row: reset dimensions.
    w=openpyxl.load_workbook(p,read_only=True,data_only=True)
    ws=w.worksheets[s] if isinstance(s,int) else w[s]
    ws.reset_dimensions(); rs=list(ws.iter_rows(values_only=True));w.close()
    if not rs:return pd.DataFrame()
    return pd.DataFrame(rs[1:],columns=[str(x or '').strip() for x in rs[0]]).dropna(how='all')
def pick(base,pat):
    a=sorted(Path(base).glob(pat));return a[0] if a else None

def init():return {i:{'id':i,'status':'FAIL','detail':'尚未执行（不准放行）'} for i in range(1,72)}
def put(R,i,ok,note):R[i]={'id':i,'status':'PASS' if ok else 'FAIL','detail':str(note)}
def attempt(R,i,fn):
    try:
        ok,n=fn();put(R,i,ok,n)
    except Exception as e:put(R,i,False,f'{type(e).__name__}: {e}')

XICHANG_REVIEWER_ID='6f844736-5a72-4398-b277-03fd26032a1a'

def review_files(out):
    out=Path(out)
    paths=[p for base in (out/'stage',out/'review') for p in base.rglob('*') if p.is_file()]
    paths += [p for p in out.iterdir() if p.is_file() and p.suffix.lower() in ('.zip','.pdf')]
    paths += [out/name for name in ('BATCH_SUMMARY.json','delivery_policy.json') if (out/name).is_file()]
    return {str(p.relative_to(out)):sha(p) for p in sorted(set(paths))}

def xichang_review(out):
    out=Path(out); r=load(out/'xichang_review.json',{})
    if not isinstance(r,dict) or r.get('status')!='PASS' or r.get('reviewer_id')!=XICHANG_REVIEWER_ID:
        return False,'缺西厂有效PASS；仅暂存，不可交付（不替代Suwa确认/双确认）'
    files=review_files(out)
    if not files or r.get('files')!=files:
        return False,'西厂审核文件清单/sha256与当前所有输出不符；修正后须重新送审'
    return True,'西厂御史·查验审核PASS；全部输出逐文件sha256一致；仍须Suwa确认'

def xichang_requested(out):
    pol=load(Path(out)/'delivery_policy.json',{}) or {}
    req=pol.get('xichang_review_requested_by_suwa')
    return isinstance(req,dict) and req.get('requested') is True and good(req.get('suwa_message_id'))

def xichang_policy(out):
    out=Path(out)
    if xichang_requested(out):
        return xichang_review(out)
    if (out/'xichang_review.json').exists():
        return True,'Suwa未明确指定送审本文件；不要求西厂PASS（另存的审核文件不影响放行）'
    return True,'按5.18：Suwa未明确指定送西厂，未送审、不伪造审核；70项全过→出正式包交Suwa'

def input_audit(root,cfg):
    R=init();root=Path(root);ex=Path(_find_exports(str(root)) or root/'exports');pr=root/'page_reads'
    ok,issues,detail=validate_all(str(root),mt_id=str(cfg['mt_id']),store=cfg['store_full'],e10_nodata_ok=False)
    ec,ei,ed=core_validate(str(ex),mt_id=str(cfg['mt_id']),store=cfg['store_full'])
    mapping={1:'E1',2:'E2',4:'E4',5:'E5',6:'E6',7:'E7',8:'E8'}
    for i,slot in mapping.items():
        errs=[x for x in ei if slot in x];found=(ed.get('files') or {}).get(slot)
        put(R,i,bool(found) and not errs,'; '.join(errs) if errs else f'{slot}: {found}')
    try:
        _e8=pick(ex,'E8_*.xlsx') or root/'pipeline_raw/products_all.xlsx';_ed=df(_e8)
        _nreal=int(_ed.get('商品名称',pd.Series(dtype=str)).map(good).sum())
        if _nreal<1:put(R,8,False,'E8只有表头/字段说明，没有真实商品行')
    except Exception as _e:put(R,8,False,str(_e))
    put(R,10,not any('重复' in x for x in ei) and len(ed.get('hashes',{}))>=7,';'.join(x for x in ei if '重复' in x) or '核心文件哈希已逐对比较')
    def e3():
        p=pick(ex,'E3_*.csv') or pick(ex,'门店流量明细*.csv'); d=df(p)
        return p is not None and len(d)>0,f'{p} rows={len(d)}'
    attempt(R,3,e3)
    def ident():
        p=pick(ex,'E8_*.xlsx') or root/'pipeline_raw/products_all.xlsx';d=df(p);ids=[c for c in d if c in ('门店ID','门店id','店铺ID','商家ID')]
        if ids:
            vals={str(x).strip().removesuffix('.0') for c in ids for x in d[c] if good(x)}
            vals={x for x in vals if re.fullmatch(r'\d+',x)}
            return vals=={str(cfg['mt_id'])},f'E8全列门店ID={vals}'
        # No store ID in export: require hash-bound acquisition identity evidence, never filename-only.
        a=load(root/'e8_identity.json',{})
        return a.get('mt_id')==str(cfg['mt_id']) and a.get('sha256')==sha(p) and image_proof(pr,a.get('screenshot')), 'E8无ID列，须 e8_identity.json（mt_id、原始表sha256、本店选店截图）'
    attempt(R,9,ident)
    p9=pick(ex,'E9_*.csv') or pick(ex,'*服务分析*.csv')
    from wa08_rule_policy import e9_exempt as _e9x
    _e9ok,_e9note=(False,'') if p9 else _e9x(root,cfg['mt_id'])   # 有真实E9文件时仍按文件核，不走豁免
    attempt(R,11,lambda:(True,_e9note) if _e9ok else (len(df(p9))>0,f'E9 {p9}'+(f'；{_e9note}' if _e9note else '')))
    def e9():
        if _e9ok:return True,_e9note+'（无E9行可核门店ID；豁免仅限本店mt_id）'
        d=df(p9);c=next(c for c in d if c in ('门店ID','门店id','商家ID'));vals={str(x).removesuffix('.0') for x in d[c] if good(x)}
        return vals=={str(cfg['mt_id'])},f'所有行门店ID={vals}，须仅本店'
    attempt(R,12,e9)
    def e10():
        p=pick(ex,'*缺货*.csv')
        if p and len(df(p)):return True,str(p)
        p=pick(ex,'E10_后台无数据.txt') or pick(ex,'E10_NODATA.md');m=load(root/'nodata_evidence.json',{}).get('E10',{})
        return bool(p) and image_proof(pr,m.get('screenshot')),'E10页面非空：缺专用缺货明细表，不允许无数据豁免' if (root/'e10_status.json').exists() else 'E10无数据必须 nodata_evidence.json.E10.screenshot，不能只靠 config/e10_missing'
    attempt(R,13,e10)
    def index():
        p=ex/'export_index.md';s=p.read_text(encoding='utf-8');actual=[v for v in ed.get('files',{}).values() if v]
        absent=[v for v in actual if v not in s]
        cols=['页面','时间','文件','结果','旧表','页面读数','差异','只读']
        bad=[c for c in cols if c not in s]
        return not absent and not bad and str(cfg['mt_id']) in s, f'清单缺实际文件={absent}、字段={bad}'
    attempt(R,14,index)
    def promo():
        from wa08_rule_policy import promo_exempt
        if promo_exempt(root):return True,"后台无导出入口·按规则豁免（Suwa t242u）；不替代流水对账"
        ps=list((root/'exports2').glob('*.xlsx'))+list(root.glob(cfg.get('promo_glob','exports2/*.xlsx')))+list((root/'pipeline_raw').glob(cfg.get('promo_glob','exports2/*.xlsx')))
        if any(len(df(p)) for p in ps):
            # Suwa t181u placeholder: file exists with 「查不到，待更新」 is accepted as completed gate fill
            ph=load(root/'promo_placeholder_authorization.json',{}) or {}
            if not cfg.get('promo_real_xlsx_required') and ph.get('fill')=='查不到，待更新' and str(ph.get('mt_id'))==str(cfg.get('mt_id')):
                return True,f'推广流水占位「查不到，待更新」（Suwa t181u；xlsx={ps}）'
            return True,f'推广流水下载xlsx={ps}'
        return False,(f'真实推广流水XLSX未取得，现有文件={ps}；本店Suwa明确不替代，截图/占位/订单账单均不能使#15通过' if cfg.get('promo_real_xlsx_required') else f'推广流水下载xlsx={ps}（页面截图不能替代表格；缺则按Suwa填「查不到，待更新」占位）')
    attempt(R,15,promo)
    by=_load_page_items(str(pr/'page_reads.json')) if (pr/'page_reads.json').exists() else {}
    fields={'R1':['花费','余额','在投'],'R2':['待报名列表','进行中活动概览'],'R3':['待处理条数','类型','处理状态'],
        'R4':['低质','无法售卖','影响流量','明细口径'],'R5':['证照类型','到期日'],'R6':['起送价','配送费档','时段','恶劣天气','减配'],
        'R7':['营业时间段','置休'],'R8':['体验分','周期','分项'],'R9':['美团']}  # WA08·2026-11-09 Suwa：R9只查美团站内信；迷你橙/牵牛花不作诊断必需输入
    page_bad=[];proof_bad=[]
    for idx,rid in enumerate(fields,17):
        it=by.get(rid,{})
        st=it.get('status') or it.get('状态')
        no=st in ('无数据','后台无数据','任务执行无数据','未开通','页面无入口','平台无此入口')
        st_ok=st in ('已取','ok','OK','done') or (no and image_proof(pr,it.get('proof') or it.get('screenshot') or it.get('截图')))
        put(R,idx,st_ok,f'{rid}: 状态={st}; 客观无数据需真实图片文件')
        if no:
            if not image_proof(pr,it.get('proof') or it.get('screenshot') or it.get('截图')):proof_bad.append(rid)
        else:
            vals=it.get('values') or it.get('读数') or {}
            missing=[k for k in fields[rid] if k not in vals or (not good(vals[k]) and vals[k] not in (0,False,[])) or (rid!='R9' and not known_field(vals[k]))]
            if rid=='R7' and '置休' in missing:
                # Store-scoped explicit Suwa decision: accept an honest disclosure, never infer no rest.
                disclosure=load(root/'r7_disclosure_authorization.json',{}) or {}
                source=Path(disclosure.get('source_file') or '__missing__')
                proof=pr/(disclosure.get('screenshot') or '__missing__')
                authorized=(str(disclosure.get('mt_id'))==str(cfg.get('mt_id'))
                    and disclosure.get('approved_by')=='Suwa' and good(disclosure.get('authorization'))
                    and disclosure.get('value')=='页面未显示置休安排'
                    and vals.get('置休')=='页面未显示置休安排'
                    and disclosure.get('fact_confirmed_absent') is False
                    and source.is_file() and disclosure.get('source_sha256')==sha(source)
                    and ('页面未显示置休安排' in source.read_text(encoding='utf-8') or ('置休' in source.read_text(encoding='utf-8') and '页面未显示' in source.read_text(encoding='utf-8')))   # 2026-11-10 Suwa t322 原话为「如实写『页面未显示』」
                    and image_proof(pr,disclosure.get('screenshot'))
                    and disclosure.get('screenshot_sha256')==sha(proof))
                if authorized:missing.remove('置休')
            if missing:page_bad.append(f'{rid} 缺/未知结构化字段 {missing}')
    put(R,26,not page_bad,';'.join(page_bad) or 'R1–R9字段齐（置休仅在有本店Suwa明确决定+源哈希+原图时接受未显示披露，不推断无置休）；0/false/空已核列表允许')
    put(R,27,not proof_bad,';'.join(proof_bad) or '所有无数据类 proof 均为已解码图片')
    def inbox():
        vals=(by.get('R9') or {}).get('values') or {};bad=[]
        skip=load(root/'r9_inbox_skip.json',{}) or {}
        skip_ok=(isinstance(skip,dict) and str(skip.get('mt_id'))==str(cfg.get('mt_id'))
                 and skip.get('status') in ('本次跳过','跳过','confirmed_skip')
                 and isinstance((skip.get('authorization') or {}).get('suwa_ids'),list)
                 and bool((skip.get('authorization') or {}).get('suwa_ids')))
        skip_plats=set(skip.get('platforms') or []) if skip_ok else set()
        for platform in ('美团',):  # WA08·2026-11-09 Suwa：R9只查美团站内信
            if platform in skip_plats:
                continue
            it=vals.get(platform) or {}
            if not isinstance(it,dict) or it.get('status') not in ('已取','无数据','未开通','页面无入口','本次跳过') or not image_proof(pr,it.get('proof')) or not good(it.get('scanned_at')):bad.append(platform)
        return not bad,('美团站内信扫描凭证缺失='+','.join(bad) if bad else ('R9跳过授权 '+','.join(sorted(skip_plats)) if skip_plats else '美团站内信扫描凭证齐（Suwa 2026-11-09：R9只查美团）'))
    attempt(R,28,inbox)
    w=load(pr/'weather.json',{});daily=w.get('daily') or []
    put(R,29,w.get('status')=='已取' and isinstance(daily,list) and len(daily)>0,'weather.json状态与逐日数据')
    def weather():
        start=datetime.date.today();ds={str(d.get('date')):d for d in daily};need=[(start+datetime.timedelta(days=i)).isoformat() for i in range(7)]
        bad=[d for d in need if d not in ds or any(_num(ds[d].get(k)) is None for k in ('t_min','t_max','precip_mm'))]
        return not bad,f'未来连续7日（Asia/Shanghai）缺天气/温度/雨量={bad}'
    attempt(R,30,weather)
    act=Path(_find_activity_dir(str(root)) or root/'exports_activity');put(R,31,act.is_dir(),str(act))
    a3=pick(act,'A3_*.xlsx')
    def a1():
        rawfiles=list(act.glob('A1_*.xlsx'))+list(act.glob('A1_*.csv'))
        if not rawfiles:return False,'缺A1原始下载表；仅截图需另有逐款转录+来源对应，不能跳过字段核对'
        ongoing=df(a3,'进行中活动明细');bad=[]
        from wa08_rule_policy import official_date_exempt
        if len(ongoing) and '活动时间' in ongoing:
            ongoing=ongoing.copy()
            for idx,row in ongoing.iterrows():
                if len(re.findall(r'\d{4}-\d{2}-\d{2}',str(row.get('活动时间') or '')))<2 and official_date_exempt(root,row):ongoing.at[idx,'活动时间']='官方活动·后台不显示起止时间'
        aliases=[('活动名',['活动名','活动名称']),('类型',['活动类型']),('原价',['原价']),('活动价',['折后价','活动价']),('时间',['活动时间'])]
        for label,names in aliases:
            cs=[c for c in names if c in ongoing];
            if not cs:bad.append(label+'缺列');continue
            if ongoing[cs[0]].map(good).eq(False).any():bad.append(label+'缺值')
        if '活动时间' in ongoing:
            if not (ongoing['活动时间'].astype(str).str.count(r'\d{4}-\d{2}-\d{2}').ge(2) | ongoing['活动时间'].eq('官方活动·后台不显示起止时间')).all():bad.append('起止日期缺失')
        rawcount=sum(len(df(p)) for p in rawfiles)
        if len(ongoing)!=rawcount:bad.append(f'原表{rawcount} vs 进行中逐款表{len(ongoing)}')
        return bool(len(ongoing)) and not bad,';'.join(bad) or f'A1逐款字段齐，原表与归一明细{rawcount}行'
    attempt(R,33,a1)
    _raw_a1=list(act.glob('A1_*.xlsx'))+list(act.glob('A1_*.csv'))
    put(R,32,bool(_raw_a1) and all(p.stat().st_size>0 for p in _raw_a1),f'A1原始下载表 {len(_raw_a1)}份；逐款字段另外由#33检查')
    md=act/'A2_待报名活动规则.md';text=md.read_text(encoding='utf-8') if md.exists() else ''
    blocks=re.findall(r'^##\s*\d+\.\s*[^\n]*?ID\s*(\d+)\s*\n(.*?)(?=^##\s*\d+\.|\Z)',text,flags=re.S|re.M)
    m=re.search(r'待报名总数\s*[:：]\s*(\d+)',text);put(R,34,bool(m) and len(blocks)==int(m.group(1)),f'A2明细{len(blocks)} vs 声明{m.group(1) if m else "缺"}')
    def a2():
        bad=[];proofs=load(act/'A2_evidence.json',{})
        for aid,body in blocks:
            lists=list(act.glob(f'A2_{aid}_*.xlsx'))
            if not re.search(r'规则[^\n]*[:：].+',body):bad.append(aid+'缺规则/价格要求')
            if lists:
                raw=pd.read_excel(lists[0],header=1,dtype=str).fillna('')
                if not len(raw) or not {'UPC','报名价','活动价'}.issubset(raw.columns):bad.append(aid+'清单缺UPC/报名价/活动价')
            elif not image_proof(act,proofs.get(aid,{}).get('proof')):bad.append(aid+'无准入清单且缺客观无清单证明')
        return bool(blocks) and not bad,';'.join(bad) or '逐活动规则/价格/准入清单（或截图证明）齐'
    attempt(R,35,a2)
    def a3rows():
        bad=[];total=0
        for p in sorted(act.glob('A3_*.xlsx')):
            for sn in ('超值单品报价','待报名活动与报价'):
                d=df(p,sn);total+=len(d)
                for i,r in d.iterrows():
                    price=_num(r.get('建议活动价',r.get('建议报名价')))
                    if price is None and not good(r.get('原因')):bad.append(f'{p.name}/{sn}/{i+2}')
        return total>0 and not bad,f'A3报价/原因 {total}行，缺失={bad[:10]}'
    attempt(R,36,a3rows)
    def coverage():
        q=df(a3,'待报名活动与报价'); overview=df(a3,'待报名活动总览');cv=df(a3,'超值单品报价')
        qids={str(x).removesuffix('.0') for x in q.get('活动ID',[]) if good(x)};ids={a for a,b in blocks}
        bad=[]
        if ids!=qids:bad.append(f'活动ID缺{ids-qids}/多{qids-ids}')
        # Independently recompute all eligible UPC matches from each A2 list and E8.
        products=df(pick(ex,'E8_*.xlsx') or root/'pipeline_raw/products_all.xlsx');products=products[products['售卖状态']=='售卖中']
        store_bars=set(str(x).strip() for x in products['条形码(upc/ean等)'] if good(x))
        for aid,b in blocks:
            ps=list(act.glob(f'A2_{aid}_*.xlsx'))
            if not ps:continue
            sub=pd.read_excel(ps[0],header=1,dtype=str).fillna('');expected=set(sub['UPC']) & store_bars
            real={str(x).removesuffix('.0') for x in q.loc[q['活动ID'].astype(str).str.removesuffix('.0')==aid,'UPC'] if good(x)}
            expected={str(x).removesuffix('.0') for x in expected}
            if expected!=real:bad.append(f'{aid}:漏UPC{len(expected-real)} 多{len(real-expected)}')
        # Candidate universe is source confirm workbook; if absent, proof is incomplete (not self-comparison).
        universe=load(act/'candidate_universe.json',{})
        expected=set(universe.get('超值候选店内码',[]));actual={str(x).removesuffix('.0') for x in cv['店内码'] if good(x)}
        if expected:
            if actual!=expected:bad.append('独立候选全集与报价行不符')
        else:
            empty_ok=(universe.get('status')=='已核当前新候选为空' and universe.get('count')==0
                      and image_proof(root/'page_reads',universe.get('proof'))
                      and good(universe.get('source')) and good(universe.get('source_sha256')))
            source=Path(root)/str(universe.get('source') or '__missing__')
            empty_ok=empty_ok and source.is_file() and sha(source)==universe.get('source_sha256')
            # 2026-11-10 Suwa 17:12（#37）：本店已在折扣、本来符合超值条件的款列 A4「转超值候选」——状态只能是「候选待Suwa确认」，不算通过
            _a4m=load(act/'A4_manifest.json',{}) or {};_a4f=Path(str(_a4m.get('file') or '__missing__'))
            _a4ok=_a4f.is_file() and _a4f.parent.resolve()==act.resolve() and _a4m.get('sha256')==sha(_a4f) and _a4m.get('status')=='候选待Suwa确认'
            if _a4ok:bad.append(f"超值候选：{_a4f.name} 合格{_a4m.get('ok')}行/不进候选{_a4m.get('bad')}行，状态=候选待Suwa确认（Suwa确认前不算通过）")
            elif not empty_ok or actual:bad.append('缺独立候选全集或明确空集的有效来源/截图/哈希，或空集却出现报价')
        return not bad,';'.join(bad) or 'A2命中UPC全集、活动全集及超值确认候选逐行覆盖'
    attempt(R,37,coverage)
    put(R,41,ok and all(R[i]['status']=='PASS' for i in list(range(1,16))+list(range(17,38))),';'.join(issues) or 'E/R/W/A总门禁（新增逐项条件同受约束）')
    return R,detail

def workbook_contract(out):
    out=Path(out);it=out/'stage/single';fr=it
    books={};tables={};book_bad=[]
    for aud,base in [('single',it)]:
        ps=[p for p in base.rglob('*') if p.is_file() and p.suffix.lower() in ('.xlsx','.xls','.xlsm','.xlsb')]
        if len(ps)!=1:book_bad.append(aud+f'需仅1工作簿，现{len(ps)}');continue
        if ps[0].suffix.lower()!='.xlsx':book_bad.append(aud+'只允许标准xlsx');continue
        wb=pd.ExcelFile(ps[0]);books[aud]=ps[0]
        if wb.sheet_names!=NINE:book_bad.append(aud+'sheet集合/顺序不符九表')
        tables[aud]={s:df(ps[0],s) for s in wb.sheet_names}
    return books,tables,book_bad

def output_audit(R,root,out,cfg,rules=None):
    root=Path(root);out=Path(out);rules=Path(rules or DEFAULT_RULES);it=out/'stage/single';fr=it;rv=out/'review';evidence=out/'_internal_evidence'
    books,tables,book_bad=workbook_contract(out)
    nine_ok=not book_bad and len(books)==1
    discounts_bad=[];counts=[]
    for aud,t in tables.items():
        for sn in DISCOUNT_SHEETS:
            d=t.get(sn)
            if d is None:discounts_bad.append(f'{aud}/{sn}:缺表');continue
            missing=[c for c in ('原价','建议活动价','折扣','原因') if c not in d]
            if missing:discounts_bad.append(f'{aud}/{sn}:缺列{missing}');continue
            for i,r in d.iterrows():
                if str(r.get('是否组包'))=='是':
                    from wa08_rule_policy import bundle_quote_ok
                    if not bundle_quote_ok(root,r):discounts_bad.append(f'{aud}/{sn}/{i+2}:组包后台官方价核验失败')
                    continue
                z=str(r.get('折扣') or '').strip();o=_num(r.get('原价'));a=_num(r.get('建议活动价'))
                if z=='待补价、不报':
                    # WA08·2026-11-09 规则③：定价缺失如实「待补价、不报」，不得给价、不得可执行
                    if a is not None or str(r.get('可执行'))!='否' or '待补价' not in str(r.get('原因') or ''):discounts_bad.append(f'{aud}/{sn}/{i+2}:待补价行不得给价/可执行，且须写原因')
                    continue
                if not z.endswith('折') or o is None or o<=0 or a is None:discounts_bad.append(f'{aud}/{sn}/{i+2}:必须是逐款数值折扣，待查/不适用不能代替')
                if z!=zhe(o,a):discounts_bad.append(f'{aud}/{sn}/{i+2}:折扣算术不符 {z}')
                if aud=='single' and _num(r.get('参考供货价')) is None and str(r.get('备注') or '')!='成本价未查到，折扣照做':discounts_bad.append(f'{aud}/{sn}/{i+2}:无成本缺指定备注')
            if aud=='single' and '参考供货价' in d:
                counts.append((int(d['参考供货价'].map(lambda x:_num(x) is not None).sum()),len(d)))
    # Explicit pricing is hard checked. Newest DB loaded again to independently verify every numeric cost.
    def costs():
        cb=CostBasis(cfg.get('hot_db'));bad=[]
        for sn in DISCOUNT_SHEETS:
            d=tables.get('single',{}).get(sn)
            if d is None:return False,'九表缺失'
            for i,r in d.iterrows():
                if str(r.get('是否组包'))=='是':
                    from wa08_rule_policy import bundle_quote_ok
                    if not bundle_quote_ok(root,r):bad.append(f'{sn}/{i+2}:官方组包价错误')
                    continue
                expected,src,ret=cb.get(r.get('条形码'),r.get('商品名称',''),r.get('规格名称',''))
                actual=_num(r.get('参考供货价'))
                if expected!=actual:bad.append(f'{sn}/{i+2}:成本与最新库不一致')
                if str(r.get('成本依据') or '') not in (src,'不适用（活动级）'):bad.append(f'{sn}/{i+2}:成本来源不符')
        return not bad,';'.join(bad[:15]) or '最新热销库条码→ref_cost兜底逐行重算；无成本允许，指定备注；不按毛利拦活动'
    attempt(R,39,costs)
    # A3 claims are verified against actual per-sheet counts, not candidate executable flags.
    hits=scan(it,counts)
    put(R,38,nine_ok and not any('匹配声明' in x for x in hits),';'.join(x for x in hits if '匹配声明' in x) or (f'按表实算={counts}' if nine_ok else '九表未生成，匹配声明不可验证'))
    put(R,42,nine_ok and bool(list(it.rglob('*'))) and bool(list(fr.rglob('*'))) and not hits,';'.join(hits[:30]) or ('HTML/MD/TXT/CSV/XLSX/JSON/PDF全文扫描通过（提取失败也拦）' if nine_ok and bool(list(it.rglob('*'))) and bool(list(fr.rglob('*'))) else '实际九表/整套包产物未生成，不能把空扫描当通过'))
    sc=list(rv.glob('自检结果*.txt'));lines=sc[0].read_text(encoding='utf-8').splitlines() if sc else []
    fail=[l for l in lines if l.startswith('FAIL')];passed=[l for l in lines if l.startswith('PASS')]
    put(R,43,bool(passed) and not fail,';'.join(fail) or ('全部自检PASS' if passed else '缺有效自检文件'))
    # Profile checks are authoritative legacy semantic checks, now mandatory and blocking.
    def legacy(i,terms,all_terms=False):
        ls=[l for l in lines if any(t in l for t in terms)]
        ok=bool(ls) and all(l.startswith('PASS') for l in ls)
        put(R,i,ok,';'.join(ls) if ls else '缺自检项 '+str(terms))
    for i,terms in {44:['缺口包命名'],51:['关键数一致','0库存数一致'],54:['新品xlsx：','新品 xlsx'],56:['缺口表八字段'],60:['关键数一致','推广缺口已标或真实数','推广真实数'],65:['确认页＋微信回复'],66:['脚注「只建议'],67:['无纪律全文/脑图/脚本']}.items():legacy(i,terms)
    def textbase(base,pat):
        ps=list(base.glob(pat));return extract(ps[0]) if ps else ''
    dh_i=textbase(it,'*运营看板.html');dh_f=textbase(fr,'*运营看板.html');nh_i=textbase(it,'新品推荐*.html');nh_f=textbase(fr,'新品推荐*.html')
    put(R,45,all('店铺综合评分' in d and '货盘评分' in d for d in (dh_i,dh_f)),'整套包看板必须双评分（打zip前）')
    # WA08·2026-11-10（Suwa pt297u）：#46 加格式锁定——新品页/看板须与锁定样张结构/类名/LOGO/样式一致（stage 与 zip 内两处都比），不一致不出包
    def _fmt_lock():
        import zipfile
        from html_lock_wa08 import check_dir,check
        bad=[f'stage/{k}:{v}' for k,v in check_dir(it).items() if v]
        zs=sorted(out.glob('*.zip'))
        if not zs:bad.append('zip缺失，无法比对包内HTML')
        for z in zs:
            with zipfile.ZipFile(z) as Z:
                hs=[n for n in Z.namelist() if n.endswith('.html') and ('新品推荐' in n or '运营看板' in n)]
                if not any('新品推荐' in n for n in hs) or not any('运营看板' in n for n in hs):bad.append(f'{z.name}:包内缺新品页或看板')
                for n in hs:
                    v=check(Z.read(n).decode('utf-8'),'newprod' if '新品推荐' in n else 'dashboard')
                    if v:bad.append(f'{z.name}/{n}:{v}')
        return bad
    _fb=_fmt_lock()
    put(R,46,all(d and n and d!=n and '店铺综合评分' not in n for d,n in ((dh_i,nh_i),(dh_f,nh_f))) and not _fb,
        ('整套包新品页≠看板，且新品页无店铺综合评分；新品页/看板与锁定样张（泰安万达店 20261105 标准样张）结构/类名/LOGO/样式比对一致（stage＋zip）' if not _fb else '格式锁定不通过：'+'；'.join(map(str,_fb))[:1500]))
    def catalogue():
        m=load(root/'catalogue_provenance.json',{});bad=[]
        for k in ('hot_db','deku','sales_summary'):
            a=m.get(k,{})
            p=Path(a.get('file','__missing__'));date=a.get('取数日');row=a.get('行数')
            if not p.is_file() or not date or not isinstance(row,int) or row<=0:bad.append(k+'缺文件/取数日/行数');continue
            age=(datetime.date.today()-datetime.date.fromisoformat(date)).days
            if age>7 and a.get('状态')!='过期':bad.append(k+'超过7天未标过期')
            if p.name not in dh_i or date not in dh_i or str(row) not in dh_i:bad.append(k+'看板未写来源/日期/行数')
            if a.get('sha256')!=sha(p):bad.append(k+'哈希不符')
        return not bad,';'.join(bad) or '货盘/汇总/新库源文件、取数日、行数、过期标记齐'
    attempt(R,40,catalogue)
    def versions():
        md=rules/'01_纪律现行_WA08/执行纪律_全店通用_WA08.md';nm=rules/'01_纪律现行_WA08/named运营资料/执行纪律_全店通用_现行版.md'
        doc=rules/'01_纪律现行_WA08/新罗印象_执行纪律与改价铁律_全店通用_WA08.docx'
        from docx import Document
        ds='\n'.join(p.text for p in Document(doc).paragraphs)
        mism=[]
        named_doc=rules/'01_纪律现行_WA08/named运营资料/新罗印象_执行纪律与改价铁律_现行版.docx'
        if named_doc.read_bytes()!=doc.read_bytes():mism.append('named现行docx与权威WA08docx非同字节镜像')
        if md.read_bytes()!=nm.read_bytes():mism.append('md与named现行正文不相同')
        if '5.17' not in ds or '5.18' not in ds:mism.append('docx无5.17/5.18')
        if '九表' not in ds:mism.append('docx未同步已批准九表格式')
        mm=rules/'02_脑图_重点标注/执行纪律_WA08_现行_20261107.mm';ms=mm.read_text(encoding='utf-8')
        if not all(x in ms for x in ('WA08','2026-11-07','5.17','5.18')):mism.append('脑图版本/日期/条款不同步')
        read=(rules/'01_纪律现行_WA08/README.md').read_text(encoding='utf-8').splitlines()[0]
        if not all(x in read for x in ('WA08','2026-11-07')):mism.append('README版本日期不同步')
        lock=load(rules/'00_清单与版本锁定/版本三件套_机器锁定.json',{})
        if lock.get('version')!='WA08' or lock.get('定稿日期')!='2026-11-07' or lock.get('权威文件名')!=md.name:mism.append('缺三件套机器锁定或版本/日期/权威名不符')
        for p in (md,nm,doc,mm,named_doc):
            if (lock.get('sha256') or {}).get(str(p.relative_to(rules)))!=sha(p):mism.append(p.name+'锁定哈希缺失/不符')
        return not mism,';'.join(mism) or '版本、定稿日、权威文件名+内容hash一致'
    attempt(R,47,versions)
    flag=load(out/'delivery_policy.json',{})
    put(R,48,flag.get('external_delivery_disabled') is True and flag.get('franchisee_sent') is False and flag.get('requires_suwa_approval') is True,'只生成不外发：必须 delivery_policy.json 禁发标记；本地脚本无任何发送实现，不能约束独立聊天工具')
    s=pick(it,'00_给老板的摘要*');put(R,49,bool(s) and s.stat().st_size>50,f'摘要={s}')
    put(R,50,nine_ok and not discounts_bad,';'.join(book_bad+discounts_bad[:15]) or '单包仅一xlsx，九表顺序齐；4/5/9逐款价/折扣/无成本备注齐；A3映射4/5表')
    put(R,52,'货盘诊断' in dh_i and all(x in dh_i for x in ('货盘组成','热销覆盖','最缺品类','需补货')),'内部货盘诊断四卡组（不是只有货盘评分）')
    def restock():
        d=tables.get('single',{}).get(NINE[7]);
        if d is None:return False,'缺8_补货明细待执行'
        for c in ('库存','级别'):
            if c not in d:return False,'补货缺列'+c
        bad=[]
        for i,r in d.iterrows():
            st=_num(r.get('库存'));level=str(r.get('级别') or '')
            if st is None or (st==0 and '紧急' not in level) or (st is not None and 1<=st<=5 and '关注' not in level) or (st is not None and st>=999 and '待核' not in level):bad.append(i+2)
        return not bad,f'九表8补货列替代旧独立xlsx；0紧急/1–5关注/≥999待核行检查，异常{bad[:10]}'
    attempt(R,53,restock)
    # Approved 9-sheet supersedes separate 18-sheet xlsx: retain full diagnostic tables as JSON, outside Excel.
    def huopan():
        ps=list(it.rglob('*货盘诊断*.json'));sc=list(it.rglob('*货盘评分*.json'))
        if not ps or not sc:return False,'缺随包诊断事实数据／六维货盘评分JSON'
        data=load(ps[0],{});req=['①三态','①板块组成','①价格带×板块','①店内一级分类','①平台类目','②定位对比_板块','②定位对比_价格带','③热销覆盖_板块','③热销覆盖_明细','④最缺品类','④最缺细类','④需补货','④关注_最缺品类断货无销','④已下架_重新上架判定','缺口'];score=load(sc[0],{})
        clean=not any(k in data for k in ('阈值','②角色结构_内部参考'))
        if '待确认' in str(data.get('店型','')):
            clean=clean and not any(str(v).startswith(('偏多','偏少')) for k in ('②定位对比_板块','②定位对比_价格带','④最缺品类') for row in data.get(k,[])[1:] for v in row)
        return set(req)<=set(data) and clean and good(score.get('口径版本')) and len(score.get('维度',{}))==6,'诊断事实数据随包；方法组不随包；未确认定位不外显判定；六维得分齐'
    attempt(R,55,huopan)
    refs=list(it.glob('*依据名称引用说明.md'));rulefiles=list(it.glob('执行纪律*'))+list(it.glob('*.mm'))+list(it.glob('*.docx'))
    put(R,57,bool(refs) and not rulefiles,'整套包只引用依据名称，纪律正文/脑图/脚本留内部归档、不随包')
    def history():
        ps=list(evidence.glob('评分历史.json'));h=load(ps[0],[]) if ps else []
        if isinstance(h,dict):h=h.get('items',[])
        entries=[x for x in h if x.get('mt_id')==str(cfg['mt_id']) and x.get('date8')==str(cfg['date8'])]
        return len(entries)==1 and all(good(entries[0].get(k)) for k in ('口径版本','店铺综合评分','货盘评分','各项得分率')),'评分历史本期唯一且含版本/双分/得分率；仅全门禁通过后提交knowledge历史'
    attempt(R,58,history)
    # prepublication artifacts live in private transaction; published only after this gate and zip verification.
    pdf=list(it.glob('*运营看板.pdf'));png=list(rv.glob('*.png'));zz=list(out.glob('*.zip'))
    put(R,59,not list(it.rglob('*.pdf')) and bool(list(it.glob('*运营看板.html'))) and len(png)>=1 and len(zz)==1 and all(p.stat().st_size>1000 for p in png+zz),'Suwa t244u：无PDF，HTML／九板块Excel／MD＋审阅PNG／zip齐；仍须71项全PASS才发布')
    # Also validate actual delivered ninth-format new-product table, not only the pre-transform profile report.
    _npbad=[]
    for _aud in ('single',):
        _np=tables.get(_aud,{}).get(NINE[2])
        if _np is None or not len(_np) or '板块' not in _np:_npbad.append(_aud+'缺新品执行行/板块');continue
        _base_np=_np.loc[_np['分区'].astype(str).str.startswith('新品推荐')] if '分区' in _np else _np
        _bc=_base_np['板块'].value_counts().to_dict()
        _nps=(cfg.get('newprod') or {}).get('round_status')
        if _nps=='本轮未提供新品货盘':
            # WA08·2026-11-09 F：如实披露（单行、写明本轮未提供），不造数据、不让门禁卡死；旧候选不得出现在新品分区
            _disc=load(evidence/'newprod_round_status.json',{})
            if len(_base_np)!=1 or '本轮未提供新品货盘' not in str(_base_np.iloc[0].get('商品名称','')) or _disc.get('status')!='本轮未提供新品货盘':_npbad.append(_aud+'新品分区须仅一行如实披露「本轮未提供新品货盘」')
            elif '本轮未提供新品货盘' not in nh_i:_npbad.append(_aud+'新品页未写明本轮未提供新品货盘')
        elif _nps=='v1货盘新品推荐':
            # 2026-11-09 v2（Suwa pt294u）：超值单品区在前、常规补充在后；不与本店在售重复；超值区采购价≤20、无服饰/成人/其他、同品牌≤2；活动20款标本轮先报
            import newprod_v1_wa08 as _NV1
            from activity_wa08 import load_e8 as _le8g
            _e8g=_le8g(str(root))[0]
            _sv=_base_np.loc[_base_np['分区']==_NV1.P_SV];_sp=_base_np.loc[_base_np['分区']==_NV1.P_SUP]
            _exp,_=_NV1.eligible(cfg,_e8g)
            if len(_sv)!=len(_exp) or not len(_sv):_npbad.append(_aud+f'超值单品区{len(_sv)}≠合格{len(_exp)}')
            _ix=list(_base_np['分区']);_pos=lambda lab,f,d:f([i for i,x in enumerate(_ix) if x==lab],default=d)
            if _pos(_NV1.P_SV,max,-1)>_pos(_NV1.P_NEW,min,10**9) or _pos(_NV1.P_NEW,max,-1)>_pos(_NV1.P_SUP,min,10**9) or _pos(_NV1.P_SV,max,-1)>_pos(_NV1.P_SUP,min,10**9):_npbad.append(_aud+'顺序须为超值单品区→新品可用→常规补充')
            _nwp=_base_np.loc[_base_np['分区']==_NV1.P_NEW];_nwe,_=_NV1.new_items(cfg,_e8g)
            if len(_nwp)!=len(_nwe):_npbad.append(_aud+f'新品可用{len(_nwp)}≠核后{len(_nwe)}')
            _kb=pd.concat([_sv,_nwp])['品牌'].astype(str);_kb=_kb[~_kb.str.strip().str.lower().isin(_NV1.UNKNOWN_BRANDS)]
            if (_kb.map(_NV1._brand).value_counts()>int((cfg.get('sv_activity_pick') or {}).get('brand_max',2))).any():_npbad.append(_aud+'超值区＋新品可用同品牌>2')
            import difflib as _dl
            _nn=[_NV1._n(x) for x in _nwp['商品名称']]
            if any(_dl.SequenceMatcher(None,_NV1._n(y),x).ratio()>=0.6 for y in _sp['商品名称'] for x in _nn):_npbad.append(_aud+'常规补充与新品可用重复')
            _pk=cfg.get('sv_activity_pick') or {}
            if _sv['板块'].astype(str).isin(_pk.get('exclude_modules') or []).any():_npbad.append(_aud+'超值区含服饰/成人/其他')
            if any(_num(x) is not None and _num(x)>float(_pk.get('cost_max',20)) for x in _sv['参考供货价']):_npbad.append(_aud+'超值区采购价>20')
            from sv_pick_wa08 import first_report_unlisted as _fru
            _first_on=_fru(cfg)   # 5.19 默认关：本轮先报须为0
            if int(_sv['本轮先报超值'].astype(str).str.startswith('是').sum())!=(int(_pk.get('total',20)) if _first_on else 0):_npbad.append(_aud+'本轮先报标记数≠活动款数'+('' if _first_on else '（5.19已关先报，须为0）'))
            _s4=tables.get(_aud,{}).get(NINE[3]);_act=set(_s4.loc[_s4['区块']=='超值单品','条形码'].astype(str)) if _s4 is not None else set()
            if _first_on and set(_sv.loc[_sv['本轮先报超值'].astype(str).str.startswith('是'),'条形码'].astype(str))!=_act:_npbad.append(_aud+'本轮先报款与第4表活动款不一致')
            if not _first_on and _s4 is not None and len(_s4) and _s4['可执行'].astype(str).str.startswith('先上架').any():_npbad.append(_aud+'5.19已关先报，第4表仍有「先上架后报」行')
            _stb=set()
            for v in _e8g.get('条形码(upc/ean等)',[]):_stb.update(re.findall(r'\d{8,14}',str(v)))
            _allb=[b for b in list(_sv['条形码'].astype(str))+list(_nwp['条形码'].astype(str))+list(_sp['条形码'].astype(str)) if b not in ('无码待编','','nan')]
            if set(_allb)&_stb:_npbad.append(_aud+'新品含本店已在售条码')
            if len([b for b in _allb if b and b!='nan'])!=len({b for b in _allb if b and b!='nan'}):_npbad.append(_aud+'超值与补充重复')
            if 'v1' not in nh_i and '小新' not in nh_i:_npbad.append(_aud+'新品页未写明来源')
            if '本轮未提供新品货盘' in nh_i:_npbad.append(_aud+'新品页仍写本轮未提供')
        elif len(_bc)!=8 or any(not 20<=v<=30 for v in _bc.values()):_npbad.append(_aud+'八板块数量非20–30: '+str(_bc))
    # WA08 5.9（Suwa 2026-11-10 16:44 t323）：门店补充推荐／新品推荐命中进口一二线美妆品牌（含小样/旅行装）→ 不出包（并入#54，总数仍71）
    import brand_block_wa08 as _BBg
    _npbad.extend(_BBg.gate_tables(tables,NINE[2]))
    if _npbad:put(R,54,False,';'.join(_npbad))
    # legacy sheets replaced by approved nine; confirmation fields remain per row.
    confirm=[]
    for aud,t in tables.items():
        for sn,d in t.items():
            if not any('同意' in str(c) or '确认' in str(c) for c in d):confirm.append(aud+'/'+sn)
    put(R,61,nine_ok and not confirm,';'.join(book_bad+confirm) or '九表各有逐行确认栏；旧12sheet约定被用户03:40九表覆盖')
    # Extra replenishment/relist/new-product data embedded in nine table categories, no extra sheets.
    def embedded_huopan():
        a=load(evidence/'货盘执行建议.json',{});bad=[]
        if not a:return False,'缺内部货盘执行建议源JSON，不能只以sheet存在冒充清单覆盖'
        for aud in ('single',):
            n=tables.get(aud,{}).get(NINE[2],pd.DataFrame());r=tables.get(aud,{}).get(NINE[7],pd.DataFrame())
            _sup_label='新品推荐·常规补充' if (cfg.get('newprod') or {}).get('round_status')=='v1货盘新品推荐' else '货盘建议补充商品'
            for key,label in [('建议重新上架','建议重新上架'),('建议补充商品',_sup_label)]:
                actual=n.loc[n.get('分区',pd.Series(index=n.index,dtype=str))==label]
                expected=a.get(key,[])
                def pairs(rows):
                    def text(v):
                        t=str(v) if good(v) else ''
                        return _fr_clean_text(t)
                    return {(text(x.get('商品名称')),text(x.get('规格名称'))) for x in rows}
                if not expected or len(actual)!=len(expected) or pairs(actual.to_dict('records'))!=pairs(expected):bad.append(aud+label+'未逐款覆盖源清单')
            expected=len(a.get('建议补货',[]));hits=int(r.get('货盘补货原因',pd.Series(dtype=str)).map(good).sum())
            if not expected or hits!=expected:bad.append(aud+f'货盘补货覆盖{hits}/{expected}')
        return nine_ok and '货盘体检' in dh_f and not bad,';'.join(bad) or '九表3含新品/重新上架/补充商品分区，8逐款补货原因齐；与货盘源清单逐款核对'
    attempt(R,62,embedded_huopan)
    def rules_t271u():
        # WA08·2026-11-09：Suwa 11-08 八条定价规则 + 第4表拆列/数据来源/未达标缺口 逐行硬检查
        import pricing_wa08 as PR
        from activity_wa08 import SHEET4_REQUIRED
        d=tables.get('single',{}).get(NINE[3]);bad=[]
        if d is None:return False,'缺第4表'
        miss=[c for c in SHEET4_REQUIRED if c not in d]
        if miss:return False,f'第4表缺列{miss}'
        for c in ('数据来源',):
            for sn in (NINE[4],NINE[8]):
                t=tables.get('single',{}).get(sn)
                if t is not None and len(t) and c not in t:bad.append(f'{sn}缺{c}')
        for i,r in d.iterrows():
            blk=str(r.get('区块'));o=_num(r.get('原价'));a=_num(r.get('建议活动价'));cost=_num(r.get('参考供货价'))
            if str(r.get('折扣'))=='待补价、不报':continue
            z=(a/o*10) if (o and a is not None) else None
            _exe=str(r.get('可执行'))
            if blk=='超值单品' and (_exe=='是' or _exe.startswith('先上架后报')):
                if z is None or z>=3:bad.append(f'{i+2}:超值单品折扣须<3折')
                if cost is not None and 5<=cost<=10 and PR.NEG_MARGIN not in str(r.get('备注') or ''):bad.append(f'{i+2}:采购价5–10超值缺「会产生负毛利」')
                if '每单限购1件' not in str(r.get('每单限购')):bad.append(f'{i+2}:超值每单限购1')
                if not str(r.get('超值单品（申报价）') or '').startswith('¥') or str(r.get('单品活动折扣（折扣）') or '') not in ('','None','nan'):bad.append(f'{i+2}:超值/单品折扣两列混填')
            if blk=='单品活动折扣':
                if z is None or z<3:bad.append(f'{i+2}:单品折扣<3折应归超值')
                lim=str(r.get('每单限购'))
                if (round(z,2)<=5 and '限购1件' not in lim) or (round(z,2)>5 and '不限购' not in lim):bad.append(f'{i+2}:限购与折扣不符')
                if not str(r.get('单品活动折扣（折扣）') or '').endswith('折') or str(r.get('超值单品（申报价）') or '') not in ('','None','nan'):bad.append(f'{i+2}:超值/单品折扣两列混填')
            if blk in ('超值单品','单品活动折扣') and not good(r.get('数据来源')):bad.append(f'{i+2}:缺数据来源')
            if blk in ('超值单品','单品活动折扣') and not good(r.get('未达标缺口')):bad.append(f'{i+2}:缺未达标缺口')
            if blk in ('超值单品','单品活动折扣') and not good(r.get('7天调价校验')):bad.append(f'{i+2}:缺7天调价校验')
        n_sv=int(((d['区块']=='超值单品')&(d['可执行'].astype(str).eq('是')|d['可执行'].astype(str).str.startswith('先上架后报'))).sum()) if len(d) else 0
        _pk=(cfg or {}).get('sv_activity_pick')
        if _pk:
            # 正式口径：活动区精选名额/品类/排除项逐行复核；活动区不得出现「待确认」
            _sv=d.loc[d['区块']=='超值单品']
            _q=_pk.get('quota') or {}
            for _m,_n in _q.items():
                if int((_sv['板块'].astype(str)==_m).sum())>_n:bad.append(f'活动区{_m}超名额{_n}')
            if len(_sv)>int(_pk.get('total',20)):bad.append('活动区超总数')
            if _sv['板块'].astype(str).isin(_pk.get('exclude_modules') or []).any():bad.append('活动区含服饰/成人/其他')
            if any('待确认' in str(x) for x in _sv.astype(str).values.ravel()):bad.append('活动区出现「待确认」')
            if any(_num(x) is not None and _num(x)>float(_pk.get('cost_max',20)) for x in _sv['参考供货价']):bad.append('活动区采购价超上限')
            if not _sv['超值单品（申报价）'].astype(str).str.contains('建议，待Suwa定').all():bad.append('活动区申报价未标建议，待Suwa定')
        if n_sv>PR.SV_CAP:bad.append(f'超值池{n_sv}>100')
        # WA08·5.19（Suwa 2026-11-10 02:00）：待执行改价/报名行必须是本店在售且库存>0；本店未有的新品只能「仅采购推荐，上架有货后再报」
        from stock_gate_wa08 import check_nine as _sg
        from activity_wa08 import load_e8 as _le8g
        try:_e8g,_=_le8g(str(root))
        except Exception as _x:_e8g=None;bad.insert(0,f'5.19:读不到本店商品表，无法核在售/库存（{_x}）')
        if _e8g is not None:
            _sb=_sg(tables.get('single',{}),_e8g)
            if _sb:bad.insert(0,f'5.19在售有货门禁{len(_sb)}行不通过：'+'；'.join(_sb[:6]))
        return nine_ok and not discounts_bad and not bad,';'.join(bad[:15]) or f'八条定价规则逐行核验通过；第4表区块分列/数据来源/未达标缺口/限购/7天调价列齐（超值可报{n_sv}）；5.19 第3/4/5/9表待执行行均为本店在售且库存>0、本店未有新品仅采购推荐'
    attempt(R,63,rules_t271u)
    def why():
        bad=[]
        for aud,t in tables.items():
            for sn,d in t.items():
                cs=[c for c in d if any(k in str(c) for k in ('原因','为什么','建议','待执行动作','推荐理由','备注','风险项'))]
                if not cs:bad.append(aud+'/'+sn+'缺为什么改/动作列')
                elif len(d) and d[cs].apply(lambda r:any(good(x) for x in r),axis=1).eq(False).any():bad.append(aud+'/'+sn+'原因全空行')
        return nine_ok and '为什么' in dh_f and not bad,';'.join(bad) or '每表每行有原因/动作；加盟商看板有为什么和本店数据'
    attempt(R,64,why)
    sys.path.insert(0,str(HERE/'wa07'));from scan_franchisee_wa08 import scan as fscan
    fh=fscan(fr)
    put(R,68,not fh,';'.join(fh[:20]) or '加盟商所有文本/xlsx/PDF防蒸馏扫描0命中')
    put(R,69,nine_ok and not fh,';'.join(fh[:20]) or '仅脱内部打分法子/规则；供货价、来源、供应商、他店数据可公开')
    put(R,70,nine_ok and not any('提取失败' in x for x in fh) and not any(any(w in x for w in ('权重','阈值','满分','公式','内部口径','分档','封顶')) for x in fh),';'.join(fh[:20]) or '评分块无权重/阈值/档位分界/公式')
    # differences must be explicit in deliverable, not merely an input JSON written by checker.
    def diffs():
        ck=load(out/'inputs/exports_check.json',{});diffs=ck.get('diffs');
        if not isinstance(diffs,list):return False,'缺exports_check.json.diffs'
        bad=[]
        for d in diffs:
            if not all(k in d for k in ('项目','页面值','表格值')):bad.append(str(d));continue
            if str(d['项目']) not in dh_i or '以表格为准' not in dh_i:bad.append(str(d['项目']))
        return not bad,'未入看板的表页差异='+str(bad)
    attempt(R,16,diffs)
    precheck=all(R[i]['status']=='PASS' for i in range(1,71))
    # WA08·2026-11-09 按5.18（t265u）对齐代码：#71 改为「按需送审」策略项。仅 Suwa 本人明确指定送审本文件时才要求西厂PASS；
    # 未指定＝不送、不伪造审核，70项全过即可出正式包交 Suwa。
    if not precheck:put(R,71,False,'原70项未全部通过，不出包')
    else:attempt(R,71,lambda:xichang_policy(out))
    return R

def audit(root,out,cfg,rules=None,phase='all'):
    R,detail=input_audit(root,cfg)
    if phase!='inputs':R=output_audit(R,root,out,cfg,rules)
    required=list(range(1,16))+list(range(17,38))+[41] if phase=='inputs' else list(range(1,72))
    ok=all(R[i]['status']=='PASS' for i in required)
    return {'ok':ok,'phase':phase,'required':required,'passed':sum(R[i]['status']=='PASS' for i in required),'total':len(required),'items':[R[i] for i in range(1,72)],'base_gate':detail}

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--config',required=True);p.add_argument('--out');p.add_argument('--root');p.add_argument('--rules');p.add_argument('--phase',default='all',choices=['inputs','all']);p.add_argument('--json-out')
    a=p.parse_args();c=load(a.config,{});root=a.root or (str(Path(c['raw']).parent) if Path(c['raw']).name=='pipeline_raw' else c['raw'])
    r=audit(root,a.out or c['out'],c,a.rules,a.phase)
    if a.json_out:Path(a.json_out).write_text(json.dumps(r,ensure_ascii=False,indent=1,default=str),encoding='utf-8')
    print(f'WA08 {r["phase"]} {r["passed"]}/{r["total"]} '+('PASS' if r['ok'] else 'FAIL'))
    for it in r['items']:
        if it['id'] in r['required']:print(f'#{it["id"]} {it["status"]} {it["detail"]}')
    sys.exit(0 if r['ok'] else 2)
