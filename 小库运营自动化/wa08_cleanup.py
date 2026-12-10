"""Presentation cleanup only; unknown data stays explicitly pending, never fabricated.
Run before profile PDF/self-check and again after score/huopan/nine-table injection.
"""
from pathlib import Path
import re,json,html
from bs4 import BeautifulSoup,Comment
FR_NOTE='价格及渠道以总部逐款核价为准'
OLD=re.compile(r'已 24 小时营业|雨天配送费 \+3|配送费 \+3 元|10档|3,051\.19|50,155|升级钻石')
PLACE=re.compile(r'(?<![A-Za-z0-9_])(?:nan|None|NaN|TODO)(?![A-Za-z0-9_])')
def plain(s):
 s=PLACE.sub('待补证',str(s));s=s.replace('页面未取','页面证据待补').replace('未取','来源证据待补').replace('未读','来源核对待补')
 return OLD.sub('旧模板示例已移除（本店以实测为准）',s)
def external(s):
 # 只移除内部规则片段；经营数字、成本、供应商和他店名一律原样保留。
 s=plain(s)
 from wa08_text import RULE_CITATION
 s=RULE_CITATION.sub("诊断依据名称",s)
 s=re.sub(r'(?:按|条款|第|(?<!不)见)\s*\d+\.\d+(?:\.\d+)?|WA\s*0?\d+', '', s)
 s=re.sub(r'[^；;，,。\n]*(?:权重|阈值|满分|得分\s*/\s*满分|公式|封顶|相似度|三层去重|算法推导|分档|红线|强转化|强曝光|强覆盖|强利润|1\+2\+3\+4|档位分界|等级区间|神价40%线)[^；;，,。\n]*', '内部方法不随包', s)
 return s
def html_clean(path,fr):
 p=Path(path);orig=p.read_text();soup=BeautifulSoup(orig,'html.parser')
 if fr:
  for tag in list(soup.find_all(['details','p','li'])):
   if tag.parent and re.search('权重|阈值|公式|满分|相似度|三层去重',tag.get_text()):
    # Remove derivation, not true shop scores or product rows.
    if tag.name=='details' or (tag.name in ('p','li') and '本店在售' not in tag.get_text()):
     tag.clear();tag.append('具体商品、现象与建议动作见九表明细；只建议，未改线上。')
 if fr and '运营看板' in p.name and soup.select('.sc-dims'):
  # XP03 review pack: expose scores and own-store observations, never ranking cutoffs/reference splits.
  out=p.parents[2]
  cp=out/'transaction_config.json'
  cfg=json.loads(cp.read_text()) if cp.exists() else {}
  if (cfg.get('newprod') or {}).get('source_kind')=='XP03':
   ip=out/'inputs/store_score_input.json';si=json.loads(ip.read_text()) if ip.exists() else {};m=si.get('_meta') or {}
   mandatory=m.get('must_report_scope') or {}
   observations={
    '经营规模与增长':f'本期有效订单 {m.get("orders30","待核")} 单；经营金额和实际日期范围见汇总。先核库存与供给，再评估增长动作。',
    '流量转化':f'原表曝光 {m.get("exp30","待核")}、进店 {m.get("enter30","待核")}、下单人数 {m.get("order_users30","待核")}；下单人数与有效订单数口径不同，不强行对齐。',
    '货盘':f'本店商品导出 {m.get("products_rows","待核")} 个规格，售卖中 {m.get("on_sale","待核")} 个；逐款问题见库存与新品明细。',
    '库存与商品质量':f'0库存在售 {m.get("zero_stock","待核")} 个规格；先核实物，再决定补货。低质与不可售项目按实际平台原因复核。',
    '体验分与履约':f'平台体验分 {si.get("exp_score","待核")}；评价 {m.get("reviews","待核")} 条。设置时长与实际营业表现分开核对。',
    '营销效率':f'活动名称明确含必报的项目，已报 {mandatory.get("registered","待核")}/{mandatory.get("total","待核")}；报名候选并非已确认平台资格。保留原有优惠。',
    '推广健康':f'页面账户余额 {si.get("promo_balance","待核")} 元；真实流水尚缺，不能完成同窗口费用核对。',
    '合规与资质':f'本店不可售商品 {si.get("unsellable","待核")} 个，当前违规待处理 {si.get("violations","待核")} 条；历史记录与当前问题分开。',
    '热销覆盖':'按本店实际缺品与需求逐款核对，具体商品与建议动作见明细。',
    '品类结构':'结合本店商品构成和实际需求核缺品，不照搬其他门店的经营结构。',
    '价格带':'商品标价保持不动；本期仅复核活动价，并保留已有优惠。',
    '气候季节':'结合本地公开天气与当前季节核适销商品，上架前核实物与供货状态。',
    '库存健康':'先核本店0库存和长期无销量项目；后台数量不能代替实物盘点。',
    '新品覆盖':'候选已核对本店全量商品；上架前仍需复核规格、资质和供货。'}
   if (cfg.get('newprod') or {}).get('round_status')=='v1货盘新品推荐':
    _cv=out/'inputs/huopan_score_wa07.json'
    try:_cvs=json.loads(_cv.read_text(encoding='utf-8'))['维度']['新品覆盖']['说明']
    except Exception:_cvs='按本次真实推荐池重算'
    observations['新品覆盖']=_cvs+'；上架前仍需复核规格、资质和供货。'
   for card in soup.select('.sc-dims .sc-d'):
    label=card.get_text(' ',strip=True)
    for key,desc in observations.items():
     if label.startswith(key):
      for para in card.find_all('p'):para.clear();para.append(desc)
      break
   for hero in soup.select('.sc-hero'):
    subs=hero.select('.sub')
    if len(subs)>1:
     subs[-1].clear();subs[-1].append('仅为经营参考诊断，不等同平台体验分。数据范围与缺口见说明；首次评分，暂无上期对比。')
 for node in list(soup.find_all(string=True)):
  if isinstance(node,Comment) or node.parent.name in ('style','script'):continue
  t=external(str(node)) if fr else plain(str(node))
  if t!=str(node):node.replace_with(t)
 for tag in soup.find_all(True):
  for k in ('title','alt','aria-label'):
   if k in tag.attrs:tag[k]=external(tag[k]) if fr else plain(tag[k])
 # Keep the original CSS byte-for-byte (legacy VI lock checks exact style strings).
 new=str(soup)
 styles=re.findall(r'<style\b[^>]*>.*?</style>',orig,re.S|re.I);nstyles=re.findall(r'<style\b[^>]*>.*?</style>',new,re.S|re.I)
 for a,b in zip(nstyles,styles):new=new.replace(a,b,1)
 p.write_text(new)
def clean_stage(out,cfg,final=False):
 out=Path(out);st=out/'stage';record=[]
 for aud in ('internal','franchisee'):
  base=st/aud
  for p in base.rglob('*'):
   if not p.is_file():continue
   if p.suffix.lower() in ('.html','.htm'):html_clean(p,aud=='franchisee');record.append(str(p))
   elif p.suffix.lower()=='.xlsx':
    import openpyxl
    w=openpyxl.load_workbook(p);changed=False
    for ws in w:
     for row in ws:
      for cell in row:
       if isinstance(cell.value,str):
        v=external(cell.value) if aud=='franchisee' else plain(cell.value)
        if v!=cell.value:cell.value=v;changed=True
    if changed:w.save(p)
    w.close()
   elif p.suffix.lower() in ('.md','.txt'):
    s=p.read_text();p.write_text(external(s) if aud=='franchisee' else plain(s));record.append(str(p))
 # Re-author the external file guide, no cost-source or obsolete sheet names survive.
 fr=st/'franchisee';name=cfg['store_short'];d8=cfg['date8'];fn=f'{name}_九板块待执行明细_{d8}.xlsx'
 if fr.exists():
  (fr/'README.txt').write_text(f'{name}经营建议（仅建议，未改线上）\n1. 运营看板及新品推荐页：本店现象、为什么改、建议动作。\n2. {fn}：固定九表，商品逐行核对，可回复同意或不同意。\n3. 请微信回复确认页：未确认不执行。\n价格及渠道以总部逐款核价为准。\n')
  (fr/'和内部包有何不同.txt').write_text('本版提供本店真实数据、商品清单、为什么改和待执行动作；不含内部方法资料。逐行微信回复同意/不同意，未回复不执行。只建议，未改线上。\n')
 if final and (st/'single').exists():
  # Exact-nine workbook sanitization already handled by nine_sheets; no auxiliary workbook can ship.
  from nine_sheets import NINE
  from gates_wa08 import workbook_contract
  _,_,bad=workbook_contract(out)
  if bad:raise RuntimeError('九表最终清理不合规：'+';'.join(bad))
 (out/'review').mkdir(exist_ok=True)
 (out/'review/local_cleanup.json').write_text(json.dumps({'presentation_only':True,'files':record,'unknowns':'待补证/来源证据待补，保留真正输入门禁失败，不补造数据'},ensure_ascii=False,indent=1))
 return record
