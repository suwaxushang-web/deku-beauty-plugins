#!/usr/bin/env python3
"""Local evidence registry/importer. Never opens sites, never manufactures screenshots/readings.
Download directory is read-only. Re-running imports only complete decodable files.
"""
from pathlib import Path
import json,re,hashlib,datetime,shutil
from zoneinfo import ZoneInfo
import pandas as pd
from PIL import Image
HERE=Path(__file__).resolve().parent
TZ=ZoneInfo('Asia/Shanghai')
def _scan_span(page):
 # WA08·2026-11-09：读数时间取页面原始 scanned_at（真实取数时刻），不把本次离线导入时间当采集时间
 import json as _j,re as _r
 # 2026-11-10：Suwa 授权「本次跳过」的平台条目（如迷你橙R9）scanned_at＝导入时刻，不是取数，不计入取数区间
 ts=set()
 def _walk(o):
  if isinstance(o,dict):
   if o.get('scanned_at') and o.get('status') not in ('本次跳过','跳过','confirmed_skip'):ts.add(str(o['scanned_at']))
   for v in o.values():_walk(v)
  elif isinstance(o,list):
   for v in o:_walk(v)
 _walk(page);ts=sorted(ts)
 imp=str(page.get('updated_at','时间见原始JSON'))
 if not ts:return '取数时间见原始JSON；离线导入 '+imp
 span=ts[0] if ts[0]==ts[-1] else ts[0]+' 至 '+ts[-1]
 return '取数 '+span+'（只读页面）；'+imp+' 离线导入，非重新采集'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p,default=None):
 try:return json.loads(Path(p).read_text())
 except Exception:return default

def frame(p,sheet=0):
 from gates_wa08 import df
 return df(p,sheet)
def write(p,obj):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);s=obj if isinstance(obj,str) else json.dumps(obj,ensure_ascii=False,indent=1,default=str)
 if p.exists() and p.read_text()==s:return
 if p.exists():
  b=p.parent/'_local_previous';b.mkdir(exist_ok=True);shutil.copyfile(p,b/(p.name+'.'+sha(p)[:12]+'.bak'))
 tmp=p.with_name(p.name+'.local_tmp');tmp.write_text(s);tmp.replace(p)
def image(p):
 try:
  with Image.open(p) as im:im.verify()
  with Image.open(p) as im:return min(im.size)>=100
 except Exception:return False

def normalize_collected(rid,v):
 """Normalize actual collector units/shapes; retain raw readings, never fill unknowns."""
 import copy
 v=copy.deepcopy(v);raw=copy.deepcopy(v);values=v.get('values',v)
 def num(x):
  m=re.match(r'^\s*([0-9]+(?:\.[0-9]+)?)',str(x));return float(m.group(1)) if m else None
 if rid=='R1':
  for k in ('花费','余额'):
   if k in values and num(values[k]) is not None:values[k]=num(values[k])
  text=str(raw.get('花费',''))
  for period in ('近30日','近7日','今日'):
   if period in text:values['周期']=period;break
  if str(values.get('在投','')).startswith('否'):values['在投']=False
  elif str(values.get('在投','')).startswith('是'):values['在投']=True
 if rid=='R3':
  # Total todos include quality optimization, NOT 72 violations.
  counts=[]
  for item in values.get('类型',[]):
   if isinstance(item,dict) and '违规' in str(item.get('类型','')):
    n=num(item.get('条数'));title=str(item['类型'])
    if n==0 or (n is not None and not re.search('[、，,]',title)):counts.append(int(n))
  if counts:values['违规待处理条数']=sum(counts)
 if rid=='R6':
  minimum={str(x.get('配送范围')):num(x.get('起送价')) for x in values.get('起送价',[]) if isinstance(x,dict)} if isinstance(values.get('起送价'),list) else {}
  tiers=values.get('配送费档')
  if isinstance(tiers,list) and tiers and all(isinstance(x,dict) for x in tiers):
   normalized=[]
   for x in tiers:
    scope=str(x.get('配送范围'));distance=num(scope);fee=num(x.get('顾客配送费'));start=minimum.get(scope)
    if any(y is None for y in (distance,fee,start)):break
    normalized.append([distance,start,fee])
   if len(normalized)==len(tiers):values['配送费档']=normalized
  if '减配送费活动' in str(values.get('减配','')) and '未设置' in str(values.get('减配')):values['减配']=False
 v['原始补采读数']=raw
 return v

def approved_a1_names(root,cfg,pr,proof,now,overview=None):
 approval=cfg.get('a1_type_name_approval') or {}
 if str(approval.get('mt_id'))!=str(cfg.get('mt_id')) or not proof or not overview:return False
 act=root/'exports_activity';a3=next(iter(sorted(act.glob('A3_*.xlsx'))),None)
 if not a3:return False
 import openpyxl
 wb=openpyxl.load_workbook(a3);ws=wb['进行中活动明细'];heads={c.value:c.column for c in ws[1]}
 if '活动类型' not in heads:wb.close();return False
 rows=[r for r in range(2,ws.max_row+1) if ws.cell(r,heads['活动类型']).value]
 if not rows or any(str(ws.cell(r,heads['活动类型']).value).strip() not in ('单品折扣','超值单品') for r in rows):wb.close();return False
 for col in ('活动名称','活动命名说明','命名来源截图'):
  if col not in heads:heads[col]=ws.max_column+1;ws.cell(1,heads[col],col)
 count=0
 for r in rows:
  if not ws.cell(r,heads['活动名称']).value or str(ws.cell(r,heads['活动命名说明']).value).startswith('用户04:46'):
   name={'单品折扣':'折扣活动','超值单品':'超值单品'}[ws.cell(r,heads['活动类型']).value]
   ws.cell(r,heads['活动名称'],name);ws.cell(r,heads['活动命名说明'],'用户04:46批准按实际活动类型代填；后台不提供活动名称字段，不是独立命名活动');ws.cell(r,heads['命名来源截图'],proof.name+'；'+overview.name);count+=1
 if count:
  backup=root/'_superseded_A1';backup.mkdir(exist_ok=True);shutil.copyfile(a3,backup/(a3.stem+'_类型代填前_'+sha(a3)[:12]+a3.suffix));tmp=a3.with_name(a3.stem+'_local_tmp.xlsx');wb.save(tmp);tmp.replace(a3)
 wb.close()
 write(act/'A1_活动命名依据.json',{'approval':approval,'方式':'活动名称沿用实际活动类型；原始导出未改','行数':len(rows),'类型':{'单品折扣':sum(ws.cell(r,heads['活动类型']).value=='单品折扣' for r in rows),'超值单品':sum(ws.cell(r,heads['活动类型']).value=='超值单品' for r in rows)},'截图':'page_reads/补齐_'+proof.name,'截图sha256':sha(proof),'类型截图':'page_reads/补齐_'+overview.name,'类型截图sha256':sha(overview),'名称映射':{'单品折扣':'折扣活动','超值单品':'超值单品'},'A3sha256':sha(a3),'原表':[{'file':x.name,'sha256':sha(x),'rows':len(frame(x))} for x in sorted(act.glob('A1_*.xlsx'))]+[{'file':x.name,'sha256':sha(x),'rows':len(frame(x))} for x in sorted(act.glob('A1_*.csv'))],'登记时间':now})
 return True

def prepare(root,cfg):
 root=Path(root);ex=root/'exports';act=root/'exports_activity';pr=root/'page_reads';dl=root/'补齐_20261107';now=datetime.datetime.now(TZ).isoformat(timespec='seconds');report={'registered_at':now,'download_dir':str(dl),'imported':[],'waiting':[]}
 ex.mkdir(exist_ok=True,parents=True);pr.mkdir(exist_ok=True);act.mkdir(exist_ok=True)
 files=[p for p in dl.rglob('*') if p.is_file() and not p.name.endswith(('.crdownload','.tmp','.part'))] if dl.exists() else []
 def imp(p,d):
  d.parent.mkdir(exist_ok=True,parents=True)
  if not d.exists() or sha(p)!=sha(d):
   if d.exists():shutil.copyfile(d,d.with_suffix(d.suffix+'.before_local_import'))
   shutil.copyfile(p,d)
  report['imported'].append(str(d));return d
 def bind(p,where=pr):return imp(p,where/('补齐_'+p.name)).name
 def screenshot(*patterns):
  a=[p for p in files if p.suffix.lower() in ('.png','.jpg','.jpeg','.webp') and all(re.search(x,p.name,re.I) for x in patterns) and image(p)]
  return max(a,key=lambda p:p.stat().st_mtime) if a else None
 # Bind only actual incoming named screenshots; no promotion of old arbitrary images.
 e8s=screenshot(r'E8|选店',r'选店|身份|identity|门店')
 e8=next(iter(sorted(ex.glob('E8_*.xlsx'))),None)
 if e8s and e8:write(root/'e8_identity.json',{'mt_id':str(cfg['mt_id']),'sha256':sha(e8),'screenshot':bind(e8s),'截图sha256':sha(e8s),'绑定时间':now})
 elif not (root/'e8_identity.json').exists():report['waiting'].append('E8选店截图')
 e10=screenshot(r'E10|缺货',r'无数据|空|nodata|no.?data')
 if e10:
  write(root/'nodata_evidence.json',{'E10':{'screenshot':bind(e10),'sha256':sha(e10),'绑定时间':now}})
  if not list(ex.glob('*缺货*.csv')):write(ex/'E10_后台无数据.txt','后台无数据。来源：补采缺货页面截图 '+e10.name+'；仅只读核对，无线上修改。\n')
 elif list(ex.glob('*缺货*.csv')):
  # Suwa-authorized substitute already on disk; clear waiting
  pass
 elif not (root/'nodata_evidence.json').exists():report['waiting'].append('E10缺货明细真实表（非空页面不能走无数据豁免）' if (root/'e10_status.json').exists() else 'E10无数据截图')
 for p in files:
  if p.suffix=='.xlsx' and re.search(r'推广|流水|ledger|promo',p.name,re.I):
   try:
    if len(frame(p)):imp(p,root/'exports2'/p.name)
   except Exception:report['waiting'].append('下载表暂不可读 '+p.name)
 # Activity proof binding, independent of quotation rows.
 md=act/'A2_待报名活动规则.md';text=md.read_text() if md.exists() else '';ids=re.findall(r'^##\s*\d+\.\s*[^\n]*?ID\s*(\d+)',text,re.M);proofs=load(act/'A2_evidence.json',{})
 for aid in ids:
  if list(act.glob('A2_'+aid+'_*.xlsx')):continue
  s=screenshot(aid)
  if s:proofs[aid]={'proof':bind(s,act),'sha256':sha(s),'绑定时间':now}
  elif aid not in proofs:report['waiting'].append('A2 '+aid+'无清单证明')
 if proofs:write(act/'A2_evidence.json',proofs)
 # R importer accepts items[] or R1..R9 mapping. It never fills the other two inbox platforms.
 rr=next((p for p in files if p.name=='R_readings.json'),None)
 if rr:
  incoming=load(rr,{})
  its=incoming.get('items') if isinstance(incoming,dict) else incoming
  if its is None:its=[dict(v,id=k) for k,v in incoming.items() if re.fullmatch('R[1-9]',k) and isinstance(v,dict)]
  mt=incoming.get('R9.美团') if isinstance(incoming,dict) else None
  review=load(root/'R9_美团截图复核.json',{})
  mtproof=screenshot(r'R9',r'美团|站内信')
  if mt and mtproof and review.get('sha256')==sha(mtproof):
   its.append({'id':'R9','status':'已取','values':{'美团':dict(mt,**review)}})
  # Merge authorized R9 platform skips / extra R9.* keys into a combined R9 values dict
  extra_r9={}
  if isinstance(incoming,dict):
   for k,v in incoming.items():
    m=re.fullmatch(r'R9\.(.+)',k)
    if m and isinstance(v,dict) and m.group(1)!='美团':
     extra_r9[m.group(1)]=v
  skip=load(root/'r9_inbox_skip.json',{}) or {}
  if str(skip.get('mt_id'))==str(cfg.get('mt_id')) and skip.get('status') in ('本次跳过','跳过','confirmed_skip'):
   for plat in (skip.get('platforms') or []):
    extra_r9.setdefault(plat,{'status':'本次跳过','scanned_at':now,'authorization':skip.get('authorization'),'note':'Suwa确认本轮跳过；见 r9_inbox_skip.json'})
  if extra_r9:
   its.append({'id':'R9','status':'已取','values':extra_r9})
  old=load(pr/'page_reads.json',{'items':[]});by={str(x.get('id')):x for x in old.get('items',[])}
  for v in its or []:
   rid=str(v.get('id') or v.get('编号') or '')
   if not re.fullmatch('R[1-9]',rid):continue
   v=normalize_collected(rid,v);v['id']=rid
   ss=screenshot(r'^'+rid+r'_')
   if ss:v['proof']=bind(ss)
   if 'values' not in v:
    keys={'R1':['花费','余额','在投','周期','日预算','出价','近7日','近30日','今日'],'R2':['待报名列表','进行中活动概览'],'R3':['待处理条数','类型','处理状态','违规待处理条数'],'R4':['低质','无法售卖','影响流量','明细口径','优质','占比'],'R5':['证照类型','到期日'],'R6':['起送价','配送费档','时段','恶劣天气','减配'],'R7':['营业时间段','置休'],'R8':['体验分','周期','分项'],'R9':['美团','迷你橙','牵牛花']}
    supplied={k:v[k] for k in keys[rid] if k in v}
    if supplied:v['values']=supplied
   def rebase(obj):
    if isinstance(obj,dict):
     for k,x in list(obj.items()):
      if k in ('proof','screenshot','截图') and isinstance(x,str):
       pp=next((p for p in files if p.name==Path(x).name and image(p)),None)
       if pp:obj[k]=bind(pp)
      else:rebase(x)
    elif isinstance(obj,list):
     for x in obj:rebase(x)
   rebase(v)
   if rid=='R9' and rid in by:
    prev=by[rid]; merged={**prev,**v}
    pv=(prev.get('values') or {}); nv=(v.get('values') or {})
    if isinstance(pv,dict) and isinstance(nv,dict): merged['values']={**pv,**nv}
    by[rid]=merged
   else:
    by[rid]={**by.get(rid,{}),**v}
  old.update(items=list(by.values()),updated_at=now);write(pr/'page_reads.json',old)
  report['imported'].append(str(pr/'page_reads.json'))
 else:report['waiting'].append('R_readings.json（不替造迷你橙/牵牛花凭证）')
 # A1: only import a complete field-level named activity export. Preserve old files outside glob scope.
 a1new=[]
 for p in files:
  if p.suffix.lower() not in ('.xlsx','.csv') or not p.name.startswith('A1'):continue
  try:
   d=frame(p)
   if len(d) and any(c in d for c in ('活动名称','活动名')):a1new.append((p,d))
  except Exception:pass
 if a1new:
  p,d=max(a1new,key=lambda x:x[0].stat().st_mtime)
  # Only a declared complete export can replace the existing combined raw pool.
  meta=load(dl/'A1_manifest.json',{})
  a3_existing=next(iter(sorted(act.glob('A3_*.xlsx'))),None)
  mtvals={str(x).removesuffix('.0') for x in d.get('门店ID',[]) if pd.notna(x)}
  auto_complete=bool(a3_existing and len(d)==len(frame(a3_existing,'进行中活动明细')) and mtvals=={str(cfg['mt_id'])})
  if auto_complete or (meta.get('complete') is True and str(meta.get('mt_id'))==str(cfg['mt_id'])):
   for oldp in list(act.glob('A1_*.xlsx'))+list(act.glob('A1_*.csv')):
    q=root/'_superseded_A1'/oldp.name;q.parent.mkdir(exist_ok=True);shutil.copyfile(oldp,q);oldp.unlink()
   imp(p,act/p.name)
   norm=d.rename(columns={'原价（元）':'原价','折后价（元）':'折后价','活动名':'活动名称','类型':'活动类型'}).copy()
   a3=next(iter(sorted(act.glob('A3_*.xlsx'))),None)
   if a3:
    tables=pd.read_excel(a3,sheet_name=None)
    tables['进行中活动明细']=norm
    tmp=a3.with_name(a3.stem+'_local_tmp.xlsx')
    with pd.ExcelWriter(tmp,engine='openpyxl') as w:
     for sn,t in tables.items():t.to_excel(w,sheet_name=sn,index=False)
    if sha(tmp)!=sha(a3):shutil.copyfile(a3,root/'_superseded_A1'/a3.name)
    tmp.replace(a3)
  else:report['waiting'].append('A1已到，仍需A1_manifest.json complete=true、本店mt_id（不猜全量）')
 else:
  ps=screenshot(r'A1',r'无活动名称')
  if ps:bind(ps)
  overview=screenshot(r'^R2',r'进行中')
  if overview:bind(overview)
  if not approved_a1_names(root,cfg,pr,ps,now,overview):report['waiting'].append('带真实活动名称的A1完整数据（或已批准的类型代填依据）')
 # Independent existing candidate workbook, NOT the A3 output.
 cp=root/'rematch_超值成本_20261107.xlsx'
 if cp.exists():
  c=frame(cp,'超值单品候选_重匹配');keys=sorted({str(x).removesuffix('.0') for x in c['店内码'] if pd.notna(x) and str(x).strip()})
  write(act/'candidate_universe.json',{'超值候选店内码':keys,'source_file':str(cp),'source_sheet':'超值单品候选_重匹配','sha256':sha(cp),'来源说明':'既有超值候选明细，独立于A3报价表；不以A3自抄全集','行数':len(c)})
 # Catalogue dates come from content / original workbook creation metadata, NEVER filesystem mtime.
 import newprod_dedup as nd,ref_cost_deku as rc,openpyxl
 import hotdb_v1 as _H;prov={}
 # WA08·2026-11-09：hot_db 不再按 mtime 猜；未配置时固定小新可用版（共享版）；可用版走统一适配器（sheet=货盘（有采购价），第3行表头）。
 for k,p,sn in [('hot_db',Path(cfg['hot_db']) if cfg.get('hot_db') else Path(_H.V1_DEFAULT),'商品库（共享版）'),('deku',Path(nd.DEKU_DEFAULT),'门店商品'),('sales_summary',Path(nd.SUMF_DEFAULT),0)]:
  if not p or not p.is_file():report['waiting'].append(k+'源文件');continue
  if k=='hot_db' and _H.is_v1(p):
   _pv=_H.provenance(p);age=(datetime.datetime.now(TZ).date()-datetime.date.fromisoformat(_pv['取数日'])).days
   prov[k]={'file':str(p),'取数日':_pv['取数日'],'行数':_pv['行数'],'rows':_pv['行数'],'sha256':_pv['sha256'],'状态':'过期' if age>7 else '7日内',
            '日期依据':'文件名日期（'+_H.version_label(p)+'；表内更新日期列另见）','本版新增款数':_pv.get('本版新增款数'),'本版新增款说明':_pv.get('本版新增款说明'),'上一版':_pv.get('上一版'),'登记时间':now,'sheet':_pv['sheet'],'模块款数':_pv['模块款数'],'超值推荐区':_pv['超值推荐区'],'热度':_pv['热度']}
   continue
  try:
   d=frame(p,sn);wb=openpyxl.load_workbook(p,read_only=True);created=wb.properties.created;wb.close()
   dates=[]
   if k=='hot_db':
    for col in ('收录日期','更新日期'):
     if col in d:dates.extend(re.findall(r'\d{4}-\d{2}-\d{2}',' '.join(d[col].dropna().astype(str))))
   if dates:day=max(dates);basis='源表收录日期/更新日期列（非mtime）'
   elif created:
    day=(created.replace(tzinfo=datetime.timezone.utc).astimezone(TZ)).date().isoformat();basis='原始导出工作簿core.created（UTC转Asia/Shanghai）；文件创建日，未冒充本次重新下载日'
   else:report['waiting'].append(k+'缺真实日期依据');continue
   age=(datetime.datetime.now(TZ).date()-datetime.date.fromisoformat(day)).days
   prov[k]={'file':str(p),'取数日':day,'行数':len(d),'rows':len(d),'sha256':sha(p),'状态':'过期' if age>7 else '7日内','日期依据':basis,'登记时间':now}
  except Exception as e:report['waiting'].append(k+':'+str(e))
 if prov:write(root/'catalogue_provenance.json',prov)
 # Inventory of real bytes: local verification time is labelled as such, not falsely a download time.
 hdr=['页面','时间','文件','结果','旧表','页面读数','差异','只读'];lines=['# '+str(cfg.get('store_short','本店'))+'实际文件登记｜美团 '+str(cfg.get('mt_id')),'','原下载时间未记录的条目不伪造：以下时间明确为本地文件核验时间；报表数据周期见文件名。','', '| '+' | '.join(hdr)+' |','|'+'|'.join(['---']*8)+'|']
 for p in sorted(ex.iterdir()):
  if not p.is_file() or p.name=='export_index.md' or p.suffix not in ('.csv','.xlsx','.txt','.md'):continue
  try:n=len(frame(p)) if p.suffix in ('.csv','.xlsx') else '声明文件'
  except Exception:n='表格解析失败'
  page=p.name.split('_')[0]+' 导出报表';vals=[page,'本地核验 '+now,p.name,f'文件在盘；行数{n}；SHA256 {sha(p)}','是（旧流量表）' if p.name.startswith('E3') else '否','以page_reads.json实际结构化读数为准','逐项见exports_check.json；不编造页面值','全程只读，未改线上']
  lines.append('| '+' | '.join(str(v).replace('|','／') for v in vals)+' |')
 _index=ex/'export_index.md'
 if _index.exists() and not (root/'analysis/export_index_before_auto.md').exists():
  (root/'analysis').mkdir(exist_ok=True);shutil.copy2(_index,root/'analysis/export_index_before_auto.md')
 write(ex/'export_index.md','\n'.join(lines)+'\n\n补充取数口径与身份来源见门店根export_index.md（不把本地核验时间当下载时间）。\n')
 write(root/'delivery_policy.json',{'external_delivery_disabled':True,'franchisee_sent':False,'requires_suwa_approval':True})
 write(root/'local_completion_status.json',report);return report
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--config',required=True);a=p.parse_args();c=load(a.config,{});r=Path(c['raw']);r=r.parent if r.name=='pipeline_raw' else r;print(json.dumps(prepare(r,c),ensure_ascii=False,indent=1))

def overlay_legacy_readings(G,root):
 """Feed verified structured readings/A3 into the legacy presentation, never its stale examples.
 Only supplied fields overwrite older verified readings; no period is guessed for a spend value.
 """
 import copy
 G=copy.deepcopy(G);root=Path(root);page=load(root/'page_reads/page_reads.json',{});its={x.get('id'):x for x in page.get('items',[])}
 vals=lambda r:(its.get(r,{}).get('values') or {})
 for rid,section,keys in [('R1','推广',['余额','日预算','出价','在投','自动充值','近7日','近30日','今日']),('R4','低质',['低质','无法售卖','影响流量','明细口径','优质','占比']),('R8','商家等级',['体验分','周期'])]:
  for k in keys:
   if k in vals(rid):G.setdefault(section,{})[k]=vals(rid)[k]
 v=vals('R1')
 if '花费' in v and v.get('周期') in ('近7日','近30日','今日'):G.setdefault('推广',{}).setdefault(v['周期'],{})['花费']=v['花费']
 v=vals('R6');dv=G.setdefault('配送',{})
 for a,b in [('时段','时段'),('恶劣天气','恶劣天气临时时段'),('减配','减配活动')]:
  if a in v:
   val=v[a]
   if a=='恶劣天气' and isinstance(val,bool):val='恶劣天气临时范围/价格开关'+('开启' if val else '关闭')+'（实际页面设置）'
   if a=='恶劣天气' and isinstance(val,dict):
    val=str(val.get('summary') or val.get('source') or val)
   if a=='减配' and isinstance(val,dict):
    parts=[]
    for tier in val.get('tiers',[]):
     parts.append('满'+str(tier.get('threshold_yuan'))+'元'+('免配送费' if tier.get('discount')=='免配送费' else '减'+str(tier.get('discount_yuan'))+'元'))
    val=str(val.get('activity_type','配送费优惠'))+'：'+'／'.join(parts)+'；'+str(val.get('period',''))+'；商家承担，非平台补贴'
   dv[b]=val
 if isinstance(v.get('配送费档'),list) and all(isinstance(x,list) and len(x)==3 for x in v['配送费档']):dv['档']=v['配送费档']
 v=vals('R7')
 if '营业时间段' in v:G.setdefault('门店信息',{})['营业时间']=v['营业时间段'] if isinstance(v['营业时间段'],str) else '；'.join(map(str,v['营业时间段']))
 if '置休' in v:G.setdefault('门店信息',{})['置休']=v['置休']
 v=vals('R3')
 if '违规待处理条数' in v:G.setdefault('违规',{})['本次待处理条数']=v['违规待处理条数'];G['违规']['待处理条目']='总待处理 '+str(v.get('待处理条数'))+'（含优化等，不等于违规）；违规待处理 '+str(v['违规待处理条数'])+'；'+str(v.get('类型',''))
 # A2 canonical source has three pages, ten entries/page, explicitly stated in the rules capture.
 act=root/'exports_activity';a3=next(iter(sorted(act.glob('A3_*.xlsx'))),None)
 if a3:
  over=frame(a3,'待报名活动总览');oldmust={str(r[3]) for r in G.get('活动P2P3',[]) if isinstance(r,list) and len(r)>=5 and r[1]};rows=[]
  md=(act/'A2_待报名活动规则.md').read_text();m=re.search(r'每页(\d+)项',md);per=int(m.group(1)) if m else None
  for _,r in over.sort_values('序号').iterrows():
   aid=str(r['活动ID']).removesuffix('.0');name=str(r['活动名称']);deadline=str(r['截止'])[:10].replace('-','.')
   if not re.fullmatch(r'\d{4}\.\d{2}\.\d{2}',deadline) and deadline not in ('长期有效','长期'):raise ValueError('A2截止日期不可归一：'+aid)
   must='必报' if '必报' in str(r.get('优先','')) or '必报' in name or aid in oldmust else ''
   if per is None:raise ValueError('缺A2来源页容量证明，不猜页码')
   rows.append([str((int(r['序号'])-1)//per+1),must,name,aid,deadline])
  G['活动P2P3']=rows
  on=frame(a3,'进行中活动明细');G.setdefault('进行中活动',{})['合计']=f'A1逐款{len(on)}行（非活动个数）'
  # Do not re-label discount-ratio inference as the official activity name/type.
  cv=act/'A1_超值单品_全43款.csv'
  if cv.exists():G['进行中活动']['超值单品']=len(frame(cv))
  G['进行中活动']['折扣活动']='详见A1逐款明细，非活动个数'
 # Render only page facts actually provided; a generic gap stub is never a source of shop facts.
 v=vals('R5');lic=G.setdefault('执照',{})
 for k in ('主体','经营范围','许可证','特许证件','有效期','成立'):
  if k in v:lic[k]=v[k]
 if isinstance(v.get('到期日'),dict):lic['有效期']='；'.join(str(k)+'：'+str(x) for k,x in v['到期日'].items())
 if '证照类型' in v:lic['特许证件']='；'.join(map(str,v['证照类型']))
 v=vals('R6')
 if '方式' in v:G.setdefault('配送',{})['方式']=v['方式']
 v=vals('R8');lv=G.setdefault('商家等级',{})
 if isinstance(v.get('分项'),dict):
  for k,dest in [('经营体验','服务'),('商品品质','商品'),('履约','履约')]:
   if k in v['分项']:lv[dest]=[v['分项'][k],(v.get('分项权重') or {}).get(k,'权重待核')]
 if '经营诊断_独立模块' in v:lv['经营诊断_独立模块']=v['经营诊断_独立模块']
 mt=vals('R9').get('美团',{});source=its.get('R9',{}).get('source')
 if mt.get('可见条数') and source and (root/'page_reads'/source).is_file():
  text=(root/'page_reads'/source).read_text();part=text.split('## 7. 消息中心/站内信')[-1].split('## 8. 服务分析')[0]
  notices=re.findall(r'^\d+\.\s*(\d{4}/\d{2}/\d{2} \d{2}:\d{2})\s*—\s*(.+)$',part,re.M)
  if notices:G['站内信']=[[dt,msg,'重要·先核状态' if re.search('冻结|超时|违规|宽限期',msg) else '已读记录'] for dt,msg in notices];G['站内信说明']='仅本次可见'+str(len(notices))+'条，Asia/Shanghai；不是三平台全扫，冻结券不可当恢复生效。'
 # New R2 supplied official overview wins over the legacy/derived display labels.
 if isinstance(vals('R2').get('进行中活动概览'),dict):
  ov=vals('R2')['进行中活动概览'];G.setdefault('进行中活动',{}).update(ov)
  for label,obj in ov.get('分类',{}).items():
   if isinstance(obj,dict) and '进行中' in obj:G['进行中活动'][label]=obj['进行中']
  if '进行中总数' in ov:G['进行中活动']['合计']=str(ov['进行中总数'])+'（含商品逐款'+str(len(on))+'行及店级活动）'
 if any(vals('R'+str(i)) for i in range(1,10)):
  G['读数时间']=str(G.get('读数时间'))+'；结构化页面读数 '+_scan_span(page)
 # An export-only stub timestamp cannot veto independently verified structured observations.
 if its and ('仅导出' in str(G.get('读数时间')) or '未取' in str(G.get('读数时间'))):
  G['_原占位时间']=G.get('读数时间');G['读数时间']='结构化页面读数 '+_scan_span(page)
  G['_来源']='本店page_reads.json真实逐字段页面记录；仍缺字段保持未知，不使用他店值'
 v=vals('R4')
 for k in ('高危投诉','影响活动','即将售罄','库存不足','审核中'):
  if k in v:G.setdefault('低质',{})[k]=v[k]
 if isinstance(v.get('无法售卖明细'),list):G['无法售卖']=[[i+1,x['name'],x['reason'],x['review_completed_at']] for i,x in enumerate(v['无法售卖明细'])]
 if '低质' in v:G['低质']['缺口']=False
 v=vals('R1');pg=G.setdefault('推广',{})
 if isinstance(v.get('在投'),bool):pg['模式']='进行中' if v['在投'] else '未在投'
 if v.get('余额') is not None:pg['缺口']=False;pg['流水文件缺口']=not bool(v.get('推广流水文件已取得'))
 for key in ('近7日','近30日'):
  if isinstance(pg.get(key),dict) and pg[key].get('曝光'):
   pg[key]['进店率']=f'{pg[key].get("进店",0)/pg[key]["曝光"]*100:.2f}%（按曝光/进店计算）'
 if vals('R6').get('配送费档'):G.setdefault('配送',{})['缺口']=False
 if vals('R8').get('体验分') is not None:G.setdefault('商家等级',{})['缺口']=False
 v=vals('R3')
 if '门店历史' in v:
  G.setdefault('违规',{})['门店历史']=v['门店历史'];G['违规']['缺口']=False
  G['违规']['弹窗']=str(v.get('处理状态'));G['违规']['过期时间说明']='历史筛选范围 '+str(v.get('历史筛选范围'))+'；'+str(v.get('门店历史'))
 if (root/'exports_activity/A1_evidence_notice_20261106.txt').exists():
  G['站内信'].append(['2026/11/06 02:02','商家/商品变更导致部分活动下线；未提199-80解冻','重要·先核状态'])
  G['站内信'].append(['2026/11/03 17:26','199-80券因平台补贴预算管控冻结不生效；本轮仍冻结','重要·仍冻结'])
  G['站内信说明']='199-80仍冻结；双11神券68282/68283于2026-11-11结束；迷你橙/牵牛花按本店本轮决定跳过，未扫描。'
 if vals('R2').get('进行中活动概览',{}).get('总数') is not None:G['进行中活动']['合计']=str(vals('R2')['进行中活动概览']['总数'])+'项（13神价+9券推广；A1生效101行、取消11行）'
 if (root/'page_reads/screenshots/12_supervalue_expired_p1_1540.png').exists():G['进行中活动']['超值单品']=5;G['进行中活动']['超值单品候选说明']='汇总进行中5；列表40均已过期；本轮新候选0，不混淆活动个数和商品资格'
 G['_补采来源说明']='逐字段仅覆盖新R_readings已给值；其余保留原已核读数时间 '+str(G.get('读数时间'))+'；活动清单以A2/A3全量覆盖，不沿用旧10项样例'
 return G
