# WA07 评分区块插入（通用）：只读源看板，插入「店铺综合评分」「货盘评分」区块。
# 白话原因由本店评分 JSON／输入数生成，不写死泰安文案（修复 WA07 样张脚本局限）。
# 格式＝Suwa 2026-11-05 14:51 确认：百分制得分率＋档位（好/一般/待提升）＋白话原因；
# 不出现权重、满分、阈值、公式、条款号、相似度数值（5.6／5.13.4）。
# 用法: python3 make_preview_wa07.py 店铺评分.json 货盘评分.json 源目录 输出目录
#   可选环境变量 DIAG_STORE_SHORT / DIAG_DATE8 / DIAG_SHOP_TYPE_NOTE / DIAG_SCORE_INPUT（店铺评分输入 json，用于更细白话）
import sys, os, json, re, html
ST_JSON, HP_JSON, SRC, W = sys.argv[1:5]
st = json.load(open(ST_JSON, encoding='utf-8'))
hp = json.load(open(HP_JSON, encoding='utf-8'))
SIN = {}
if os.environ.get('DIAG_SCORE_INPUT') and os.path.exists(os.environ['DIAG_SCORE_INPUT']):
    SIN = json.load(open(os.environ['DIAG_SCORE_INPUT'], encoding='utf-8'))
STORE = os.environ.get('DIAG_STORE_SHORT') or hp.get('店型') or ''
DATE8 = os.environ.get('DIAG_DATE8') or ''
DD = f'{DATE8[:4]}-{DATE8[4:6]}-{DATE8[6:]}' if len(DATE8) == 8 else DATE8
SHOP_NOTE = os.environ.get('DIAG_SHOP_TYPE_NOTE') or (hp.get('店型备注') or '')
SHOP_TYPE = hp.get('店型') or '综合美妆店'

def tier(p):
    if p is None: return ('未采到', '#8e8e93', 'rgba(142,142,147,.16)')
    if p >= 80: return ('好', '#1f8a3c', 'rgba(52,199,89,.16)')
    if p >= 60: return ('一般', '#0062cc', 'rgba(0,122,255,.12)')
    return ('待提升', '#c25a00', 'rgba(255,149,0,.18)')

CSS = '''<style>
.sc-wrap{display:grid;grid-template-columns:260px 1fr;gap:18px;align-items:start}
@media(max-width:900px){.sc-wrap{grid-template-columns:1fr}}
.sc-hero{background:#111;color:#fff;border-radius:22px;padding:20px;text-align:center}
.sc-hero .num{font-size:64px;font-weight:800;line-height:1;margin:8px 0 4px;letter-spacing:-1px}
.sc-hero .gr{display:inline-block;font-size:28px;font-weight:800;background:#C8F33D;color:#111;border-radius:14px;padding:2px 18px;margin:6px 0}
.sc-hero .sub{font-size:12px;color:#c7c7cc;line-height:1.6}
.sc-dims{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}
@media(max-width:900px){.sc-dims{grid-template-columns:1fr}}
.sc-d{background:rgba(255,255,255,.78);border:1px solid #e5e5ea;border-radius:16px;padding:12px 14px}
.sc-d .h{display:flex;justify-content:space-between;align-items:center;gap:8px}
.sc-d .h b{font-size:14px}.sc-d .v{font-size:22px;font-weight:800}
.sc-d .t{font-size:12px;font-weight:700;padding:2px 10px;border-radius:99px;white-space:nowrap}
.sc-bar{height:8px;border-radius:99px;background:rgba(118,118,128,.14);overflow:hidden;margin:8px 0 6px}.sc-bar div{height:100%;border-radius:99px;background:#9BC21C}
.sc-d p{margin:0;font-size:12.5px;color:#48484a;line-height:1.55}
.sc-tip{background:#f4fbe0;border-left:4px solid #C8F33D;border-radius:12px;padding:10px 14px;margin-top:12px;font-size:13px;line-height:1.6}
</style>'''

def dim_card(name, pct, reason):
    t, c, bg = tier(pct)
    v = '—' if pct is None else f'{pct}'
    w = 0 if pct is None else pct
    return (f'<div class="sc-d"><div class="h"><b>{name}</b><span><span class="v">{v}</span>'
            f'<span style="font-size:12px;color:#6e6e73"> 分</span> <span class="t" style="color:{c};background:{bg}">{t}</span></span></div>'
            f'<div class="sc-bar"><div style="width:{w}%"></div></div><p>{reason}</p></div>')

def hero(title, total, g, lines):
    return (f'<div class="sc-hero"><div style="font-size:13px;font-weight:700;color:#C8F33D">{title}</div>'
            f'<div class="num">{total}</div><div class="sub">分（100 分制）</div><div class="gr" style="color:#111">{g}</div>'
            f'<div class="sub">{"<br>".join(lines)}</div></div>')

def pct_of(d):
    if d.get('得分率') is not None: return d['得分率']
    if d.get('满分'): return round(100 * d['得分'] / d['满分'])
    return None

def plain_hp(name, d):
    """把内部说明洗成加盟商白话：去掉阈值数字、参照来源名。"""
    x = d.get('明细') or {}
    if name == '热销覆盖':
        t100 = x.get('top100') or [0, 0]; t500 = x.get('top500') or [0, 0]
        mains = '、'.join(x.get('主力') or [])
        return f'本店主力品类（{mains or "美妆个护"}）里，热销前 100 名本店已有 {t100[0]}/{t100[1]} 款，前 500 名已有 {t500[0]}/{t500[1]} 款。'
    if name == '品类结构契合':
        gap = x.get('最缺') or ''
        cnt = x.get('本店款数') or {}
        n = cnt.get(gap)
        share = (x.get('本店占比') or {}).get(gap)
        extra = f'相对偏少的是<b>{gap}</b>' + (f'（本店 {n} 款' + (f'，占 {share*100:.1f}%' if share is not None else '') + '）' if n is not None else '')
        return f'本店各品类商品数的占比与热销商品比较接近；{extra}。' if gap else (d.get('说明') or '品类结构与热销货盘接近。')
    if name == '价格带契合':
        bands = x.get('分档') or []; own = x.get('本店') or []; hot = x.get('热销') or []
        if len(own) >= 3 and len(hot) >= 3:
            # PRICE_BANDS 通常：<20 / 20-50 / >=50
            return (f'本店 20 元以下的商品占 {own[0]*100:.1f}%，热销商品里约 {hot[0]*100:.1f}%；'
                    f'本店 50 元以上的占 {own[-1]*100:.1f}%，热销商品约 {hot[-1]*100:.1f}%。')
        return re.sub(r'差距\s*\d+', '分布有差异', d.get('说明') or '价格分布与热销货盘有差异。')
    if name == '气候季节契合':
        cl = '、'.join(x.get('气候') or []) or '气候待确认'
        se = '、'.join(x.get('季节') or []) or '当季'
        n = x.get('本店命中'); inst = x.get('本店有货命中'); tot = x.get('本店款数')
        rs = x.get('本店占比'); rh = x.get('热销占比')
        weak = '、'.join(x.get('相对偏少词') or [])
        body = f'本店这类商品 {n} 款' + (f'（占 {rs*100:.1f}%，有货 {inst} 款）' if rs is not None else '')
        hot = f'，热销商品里约占 {rh*100:.1f}%' if rh is not None else ''
        tip = f'——<b>当季相关款偏少</b>（相对少：{weak}）' if weak else ''
        note = x.get('备注') or ''
        return f'{cl}、{se}，顾客多找保湿、修护、护手、润唇、身体乳等。{body}{hot}{tip}' + (f'（{note}）' if note else '') + '。'
    if name == '库存健康':
        z = x.get('库存为0'); low = x.get('极低'); n = x.get('款数')
        return f'美妆个护 {n} 个规格中，库存为 0 的 {z} 个、只剩少量的 {low} 个，容易卖空。'
    if name == '新品覆盖':
        return f'与本店相关的新品 {x.get("相关新品")} 款，本店已有 {x.get("已有")} 款。'
    # fallback：清洗说明里的内部词
    s = d.get('说明') or ''
    s = re.sub(r'相似度\s*[≥>~]?\s*\d+', '名称高度相似', s)
    s = s.replace('得库', '连锁热销').replace('国贸', '参考店')
    return s

def plain_st(name, d):
    i = SIN
    if name == '经营规模与增长':
        o = i.get('daily_orders'); mom = i.get('revenue_mom')
        bits = []
        if o is not None: bits.append(f'近30天日均有效订单约 {o:.1f} 单')
        if mom is not None: bits.append(f'营业额比上期 {"增长" if mom>=0 else "下降"} {abs(mom)*100:.1f}%')
        return '，'.join(bits) + '。' if bits else '经营规模数据已计入；缺项见缺口说明。'
    if name == '流量转化':
        e = i.get('exp_to_order'); pe = i.get('peer_exp_to_order')
        en = i.get('enter_to_order'); pen = i.get('peer_enter_to_order')
        if e is None and en is None: return '流量转化数据本次未采全，暂不计完整分。'
        if pe and pen:
            return (f'近30天曝光→下单 <b>{e*100:.2f}%</b>（同商圈同行 {pe*100:.2f}%）；'
                    f'进店→下单 {en*100:.2f}%（同行 {pen*100:.2f}%）。看到店的人多、下单的少，先改主图、标题和价格。')
        return (f'近30天曝光→下单 <b>{(e or 0)*100:.2f}%</b>；进店→下单 {(en or 0)*100:.2f}%'
                f'（同行对比本次未采到，按绝对值计）。')
    if name == '货盘':
        return f'货盘评分 {hp.get("总分")}（{hp.get("等级")}）：详见下方货盘评分；店型按{SHOP_TYPE}' + (f'（{SHOP_NOTE}）' if SHOP_NOTE else '') + '。'
    if name == '库存与商品质量':
        z = i.get('zero_stock_rate'); b = i.get('barcode_fill_rate')
        lq = i.get('low_quality_rate'); ta = i.get('traffic_affected_rate')
        bits = []
        if z is not None: bits.append(f'在售规格中库存为 0 的占比 <b>{z*100:.1f}%</b>')
        if b is not None: bits.append(f'条码填写率 {b*100:.1f}%')
        if lq is not None: bits.append(f'低质率约 {lq*100:.1f}%' if lq else '低质率本次未采到')
        if ta is not None: bits.append(f'影响流量占比约 {ta*100:.1f}%')
        return '；'.join(bits) + '。' if bits else '库存与商品质量部分数据未采到。'
    if name == '体验分与履约':
        es = i.get('exp_score'); rs = i.get('review_score'); cr = i.get('cancel_rate'); oh = i.get('open_hours')
        bits = []
        if es is not None: bits.append(f'体验分 {es}')
        if rs is not None: bits.append(f'商品评价分 {rs}')
        if cr is not None: bits.append(f'近30天取消率约 {cr*100:.1f}%')
        if oh is not None: bits.append(f'每天营业约 {oh} 小时')
        else: bits.append('营业时长本次未采到（页面未采）')
        return '；'.join(bits) + '。'
    if name == '营销效率':
        sr = i.get('subsidy_rate'); vi = i.get('value_items'); mr = i.get('must_report_rate')
        bits = []
        if sr is not None: bits.append(f'近30天商家补贴占营业额 <b>{sr*100:.1f}%</b>')
        if vi is not None: bits.append(f'超值单品约 {vi} 个')
        if mr is None: bits.append('必报活动报名情况本次未采到，未计入')
        return '；'.join(bits) + '。'
    if name == '推广健康':
        bal = i.get('promo_balance'); sh = i.get('promo_share'); auto = i.get('promo_auto_recharge')
        if bal is None and sh is None:
            return '推广账户流水本次平台未生成下载任务，推广数据未计入完整分。'
        bits = []
        if bal is not None: bits.append(f'推广余额 ¥{bal}')
        if auto: bits.append('已开自动充值')
        if sh is not None: bits.append(f'近30天推广费约占营业额 {sh*100:.1f}%')
        return '；'.join(bits) + '。'
    if name == '合规与资质':
        u = i.get('unsellable'); v = i.get('violations'); q = i.get('qualification')
        bits = []
        if u is not None: bits.append(f'平台判定无法售卖 {u} 款' if u else '无法售卖件数本次未从页面取到（导出审核状态另见缺口）')
        if v is not None: bits.append(f'门店违规 {v} 条' if v is not None else '违规未采')
        if q == 'reminder': bits.append('部分在售品类不在执照经营范围内（只提醒）')
        elif q == 'expired': bits.append('资质过期')
        elif q is None: bits.append('资质页本次未采')
        if i.get('store_closed'): bits.append('<b>门店当前停业中</b>')
        return '；'.join(bits) + '。'
    return '本项已按本店取到的数计分。'

# ---------- 货盘评分 ----------
hd = hp['维度']
HP_NAME = {'热销覆盖': '热销覆盖', '品类结构契合': '品类结构', '价格带契合': '价格带',
           '气候季节契合': '气候季节', '库存健康': '库存健康', '新品覆盖': '新品覆盖'}

def huopan_block(card_cls):
    dims = ''.join(dim_card(HP_NAME.get(k, k), pct_of(d), plain_hp(k, d)) for k, d in hd.items())
    nsku = hp.get('评分款数') or ''
    type_line = f'店型：{SHOP_TYPE}' + (f'（{SHOP_NOTE}）' if SHOP_NOTE else '')
    h = hero('📦 货盘评分', hp['总分'], hp['等级'],
             ['本店美妆个护货盘与热销货盘的契合度', type_line,
              f'评分商品：美妆个护 {nsku} 个规格' if nsku != '' else '评分商品：美妆个护规格',
              '（在售＋库存为 0，不含已下架）', '首次评分，暂无上期对比'])
    weak = sorted(hd, key=lambda k: (pct_of(hd[k]) if pct_of(hd[k]) is not None else 999))[:3]
    tip = ('<div class="sc-tip"><b>怎么提分：</b>最弱的几项是 '
           + '、'.join(f'<b>{HP_NAME.get(k,k)}</b>' for k in weak)
           + '——优先按新品推荐补当季和平价热销款，并给有销断货款补货。<br>'
           + '<span style="color:#6e6e73;font-size:12px">说明：分数只用本店商品表'
           + (f'（{DD} 导出）' if DD else '')
           + '和热销货盘计算，不含销量、采购价，不代表收益承诺；只做分析提醒，不会自动改动店铺。</span></div>')
    return (f'<div class="{card_cls}"><div class="mod-h" style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">'
            f'<h3 style="margin:0">📦 货盘评分</h3><span class="warn">只做分析提醒 · 不改线上</span></div>'
            f'<div class="sc-wrap">{h}<div class="sc-dims">{dims}</div></div>{tip}</div>')

# ---------- 店铺综合评分 ----------
sd = st['维度']

def store_block():
    dims = ''.join(dim_card(k, d.get('得分率'), plain_st(k, d)) for k, d in sd.items())
    weak = sorted([k for k in sd if sd[k].get('得分率') is not None], key=lambda k: sd[k]['得分率'])[:3]
    comp = st.get('数据完整度')
    comp_s = f'{round(comp*100)}%' if comp is not None else '—'
    g = st.get('等级') or '—'
    if comp is not None and comp < 0.7:
        g = '参考分（完整度不足，不出等级）'
    h = hero('🏅 店铺综合评分', st.get('总分') if st.get('总分') is not None else '—', g,
             ['8 个方面汇总：经营、流量、货盘、库存、', '体验与履约、营销、推广、合规',
              f'数据完整度 {comp_s}（缺数项未计入完整分）', '首次评分，暂无上期对比',
              f'数据：{DD} 导出表（近30天≈{os.environ.get("DIAG_DATA_RANGE") or "10-06~11-03"}）' if DD else '数据：本轮导出表'])
    tip = ('<div class="sc-tip"><b>本期最需要提升的 3 项：</b>'
           + ('、'.join(f'<b>{k}</b>（{sd[k]["得分率"]} 分）' for k in weak) if weak else '（缺数据较多）')
           + '。<br>具体做法见下方「店铺诊断与改善建议」。缺成本价的活动价一律标「待核成本」，需小新补采购价后才能执行。<br>'
           + '<span style="color:#6e6e73;font-size:12px">说明：评分只做分析提醒，不会自动改动店铺；任何线上修改仍须店长与总部微信确认后执行。</span></div>')
    return (f'<div class="card s12"><div class="mod-h"><h3>🏅 店铺综合评分</h3><span class="warn">只做分析提醒 · 不改线上</span></div>'
            f'<div class="sc-wrap">{h}<div class="sc-dims">{dims}</div></div>{tip}</div>')

os.makedirs(W, exist_ok=True)

# 找源 HTML
def find_one(dirpath, *substrs):
    for root, _, files in os.walk(dirpath):
        for f in files:
            if f.endswith('.html') and all(s in f for s in substrs):
                return os.path.join(root, f)
    return None

dash = find_one(SRC, '运营看板') or find_one(SRC, '看板')
npage = find_one(SRC, '新品推荐') or find_one(SRC, '小新选品')
assert dash, f'未找到运营看板 html in {SRC}'
assert npage, f'未找到新品推荐 html in {SRC}'

s = open(dash, encoding='utf-8').read()
s = s.replace('</head>', CSS + '</head>', 1)
anchor = '</header><div class="grid">'
if anchor not in s:
    # 兜底：插到第一个 grid
    s = re.sub(r'(<div class="grid">)', r'\1' + store_block() + huopan_block('card s12'), s, count=1)
else:
    s = s.replace(anchor, anchor + store_block() + huopan_block('card s12'), 1)
# 加盟商防蒸馏：相似度数值改写
s = re.sub(r'相似度\s*≥\s*85\s*(\d+)', r'名称高度相似 \1', s)
s = re.sub(r'相似度\s*70\s*[–\-—]\s*85\s*(\d+)', r'名称较相似 \1', s)
out_dash = os.path.join(W, os.path.basename(dash).replace('.html', '_评分版_WA07.html'))
if '加盟商' in dash or 'franchisee' in dash.replace('\\','/'):
    out_dash = os.path.join(W, '运营看板_加盟商版_评分_WA07.html')
open(out_dash, 'w', encoding='utf-8').write(s)

n = open(npage, encoding='utf-8').read()
n = n.replace('</head>', CSS + '<style>.np-card{background:rgba(255,255,255,.7);border:1px solid #e5e5ea;border-radius:22px;padding:18px;margin:14px 0}.warn{font-size:12px}</style></head>', 1)
n = re.sub(r'相似度\s*≥\s*85', '名称高度相似', n)
n = re.sub(r'相似度\s*70\s*[–\-—]\s*85', '名称较相似', n)
a2 = '<p><b>怎么挑的：</b>'
if a2 in n:
    n = n.replace(a2, huopan_block('np-card') + a2, 1)
else:
    n = re.sub(r'(<body[^>]*>)', r'\1' + huopan_block('np-card'), n, count=1, flags=re.I)
out_np = os.path.join(W, '新品推荐_货盘评分_WA07.html')
open(out_np, 'w', encoding='utf-8').write(n)
print(json.dumps({'ok': True, 'dash': out_dash, 'newprod': out_np, 'store_score': st.get('总分'), 'store_grade': st.get('等级'),
                  'huopan_score': hp.get('总分'), 'huopan_grade': hp.get('等级')}, ensure_ascii=False))
