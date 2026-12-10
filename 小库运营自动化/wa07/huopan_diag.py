# -*- coding: utf-8 -*-
"""
【草案示例·未生效】货盘诊断原型（WA06 增补草案 4.9 / 5.12 配套）
- 只读：门店商品全量导出(E8)、得库货盘(国贸店导出)、多店销售毛利汇总；复用 K/ 下 newprod_dedup.run() 的三层去重（只读加载，不写字节码，不改 K/）
- 输出：内部版 xlsx、加盟商版 xlsx（防蒸馏口径）、看板「📦 货盘诊断」板块 HTML/PNG、自检 txt、stats json
- 所有阈值为【待定阈值】原型暂用值，待 Suwa 审定；门店定位 confirmed=false 时标「定位待确认」
用法：python3 huopan_diag.py huopan_config_taian_20261104.json [输出目录]
"""
import sys, os, re, json, importlib.util, subprocess, datetime
sys.dont_write_bytecode = True           # 不在 K/scripts 下生成 __pycache__
import warnings; warnings.filterwarnings('ignore')
import pandas as pd, numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CFGP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'huopan_config_taian_20261104.json')
C = json.load(open(CFGP, encoding='utf-8'))
SC = json.load(open(C['store_cfg'], encoding='utf-8'))
SCRIPTS = os.path.dirname(os.path.dirname(C['store_cfg']))
if not os.path.isfile(os.path.join(SCRIPTS,'newprod_dedup.py')):
    SCRIPTS = os.path.dirname(HERE)  # private config: canonical scripts/wa07 parent
SH, D8 = C['store_short'], C['date8']
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, f'草案示例_{SH}_{D8}')
os.makedirs(OUT, exist_ok=True)
T = C['thresholds']; POS = C['positioning']
TAG = '【WA08内部诊断】'
TBD = '【待定阈值·原型暂用】'
BOARDS = ['彩妆护肤', '3C数码', '日用百货', '个护家清', '礼品玩具', '服饰穿搭', '时尚潮玩', '成人用品']
BANDS = [('福利价≤0.01', -1, 0.011), ('0.01–10', 0.011, 10.0001), ('10–20', 10.0001, 20.0001), ('20–50', 20.0001, 50.0001), ('50–100', 50.0001, 100), ('≥100', 100, 1e12)]

def band(p):
    if pd.isna(p): return '无价格'
    for n, a, b in BANDS:
        if a < p <= b or (n == '≥100' and p >= 100): return n
    return '无价格'

# ---------- 板块：与 taian profile / newprod_dedup.board 同口径（逐字复制，店内分类|商品名称） ----------
def board_txt(t):
    if re.search('成人世界|成人用品|避孕|安全套|润滑|延时|情趣|计生|测孕|验孕|狼牙套|抠指套', t): return '成人用品'
    if re.search('数码|键盘|鼠标|耳机|充电|数据线|音箱|手机|电脑|自拍|蓝牙|充电宝', t): return '3C数码'
    if re.search('饰品|发饰|耳环|耳钉|项链|手链|戒指|配饰|美甲|穿戴甲|发夹|发圈|假发', t): return '时尚潮玩'
    if re.search('玩具|积木|盲盒|礼品|礼盒|送礼|公仔|手办|礼物', t): return '礼品玩具'
    if re.search('丝袜|内裤|衣物|袜|帽|围巾|拖鞋|睡衣|家居服|内衣|文胸|披肩|手套|鞋|泳装|泳衣|裙|T裤|衣帽', t): return '服饰穿搭'
    if re.search('洗发|沐浴|牙膏|牙刷|口腔|漱口|身体|美发|护发|男士|卫生巾|姨妈|湿巾|纸巾|抽纸|洗衣|清洁|润体|护手|吹风|洗护|母婴|个人护理|安睡裤', t): return '个护家清'
    if re.search('口红|唇|护肤|面膜|卸妆|洁面|底妆|粉底|眼|眉|香水|防晒|小样|修容|定妆|睫毛|美妆|精华|面霜|乳液|化妆|爽肤水|气垫|BB|高光|腮红|彩妆', t): return '彩妆护肤'
    return '日用百货'
REALBC = re.compile(r'^\d{8,14}$')
def real_bc(s):
    return [x for x in re.split(r'[,，;；\s/]+', str(s or '')) if REALBC.match(x) and len(set(x)) > 1]

# ---------- 1. 门店商品导出 ----------
X = pd.read_excel(C['products'], dtype=str).iloc[1:].copy()      # 第1行为字段说明
for c in ['价格', '库存', '月售']: X[c + 'n'] = pd.to_numeric(X[c], errors='coerce')
X['商品名称'] = X['商品名称'].fillna('').str.replace('\ufffc', '', regex=False).str.strip()
X['店内分类'] = X['店内分类'].fillna(''); X['规格名称'] = X['规格名称'].fillna('')
X['板块'] = (X['店内分类'] + '|' + X['商品名称']).apply(board_txt)
X['一级分类'] = X['店内分类'].str.split('；').str[0].str.split('>').str[0].replace('', '（未分类）')
X['价格带'] = X['价格n'].apply(band)
X['真条码'] = X['条形码(upc/ean等)'].apply(lambda s: bool(real_bc(s)))
def state(r):
    if r['售卖状态'] == '售卖中':
        if pd.isna(r['库存n']): return '售卖中·库存缺失'
        return '在售' if r['库存n'] > 0 else '库存为0'
    if r['售卖状态'] == '已下架': return '已下架'
    return '其他状态'
X['三态'] = X.apply(state, axis=1)
N = len(X); S = X[X['售卖状态'] == '售卖中']; A = X[X['三态'] == '在售']; Z0 = X[X['三态'] == '库存为0']; OFF = X[X['三态'] == '已下架']
ST3 = {k: int((X['三态'] == k).sum()) for k in ['在售', '库存为0', '已下架', '售卖中·库存缺失', '其他状态']}
BC_RATE = S['真条码'].mean()

# ---------- 2. 得库货盘 + 三层去重（复用 newprod_dedup.run，只读） ----------
spec = importlib.util.spec_from_file_location('newprod_dedup_ro', os.path.join(SCRIPTS, 'newprod_dedup.py'))
NP = importlib.util.module_from_spec(spec); spec.loader.exec_module(NP)
ns = NP.run(SC['store_full'], SH, SC.get('city', C['city']), SC['mt_id'], C['products'], '/tmp/huopan_np_unused', D8,
            opts=SC.get('newprod', {}))
G = ns.G.copy(); Zs = ns.Z.copy()
DEKU = getattr(NP, 'DEKU_DEFAULT', ''); SUMF = getattr(NP, 'SUMF_DEFAULT', '')
def fdate(p):
    try: return datetime.datetime.fromtimestamp(os.path.getmtime(p)).strftime('%Y-%m-%d')
    except Exception: return '未知'
DEKU_DATE = C.get('deku_date') or fdate(DEKU)
AGE = (datetime.datetime.strptime(D8, '%Y%m%d') - datetime.datetime.strptime(DEKU_DATE, '%Y-%m-%d')).days if DEKU_DATE != '未知' else None

# 多店标签（★S/★A）按 SKUID→真条码 关联
tagcol = next((c for c in Zs.columns if 'sku标签' in str(c).lower() or c == '标签'), None)
skucol = next((c for c in Zs.columns if str(c).upper() in ('SKU', 'SKUID', 'SKU ID')), None)
G['多店标签'] = ''
if tagcol:
    if skucol:
        m = Zs.dropna(subset=[skucol]).drop_duplicates(skucol).set_index(skucol)[tagcol].astype(str)
        G['多店标签'] = G['SKUID'].astype(str).map(m).fillna('')
    bcol = next((c for c in Zs.columns if '条码' in str(c)), None)
    if bcol:
        mb = Zs.dropna(subset=[bcol]).drop_duplicates(bcol).set_index(bcol)[tagcol].astype(str)
        miss = G['多店标签'] == ''
        G.loc[miss, '多店标签'] = G.loc[miss, '真条码'].apply(lambda L: next((mb[b] for b in (L or []) if b in mb.index), ''))
G['月销n'] = pd.to_numeric(G['月销n'], errors='coerce').fillna(0)
STAR = '|'.join(re.escape(x) for x in T['热销_多店标签'])
base_ok = (G['售卖状态'] == '售卖') & (G['商品类型'] == '单品') & (G['十三类'] == '') & (G['打假高风险'] == '') \
          & ~G['商品名称'].str.contains(NP.JUNK, regex=True) & ~G['多店标签'].str.contains('勿下单')
G['热销依据'] = np.where(G['月销n'] >= T['热销重点_国贸月销'], f"国贸月销≥{T['热销重点_国贸月销']}（重点）",
                np.where(G['月销n'] >= T['热销_国贸月销'], f"国贸月销≥{T['热销_国贸月销']}",
                np.where(G['多店标签'].str.contains(STAR, regex=True) if STAR else False, '多店标签' + G['多店标签'], '')))
HOT = G[base_ok & (G['热销依据'] != '')].copy()
# 命中门店商品 → 库存
Hn = X[X['售卖状态'] == '售卖中'].groupby('商品名称')['库存n'].max()
def cover(r):
    L = r['层']
    if L in ('①真条码', '②品牌+品名+规格', '③相似度≥85'):
        k = Hn.get(r['命中门店商品'], np.nan)
        return '已覆盖·在售有货' if (pd.notna(k) and k > 0) else '已覆盖·库存为0'
    if L == '③疑似70–85': return '疑似已有·待人工确认'
    if r.get('门店已下架同款'): return '仅有已下架同款'
    return '未覆盖'
HOT['覆盖状态'] = HOT.apply(cover, axis=1)
ORDER = {'已覆盖·在售有货': 0, '已覆盖·库存为0': 1, '仅有已下架同款': 2, '疑似已有·待人工确认': 3, '未覆盖': 4}
HOT['_o'] = HOT['覆盖状态'].map(ORDER)
HSPU = HOT.sort_values(['_o', '月销n'], ascending=[True, False]).drop_duplicates('SPUID')   # SPU 级：任一规格覆盖即覆盖
COV = HSPU['覆盖状态'].value_counts().reindex(ORDER.keys(), fill_value=0)
NH = len(HSPU); COV_RATE = (COV['已覆盖·在售有货'] + COV['已覆盖·库存为0']) / NH if NH else np.nan
COV_STOCK = COV['已覆盖·在售有货'] / NH if NH else np.nan

# ---------- 3. 组成表 ----------
def comp(by, rows=None):
    g = X.groupby(by)
    t = pd.DataFrame({'全部SKU': g.size(), '在售': g['三态'].apply(lambda s: (s == '在售').sum()),
                      '库存为0': g['三态'].apply(lambda s: (s == '库存为0').sum()), '已下架': g['三态'].apply(lambda s: (s == '已下架').sum()),
                      '商品数(SPU)': g['商品名称'].nunique(), '月售合计(售卖中)': X[X['售卖状态'] == '售卖中'].groupby(by)['月售n'].sum()}).fillna(0)
    if rows: t = t.reindex(rows, fill_value=0)
    t['售卖中'] = t['在售'] + t['库存为0']
    t['售卖中占比'] = t['售卖中'] / t['售卖中'].sum(); t['在售占比'] = t['在售'] / t['在售'].sum()
    t['库存为0率'] = np.where(t['售卖中'] > 0, t['库存为0'] / t['售卖中'].replace(0, np.nan), np.nan)
    t['月售占比'] = t['月售合计(售卖中)'] / max(t['月售合计(售卖中)'].sum(), 1)
    t = t[['全部SKU', '售卖中', '在售', '库存为0', '已下架', '商品数(SPU)', '售卖中占比', '在售占比', '库存为0率', '月售合计(售卖中)', '月售占比']]
    t.loc['合计'] = t.sum(numeric_only=True); t.loc['合计', '库存为0率'] = t.loc['合计', '库存为0'] / t.loc['合计', '售卖中']
    return t.reset_index().rename(columns={'index': by})
TB = comp('板块', BOARDS); TC1 = comp('一级分类').sort_values('全部SKU', ascending=False)
TCAT = S.groupby('商品类目名称').agg(售卖中=('商品名称', 'size'), 在售=('三态', lambda s: (s == '在售').sum()), 月售=('月售n', 'sum')).sort_values('售卖中', ascending=False).reset_index() if '商品类目名称' in S else pd.DataFrame()
BNAMES = [b[0] for b in BANDS] + ['无价格']
PB = pd.crosstab(S['板块'], S['价格带']).reindex(index=BOARDS, columns=BNAMES, fill_value=0)
PB.loc['合计'] = PB.sum(); PB['售卖中'] = PB.sum(axis=1)
PBT = PB.reset_index().rename(columns={'index': '板块'})

# ---------- 4. 定位对比 ----------
GB = G[(G['售卖状态'] == '售卖') & (G['商品类型'] == '单品')]
ref_sku = GB['板块'].value_counts(normalize=True).reindex(BOARDS, fill_value=0)
zcat = [c for c in Zs.columns if '店内分类' in str(c) or '店内类目' in str(c)]
znm = next((c for c in Zs.columns if c == '商品名称'), None)
Zs['板块'] = (Zs[zcat].fillna('').astype(str).agg('>'.join, axis=1) + '|' + (Zs[znm].fillna('') if znm else '')).apply(board_txt)
Zs['总销量n'] = pd.to_numeric(Zs.get('总销量'), errors='coerce').fillna(0)
ref_sale = Zs.groupby('板块')['总销量n'].sum().reindex(BOARDS, fill_value=0); ref_sale = ref_sale / ref_sale.sum()
tb = TB.set_index('板块').loc[BOARDS]
role = {b: ('主力' if b in POS['主力板块'] else '辅助' if b in POS['辅助板块'] else '补充') for b in BOARDS}
rows = []
for b in BOARDS:
    s_sh = tb.loc[b, '在售占比']; d1 = (s_sh - ref_sku[b]) * 100; d2 = (s_sh - ref_sale[b]) * 100
    under = T['主力偏少_pp'] if role[b] == '主力' else T['偏少_pp']
    if d1 >= T['偏多_pp'] and d2 >= T['偏多_pp']: f = '偏多'
    elif d1 <= under and d2 <= under: f = '偏少'
    elif d1 <= under or d2 <= under: f = '偏少（单一参照）'
    elif d1 >= T['偏多_pp'] or d2 >= T['偏多_pp']: f = '偏多（单一参照）'
    else: f = '持平'
    hb = HSPU[HSPU['板块'] == b]; hn = len(hb)
    hc = ((hb['覆盖状态'] == '已覆盖·在售有货') | (hb['覆盖状态'] == '已覆盖·库存为0')).sum()
    rows.append(dict(板块=b, 定位角色=role[b], 本店在售SKU=int(tb.loc[b, '在售']), 本店在售占比=s_sh, 本店月售占比=tb.loc[b, '月售占比'],
                     参照A_得库国贸SKU占比=ref_sku[b], 参照B_多店销量占比=ref_sale[b], 差A_pp=round(d1, 1), 差B_pp=round(d2, 1),
                     判定=f, 热销SPU=hn, 热销已覆盖=int(hc), 热销覆盖率=(hc / hn if hn else np.nan),
                     热销未覆盖=int((hb['覆盖状态'] == '未覆盖').sum()), 阈值来源=TBD + f"偏多≥+{T['偏多_pp']}pp／偏少≤{under}pp（两参照同向才判定）"))
POSC = pd.DataFrame(rows)
# 价格带对比（售卖中 vs 得库国贸）
GB_p = pd.to_numeric(GB['售价'], errors='coerce').apply(band).value_counts(normalize=True).reindex(BNAMES, fill_value=0)
S_p = S['价格带'].value_counts(normalize=True).reindex(BNAMES, fill_value=0)
PBC = pd.DataFrame({'价格带': BNAMES, '本店售卖中占比': S_p.values, '参照_得库国贸占比': GB_p.values})
PBC['差_pp'] = ((PBC['本店售卖中占比'] - PBC['参照_得库国贸占比']) * 100).round(1)
PBC['判定'] = np.where(PBC['差_pp'] >= T['偏多_pp'], '偏多', np.where(PBC['差_pp'] <= T['偏少_pp'], '偏少', '持平'))
PBC['阈值来源'] = TBD
# 角色结构（代理，仅内部参考）
n_cv = int((S['超值单品价'].fillna('无') != '无').sum()); n_dc = int((S['折扣价'].fillna('无') != '无').sum())
ROLE = pd.DataFrame([
    ('强转化（超值单品）代理：超值单品价≠无', n_cv, n_cv / len(S), 0.10),
    ('强曝光（单品折扣）代理：折扣价≠无', n_dc, n_dc / len(S), 0.20),
    ('强覆盖＋强利润（多件多折）：导出无成本价，无法再分', len(S) - n_cv - n_dc, (len(S) - n_cv - n_dc) / len(S), 0.70)],
    columns=['角色（代理口径）', '售卖中SKU', '本店占比', '内部参考占比（named/01 2025下半年，未入WA06正文）'])
ROLE['备注'] = '仅内部参考，不判定、不外发；是否纳入正式口径见待定事项'

# ---------- 5. 结论：最缺品类 / 需补货 / 建议重新上架 ----------
P2 = POSC.copy()
P2 = P2[(P2['判定'].str.startswith('偏少') | (P2['热销覆盖率'] < COV_RATE)) & (P2['热销SPU'] >= T.get('最缺品类_最少热销SPU', 10))]
P2['_s'] = P2['热销未覆盖'] * np.where(P2['判定'].str.startswith('偏少'), 2, 1) * np.where(P2['定位角色'] == '主力', 1.5, 1)
LACK = P2.sort_values(['_s', '热销覆盖率'], ascending=[False, True]).head(T['最缺品类_取前'])
LACK_B = list(LACK['板块'])
def lack_reason(r):
    x = []
    if r['判定'].startswith('偏少'):
        w_ = '、'.join(n for n, d in [('参照A', r['差A_pp']), ('参照B', r['差B_pp'])] if d <= (T['主力偏少_pp'] if r['定位角色'] == '主力' else T['偏少_pp']))
        x.append(f"在售占比 {r['本店在售占比']*100:.1f}%，低于{w_}（差 A {r['差A_pp']:+.1f}／B {r['差B_pp']:+.1f}pp）")
    x.append(f"连锁热销 {r['热销SPU']} 款本店覆盖 {r['热销已覆盖']} 款（{r['热销覆盖率']*100:.0f}%），未上 {r['热销未覆盖']} 款")
    if r['定位角色'] == '主力': x.append('属门店定位主力板块')
    return '；'.join(x)
LACK = LACK.assign(原因=LACK.apply(lack_reason, axis=1))[['板块', '定位角色', '判定', '热销SPU', '热销已覆盖', '热销覆盖率', '热销未覆盖', '原因']]
# 细类：得库总部店内分类末级 × 未覆盖热销
cc = next((c for c in G.columns if c == '总部店内分类'), None)
SUBLACK = (HSPU[HSPU['覆盖状态'] == '未覆盖'].assign(细类=HSPU[cc].fillna('').str.split('>').str[-1] if cc else '')
           .groupby(['板块', '细类']).size().sort_values(ascending=False).head(15).reset_index(name='未覆盖热销SPU'))
# 热销名称集合（用于本店行回标）
hot_names = set(HOT.loc[HOT['层'].isin(['①真条码', '②品牌+品名+规格', '③相似度≥85']), '命中门店商品'])
hot_bc = set(b for L in HOT['真条码'] for b in (L or []))
def is_hot(r): return (r['商品名称'] in hot_names) or any(b in hot_bc for b in real_bc(r['条形码(upc/ean等)']))
X['连锁热销'] = X.apply(is_hot, axis=1)
# 需补货：售卖中&库存0 且（月售>0 或 连锁热销 或 属最缺品类）
R = X[X['三态'] == '库存为0'].copy()
R['补货依据'] = R.apply(lambda r: '；'.join([s for s, ok in [('近30天有销', r['月售n'] > 0), ('连锁热销', r['连锁热销']), ('属最缺品类', r['板块'] in LACK_B)] if ok]), axis=1)
R = R[R['补货依据'] != '']
RW = R[(R['月售n'] <= 0) & ~R['连锁热销']].copy()          # 仅因「属最缺品类」→ 关注，不进需补货主清单
R = R[(R['月售n'] > 0) | R['连锁热销']]
R['优先级'] = np.where(R['月售n'] > 0, 'P1 有销断货', 'P2 连锁热销断货')
RQ = R.sort_values(['优先级', '月售n'], ascending=[True, False])[['优先级', '板块', '商品名称', '规格名称', '店内码/货号', '条形码(upc/ean等)', '价格n', '库存n', '月售n', '补货依据']] \
    .rename(columns={'价格n': '售价', '库存n': '库存', '月售n': '近30天月售'})
# 低库存热销关注（1–5，沿用5.5关注档）
LOWH = X[(X['三态'] == '在售') & X['库存n'].between(1, 5) & X['连锁热销']]
# 建议重新上架
def relist(r):
    bad = []
    if str(r.get('违规下架') or 'nan') != 'nan': bad.append('平台违规下架')
    if str(r.get('合规状态') or 'nan') not in ('nan', ''): bad.append('合规状态：' + str(r['合规状态']))
    if str(r.get('审核状态')) == '未通过-待修正': bad.append('审核未通过-待修正')
    if r['价格n'] is not None and r['价格n'] <= 0.011: bad.append('福利价商品（勿动）')
    if re.search(NP.JUNK, r['商品名称']): bad.append('福利/赠品/补差价类')
    if bad: return '暂不建议·先处理：' + '、'.join(bad)
    sig = [s for s, ok in [('连锁热销', r['连锁热销']), ('近30天有销', r['月售n'] > 0), ('属最缺品类', r['板块'] in LACK_B)] if ok]
    if r['库存n'] > 0: return '建议重新上架' + ('（优先：' + '、'.join(sig) + '）' if sig else '')
    return '补货后重新上架' + ('（优先：' + '、'.join(sig) + '）' if sig else '')
OFF = X[X['三态'] == '已下架'].copy(); OFF['判定'] = OFF.apply(relist, axis=1)
OFFT = OFF[['判定', '板块', '商品名称', '规格名称', '店内码/货号', '条形码(upc/ean等)', '价格n', '库存n', '月售n', '连锁热销', '审核状态', '合规状态', '违规下架']] \
    .rename(columns={'价格n': '售价', '库存n': '库存', '月售n': '近30天月售'}).sort_values('判定')
RL = OFFT[~OFFT['判定'].str.startswith('暂不建议')]

# ---------- 6. 缺口（沿用 5.3 六类原因） ----------
GAPS = []
if BC_RATE < T['条码覆盖率下限']:
    GAPS.append(dict(缺口='门店商品真条码覆盖率低', 现值=f'{BC_RATE*100:.1f}%（售卖中 {int(S["真条码"].sum())}/{len(S)}）', 原因类别='1 后台无数据（字段为空）',
                     影响='三层去重第①层（真条码）只覆盖少数商品，热销覆盖更多靠②③层，存在漏判/误判', 替代口径='②品牌+核心品名+规格、③相似度；疑似进人工确认', 谁来补='店长在后台补条码（加盟商版「补条码」清单）', 是否阻断='否'))
if AGE is None or AGE > T['得库货盘_过期天数']:
    GAPS.append(dict(缺口='得库货盘超过更新周期', 现值=f'取数日 {DEKU_DATE}，距诊断 {AGE} 天', 原因类别='4 外部系统未提供', 影响='热销定义可能过期', 替代口径='沿用最近一版并标注日期', 谁来补='小新（得库导出）', 是否阻断='否'))
GAPS.append(dict(缺口='门店商品导出无成本价/毛利', 现值='E8 无采购价列', 原因类别='4 外部系统未提供', 影响='强覆盖/强利润无法拆分，角色结构只给代理口径', 替代口径='超值单品价、折扣价代理', 谁来补='总部（如需，可由得库采购价按条码回填）', 是否阻断='否'))
GAPS.append(dict(缺口='15天销量', 现值='E8 只有「月售」（近30天）', 原因类别='4 外部系统未提供', 影响='「有销断货」按近30天近似', 替代口径='月售>0', 谁来补='—', 是否阻断='否'))
if ST3['售卖中·库存缺失'] or ST3['其他状态']:
    GAPS.append(dict(缺口='售卖状态/库存异常值', 现值=f"库存缺失 {ST3['售卖中·库存缺失']}／其他状态 {ST3['其他状态']}", 原因类别='5 主数据冲突', 影响='三态合计需单列', 替代口径='单列「待核」', 谁来补='店长', 是否阻断='否'))
GAPS.append(dict(缺口='门店定位', 现值='原型按门店资料推断（confirmed=false）', 原因类别='5 主数据冲突（无正式定位字段）', 影响='主力/辅助板块划分待确认', 替代口径='按经营品类＋店名＋客单推断，标「定位待确认」', 谁来补='Suwa／店长确认', 是否阻断='否'))
GAPT = pd.DataFrame(GAPS)

# ---------- 7. 自检（草案新增 #47–#55） ----------
CK = []
def ck(no, item, ok, val): CK.append((no, item, 'PASS' if ok else 'FAIL', val))
s3 = sum(ST3.values())
ck('47', '三态合计＝导出行数；库存为0＝库存报警卡口径', s3 == N and ST3['库存为0'] == int((S['库存n'] == 0).sum()), f"在售{ST3['在售']}+库存为0 {ST3['库存为0']}+已下架{ST3['已下架']}+待核{ST3['售卖中·库存缺失']+ST3['其他状态']}={s3}／导出{N}")
ck('48', '板块合计、价格带合计＝售卖中规格数', int(TB.iloc[-1]['售卖中']) == len(S) and int(PB.loc['合计', '售卖中']) == len(S), f"板块{int(TB.iloc[-1]['售卖中'])}／价格带{int(PB.loc['合计','售卖中'])}／售卖中{len(S)}")
ck('49', '偏多/偏少每条带阈值来源；【待定】阈值未写成定论', POSC['阈值来源'].str.contains('待定').all(), '全部标' + TBD)
ck('50', '热销货盘写明来源文件、取数日、行数，超期标「过期」', bool(DEKU) and NH > 0, f"{os.path.basename(DEKU)}／{DEKU_DATE}／{len(G)}行／热销SPU {NH}" + ('／过期' if (AGE or 0) > T['得库货盘_过期天数'] else ''))
ck('51', '条码覆盖率已算；低于下限进缺口表', (BC_RATE >= T['条码覆盖率下限']) or any(g['缺口'].startswith('门店商品真条码') for g in GAPS), f'{BC_RATE*100:.1f}%')
ck('52', '需补货⊆售卖中库存为0；重新上架⊆已下架且已剔违规/审核/福利', set(RQ.index) <= set(Z0.index) and set(RL.index) <= set(OFF.index), f'需补货{len(RQ)}／建议重新上架(含补货后){len(RL)}')
CK_PENDING = ('53', '加盟商版货盘卡片过防蒸馏词表扫描'); CK_P54 = ('54', '货盘诊断 xlsx 各 sheet 齐全'); CK_P55 = ('55', '复核截图含货盘诊断板块')

# ---------- 8. 写内部版 xlsx ----------
from openpyxl.styles import Font, PatternFill, Alignment
def style(w, banner=None):
    for ws in w.book.worksheets:
        for col in ws.columns:
            L = max((len(str(c.value)) if c.value is not None else 0) for c in col[:200]); ws.column_dimensions[col[0].column_letter].width = min(max(8, L * 1.4), 60)
        ws.freeze_panes = 'A3'
        ws.insert_rows(1); ws['A1'] = banner or (TAG + '货盘诊断原型输出，规则待 Suwa 审定；阈值为原型暂用值'); ws['A1'].font = Font(bold=True, color='C00000')
        for c in ws[2]: c.font = Font(bold=True, color='FFFFFF'); c.fill = PatternFill('solid', fgColor='1F3D2B')
PCT_COLS = ['售卖中占比', '在售占比', '库存为0率', '月售占比', '本店在售占比', '本店月售占比', '参照A_得库国贸SKU占比', '参照B_多店销量占比', '热销覆盖率', '本店售卖中占比', '参照_得库国贸占比', '本店占比', '内部参考占比（named/01 2025下半年，未入WA06正文）']
def pct(df):
    d = df.copy()
    for c in d.columns:
        if c in PCT_COLS: d[c] = d[c].apply(lambda v: f'{v*100:.1f}%' if pd.notna(v) else '—')
    return d
EXPL = [('状态', TAG + 'WA08 货盘诊断内部数据；待定阈值保持原值，仅内部参考'),
        ('门店', f"{C['store_full']}（美团 {C['mt_id']}），导出 {D8}"),
        ('三态口径', '在售＝售卖中且库存>0；库存为0＝售卖中且库存=0（与 4.1 库存报警同口径）；已下架＝售卖状态=已下架'),
        ('板块口径', '沿用新品推荐八板块与现有 board() 归类（店内分类＋商品名称关键词）'),
        ('价格带', '福利价≤0.01／0.01–10／10–20／20–50／50–100／≥100（分档点取自 WA06 现有 5.11.4 ≤10、5.11.3 ≤20、4.2 单价≥50/≥100）'),
        ('门店定位', f"{POS['类型']}；依据：{POS['依据']}；商圈：{POS['商圈客群']}；季节：{POS['气候季节']}；主力板块 {'、'.join(POS['主力板块'])}" + ('' if POS.get('confirmed') else '｜定位待确认')),
        ('定位对比参照', 'A＝得库国贸店货盘（售卖·单品）各板块SKU占比；B＝多店销售毛利汇总各板块销量占比。本店用「在售」占比比较；两参照同向超阈值判偏多/偏少，只一项超标记「单一参照」'),
        ('热销货盘', f"{os.path.basename(DEKU)}（国贸店导出，取数日 {DEKU_DATE}）＋{os.path.basename(SUMF)}（多店汇总）；热销＝国贸月销≥{T['热销_国贸月销']}（≥{T['热销重点_国贸月销']}重点，沿用4.2参考货盘线）或多店标签{'/'.join(T['热销_多店标签'])}；只留售卖·单品，剔除十三类、打假高风险、福利赠品、勿下单"),
        ('覆盖判定', '沿用 5.9 三层去重：①真条码／②品牌+品名+规格／③相似度≥85 判已覆盖（再按命中商品库存分有货/库存为0）；70–85 疑似待人工确认；<70 且后台有已下架同款→仅有已下架同款；其余未覆盖。按SPU计'),
        ('阈值', '全部为' + TBD + '：' + json.dumps(T, ensure_ascii=False)),
        ('限制', '月售为近30天；无成本价；门店条码覆盖率低时第①层弱；参照A为单店（国贸）货盘')]
XI = os.path.join(OUT, f'{SH}_货盘诊断_草案示例_{D8}.xlsx')
with pd.ExcelWriter(XI, engine='openpyxl') as w:
    pd.DataFrame(EXPL, columns=['项目', '口径']).to_excel(w, sheet_name='说明', index=False)
    pd.DataFrame([(k, v) for k, v in ST3.items()] + [('导出总行数', N), ('售卖中', len(S)), ('库存为0占售卖中', f"{ST3['库存为0']/len(S)*100:.1f}%"), ('售卖中真条码覆盖率', f'{BC_RATE*100:.1f}%')], columns=['项目', '数量']).to_excel(w, sheet_name='①三态', index=False)
    pct(TB).to_excel(w, sheet_name='①板块组成', index=False)
    PBT.to_excel(w, sheet_name='①价格带×板块', index=False)
    pct(TC1).to_excel(w, sheet_name='①店内一级分类', index=False)
    if len(TCAT): TCAT.head(60).to_excel(w, sheet_name='①平台类目Top60', index=False)
    pct(POSC).to_excel(w, sheet_name='②定位对比_板块', index=False)
    pct(PBC).to_excel(w, sheet_name='②定位对比_价格带', index=False)
    pct(ROLE).to_excel(w, sheet_name='②角色结构_内部参考', index=False)
    hc = HSPU.groupby(['板块', '覆盖状态']).size().unstack(fill_value=0).reindex(index=BOARDS, columns=list(ORDER), fill_value=0)
    hc['热销SPU'] = hc.sum(axis=1); hc.loc['合计'] = hc.sum(); hc['覆盖率'] = ((hc['已覆盖·在售有货'] + hc['已覆盖·库存为0']) / hc['热销SPU']).map(lambda v: f'{v*100:.0f}%' if pd.notna(v) else '—')
    hc.reset_index().rename(columns={'index': '板块'}).to_excel(w, sheet_name='③热销覆盖_板块', index=False)
    hcols = ['覆盖状态', '板块', '商品名称', '规格名称', '热销依据', '月销n', '总销量', '动销门店数', '多店标签', '层', '相似度', '命中门店商品', '售价']
    HSPU.sort_values(['_o', '月销n'], ascending=[False, False])[[c for c in hcols if c in HSPU]].rename(columns={'月销n': '国贸月销', '售价': '国贸售价'}).to_excel(w, sheet_name='③热销覆盖_明细', index=False)
    LACK.assign(热销覆盖率=LACK['热销覆盖率'].map(lambda v: f'{v*100:.0f}%')).to_excel(w, sheet_name='④最缺品类', index=False)
    SUBLACK.to_excel(w, sheet_name='④最缺细类Top15', index=False)
    RQ.to_excel(w, sheet_name='④需补货', index=False)
    RW[['板块', '商品名称', '规格名称', '店内码/货号', '价格n', '库存n']].rename(columns={'价格n': '售价', '库存n': '库存'}).to_excel(w, sheet_name='④关注_最缺品类断货无销', index=False)
    OFFT.to_excel(w, sheet_name='④已下架_重新上架判定', index=False)
    GAPT.to_excel(w, sheet_name='缺口', index=False)
    pd.DataFrame([(k, TBD, v) for k, v in T.items()], columns=['阈值', '状态', '原型暂用值']).to_excel(w, sheet_name='阈值_待定', index=False)
    style(w)

# ---------- 9. 加盟商版 xlsx（5.6 防蒸馏：不写阈值/档位/条款号/内部术语/参照来源） ----------
XF = os.path.join(OUT, f'{SH}_货盘体检_加盟商版_草案示例_{D8}.xlsx')
fz_over = [r for _, r in POSC.iterrows() if r['判定'] == '偏多']; fz_under = [r for _, r in POSC.iterrows() if r['判定'].startswith('偏少')]
F_SUM = [('本店商品（规格）', N), ('正在卖、有货', ST3['在售']), ('正在卖、但库存为0（顾客买不到）', ST3['库存为0']), ('已下架', ST3['已下架']),
         ('商品偏少的品类', '、'.join(r['板块'] for r in fz_under) or '无'), ('商品偏多的品类', '、'.join(r['板块'] for r in fz_over) or '无'),
         ('最需要补充的品类', '、'.join(LACK_B)), ('连锁热销商品本店已在卖', f"{COV['已覆盖·在售有货']+COV['已覆盖·库存为0']} / {NH} 款（其中 {COV['已覆盖·库存为0']} 款库存为0）"),
         ('建议补货', f'{len(RQ)} 个'), ('建议重新上架', f'{len(RL)} 个')]
FT = TB[TB['板块'] != '合计'][['板块', '售卖中', '在售', '库存为0', '已下架', '在售占比']].rename(columns={'售卖中': '在卖规格', '在售': '有货', '库存为0': '库存为0'})
FT['在售占比'] = FT['在售占比'].map(lambda v: f'{v*100:.1f}%')
FPB = PBT[PBT['板块'] == '合计'].drop(columns=['板块']).T.reset_index(); FPB.columns = ['价格区间（元）', '在卖规格数']
FPB['价格区间（元）'] = FPB['价格区间（元）'].replace({'福利价≤0.01': '0.01元福利款', '售卖中': '合计'})
FRQ = RQ.copy(); FRQ['优先级'] = FRQ['优先级'].str.replace(r'^P\d ', '', regex=True); FRQ['补货原因'] = FRQ['补货依据'].str.replace('属最缺品类', '本店该品类偏少').str.replace('连锁热销', '连锁门店卖得好'); FRQ = FRQ.drop(columns=['补货依据'])
FRQ.insert(0, '店长确认（补/不补）', '')
FRL = RL.drop(columns=['审核状态', '合规状态', '违规下架', '连锁热销']).copy(); FRL['判定'] = FRL['判定'].str.replace('连锁热销', '连锁门店卖得好').str.replace('属最缺品类', '本店该品类偏少').str.replace('近30天有销', '近30天有销量')
FRL.insert(0, '店长确认（上/不上）', '')
FMISS = HSPU[HSPU['覆盖状态'] == '未覆盖'].sort_values('月销n', ascending=False)
FMISS = FMISS[FMISS['板块'].isin(LACK_B)].groupby('板块').head(10)[['板块', '商品名称', '规格名称']]
FMISS['说明'] = '连锁门店卖得好、本店未上；上架前请在后台再搜一次确认没有'
with pd.ExcelWriter(XF, engine='openpyxl') as w:
    pd.DataFrame(F_SUM, columns=['项目', '本店情况']).to_excel(w, sheet_name='货盘概况', index=False)
    FT.to_excel(w, sheet_name='分品类', index=False); FPB.to_excel(w, sheet_name='价格分布', index=False)
    FRQ.to_excel(w, sheet_name='建议补货', index=False); FRL.to_excel(w, sheet_name='建议重新上架', index=False)
    FMISS.to_excel(w, sheet_name='建议补充的商品', index=False)
    style(w, '货盘体检，仅建议，未改线上')
# 防蒸馏扫描（#53）
FORBID = ['得库', '国贸', '标准库', '多店汇总', '★', '强转化', '强曝光', '强覆盖', '强利润', '1+2+3+4', 'WA0', '阈值', '待定', 'pp', '层①', '①真条码', '相似度', '红线', '参照', '5.', '4.9', 'named']
from openpyxl import load_workbook
hits = []
for ws in load_workbook(XF).worksheets:
    hdr = [c.value for c in ws[2]]
    for row in ws.iter_rows(min_row=1, values_only=True):
        for h_, v in zip(hdr, row):
            if v is None or isinstance(v, (int, float)) or h_ in ('商品名称', '规格名称', '店内码/货号', '条形码(upc/ean等)'): continue
            for f in FORBID:
                if f in str(v) and not re.fullmatch(r'[\d.%/ ]+', str(v)): hits.append((ws.title, f, str(v)[:30]))

# ---------- 10. 看板「📦 货盘诊断」板块 HTML → PNG ----------
DASH = C.get('dashboard_html') or C.get('看板html') or ''  # 由配置传入；缺省则只用内联基础 CSS
css = ''
try:
    h = open(DASH, encoding='utf-8').read(); css = h[h.find('<style'):h.find('</style>') + 8]
except Exception: pass
def bar(v, mx, col='#2f6b47'): return f'<div style="background:#eee;width:120px;height:9px;display:inline-block;vertical-align:middle"><div style="background:{col};width:{0 if mx==0 else v/mx*120:.0f}px;height:9px"></div></div>'
def P(v): return f'{v*100:.1f}%' if pd.notna(v) else '—'
trs = ''.join(f"<tr><td>{r['板块']}<small>（{r['定位角色']}）</small></td><td>{r['本店在售SKU']}</td><td>{bar(r['本店在售占比'],0.6)} {P(r['本店在售占比'])}</td><td>{P(r['参照A_得库国贸SKU占比'])}</td><td>{P(r['参照B_多店销量占比'])}</td>"
              f"<td>{r['差A_pp']:+.1f}／{r['差B_pp']:+.1f}</td><td class='{'warn' if r['判定'].startswith('偏少') else ''}'><b>{r['判定']}</b></td><td>{r['热销已覆盖']}/{r['热销SPU']}（{P(r['热销覆盖率'])}）</td><td>{r['热销未覆盖']}</td></tr>" for _, r in POSC.iterrows())
mxb = max(PB.loc['合计', BNAMES].max(), 1)
pbh = ''.join(f"<tr><td>{b}</td><td>{int(PB.loc['合计', b])}</td><td>{bar(PB.loc['合计', b], mxb, '#b26a00')} {P(PB.loc['合计', b]/len(S))}</td><td>{P(GB_p[b])}</td><td>{PBC.set_index('价格带').loc[b,'判定']}</td></tr>" for b in BNAMES)
rqh = ''.join(f"<tr><td>{r['优先级']}</td><td>{r['板块']}</td><td>{str(r['商品名称'])[:26]}</td><td>{r['近30天月售']:.0f}</td><td>{r['补货依据']}</td></tr>" for _, r in RQ.head(8).iterrows())
rlh = ''.join(f"<tr><td>{r['判定']}</td><td>{str(r['商品名称'])[:26]}</td><td>{r['库存']:.0f}</td></tr>" for _, r in RL.iterrows()) or '<tr><td colspan=3>无</td></tr>'
lkh = ''.join(f"<li><b>{r['板块']}</b>：{r['原因']}</li>" for _, r in LACK.iterrows())
sbh = '、'.join(f"{r['细类']}（{r['未覆盖热销SPU']}）" for _, r in SUBLACK.head(6).iterrows())
HTML = f"""<!doctype html><html><head><meta charset="utf-8">{css}<style>body{{background:#f4f1ea}} .draft{{background:#c00;color:#fff;padding:6px 12px;font-weight:bold;border-radius:6px;margin-bottom:8px}} table{{font-size:12px}} small{{color:#777}}</style></head><body><div class="wrap">
<div class="draft">{TAG} 货盘诊断板块（WA06 增补草案 4.9，待 Suwa 审定）· {C['store_full']} · 导出 {D8} · 阈值为原型暂用值</div>
<div class="card s12"><div class="lbl">📦 货盘诊断 ①货盘组成（售卖中 {len(S)} 规格；导出 {N} 行）</div>
<div class="grid" style="grid-template-columns:repeat(5,1fr);gap:10px"><div><div class="k">{ST3['在售']}</div>在售（有货）</div><div><div class="k warn">{ST3['库存为0']}</div>库存为0（{P(ST3['库存为0']/len(S))}）</div><div><div class="k">{ST3['已下架']}</div>已下架</div>
<div><div class="k {'warn' if BC_RATE<T['条码覆盖率下限'] else ''}">{P(BC_RATE)}</div>真条码覆盖率<br><small>下限{TBD}{T['条码覆盖率下限']*100:.0f}%</small></div><div><div class="k">{P(COV_RATE)}</div>连锁热销覆盖率<br><small>{COV['已覆盖·在售有货']+COV['已覆盖·库存为0']}/{NH} SPU；有货 {P(COV_STOCK)}</small></div></div></div>
<div class="card s12"><div class="lbl">②与门店定位对比 · 定位：{POS['类型']}{'' if POS.get('confirmed') else '（定位待确认）'}｜参照A 得库国贸SKU占比／参照B 多店销量占比｜{TBD} 偏多≥+{T['偏多_pp']}pp、偏少≤{T['偏少_pp']}pp（主力≤{T['主力偏少_pp']}pp）</div>
<table><tr><th>板块</th><th>在售SKU</th><th>本店在售占比</th><th>参照A</th><th>参照B</th><th>差(pp) A／B</th><th>判定</th><th>③热销覆盖</th><th>热销未上</th></tr>{trs}</table>
<table style="margin-top:8px"><tr><th>价格带</th><th>售卖中</th><th>本店占比</th><th>参照A</th><th>判定</th></tr>{pbh}</table>
<p class="note">角色结构（内部参考，不判定）：超值单品 {n_cv}（{P(n_cv/len(S))}）／单品折扣 {n_dc}（{P(n_dc/len(S))}）；参考 named/01 10/20/30/40 未入正文。</p></div>
<div class="card s6"><div class="lbl warn">④结论 · 最缺品类</div><ol>{lkh}</ol><p class="note">最缺细类（未上热销SPU）：{sbh}</p>
<div class="lbl">④建议重新上架（{len(RL)}，已下架 {ST3['已下架']} 中剔除违规/审核未过/福利价）</div><table><tr><th>判定</th><th>商品</th><th>库存</th></tr>{rlh}</table></div>
<div class="card s6"><div class="lbl warn">④需补货 {len(RQ)} 个（P1 有销断货 {int((RQ['优先级'].str.startswith('P1')).sum())}／P2 连锁热销断货 {int((RQ['优先级'].str.startswith('P2')).sum())}；另：最缺品类断货无销 {len(RW)} 个只列关注）</div>
<table><tr><th>优先级</th><th>板块</th><th>商品</th><th>月售</th><th>依据</th></tr>{rqh}</table><p class="note">全量见 xlsx「④需补货」；4.1 补货清单口径不变。低库存(1–5)连锁热销 {len(LOWH)} 个另列关注。</p></div>
<div class="card s12"><div class="lbl">缺口</div>{'；'.join(f"{g['缺口']}：{g['现值']}（{g['原因类别']}，{'阻断' if g['是否阻断']=='是' else '不阻断'}）" for g in GAPS)}</div>
</div></body></html>"""
HP = os.path.join(OUT, f'{SH}_看板_货盘诊断板块_草案示例_{D8}.html'); open(HP, 'w', encoding='utf-8').write(HTML)
PNG = os.path.join(OUT, f'{SH}_看板_货盘诊断板块_草案示例_{D8}.png')
subprocess.run(['google-chrome', '--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--window-size=1280,2000', f'--screenshot={PNG}', 'file://' + HP], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)

ck(*CK_PENDING, not hits, f'命中 {len(hits)}' + (f'：{hits[:5]}' if hits else ''))
need = ['说明', '①三态', '①板块组成', '①价格带×板块', '②定位对比_板块', '③热销覆盖_板块', '④最缺品类', '④需补货', '④已下架_重新上架判定', '缺口']
ck(*CK_P54, all(s in load_workbook(XI, read_only=True).sheetnames for s in need), f'{len(need)} 必需 sheet')
ck(*CK_P55, os.path.exists(PNG) and os.path.getsize(PNG) > 20000, os.path.basename(PNG))
CKT = '\n'.join(f'#{a} {b}：{c}（{d}）' for a, b, c, d in CK)
open(os.path.join(OUT, f'货盘诊断_自检_草案示例_{D8}.txt'), 'w', encoding='utf-8').write(TAG + '\n' + CKT + '\n')
STATS = dict(三态=ST3, 导出行数=N, 售卖中=len(S), 条码覆盖率=round(BC_RATE, 4), 热销SPU=NH, 覆盖=COV.to_dict(), 覆盖率=round(COV_RATE, 4), 有货覆盖率=round(COV_STOCK, 4),
             定位判定={r['板块']: (r['判定'], r['差A_pp'], r['差B_pp'], round(r['本店在售占比'] * 100, 1)) for _, r in POSC.iterrows()},
             价格带={b: int(PB.loc['合计', b]) for b in BNAMES}, 价格带判定=dict(zip(PBC['价格带'], zip(PBC['判定'], PBC['差_pp']))),
             最缺品类=LACK_B, 最缺细类=SUBLACK.head(8).to_dict('records'), 需补货=len(RQ), 需补货分级=RQ['优先级'].value_counts().to_dict(), 关注_最缺品类断货无销=len(RW), 低库存热销=len(LOWH),
             已下架判定=OFFT['判定'].value_counts().to_dict(), 建议重新上架=len(RL), 角色代理=dict(超值单品=n_cv, 折扣=n_dc), 得库=os.path.basename(DEKU), 得库日期=DEKU_DATE,
             防蒸馏命中=len(hits), 自检=CK)
json.dump(STATS, open(os.path.join(OUT, f'货盘诊断_stats_{D8}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
print(CKT); print(json.dumps(STATS, ensure_ascii=False, default=str)[:3000])

if any(row[2] != 'PASS' for row in CK):
    raise SystemExit(2)
