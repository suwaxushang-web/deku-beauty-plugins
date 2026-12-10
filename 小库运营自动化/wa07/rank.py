#!/usr/bin/env python3
"""按《美妆即时零售选品原则（公开版）》对得库热销货盘与新品清单做筛选、去重和排序。
用法: python3 rank.py profile.json [本店商品列表.csv] > result.json
同一 profile + 同一份数据 → 结果完全相同（无随机，平局按推荐序号/清单顺序）。数据换了，结果随之变化。
"""
import hashlib, datetime as _dt
import csv, json, re, sys, os
# WA07 副本：优先用同目录 data/（插件原包 newproduct-catalog/data 的只读拷贝，2026-11-05）；其余代码与插件原版逐字相同
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
if not os.path.isdir(D): D = os.path.join(os.path.dirname(__file__), '..', '..', 'newproduct-catalog', 'data')

# 一、门店定位 → 主力/辅助品类（来自原则第一节"品类侧重"）
# 美妆个护白名单（只在这些品类里做每日推荐、货盘诊断、采购清单；其他品类数据保留，仅作「其他品类参考」）
BEAUTY = ['美容护肤', '彩妆香水', '个人洗护', '个护电器']          # 热销货盘：个护电器＝家用电器/个护电器
NEW_BEAUTY = ['彩妆护肤', '个人护理']                            # 新品：个人护理＝个护家清中的个护商品（去掉纸品、消毒湿巾、婴儿湿巾、皮带等）
NEW_NON_PERSONAL_KW = ['抽纸', '纸巾', '手帕纸', '面巾纸', '餐巾', '消毒湿巾', '婴幼儿', '婴儿', '皮带']
OTHER_REF_N = 5                                                 # 其他品类参考每日款数：展示默认值，可调整（不占每日上限）
TYPE = {
 '综合美妆店': {'主力': ['美容护肤','彩妆香水','个人洗护'], '辅助': ['个护电器'], '新品主力': ['彩妆护肤','个人护理'], '新品辅助': []},
 '平价快消型': {'主力': ['个人洗护','美容护肤','彩妆香水'], '辅助': ['个护电器'], '新品主力': ['个人护理','彩妆护肤'], '新品辅助': [], 'kw': ['小样','旅行','国货']},
 '品质/品牌型': {'主力': ['美容护肤','彩妆香水'], '辅助': ['个人洗护','个护电器'], '新品主力': ['彩妆护肤'], '新品辅助': ['个人护理'],
            'kw': ['正装','礼盒','套装','香水','香氛'], 'brand': True},
 '应急便利型': {'主力': ['个人洗护','美容护肤'], '辅助': ['彩妆香水','个护电器'], '新品主力': ['个人护理'], '新品辅助': ['彩妆护肤'],
            'kw': ['卸妆','洁面','旅行','一次性','卫生','牙刷']},
 '复合/叠加型': {'主力': ['美容护肤','彩妆香水'], '辅助': ['个人洗护','个护电器'], '新品主力': ['彩妆护肤'], '新品辅助': ['个人护理']},
}
# 二、气候与季节（原则第二节"典型需求方向"原词）
CLIMATE = {
 '干燥寒冷': ['保湿','面霜','身体乳','护手','润唇','修护','袜','暖贴'],
 '湿热多雨': ['控油','清爽','防晒','止汗','爽身','定妆','驱蚊','防潮','除湿'],
 '高原强紫外线': ['防晒','晒后','保湿','润唇'],
 '昼夜温差大多风': ['修护','保湿','锁水','润唇','护手'],
 '旅游城市': ['旅行','小样','防晒','卸妆','一次性','伴手礼'],
}
SEASON = {'入秋入冬': ['保湿','护手','润唇','身体','保暖','袜'], '春夏': ['防晒','清洁','控油','清爽','止汗','驱蚊'],
          '节日大促': ['礼盒','套装','香水','香氛','礼']}
# 三、商圈（原则第三节"选品侧重"原词）
DISTRICT = {
 '商场购物中心': ['正装','彩妆','礼盒','香水','香氛'],
 '写字楼办公区': ['补妆','卸妆','洁面','护手','唇','办公','应急'],
 '校园周边': ['平价','国货','小样','饰品','盲盒','潮玩','宿舍','发圈'],
 '居民社区': ['洗发','沐浴','洗护','洗衣','清洁','母婴','儿童','婴','基础','家庭'],
 '交通枢纽酒店景区': ['旅行','一次性','应急','防晒','充电'],
 '夜间活跃区域': ['卸妆','应急','内裤','贴身'],
}
SPECIAL_KW = ['美白','祛斑','淡斑','焕白','防晒','染发','烫发','防脱']
SPECIAL_TAG = '特殊化妆品·上架前核对注册证'
def tier(n): return 0 if n <= 100 else (1 if n <= 500 else 2)   # 前100 / 前500 / 其余
LIC_HOT = {'服饰鞋包','家用电器','个护电器','手机通讯','电脑数码'}; LIC_NEW = {'服饰穿搭','3C数码'}

def top(c):
    if c.startswith('家用电器/个护电器'): return '个护电器'
    return '学习/办公用品' if c.startswith('学习/办公用品') else c.split('/')[0]
def new_board(r):
    if r['品类'] == '个护家清':
        return '个护家清（非个护）' if any(k in r['商品名'] for k in NEW_NON_PERSONAL_KW) else '个人护理'
    return r['品类']
def is_beauty_cat(c): return c in BEAUTY or c in NEW_BEAUTY
def norm(s): return re.sub(r'[\s\W_]+', '', re.sub(r'【.*?】|\(.*?\)|（.*?）|\[.*?\]', '', s or '')).lower()
def core(r):  # 品牌+核心品名（去规格数字）→ 同款不同规格只留一个代表
    n = re.sub(r'\d+(\.\d+)?\s*(ml|g|克|片|只|支|包|袋|条|个|盒|瓶|抽|对|cm|mm|m|l|kg)', '', norm(r['商品名']))
    return (r.get('品牌') or '') + n[:12]

# —— 展示默认值（可按本店调整，非平台规则）——
SCALE = [('小', 30000), ('中', 100000), ('大', None)]          # 月销售额 <3万 / 3万–10万 / >10万（元）
DAILY = [('小', 30), ('中', 100), ('大', None)]                 # 日均单量 <30 / 30–100 / >100
FIRST_QTY = {'小': 1, '中': 2, '大': 3}                          # 采购清单每款建议首批件数（按规模档）
LOW_STOCK = 2                                                    # 库存 ≤ 此值视为"极低"（商家可自定安全库存）
DEFAULT_PROFILE = {'店型': '综合美妆店', '季节': ['入秋入冬']}

def _tier(v, table):
    for k, lim in table:
        if lim is None or v < lim: return k

def scale(m, daily=None):
    """规模档：月销售额与日均单量各定一档，取较大者；都没填按中档。"""
    ks = [_tier(m, SCALE)] if m is not None else []
    if daily is not None: ks.append(_tier(daily, DAILY))
    if not ks: return '中'
    return max(ks, key=['小', '中', '大'].index)

def structure(t, own):
    """品类结构定性诊断：只做顺序比较（主力应深、辅助求精），不用百分比阈值。"""
    cnt = {}
    for r in own: cnt[top(r.get('品类', '') or '其他')] = cnt.get(top(r.get('品类', '') or '其他'), 0) + 1
    main, side = t['主力'], t['辅助']
    side_max = max([cnt.get(c, 0) for c in side] or [0]); main_min = min(cnt.get(c, 0) for c in main)
    out = []
    for c in main:
        n = cnt.get(c, 0)
        j = '偏少' if n == 0 or n < side_max else '合适'
        out.append({'品类': c, '角色': '主力', '本店款数': n, '判断': j})
    for c in side:
        n = cnt.get(c, 0)
        j = '偏少' if n == 0 else ('偏多' if n > main_min else '合适')
        out.append({'品类': c, '角色': '辅助', '本店款数': n, '判断': j})
    for c, n in sorted(cnt.items(), key=lambda x: -x[1]):
        if c not in main + side:
            out.append({'品类': c, '角色': '定位外', '本店款数': n, '判断': '偏多' if n > main_min else '合适'})
    return out

def restock(own):
    if not own or '库存' not in own[0]: return None
    res = []
    for r in own:
        if is_off(r): continue
        try: q = float(r['库存'])
        except: continue
        if q <= LOW_STOCK: res.append({'商品名': r['商品名'], '条码': r.get('条码', ''), '库存': int(q), '状态': '缺货' if q == 0 else '库存极低'})
    return res

def budget_list(batch, budget, sc='中'):
    """采购清单＝今日这一批（同一份，不另加商品），按批内顺序累计到预算为止；成本以建议售价粗估。"""
    qty = FIRST_QTY[sc]; picked, total, skipped = [], 0.0, 0
    for d in batch:
        try: price = float(d['参考价'])
        except: skipped += 1; continue
        sub = round(price * qty, 2)
        if total + sub <= budget:
            picked.append({**d, '首批件数': qty, '小计': sub}); total = round(total + sub, 2)
        else: skipped += 1
    return {'预算': budget, '首批件数': qty, '规模档': sc, '清单': picked, '合计': total, '超预算未列入': skipped}

NEW2HOT = {'彩妆护肤': ['美容护肤', '彩妆香水'], '个人护理': ['个人洗护', '个护电器']}
ROTATE_DAYS = 7                                # 日期轮换周期（天）：展示默认值，可调整
DAILY_CAP = {'小': 15, '中': 20, '大': 30}    # 每日推荐款数上限（新品/热销明细与采购清单共用一份）：展示默认值，可调整

def cover_level(x):
    """热销覆盖（展示默认值，可调整）：前100名已有过半→高；前500名已有至少五分之一→中；否则低。"""
    if x['前100总数'] and x['前100已有'] * 2 > x['前100总数']: return '高'
    if x['前500总数'] and x['前500已有'] * 5 >= x['前500总数']: return '中'
    return '低'

PRICE_BANDS = [(0, 20), (20, 50), (50, 100), (100, 300), (300, None)]   # 价格带展示分档（元），仅用于展示分布

def is_off(r): return (r.get('状态') or '').strip() in ('下架', '已下架')
def is_zero(r): return (r.get('状态') or '').strip() == '库存为0' or str(r.get('库存', '')).strip() in ('0', '0.0')

def diagnose(t, own, struct):
    """货盘诊断：组成、价格带、状态、品牌集中度、热销覆盖。只统计本店上传的数据，不编造销量。"""
    hot = load(os.path.join(D, 'hot_catalog.csv'))
    rank_by_bc = {}
    for r in hot:
        for b in r['条码'].split(','):
            if b.strip(): rank_by_bc[b.strip()] = (int(r['推荐序号']), r)
    n = len(own)
    cats = {}
    for r in own: cats[top(r.get('品类') or '其他')] = cats.get(top(r.get('品类') or '其他'), 0) + 1
    comp = [{'品类': c, '款数': k, '占比': round(k * 100 / n, 1)} for c, k in sorted(cats.items(), key=lambda x: -x[1])]
    bands = []
    for lo, hi in PRICE_BANDS:
        k = 0
        for r in own:
            try: p = float(r.get('售价') or r.get('建议售价') or '')
            except: continue
            if p >= lo and (hi is None or p < hi): k += 1
        bands.append({'价格带': f'{lo}–{hi} 元' if hi else f'{lo} 元以上', '款数': k})
    has_stock = bool(own) and '库存' in own[0]
    off = [r for r in own if is_off(r)]
    zero = [r for r in own if not is_off(r) and is_zero(r)]
    status = {'在售（售卖中且库存>0）': n - len(off) - len(zero), '库存为0（售卖中）': len(zero), '已下架': len(off)}
    brands = {}
    for r in own:
        b = (r.get('品牌') or '').strip()
        if b: brands[b] = brands.get(b, 0) + 1
    nb = sum(brands.values()); top3 = sorted(brands.items(), key=lambda x: -x[1])[:3]
    t3 = sum(k for _, k in top3)
    brand = {'有品牌款数': nb, '品牌数': len(brands), '前3品牌': top3,
             '前3品牌占比': round(t3 * 100 / nb, 1) if nb else None,
             '判断': ('集中' if nb and t3 * 2 > nb else '分散') if nb else '品牌信息不足'}
    cover = {}
    for r in own:
        if is_off(r): continue
        for b in re.split(r'[,，;；\s]+', r.get('条码', '')):
            if b in rank_by_bc:
                rk, hr = rank_by_bc[b]; c = top(hr['品类'])
                x = cover.setdefault(c, {'前100': [], '前500': []})
                if rk <= 100: x['前100'].append((rk, hr['商品名']))
                if rk <= 500: x['前500'].append((rk, hr['商品名']))
                break
    cov = []
    for c in t['主力'] + t['辅助']:
        tot100 = sum(1 for r in hot if top(r['品类']) == c and int(r['推荐序号']) <= 100)
        tot500 = sum(1 for r in hot if top(r['品类']) == c and int(r['推荐序号']) <= 500)
        x = cover.get(c, {'前100': [], '前500': []})
        cov.append({'品类': c, '前100已有': len(x['前100']), '前100总数': tot100, '前500已有': len(x['前500']),
                    '前500总数': tot500, '已有款': sorted(x['前500'])[:5]})
    # 建议重新上架：已下架、且在热销货盘前500内
    vio_off = [r for r in off if r.get('违规提示')]
    relist = [r for r in off if not r.get('违规提示') and any(b in rank_by_bc and rank_by_bc[b][0] <= 500 for b in re.split(r'[,，;；\s]+', r.get('条码', '')))]
    sj = {x['品类']: x['判断'] for x in (struct or [])}
    for x in cov: x['款数结构'] = sj.get(x['品类'], '—'); x['热销覆盖'] = cover_level(x)
    # 最值得补的品类：两个维度分开写原因；款数偏多或（合适且覆盖高）的不列
    def why(x):
        a, b = x['款数结构'], x['热销覆盖']
        if a == '偏少': return f'款数偏少，热销款覆盖{b}'
        if b != '高': return f'款数{a}，但热销款覆盖{b}'
        return ''
    cand = [x for x in cov if x['款数结构'] != '偏多' and why(x)]
    cand.sort(key=lambda x: (x['款数结构'] != '偏少', '低中高'.index(x['热销覆盖']), x['前500已有'] - x['前500总数']))
    lack3 = [(x['品类'], why(x)) for x in cand[:3]]
    return {'款数': n, '组成': comp, '价格带': bands, '状态': status, '品牌': brand, '热销覆盖': cov,
            '最值得补的品类': lack3, '需补货数': len(zero), '建议重新上架': [r['商品名'] for r in relist], '违规下架': [(r['商品名'], r['违规提示']) for r in vio_off]}

def catalog_index():
    idx = {}
    for r in load(os.path.join(D, 'hot_catalog.csv')):
        for b in r['条码'].split(','):
            if b.strip(): idx[b.strip()] = (top(r['品类']), r['品牌'])
    return idx

def load(f):
    for enc in ('utf-8-sig', 'gbk'):          # 后台导出多为 GBK
        try: return list(csv.DictReader(open(f, encoding=enc)))
        except UnicodeDecodeError: continue
    raise ValueError('无法识别文件编码：' + f)

def run(profile, own=None, date=None):
    profile = dict(profile or {})
    is_default = not profile.get('店型')
    if is_default:
        for k, v in DEFAULT_PROFILE.items(): profile.setdefault(k, v)
    t = TYPE[profile['店型']]
    sc = scale(profile.get('月销售额'), profile.get('日均单量'))
    kws = []
    for k in profile.get('气候', []): kws += CLIMATE[k]
    for k in profile.get('季节', []): kws += SEASON[k]
    dk = []
    for k in profile.get('商圈', []): dk += DISTRICT[k]
    dk += t.get('kw', []) + profile.get('客群关键词', [])
    lo, hi = profile.get('价格带') or [None, None]
    ownbc, ownname = set(), set()
    offbc = set()
    for r in own or []:
        bs = [b for b in re.split(r'[,，;；\s]+', r.get('条码', '')) if b]
        if is_off(r): offbc.update(bs); continue          # 已下架的同款不算"在售"
        ownbc.update(bs)
        ownname.add(norm(r.get('商品名', '')))
    def score(r, cat, main, side, price):
        txt = r['商品名'] + ' ' + r['品类'] + ' ' + r.get('推荐理由', '')
        fit = 2 if cat in main else (1 if cat in side else 0)
        hits = sorted({k for k in kws if k in txt}); dh = sorted({k for k in dk if k in txt})
        inband = 1 if (lo is None or price >= lo) and (hi is None or price <= hi) else 0
        br = 1 if (t.get('brand') and r.get('品牌')) else 0
        tags = []
        if fit == 2: tags.append('补充主力品类空白')
        elif fit == 1: tags.append('差异化品类')
        if hits or '应季' in r.get('推荐理由', ''): tags.append('应季')
        if dh: tags.append('契合商圈客群')
        if inband and (lo is not None or hi is not None): tags.append('符合本店价格带')
        return (fit, len(hits) + len(dh), inband, br), tags, hits + dh
    out = {'定位': profile, '按默认定位推荐': is_default, '规模档': sc, '热销货盘': {}, '新品推荐': {}, '疑似已有': []}
    pools = {}
    for src, rows, mk, sk, lic, pk in [
        ('热销货盘', load(os.path.join(D, 'hot_catalog.csv')), '主力', '辅助', LIC_HOT, '建议售价(元)'),
        ('新品推荐', load(os.path.join(D, 'new_products.csv')), '新品主力', '新品辅助', LIC_NEW, '建议售价')]:
        cand, seen = [], {}
        for i, r in enumerate(rows):
            cat = top(r['品类']) if src == '热销货盘' else new_board(r)
            if cat not in t[mk] + t[sk]: continue          # 只推定位相关品类
            bcs = {b.strip() for b in r['条码'].split(',') if b.strip()}
            if bcs & ownbc: continue                        # 去重①条码
            n = norm(r['商品名'])
            if n in ownname: continue
            offsame = bool(bcs & offbc)                       # 去重②品名一致
            if own and any(len(n) >= 8 and (n[:8] in o) for o in ownname):
                out['疑似已有'].append(r['商品名']); continue  # ③相似 → 疑似已有，不推荐也不剔除
            try: price = float(r[pk])
            except: price = 0
            s, tags, hit = score(r, cat, t[mk], t[sk], price)
            if offsame: tags.append('后台有已下架同款')
            if s[0] == 0: continue
            order = int(r['推荐序号']) if src == '热销货盘' else i + 1
            c = core(r)
            if c in seen: seen[c]['另有其他规格'] = True; continue   # 同款多规格只留代表
            d = {'板块': cat, '序号': order, '商品名': r['商品名'], '规格': r.get('规格', ''), '品牌': r['品牌'],
                 '条码': r['条码'], '参考价': r[pk], '推荐理由': r['推荐理由'], '匹配': '；'.join(tags),
                 '命中': hit, '执照提醒': cat in lic,
                 '特殊化妆品': any(k in r['商品名'] for k in SPECIAL_KW) and cat in ('美容护肤','彩妆香水','个人洗护','彩妆护肤','个护家清'),
                 # 排序：①价格带匹配 ②排名档（命中气候/季节/商圈关键词可前提一档，最多一档）③品牌型店有品牌优先 ④目录排名
                 '_k': (-s[2], max(tier(order) - (1 if s[1] else 0), 0), -s[3], order)}
            seen[c] = d; cand.append(d)
        cand.sort(key=lambda d: d['_k'])
        for d in cand: d.pop('_k'); d['来源'] = src
        pools[src] = cand
    own_all = own
    own = [r for r in own_all if top(r.get('品类') or '') in BEAUTY] if own_all else own_all   # 诊断/补货只看美妆个护
    out['非美妆商品数'] = len(own_all) - len(own) if own_all else 0
    out['非美妆缺货数'] = sum(1 for r in own_all if top(r.get('品类') or '') not in BEAUTY and not is_off(r) and is_zero(r)) if own_all else 0
    out['品类结构'] = structure(t, [r for r in own if not is_off(r)]) if own else None
    out['货盘诊断'] = diagnose(t, own, out['品类结构']) if own else None
    out['需补货'] = restock(own) if own else None
    # ---- 每日一批：确定性日期轮换（无服务器状态、不在本地保存任何记录）----
    cap = DAILY_CAP[sc]
    worth = [c for c, _ in (out['货盘诊断'] or {}).get('最值得补的品类', [])]
    def interleave(lists):
        seq, qs = [], [list(x) for x in lists if x]
        while any(qs):
            for q in qs:
                if q: seq.append(q.pop(0))
        return seq
    def by_cat(src, cats):
        return [[d for d in pools[src] if d['板块'] == c] for c in cats]
    hot_cats = t['主力'] + t['辅助']; new_cats = t['新品主力'] + t['新品辅助']
    g1 = interleave(by_cat('热销货盘', [c for c in hot_cats if c in worth]) +
                    by_cat('新品推荐', [c for c in new_cats if set(NEW2HOT.get(c, [])) & set(worth)]))
    used = {id(d) for d in g1}
    g2 = [d for d in interleave(by_cat('新品推荐', new_cats) + by_cat('热销货盘', hot_cats)) if id(d) not in used]
    for d in g1: d['组'] = 1
    for d in g2: d['组'] = 2
    zero = [r for r in (own or []) if not is_off(r) and is_zero(r)]
    rs = []
    idx = {}
    for r in load(os.path.join(D, 'hot_catalog.csv')):
        for b in r['条码'].split(','):
            if b.strip(): idx.setdefault(b.strip(), r)
    for r in zero:
        h = next((idx[b] for b in re.split(r'[,，;；\s]+', r.get('条码', '')) if b in idx), None)
        rs.append({'来源': '本店补货', '板块': top(h['品类']) if h else (r.get('品类') or '未归类'), '序号': int(h['推荐序号']) if h else '—',
                   '商品名': r['商品名'], '规格': r.get('规格', ''), '品牌': r.get('品牌', ''), '条码': r.get('条码', ''),
                   '参考价': (h['建议售价(元)'] if h else r.get('售价', '')), '推荐理由': '本店在售但库存为 0', '匹配': '本店需补货',
                   '补货': True, '组': 0, '执照提醒': False, '特殊化妆品': False})
    day = date or _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=8))).date()
    if isinstance(day, str): day = _dt.date.fromisoformat(day)
    seed = int(hashlib.sha256(json.dumps(profile, ensure_ascii=False, sort_keys=True).encode()).hexdigest(), 16)
    k = (seed + day.toordinal()) % ROTATE_DAYS          # 今天是轮换周期里的第 k 段（同店同日固定）
    def take(pool, n):                                   # 第 k 段：排好序的候选里往后取，只在靠前的部分轮换
        if not pool or n <= 0: return []
        C = max(1, min(ROTATE_DAYS, len(pool) // n))
        st = (k % C) * n
        return [pool[(st + i) % len(pool)] for i in range(min(n, len(pool)))]
    rcap = min(len(rs), cap // 2)                        # 补货每天最多占上限的一半（展示默认值），按日期轮换
    today_r = take(rs, rcap) if len(rs) > rcap else rs
    left = cap - len(today_r)
    n1 = min(len(g1), (left + 1) // 2) if g2 else min(len(g1), left)
    p1 = take(g1, n1); p2 = take(g2, left - len(p1))
    batch = today_r + p1 + p2
    seq = g1 + g2; L = len(seq)
    out['日期'] = day.isoformat(); out['每日上限'] = cap; out['今日推荐'] = batch
    out['候选总数'] = L + len(rs); out['轮换段'] = (k + 1, ROTATE_DAYS); out['明日待推荐'] = min(cap, L + len(rs))
    out['热销货盘'] = {}; out['新品推荐'] = {}
    for d in batch:
        if d['来源'] == '本店补货': continue
        out[d['来源']].setdefault(d['板块'], []).append(d)
    for src, o in (('热销货盘', hot_cats), ('新品推荐', new_cats)):
        out[src] = {k: out[src][k] for k in o if k in out[src]}
    out['今日补货'] = today_r
    # 其他品类参考：非美妆个护的热销款，不占每日上限，同样按日期轮换；仅供参考
    oth, seen2 = [], set()
    for r in load(os.path.join(D, 'hot_catalog.csv')):
        c = top(r['品类'])
        if c in BEAUTY: continue
        if {b.strip() for b in r['条码'].split(',') if b.strip()} & ownbc: continue
        if core(r) in seen2: continue
        seen2.add(core(r))
        oth.append({'来源': '其他品类参考', '板块': c, '序号': int(r['推荐序号']), '商品名': r['商品名'], '规格': r['规格'], '品牌': r['品牌'],
                    '条码': r['条码'], '参考价': r['建议售价(元)'], '推荐理由': r['推荐理由'], '匹配': '仅供参考', '执照提醒': c in LIC_HOT, '特殊化妆品': False})
    oth.sort(key=lambda d: d['序号'])
    out['其他品类参考'] = take(oth, OTHER_REF_N)
    out['采购清单'] = budget_list(batch, float(profile['预算']), sc) if profile.get('预算') else None
    return out

if __name__ == '__main__':
    p = json.load(open(sys.argv[1], encoding='utf-8'))
    own = None
    if len(sys.argv) > 2:
        sys.path.insert(0, os.path.dirname(__file__)); import intake_parse
        own, meta = intake_parse.parse(sys.argv[2], catalog_index())
        print(json.dumps(meta, ensure_ascii=False), file=sys.stderr)
    date = sys.argv[3] if len(sys.argv) > 3 else None   # YYYY-MM-DD，默认今天（Asia/Shanghai）
    json.dump(run(p, own, date), sys.stdout, ensure_ascii=False, indent=1)
