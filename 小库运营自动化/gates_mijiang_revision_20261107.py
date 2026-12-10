#!/usr/bin/env python3
"""Same 71-item gate plus source-bound safeguards for the Xichang revision.
No waiver for missing ledger/date/unknown bundle quote. Original results preserved.
Only #39's single-piece comparator is replaced by a same-package comparator;
unknown bundle reference cost is permitted only while price execution is blocked.
"""
from pathlib import Path
from decimal import Decimal
from datetime import datetime
from zoneinfo import ZoneInfo
import json,re,zipfile,hashlib,html,sys,openpyxl
import gates_wa08 as g
from wa08_text import extract,pack_files
O=Path('/workspace/out_mijiang_20261107');R=Path('/workspace/mijiang_20261107');W=Path('/workspace/mijiang_revision_work_20261107');I=O/'stage/internal';F=O/'stage/franchisee'
def dump(p,a):p.write_text(json.dumps(a,ensure_ascii=False,indent=2,default=str))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def sid(x):return str(x or '').removesuffix('.0')
def rows(s):
 hs=[c.value for c in s[1]];return [dict(zip(hs,r)) for r in s.iter_rows(min_row=2,values_only=True)]
# Repackage exact stage bytes and assert every member; no stale files are tolerated.
manifest={}
for aud,base,label in [('internal',I,'内部'),('franchisee',F,'加盟商')]:
 zp=O/f'洣江店_{label}核对暂存包_修订1_20261107.zip'
 with zipfile.ZipFile(zp,'w',zipfile.ZIP_DEFLATED) as z:
  for p in sorted(base.rglob('*')):
   if p.is_file():z.write(p,f'{aud}/{p.relative_to(base)}')
 with zipfile.ZipFile(zp) as z:actual={n.split('/',1)[1]:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist() if not n.endswith('/')}
 expected={str(p.relative_to(base)):sha(p) for p in base.rglob('*') if p.is_file()};assert actual==expected
 manifest[aud]={'zip':str(zp),'size_bytes':zp.stat().st_size,'zip_sha256':sha(zp),'stage_files':expected,'zip_stage_equal':True}
dump(O/'revision_manifest.json',manifest)
# Run the real existing implementation first, not a handwritten pass count.
cfg=g.load(O/'transaction_config.json',{});result=g.audit(R,O,cfg)
dump(O/'WA08_71_gate_原脚本复跑.json',result)
items={x['id']:x for x in result['items']}
def setcheck(i,ok,text):items[i]={'id':i,'status':'PASS' if ok else 'FAIL','detail':text}
errors=[];texts={};xml_texts={};scan_files=[]
for aud,base in [('internal',I),('franchisee',F)]:
 for p in pack_files(base):
  key=f'{aud}/{p.name}'
  try:
   texts[key]=extract(p);scan_files.append({'file':key,'sha256':sha(p),'text_chars':len(texts[key])})
   if p.suffix=='.xlsx':
    with zipfile.ZipFile(p) as z:xml_texts[key]='\n'.join(html.unescape(z.read(n).decode('utf-8')) for n in z.namelist() if n.endswith('.xml'))
  except Exception as e:errors.append(f'{key}: extraction failed {e}')
# Explicit whitelist prevents alias-renaming from reintroducing reversible cost/margin fields.
allow=json.loads((W/'external_field_whitelist.json').read_text());rename={'总部选品商品名':'商品推荐名称','建议零售价_XP03':'建议零售价','Suwa终审':'总部终审'}
fb=next(F.glob('*.xlsx'));wb=openpyxl.load_workbook(fb,data_only=False);fr_rows={};privacy=[]
for ix,s in enumerate(wb,1):
 hs=[c.value for c in s[1]];permitted={rename.get(h,h) for h in allow[str(ix)]}|{'店长/加盟商同意或不同意','总部终审','执行状态'}
 if not set(hs)<=permitted:privacy.append(f'{s.title}:not whitelisted {set(hs)-permitted}')
 if s.sheet_state!='visible' or any(x.hidden for x in s.column_dimensions.values()) or any(x.hidden for x in s.row_dimensions.values()):privacy.append(s.title+':hidden cells')
 for row in s:
  for c in row:
   if c.data_type=='f' or c.comment or c.hyperlink:privacy.append(f'{s.title}/{c.coordinate}:formula/comment/link')
 fr_rows[s.title]=rows(s)
if list(wb.defined_names):privacy.append('defined names present')
wb.close()
# Check text and decoded XML; cost, supplier, other-store and generic rule fields are all disallowed.
secret=re.compile(r'成本|毛利|供货价|采购价|核价|供应商|参考渠道|得库|国贸|多店|连锁门店|他店|全网总销|权重|阈值|红线|按标价\s*5折|三层去重|相似度|WA0\d|Suwa|双确认')
for key,t in {**texts,**{k+':xml':v for k,v in xml_texts.items()}}.items():
 if key.startswith('franchisee/'):
  for m in secret.finditer(t):privacy.append(f'{key}:{m.group()}')
# Internal only-name policy, including every workbook/JSON/PDF, not just filenames.
rule=re.compile(r'10%\s*(?:下架)?红线|20%\s*推广|服务30[%／/].*商品50|30[/－-]50[/－-]20|神价40%|按标价\s*5折|相似度\s*[≥≤]|权重.{0,10}\d|阈值\s*[:：=]\s*[\d{]|\bREFQ\s*=')
rulehits=[]
for key,t in texts.items():
 if key.startswith('internal/'):
  for m in rule.finditer(t):rulehits.append(f'{key}:{m.group()}')
if list(I.glob('*.py')):rulehits.append('code shipped')
# Every source row, not the reviewer-maintained list, determines package requirements.
p=next((O/'internal_supplements').glob('今日修改明细*.xlsx'));wb=openpyxl.load_workbook(p,data_only=True);cands=rows(wb['待报名SKU候选']);wb.close()
ib=next(I.glob('*.xlsx'));wb=openpyxl.load_workbook(ib,data_only=True);itables={s.title:rows(s) for s in wb};wb.close();si=itables[g.NINE[4]];sf=fr_rows[g.NINE[4]]
packerrors=[];sourcehashes={};packages=[]
for idx,d in enumerate(cands):
 p=R/'exports_activity'/d['原始文件'];sourcehashes[p.name]=sha(p)
 raw=g.df(p) # custom raw header is row 2, use openpyxl below instead
 w=openpyxl.load_workbook(p,read_only=True,data_only=True);rs=list(w.active.values);w.close();src=dict(zip(rs[1],rs[int(d['原始Excel行'])-1]));pack=src.get('是否组包')=='是'
 for view,x in [('supplement',d),('internal',si[idx]),('franchisee',sf[idx])]:
  if x.get('是否组包')!=src.get('是否组包') or str(x.get('组包件数'))!=str(src.get('组包件数')):packerrors.append(f'{idx+2}/{view}:package mismatch')
  if pack:
   if any(x.get(k) is not None for k in ['原价','建议活动价']):packerrors.append(f'{idx+2}/{view}:unverified bundle price')
   if '组包' not in str(x.get('规格名称')) or '否' not in str(x.get('可执行')) or '待核' not in str(x.get('折扣')):packerrors.append(f'{idx+2}/{view}:not blocked')
   if view!='franchisee' and x.get('参考供货价') is not None:packerrors.append(f'{idx+2}/{view}:single cost used as bundle')
 if pack:packages.append({'row':idx+2,'source':p.name,'source_row':d['原始Excel行'],'子活动ID':sid(src.get('子活动ID')),'组包件数':src.get('组包件数'),'original_price_unknown':True,'execution_blocked':True})
if len(packages)!=19:packerrors.append(f'expected 19 packages got {len(packages)}')
# Cost basis check is recomputed, not waived. Unverified bundle basis must be unknown/blocked.
cb=g.CostBasis(cfg.get('hot_db'));costerrors=[];nonpack_count=0
for sn in g.DISCOUNT_SHEETS:
 for n,d in enumerate(itables[sn],2):
  if sn==g.NINE[4] and d.get('是否组包')=='是':
   if d.get('参考供货价') is not None or '否' not in str(d.get('可执行')):costerrors.append(f'{sn}/{n}:bundle basis unsafe')
   continue
  expected,src,ret=cb.get(d.get('条形码'),d.get('商品名称',''),d.get('规格名称',''))
  if expected!=g._num(d.get('参考供货价')) or str(d.get('成本依据') or '') not in (src,'不适用（活动级）'):costerrors.append(f'{sn}/{n}:source basis mismatch')
  nonpack_count+=1
setcheck(39,not costerrors and not packerrors,f'同包装复算：非组包{nonpack_count}行独立核价；19条组包整包参考价未知且禁止执行，不拿单价比整包；错误={costerrors+packerrors}')
# Real amount/units check: reconstruct the original E1 financial facts independently.
e1=g.df(next((R/'exports').glob('门店财务明细*.csv')));sums={k:sum(Decimal(str(v)) for v in e1[k]) for k in ['营业额','收入','实付交易额','商家补贴金额','有效订单数','已取消订单数']}
expected={'营业额':Decimal('7269.12'),'收入':Decimal('4347.72'),'实付交易额':Decimal('4619.27'),'商家补贴金额':Decimal('2591.85'),'有效订单数':Decimal('176'),'已取消订单数':Decimal('5')}
nums_ok=sums==expected
for aud in ['internal','franchisee']:
 t=texts[aud+'/洣江店_运营看板.html']
 nums_ok=nums_ok and all(str(v) in t for v in ['7269.12','4347.72','4619.27','2591.85','176','961','3496','3512'])
setcheck(51,nums_ok and not packerrors,'E1六字段Decimal独立求和、两版核心数与19条原始包装口径逐行一致；整包未报价，非执行完整性PASS。'+str(packerrors))
promo_ok=True
for aud in ['internal','franchisee']:
 t=texts[aud+'/洣江店_运营看板.html'];r=fr_rows[g.NINE[5]] if aud=='franchisee' else itables[g.NINE[5]]
 promo_ok=promo_ok and all(x in t for x in ['409.10','74.57','进店/曝光','6.11%','4.81%','未完成流水对账']) and '曝光/进店' not in str(r) and '待补证' not in str(r)
setcheck(60,nums_ok and promo_ok and not packerrors,'页面409.10/74.57与6.11%/4.81%方向核对；未完成真实流水对账；两版整包待核信息一致，不冒充单件报价。')
# Existing predicates cannot hide failed extraction or costs under renamed headers.
setcheck(42,items[42]['status']=='PASS' and not errors and not privacy and not rulehits,'全部stage文本/XLSX逐格及XML/PDF全文提取；ZIP逐字节同stage；隐私/规则/提取错误='+str(privacy+rulehits+errors))
setcheck(57,items[57]['status']=='PASS' and not rulehits,'本店Suwa仅引用决定有效；纪律引用说明保留；脚本/阈值正文移非成包工作区；全文件正文检查='+str(rulehits))
for i in [68,69,70]:setcheck(i,items[i]['status']=='PASS' and not errors and not privacy,'外部字段白名单、逐格/隐藏项/公式/元数据/XML/PDF全文检查；可逆成本和毛利字段0；违规='+str(privacy+errors))
# Do not improve quote completeness or invent a West Factory signoff.
assert items[15]['status']=='FAIL' and items[33]['status']=='FAIL'
setcheck(71,False,'修订暂存待西厂复审；真实输入及未核组包报价门禁仍FAIL，不自签审核，不等于Suwa终审')
result['items']=[items[i] for i in range(1,72)];result['passed']=sum(x['status']=='PASS' for x in result['items']);result['ok']=result['passed']==71
result['semantic_revision']='gates_mijiang_revision_20261107.py; original preserved in WA08_71_gate_原脚本复跑.json'
result['generated_Asia_Shanghai']=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat()
dump(O/'WA08_71_gate.json',result)
dump(O/'review/修订_全文件安全与包装复核.json',{'files':scan_files,'xlsx_decoded_xml_checked':list(xml_texts),'extraction_errors':errors,'external_violations':privacy,'internal_rule_violations':rulehits,'package_errors':packerrors,'package_pending':packages,'raw_source_hashes':sourcehashes,'core_recomputed':sums,'cost_comparator_errors':costerrors,'numeric_inverse_review':'外部逐列白名单投影；未保留成本/别名/毛利/参考渠道/来源/销量；数值只在公开价格、活动上限、库存、销量、数量、排名等许可字段。未以数字碰巧相等误判价格泄露。'})
print(f'修订真实门禁 {result["passed"]}/71')
for x in result['items']:
 if x['status']=='FAIL':print(f'#{x["id"]} FAIL {x["detail"]}')
if privacy or rulehits or packerrors or errors:raise SystemExit(3)
