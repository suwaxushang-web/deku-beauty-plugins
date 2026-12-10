# 通用版 推广账户流水核对（由首店 v4 check_promo.py 参数化；环境变量 DIAG_RAW/DIAG_OUT/DIAG_MT）：读 <raw>/exports2/*.xlsx（文件名写「订单」，实为账户流水：余额流水＋推广费流水）
# 生成 inputs/promo_check.json；推广扣款按扣款日记账，每天凌晨扣前一天 → 消耗日＝扣款日−1
import pandas as pd, glob, json, numpy as np, datetime as dt, warnings
warnings.filterwarnings('ignore')
import os, re
# 可选 DIAG_CFG：门店 config；promo_glob（推广流水位置，缺省 exports2/*.xlsx）；page_reads（推广页读数，近7日/近30日；缺省＝首店原值）
CF=json.load(open(os.environ['DIAG_CFG'],encoding='utf-8')) if os.environ.get('DIAG_CFG') else {}
O=os.environ['DIAG_OUT'].rstrip('/')+'/'; F=glob.glob(os.environ['DIAG_RAW'].rstrip('/')+'/'+CF.get('promo_glob','exports2/*.xlsx')); assert len(F)==1,F; F=F[0]
GP=(json.load(open(O+'inputs/'+CF['page_reads'],encoding='utf-8')).get('推广') if CF.get('page_reads') and os.path.exists(O+'inputs/'+CF.get('page_reads','')) else None)
MTID=os.environ['DIAG_MT']
pf=pd.read_excel(F,sheet_name='推广费流水',dtype={'门店id':str,'交易号':str}); bf=pd.read_excel(F,sheet_name='余额流水',dtype={'门店id':str,'交易号':str})
assert set(pf['门店id'])=={MTID} and set(bf['门店id'])=={MTID}
pf['ts']=pd.to_datetime(pf['日期']); bf['ts']=pd.to_datetime(bf['日期'])
ded=pf[pf['类型']=='推广订单扣款'].copy(); rc=pf[pf['类型']=='推广账户自动充值'].copy(); mrc=pf[pf['类型']=='推广账户充值'].copy()
ded['消耗日']=(ded['ts'].dt.normalize()-pd.Timedelta(days=1)).dt.strftime('%m-%d'); ded['花费']=-ded['金额(元)']
assert ded['消耗日'].is_unique
EX=json.load(open(O+'inputs/exports_check.json'))
D=pd.DataFrame(EX['daily']); D['营业额n']=D['营业额'].str.replace(',','').astype(float)
D=D.merge(ded[['消耗日','花费','现有余额']].rename(columns={'消耗日':'日期','现有余额':'扣后余额'}),on='日期',how='left')
D['花费占营业额']=(D['花费']/D['营业额n']*100).round(1)
D['每元花费营业额']=(D['营业额n']/D['花费']).round(1)
W=[]; n=len(D); SL=[]; a=0; k=1
while a+7<=n-7: SL.append((a,a+7,f"第{k}周 {D.iloc[a]['日期']}~{D.iloc[a+6]['日期']}")); a+=7; k+=1
if a<n-7: SL.append((a,n-7,(f"{D.iloc[a]['日期']}~{D.iloc[n-8]['日期']}" if n-7-a>1 else D.iloc[a]['日期'])+f"（{n-7-a}天）"))
SL.append((n-7,n,f"近7日 {D.iloc[n-7]['日期']}~{D.iloc[n-1]['日期']}"))
for a,b,lbl in SL:
    x=D.iloc[a:b]; W.append(dict(周期=lbl,天数=len(x),推广花费=round(x['花费'].sum(),2),日均花费=round(x['花费'].mean(),2),营业额=round(x['营业额n'].sum(),2),有效订单=int(x['有效订单'].sum()),曝光人数=int(x['曝光人数'].sum()),入店人数=int(x['入店人数'].sum()),花费占营业额=f"{x['花费'].sum()/x['营业额n'].sum()*100:.1f}%",每元花费营业额=round(x['营业额n'].sum()/x['花费'].sum(),1)))
s30=round(ded['花费'].sum(),2); s7=round(D.tail(7)['花费'].sum(),2); NDAY=int(ded['消耗日'].nunique())
DR=f"{ded['消耗日'].min()}~{ded['消耗日'].max()}"; FR=f"{ded['ts'].min():%m-%d}~{ded['ts'].max():%m-%d}"
if GP:
    PAGE=dict(w=dict(lbl='近7日',**{k:GP['近7日'][k] for k in ['花费','曝光','进店','进店率']}),m=dict(lbl=f"近30日（页面 {GP['近30日']['区间'].replace('–','~')}）",**{k:GP['近30日'][k] for k in ['花费','曝光','进店','进店率']}))
    PAGE['w']['区间']=GP['近7日']['区间'].replace('–','~'); PAGE['m']['区间']=GP['近30日']['区间'].replace('–','~')
else:
    PAGE=dict(w=dict(lbl='近7日',花费=559.95,曝光=5910,进店=370,进店率='6.26%',区间='10.26~11.02'),m=dict(lbl='近30日（页面 10.03~11.02）',花费=3051.19,曝光=35289,进店=2281,进店率='6.46%',区间='10.03~11.02'))
P7,P30=PAGE['w']['花费'],PAGE['m']['花费']
corr_e=round(np.corrcoef(D['花费'],D['曝光人数'])[0,1],2); corr_g=round(np.corrcoef(D['花费'],D['营业额n'])[0,1],2); corr_o=round(np.corrcoef(D['花费'],D['有效订单'])[0,1],2)
# 余额流水＝结算账单打款与提现（非推广），三天一结
bills=bf[bf['类型'].str.contains('账单')]; bsum=round(bills['金额(元)'].sum(),2)
low=pf[(pf['类型']=='推广订单扣款')&(pf['现有余额']<30)]
rcd=rc.assign(t=rc['ts'].dt.strftime('%m-%d %H:%M'))
first=D.head(7); last=D.tail(7)
out=dict(
 file=F.split('/')[-1], range=f"推广费流水扣款 {FR}（对应消耗日 {DR}，{NDAY} 天）；余额流水 {bf['ts'].min():%m-%d}~{bf['ts'].max():%m-%d}",
 page=PAGE, table=dict(s30=s30,s7=s7,d30=round(s30/NDAY,2),d7=round(s7/7,2),ndays=NDAY,drange=DR,max=dict(日期=D.loc[D['花费'].idxmax(),'日期'],花费=float(D['花费'].max())),min=dict(日期=D.loc[D['花费'].idxmin(),'日期'],花费=float(D['花费'].min()))),
 diffs=[dict(项目='推广近7日花费',页面值=f"{P7}（页面标 {PAGE['w']['区间']}）",表格值=f"{s7:,.2f}（消耗日 {D.iloc[-7]['日期']}~{D.iloc[-1]['日期']}，7天）",差异=('一致' if abs(s7-P7)<0.01 else f'{s7-P7:+.2f}')),
        dict(项目='推广近30日花费',页面值=f"{P30:,.2f}（{PAGE['m']['区间']}，31天）",表格值=f'{s30:,.2f}（{DR}，{NDAY}天）',差异=(f"一致（页面标 {PAGE['m']['区间']}，流水消耗日 {DR}，金额相同）" if abs(s30-P30)<0.01 else f"{s30-P30:+.2f}（页面区间与流水消耗日不同；以表格为准）"))],
 recharge=dict(次数=len(rc),合计=float(rc['金额(元)'].sum()),时间=rcd['t'].tolist(),日间=int((rc['ts'].dt.hour>=8).sum()),金额=sorted(set(float(x) for x in rc['金额(元)'])),
               手动充值=[dict(时间=r['ts'].strftime('%m-%d %H:%M'),金额=float(r['金额(元)'])) for _,r in mrc.iterrows()]),
 low_bal=[dict(扣款=r['ts'].strftime('%m-%d %H:%M'),扣后余额=float(r['现有余额'])) for _,r in low.iterrows()],
 corr=dict(花费_曝光人数=corr_e,花费_营业额=corr_g,花费_订单=corr_o),
 weeks=W,
 daily=[dict(日期=r['日期'],推广花费=f"{r['花费']:.2f}",营业额=r['营业额'],有效订单=int(r['有效订单']),曝光人数=int(r['曝光人数']),入店人数=int(r['入店人数']),花费占营业额=f"{r['花费占营业额']}%",每元花费营业额=r['每元花费营业额']) for _,r in D.iterrows()],
 eff=dict(roas30=round(sum(D['营业额n'])/D['花费'].sum(),1),ratio30=f"{D['花费'].sum()/sum(D['营业额n'])*100:.1f}%",roas7=round(last['营业额n'].sum()/s7,1),ratio7=f"{s7/last['营业额n'].sum()*100:.1f}%",
          cpc30=round(P30/PAGE['m']['进店'],2),cpc7=round(P7/PAGE['w']['进店'],2),cpm30=round(P30/PAGE['m']['曝光']*1000,1),cpm7=round(P7/PAGE['w']['曝光']*1000,1),
          w1_spend=round(first['花费'].sum(),2),w4_spend=s7,w1_gmv=round(first['营业额n'].sum(),2),w4_gmv=round(last['营业额n'].sum(),2),w1_exp=int(first['曝光人数'].sum()),w4_exp=int(last['曝光人数'].sum())),
 bills=dict(笔数=len(bills),合计=bsum,说明='余额流水＝结算账单（每3天一结）入账后即提现，余额归0；与推广无关，仅作收入核对'),
)
e=out['eff']; out['note']=(f"推广一直在投：流水 {NDAY} 天花费 ¥{s30:,.2f}（日均 ¥{s30/NDAY:.1f}），近7日 ¥{s7:,.2f}（日均 ¥{s7/7:.1f}）；首周花费 ¥{e['w1_spend']:,.2f}→近7日 ¥{s7:,.2f}（{(s7/e['w1_spend']-1)*100:+.1f}%），同期营业额 ¥{e['w1_gmv']:,.2f}→¥{e['w4_gmv']:,.2f}（{(e['w4_gmv']/e['w1_gmv']-1)*100:+.1f}%）、日曝光人数合计 {e['w1_exp']:,}→{e['w4_exp']:,}（{(e['w4_exp']/e['w1_exp']-1)*100:+.1f}%）。"
  f"按日相关系数：花费与曝光人数 {corr_e}、与营业额 {corr_g}、与订单 {corr_o}。每日预算 ¥{(GP or {}).get('日预算',600)} 实际只花约 ¥{s30/NDAY:.0f}（约 {s30/NDAY/(GP or {}).get('日预算',600)*100:.0f}%），预算不是瓶颈；自动充值 {NDAY} 天触发 {len(rc)} 次（{re.sub('^已开（|^已开启（|）$','',(GP or {}).get('自动充值','已开（低于¥10充¥200）'))}），其中 {out['recharge']['日间']} 次在白天/晚高峰前后。")
json.dump(out,open(O+'inputs/promo_check.json','w'),ensure_ascii=False,indent=1,default=str)
print(json.dumps({k:out[k] for k in ['table','diffs','recharge','corr','eff','bills','note']},ensure_ascii=False,indent=1,default=str))
print(pd.DataFrame(W).to_string())
