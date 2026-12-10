#!/usr/bin/env python3
"""店铺诊断综合评分（WA07 4.10／5.13；只读、只算分，不触发任何线上操作）。
用法: python3 store_score.py inputs.json [> result.json]
输入可写 "huopan_result": "货盘评分结果.json"（score_wa07.py 输出），自动取总分与库存健康。
输入为已采集的只读数（见 taian_inputs_20261104.json 示例）；缺的项填 null → 该项不计分、按权重重分配。
所有上下限、权重为默认值，待 Suwa 调整（WA07_待拍板清单）；仅供内部看板，加盟商版不得出现权重/阈值/公式（5.6）。"""
import json, os, sys

def L(x, lo, hi, full):
    """区间线性：x 在 lo 得 0、在 hi 得满分；lo>hi 表示越小越好；超出取端点。"""
    if x is None: return None
    t = (x - lo) / (hi - lo)
    return full * max(0.0, min(1.0, t))

GRADES = [(90, 'S'), (80, 'A'), (70, 'B'), (60, 'C'), (0, 'D')]
ORDER = 'SABCD'
def grade(s): return next(g for lim, g in GRADES if s >= lim)

def tiers_value_items(n):
    if n is None: return None
    pts = [(0, 0), (20, 1), (50, 1.5), (100, 2)]          # <20 得 0；20/50/100 档间线性
    if n < 20: return 0.0
    if n >= 100: return 2.0
    for (a, sa), (b, sb) in zip(pts[1:], pts[2:]):
        if a <= n < b: return sa + (sb - sa) * (n - a) / (b - a)

def zero_stock_pts(z):
    if z is None: return None
    if z <= .05: return 8.0
    if z <= .10: return 8 - 4 * (z - .05) / .05
    if z <= .20: return 4 - 4 * (z - .10) / .10
    return 0.0

def run(i):
    D = {}
    if i.get('huopan_result'):
        hp = i['huopan_result']
        if not os.path.isabs(hp): hp = os.path.join(i.get('_base_dir', '.'), hp)  # 相对路径按输入 json 所在目录
        hr = json.load(open(hp, encoding='utf-8'))
        i = dict(i, huopan_total=hr['总分'], huopan_stock_health=hr['维度']['库存健康']['得分'])
    # 1 经营规模与增长（10）
    D['经营规模与增长'] = (10, {'日均有效单': L(i.get('daily_orders'), 0, 20, 5),
                         '营业额环比': L(i.get('revenue_mom'), -.20, .20, 5)})
    # 2 流量转化（15）：有同行用同行比，无同行用绝对值且封顶 80%
    peer = i.get('peer_exp_to_order') and i.get('peer_enter_to_order')
    if peer:
        a = L(i['exp_to_order'] / i['peer_exp_to_order'], .3, 1.0, 10)
        b = L(i['enter_to_order'] / i['peer_enter_to_order'], .3, 1.0, 5)
        cap = 1.0
    else:
        a = L(i.get('exp_to_order'), .01, .05, 10); b = L(i.get('enter_to_order'), .10, .30, 5); cap = .8
    D['流量转化'] = (15, {'曝光→下单': None if a is None else a * cap, '入店→下单': None if b is None else b * cap})
    # 3 货盘（15）＝（货盘总分－库存健康）÷90×15
    hp = None
    if i.get('huopan_total') is not None:
        hp = (i['huopan_total'] - (i.get('huopan_stock_health') or 0)) / 90 * 15
    D['货盘'] = (15, {'货盘评分折算': hp})
    # 4 库存与商品质量（15）
    D['库存与商品质量'] = (15, {'0库存占比': zero_stock_pts(i.get('zero_stock_rate')),
                          '低质率': L(i.get('low_quality_rate'), .10, .01, 3),
                          '条码填写率': L(i.get('barcode_fill_rate'), .30, .90, 2),
                          '影响流量占比': L(i.get('traffic_affected_rate'), .05, .005, 2)})
    # 5 体验分与履约（20）
    h = i.get('open_hours')
    hrs = None if h is None else (2.0 if h >= 16 else (0.0 if h < 12 else 2 * (h - 12) / 4))
    D['体验分与履约'] = (20, {'体验分': L(i.get('exp_score'), 40, 90, 12),
                         '商品评价分': L(i.get('review_score'), 3.5, 4.8, 3),
                         '取消率': L(i.get('cancel_rate'), .08, .02, 3), '营业时长': hrs})
    # 6 营销效率（10）
    D['营销效率'] = (10, {'补贴率': L(i.get('subsidy_rate'), .35, .15, 5),
                       '必报报名率': None if i.get('must_report_rate') is None else 3 * i['must_report_rate'],
                       '超值单品数': tiers_value_items(i.get('value_items'))})
    # 7 推广健康（8）
    bal, spend, auto = i.get('promo_balance'), i.get('promo_daily_spend'), i.get('promo_auto_recharge')
    if bal is None: p1 = None
    elif auto or (spend and bal >= 3 * spend): p1 = 3.0
    elif spend and bal < spend: p1 = 0.0
    else: p1 = 1.5
    ps = i.get('promo_share')
    p2 = None if ps is None else (2.0 if .01 <= ps <= .05 else (0.0 if ps == 0 or ps > .08 else (2 * ps / .01 if ps < .01 else 2 * (.08 - ps) / .03)))
    z = i.get('zero_stock_rate')
    D['推广健康'] = (8, {'余额与断投风险': p1, '推广费占比': p2, '0库存开投门槛': None if z is None else (3.0 if z <= .20 else 0.0)})
    # 8 合规与资质（7）
    q = i.get('qualification')   # ok / reminder / expired
    D['合规与资质'] = (7, {'无法售卖件数': L(i.get('unsellable'), 10, 0, 3),
                       '门店违规待处理': None if i.get('violations') is None else (2.0 if i['violations'] == 0 else 0.0),
                       '资质状态': None if q is None else {'ok': 2.0, 'reminder': 1.0, 'expired': 0.0}[q]})
    # 汇总：缺项不计分、按权重重分配
    WMAP = {'经营规模与增长': {'日均有效单': 5, '营业额环比': 5}, '流量转化': {'曝光→下单': 10, '入店→下单': 5}, '货盘': {'货盘评分折算': 15},
            '库存与商品质量': {'0库存占比': 8, '低质率': 3, '条码填写率': 2, '影响流量占比': 2},
            '体验分与履约': {'体验分': 12, '商品评价分': 3, '取消率': 3, '营业时长': 2},
            '营销效率': {'补贴率': 5, '必报报名率': 3, '超值单品数': 2}, '推广健康': {'余额与断投风险': 3, '推广费占比': 2, '0库存开投门槛': 3},
            '合规与资质': {'无法售卖件数': 3, '门店违规待处理': 2, '资质状态': 2}}
    dims, got, avail, missing = {}, 0.0, 0.0, []
    for k, (full, items) in D.items():
        s = sum(v for v in items.values() if v is not None)
        a = sum(WMAP[k][n] for n, v in items.items() if v is not None)
        missing += [f'{k}·{n}' for n, v in items.items() if v is None]
        dims[k] = {'得分': round(s, 1), '可得满分': a, '满分': full, '得分率': round(100 * s / a) if a else None,
                   '分项': {n: (None if v is None else round(v, 2)) for n, v in items.items()}}
        got += round(s, 1); avail += a   # 用展示的维度分（1 位小数）汇总，保证卡片上各维度相加对得上
    completeness = avail / 100
    total = round(got / avail * 100, 1) if avail else None
    # 封顶 V1–V8
    caps = []
    u = i.get('unsellable') or 0
    if u >= 10: caps.append(('V1', 'C', f'平台判定无法售卖 {u} 个商品'))
    elif u > 0: caps.append(('V1', 'B', f'平台判定无法售卖 {u} 个商品'))
    if z is not None and z > .20: caps.append(('V2', 'C', f'库存为0占比 {z:.1%}'))
    elif z is not None and z > .10: caps.append(('V2', 'B', f'库存为0占比 {z:.1%}'))
    es = i.get('exp_score')
    if es is not None and es <= 40: caps.append(('V3', 'C', f'体验分 {es}'))
    if p1 == 0.0: caps.append(('V4', 'B', '推广余额不足 1 天消耗且未开自动充值'))
    if q == 'expired': caps.append(('V5', 'C', '资质过期'))
    if i.get('store_closed'): caps.append(('V5', 'D', '平台置休或下线'))
    if i.get('class13_untreated'): caps.append(('V6', 'C', '在售命中禁限售／三类医疗器械未处理'))
    if (i.get('violations') or 0) > 0: caps.append(('V7', 'B', '门店违规待处理'))
    g = grade(total) if total is not None else None
    final = g
    for c in caps:
        if final and ORDER.index(c[1]) > ORDER.index(final): final = c[1]
    if completeness < .70: final = None   # V8 只出参考分
    return {'口径版本': 'WA07 店铺综合评分（权重与上下限为默认值，待 Suwa 调整）', '总分': total, '原始等级': g, '等级': final,
            '已得分': round(got, 1), '可得满分': avail, '数据完整度': round(completeness, 2), '缺数项（不计分）': missing,
            '封顶': [{'规则': a, '最高': b, '原因': c} for a, b, c in caps], '维度': dims}

if __name__ == '__main__':
    _i = json.load(open(sys.argv[1], encoding='utf-8')); _i['_base_dir'] = os.path.dirname(os.path.abspath(sys.argv[1]))
    print(json.dumps(run(_i), ensure_ascii=False, indent=1))
