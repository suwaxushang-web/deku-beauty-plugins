"""Read-only E2 schema adapter. Unknown order status/fees stay unknown, never inferred per order."""
from pathlib import Path
import pandas as pd

def read_e2(path):
    from validate_core_exports import _enc_read_csv
    d,_=_enc_read_csv(str(path))
    d=d.apply(lambda c:c.astype(str).str.replace('\t','',regex=False).str.strip())
    missing={'订单编号','下单时间'}-set(d)
    if missing:raise ValueError('E2 missing required columns: '+','.join(sorted(missing)))
    return d

def analyze_e2(d):
    d=d.copy().fillna('');d.columns=[str(c).strip() for c in d]
    for c in d:d[c]=d[c].astype(str).str.replace('\t','',regex=False).str.strip()
    orders=d.drop_duplicates('订单编号').copy()
    status='订单状态' in orders;duration='配送时长' in orders;fee='配送费' in orders
    orders['hr']=pd.to_datetime(orders['下单时间'],errors='coerce').dt.hour
    completed=orders[orders['订单状态']=='订单完成'].copy() if status else orders.iloc[:0].copy()
    timed=completed if status else orders
    hours=timed.groupby('hr').size().reindex(range(24),fill_value=0);peak=hours.sort_values(ascending=False).head(5)
    dlv={'完成单':len(completed) if status else None,'配送时长中位':None,'配送时长均值':None,'超45分钟':None,'超60分钟':None}
    if status and duration:
        minutes=pd.to_numeric(completed['配送时长'].str.replace('分','',regex=False),errors='coerce')
        med,avg=minutes.median(),minutes.mean()
        dlv.update({'配送时长中位':None if pd.isna(med) else round(float(med),1),'配送时长均值':None if pd.isna(avg) else round(float(avg),1),'超45分钟':int((minutes>45).sum()),'超60分钟':int((minutes>60).sum())})
    reasons=orders.loc[orders['订单状态']=='订单取消','订单取消原因（仅取消订单）'].value_counts().to_dict() if status and '订单取消原因（仅取消订单）' in orders else {}
    if status and fee:
        fees=pd.to_numeric(completed['配送费'],errors='coerce');n=len(completed);zero=int((fees==0).sum())
        distribution={'FEE0':zero,'FEEN':n,'FEE0P':f'{zero/n*100:.1f}%' if n else '—（无完成单）','FEEOT':'、'.join(f'¥{k:g} {v}单' for k,v in fees[fees>0].value_counts().sort_index().items()) if n else '无完成单'}
    else:
        missing=[c for c in ('订单状态','配送费') if c not in orders]
        distribution={'FEE0':'—','FEEN':'—','FEE0P':'E2缺'+('/'.join(missing))+'，完成单配送费分布未知','FEEOT':'—'}
    return {'orders':orders,'completed':completed,'hours':hours,'peak':peak,'dlv':dlv,'cancel_reason':reasons,'fee':distribution,'schema':{'has_status':status,'has_duration':duration,'has_delivery_fee':fee,'missing_columns':[c for c in ['订单状态','配送时长','配送费','订单取消原因（仅取消订单）','是否部分退款商品'] if c not in orders],'hours_scope':'完成单' if status else '全状态去重订单（含取消，不伪装完成单）','unique_orders':len(orders),'item_rows':len(d)}}

def reconcile_e2_finance(e2,finance):
    q=e2.drop_duplicates('订单编号').copy();q['日期']=pd.to_datetime(q['下单时间'],errors='coerce').dt.strftime('%Y%m%d')
    qn=q.groupby('日期')['订单编号'].nunique();rows=[]
    for _,r in finance.iterrows():
        date=str(r['开始时间']).strip();n=int(qn.get(date,0));valid=int(r['有效订单数']);cancel=int(r['已取消订单数'])
        rows.append({'日期':date,'E2全状态去重订单':n,'E1有效订单':valid,'E1取消订单':cancel,'E2减E1有效':n-valid,'是否等于取消数':n-valid==cancel})
    ok=all(r['是否等于取消数'] for r in rows)
    return {'scope_explanation':'E2包含全状态下单，E1为有效订单；逐日差额与E1取消单数相等' if ok else 'E2与E1存在尚未解释的逐日订单差异','daily_balance_exact':ok,'daily':rows,'E2_unique':len(q),'E1_effective':sum(r['E1有效订单'] for r in rows),'E1_cancelled':sum(r['E1取消订单'] for r in rows),'per_order_status_verified':'订单状态' in e2,'limitation':'逐日数量闭合不识别具体哪笔取消，也不能认定具体退款；缺状态列时须另补订单状态/退款明细。'}
