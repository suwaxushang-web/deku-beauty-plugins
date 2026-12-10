#!/usr/bin/env python3
"""洣江单包71项门禁 v4，西厂第3轮技术整改（2026-11-07）。
承接v3所有业务判断；恢复口径版本非空检查；#43必须绑定本次真实worker退出码与新自检，不手改旧FAIL。
#71仍要求西厂对新哈希终验；旧v2/v3不回改；所有操作只读本地数据、不触美团。"""
from pathlib import Path
from decimal import Decimal
from datetime import datetime
from zoneinfo import ZoneInfo
import json,re,zipfile,hashlib,sys,openpyxl
sys.path.insert(0,str(Path(__file__).resolve().parent))
import gates_wa08 as g
from wa08_text import extract,pack_files,scan,RULE_CITATION
from nine_sheets import NINE,DISCOUNT_SHEETS,_num,zhe,CostBasis
O=Path('/workspace/out_mijiang_20261107');R=Path('/workspace/mijiang_20261107')
PACK='洣江店_整套包';S=O/'stage_single'/PACK;ZP=O/'洣江店_整套包_20261107.zip';RV=O/'review'
XL=S/'洣江店_今日修改明细_九板块_20261107.xlsx';DB=S/'洣江店_运营看板.html';NP=S/'新品推荐_小新选品.html';SM=S/'00_先看这里_给老板的摘要.md';DATA=S/'数据'
def dump(p,a):p.write_text(json.dumps(a,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def sid(x):return str(x or '').removesuffix('.0')
def rows(s):
    hr=next(i for i,r in enumerate(s.iter_rows(max_row=10,values_only=True),1) if list(r[:2])==['动作分区','确认状态'])
    HDR[s.title]=hr;hs=[c.value for c in s[hr]];return [dict(zip(hs,r)) for r in s.iter_rows(min_row=hr+1,values_only=True)]
HDR={}  # 各表列名所在行；下方逐行报错的行号统一换算为真实Excel行号
# 0. 打包：stage逐字节进ZIP并回读核对
with zipfile.ZipFile(ZP,'w',zipfile.ZIP_DEFLATED) as z:
    for p in sorted(S.rglob('*')):
        if p.is_file():z.write(p,f'{PACK}/{p.relative_to(S)}')
with zipfile.ZipFile(ZP) as z:actual={n.split('/',1)[1]:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist() if not n.endswith('/')}
expected={str(p.relative_to(S)):sha(p) for p in S.rglob('*') if p.is_file()};assert actual==expected
manifest={'zip':str(ZP),'size_bytes':ZP.stat().st_size,'zip_sha256':sha(ZP),'files':{k:{'sha256':v,'bytes':(S/k).stat().st_size} for k,v in sorted(expected.items())},'zip_stage_equal':True,
          'rule_basis':'Suwa t242u：推广流水无入口豁免；官方活动缺日期注明；组合装按后台官方价；Suwa 2026-11-07 t236u：单包；供货价/供应商/他店数据公开；仅内部打分规则不进包；t238u（据小库转述）确认货盘公开+两包合一+#57条款名-only','gate':'gates_mijiang_singlepack_v4_20261107.py','gate_sha256':sha(Path(__file__))}
dump(O/'整套包_manifest_20261107.json',manifest)
# 1. 原门禁实现先跑（输入类原样沿用）
cfg=g.load(O/'transaction_config.json',{});base=g.audit(R,O,cfg)
dump(O/'WA08_71_gate_原脚本复跑_整套包前.json',base)
items={x['id']:x for x in base['items']}
def put(i,ok,t):items[i]={'id':i,'status':'PASS' if ok else 'FAIL','detail':'[整套包重判] '+str(t)}
# #43：实际生产入口写出的worker过程结果与自检证据，不采用旧报告置换PASS。
we=g.load(O/'worker_rerun_evidence_round4.json',{})
worker_ok=False;worker_why=[]
try:
    wrp=Path(we['worker_result_file']);wp=Path(we['selfcheck_file']);cp=Path(we['config_file'])
    wr=g.load(wrp,{});wc=g.load(cp,{})
    lines=wp.read_text().splitlines();passed_lines=[x for x in lines if x.startswith('PASS\t')];failed_lines=[x for x in lines if x.startswith('FAIL\t')]
    checks=[sha(wrp)==we['worker_result_sha256'],sha(wp)==we['selfcheck_sha256'],sha(cp)==wr['config_sha256'],str(wc.get('mt_id'))==str(cfg.get('mt_id')),wr.get('returncode')==0,wr.get('worker_script_sha256')==sha(Path(wr.get('worker_script','__missing__'))),wr.get('selfchecks',{}).get('review/'+wp.name)==sha(wp),bool(passed_lines),not failed_lines]
    checks.extend(sha(path)==h for path,h in wr.get('script_bindings',{}).items())
    checks.append(bool(wr.get('script_bindings')))
    for key,entry in we.get('original_input_bindings',{}).items():
        checks.extend([sha(entry['original'])==entry['sha256'],sha(entry['worker_copy'])==entry['sha256']])
    checks.append(bool(we.get('original_input_bindings')))
    worker_ok=all(checks);worker_why=[f'worker真实退出码={wr.get("returncode")}',f'新自检={len(passed_lines)}/{len(passed_lines)+len(failed_lines)} PASS',f'FAIL={failed_lines[:4]}',f'文件/代码/本店/原输入哈希条件={checks}']
except Exception as e:
    wr=g.load(Path(we.get('worker_result_file','__missing__')),{})
    worker_why=[f'真实worker退出码={wr.get("returncode","未取得")}；未完成新自检闭环：{e}；详真实运行日志，不伪造PASS']
put(43,worker_ok,'；'.join(worker_why))

# 2. 全文提取
texts={};errors=[]
for p in pack_files(S):
    try:texts[str(p.relative_to(S))]=extract(p)
    except Exception as e:errors.append(f'{p.name}:提取失败 {e}')
with zipfile.ZipFile(XL) as z:xmltext='\n'.join(z.read(n).decode('utf-8','ignore') for n in z.namelist() if n.endswith('.xml'))
dh=texts.get('洣江店_运营看板.html','');nh=texts.get('新品推荐_小新选品.html','');sm=texts.get('00_先看这里_给老板的摘要.md','')

# v3 t242u 授权证据与条件：不篡改原输入或v2，仅在已具事实条件下调整指定项。
ex=g.load(R/'t242u_rule_exemptions.json',{})
def file_bound(path,expected):
    p=Path(path or '__missing__');return p.is_file() and sha(p)==expected
exauth=file_bound(ex.get('source_file'),ex.get('source_sha256'))
if exauth:
    decision=Path(ex['source_file']).read_text()
    exauth='Suwa t242u' in decision and '后台没有给导出的话就不用' in decision and '就直接按官方的一个价格去进行申报' in decision
if items[15]['status']!='PASS':
    promo_ok=exauth and ex.get('no_export_entry') is True and file_bound(ex.get('no_export_proof'),ex.get('no_export_proof_sha256')) and '后台无导出入口·按规则豁免' in sm and '后台无导出入口·按规则豁免' in dh
    put(15,promo_ok,'Suwa t242u：后台无导出入口·按规则豁免；已有本地截图与决策哈希绑定；页面金额不冒充流水对账' if promo_ok else '无入口豁免条件/授权/标注证据不齐')
if items[33]['status']!='PASS':
    aa=g.load(DATA/'活动与报价_A1_A2_A3.json',{}).get('进行中活动明细',[])
    xx=[r for r in aa if len(re.findall(r'\d{4}-\d{2}-\d{2}',str(r.get('活动时间') or '')))<2]
    ids={sid(r.get('活动ID')) for r in xx}
    # 原脚本只报两项日期错误时才可套用；其他字段或原表行数错误不可被豁免。
    old_errors=set(str(items[33].get('detail','')).split(';'))
    date_ok=(exauth and old_errors<=set(['时间缺值','起止日期缺失']) and bool(aa) and len(xx)==60 and ids==set(ex.get('official_activity_ids_without_dates',[])) and len(ids)==7 and all(r.get('活动时间')=='官方活动·后台不显示起止时间' and ('招商平台' in str(r.get('活动类型')) or '神价' in str(r.get('活动类型'))) for r in xx) and '官方活动·后台不显示起止时间' in sm and '官方活动·后台不显示起止时间' in dh)
    put(33,date_ok,f'Suwa t242u：7个官方活动60行已标「官方活动·后台不显示起止时间」；不猜日期，其余字段/原表行数沿用原核验；条件={date_ok}')
def official_bundle(r):
    p=R/'exports_activity'/r['原始文件'];w=openpyxl.load_workbook(p,read_only=True,data_only=True);rs=list(w.active.values);w.close()
    src=dict(zip(rs[1],rs[int(r['原始Excel行'])-1]));price=_num(src.get('报名价'));orig=_num(src.get('原价/元'))
    return (exauth and src.get('是否组包')=='是' and price is not None and price==_num(r.get('建议活动价')) and orig==_num(r.get('原价')) and r.get('参考供货价') is None and '待核' not in str(r.get('确认状态')) and '待Suwa双确认' in str(r.get('确认状态')) and '按后台官方价可申报' in str(r.get('可执行')) and ('按官方价申报' in str(r.get('折扣')) if orig is None else str(r.get('折扣'))==zhe(orig,price)))

# 3. 工作簿契约（5.4.1）：严格九表(原名原序)，不另加说明sheet；仅1个xlsx
xls=[p for p in S.rglob('*') if p.suffix.lower() in ('.xlsx','.xls','.xlsm','.xlsb')]
wb=openpyxl.load_workbook(XL,data_only=False)
book_bad=[]
if len(xls)!=1:book_bad.append(f'需仅1工作簿，现{len(xls)}')
if wb.sheetnames!=NINE:book_bad.append(f'sheet须恰好九张原名原序，现{wb.sheetnames}')
for s in wb:
    for row in s:
        for c in row:
            if c.data_type=='f':book_bad.append(f'{s.title}/{c.coordinate}:公式')
T={s:rows(wb[s]) for s in NINE if s in wb.sheetnames};wb.close()
nine_ok=not book_bad and len(T)==9
# 4. 折扣逐款（4/5/9）
disc_bad=[];counts=[]
for sn in DISCOUNT_SHEETS:
    for i,r in enumerate(T.get(sn,[]),HDR.get(sn,1)+1):
        if sn==NINE[4] and r.get('是否组包')=='是':
            if not official_bundle(r):disc_bad.append(f'{sn}/{i}:组包后台官方价/授权/双确认状态/原价不造数核验未通过')
            continue
        z=str(r.get('折扣') or '').strip();o=_num(r.get('原价'));a=_num(r.get('建议活动价'))
        if not z.endswith('折') or o is None or o<=0 or a is None:disc_bad.append(f'{sn}/{i}:必须是逐款数值折扣，待核不能代替')
        elif z!=zhe(o,a):disc_bad.append(f'{sn}/{i}:折扣算术不符')
        if _num(r.get('参考供货价')) is None and str(r.get('备注') or '')!='成本价未查到，折扣照做' and r.get('是否组包')!='是':disc_bad.append(f'{sn}/{i}:无成本缺指定备注')
    if T.get(sn):counts.append((sum(_num(r.get('参考供货价')) is not None for r in T[sn]),len(T[sn])))
bundle_disc=[x for x in disc_bad if x.startswith(NINE[4])]
# 5. 组包对原表逐行 + 同包装成本复算（公开供货价须与热库一致）
pk_err=[];packages=[]
for idx,d in enumerate(T.get(NINE[4],[])):
    excel_row=idx+HDR.get(NINE[4],1)+1
    p=R/'exports_activity'/d['原始文件'];w=openpyxl.load_workbook(p,read_only=True,data_only=True);rs=list(w.active.values);w.close()
    src=dict(zip(rs[1],rs[int(d['原始Excel行'])-1]));pack=src.get('是否组包')=='是'
    if d.get('是否组包')!=src.get('是否组包') or str(d.get('组包件数'))!=str(src.get('组包件数')):pk_err.append(f'{excel_row}:组包口径不符')
    if pack:
        if not official_bundle(d):pk_err.append(f'{excel_row}:组包官方价与原表不符或缺双确认标注')
        packages.append({'row':excel_row,'子活动ID':sid(src.get('子活动ID')),'组包件数':src.get('组包件数')})
if len(packages)!=19:pk_err.append(f'组包应19条，实{len(packages)}')
cb=CostBasis(cfg.get('hot_db'));cost_err=[];nonpack=0
for sn in DISCOUNT_SHEETS:
    for n,d in enumerate(T.get(sn,[]),HDR.get(sn,1)+1):
        if sn==NINE[4] and d.get('是否组包')=='是':continue
        e,src,_=cb.get(d.get('条形码'),d.get('商品名称',''),d.get('规格名称',''))
        if e!=_num(d.get('参考供货价')) or str(d.get('成本依据') or '') not in (src,'不适用（活动级）'):cost_err.append(f'{sn}/{n}')
        nonpack+=1
put(39,not cost_err and not pk_err,f'同包装复算：非组包{nonpack}行公开供货价与最新热库逐行一致；19条组包按后台原表官方价，不核成本或真实整包原价，仍待Suwa双确认；错误={(cost_err+pk_err)[:10]}')
# 6. 规则文本（唯一脱敏对象）全包扫描：文本+XLSX XML
RULE=re.compile(r'10%\s*(?:下架)?红线|20%\s*推广|服务30[%／/].*商品50|30[/－-]50[/－-]20|神价40%|按标价\s*5折|相似度|权重|阈值\s*[:：=]?\s*[\d{]|阈值|红线|满分|分档|封顶|分界线|打分公式|评分公式|\bREFQ\s*=|原型暂用|待定阈值|5\.(?:1[0-8]|[1-9])条|第\s*5\.\d+\s*条|#5\d号条款|三层去重')
rulehits=[f'{k}:{m.group()}' for k,t in {**texts,'xlsx:xml':xmltext}.items() for pat in (RULE,RULE_CITATION) for m in pat.finditer(t)]
code=[p.name for p in S.rglob('*') if p.suffix in ('.py','.mm','.docx') or p.name.startswith('执行纪律')]
bad_words=scan(S,counts)
put(38,nine_ok and not any('匹配声明' in x for x in bad_words),f'按表实算={counts}；匹配声明核对={[x for x in bad_words if "匹配声明" in x]}')
put(42,nine_ok and not errors and not bad_words and not rulehits and not code,f'单包全部文本/XLSX逐格+XML/PDF全文提取；禁词={bad_words[:10]}；规则文本={rulehits[:10]}；代码/规则附件={code}；提取错误={errors}')
# 7. 其余输出项逐项实测
ck=g.load(O/'inputs/exports_check.json',{});diffs=ck.get('diffs')
put(16,isinstance(diffs,list) and all(str(d.get('项目')) in dh for d in diffs) and (not diffs or '以表格为准' in dh),f'表页差异{len(diffs or [])}项均入看板')
m=g.load(R/'catalogue_provenance.json',{});cbad=[]
for k in ('hot_db','deku','sales_summary'):
    a=m.get(k,{});p=Path(a.get('file','__x__'))
    if not p.is_file() or a.get('sha256')!=sha(p) or p.name not in dh or str(a.get('取数日')) not in dh or str(a.get('行数')) not in dh:cbad.append(k)
put(40,not cbad,f'货盘/汇总/热库来源文件、取数日、行数在看板，哈希一致；缺={cbad}')
put(44,all(x in sm for x in ('核对材料，不是执行单','待西厂终验')) and '店铺整套包（核对版）' in dh,'单包命名「整套包」，摘要与看板标明核对版、非执行单、待西厂终验')
put(45,'店铺综合评分' in dh and '货盘评分' in dh,'看板双评分（只显示得分结果）')
put(46,bool(dh and nh) and dh!=nh and '店铺综合评分' not in nh,'新品页≠看板，新品页无店铺综合评分')
put(49,SM.is_file() and SM.stat().st_size>50,f'摘要={SM.name}')
put(50,nine_ok and not disc_bad,f'单包1个xlsx，九表齐；4/5/9逐款折扣；问题{len(disc_bad)}条（组包{len(bundle_disc)}条）：{disc_bad[:6]}')
e1=g.df(next((R/'exports').glob('门店财务明细*.csv')));sums={k:sum(Decimal(str(v)) for v in e1[k]) for k in ['营业额','收入','实付交易额','商家补贴金额','有效订单数','已取消订单数']}
exp={'营业额':Decimal('7269.12'),'收入':Decimal('4347.72'),'实付交易额':Decimal('4619.27'),'商家补贴金额':Decimal('2591.85'),'有效订单数':Decimal('176'),'已取消订单数':Decimal('5')}
nums_ok=sums==exp and all(v in dh and v in sm for v in ['7269.12','4347.72','4619.27','2591.85','176','961','3496','3512'])
put(51,nums_ok and not pk_err,f'E1六字段Decimal独立求和={ {k:str(v) for k,v in sums.items()} }；看板/摘要核心数一致；组包口径逐行={pk_err[:5]}')
put(52,'货盘诊断' in dh and all(x in dh for x in ('货盘组成','热销覆盖','最缺品类','需补货')),'看板货盘诊断四卡组')
rb=[];r8=T.get(NINE[7],[])
for i,r in enumerate(r8,HDR.get(NINE[7],1)+1):
    st=_num(r.get('库存'));lv=str(r.get('级别') or '')
    if st is None or (st==0 and '紧急' not in lv) or (1<=st<=5 and '关注' not in lv) or (st>=999 and '待核' not in lv):rb.append(i)
put(53,bool(r8) and not rb,f'板块8补货级别逐行核对，异常{rb[:10]}')
npb={}
for r in T.get(NINE[2],[]):
    if r.get('分区')=='新品推荐':npb[r.get('板块')]=npb.get(r.get('板块'),0)+1
put(54,len(npb)==8 and all(20<=v<=30 for v in npb.values()),f'板块3新品八板块数量={npb}')
# #55（新5.12.4口径）：诊断事实数据可进整套包（货盘公开）；仅内部打分阈值/法子/权重不进包；店型未确认时②偏多/偏少判断不外显(4.9)
dg=g.load(DATA/'货盘诊断.json',{});sc=g.load(DATA/'货盘评分.json',{})
req=['①三态','①板块组成','①价格带×板块','①店内一级分类','①平台类目','②定位对比_板块','②定位对比_价格带','③热销覆盖_板块','③热销覆盖_明细','④最缺品类','④最缺细类','④需补货','④关注_最缺品类断货无销','④已下架_重新上架判定','缺口']
have=[k for k in req if dg.get(k)];internal=[k for k in ('阈值','②角色结构_内部参考') if k in dg]
pos_left=[]
if '待确认' in str(dg.get('店型','')) or '待确认' in str(sc.get('店型','')):
    for k in ('②定位对比_板块','②定位对比_价格带','④最缺品类'):
        for r in dg.get(k,[])[1:]:
            pos_left+=[f'{k}:{v}' for v in r if isinstance(v,str) and v.startswith(('偏多','偏少'))]
    pos_left+=[f'执行建议:{m}' for m in re.findall(r'本店该品类偏[多少]',texts.get('数据/货盘执行建议.json',''))]
version_ok=g.good(sc.get('口径版本'))
dims_ok=len(sc.get('维度',{}))==6 and all('得分率' in v for v in sc.get('维度',{}).values())
put(55,len(have)==len(req) and not internal and not pos_left and dims_ok and version_ok,f'新5.12.4口径：诊断事实组{len(have)}/{len(req)}进包（货盘公开）；内部打分组在包内={internal}（应为空）；店型待确认下残留偏多/偏少判断={pos_left[:5]}；六维评分={len(sc.get("维度",{}))}；口径版本非空={version_ok}')
gap_hdr=all(x in sm for x in ('缺口项','原因分类','已试路径','影响板块','替代口径','谁来补','预计补采时间','是否阻断上线'))
put(56,gap_hdr,'摘要附缺口与补证责任表八字段')
put(57,not rulehits and not code,f'仅引用条款名（#57条款名-only：据小库转述 Suwa t238u 已确认）；内部打分规则正文/阈值/权重/条款号不在包内；命中={rulehits[:5]}')
h=g.load(DATA/'评分历史.json',[]);h=h.get('items',[]) if isinstance(h,dict) else h
ent=[x for x in h if x.get('mt_id')==str(cfg['mt_id']) and x.get('date8')==str(cfg['date8'])]
put(58,len(ent)==1 and all(g.good(ent[0].get(k)) for k in ('口径版本','店铺综合评分','货盘评分','各项得分率')),'评分历史本期唯一，含双分/得分率')
png=RV/'整套包_看板首屏.png';pdf=S/'洣江店_运营看板.pdf'
put(59,not list(S.rglob('*.pdf')) and DB.is_file() and XL.is_file() and SM.is_file() and png.is_file() and png.stat().st_size>1000 and ZP.stat().st_size>1000,'Suwa t244u：整套包无PDF；HTML／严格九板块Excel／MD与内部审阅PNG／ZIP均存在')
t6=str(T.get(NINE[5],[]))
put(60,nums_ok and all(x in dh for x in ['409.10','74.57','进店/曝光','6.11%','4.81%','未完成流水对账']) and '曝光/进店' not in t6 and '待补证' not in t6,'推广页面数409.10/74.57、6.11%/4.81%方向核对；未完成真实流水对账')
noconf=[s for s,rs in T.items() if not rs or not all(CONFIRM in str(r.get('确认状态')) for r in rs)] if (CONFIRM:='待Suwa双确认') else []
put(61,nine_ok and not noconf,f'九板块每行确认栏；工作簿契约问题={book_bad[:5]}；缺确认={noconf}')
a=g.load(DATA/'货盘执行建议.json',{});eb=[]
n3=T.get(NINE[2],[])
for key,label in [('建议重新上架','建议重新上架'),('建议补充商品','货盘建议补充商品')]:
    act={(str(x.get('商品名称') or ''),str(x.get('规格名称') or '')) for x in n3 if x.get('分区')==label}
    want={(str(x.get('商品名称') or ''),str(x.get('规格名称') or '')) for x in a.get(key,[])}
    if not want or act!=want or sum(x.get('分区')==label for x in n3)!=len(a.get(key,[])):eb.append(label)
hits=sum(g.good(r.get('货盘补货原因')) for r in r8)
if hits!=len(a.get('建议补货',[])):eb.append(f'补货原因{hits}/{len(a.get("建议补货",[]))}')
put(62,nine_ok and '货盘体检' in dh and not eb,f'板块3重新上架/补充商品、板块8补货原因与货盘源逐款核对；问题={eb}')
put(63,nine_ok and not disc_bad,f'活动价复核(板块4)与报名候选(板块5)逐行验证；19条组包按后台官方价，不核成本或真实整包原价；问题={disc_bad[:6]}')
wb2=[]
for sn,rs in T.items():
    cs=[c for c in (rs[0].keys() if rs else []) if any(k in str(c) for k in ('原因','为什么','建议','待执行动作','推荐理由','备注','风险项'))]
    if not cs or any(not any(g.good(r.get(c)) for c in cs) for r in rs):wb2.append(sn)
put(64,nine_ok and '为什么' in dh and not wb2,f'每板块每行有原因/动作；缺={wb2}')
put(65,nine_ok and not noconf and CONFIRM in sm,'单包：确认方式改为今日修改明细逐行「待Suwa双确认」栏（原加盟商微信确认页随双版本取消）')
put(66,'只建议' in dh and '只建议' in sm,'看板与摘要脚注「只建议，未改线上」')
put(67,not code,f'无纪律全文/脑图/脚本：{code}')
put(68,not rulehits and not errors,'新规则：全包仅需屏蔽内部打分规则；扫描命中0（供货价/供应商/他店数据按规则公开）' if not rulehits else f'规则文本命中{rulehits[:10]}')
put(69,not cost_err,'新规则：供货价/来源公开；公开供货价与最新热库逐行一致（不再要求删除）' if not cost_err else f'公开供货价不一致{cost_err[:10]}')
SCORE=re.compile(r'权重|阈值|满分|公式|分档|封顶|分界|内部口径')
sh=[f'{k}:{m.group()}' for k in ('洣江店_运营看板.html','数据/货盘评分.json','数据/评分历史.json') for m in SCORE.finditer(texts.get(k,''))]
put(70,not sh,f'评分块只显示总分/各维度得分，无权重/阈值/档位/公式；命中={sh}')
# t242u指定四项按条件重判；#41保留聚合，#43绑定真实新worker，不自动连带PASS。
put(71,False,'上一版西厂复核结论「需修改」（/workspace/xichang_reviews/WA08_洣江店整套包复核第3轮_20261107.md）；本次已按t242u/t244u及复核意见整改，新ZIP尚未交西厂复审，不能沿用旧结论作PASS；不自签，不等于Suwa双确认')
DISC={41:'原入口全量输入硬门禁判法保留，未改原始A3日期或旧取数契约；不得仅因指定项豁免自动放行',43:'真实worker过程结果及新自检闭环按证据判断；不接受旧记录手改PASS'}
for i,why in DISC.items():
    if items[i]['status']=='FAIL':items[i]['detail']=f'【如实披露·{why}】'+items[i]['detail']
res={'ok':False,'phase':'all','passed':0,'total':71,'items':[items[i] for i in range(1,72)],'base_gate':base.get('base_gate'),
     'semantic_revision':'gates_mijiang_singlepack_v4_20261107.py（v2/v3原样保留）；原脚本结果另存 WA08_71_gate_原脚本复跑_整套包前.json',
     'rule_change':'Suwa t242u三项新规＋t244u不出PDF；西厂第3轮技术整改：恢复口径名称非空、评分保留等级、真实worker过程证据；其余业务判法保留','generated_Asia_Shanghai':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat()}
res['passed']=sum(x['status']=='PASS' for x in res['items']);res['ok']=res['passed']==71
dump(O/'WA08_71_gate.json',res)
dump(RV/'整套包_全文件安全复核.json',{'files':manifest['files'],'rule_hits':rulehits,'extraction_errors':errors,'bad_words':bad_words,'package_pending':packages,'cost_errors':cost_err,'core_recomputed':sums})
print(f'整套包真实门禁 {res["passed"]}/71')
for x in res['items']:
    if x['status']=='FAIL':print(f'#{x["id"]} FAIL {x["detail"][:300]}')
print(json.dumps({k:manifest[k] for k in ('zip','size_bytes','zip_sha256')},ensure_ascii=False))
