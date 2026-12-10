"""货盘评分 WA07 版（满分 100，确定性、可解释；只读、只算分，不触发任何线上操作）。
由插件 score.py（2026-11-05，原样见 score_plugin_原版_20261105.py）改写，插件原包未改动。
WA07 改动（Suwa 2026-11-05 14:51「气候季节单独算一项分」）：
  ① 新增第六项「气候季节契合」（10 分）；
  ② 权重重分配，合计仍 100：热销覆盖 35／品类结构契合 25／价格带契合 15／气候季节契合 10／库存健康 10／新品覆盖 5
     ——全部为【默认值，待 Suwa 调整】；库存健康保持 10，店铺综合评分「货盘」维度折算（总分−库存健康）÷90×15 不变。
气候季节契合：本店当前货盘（美妆个护，在售＋库存为 0，不含已下架）里命中本店「气候＋季节」需求关键词
  （复用 rank.CLIMATE／rank.SEASON 原词）的商品占比 r_s，对比热销货盘主力品类前 500 名的同口径占比 r_h；
  得分＝10 × min(1, r_s ÷ r_h)。店铺未配气候／季节时：季节按诊断月份推断（9–2 月入秋入冬，3–8 月春夏），气候缺省并标「气候待确认」。
加盟商版只显示百分制得分率＋档位＋白话原因，不显示权重、满分、阈值、公式（执行纪律 5.6）。"""
import difflib, os, sys, json, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rank

W = {'热销覆盖': 35, '品类结构契合': 25, '价格带契合': 15, '气候季节契合': 10, '库存健康': 10, '新品覆盖': 5}   # 默认值，待 Suwa 调整
assert sum(W.values()) == 100
FULL_TOP100 = 0.5; FULL_TOP500 = 0.2; SHARE_TOP100 = 0.6; SIDE_WEIGHT = 0.5
FULL_NEW = 0.1; LOW_PENALTY = 0.5; NAME_SIM = 0.6          # 与插件原版相同（默认值）
SEASON_REF_TOP = 500                                         # 气候季节对照：热销货盘主力品类前 500 名（与价格带同口径）
GRADES = [(90, 'S'), (80, 'A'), (70, 'B'), (60, 'C'), (0, 'D')]

def _bcs(s): return {b for b in rank.re.split(r'[,，;；\s]+', s or '') if b}

class Matcher:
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

def grade(s): return next(g for lim, g in GRADES if s >= lim)

def season_kws(profile, date=None):
    """返回 (关键词列表, 气候, 季节, 备注)。只用 rank.py 已有的 CLIMATE／SEASON 原词。"""
    note = []
    cl = [c for c in (profile.get('气候') or []) if c in rank.CLIMATE]
    se = [s for s in (profile.get('季节') or []) if s in rank.SEASON]
    if not se:
        m = (date or datetime.date.today()).month
        se = ['入秋入冬'] if m in (9, 10, 11, 12, 1, 2) else ['春夏']; note.append('季节按月份推断')
    if not cl: note.append('气候待确认')
    kws = []
    for c in cl: kws += rank.CLIMATE[c]
    for s in se: kws += rank.SEASON[s]
    return list(dict.fromkeys(kws)), cl, se, '；'.join(note)

def score(profile, own_all, hot=None, new=None, date=None):
    if not own_all: return None
    profile = dict(profile or {})
    shop_type_note = ''
    if not profile.get('店型'):
        profile['店型'] = '综合美妆店'; shop_type_note = '店型待确认（按综合美妆店）'
    t = rank.TYPE[profile['店型']]
    hot = hot or rank.load(os.path.join(rank.D, 'hot_catalog.csv'))
    new = new or rank.load(os.path.join(rank.D, 'new_products.csv'))
    own = [r for r in own_all if rank.top(r.get('品类') or '') in rank.BEAUTY and not rank.is_off(r)]
    m = Matcher(own); res = {}; extra = {}
    main = [r for r in hot if rank.top(r['品类']) in t['主力']]
    # 1 热销覆盖
    h1 = [r for r in main if int(r['推荐序号']) <= 100]; h5 = [r for r in main if int(r['推荐序号']) <= 500]
    c1 = sum(m.has(r) for r in h1); c5 = sum(m.has(r) for r in h5)
    r1 = c1 / len(h1) if h1 else 0; r5 = c5 / len(h5) if h5 else 0
    s1 = W['热销覆盖'] * (SHARE_TOP100 * min(1, r1 / FULL_TOP100) + (1 - SHARE_TOP100) * min(1, r5 / FULL_TOP500))
    res['热销覆盖'] = (s1, f'主力品类（{"、".join(t["主力"])}）前 100 名已有 {c1}/{len(h1)}，前 500 名已有 {c5}/{len(h5)}')
    extra['热销覆盖'] = {'主力': t['主力'], 'top100': [c1, len(h1)], 'top500': [c5, len(h5)]}
    # 2 品类结构契合
    cats = t['主力'] + t['辅助']
    tgt = {c: sum(1 for r in hot if rank.top(r['品类']) == c and int(r['推荐序号']) <= 500) * (1 if c in t['主力'] else SIDE_WEIGHT) for c in cats}
    ts = sum(tgt.values()) or 1; tgt = {c: v / ts for c, v in tgt.items()}
    cnt = {c: sum(1 for r in own if rank.top(r.get('品类') or '') == c) for c in cats}
    n = sum(cnt.values()) or 1; cur = {c: cnt[c] / n for c in cats}
    l1 = sum(abs(cur[c] - tgt[c]) for c in cats)
    s2 = W['品类结构契合'] * max(0, 1 - l1 / 2)
    gap = max(cats, key=lambda c: tgt[c] - cur[c])
    res['品类结构契合'] = (s2, f'各品类款数占比与热销货盘的差距为 {round(l1 * 50)}（0 为完全一致、100 为完全不同）；与热销货盘差距最大的品类：{gap}')
    extra['品类结构契合'] = {'本店款数': cnt, '本店占比': {c: round(v, 3) for c, v in cur.items()}, '目标占比': {c: round(v, 3) for c, v in tgt.items()}, '最缺': gap}
    # 3 价格带契合
    prices = []
    for r in own:
        try: prices.append(float(r.get('售价') or ''))
        except: pass
    lo, hi = profile.get('价格带') or [None, None]
    def dist(ps):
        d = [sum(1 for p in ps if p >= a and (b is None or p < b)) for a, b in rank.PRICE_BANDS]; k = sum(d) or 1
        return [x / k for x in d]
    hp = []
    for r in main:
        if int(r['推荐序号']) <= 500:
            try: hp.append(float(r['建议售价(元)']))
            except: pass
    if (lo is not None or hi is not None) and prices:
        inb = sum(1 for p in prices if (lo is None or p >= lo) and (hi is None or p <= hi)) / len(prices)
        s3 = W['价格带契合'] * inb
        res['价格带契合'] = (s3, f'{round(inb * 100)}% 的商品在本店定位价格带（{lo or 0}–{hi or "不限"} 元）内')
    else:
        dl = sum(abs(a - b) for a, b in zip(dist(prices), dist(hp))) if prices else 2
        s3 = W['价格带契合'] * max(0, 1 - dl / 2)
        res['价格带契合'] = (s3, f'未填价格带，按热销货盘主力品类的价格分布对比，差距 {round(dl * 50)}（0 为一致）')
    extra['价格带契合'] = {'分档': [list(b) for b in rank.PRICE_BANDS], '本店': [round(x, 3) for x in dist(prices)], '热销': [round(x, 3) for x in dist(hp)]}
    # 4 气候季节契合（WA07 新增）
    kws, cl, se, snote = season_kws(profile, date)
    hit = lambda name: [k for k in kws if k in (name or '')]
    own_hit = [r for r in own if hit(r.get('商品名'))]
    ref = [r for r in main if int(r['推荐序号']) <= SEASON_REF_TOP]
    ref_hit = [r for r in ref if hit(r['商品名'])]
    rs = len(own_hit) / len(own) if own else 0; rh = len(ref_hit) / len(ref) if ref else 0
    s4 = W['气候季节契合'] * (min(1, rs / rh) if rh else (1.0 if rs else 0.0))
    per_kw = {k: [sum(1 for r in own if k in (r.get('商品名') or '')), sum(1 for r in ref if k in r['商品名'])] for k in kws}
    weak_kw = sorted([k for k in kws if per_kw[k][1]], key=lambda k: per_kw[k][0] / len(own) - per_kw[k][1] / len(ref))[:3]
    instock_hit = sum(1 for r in own_hit if not rank.is_zero(r))
    res['气候季节契合'] = (s4, f'需求方向（{"＋".join(cl + se)}：{"、".join(kws)}）：本店命中 {len(own_hit)} 款（{rs:.1%}，其中有货 {instock_hit}），热销货盘主力前 {SEASON_REF_TOP} 名命中 {len(ref_hit)}/{len(ref)}（{rh:.1%}）' + (f'；{snote}' if snote else ''))
    extra['气候季节契合'] = {'气候': cl, '季节': se, '关键词': kws, '本店命中': len(own_hit), '本店有货命中': instock_hit, '本店款数': len(own),
                         '本店占比': round(rs, 4), '热销命中': len(ref_hit), '热销款数': len(ref), '热销占比': round(rh, 4),
                         '分词': per_kw, '相对偏少词': weak_kw, '备注': snote}
    # 5 库存健康
    z = sum(1 for r in own if rank.is_zero(r)); low = 0
    for r in own:
        try:
            q = float(r.get('库存', ''))
            if 0 < q <= rank.LOW_STOCK: low += 1
        except: pass
    k = len(own) or 1
    s5 = W['库存健康'] * max(0, 1 - z / k - LOW_PENALTY * low / k)
    res['库存健康'] = (s5, f'库存为 0 的 {z} 款、库存极低的 {low} 款，共 {len(own)} 款')
    extra['库存健康'] = {'库存为0': z, '极低': low, '款数': len(own)}
    # 6 新品覆盖
    nb = t['新品主力'] + t['新品辅助']
    nr = [r for r in new if rank.new_board(r) in nb]
    cn = sum(m.has(r) for r in nr); rn = cn / len(nr) if nr else 0
    s6 = W['新品覆盖'] * min(1, rn / FULL_NEW)
    res['新品覆盖'] = (s6, f'相关新品 {len(nr)} 款中已有 {cn} 款')
    extra['新品覆盖'] = {'相关新品': len(nr), '已有': cn}
    dims = {k: {'得分': round(v[0], 1), '满分': W[k], '得分率': round(100 * v[0] / W[k]), '说明': v[1], '明细': extra[k]} for k, v in res.items()}
    total = round(sum(d['得分'] for d in dims.values()), 1)
    low_dim = min(dims, key=lambda k: dims[k]['得分'] / dims[k]['满分'])
    return {'口径版本': 'WA07 货盘评分（六项；权重默认值，待 Suwa 调整）', '店型': profile['店型'], '店型备注': shop_type_note or ('已确认' if profile.get('店型已确认') else ''),
            '总分': total, '等级': grade(total), '维度': dims, '最弱维度': low_dim, '评分款数': len(own)}

if __name__ == '__main__':
    # 用法: python3 score_wa07.py 商品导出.csv|xlsx [profile.json] [YYYY-MM-DD]
    import intake_parse
    own, meta = intake_parse.parse(sys.argv[1], rank.catalog_index())
    prof = json.load(open(sys.argv[2], encoding='utf-8')) if len(sys.argv) > 2 else {}
    d = datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else None
    print(json.dumps(score(prof, own, date=d), ensure_ascii=False, indent=1))
