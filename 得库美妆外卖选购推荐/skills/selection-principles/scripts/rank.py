#!/usr/bin/env python3
"""按《美妆即时零售选品原则（公开版）》对得库热销货盘与新品清单做筛选、去重和排序。
用法: python3 rank.py profile.json [本店商品列表.csv] > result.json
同一 profile + 同一份数据 → 结果完全相同（无随机，平局按目录序号/清单顺序）。数据换了，结果随之变化。
热销货盘 hot_catalog.csv（v1.0.2 起）表头：69码,品牌,品名,规格,类目,季节标签,参考零售价,参考零售价来源,超值区标记,收录日期。
不含排名/销量；目录序号由公开字段确定性生成（见 load_hot），不代表销量。行数不固定（全量或精选子集均可）。
"""
import hashlib, datetime as _dt
import csv, json, re, sys, os
D = os.path.join(os.path.dirname(__file__), '..', '..', 'newproduct-catalog', 'data')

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
def tier(n): return 0 if n <= 100 else (1 if n <= 500 else 2)   # 仅新品清单沿用：清单顺序 前100 / 前500 / 其余

# —— 热销货盘（v1.0.2 新表头）读取与适配 ——
HOT_COLS = ['69码', '品牌', '品名', '规格', '类目', '季节标签', '参考零售价', '参考零售价来源', '超值区标记', '收录日期']
# 类目为八大模块；美妆个护板块按品名关键词细分（确定性规则，可调整）
APPLIANCE_KW = ['吹风机', '电吹风', '卷发棒', '直发器', '直发梳', '直板夹', '电夹板', '夹板', '卷直', '电动牙刷', '冲牙', '洁牙器', '美容仪', '脱毛仪', '电动剃须', '剃须刀电动']
CARE_KW = ['洗发', '护发', '发膜', '沐浴', '身体乳', '牙膏', '漱口', '卫生巾', '止汗']   # 彩妆护肤模块里的洗护类商品归个人洗护
APPLIANCE_MODULES = {'个护家清', '日用百货', '3C数码'}
MAKEUP_KW = ['口红', '唇釉', '唇泥', '唇蜜', '唇彩', '唇膏', '粉底', '气垫', '眼影', '眼线', '睫毛', '眉笔', '眉粉', '眉', '腮红', '高光', '修容',
             '定妆', '散粉', '蜜粉', '遮瑕', '妆前', '隔离', '粉饼', '粉扑', '美妆蛋', '化妆刷', '香水', '香氛', '美甲', '甲油', '双眼皮贴', '彩妆', '卸甲']
HOUSE_KW = ['洗衣', '洗洁精', '清洁剂', '抽纸', '纸巾', '手帕纸', '面巾纸', '消毒', '垃圾袋', '洁厕', '拖把', '除湿', '驱蚊', '婴儿', '婴幼儿', '皮带', '柔顺剂', '洗碗']
SEASON_TAG = {'入秋入冬': ['秋冬', '冬'], '春夏': ['春', '夏'], '节日大促': ['圣诞', '新年', '双11', '节']}   # 季节标签 ↔ 定位季节
KEY_TIER_NOTE = '重点款＝带季节标签或超值区标记的商品；其次为品牌与条码齐全的商品；其余（展示默认值，可调整）'

def hot_board(r):
    m, n = r.get('类目', ''), r.get('品名', '')
    if m in APPLIANCE_MODULES and '假发' not in n and '膏' not in n and (any(k in n for k in APPLIANCE_KW) or ('剃须' in n and ('电动' in n or '充电' in n))):
        return '个护电器'
    if m == '彩妆护肤':
        if any(k in n for k in CARE_KW): return '个人洗护'
        return '彩妆香水' if any(k in n for k in MAKEUP_KW) else '美容护肤'
    if m == '个护家清': return '家庭清洁' if any(k in n for k in HOUSE_KW) else '个人洗护'
    return m or '其他/待分类'

def hot_tier(r):   # 0 重点款 / 1 品牌与条码齐全 / 2 其余
    if (r.get('季节标签') or '').strip() or (r.get('超值区标记') or '').strip(): return 0
    return 1 if (r.get('品牌') or '').strip() and (r.get('69码') or '').strip() else 2

def hot_reason(r):
    """推荐理由由公开字段现写（目录不提供理由，不沿用旧理由），不含销量/排名。"""
    parts = ['得库公开热销货盘收录款（' + (r.get('类目') or '未分类') + '）']
    if (r.get('季节标签') or '').strip(): parts.append('季节标签：' + r['季节标签'].strip())
    if (r.get('超值区标记') or '').strip(): parts.append('超值区款')
    if (r.get('参考零售价') or '').strip() and (r.get('参考零售价来源') or '').strip():
        parts.append('有' + r['参考零售价来源'].strip() + '公开参考价')
    return '；'.join(parts)

def load_hot(path=None):
    """读取热销货盘并适配为内部字段；行数不限。目录序号＝(重点款档, 品名+规格哈希) 的确定性顺序，不代表销量。"""
    rows = load(path or os.path.join(D, 'hot_catalog.csv'))
    if rows and not set(HOT_COLS) <= set(rows[0].keys()):
        raise ValueError('hot_catalog.csv 表头不符，应为：' + ','.join(HOT_COLS))
    out = []
    for r in rows:
        price = (r.get('参考零售价') or '').strip(); src = (r.get('参考零售价来源') or '').strip()
        if not src: price = ''                          # 无来源的价格不展示（不编造）
        out.append({'商品名': r['品名'], '规格': r.get('规格', ''), '品牌': (r.get('品牌') or '').strip(),
                    '条码': (r.get('69码') or '').strip(), '品类': hot_board(r), '模块': r.get('类目', ''),
                    '季节标签': (r.get('季节标签') or '').strip(), '超值': bool((r.get('超值区标记') or '').strip()),
                    '建议售价(元)': price, '参考价来源': src if price else '', '收录日期': r.get('收录日期', ''),
                    '推荐理由': hot_reason(r), '_tier': hot_tier(r),
                    '_h': hashlib.sha1((r['品名'] + '|' + r.get('规格', '')).encode('utf-8')).hexdigest()})
    out.sort(key=lambda d: (d['_tier'], d['_h']))
    for i, d in enumerate(out): d['目录序号'] = i + 1
    return out

def season_hit(tag, seasons):
    return bool(tag) and any(k in tag for s in seasons for k in SEASON_TAG.get(s, []))

NO_PRICE_TEXT = '暂无公开参考价，请商家以美团闪购/淘宝闪购等平台当前售价为准'
def price_text(d):
    """展示用参考价：有公开价写 ¥X（平台公开参考价，以各店实际为准）；没有写「暂无公开参考价」，不编造。"""
    p = (d.get('参考价') or '').strip()
    if not p and (d.get('本店售价') or '').strip(): return f"本店售价 ¥{d['本店售价'].strip()}（来自商家上传的商品表）"
    if not p: return NO_PRICE_TEXT
    src = d.get('参考价来源') or ''
    return f'¥{p}（{src + "公开参考价，" if src else "参考价，"}以各店实际为准）'
LIC_HOT = {'服饰鞋包','家用电器','个护电器','手机通讯','电脑数码','服饰穿搭','3C数码'}; LIC_NEW = {'服饰穿搭','3C数码'}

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
    qty = FIRST_QTY[sc]; picked, total, skipped, noprice = [], 0.0, 0, []
    for d in batch:
        try: price = float(d.get('参考价') or d.get('本店售价') or '')   # 补货款可用本店自己的售价粗估
        except: noprice.append(d['商品名']); continue      # 暂无公开参考价：不估算、不计入合计
        sub = round(price * qty, 2)
        if total + sub <= budget:
            picked.append({**d, '首批件数': qty, '小计': sub}); total = round(total + sub, 2)
        else: skipped += 1
    return {'预算': budget, '首批件数': qty, '规模档': sc, '清单': picked, '合计': total, '超预算未列入': skipped,
            '暂无参考价未计入': noprice}

NEW2HOT = {'彩妆护肤': ['美容护肤', '彩妆香水'], '个人护理': ['个人洗护', '个护电器']}
ROTATE_DAYS = 7                                # 日期轮换周期（天）：展示默认值，可调整
DAILY_CAP = {'小': 15, '中': 20, '大': 30}    # 每日推荐款数上限（新品/热销明细与采购清单共用一份）：展示默认值，可调整

def cover_level(x):
    """热销覆盖（展示默认值，可调整）：重点款已有过半→高；目录款已有至少五分之一→中；否则低。"""
    if x['重点款总数'] and x['重点款已有'] * 2 > x['重点款总数']: return '高'
    if x['目录总数'] and x['目录已有'] * 5 >= x['目录总数']: return '中'
    return '低'

PRICE_BANDS = [(0, 20), (20, 50), (50, 100), (100, 300), (300, None)]   # 价格带展示分档（元），仅用于展示分布

def is_off(r): return (r.get('状态') or '').strip() in ('下架', '已下架')
def is_zero(r): return (r.get('状态') or '').strip() == '库存为0' or str(r.get('库存', '')).strip() in ('0', '0.0')

def diagnose(t, own, struct):
    """货盘诊断：组成、价格带、状态、品牌集中度、热销覆盖。只统计本店上传的数据，不编造销量。"""
    hot = load_hot()
    rank_by_bc = {}
    for r in hot:
        for b in r['条码'].split(','):
            if b.strip(): rank_by_bc.setdefault(b.strip(), (r['_tier'], r))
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
                tr, hr = rank_by_bc[b]; c = top(hr['品类'])
                x = cover.setdefault(c, {'重点款': [], '目录': []})
                if tr == 0: x['重点款'].append(hr['商品名'])
                x['目录'].append(hr['商品名'])
                break
    cov = []
    for c in t['主力'] + t['辅助']:
        totk = sum(1 for r in hot if r['品类'] == c and r['_tier'] == 0)
        tota = sum(1 for r in hot if r['品类'] == c)
        x = cover.get(c, {'重点款': [], '目录': []})
        cov.append({'品类': c, '重点款已有': len(x['重点款']), '重点款总数': totk, '目录已有': len(x['目录']),
                    '目录总数': tota, '已有款': sorted(set(x['目录']))[:5]})
    # 建议重新上架：已下架、且仍在得库公开热销货盘内
    vio_off = [r for r in off if r.get('违规提示')]
    relist = [r for r in off if not r.get('违规提示') and any(b in rank_by_bc for b in re.split(r'[,，;；\s]+', r.get('条码', '')))]
    sj = {x['品类']: x['判断'] for x in (struct or [])}
    for x in cov: x['款数结构'] = sj.get(x['品类'], '—'); x['热销覆盖'] = cover_level(x)
    # 最值得补的品类：两个维度分开写原因；款数偏多或（合适且覆盖高）的不列
    def why(x):
        a, b = x['款数结构'], x['热销覆盖']
        if a == '偏少': return f'款数偏少，热销款覆盖{b}'
        if b != '高': return f'款数{a}，但热销款覆盖{b}'
        return ''
    cand = [x for x in cov if x['款数结构'] != '偏多' and why(x)]
    cand.sort(key=lambda x: (x['款数结构'] != '偏少', '低中高'.index(x['热销覆盖']), x['目录已有'] - x['目录总数']))
    lack3 = [(x['品类'], why(x)) for x in cand[:3]]
    return {'款数': n, '组成': comp, '价格带': bands, '状态': status, '品牌': brand, '热销覆盖': cov,
            '最值得补的品类': lack3, '需补货数': len(zero), '建议重新上架': [r['商品名'] for r in relist], '违规下架': [(r['商品名'], r['违规提示']) for r in vio_off]}

def catalog_index():
    idx = {}
    for r in load_hot():
        for b in r['条码'].split(','):
            if b.strip(): idx.setdefault(b.strip(), (r['品类'], r['品牌']))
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
    seasons = profile.get('季节', [])
    def score(r, cat, main, side, price):
        txt = r['商品名'] + ' ' + r['品类'] + ' ' + (r.get('推荐理由', '') if '_tier' not in r else '')
        fit = 2 if cat in main else (1 if cat in side else 0)
        hits = sorted({k for k in kws if k in txt}); dh = sorted({k for k in dk if k in txt})
        if season_hit(r.get('季节标签', ''), seasons): hits = hits + ['季节标签：' + r['季节标签']]
        # 价格带：有价格且在带内=1；无公开价=0（不加不减）；有价格但在带外=-1（靠后）
        if price is None: inband = 0
        else: inband = 1 if (lo is None or price >= lo) and (hi is None or price <= hi) else -1
        br = 1 if (t.get('brand') and r.get('品牌')) else 0
        tags = []
        if fit == 2: tags.append('补充主力品类空白')
        elif fit == 1: tags.append('差异化品类')
        if hits or ('_tier' not in r and '应季' in r.get('推荐理由', '')): tags.append('应季')
        if dh: tags.append('契合商圈客群')
        if inband == 1 and (lo is not None or hi is not None): tags.append('符合本店价格带')
        return (fit, len(hits) + len(dh), inband, br), tags, hits + dh
    out = {'定位': profile, '按默认定位推荐': is_default, '规模档': sc, '热销货盘': {}, '新品推荐': {}, '疑似已有': []}
    pools = {}
    for src, rows, mk, sk, lic, pk in [
        ('热销货盘', load_hot(), '主力', '辅助', LIC_HOT, '建议售价(元)'),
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
            except: price = None
            s, tags, hit = score(r, cat, t[mk], t[sk], price)
            if offsame: tags.append('后台有已下架同款')
            if s[0] == 0: continue
            order = r['目录序号'] if src == '热销货盘' else i + 1
            tr = r['_tier'] if src == '热销货盘' else tier(order)
            c = core(r)
            if c in seen: seen[c]['另有其他规格'] = True; continue   # 同款多规格只留代表
            d = {'板块': cat, '目录序号': order, '商品名': r['商品名'], '规格': r.get('规格', ''), '品牌': r['品牌'],
                 '条码': r['条码'], '参考价': r[pk], '参考价来源': r.get('参考价来源', ''), '季节标签': r.get('季节标签', ''),
                 '超值': r.get('超值', False), '推荐理由': r['推荐理由'] + ('；契合：' + '、'.join(k for k in hit if not k.startswith('季节标签')) if [k for k in hit if not k.startswith('季节标签')] else ''),
                 '匹配': '；'.join(tags),
                 '命中': hit, '执照提醒': cat in lic,
                 '特殊化妆品': any(k in r['商品名'] for k in SPECIAL_KW) and cat in ('美容护肤','彩妆香水','个人洗护','彩妆护肤','个护家清'),
                 # 排序：①价格带（带外靠后，无公开价不扣） ②重点款档（命中气候/季节/商圈关键词可前提一档，最多一档）③品牌型店有品牌优先 ④命中定位关键词的优先 ⑤目录序号
                 '_k': (-s[2], max(tr - (1 if s[1] else 0), 0), -s[3], -min(s[1], 1), order)}
            seen[c] = d; cand.append(d)
        cand.sort(key=lambda d: d['_k'])
        for d in cand: d.pop('_k'); d['来源'] = src
        pools[src] = cand
    # 新品与热销货盘重复的（条码或品名一致）只在热销货盘里推荐一次
    hb = {b for d in pools.get('热销货盘', []) for b in re.split(r'[,，、;；\s]+', d['条码']) if b}
    hn = {norm(d['商品名']) for d in pools.get('热销货盘', [])}
    pools['新品推荐'] = [d for d in pools.get('新品推荐', []) if norm(d['商品名']) not in hn
                       and not ({b for b in re.split(r'[,，、;；\s]+', d['条码']) if b} & hb)]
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
    g1L = by_cat('热销货盘', [c for c in hot_cats if c in worth]) + by_cat('新品推荐', [c for c in new_cats if set(NEW2HOT.get(c, [])) & set(worth)])
    g1 = interleave(g1L)
    used = {id(d) for d in g1}
    g2L = [[d for d in L if id(d) not in used] for L in by_cat('新品推荐', new_cats) + by_cat('热销货盘', hot_cats)]
    g2 = interleave(g2L)
    for d in g1: d['组'] = 1
    for d in g2: d['组'] = 2
    zero = [r for r in (own or []) if not is_off(r) and is_zero(r)]
    rs = []
    idx = {}
    for r in load_hot():
        for b in r['条码'].split(','):
            if b.strip(): idx.setdefault(b.strip(), r)
    for r in zero:
        h = next((idx[b] for b in re.split(r'[,，;；\s]+', r.get('条码', '')) if b in idx), None)
        rs.append({'来源': '本店补货', '板块': h['品类'] if h else (r.get('品类') or '未归类'), '目录序号': h['目录序号'] if h else '—',
                   '商品名': r['商品名'], '规格': r.get('规格', ''), '品牌': r.get('品牌', ''), '条码': r.get('条码', ''),
                   '参考价': (h['建议售价(元)'] if h else ''), '参考价来源': (h['参考价来源'] if h else ''), '本店售价': r.get('售价', ''), '推荐理由': '本店在售但库存为 0', '匹配': '本店需补货',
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
    def take_rr(lists, n):                               # 每个板块各自按第 k 段轮换后再交替取，保证每天都覆盖各板块（目录小也不会只剩少数板块）
        lists = [L for L in lists if L]
        if not lists or n <= 0: return []
        share = -(-n // len(lists)); rot = []
        for L in lists:
            C = max(1, min(ROTATE_DAYS, len(L) // share)); st = (k % C) * share
            rot.append([L[(st + i) % len(L)] for i in range(len(L))])
        return interleave(rot)[:n]
    rcap = min(len(rs), cap // 2)                        # 补货每天最多占上限的一半（展示默认值），按日期轮换
    today_r = take(rs, rcap) if len(rs) > rcap else rs
    left = cap - len(today_r)
    n1 = min(len(g1), (left + 1) // 2) if g2 else min(len(g1), left)
    p1 = take_rr(g1L, n1); p2 = take_rr(g2L, left - len(p1))
    batch = today_r + p1 + p2
    for i, d in enumerate(batch):                         # 展示用：# 列＝今日推荐内顺序（不是排名）；参考价展示文本
        d['序号'] = i + 1; d['参考价展示'] = price_text(d)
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
    for r in load_hot():
        c = r['品类']
        if c in BEAUTY: continue
        if {b.strip() for b in r['条码'].split(',') if b.strip()} & ownbc: continue
        if core(r) in seen2: continue
        seen2.add(core(r))
        oth.append({'来源': '其他品类参考', '板块': c, '目录序号': r['目录序号'], '商品名': r['商品名'], '规格': r['规格'], '品牌': r['品牌'],
                    '条码': r['条码'], '参考价': r['建议售价(元)'], '参考价来源': r['参考价来源'], '推荐理由': r['推荐理由'], '匹配': '仅供参考', '执照提醒': c in LIC_HOT, '特殊化妆品': False})
    oth.sort(key=lambda d: d['目录序号'])
    out['其他品类参考'] = take(oth, OTHER_REF_N)
    for i, d in enumerate(out['其他品类参考']): d['序号'] = i + 1; d['参考价展示'] = price_text(d)
    out['采购清单'] = budget_list(batch, float(profile['预算']), sc) if profile.get('预算') else None
    out['首页对照'] = homepage_contrast(t, own, seasons) if own else None
    out['上架信息提醒'] = flag_listing_issues(own_all) if own_all else None
    cands = profile.get('候选商品') or []
    out['候选比较'] = compare_candidates(cands, own_all, profile) if cands else None
    return out

def _own_keys(own):
    """本店条码与归一化品名（已下架不算在售）。"""
    bc, names = set(), set()
    for r in own or []:
        if is_off(r):
            continue
        bc.update(b for b in re.split(r'[,，;；\s]+', r.get('条码', '')) if b)
        names.add(norm(r.get('商品名', '')))
    return bc, names

def _in_store(r, ownbc, ownname):
    bcs = {b.strip() for b in re.split(r'[,，、;；\s]+', r.get('条码', '') or r.get('69码', '')) if b.strip()}
    return bool(bcs & ownbc) or norm(r.get('商品名', '')) in ownname

def _item_brief(r, src='热销货盘'):
    d = {
        '来源': src,
        '商品名': r.get('商品名') or r.get('品名', ''),
        '规格': r.get('规格', ''),
        '品牌': r.get('品牌', ''),
        '板块': r.get('品类', ''),
        '模块': r.get('模块', r.get('品类', '')),
        '季节标签': r.get('季节标签', ''),
        '超值': bool(r.get('超值')),
        '参考价': r.get('建议售价(元)') if src == '热销货盘' else r.get('建议售价', ''),
        '参考价来源': r.get('参考价来源', ''),
    }
    d['参考价展示'] = price_text({'参考价': d['参考价'], '参考价来源': d['参考价来源']})
    return d

def homepage_contrast(t, own, seasons):
    """有本店清单时：已覆盖的重点款 / 仍缺的重点款 / 应季缺口。只列美妆个护白名单；无公开参考价不编造。"""
    hot = load_hot()
    ownbc, ownname = _own_keys(own)
    keys = [r for r in hot if r.get('_tier') == 0 and r['品类'] in BEAUTY]
    covered, missing = [], []
    for r in keys:
        (covered if _in_store(r, ownbc, ownname) else missing).append(_item_brief(r))
    has_tag = any((r.get('季节标签') or '').strip() for r in hot)
    if has_tag:
        basis = '按货盘季节标签与当前季节匹配'
        pool = [r for r in hot if r['品类'] in BEAUTY and season_hit(r.get('季节标签', ''), seasons or [])]
    else:
        kws = []
        for k in (seasons or []):
            kws += SEASON.get(k, [])
        kws = list(dict.fromkeys(kws))
        basis = '本期货盘季节标签为空，按品名与应季方向关键词匹配（不编造季节标签）'
        pool = [r for r in hot if r['品类'] in BEAUTY and any(k in r['商品名'] for k in kws)] if kws else []
    season_gap = [_item_brief(r) for r in pool if not _in_store(r, ownbc, ownname)]
    # 仍缺的重点款已在 missing 中；应季缺口去掉与 missing 重复的款，首页三列对照更清楚
    miss_names = {x['商品名'] for x in missing}
    season_only = [x for x in season_gap if x['商品名'] not in miss_names]
    return {
        '已覆盖的重点款': covered,
        '仍缺的重点款': missing,
        '应季缺口': season_only or season_gap,
        '应季依据': basis,
        '重点款说明': KEY_TIER_NOTE,
        '计数': {'已覆盖的重点款': len(covered), '仍缺的重点款': len(missing), '应季缺口': len(season_only or season_gap)},
    }

_PACK_RE = re.compile(r'(\d+)\s*(片|件|支|瓶|盒|包|套|个|双|抽|ml|毫升|g|克)')
_BUNDLE_KW = ('套装', '组合装', '组合', '礼盒', '家庭装', '超值装', '买一送', '买赠')
_SAMPLE_KW = ('中样', '小样', '旅行装', '试用装', '体验装')
_FULL_KW = ('正装',)

def flag_listing_issues(own):
    """从本店在售列表的名称与规格文字，标出可能让顾客误解的条目。只给改写建议和拍摄要点，不代为上架。
    主图份数需结合商品页截图判断，无截图时只根据名称/规格文字提醒。"""
    issues = []
    for r in own or []:
        if is_off(r):
            continue
        name, spec = r.get('商品名') or '', r.get('规格') or ''
        reasons = []
        nm, sm = _PACK_RE.findall(name), _PACK_RE.findall(spec)
        # 同一单位数字明显不一致
        nmap = {u: n for n, u in nm}
        smap = {u: n for n, u in sm}
        for u in set(nmap) & set(smap):
            if nmap[u] != smap[u]:
                reasons.append(f'名称写{nmap[u]}{u}，规格写{smap[u]}{u}，件数或容量可能对不上')
                break
        if any(k in name for k in _BUNDLE_KW) and sm and all(n == '1' for n, _ in sm) and not any(int(n) > 1 for n, _ in sm if n.isdigit()):
            reasons.append('名称像套装或组合，规格却像单件，顾客可能按套装理解发货件数')
        if any(k in name for k in _FULL_KW) and any(k in spec for k in _SAMPLE_KW):
            reasons.append('名称写正装，规格却是中样、旅行装或试用装')
        if any(k in spec for k in _SAMPLE_KW) and not any(k in name for k in _SAMPLE_KW):
            reasons.append('规格是中样、旅行装或试用装，名称未标明')
        if sm and not nm and not any(k in name for k in ('ml', 'g', '片', '支', '瓶', '毫升', '克', '抽', '包')):
            reasons.append('规格有容量或件数，名称里没有写，建议把实际规格写进标题')
        if not reasons:
            continue
        brand = (r.get('品牌') or '').strip()
        core_name = name
        for k in _BUNDLE_KW + _SAMPLE_KW + _FULL_KW:
            core_name = core_name.replace(k, '')
        core_name = re.sub(r'\s+', ' ', core_name).strip() or name
        title = ' '.join(x for x in (brand, core_name, spec) if x)
        issues.append({
            '商品名': name,
            '规格': spec,
            '可能误解': reasons,
            '改写建议': f'标题建议如实写成「{title}」，只写实际发货的规格和件数，不用套装、赠品或正装等容易让人多算件数的说法（如与事实不符）。',
            '拍摄要点': '主图只展示实际发货的件数；中样、旅行装或试用装在主图和标题标明；不要把赠品或未包含的件数拍进主图当作售卖份数。只给建议，不代为改图或上架。',
        })
    return issues

def _bigram_score(q, n):
    if not q or not n or len(q) < 4:
        return 0.0
    grams = [q[i:i+2] for i in range(len(q)-1)]
    return sum(1 for g in grams if g in n) / len(grams)

def _plain(s):
    return (s or '').replace('型', '').replace('的', '').replace('款', '')

def _row_brand_key(r):
    b = re.split(r'[（(]', (r.get('品牌') or '').strip())[0].strip()
    return norm(b)

def _known_brands(rows):
    out = set()
    for r in rows:
        k = _row_brand_key(r)
        if len(k) >= 2:
            out.add(k)
    return out

def _query_brand(q, brands):
    hits = [b for b in brands if b and q.startswith(b)]
    hits.sort(key=len, reverse=True)
    return hits[0] if hits else None

_GENERIC_PREFIX = {'强力', '修护', '保湿', '清新', '透亮', '深层', '补水', '滋润', '美白', '官方', '正品', '新品', '定型', '温和', '超值'}

def _putative_prefix(q, known):
    """商家名开头的品牌：先匹配货盘已知品牌；否则取 2–3 个汉字作为待核品牌（排除通用修饰词）。"""
    qb = _query_brand(q, known)
    if qb:
        return qb, True
    for L in (3, 2):
        if len(q) >= L and re.fullmatch(r'[一-鿿]+', q[:L]) and q[:L] not in _GENERIC_PREFIX:
            return q[:L], False
    return None, False

def _best_match(name, rows, src):
    q = norm(name)
    if not q:
        return None
    brands = _known_brands(rows)
    qb, qb_known = _putative_prefix(q, brands)
    exact, soft = [], []
    for r in rows:
        n = norm(r.get('商品名') or r.get('品名') or '')
        if not n:
            continue
        rb = _row_brand_key(r)
        same_brand = False
        if qb:
            if (rb and rb == qb) or n.startswith(qb) or (qb_known and qb in n[:max(len(qb)+2, 6)]):
                same_brand = True
            if qb_known and not same_brand:
                continue
            if not qb_known and not same_brand:
                # 未知品牌前缀（如「美涛」）不得模糊匹配到其他品牌
                continue
        if n == q or q in n or n in q or _plain(q) in _plain(n) or _plain(n) in _plain(q):
            exact.append(r)
        elif _bigram_score(q, n) >= 0.6 or (len(q) >= 4 and (q[:4] in n or (len(n) >= 4 and n[:4] in q))):
            soft.append((-_bigram_score(q, n), r))
    if exact:
        def key(r):
            n = norm(r.get('商品名') or r.get('品名') or '')
            return (r.get('_tier', 2), 0 if _plain(q) in _plain(n) else 1, -len(n))
        exact.sort(key=key)
        return exact[0], src, '货盘收录'
    if soft:
        soft.sort(key=lambda x: (x[0], x[1].get('_tier', 2)))
        return soft[0][1], src, '疑似同款'
    return None

def compare_candidates(names, own=None, profile=None):
    """商家列出 3–5 款，对照公开货盘和（如有）本店缺口，说明更建议优先补哪几款。
    理由只用公开字段；不测算毛利、不引用采购价、不推荐供应商。货盘未收录的不编造。"""
    names = [str(n).strip() for n in (names or []) if str(n).strip()]
    hot, new = load_hot(), load(os.path.join(D, 'new_products.csv'))
    ownbc, ownname = _own_keys(own)
    seasons = (profile or {}).get('季节') or []
    rows = []
    for raw in names:
        hit = _best_match(raw, hot, '热销货盘')
        if not (hit and hit[2] == '货盘收录'):
            hit2 = _best_match(raw, new, '新品清单')
            if hit2 and (not hit or hit2[2] == '货盘收录'):
                hit = hit2
        item = {
            '商家原名': raw,
            '匹配状态': '货盘暂未收录',
            '来源': '',
            '公开品名': '',
            '规格': '',
            '品牌': '',
            '模块': '',
            '板块': '',
            '季节标签': '',
            '超值区': False,
            '参考价展示': NO_PRICE_TEXT,
            '本店情况': '未提供本店清单' if not own else '未上',
            '优先建议': '货盘暂未收录，无法对照，不编造排序',
            '理由': '公开热销货盘和新品清单均未收录相近款，不据此排优先，也不编造公开参考价或相近款。',
        }
        if not hit:
            rows.append(item)
            continue
        r, src, st = hit
        if src == '热销货盘':
            brief = _item_brief(r, src)
        else:
            brief = _item_brief({
                '商品名': r.get('商品名', ''), '规格': r.get('规格', ''), '品牌': r.get('品牌', ''),
                '品类': new_board(r) if '品类' in r else r.get('品类', ''),
                '模块': r.get('品类', ''), '季节标签': '', '超值': False,
                '建议售价': r.get('建议售价', ''), '参考价来源': '',
            }, src)
        in_s = _in_store(
            {'条码': r.get('条码') or r.get('69码', ''), '商品名': r.get('商品名') or r.get('品名', '')},
            ownbc, ownname,
        ) if own else False
        item.update({
            '匹配状态': st,
            '来源': src,
            '公开品名': brief['商品名'],
            '规格': brief['规格'],
            '品牌': brief['品牌'],
            '模块': brief['模块'],
            '板块': brief['板块'],
            '季节标签': brief['季节标签'],
            '超值区': brief['超值'],
            '参考价展示': brief['参考价展示'],
            '本店情况': ('已有' if in_s else '未上') if own else '未提供本店清单',
        })
        reasons = []
        if src == '热销货盘':
            reasons.append('得库公开热销货盘收录款（' + (r.get('模块') or r.get('品类') or '未分类') + '）')
        else:
            reasons.append('得库公开新品清单收录款（' + (brief['板块'] or r.get('品类') or '未分类') + '）')
        if st == '疑似同款':
            reasons.append('与商家所写名称不完全一致，请按公开品名和规格自行核对是否同一款')
        if brief['季节标签']:
            reasons.append('季节标签：' + brief['季节标签'])
        if brief['超值']:
            reasons.append('超值区款')
        if brief['参考价来源']:
            reasons.append('有' + brief['参考价来源'] + '公开参考价')
        if season_hit(brief['季节标签'], seasons) or (not brief['季节标签'] and any(k in brief['商品名'] for s in seasons for k in SEASON.get(s, []))):
            reasons.append('契合当前应季方向')
        if in_s:
            item['优先建议'] = '本店已有，不必作为新补'
            reasons.append('对照本店清单，该款或同条码商品已在售')
        elif st == '货盘收录' and (brief['超值'] or brief['季节标签'] or '契合当前应季方向' in reasons):
            item['优先建议'] = '建议优先补'
        elif st == '货盘收录':
            item['优先建议'] = '可作备选'
        else:
            item['优先建议'] = '疑似同款，请核对后再决定是否补'
        item['理由'] = '；'.join(reasons) + '。比较只用公开货盘字段，不编造未收录信息。'
        rows.append(item)
    note = '建议提供 3–5 款以便对照。' if not (3 <= len(names) <= 5) else ''
    # 优先顺序仅用于展示：建议优先补 > 可作备选 > 疑似 > 已有 > 未收录
    order = {'建议优先补': 0, '可作备选': 1, '疑似同款，请核对后再决定是否补': 2, '本店已有，不必作为新补': 3, '货盘暂未收录，无法对照，不编造排序': 4}
    ranked = sorted(rows, key=lambda x: order.get(x['优先建议'], 9))
    return {
        '候选': rows,
        '建议优先顺序': [x['商家原名'] for x in ranked if x['优先建议'] == '建议优先补']
                        or [x['商家原名'] for x in ranked if x['优先建议'] == '可作备选'],
        '说明': (note + '比较只用公开货盘字段（模块、季节标签、超值区、公开参考价来源）和本店是否已有；没有公开参考价就写暂无，不编造，不承诺补货后的效果。').strip(),
    }


if __name__ == '__main__':
    p = json.load(open(sys.argv[1], encoding='utf-8'))
    own = None
    if len(sys.argv) > 2:
        sys.path.insert(0, os.path.dirname(__file__)); import intake_parse
        own, meta = intake_parse.parse(sys.argv[2], catalog_index())
        print(json.dumps(meta, ensure_ascii=False), file=sys.stderr)
    date = sys.argv[3] if len(sys.argv) > 3 else None   # YYYY-MM-DD，默认今天（Asia/Shanghai）
    json.dump(run(p, own, date), sys.stdout, ensure_ascii=False, indent=1)
