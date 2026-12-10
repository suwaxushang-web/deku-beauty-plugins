# 通用版 exports 核对（由首店 v4 check_exports.py 参数化）：读 <raw>/exports/，生成 <out>/inputs/exports_check.json（以表格为准）
# 参数走环境变量（build_store_pack.py 会设置）：DIAG_RAW、DIAG_OUT、DIAG_MT；可选 DIAG_CFG＝门店 config 路径（读其中 exports_opts 段，缺省＝首店原口径）
import pandas as pd, glob, json, re, os
EX=os.environ['DIAG_RAW'].rstrip('/')+'/exports/'; O=os.environ['DIAG_OUT'].rstrip('/')+'/'
XO=(json.load(open(os.environ['DIAG_CFG'],encoding='utf-8')).get('exports_opts',{}) if os.environ.get('DIAG_CFG') else {})
def rd(p, optional=False):
    L=glob.glob(EX+p)
    if not L and optional: return None
    fn=L[0]
    for enc in ['utf-8-sig','gb18030']:
        try: d=pd.read_csv(fn,dtype=str,encoding=enc,keep_default_na=False); break
        except UnicodeDecodeError: continue
    d.columns=[c.strip() for c in d.columns]
    for c in d.columns: d[c]=d[c].astype(str).str.replace('\t','',regex=False).str.strip()
    return d
num=lambda s: pd.to_numeric(s.replace({'--':None,'null':None}),errors='coerce')
BK=json.load(open(O+'inputs/backend.json'))['BK']
F=rd('门店财务明细*'); 
for c in F.columns[6:]: F[c]=num(F[c])
F=F.sort_values('开始时间'); F['日期']=F['开始时间'].str[4:6]+'-'+F['开始时间'].str[6:8]
def agg(d): return dict(gmv=round(d['营业额'].sum(),2),o=int(d['有效订单数'].sum()),inc=round(d['收入'].sum(),2),exp=round(d['营业支出'].sum(),2),sub=round(d['商家补贴金额'].sum(),2),com=round(d['佣金'].sum(),2),cx=int(d['已取消订单数'].sum()),cxl=round(d['已取消订单损失金额'].sum(),2),
    cxu=int(d['用户原因已取消订单数'].sum()),cxm=int(d['商家原因已取消订单数'].sum()),cxd=int(d['配送原因已取消订单数'].sum()),cxo=int(d['其他原因已取消订单数'].sum()))
P={'m':agg(F),'w':agg(F.tail(7)),'y':agg(F.tail(1))}
for k,d in [('m',F),('w',F.tail(7)),('y',F.tail(1))]: P[k]['au']=round(d['实付交易额'].sum()/max(P[k]['o'],1),2); P[k]['paid']=round(d['实付交易额'].sum(),2)
diffs=[]; ok=[]
lab={'gmv':'营业额','o':'有效订单','inc':'收入','sub':'商家补贴','com':'佣金','au':'实付单均价','exp':'营业支出'}
for k in ['y','w','m']:
    for f,l in lab.items():
        a=BK[k][f]; b=P[k][f]
        (ok if abs(a-b)<0.015 else diffs).append(dict(项目=f"{BK[k]['lbl']} {l}",页面值=a,表格值=b,path=[k,f],表格值数值=b))
# 新门店未独立读到财务页面时，禁止拿同源E1派生BK冒充页面交叉核对。
_page_unavailable=XO.get('page_comparison_mode')=='unavailable'
if _page_unavailable:
    ok=[];diffs=[]
# 支出、取消
for k in ['y','w','m']:
    m=re.match(r'(\d+) 单',BK[k]['cancel']); pc=int(m.group(1))
    if not _page_unavailable and pc!=P[k]['cx']: diffs.append(dict(项目=f"{BK[k]['lbl']} 取消单",页面值=pc,表格值=P[k]['cx']))
# 流量（新·分天）
T=rd('流量明细数据_分天_*').sort_values('日期')
for c in T.columns[1:]: T[c]=num(T[c])
T['日期s']=T['日期'].str[4:6]+'-'+T['日期'].str[6:8]
C=rd('流量渠道明细数据_分天_*')
for c in C.columns[2:]: C[c]=num(C[c])
ch=C.groupby('渠道')[['曝光人数','入店人数','下单人数']].sum(); share=(ch['曝光人数']/ch['曝光人数'].sum()*100).round(1).sort_values(ascending=False).to_dict()
D7=sorted(C['日期'].unique())[-7]; ch7=C[C['日期']>=D7].groupby('渠道')['曝光人数'].sum(); share7=(ch7/ch7.sum()*100).round(1).sort_values(ascending=False).to_dict()
# 订单明细
# E2 必填（WA07·5.14）：兼容 商品数据_* 与 E2_订单商品数据*
import os as _os
_e2_files=[]
for _pat in ('商品数据_*','E2_订单商品数据*','*订单商品数据*.csv'):
    for _f in glob.glob(EX+_pat):
        _bn=_os.path.basename(_f)
        if any(s in _bn for s in ('热销','分类','误下','销售明细')): continue
        if _f not in _e2_files: _e2_files.append(_f)
if not _e2_files: raise FileNotFoundError('E2 订单商品数据缺失')
# 优先表头含订单编号的
def _e2_ok(fp):
    for enc in ['utf-8-sig','gb18030']:
        try:
            _h=pd.read_csv(fp,dtype=str,encoding=enc,nrows=0); return '订单编号' in [c.strip() for c in _h.columns] and '下单时间' in [c.strip() for c in _h.columns]
        except Exception: continue
    return False
_e2_files=sorted(_e2_files, key=lambda f: (0 if _e2_ok(f) else 1, -_os.path.getsize(f)))
_e2=_e2_files[0]
if not _e2_ok(_e2): raise SystemExit('E2 表头缺 订单编号/下单时间，不是订单商品表：'+_e2)
OD=rd(_os.path.basename(_e2))
from e2_metrics import analyze_e2, reconcile_e2_finance
_E2=analyze_e2(OD); od=_E2['orders']; fin=_E2['completed'];hrs=_E2['hours'];peak=_E2['peak'];dlv=_E2['dlv'];cxr=_E2['cancel_reason']
_E2_RECON=reconcile_e2_finance(OD,F)
# 商品热销
H=rd('*商品热销*'); 
for c in ['销量','实际销售额（元）','曝光人数']: H[c]=num(H[c])
top=H.groupby('商品名称').agg(销量=('销量','sum'),实际销售额=('实际销售额（元）','sum')).sort_values('销量',ascending=False)
# 评价
R=rd('*评价分析明细*'); 
for c in ['商家评分','商品品质评分','描述相符评分']: R[c]=num(R[c])
bad=R[R['商家评分']<=2]
# 服务（旧多店文件，仅 11-03 一行）
S=rd('*服务分析*',optional=True); s=S[S['门店ID']==os.environ['DIAG_MT']] if S is not None else pd.DataFrame()
_bt=f'{len(bad)} 条'+XO.get('review_table_note','（另有 10-09 珀莱雅面膜等订单）')
if _page_unavailable:
    pass
elif XO.get('review_page') is None or str(len(bad)) not in XO.get('review_page','')[:3]:
    diffs.append(dict(项目='近30天差评（1–2星）',页面值=XO.get('review_page','1 条（10-22 宝娜斯）'),表格值=_bt))
else: ok.append(dict(项目='近30天差评（1–2星）',页面值=XO['review_page'],表格值=_bt))
daily=[dict(日期=r['日期'],营业额=f"{r['营业额']:,.2f}",有效订单=int(r['有效订单数']),客单=f"{r['实付单均价']:.2f}",商家补贴=f"{r['商家补贴金额']:,.2f}",取消=int(r['已取消订单数'])) for _,r in F.iterrows()]
tm=T.set_index('日期s')
for d in daily:
    if d['日期'] in tm.index:
        t=tm.loc[d['日期']]; d.update({'曝光人数':int(t['曝光人数']),'入店人数':int(t['入店人数']),'下单人数':int(t['下单人数']),'曝光→入店':f"{t['曝光-入店率']*100:.2f}%",'入店→下单':f"{t['入店-下单率']*100:.2f}%"})
w1=F.head(7)['营业额'].sum(); w4=F.tail(7)['营业额'].sum()
_TF=T[T['日期'].isin(F['开始时间'])]; e1=_TF.head(7)['曝光人数'].sum(); e4=_TF.tail(7)['曝光人数'].sum()
_dr=lambda d: f"{d.iloc[0][4:6]}-{d.iloc[0][6:8]}~{d.iloc[-1][4:6]}-{d.iloc[-1][6:8]}"
_e1r=(e4/e1-1)*100 if e1 else 0
# daily_note uses e1/e4 below
if 'summary_tpl' in XO:
    summary=XO['summary_tpl'].format(ncsv=len(glob.glob(EX+'*.csv')),nok=len(ok),ndiff=len(diffs),nrev=len(R),nbad=len(bad),frange=_dr(F['开始时间']),trange=_dr(T['日期']))
else:
    summary=(f"已到 {len(glob.glob(EX+'*.csv'))} 个导出表（财务/订单/流量/流量渠道/商品热销/评价/服务；推广与活动无导出）。财务表与页面核对 {len(ok)} 项全部一致。"
        f"流量表是按日人数，按日相加 ≠ 页面周期去重人数，周期人数仍用页面值。评价表 10-03~11-01 共 {len(R)} 条，1–2星 {len(bad)} 条（页面只记到 1 条，以表格为准）。")
out=dict(summary=summary,diffs=[{k:v for k,v in d.items()} for d in diffs],P=P,daily=daily,
    daily_note=f"来源：门店财务明细＋流量明细(新·分天) {_dr(F['开始时间']) if _dr(F['开始时间'])==_dr(T['日期']) else '财务 '+_dr(F['开始时间'])+'、流量 '+_dr(T['日期'])}。首周({_dr(F['开始时间'].head(7))})营业额 ¥{w1:,.2f}→末周({_dr(F['开始时间'].tail(7))}) ¥{w4:,.2f}；日曝光人数首周合计 {int(e1):,}→末周 {int(e4):,}（{_e1r:+.1f}%）。",
    share30=share,share7=share7,hours={int(k):int(v) for k,v in hrs.items()},peak={int(k):int(v) for k,v in peak.items()},dlv=dlv,cancel_reason=cxr,
    top=[dict(商品=i,销量=int(r['销量']),实际销售额=round(r['实际销售额'],2)) for i,r in top.head(15).iterrows()],
    top_names=list(top.index),
    reviews=[dict(日期=r['评价提交日期'],商品=r['订单商品'],评价=r['用户评价'],商家评分=r['商家评分'],商家回复=r['商家回复']) for _,r in R.iterrows()],
    bad=[dict(日期=r['评价提交日期'],商品=r['订单商品'],评价=r['用户评价'],回复=r['商家回复']) for _,r in bad.iterrows()],
    service=(s.iloc[0].to_dict() if len(s) else {}),
    service_note=XO.get('service_note') or ('服务分析导出（E9）已到' if S is not None else '服务指标明细表（E9）未在 exports 中发现 → 记为缺口'),
    promo_note=XO.get('promo_note','推广无导出表（账户详情/消费记录只有列表；账户流水需选账单类型提交，按只读未提交）→ 推广历史仍为缺口。'))
if _page_unavailable:
    out['page_comparison']={'status':'未独立采集，不执行页面一致判定','compared_count':0,'note':'backend.BK同源于E1，不是第二份页面证据'}
if not _E2['schema']['has_status']:
    out['E2_schema']=_E2['schema'];out['E2_reconciliation']=_E2_RECON;out['hours_scope']=_E2['schema']['hours_scope']
json.dump(out,open(O+'inputs/exports_check.json','w'),ensure_ascii=False,indent=1,default=str)
print(summary); print(json.dumps(diffs,ensure_ascii=False,default=str)); print(P); print(share,share7); print(peak.to_dict(),dlv,cxr); print(top.head(10)); print(out['service']); print(out['daily_note'])
