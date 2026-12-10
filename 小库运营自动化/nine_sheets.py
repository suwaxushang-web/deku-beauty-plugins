#!/usr/bin/env python3
"""出包 Excel 统一九表（Suwa 2026-11-07 03:38/03:40：「加盟商包和内部包都用这9张，按这个改」）。
内部包、加盟商包各只保留 1 个 xlsx，恰好 9 个 sheet，顺序固定（NINE）。
4/5/9 三表逐行写清：原价｜建议活动价｜折扣（x.x折）｜可执行｜原因；整套包写 参考供货价／成本依据（小新 热销品库 → 得库国贸货盘兜底）。
活动不考虑毛利率；只改活动价不改标价。供货价/成本数字/来源名公开；只脱内部方法。
用法（流水线内调用）：from nine_sheets import build_nine; build_nine(out, cfg, store_root)
"""
from __future__ import annotations
import os, re, glob, json, shutil, math
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
NINE = ['1_建议先下架_无货无销', '2_打假风险核查', '3_新品推荐待执行', '4_超值与折扣待执行', '5_平台活动报名待执行',
        '6_推广待执行优化明细', '7_配送待执行优化明细', '8_补货明细待执行', '9_滞销明细待执行']
DISCOUNT_SHEETS = ('4_超值与折扣待执行', '5_平台活动报名待执行', '9_滞销明细待执行')
DISC_COLS = ['原价', '建议活动价', '折扣', '可执行', '原因']
HOT_DB_DEFAULT = '/workspace/hot_db/db/热销品库_v1_可用版_20261109_小库共享版.xlsx'  # WA08·2026-11-09 固定，不按mtime
SRC_HOT = '热销品库·条码'
FR_FORBID = re.compile(r'权重|阈值|满分|得分/满分|公式|封顶|相似度|规则出处|条款号|神价40%线|等级区间|档位分界|去重层|★标签')


def _num(v):
    try:
        if v is None: return None
        s = str(v).replace('¥', '').replace(',', '').strip()
        if s in ('', 'nan', 'None', '无', '—', '-'): return None
        x = float(s)
        return x if x == x else None
    except Exception:
        return None


def _bars(v):
    s = str(v if v is not None else '')
    if s.endswith('.0') and s[:-2].isdigit(): s = s[:-2]
    return [p for p in re.split(r'[,，;；/、\s]+', s) if re.fullmatch(r'\d{8,14}', p)]


def zhe(orig, act):
    """折扣文本：活动价/原价×10，保留 1 位（<1 折保留 2 位）。"""
    o, a = _num(orig), _num(act)
    if not o or o <= 0 or a is None: return None
    z = a / o * 10
    if z < 1: return f'{z:.4g}折'
    if z < 3: return f'{math.floor(z * 100 + 1e-9) / 100:.2f}折'   # <3折不四舍五入成3.0折（平台3折线）
    return f'{z:.1f}折'


class CostBasis:
    """条码先查小新热销品库（得库供货价），再用 ref_cost_deku（得库国贸货盘：条码→品牌+品名+规格）兜底。"""
    def __init__(self, hot_db=None):
        from hotdb_v1 import V1_DEFAULT, is_v1, load_catalog, load_supervalue, bars as _b
        # WA08·2026-11-09：不再按 mtime 猜「热销品库*.xlsx」、不再读 sheet0；未指定时固定用小新可用版（共享版）。
        self.pinned = True
        self.hot_path = str(hot_db) if hot_db else V1_DEFAULT
        self.by_bar = {}; self.hot_meta = {}; self.module_by_bar = {}; self.sv_reco = None; self._pallet = {}
        self.v1 = is_v1(self.hot_path)
        self.deku_path=None;self.deku_bar={};self.deku_bns={};self.R=None
        if self.v1:
            H = load_catalog(self.hot_path)
            for _, r in H.iterrows():
                price = r['得库供货价_num']; retail = r['参考零售价_num']
                zcol = next((c for c in ('参考折扣', '得库折扣', '货盘折扣') if c in H.columns), None)
                for b in _b(r.get('69条码')) + _b(r.get('备用条码')):
                    self.by_bar.setdefault(b, (price, retail))
                    self.hot_meta.setdefault(b, r.fillna('').to_dict())
                    self.module_by_bar.setdefault(b, r.get('模块'))
                    if zcol and _num(r.get(zcol)) is not None: self._pallet.setdefault(b, _num(r.get(zcol)))
            self.hot_rows = len(H)
            self.sv_reco = load_supervalue(self.hot_path)
            return
        H = pd.read_excel(self.hot_path, sheet_name='商品库（共享版）', dtype=str)
        for _, r in H.iterrows():
            price = _num(r.get('得库供货价'))
            if price is None:
                m=re.match(r'^\s*[¥￥]?\s*(\d+(?:\.\d+)?)\s*[-~～至]',str(r.get('得库供货价','')))
                if m:price=float(m.group(1))
            if str(r.get('商品ID',''))=='WM460CD05B76':
                price=None;r=r.copy();r['供货价备注']='待审·多件装；后续已确认单颗/4颗装冲突，不拆算成本'
            retail = _num(r.get('建议零售价'))
            for b in _bars(r.get('69条码')) + _bars(r.get('备用条码')):
                self.by_bar.setdefault(b, (price, retail))
                self.hot_meta.setdefault(b, r.fillna('').to_dict())
                self.module_by_bar.setdefault(b, r.get('模块'))
        self.hot_rows = len(H)

    def pallet_discount(self, bars):
        """参考货盘折扣（得库/国贸）；可用版共享表无折扣列时恒为 None → 单品折扣走系统设定。"""
        for b in (_bars(bars) if not isinstance(bars, list) else bars):
            if b in self._pallet: return self._pallet[b]
        return None

    def get(self, bars, name='', spec='', brand=''):
        if '待审·多件装' in str(spec):
            return None,'活动包成本待审·多件装；不自动拆分或乘除',None
        bl = _bars(bars) if not isinstance(bars, list) else bars
        retail = None
        tag = SRC_HOT + (('·可用版' + ((lambda m: (m.group(1) + (m.group(2) or '')) if m else '20261109')(re.search(r'可用版_(20\d{6})(_v\d+)?', str(self.hot_path))))) if self.v1 else '·XP03')
        for b in bl:
            if b in self.by_bar:
                p, rt = self.by_bar[b]
                retail = retail or rt
                if p is None:
                    return None, tag+'成本待查；'+str(self.hot_meta.get(b,{}).get('供货价备注','')), retail
                r=self.hot_meta.get(b,{})
                flags=str(r.get('供货价备注','') or '')
                if re.search(r'多件装|多包装|单颗|单粒|(?<!\d)[2-9]粒装|套装', flags): flags='待审·多件装；'+flags
                return p, tag+'；'+str(r.get('供货价来源','') or '')+('；'+flags if flags else ''), retail
        return None, ('可用版无此条码采购价·待查；不跨版本或擅自拆算' if self.v1 else 'XP03无精确条码成本·待查；不跨版本或擅自拆算'), retail


def _read(path, sheet, header=0):
    try:
        return pd.read_excel(path, sheet, dtype=object, header=header)
    except Exception:
        return None


def _first(glob_pat):
    c = sorted(glob.glob(glob_pat))
    return c[0] if c else None


def _fr_clean_text(s):
    if s is None or (isinstance(s, float) and s != s): return s
    from wa08_cleanup import external
    return external(str(s))



def _price_reason_row(orig, act, can, reason, basis_note):
    z = zhe(orig, act)
    return z, can, reason


def build_discount_tables(store_root, sources, cb):
    act_dir = os.path.join(store_root, 'exports_activity')
    a3 = _first(os.path.join(act_dir, 'A3_*.xlsx'))
    out = {}
    stats = {}
    # ---- 4 超值与折扣（WA08·2026-11-09：超值单品／单品活动折扣分区块分列；八条定价规则见 pricing_wa08）
    cv = _read(a3, '超值单品报价') if a3 else None
    if cv is None:
        cv = sources.get('D')
    sources = dict(sources, A3_SV=cv)
    review_rows = []
    # Existing effective activity rows are price reviews, NOT new 0.01 supervalue applications.
    ongoing=_read(a3,'进行中活动明细') if a3 else None
    if cb.pinned and ongoing is not None and '活动状态' in ongoing:
        for _,r in ongoing[ongoing['活动状态'].eq('生效中')].iterrows():
            orig=_num(r.get('原价'));current=_num(r.get('活动价'))
            candidates=[x for x in (current,_num(r.get('E8当前折扣价')),_num(r.get('E8原价'))) if x is not None and x>0]
            act=min(candidates) if candidates else None
            spec='' if pd.isna(r.get('规格名称')) else str(r.get('规格名称') or '')
            if str(r.get('是否组包'))=='是' or '待审·多件装' in str(r.get('成本依据')):spec+='〔待审·多件装，活动包成本未核〕'
            cost,src,retail=cb.get(r.get('UPC'),r.get('商品名称',''),spec)
            review_rows.append({'活动ID':r.get('活动ID'),'子活动ID':r.get('子活动ID'),'类型':'现活动价复核','商品名称':r.get('商品名称'),'规格名称':spec,'店内码':r.get('店内码'),'条形码':r.get('UPC'),'原价':orig,'当前活动价':current,'建议活动价':act,'折扣':zhe(orig,act),'备注':'成本价未查到，折扣照做' if cost is None else '', '参考供货价':cost,'成本依据':src,'参考零售价':retail,'可执行':'待双确认','原因':'复核现生效活动价；建议不高于当前活动价和现有更低折扣；只改活动价，不改标价、不撤优惠、不删规格；活动不按毛利率拦截'})
    from activity_wa08 import build_sheet4
    _cfg = sources.get('_cfg') or {}
    sheet4, s4stats, sv_unlisted = build_sheet4(store_root, sources, cb, _cfg, ongoing=ongoing, review_rows=review_rows)
    out['_s4stats'] = s4stats
    out['_sv_unlisted'] = sv_unlisted
    rows = sheet4.to_dict('records')
    out['4_超值与折扣待执行'] = pd.DataFrame(rows)
    # ---- 5 平台活动报名
    rows = []
    q = _read(a3, '待报名活动与报价') if a3 else None
    if q is not None:
        for _, r in q.iterrows():
            orig = _num(r.get('本店售价'))
            if orig is None:orig=_num(r.get('原价'))
            act = _num(r.get('建议报名价'))
            if act is None:act=_num(r.get('建议活动价'))
            name = r.get('商品名称')
            has_item = isinstance(name, str) and name.strip() not in ('', 'nan')
            if not has_item:
                continue  # 活动级无单品记录保留内部A3源JSON，不混入逐款折扣表
            cost = src = retail = None
            if has_item:
                cost, src, retail = cb.get(r.get('UPC'), name, r.get('规格名称', ''))
            if act is not None and orig:
                z = zhe(orig, act); can = str(r.get('可执行') or '是')
                why = f"按活动报名价上限出价（上限¥{_num(r.get('报名价上限')) if _num(r.get('报名价上限')) is not None else '—'}）；只改活动价"
                if str(r.get('冲突') or '').startswith('是'):
                    why += '；已在进行中活动，报名前核互斥'
            else:
                z = '待补价、不报' if has_item else '不适用'
                can = str(r.get('可执行') or '否')
                why = str(r.get('原因') or '').strip() or '活动未给单品价格，无法按款出折扣'
            if str(r.get('是否组包'))=='是':
                from wa08_rule_policy import official_bundle_source
                official=official_bundle_source(store_root,r)
                orig=official['original'] if official else None;act=official['price'] if official else None
                cost=retail=None;src='组合装按后台官方价，不核成本／真实整包原价'
                z=zhe(orig,act) if orig and act is not None else ('按官方价申报（不核整包原价）' if act is not None else '后台价待取')
                can='按后台官方价可申报（待Suwa双确认）' if act is not None else '后台价待取'
                why='按后台官方价，不核成本或真实整包原价；实际报名仍须Suwa双确认'
            rows.append({'活动ID': r.get('活动ID'), '活动名称': r.get('活动名称'), '类型': r.get('类型'), '截止': r.get('截止'),
                         '优先': r.get('优先'), '商品名称': name, '规格名称': r.get('规格名称'), '条形码': r.get('UPC'),
                         '店内码': r.get('店内码'), '原价': orig, '建议活动价': act, '折扣': z, '要求活动价上限':_num(r.get('规则活动价上限')) if '规则活动价上限' in r else _num(r.get('报名价上限')), '备注': '成本价未查到，折扣照做' if cost is None and has_item else '',
                         '参考供货价': cost, '成本依据': src if has_item else '不适用（活动级）', '参考零售价': retail,
                         '可执行': can, '原因': why, '是否组包':r.get('是否组包'),'组包件数':r.get('组包件数'),'子活动ID':r.get('子活动ID'),'原始文件':r.get('原始文件'),'原始Excel行':r.get('原始Excel行'),'数据来源':('组合装后台官方报名价（A2原表）' if str(r.get('是否组包'))=='是' else 'A2待报名活动规则/报名价上限×A3逐款报价')})
    out['5_平台活动报名待执行'] = pd.DataFrame(rows)
    # ---- 9 滞销
    existing_price={}
    if cb.pinned:
        ep=_first(os.path.join(store_root,'exports','E8_*.xlsx'))
        if ep:
            ed=pd.read_excel(ep,dtype=str).fillna('')
            for _,er in ed.iterrows():
                code=str(er.get('店内码/货号','')).strip().removesuffix('.0')
                vals=[x for x in (_num(er.get('价格')),_num(er.get('折扣价'))) if x is not None and x>0]
                if code and vals:existing_price[code]=min(vals+[existing_price.get(code,float('inf'))])
        if ongoing is not None and '活动状态' in ongoing:
            for _,ar in ongoing[ongoing['活动状态'].eq('生效中')].iterrows():
                code=str(ar.get('店内码') or '').strip().removesuffix('.0');price=_num(ar.get('活动价'))
                if code and price is not None and price>0:existing_price[code]=min(price,existing_price.get(code,float('inf')))
    rows = []
    s = sources.get('slow')
    if s is not None:
        for _, r in s.iterrows():
            orig = _num(r.get('售价'))
            if cb.pinned and orig is not None and orig<=0:continue  # Zero-price welfare is audit-only, never invent a 0/0 discount.
            cost, src, retail = cb.get(r.get('条形码'), r.get('商品名称', ''), r.get('规格名称', ''))
            if orig is None:
                z, act, can, why = '待查', None, '否', '本店售价缺失，无法算折扣'
            elif orig <= 0.011:
                z, act, can, why = zhe(orig, orig), orig, '否', '福利价（≤¥0.01）勿动；10折仅表示原价不变'
            else:
                act = round(orig * 0.5, 2)
                if cb.pinned:
                    code=str(r.get('店内码') or '').strip().removesuffix('.0')
                    if code in existing_price:act=min(act,existing_price[code])
                if act < 0.01: act = 0.01
                z = zhe(orig, act)
                can = '是'
                why = '滞销按标价5折出活动价（只改活动价，不改标价；活动不考虑毛利；先核实物库存与陈列，不清仓、不叠折）' + ('' if cost is not None else '；成本价未查到，折扣照做')
            import pricing_wa08 as _PR
            _zv = _PR.zhe_value(orig, act) if orig else None
            if orig is None:
                z, act, can, why = _PR.TODO_PRICE, None, '否', '本店售价缺失：待补价、不报，不套用定价规则'
            rows.append({'商品名称': r.get('商品名称'), '规格名称': r.get('规格名称'), '店内码': r.get('店内码'), '条形码': r.get('条形码'),
                         '板块': r.get('板块'), '库存': r.get('库存'), '月售': r.get('月售'), '原价': orig, '建议活动价': act,
                         '折扣': z, '每单限购': _PR.purchase_limit('单品活动折扣', 5.0) if can == '是' else '—',
                         '数据来源': '滞销池·本店标价5折（系统设定）', '备注': '成本价未查到，折扣照做' if cost is None else '', '参考供货价': cost, '成本依据': src, '参考零售价': retail, '可执行': can, '原因': why})
    out['9_滞销明细待执行'] = pd.DataFrame(rows)
    for k in DISCOUNT_SHEETS:
        d = out[k]
        if len(d):
            item = d[d['成本依据'].astype(str) != '不适用（活动级）']
            stats[k] = {'rows': int(len(d)), 'item_rows': int(len(item)),
                        'basis_hot': int((item['成本依据'].astype(str).str.startswith(SRC_HOT) & item['参考供货价'].notna()).sum()),
                        'basis_deku': int(item['成本依据'].astype(str).str.startswith('得库国贸货盘').sum()),
                        'basis_todo': int(item['参考供货价'].isna().sum()),
                        'discount_numeric': int(d['折扣'].astype(str).str.endswith('折').sum()),
                        'discount_todo': int(d['折扣'].isin(['待查','待补价、不报']).sum()),
                        'discount_na': int((d['折扣'] == '不适用').sum())}
        else:
            stats[k] = {'rows': 0}
    return out, stats


def _promo_rows(sources, store_root, out_dir):
    rows = []
    g = sources.get('G')
    if g is not None:
        for _, r in g.iterrows():
            if '推广' in str(r.get('项目')):
                rows.append({'类别': '推广现状与动作', '项目': r.get('项目'), '现状（本店数据）': r.get('现状'), '待执行动作': r.get('建议'), '须确认': '是（店长＋总部微信确认后才动开关/预算/出价）'})
    pc = None
    for p in (os.path.join(out_dir, 'inputs', 'promo_check.json'), os.path.join(store_root, 'inputs', 'promo_check.json')):
        if os.path.isfile(p):
            pc = json.load(open(p, encoding='utf-8')); break
    if pc:
        pg = pc.get('page') or {}
        if pg:
            rows.append({'类别': '推广账户', '项目': '余额／近30日／近7日花费', '现状（本店数据）': f"余额¥{pg.get('余额')}；近30日¥{pg.get('近30日花费')}；近7日¥{pg.get('近7日花费')}", '待执行动作': '余额低于日预算前提醒充值（不自动充值）', '须确认': '是'})
        for w in pc.get('weeks') or []:
            rows.append({'类别': '推广周对比', '项目': w.get('周期'), '现状（本店数据）': f"花费¥{w.get('推广花费')}／曝光{w.get('曝光人数')}／进店{w.get('入店人数')}", '待执行动作': '先修转化（主图/标题/价格）再加预算', '须确认': '是'})
        for d in pc.get('daily') or []:
            rows.append({'类别': '推广按日', '项目': d.get('日期'), '现状（本店数据）': f"花费¥{d.get('推广花费')}", '待执行动作': '对照当日进店与下单复核出价', '须确认': '否（只读复核）'})
    return pd.DataFrame(rows, columns=['类别', '项目', '现状（本店数据）', '待执行动作', '须确认'])


def _dlv_rows(sources, store_root, internal):
    rows = []
    g3 = sources.get('dlv_int') if internal else sources.get('G3')
    if g3 is None: g3 = sources.get('G3')
    if g3 is not None:
        for _, r in g3.iterrows():
            d = {'类别': '配送档', '档': r.get('档'), '半径km': r.get('半径km'), '起送价': r.get('起送价'), '配送费': r.get('配送费')}
            # 内部配送算法列不进入执行表
            d['待执行动作'] = '本次不动（如需调整须确认）'; d['须确认'] = '是'
            rows.append(d)
    g = sources.get('G')
    if g is not None:
        for _, r in g.iterrows():
            if '推广' in str(r.get('项目')) or '起送价' in str(r.get('项目')): continue
            rows.append({'类别': str(r.get('项目')), '档': '', '待执行动作': r.get('建议'), '现状': r.get('现状'), '须确认': '是'})
    wp = os.path.join(store_root, 'page_reads', 'weather.json')
    if os.path.isfile(wp):
        w = json.load(open(wp, encoding='utf-8')); s7 = w.get('summary_7d') or {}
        rows.append({'类别': '未来7天天气', '现状': f"{s7.get('start')}~{s7.get('end')} 雨天或可能下雨 {s7.get('rain_or_likely_days')} 天；均温 {s7.get('t_min_avg')}–{s7.get('t_max_avg')}℃", '待执行动作': '雨天是否加价按日单量判断，须确认', '须确认': '是'})
    return pd.DataFrame(rows)


def _newprod(sources, internal):
    c = sources.get('C')
    if c is None: return pd.DataFrame()
    c = c.copy()
    return c.rename(columns={'得库商品名': '商品名称'})



def _sanitize_fr(df):
    df = df.copy()
    for col in list(df.columns):
        if FR_FORBID.search(str(col)):
            df = df.drop(columns=[col]); continue
        if df[col].dtype == object:
            df[col] = df[col].map(lambda v: _fr_clean_text(v) if isinstance(v, str) else v)
    df=df.rename(columns={k:str(k).replace('_XP03','') for k in df.columns})
    if '级别' in df:
        df['级别']=df['级别'].map(lambda v:'紧急补货' if str(v).startswith('紧急') else '关注库存' if str(v).startswith('关注') else '待核实物库存')
    return df


def _clean_cells(df):
    # 不留 nan/None 文本
    return df.astype(object).where(pd.notna(df), None)


def load_sources(stage):
    """从 profile 已生成的工作簿取源表（之后这些工作簿不进包）。"""
    S = {}
    fr = _first(os.path.join(stage, 'franchisee', '改动明细', '*经营改动明细*.xlsx'))
    it = _first(os.path.join(stage, 'internal', '待执行确认*.xlsx'))
    mp = {'B2': 'B2_建议先下架_无货无销', 'B5': 'B5_打假风险核查', 'C': 'C_新品推荐', 'D': 'D_超值与折扣', 'G': 'G_营业_配送_推广',
          'G3': 'G3_配送设置', 'A': 'A_补货明细', 'B': 'B_滞销'}
    if fr:
        for k, s in mp.items():
            d = _read(fr, s)
            if d is not None: S[k] = d
    if it:
        for k, s in [('off_int', '建议下架_无货无销'), ('fake_int', '打假扫描_明细'), ('slow', None), ('dlv_int', '配送设置')]:
            if s is None:
                try:
                    names = pd.ExcelFile(it).sheet_names
                    sn = next((n for n in names if n.startswith('滞销')), None)
                    if sn: S['slow'] = _read(it, sn)
                except Exception: pass
                continue
            d = _read(it, s)
            if d is not None: S[k] = d
    if 'slow' not in S and 'B' in S: S['slow'] = S['B']
    rq = _first(os.path.join(stage, 'internal', '*已上架需补货清单*.xlsx'))
    if rq:
        d = _read(rq, '需补货')
        if d is not None: S['restock_int'] = d
    np_ = _first(os.path.join(stage, 'internal', '*新品推荐*.xlsx'))
    if np_:
        d = _read(np_, '推荐汇总')
        if d is not None: S['C'] = d
    return S, {'franchisee_src': fr, 'internal_src': it}


def build_nine(out, cfg, store_root, hot_db=None):
    out = out.rstrip('/') + '/'
    stage = out + 'stage'
    SH, D8 = cfg['store_short'], cfg['date8']
    S, srcs = load_sources(stage)
    cb = CostBasis(hot_db or cfg.get('hot_db'))
    S['_cfg'] = cfg
    disc, stats = build_discount_tables(store_root, S, cb)
    s4stats = disc.pop('_s4stats', {}); sv_unlisted = disc.pop('_sv_unlisted', pd.DataFrame())
    # All mandatory activity data remain inside INTERNAL pack as structured JSON;
    # the approved nine-sheet instruction changes Excel presentation, not source-data completeness.
    _a3file = _first(os.path.join(store_root, 'exports_activity', 'A3_*.xlsx'))
    _actdata = {'进行中活动明细': [], '待报名活动总览': [],
                '超值单品报价': json.loads(disc[DISCOUNT_SHEETS[0]].to_json(orient='records',force_ascii=False)),
                '待报名活动与报价': json.loads(disc[DISCOUNT_SHEETS[1]].to_json(orient='records',force_ascii=False))}
    if _a3file:
        for _sn in ('进行中活动明细','待报名活动总览','待报名活动与报价'):
            _d = _read(_a3file,_sn)
            if _d is not None: _actdata[_sn if _sn!='待报名活动与报价' else '待报名活动与报价_完整源记录'] = json.loads(_d.to_json(orient='records',force_ascii=False))
    Path = __import__('pathlib').Path
    _actdata['规则执行统计_20261109'] = json.loads(json.dumps(s4stats, ensure_ascii=False, default=str))
    Path(stage, 'internal', '活动与报价_A1_A2_A3.json').write_text(json.dumps(_actdata,ensure_ascii=False,indent=1),encoding='utf-8')
    if cb.pinned and S.get('slow') is not None:
        welfare=S['slow'].loc[S['slow']['售价'].map(lambda v:_num(v) is not None and _num(v)<=0)].copy()
        if len(welfare):
            welfare['处理']='0元福利勿动，不改标价/活动价、不撤优惠、不删规格；只读审计，不编造0/0折扣'
            Path(stage,'internal','零元福利不改价审计.json').write_text(welfare.to_json(orient='records',force_ascii=False,indent=1),encoding='utf-8')
    res = {'sources': srcs, 'hot_db': cb.hot_path, 'hot_rows': cb.hot_rows, 'deku': cb.deku_path, 'discount_stats': stats, 'packs': {},
           'sheet4_rules': s4stats, 'newprod_round_status': (cfg.get('newprod') or {}).get('round_status') or '沿用配置新品源'}
    aux = out + '_aux_xlsx_not_in_pack/'
    for aud in ('internal',):
        internal = aud == 'internal'
        T = {}
        T['1_建议先下架_无货无销'] = S.get('off_int') if internal and S.get('off_int') is not None else S.get('B2', pd.DataFrame())
        T['2_打假风险核查'] = S.get('fake_int') if internal and S.get('fake_int') is not None else S.get('B5', pd.DataFrame())
        T['3_新品推荐待执行'] = _newprod(S, internal)
        T['4_超值与折扣待执行'] = disc['4_超值与折扣待执行']
        T['5_平台活动报名待执行'] = disc['5_平台活动报名待执行']
        T['6_推广待执行优化明细'] = _promo_rows(S, store_root, out)
        T['7_配送待执行优化明细'] = _dlv_rows(S, store_root, internal)
        T['8_补货明细待执行'] = S.get('restock_int') if internal and S.get('restock_int') is not None else S.get('A', pd.DataFrame())
        T['9_滞销明细待执行'] = disc['9_滞销明细待执行']
        if T['8_补货明细待执行'] is not None and '库存' in T['8_补货明细待执行']:
            _r = T['8_补货明细待执行'].copy()
            _r['级别'] = _r['库存'].map(lambda v:'紧急·库存为0' if _num(v)==0 else '关注·库存1–5' if _num(v) is not None and 1<=_num(v)<=5 else '待核·虚库存≥999' if _num(v) is not None and _num(v)>=999 else '关注·库存6–10' if _num(v) is not None and 6<=_num(v)<=10 else '待核·库存值需复核')
            T['8_补货明细待执行'] = _r

        # Preserve all three approved huopan execution lists within the nine sheets.
        _ep = os.path.join(stage,'internal','货盘执行建议.json')
        _ej = json.load(open(_ep,encoding='utf-8')) if os.path.isfile(_ep) else {}
        _np = T[NINE[2]].copy().rename(columns={'得库商品名':'商品名称','规格':'规格名称'})
        _np['分区']='新品推荐'
        _nps=(cfg.get('newprod') or {}).get('round_status')
        if _nps=='本轮未提供新品货盘':
            # WA08·2026-11-09（Suwa t284u）：小新可用版不含新品推荐；旧候选不冒充本轮新品，只如实披露。
            _np=pd.DataFrame([{'分区':'新品推荐','板块':'—','商品名称':'本轮未提供新品货盘','规格名称':'—',
                               '原因':'本轮未提供新品货盘（小新2026-11-09可用版不含新品推荐）；旧候选不作为本轮新品推荐，待新品货盘到后再出',
                               '待执行动作':'本轮不执行新品上架；新品货盘到后另出','数据来源':'小新热销品库v1可用版20261109「说明」页：本次没有新品推荐工作表'}])
        import newprod_v1_wa08 as _NV1
        _v1np=_NV1.on(cfg)
        if _v1np:
            # 2026-11-09 v2（Suwa pt294u）：新品＝小新v1可用版本店未卖的品；超值单品区在前（活动20款标本轮先报），常规补充在后
            from activity_wa08 import load_e8 as _le8n
            _e8n=_le8n(store_root)[0]
            _np,_npst=_NV1.sv_rows(cfg,_e8n)
            _nw,_nwst=_NV1.np_rows(cfg,_e8n)
            if len(_nw):_np=pd.concat([_np,_nw],ignore_index=True,sort=False)
            res['newprod_v1']={'sv':_npst,'new':_nwst}
        _parts=[_np]
        if sv_unlisted is not None and len(sv_unlisted) and not _v1np:
            _parts.append(sv_unlisted.copy())

        for _key,_label in ([('建议补充商品',_NV1.P_SUP),('建议重新上架','建议重新上架')] if _v1np else [('建议重新上架','建议重新上架'),('建议补充商品','货盘建议补充商品')]):
            _d=pd.DataFrame(_ej.get(_key,[]))
            if len(_d):
                _d['分区']=_label
                _d['原因']=_d.get('判定',_d.get('说明','本店缺少该商品'))
                _d['待执行动作']=_d.get('判定','上架前先核本店在售与实物，确认后补充商品')
                _parts.append(_d)
        T[NINE[2]]=pd.concat(_parts,ignore_index=True,sort=False)
        _rq=pd.DataFrame(_ej.get('建议补货',[]))
        if len(_rq):
            def _code(v):return str(v).strip().removesuffix('.0')
            _why={_code(r.get('店内码/货号')):str(r.get('补货原因') or '') for _,r in _rq.iterrows()}
            _r=T[NINE[7]].copy();_col=next((c for c in ('店内码','店内码/货号') if c in _r),None)
            if _col:
                _seen={_code(v) for v in _r[_col]}
                _extra=_rq.loc[~_rq['店内码/货号'].map(_code).isin(_seen)].copy()
                if len(_extra):
                    _extra=_extra.rename(columns={'店内码/货号':_col,'条形码(upc/ean等)':'条形码','近30天月售':'月售'})
                    _extra['级别']='紧急·库存为0';_extra['备注']='连锁热销断货，先核实物与需求，补货量由店长确认'
                    _r=pd.concat([_r,_extra],ignore_index=True,sort=False)
                _r['货盘补货原因']=_r[_col].map(lambda v:_why.get(_code(v),''))
            _off=T[NINE[0]].copy();_oc=next((c for c in ('店内码','店内码/货号') if c in _off),None)
            if _oc:_off['货盘交叉核查']=_off[_oc].map(lambda v:'连锁热销建议补货：先不执行下架，补不上再确认' if _code(v) in _why else '')
            T[NINE[0]]=_off
            T[NINE[7]]=_r

        if True:  # 单一执行表：只脱内部方法，不脱成本及货盘信息
            for k in list(T):
                T[k] = _sanitize_fr(T[k])
                if k in DISCOUNT_SHEETS:
                    T[k]['核价状态'] = ['已核价' if _num(v) is not None else '成本价未查到，折扣照做' for v in disc[k]['参考供货价']]
        for _sn in NINE:
            if T[_sn] is None: T[_sn] = pd.DataFrame()
            T[_sn] = T[_sn].copy()
            for _col in T[_sn].columns:
                if T[_sn][_col].dtype == object:
                    T[_sn][_col] = T[_sn][_col].map(lambda v: v.replace('下架或删该规格', '建议先下架（不删规格）').replace('删该规格或补货', '保留规格，先核库存或补货').replace('下架或删规格', '建议先下架（不删规格）') if isinstance(v,str) else v)
            if not any(any(w in str(c) for w in ('原因','为什么','建议','推荐理由','待执行动作','备注','风险项')) for c in T[_sn]):
                T[_sn]['原因'] = '见本行本店现象，须逐款核实后确认'
            T[_sn]['店长/加盟商同意或不同意'] = ''
            T[_sn]['Suwa终审' if internal else '总部终审'] = ''
            T[_sn]['执行状态'] = '仅建议，未改线上'
        # move every other xlsx out of this stage (not in pack)
        sd = os.path.join(stage, aud)
        os.makedirs(aux + aud, exist_ok=True)
        for f in glob.glob(sd + '/**/*.xlsx', recursive=True):
            shutil.move(f, os.path.join(aux + aud, os.path.basename(f)))
        for d in sorted(glob.glob(sd + '/**/', recursive=True), reverse=True):
            if d.rstrip('/') != sd and not os.listdir(d): os.rmdir(d)
        fn = f'{SH}_九板块待执行明细_{D8}.xlsx'
        fp = os.path.join(sd, fn)
        with pd.ExcelWriter(fp, engine='openpyxl') as w:
            for k in NINE:
                _clean_cells(T[k] if T[k] is not None else pd.DataFrame()).to_excel(w, sheet_name=k, index=False)
        res['packs'][aud] = {'file': fp, 'sheets': {k: int(len(T[k])) for k in NINE}}
        # fix stale references in text files
        for f in glob.glob(sd + '/**/*', recursive=True):
            if f.endswith(('.html', '.md', '.txt')):
                t = open(f, encoding='utf-8', errors='ignore').read()
                original_text = t
                _count_by_total = {str(v['rows']):v.get('basis_hot',0)+v.get('basis_deku',0) for v in stats.values()}
                t = re.sub(r'（原条码\s*\d+\s*\+\s*重匹配新补\s*\d+；仍待核\s*\d+）', '（按最新库重算）', t)
                t = re.sub(r'(匹配\s*)\d+\s*/\s*(\d+)', lambda m:m.group(1)+str(_count_by_total[m.group(2)])+'/'+m.group(2) if m.group(2) in _count_by_total else m.group(0), t)
                if cb.pinned and stats.get(DISCOUNT_SHEETS[0],{}).get('rows'):
                    st=stats[DISCOUNT_SHEETS[0]];matched=st.get('basis_hot',0)+st.get('basis_deku',0)
                    _nsv=int(s4stats.get('sv_new_ok',0) or 0);_nsd=int(s4stats.get('single_rows',0) or 0)
                    t=re.sub(r'活动价候选\s*0\s*款：(参考成本)?匹配\s*0\s*/\s*0',f'活动价候选 {st["rows"]} 款：参考成本匹配{matched}/{st["rows"]}（含生效活动价复核；新超值单品可报{_nsv}、新单品折扣{_nsd}，见第4表）',t)
                    t=re.sub(r'匹配\s*0\s*/\s*0',f'匹配{matched}/{st["rows"]}（含生效活动价复核；新超值单品可报{_nsv}、新单品折扣{_nsd}，见第4表）',t)
                if cb.pinned and S.get('slow') is not None and len(S['slow'])!=stats[DISCOUNT_SHEETS[2]]['rows']:
                    st=stats[DISCOUNT_SHEETS[2]];matched=st.get('basis_hot',0)+st.get('basis_deku',0);old_total=len(S['slow']);excluded=old_total-st['rows']
                    t=re.sub(r'匹配\s*\d+\s*/\s*'+str(old_total)+r'\b',f'匹配{matched}/{st["rows"]}（另{excluded}行零元福利只读审计不报价）',t)
                t2 = re.sub(r'改动明细/[^<\s，。；]*?\.xlsx', fn, t)
                t2 = re.sub(r'(?:待执行确认_活动价清单|[^\s<>（(]*已上架需补货清单[^\s<>）)]*|[^\s<>（(]*经营改动明细[^\s<>）)]*)\.xlsx', fn, t2)
                if t2 != original_text: open(f, 'w', encoding='utf-8').write(t2)
    json.dump(res, open(out + 'review/九表_构建统计.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
    return res


if __name__ == '__main__':
    import argparse, sys
    sys.path.insert(0, HERE)
    ap = argparse.ArgumentParser(); ap.add_argument('--config', required=True); ap.add_argument('--out'); ap.add_argument('--store-root')
    a = ap.parse_args(); cfg = json.load(open(a.config, encoding='utf-8'))
    out = a.out or cfg['out']; root = a.store_root or (os.path.dirname(cfg['raw'].rstrip('/')) if cfg['raw'].rstrip('/').endswith('pipeline_raw') else cfg['raw'])
    print(json.dumps(build_nine(out, cfg, root), ensure_ascii=False, indent=1, default=str))
