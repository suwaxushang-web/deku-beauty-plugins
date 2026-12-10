#!/usr/bin/env python3
"""WA08·2026-11-09 落地 Suwa 2026-11-08 八条超值单品／单品折扣定价规则（活动优化规则_全店通用_WA08 第9板块）。
纯函数，nine_sheets 与门禁/测试共用，避免口径分叉。只算建议价，不报名、不改线上；实际报名仍须 Suwa 双确认。

① 超值单品：采购价 5–10 元（含端点）的超值候选，按零售价 <3 折申报（取严格低于 3 折的最高价：零售价×0.3 向下取到分再减 0.01），
   导出备注「会产生负毛利」。其余超值候选沿用 t268u 现行分档：零售价≤5 元报 0.01；5< 零售价≤10 同①取 <3 折；零售价>10 报 2.5 折。
   （活动价低于采购价时同样加注「会产生负毛利」。）
② 单品折扣参考货盘折扣若算出 <3 折：自动归类为超值单品（按①定价、计入超值名额），不进单品折扣。
③ 定价缺失：零售价（先本店现价，后货盘参考零售价）缺失 → 「待补价、不报」，不硬套公式；采购价缺失不阻断（成本价未查到，折扣照做），
   但①的“采购价5–10”判定需要采购价，缺采购价时按零售价区间定价并写明。
④ 单品折扣不硬凑数量：目标 400/600/1000 只做「未达标缺口」提醒，不造候选。
⑤ 爆品与超值不共用额度：两个池各自计数（各 ≤100）。
⑥ 7 天调价 ≤30% 拆轮校验：已有进行中活动价的商品，新建议价较当前活动价降幅 >30% 时拆轮（每轮 ≤30%，间隔 7 天）；
   首次报名（无进行中活动价）写明「无7天内调价基线，执行前核平台调价记录」。
⑦ 单品折扣 >5 折不限购（批量表填 -1）；≤5 折（含 5 折）每单限购 1 件。超值单品每单限购 1 件（平台规则）。
⑧ 单品折扣数量目标 400/600/1000 不进看板评分（超值单品数 20/50/100 评分不动）——本模块不输出任何评分。
"""
from __future__ import annotations
import math

SV_CAP = 100          # 超值单品池上限
BAOPIN_CAP = 100      # 爆品池上限（独立）
SINGLE_TARGETS = (400, 600, 1000)
SV_TARGETS = (20, 50, 100)
NEG_MARGIN = '会产生负毛利'
TODO_PRICE = '待补价、不报'


def floor2(x):
    return math.floor(round(x * 100, 6)) / 100


def below3(retail):
    """严格低于 3 折的最高价（分）。"""
    p = floor2(retail * 0.3)
    if p >= retail * 0.3 - 1e-9:
        p = round(p - 0.01, 2)
    return max(p, 0.01)


def zhe_value(orig, act):
    if not orig or orig <= 0 or act is None: return None
    return act / orig * 10


def supervalue_quote(retail, cost):
    """返回 dict(price, tier, note, ok)。retail=本店现价优先/货盘参考零售价兜底。"""
    if retail is None or retail <= 0:
        return {'price': None, 'tier': '缺零售价', 'note': TODO_PRICE, 'ok': False}
    if retail <= 0.011:
        return {'price': retail, 'tier': '福利价', 'note': '福利价（≤¥0.01）勿动，不报超值', 'ok': False}
    notes = []
    if cost is not None and 5 <= cost <= 10:
        price = below3(retail); tier = '①采购价5–10元·零售价<3折'; notes.append(NEG_MARGIN)
    elif retail <= 5:
        price = 0.01; tier = '零售价≤5元·报0.01'
    elif retail <= 10:
        price = below3(retail); tier = '5<零售价≤10·零售价<3折'
    else:
        price = round(retail * 0.25, 2); tier = '零售价>10元·2.5折'
    if cost is None and not (retail <= 5):
        tier += '（缺采购价，按零售价区间定价）'
    if cost is not None and price < cost and NEG_MARGIN not in notes:
        notes.append(NEG_MARGIN)
    if price <= 0: price = 0.01
    return {'price': round(price, 2), 'tier': tier, 'note': '；'.join(notes), 'ok': True}


def single_discount(retail, pallet_zhe=None):
    """单品折扣：先参考货盘折扣（得库/国贸），无则系统设定（零售价≥100→9.5折，<100→9折）。
    返回 dict(kind, price, zhe, source, note, ok)；kind='超值单品' 表示按②改归超值。"""
    if retail is None or retail <= 0:
        return {'kind': '单品活动折扣', 'price': None, 'zhe': None, 'source': '—', 'note': TODO_PRICE, 'ok': False}
    if pallet_zhe is not None and pallet_zhe > 0:
        if pallet_zhe < 3:
            return {'kind': '超值单品', 'price': None, 'zhe': pallet_zhe, 'source': '参考货盘折扣（得库/国贸）',
                    'note': f'货盘折扣{pallet_zhe:.2f}折<3折，平台会归爆品/超值→自动归类超值单品', 'ok': True}
        z = min(pallet_zhe, 9.99)
        return {'kind': '单品活动折扣', 'price': round(retail * z / 10, 2), 'zhe': z, 'source': '参考货盘折扣（得库/国贸）', 'note': '', 'ok': True}
    z = 9.5 if retail >= 100 else 9.0
    return {'kind': '单品活动折扣', 'price': round(retail * z / 10, 2), 'zhe': z,
            'source': '系统设定（无货盘折扣数据：零售价≥100元9.5折／<100元9折）', 'note': '', 'ok': True}


def purchase_limit(kind, zhe):
    if kind == '超值单品':
        return '每单限购1件（超值单品平台规则）'
    if zhe is None:
        return '—'
    return '每单限购1件（≤5折含5折）' if round(zhe, 2) <= 5.0 else '不限购（批量表填-1，>5折）'


def split_rounds(current, target, max_drop=0.30):
    """返回 (need_split, rounds[list of prices])。current=当前进行中活动价；每轮价≥上一轮×0.7（向上取分）。"""
    if current is None or target is None or current <= 0:
        return False, []
    if target >= current * (1 - max_drop) - 1e-9:
        return False, [round(target, 2)]
    rounds = []; p = current
    while p * (1 - max_drop) > target + 1e-9 and len(rounds) < 60:
        nxt = math.ceil(round(p * (1 - max_drop) * 100, 6)) / 100
        if nxt >= p: break
        rounds.append(nxt); p = nxt
    rounds.append(round(target, 2))
    return True, rounds


def seven_day_check(current_activity_price, target):
    if current_activity_price is None:
        return '首次报名：无进行中活动价基线，7天内调价记录未单独采集；执行前在平台核近7天调价'
    need, r = split_rounds(current_activity_price, target)
    if not need:
        return f'较当前活动价¥{current_activity_price:g}降幅≤30%，可一轮执行'
    drop = 1 - target / current_activity_price
    seq = '→'.join(f'¥{x:g}' for x in r) if len(r) <= 6 else '→'.join(f'¥{x:g}' for x in r[:3]) + f'→…→¥{r[-1]:g}'
    return f'平台限制·拆轮：较当前活动价¥{current_activity_price:g}降{drop:.0%}>30%，分{len(r)}轮（每轮≤30%，间隔7天）：{seq}'


def gap_text(kind, count, existing=0, module_counts=None):
    if kind == '超值单品':
        total = count + existing
        parts = [f'超值单品 现有{existing}+本次可报{count}={total}款（池上限{SV_CAP}，与爆品不共用）']
        lo, mid, hi = SV_TARGETS
        if total < lo: parts.append(f'低于最低{lo}款，差{lo-total}（看板标红·待补超值池）')
        elif total < mid: parts.append(f'未达正常{mid}款，差{mid-total}')
        elif total < hi: parts.append(f'未达目标{hi}款，差{hi-total}')
        else: parts.append('已达目标100')
        if module_counts is not None:
            from hotdb_v1 import SV_STRUCTURE, quota
            q = quota(SV_CAP, SV_STRUCTURE)
            parts.append('活动区50/30/20对照：' + '、'.join(f'{k}{module_counts.get(k,0)}/{q[k]}' for k in q) + '（不跨板块补位）')
        return '；'.join(parts)
    lo, mid, hi = SINGLE_TARGETS
    total = count + (existing or 0)
    s = f'单品活动折扣 现有{existing or 0}（E8已有折扣价，含各类折扣活动）+本次{count}={total}款'
    if total < lo: s += f'；低于最低{lo}，差{lo-total}'
    elif total < mid: s += f'；未达正常{mid}，差{mid-total}'
    elif total < hi: s += f'；未达目标{hi}，差{hi-total}'
    else: s += '；已达目标1000'
    return s + '（只提醒，不硬凑；不进看板评分）'


SUGGEST_LABEL = '建议，待Suwa定'
DEFAULT_TIERS = ('零售价≤5元·报0.01', '5<零售价≤10·零售价<3折', '零售价>10元·2.5折')


def uses_default_tier(q):
    """零售价区间定价（t268u 默认方案；t284s1296 未答）是否被用到。①采购价5–10元条是已生效八条之一，不算默认方案。"""
    return any(str(q.get('tier', '')).startswith(t) for t in DEFAULT_TIERS)
