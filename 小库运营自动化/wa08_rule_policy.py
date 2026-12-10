"""Suwa t242u local evidence policy. No backend access, execution, or invented prices."""
from pathlib import Path
import json,hashlib,openpyxl
POLICY='WA08-t242u-20261107'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def bound(p,h):
 p=Path(p or '__missing__');return p.is_file() and sha(p)==h
def load_policy(root):
 p=Path(root)/'t242u_rule_exemptions.json'
 if not p.exists():return {}
 d=json.loads(p.read_text())
 return d if bound(d.get('source_file'),d.get('source_sha256')) else {}
def promo_exempt(root):
 d=load_policy(root);return d.get('no_export_entry') is True and bound(d.get('no_export_proof'),d.get('no_export_proof_sha256'))
def official_date_exempt(root,row):
 d=load_policy(root);aid=str(row.get('活动ID') or '').removesuffix('.0');typ=str(row.get('活动类型') or '')
 return aid in d.get('official_activity_ids_without_dates',[]) and ('招商平台' in typ or '神价' in typ)
def number(x):
 try:
  n=float(x);return n if __import__('math').isfinite(n) else None
 except (ValueError,TypeError):return None
def official_bundle_source(root,row):
 if str(row.get('是否组包'))!='是':return None
 fn=str(row.get('原始文件') or '');p=Path(root)/'exports_activity'/fn
 if not p.is_file() or p.parent.resolve()!=(Path(root)/'exports_activity').resolve():return None
 try:
  w=openpyxl.load_workbook(p,read_only=True,data_only=True);rs=list(w.active.values);w.close();n=int(row['原始Excel行']);src=dict(zip(rs[1],rs[n-1]))
  if src.get('是否组包')!='是':return None
  if str(src.get('子活动ID')).removesuffix('.0')!=str(row.get('子活动ID')).removesuffix('.0'):return None
  return {'price':number(src.get('报名价')),'original':number(src.get('原价/元')),'pieces':src.get('组包件数'),'source':f'{fn} 第{n}行 报名价'}
 except (ValueError,IndexError,KeyError):return None
def bundle_quote_ok(root,row):
 s=official_bundle_source(root,row)
 return bool(s and s['price'] is not None and number(row.get('建议活动价'))==s['price'] and number(row.get('原价'))==s['original'] and number(row.get('参考供货价')) is None)
E9_AUTH='e9_no_export_authorization.json'
def e9_exempt(root,mt_id):
 """WA08·2026-11-10（Suwa t322）：E9「门店服务分析指标明细表」后台无导出入口 → 本店按无入口豁免 #11/#12。
 只认本店（mt_id）、Suwa 本人决定、决定原文 sha 绑定且原文写明 E9＋豁免、无入口截图（page_reads/下真实图片）sha 绑定。
 不造 E9 行；服务指标仍以 R8 体验分页读数为准。返回 (ok, 说明)。"""
 p=Path(root)/E9_AUTH
 if not p.is_file():return False,'无E9豁免授权文件'
 try:d=json.loads(p.read_text(encoding='utf-8'))
 except ValueError:return False,'E9豁免授权文件不是合法JSON'
 src=Path(d.get('source_file') or '__missing__');shot=Path(root)/'page_reads'/str(d.get('screenshot') or '__missing__')
 why=[]
 if str(d.get('mt_id'))!=str(mt_id):why.append('mt_id不是本店')
 if d.get('approved_by')!='Suwa' or not d.get('authorization'):why.append('非Suwa授权')
 if d.get('no_export_entry') is not True:why.append('未声明无导出入口')
 if not bound(src,d.get('source_sha256')):why.append('决定原文缺失或sha不符')
 else:
  t=src.read_text(encoding='utf-8')
  if 'E9' not in t or '豁免' not in t or str(mt_id) not in t:why.append('决定原文未写明本店E9豁免')
 if shot.suffix.lower() not in {'.png','.jpg','.jpeg','.webp'} or not bound(shot,d.get('screenshot_sha256')) or shot.resolve().parent!=(Path(root)/'page_reads').resolve():why.append('无入口截图缺失或sha不符')
 if why:return False,'E9豁免不成立：'+'；'.join(why)
 return True,f"E9后台无导出入口·按Suwa {d.get('authorization')} 豁免（{d.get('decided_at')}）；不造E9行，服务指标以R8为准"
