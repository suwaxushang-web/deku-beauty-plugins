"""货盘评分（满分 100，确定性、可解释）。只在美妆个护白名单内评分。
衡量"本店当前货盘（在售＋库存为 0，不含已下架）与得库公开热销货盘的契合度"；不使用销量、采购价，不承诺收益。
所有阈值、权重均为展示默认值，可调整。
v1.0.2：热销货盘不再有排名，覆盖改为「重点款（超值区/季节标签）」与「全部目录款」两层；目录行数不固定。
目录公开参考价不足时，价格带维度在未填价格带的情况下记为「不适用」，总分按其余维度满分折算为百分制。"""
import difflib, os
import rank

W = {'热销覆盖': 40, '品类结构契合': 25, '价格带契合': 15, '库存健康': 10, '新品覆盖': 10}   # 权重：展示默认值，可调整
FULL_KEY = 0.5         # 主力品类重点款（超值区/季节标签）覆盖达到一半即满分（展示默认值）
FULL_ALL = 0.2         # 主力品类全部目录款覆盖达到五分之一即满分（展示默认值）
SHARE_KEY = 0.6        # 热销覆盖内：重点款占 60%，全部目录款占 40%（展示默认值）
MIN_PRICED = 10        # 未填价格带时，主力品类至少有这么多公开参考价才评价格带，否则记「不适用」（展示默认值）
SIDE_WEIGHT = 0.5      # 品类结构目标：辅助品类份额按一半计（展示默认值）
FULL_NEW = 0.1         # 新品覆盖达到相关新品的十分之一即满分（展示默认值）
LOW_PENALTY = 0.5      # 库存极低按缺货的一半扣分（展示默认值）
NAME_SIM = 0.6         # 无条码时：同品牌且品名相似度达到此值视为同款（展示默认值）
GRADES = [(90, 'S'), (80, 'A'), (70, 'B'), (60, 'C'), (0, 'D')]

def _bcs(s): return {b for b in rank.re.split(r'[,，;；\s]+', s or '') if b}

class Matcher:
    """条码优先；无条码时用品牌＋品名相似度。"""
    def __init__(self, own):
        self.bc = set(); self.by_brand = {}
        for r in own:
            self.bc |= _bcs(r.get('条码'))
            if not _bcs(r.get('条码')) and r.get('品牌'):
                self.by_brand.setdefault(r['品牌'].strip(), []).append(rank.norm(r.get('商品名')))
    def has(self, row):
        if _bcs(row.get('条码')) & self.bc: return True
        names = self.by_brand.get((row.get('品牌') or '').strip())
        if names:
            n = rank.norm(row['商品名'])
            return any(difflib.SequenceMatcher(None, n, o).ratio() >= NAME_SIM for o in names)
        return False

def grade(s):
    return next(g for lim, g in GRADES if s >= lim)

def score(profile, own_all, hot=None, new=None):
    if not own_all: return None
    profile = dict(profile or {})
    if not profile.get('店型'):
        for k, v in rank.DEFAULT_PROFILE.items(): profile.setdefault(k, v)
    t = rank.TYPE[profile['店型']]
    hot = hot or rank.load_hot()
    new = new or rank.load(os.path.join(rank.D, 'new_products.csv'))
    own = [r for r in own_all if rank.top(r.get('品类') or '') in rank.BEAUTY and not rank.is_off(r)]   # 在售＋库存为 0
    m = Matcher(own); res = {}
    # 1 热销覆盖
    main = [r for r in hot if r['品类'] in t['主力']]
    h1 = [r for r in main if r['_tier'] == 0]; h5 = main
    c1 = sum(m.has(r) for r in h1); c5 = sum(m.has(r) for r in h5)
    r5 = c5 / len(h5) if h5 else 0
    if h1:
        r1 = c1 / len(h1)
        s1 = W['热销覆盖'] * (SHARE_KEY * min(1, r1 / FULL_KEY) + (1 - SHARE_KEY) * min(1, r5 / FULL_ALL))
    else:                                    # 目录里没有重点款时只看全部目录款
        s1 = W['热销覆盖'] * min(1, r5 / FULL_ALL)
    res['热销覆盖'] = (s1, f'主力品类（{"、".join(t["主力"])}）重点款已有 {c1}/{len(h1)}，全部目录款已有 {c5}/{len(h5)}')
    # 2 品类结构契合：目标＝热销货盘目录在本店定位品类中的份额（辅助按一半计）
    cats = t['主力'] + t['辅助']
    tgt = {c: sum(1 for r in hot if r['品类'] == c) * (1 if c in t['主力'] else SIDE_WEIGHT) for c in cats}
    ts = sum(tgt.values()) or 1; tgt = {c: v / ts for c, v in tgt.items()}
    cnt = {c: sum(1 for r in own if rank.top(r.get('品类') or '') == c) for c in cats}
    n = sum(cnt.values()) or 1; cur = {c: cnt[c] / n for c in cats}
    l1 = sum(abs(cur[c] - tgt[c]) for c in cats)
    s2 = W['品类结构契合'] * max(0, 1 - l1 / 2)
    gap = max(cats, key=lambda c: tgt[c] - cur[c])
    res['品类结构契合'] = (s2, f'各品类款数占比与热销货盘的差距为 {round(l1 * 50)}（0 为完全一致、100 为完全不同）；与热销货盘差距最大的品类：{gap}')
    # 3 价格带契合
    prices = []
    for r in own:
        try: prices.append(float(r.get('售价') or ''))
        except: pass
    lo, hi = profile.get('价格带') or [None, None]
    if (lo is not None or hi is not None) and prices:
        inb = sum(1 for p in prices if (lo is None or p >= lo) and (hi is None or p <= hi)) / len(prices)
        s3 = W['价格带契合'] * inb
        res['价格带契合'] = (s3, f'{round(inb * 100)}% 的商品在本店定位价格带（{lo or 0}–{hi or "不限"} 元）内')
    else:
        def dist(ps):
            d = [sum(1 for p in ps if p >= a and (b is None or p < b)) for a, b in rank.PRICE_BANDS]; k = sum(d) or 1
            return [x / k for x in d]
        hp = []
        for r in main:
            try: hp.append(float(r['建议售价(元)']))
            except: pass
        if len(hp) < MIN_PRICED:
            s3 = None
            res['价格带契合'] = (None, '未填价格带，且得库公开货盘公开参考价不足，本项不适用（不估算价格）；填写本店价格带后可评')
        else:
            dl = sum(abs(a - b) for a, b in zip(dist(prices), dist(hp))) if prices else 2
            s3 = W['价格带契合'] * max(0, 1 - dl / 2)
            res['价格带契合'] = (s3, f'未填价格带，按热销货盘主力品类的公开参考价分布对比，差距 {round(dl * 50)}（0 为一致）')
    # 4 库存健康
    z = sum(1 for r in own if rank.is_zero(r))
    low = 0
    for r in own:
        try:
            q = float(r.get('库存', ''))
            if 0 < q <= rank.LOW_STOCK: low += 1
        except: pass
    k = len(own) or 1
    s4 = W['库存健康'] * max(0, 1 - z / k - LOW_PENALTY * low / k)
    res['库存健康'] = (s4, f'库存为 0 的 {z} 款、库存极低的 {low} 款，共 {len(own)} 款')
    # 5 新品覆盖
    nb = t['新品主力'] + t['新品辅助']
    nr = [r for r in new if rank.new_board(r) in nb]
    cn = sum(m.has(r) for r in nr); rn = cn / len(nr) if nr else 0
    s5 = W['新品覆盖'] * min(1, rn / FULL_NEW)
    res['新品覆盖'] = (s5, f'相关新品 {len(nr)} 款中已有 {cn} 款')
    dims = {k: {'得分': (round(v[0], 1) if v[0] is not None else None), '满分': W[k], '说明': v[1]} for k, v in res.items()}
    used = {k: d for k, d in dims.items() if d['得分'] is not None}
    full = sum(d['满分'] for d in used.values()) or 1
    raw = sum(d['得分'] for d in used.values())
    total = round(raw * 100 / full, 1)       # 有不适用维度时按其余维度满分折算为百分制
    low_dim = min(used, key=lambda k: used[k]['得分'] / used[k]['满分'])
    return {'总分': total, '等级': grade(total), '维度': dims, '最弱维度': low_dim, '评分款数': len(own),
            '不适用维度': [k for k, d in dims.items() if d['得分'] is None], '折算': full != 100}

def uplift(profile, own_all, batch):
    """按今日推荐补齐后的预计提分：把今日一批（新品/热销）加入在售、补货商品库存补足，再算一次。"""
    if not own_all: return None
    base = score(profile, own_all)['总分']
    restock_bc = {d['条码'] for d in batch if d.get('补货')}
    after = []
    for r in own_all:
        r2 = dict(r)
        if r.get('条码') in restock_bc: r2['库存'] = '10'; r2['状态'] = '在售'
        after.append(r2)
    for d in batch:
        if d.get('补货'): continue
        after.append({'商品名': d['商品名'], '条码': d['条码'].split(',')[0], '品牌': d['品牌'], '品类': d['板块'] if d['板块'] in rank.BEAUTY else rank.NEW2HOT.get(d['板块'], [''])[0],
                      '售价': d['参考价'], '库存': '10', '状态': '在售'})
    return max(0.0, round(score(profile, after)['总分'] - base, 1))   # 补齐后结构/价格带可能略降，展示时不出现负数
