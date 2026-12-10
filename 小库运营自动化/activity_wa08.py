#!/usr/bin/env python3
"""第4表「超值与折扣待执行」WA08·2026-11-09 版：超值单品 / 单品活动折扣 / 现活动价复核 三个区块分开，
「超值单品（申报价）」与「单品活动折扣（折扣）」两个独立列，另加「数据来源」「未达标缺口」「每单限购」「7天调价校验」「额度池」。
定价全部调用 pricing_wa08（八条规则单一实现）。只读本地文件，只出建议，不改线上。"""
from __future__ import annotations
import os, glob, re
import pandas as pd
import pricing_wa08 as PR

SHEET4_COLS = ['区块', '超值单品（申报价）', '单品活动折扣（折扣）', '商品名称', '规格名称', '店内码', '条形码', '板块',
               '原价', '当前活动价', '建议活动价', '折扣', '每单限购', '7天调价校验', '额度池', '数据来源', '未达标缺口',
               '备注', '参考供货价', '成本依据', '参考零售价', '可执行', '原因', '活动ID', '子活动ID']
SHEET4_REQUIRED = ['区块', '超值单品（申报价）', '单品活动折扣（折扣）', '每单限购', '7天调价校验', '额度池', '数据来源', '未达标缺口']
BLOCK_SV, BLOCK_SD, BLOCK_RV = '超值单品', '单品活动折扣', '现活动价复核'
SINGLE_CAP = 1000


def _num(v):
    from nine_sheets import _num as n
    return n(v)


def _code(v):
    return str(v if v is not None else '').strip().removesuffix('.0')


def _zs(z):
    if z is None: return None
    import math
    if z < 1: return f'{z:.4g}折'
    if z < 3: return f'{math.floor(z * 100 + 1e-9) / 100:.2f}折'
    return f'{z:.1f}折'


def load_e8(store_root):
    p = sorted(glob.glob(os.path.join(store_root, 'exports', 'E8_*.xlsx')))
    if not p:
        p = [os.path.join(store_root, 'pipeline_raw', 'products_all.xlsx')]
    d = pd.read_excel(p[0], dtype=str).fillna('')
    d = d.loc[d['售卖状态'].isin(['售卖中', '已下架'])].copy()
    d['_price'] = d['价格'].map(_num)
    d['_disc'] = d['折扣价'].map(_num) if '折扣价' in d else None
    d['_sv'] = d['超值单品价'].map(_num) if '超值单品价' in d else None
    d['_stock'] = d['库存'].map(_num)
    d['_sales'] = d['月售'].map(_num).fillna(0) if '月售' in d else 0
    d['_code'] = d['店内码/货号'].map(_code)
    d['_bar'] = d['条形码(upc/ean等)'].map(_code)
    return d, p[0]


def build_sheet4(store_root, sources, cb, cfg, ongoing=None, review_rows=None):
    """返回 (DataFrame 第4表, stats dict, sv_unlisted DataFrame 本店未上架的超值推荐)。"""
    e8, e8p = load_e8(store_root)
    on_sale = e8.loc[e8['售卖状态'].eq('售卖中')]
    by_bar = {}
    for _, r in on_sale.iterrows():
        for b in re.split(r'[,，;；/\s]+', r['_bar']):
            if re.fullmatch(r'\d{8,14}', b): by_bar.setdefault(b, r)
    # 进行中活动价（7天调价基线）
    cur_act = {}
    if ongoing is not None and len(ongoing) and '活动状态' in ongoing:
        for _, r in ongoing.loc[ongoing['活动状态'].astype(str).eq('生效中')].iterrows():
            p = _num(r.get('活动价'))
            for k in (_code(r.get('UPC')), _code(r.get('SKU码'))):
                if k and p is not None: cur_act[k] = min(p, cur_act.get(k, float('inf')))
    def current_price(r):
        cands = [x for x in (r.get('_sv'), r.get('_disc'), cur_act.get(r['_bar']), cur_act.get(r['_code'])) if x is not None and x > 0]
        return min(cands) if cands else None
    existing_sv = int(e8.loc[e8['售卖状态'].eq('售卖中'), '_sv'].map(lambda x: x is not None and x > 0).sum())
    hot_mod = getattr(cb, 'module_by_bar', {})
    rows = []
    used_codes = set()
    # ---------- 超值单品候选：A3 超值单品报价 ∪ 新货盘超值推荐区×本店在售（条码） ----------
    sv_cands = []
    cv = sources.get('A3_SV')
    if (cfg or {}).get('sv_activity_pick'): cv = None   # 正式口径：本轮超值只推活动区精选
    if cv is not None and len(cv):
        for _, r in cv.iterrows():
            code = _code(r.get('店内码')); bar = _code(r.get('UPC') or r.get('条形码'))
            e = e8.loc[e8['_code'].eq(code)].head(1)
            er = e.iloc[0] if len(e) else None
            sv_cands.append(('A3超值单品报价（本店候选）', er, r.get('商品名称'), r.get('规格名称', ''), code, bar, _num(r.get('原价') or r.get('售价'))))
    sv_unlisted = []
    svd = getattr(cb, 'sv_reco', None)
    pick_conf = (cfg or {}).get('sv_activity_pick')
    pick_stats = None
    from sv_pick_wa08 import first_report_unlisted as _fru, LABEL_519 as _L519
    _first_on = _fru(cfg)   # 5.19：默认关；关时不生成「先上架后报」行
    if pick_conf and svd is not None and _first_on:
        # 2026-11-09 正式口径（Suwa＋小新）：活动区只从推荐区60款按品类名额精选；本店已在售同条码/同品牌同规格已去掉
        from sv_pick_wa08 import pick as _pick
        sel, pick_stats = _pick(svd, e8, pick_conf)
        cv = None; sv_cands = []
        for _, s in sel.iterrows():
            bar = (PR_bars(s.get('69条码')) or [''])[0]
            sv_unlisted.append({'分区': f'超值单品活动区·需先上架（本轮{pick_stats["total"]}款）', '板块': s.get('模块'), '商品名称': s.get('品名'), '规格名称': s.get('规格'),
                                '条形码': bar, '参考供货价': s.get('得库供货价_num'), '参考零售价': s.get('参考零售价_num'), '推荐排序': s.get('推荐排序'),
                                '数据来源': (s.get('_货盘标签') or '小新热销品库v1可用版20261109') + '·超值单品推荐区' + (('；' + s.get('价格标注')) if s.get('价格标注') else '') + (('；' + s.get('推荐排序口径')) if s.get('推荐排序口径') else ''),
                                '原因': f'超值单品活动区推荐（{s.get("模块")}）；本店未在售同条码/同品牌同规格；' + (s.get('_small_why') or '按推荐排序入选'),
                                '待执行动作': '先上架（核实物、资质与供货）；上架后按第4表建议申报价报超值（实际报名须Suwa双确认）'})
            sv_cands.append(('新货盘超值单品推荐区·活动区精选（本店未在售，先上架）', None, s.get('品名'), s.get('规格'), '', bar, None, s.get('模块'), s.get('参考零售价_num')))
        svd = None
    if svd is not None:
        for _, s in svd.iterrows():
            hit = None
            for b in PR_bars(s.get('69条码')) + PR_bars(s.get('备用条码')):
                if b in by_bar: hit = by_bar[b]; break
            if hit is None:
                sv_unlisted.append({'分区': f'超值推荐区·本店未上架（{_L519}）', '板块': s.get('模块'), '商品名称': s.get('品名'), '规格名称': s.get('规格'),
                                    '条形码': s.get('69条码'), '参考供货价': s.get('得库供货价'), '参考零售价': s.get('参考零售价'), '推荐排序': s.get('推荐排序'),
                                    '原因': '新货盘超值单品推荐区商品，本店未在售：5.19 只做采购推荐，不报名、不给申报价', '待执行动作': _L519})
                continue
            if not ((_num(hit.get('库存')) or 0) > 0):
                continue   # 5.19：在售但库存≤0 不设活动
            sv_cands.append(('新货盘超值单品推荐区×本店在售（条码精确）', hit, hit['商品名称'], hit['规格名称'], hit['_code'], hit['_bar'], hit['_price'], s.get('模块')))
    sv_ok = []; mod_count = {}
    for c in sv_cands:
        src, er, name, spec, code, bar, orig = c[:7]
        module = c[7] if len(c) > 7 else hot_mod.get(bar, '')
        if code is not None and code != '' and code in used_codes: continue
        if code: used_codes.add(code)
        if code in ('', None): code = None
        retail = orig if orig is not None else None
        cost, csrc, ref_retail = cb.get(bar, name or '', spec or '')
        if ref_retail is None and len(c) > 8: ref_retail = c[8]
        rsrc = '本店现价'
        if retail is None and ref_retail is not None:
            retail = ref_retail; rsrc = '货盘参考零售价（本店未在售，无本店现价）'
        q = PR.supervalue_quote(retail, cost)
        cur = current_price(er) if er is not None else None
        row = {'区块': BLOCK_SV, '商品名称': name, '规格名称': spec, '店内码': code, '条形码': bar, '板块': module,
               '原价': retail, '当前活动价': cur, '参考供货价': cost, '成本依据': csrc, '参考零售价': ref_retail,
               '数据来源': f'{src}；零售价={rsrc}；定价={q["tier"]}', '额度池': '超值单品池（≤100，与爆品不共用）'}
        if not q['ok']:
            row.update({'建议活动价': None, '折扣': PR.TODO_PRICE if q['note'] == PR.TODO_PRICE else _zs(PR.zhe_value(retail, retail)),
                        '超值单品（申报价）': q['note'], '每单限购': '—', '7天调价校验': '—', '可执行': '否',
                        '原因': ('零售价（本店现价与货盘参考零售价）均缺失：待补价、不报，不套用定价规则' if q['note'] == PR.TODO_PRICE else q['note']),
                        '备注': q['note']})
        else:
            row.update({'建议活动价': q['price'], '折扣': _zs(PR.zhe_value(retail, q['price'])), '超值单品（申报价）': f'¥{q["price"]:g}',
                        '每单限购': PR.purchase_limit(BLOCK_SV, None), '7天调价校验': PR.seven_day_check(cur, q['price']), '可执行': '是',
                        '备注': '；'.join(x for x in (q['note'], '' if cost is not None else '成本价未查到，折扣照做') if x),
                        '原因': '超值单品申报（只改活动价，不改标价；活动不按毛利拦截）；活动期60天、全天、全部用户；实际报名须Suwa双确认'})
            if pick_conf and _first_on:
                lab = PR.SUGGEST_LABEL
                row.update({'超值单品（申报价）': f'¥{q["price"]:g}（{lab}）', '可执行': '先上架后报（建议）',
                            '7天调价校验': '新上架首次报名：无调价基线；上架后报名前在平台核近7天调价',
                            '数据来源': row['数据来源'] + ('；零售价区间定价按默认方案（见缺口表）' if PR.uses_default_tier(q) else ''),
                            '原因': f'超值单品活动区推荐（本轮{pick_stats["total"]}款）：本店未在售，先上架（见第3表）再按建议申报价报名；只改活动价不改标价，活动不按毛利拦截，允许负毛利引流；{lab}；实际报名须Suwa双确认'})
            sv_ok.append(row); mod_count[module] = mod_count.get(module, 0) + 1
        rows.append(row)
    # ⑤ 超值池额度（与爆品独立）
    room = max(PR.SV_CAP - existing_sv, 0)
    for i, r in enumerate([r for r in rows if r['区块'] == BLOCK_SV and r['可执行'] == '是']):
        if i >= room:
            r['可执行'] = '否'; r['原因'] = f'超值单品池已满（现有{existing_sv}+本次超出上限{PR.SV_CAP}）：本轮不报；爆品额度不挪用'
    n_sv = sum(1 for r in rows if r['区块'] == BLOCK_SV and (r['可执行'] == '是' or str(r['可执行']).startswith('先上架后报')))
    # ---------- 单品活动折扣（只用本店真实在售、未在活动/超值/滞销中的商品；不硬凑） ----------
    slow_codes = set()
    s = sources.get('slow')
    if s is not None and '店内码' in s: slow_codes = {_code(x) for x in s['店内码']}
    act_keys = set(cur_act)
    pool = on_sale.loc[on_sale['_price'].map(lambda x: x is not None and x > 0.011) & on_sale['_stock'].map(lambda x: x is not None and x > 0)
                       & on_sale['_disc'].map(lambda x: x is None) & on_sale['_sv'].map(lambda x: x is None)
                       & ~on_sale['_code'].isin(used_codes | slow_codes) & ~on_sale['_bar'].isin(act_keys) & ~on_sale['_code'].isin(act_keys)].copy()
    pool = pool.sort_values(['_sales', '_price'], ascending=[False, False], kind='stable').drop_duplicates('_code')
    sd_rows = []; reclass = []
    pallet = getattr(cb, 'pallet_discount', lambda *a: None)
    for _, er in pool.iterrows():
        if len(sd_rows) >= SINGLE_CAP: break
        bar, code = er['_bar'], er['_code']
        cost, csrc, ref_retail = cb.get(bar, er['商品名称'], er['规格名称'])
        d = PR.single_discount(er['_price'], pallet(bar))
        base = {'商品名称': er['商品名称'], '规格名称': er['规格名称'], '店内码': code, '条形码': bar, '板块': hot_mod.get(bar, ''),
                '原价': er['_price'], '当前活动价': None, '参考供货价': cost, '成本依据': csrc, '参考零售价': ref_retail}
        if d['kind'] == BLOCK_SV:       # ② <3折 自动归超值
            q = PR.supervalue_quote(er['_price'], cost)
            row = dict(base, 区块=BLOCK_SV, 建议活动价=q['price'], 折扣=_zs(PR.zhe_value(er['_price'], q['price'])),
                       **{'超值单品（申报价）': f'¥{q["price"]:g}', '单品活动折扣（折扣）': None, '每单限购': PR.purchase_limit(BLOCK_SV, None),
                          '7天调价校验': PR.seven_day_check(None, q['price']), '额度池': '超值单品池（≤100，与爆品不共用）',
                          '数据来源': f'{d["source"]}；{d["note"]}；定价={q["tier"]}', '可执行': '是' if n_sv < room else '否',
                          '备注': '；'.join(x for x in (q['note'], '' if cost is not None else '成本价未查到，折扣照做') if x),
                          '原因': '单品折扣参考货盘折扣<3折，平台会归爆品/超值：自动归类超值单品（不计入单品折扣）；实际报名须Suwa双确认'})
            if row['可执行'] == '是': n_sv += 1
            reclass.append(row); continue
        z = d['zhe']
        sd_rows.append(dict(base, 区块=BLOCK_SD, 建议活动价=d['price'], 折扣=_zs(PR.zhe_value(er['_price'], d['price'])),
                            **{'超值单品（申报价）': None, '单品活动折扣（折扣）': _zs(z), '每单限购': PR.purchase_limit(BLOCK_SD, z),
                               '7天调价校验': PR.seven_day_check(None, d['price']), '额度池': '单品折扣（不计入超值/爆品池）',
                               '数据来源': d['source'], '可执行': '是', '备注': '' if cost is not None else '成本价未查到，折扣照做',
                               '原因': '单品活动折扣建议（本店在售有库存、未在活动中；只改活动价不改标价）；实际报名须Suwa双确认'}))
    rows.extend(reclass)
    sv_mod = {}
    for r in rows:
        if r['区块'] == BLOCK_SV and r['可执行'] == '是': sv_mod[r.get('板块') or ''] = sv_mod.get(r.get('板块') or '', 0) + 1
    sv_gap = PR.gap_text(BLOCK_SV, n_sv, existing_sv, sv_mod)
    existing_sd = int(on_sale['_disc'].map(lambda x: x is not None and x > 0).sum())
    sd_gap = PR.gap_text(BLOCK_SD, len(sd_rows), existing_sd)
    if pick_stats:
        pk = pick_stats['picked']; qq = pick_stats['quota']
        sv_gap = (f'本轮活动区推荐{pick_stats["total"]}/{sum(qq.values())}款（' + '、'.join(f'{k}{pk.get(k,0)}/{v}' for k, v in qq.items()) + '）；'
                  + ('各品类名额已满' if not pick_stats['gaps'] else '缺' + '、'.join(f'{k}{v}' for k, v in pick_stats['gaps'].items()) + '，不跨品类补位')
                  + f'；本店现有超值{existing_sv}款；池上限{PR.SV_CAP}，与爆品不共用')
    for r in rows:
        if r['区块'] == BLOCK_SV: r['未达标缺口'] = sv_gap
    for r in sd_rows: r['未达标缺口'] = sd_gap
    if not any(r['区块'] == BLOCK_SV for r in rows):
        sv_gap_note = sv_gap
    else:
        sv_gap_note = None
    review = []
    for r in (review_rows or []):
        z = PR.zhe_value(_num(r.get('原价')), _num(r.get('建议活动价')))
        rr = dict(r); rr['区块'] = BLOCK_RV
        rr['超值单品（申报价）'] = None; rr['单品活动折扣（折扣）'] = None
        rr['每单限购'] = PR.purchase_limit(BLOCK_SD, z) if z is not None and z >= 3 else PR.purchase_limit(BLOCK_SV, None)
        rr['7天调价校验'] = PR.seven_day_check(_num(r.get('当前活动价')), _num(r.get('建议活动价'))) if _num(r.get('建议活动价')) is not None else '—'
        rr['额度池'] = '已在进行中活动（不新增名额）'
        rr['数据来源'] = 'A1进行中活动明细×E8当前价' + ('；建议价与折扣为建议，待Suwa定；7天校验口径按默认方案，待确认' if (cfg or {}).get('sv_activity_pick') else '')
        rr['未达标缺口'] = '—（复核现活动价，不计入新增数量）'
        review.append(rr)
    out = pd.DataFrame(rows + sd_rows + review)
    for c in SHEET4_COLS:
        if c not in out: out[c] = None
    extra = [c for c in out.columns if c not in SHEET4_COLS]
    out = out[SHEET4_COLS + extra]
    stats = {'existing_sv_e8': existing_sv, 'sv_new_ok': n_sv, 'sv_rows': sum(1 for r in rows if r['区块'] == BLOCK_SV),
             'sv_todo_price': sum(1 for r in rows if r['区块'] == BLOCK_SV and r.get('折扣') == PR.TODO_PRICE),
             'sv_reclassified_from_single': len(reclass), 'single_rows': len(sd_rows), 'existing_discount_e8': existing_sd, 'single_pool': int(len(pool)),
             'sv_gap': sv_gap, 'single_gap': sd_gap, 'sv_unlisted': len(sv_unlisted), 'sv_module': sv_mod,
             'sv_pick': pick_stats,
             'baopin_pool': '爆品池独立计数；本轮A1进行中活动仅招商神价，未单独采集爆品活动数', 'e8': e8p}
    return out, stats, pd.DataFrame(sv_unlisted)


def PR_bars(v):
    from hotdb_v1 import bars
    return bars(v)
