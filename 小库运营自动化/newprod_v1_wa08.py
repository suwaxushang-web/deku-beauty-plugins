#!/usr/bin/env python3
"""WA08·2026-11-09 v2（Suwa pt294u）：新品推荐改为「小新热销品库v1可用版里能用、本店未卖的品」，超值单品区优先，把超值数量堆上去。
cfg['newprod']['round_status']='v1货盘新品推荐'；cfg['sv_activity_pick'] 定活动报名20款（10/6/4）与筛选条件。
- 超值单品区：推荐区60款（＋小新补的超值款文件，cfg['newprod_v1']['extra_sv_files']，须同表结构）中所有符合条件者：
  采购价≤20；不含服饰/成人/其他；去掉本店在售同条码、同品牌同规格；同品牌每店≤2规格（含活动20款）。活动20款排最前并标「本轮先报」。
- 常规补充：supplement_wa08（40/20/15/10/5/5/3/1/1；其他不推），排在超值之后，与超值不重复。
- 新品覆盖：按本次真实推荐池重算（相关新品＝推荐池去重前：超值推荐区合格款＋常规补充；已有＝本店已在售被去掉的款）。
不用小新未确认的秋冬候选。只建议，不报名、不改线上。"""
from __future__ import annotations
import html, json, re
from pathlib import Path
import pandas as pd
import hotdb_v1 as H
import pricing_wa08 as PR
from supplement_wa08 import _n, _brand
import brand_block_wa08 as _BB
import sv_pick_wa08 as SP

MODE = 'v1货盘新品推荐'
P_SV = '新品推荐·超值单品区'
P_SUP = '新品推荐·常规补充'
P_NEW = '新品推荐·新品可用'
UNKNOWN_BRANDS = {'待查', '', 'nan', 'none', '其他品牌'}


def on(cfg):
    return (cfg.get('newprod') or {}).get('round_status') == MODE


def sv_source(cfg):
    hot = cfg.get('hot_db') or H.V1_DEFAULT
    d = H.load_supervalue(hot); d['_来源文件'] = Path(hot).name
    for f in (cfg.get('newprod_v1') or {}).get('extra_sv_files') or []:
        x = H.load_supervalue(f); x['_来源文件'] = Path(f).name; d = pd.concat([d, x], ignore_index=True)
    d = d.drop_duplicates(subset=['69条码'], keep='first')
    return d


def eligible(cfg, e8):
    conf = dict(cfg.get('sv_activity_pick') or {})
    svd = sv_source(cfg)
    act, ast = SP.pick(svd, e8, conf)
    if not SP.first_report_unlisted(cfg): act = act.iloc[0:0]   # 5.19：店里没有的不先报，全部仅采购推荐
    act_bars = {b for v in act.get('69条码', []) for b in H.bars(v)}
    big = dict(conf); big['quota'] = {m: 10 ** 6 for m in (conf.get('quota') or {'个护家清': 1, '彩妆护肤': 1, '日用百货': 1})}
    # 全量合格（不设名额）；同品牌≤2 从活动20款起累计
    allp, est = SP.pick(svd, e8, big)
    rows = []; brand_n = {}
    for _, r in act.iterrows():
        bn = _brand(r.get('规范品牌') or r.get('品牌')); brand_n[bn] = brand_n.get(bn, 0) + 1
        rows.append(dict(r, 本轮先报='是'))
    cap = int(conf.get('brand_max', 2)); brand_drop = 0
    for _, r in allp.iterrows():
        if any(b in act_bars for b in H.bars(r.get('69条码'))): continue
        bn = _brand(r.get('规范品牌') or r.get('品牌'))
        if brand_n.get(bn, 0) >= cap: brand_drop += 1; continue
        brand_n[bn] = brand_n.get(bn, 0) + 1
        rows.append(dict(r, 本轮先报='否'))
    out = pd.DataFrame(rows)
    st = {'source_rows': int(len(svd)), 'source_files': sorted(svd['_来源文件'].unique().tolist()),
          'eligible': int(len(out)), 'activity': int((out['本轮先报'] == '是').sum()) if len(out) else 0,
          'by_module': out['模块'].value_counts().to_dict() if len(out) else {},
          'dropped': est['dropped'], 'brand_cap_drop_extra': brand_drop, 'in_store_removed': est['dropped'].get('本店已在售同条码', 0) + est['dropped'].get('本店已在售同品牌同规格', 0)}
    return out, st


def eligible_barcodes(cfg, e8):
    out, _ = eligible(cfg, e8)
    return {b for v in out.get('69条码', []) for b in H.bars(v)}


def _newprod_source(cfg):
    fs = (cfg.get('newprod_v1') or {}).get('newprod_files') or []
    parts = []
    for f in fs:
        x = H._read_block(f, '新品可用'); x['_来源文件'] = Path(f).name; parts.append(x)
    if not parts: return pd.DataFrame()
    d = pd.concat(parts, ignore_index=True)
    d = d.loc[d['参考零售价_num'].map(lambda v: v is not None and v > 0)]
    return d.drop_duplicates(subset=['商品ID']).reset_index(drop=True)


def _is_unknown(bn):
    return str(bn or '').strip().lower() in UNKNOWN_BRANDS


def new_items(cfg, e8):
    """小新「新品可用」：去本店在售（条码/同品牌同规格/品名相似）→ 同品牌≤2（与超值单品区累计；品牌待查不计品牌、单列提示）。"""
    import difflib
    src = _newprod_source(cfg)
    st = {'source_rows': int(len(src)), 'source_module': src['模块'].value_counts().to_dict() if len(src) else {},
          'dropped': {'进口一二线美妆品牌（t323）': 0, '本店已在售同条码': 0, '本店已在售同品牌同规格/相似品名': 0, '同品牌超2规格': 0, '与超值单品区重复': 0}, 'brand_unknown': 0}
    if not len(src): return pd.DataFrame(), st
    sv, _ = eligible(cfg, e8)
    brand_n = {}; sv_names = []
    for _, r in sv.iterrows():
        bn = _brand(r.get('规范品牌') or r.get('品牌')); brand_n[bn] = brand_n.get(bn, 0) + 1; sv_names.append(_n(r.get('品名')))
    sv_bars = {b for v in sv.get('69条码', []) for b in H.bars(v)}
    bars, texts = SP._store_on_sale(e8)
    cap = int((cfg.get('sv_activity_pick') or {}).get('brand_max', 2))
    rows = []
    for _, r in src.iterrows():
        bn = _brand(r.get('品牌')); nm = _n(r.get('品名')); sp = _n(r.get('规格')); rb = H.bars(r.get('69条码')) + H.bars(r.get('备用条码'))
        if _BB.row_hit(r): st['dropped']['进口一二线美妆品牌（t323）'] += 1; continue  # WA08 5.9 Suwa t323
        if any(b in bars for b in rb): st['dropped']['本店已在售同条码'] += 1; continue
        if any(b in sv_bars for b in rb) or any(difflib.SequenceMatcher(None, nm, x).ratio() >= 0.8 for x in sv_names): st['dropped']['与超值单品区重复'] += 1; continue
        unk = _is_unknown(r.get('品牌'))
        if (not unk and bn and any(bn in t and ((sp and sp in (s_ or '')) or difflib.SequenceMatcher(None, nm, t).ratio() >= 0.6) for t, s_ in texts)) or \
           (unk and any(difflib.SequenceMatcher(None, nm, t).ratio() >= 0.75 for t, _ in texts)):
            st['dropped']['本店已在售同品牌同规格/相似品名'] += 1; continue
        if not unk:
            if brand_n.get(bn, 0) >= cap: st['dropped']['同品牌超2规格'] += 1; continue
            brand_n[bn] = brand_n.get(bn, 0) + 1
        else:
            st['brand_unknown'] += 1
        rows.append(r)
    out = pd.DataFrame(rows)
    st['kept'] = int(len(out)); st['by_module'] = out['模块'].value_counts().to_dict() if len(out) else {}
    return out, st


def np_rows(cfg, e8):
    out, st = new_items(cfg, e8)
    rows = []
    for _, r in out.iterrows():
        unk = _is_unknown(r.get('品牌'))
        rows.append({'分区': P_NEW, '新品类别': '新品可用（小新）', '本轮先报超值': '否：新品先上架',
                     '板块': r.get('模块'), '商品名称': r.get('品名'), '规格名称': r.get('规格'), '品牌': r.get('品牌'),
                     '条形码': (H.bars(r.get('69条码')) or [''])[0] or '无码待编', '参考供货价': r.get('得库供货价_num'), '参考零售价': r.get('参考零售价_num'),
                     '备注': '；'.join(x for x in (('品牌待查，同品牌规格数无法核' if unk else ''), str(r.get('零售价备注') or '') if str(r.get('零售价备注') or '') not in ('nan', 'None') else '') if x),
                     '数据来源': f'小新「{Path(str(r.get("_来源文件") or "新品文件")).stem}」·新品可用（{r.get("供货价来源")}）；参考零售价为货盘参考值（价格为建议，待Suwa定）',
                     '原因': '小新新品可用款（采购价与参考零售价齐）；本店未在售；同品牌≤2规格（与超值单品区累计）',
                     '待执行动作': '先上架作新品；上架前核实物、资质（3C/玩具等按执照提醒）与供货；只建议，未改线上'})
    return pd.DataFrame(rows), st


def supplement_excludes(cfg, e8):
    bars = eligible_barcodes(cfg, e8)
    out, _ = new_items(cfg, e8)
    names = [_n(x) for x in out.get('品名', [])]
    for v in out.get('69条码', []): bars.update(H.bars(v))
    return bars, names


def sv_rows(cfg, e8):
    out, st = eligible(cfg, e8)
    rows = []
    for _, r in out.iterrows():
        retail = r.get('参考零售价_num'); cost = r.get('得库供货价_num')
        q = PR.supervalue_quote(retail, cost)
        price = f'¥{q["price"]:g}（{PR.SUGGEST_LABEL}）' if q['ok'] else q['note']
        first = r['本轮先报'] == '是'
        if not SP.first_report_unlisted(cfg):
            price = f'{SP.LABEL_519}（参考价¥{q["price"]:g}，{PR.SUGGEST_LABEL}）' if q['ok'] else f'{SP.LABEL_519}（{q["note"]}）'
        rows.append({'分区': P_SV, '新品类别': '超值单品区', '本轮先报超值': '是：本轮活动报名20款之一（见第4表）' if first else ('否：先上架作新品，后续再报超值' if SP.first_report_unlisted(cfg) else f'否：{SP.LABEL_519}'),
                     '板块': r.get('模块'), '商品名称': r.get('品名'), '规格名称': r.get('规格'), '品牌': r.get('规范品牌') or r.get('品牌'),
                     '条形码': (H.bars(r.get('69条码')) or [''])[0], '参考供货价': cost, '参考零售价': retail,
                     '建议超值申报价': price, '建议折扣': (f'{PR.zhe_value(retail, q["price"]):.2f}折' if q['ok'] else '—'),
                     '每单限购': '每单限购1件（超值单品平台规则）', '备注': q['note'],
                     '数据来源': f'小新热销品库v1可用版·超值单品推荐区（{r.get("_来源文件")}，推荐排序{r.get("推荐排序")}）；零售价=货盘参考零售价（本店未在售）' + (('；' + str(r.get('价格标注'))) if r.get('价格标注') else '') + (('；' + str(r.get('推荐排序口径'))) if r.get('推荐排序口径') and str(r.get('推荐排序口径')) != 'nan' else ''),
                     '原因': '超值单品区新品：采购价≤20元、本店未在售同条码/同品牌同规格、同品牌≤2规格' + ('；' + r['_small_why'] if r.get('_small_why') else ''),
                     '待执行动作': ('先上架，再按第4表建议申报价报超值（实际报名须Suwa双确认）' if first else ('先上架作新品；超值名额后续再报（价格为建议，待Suwa定）' if SP.first_report_unlisted(cfg) else f'{SP.LABEL_519}（5.19：上架有货并核实后，才可设超值活动）'))})
    return pd.DataFrame(rows), st


def pool_for_coverage(cfg, e8, sup_n):
    out, st = eligible(cfg, e8)
    nw, nst = new_items(cfg, e8)
    had = st['in_store_removed'] + nst['dropped']['本店已在售同条码'] + nst['dropped']['本店已在售同品牌同规格/相似品名']
    rec = len(out) + len(nw) + int(sup_n)
    return {'相关新品': rec + had, '已有': had, '本次推荐': rec, '说明': f'按本次真实推荐池重算：超值单品区{len(out)}款＋小新新品可用{len(nw)}款＋常规补充{sup_n}款＝推荐{rec}款，另本店已在售被去掉{had}款；相关新品{rec+had}款中已有{had}款'}


def rescore(hp, cfg, e8, sup_n, W=5, FULL=0.1):
    p = pool_for_coverage(cfg, e8, sup_n)
    rn = p['已有'] / p['相关新品'] if p['相关新品'] else 0
    s = round(W * min(1, rn / FULL), 1)
    d = hp['维度']['新品覆盖']; old = dict(d)
    d.update({'得分': s, '得分率': round(100 * s / W), '说明': p['说明'], '明细': {'相关新品': p['相关新品'], '已有': p['已有'], '来源': '小新v1可用版本次真实推荐池（不再用旧候选）'}})
    hp['总分'] = round(sum(x['得分'] for x in hp['维度'].values()), 1)
    hp['等级'] = _grade(hp['总分'])
    hp['最弱维度'] = min(hp['维度'], key=lambda k: hp['维度'][k]['得分'] / hp['维度'][k]['满分'])
    hp['_rescore_tmp'] = {'旧': old, '新': dict(d)}
    return hp


def _grade(s):
    return next(g for lim, g in [(90, 'S'), (80, 'A'), (70, 'B'), (60, 'C'), (0, 'D')] if s >= lim)


def _tbl(d, cols):
    e = lambda v: '' if v is None or (isinstance(v, float) and pd.isna(v)) or str(v) == 'nan' else html.escape(str(v))
    return ('<table><tr><th>#</th>' + ''.join(f'<th>{html.escape(c)}</th>' for c in cols) + '</tr>' +
            ''.join('<tr><td>%d</td>' % (i + 1) + ''.join(f'<td>{e(r.get(c))}</td>' for c in cols) + '</tr>' for i, (_, r) in enumerate(d.iterrows())) + '</table>')


def apply_pages(out, cfg, supplement_stats=None):
    import glob
    from newprod_disclosure import _replace_card
    out = Path(out); it = out / 'stage' / 'internal'
    xs = sorted(glob.glob(str(it / '**' / '*九板块*.xlsx'), recursive=True))
    t3 = pd.read_excel(xs[0], sheet_name='3_新品推荐待执行', dtype=str)
    sv = t3.loc[t3['分区'] == P_SV]; sp = t3.loc[t3['分区'] == P_SUP]; nw = t3.loc[t3['分区'] == P_NEW]; nwm = nw['板块'].value_counts().to_dict()
    n_act = int(sv['本轮先报超值'].astype(str).str.startswith('是').sum())
    svm = sv['板块'].value_counts().to_dict(); spm = sp['板块'].value_counts().to_dict()
    hp = {}
    for p in (out / 'inputs' / 'huopan_score_wa07.json', it / '货盘评分.json'):
        if p.is_file(): hp = json.loads(p.read_text(encoding='utf-8')); break
    cov = ((hp.get('维度') or {}).get('新品覆盖') or {}).get('说明', '')
    excl = ''.join(f'{k}本轮不推：{v}。' for k, v in ((supplement_stats or {}).get('excluded_modules') or {}).items())
    tot = len(sv) + len(nw) + len(sp)
    summ = (f'新品推荐 {tot} 款＝超值单品区 {len(sv)} 款（' + '、'.join(f'{k}{v}' for k, v in svm.items()) +
            f'；其中本轮先报超值 {n_act} 款，其余 {len(sv)-n_act} 款先上架作新品）＋小新新品可用 {len(nw)} 款（' + '、'.join(f'{k}{v}' for k, v in nwm.items()) + f'）＋常规补充 {len(sp)} 款（' + '、'.join(f'{k}{v}' for k, v in spm.items()) + '）')
    _nv1 = cfg.get('newprod_v1') or {}
    _nfs = [Path(f).stem for f in (_nv1.get('newprod_files') or [])]
    src = ('来源：' + H.version_label(cfg.get('hot_db') or H.V1_DEFAULT) + '（小库共享版，有采购价）'
           + (('＋小新「' + '」「'.join(_nfs) + '」新品可用') if _nfs else '（本轮无本店专属新品可用文件）')
           + (_nv1.get('sv_note') or '') + '；本店数据为' + str(cfg.get('data_read_date') or cfg.get('date8')) + '只读取数，本包离线生成。'
           + (cfg.get('hot_db_note') or '') +
           '已去掉本店在售同条码/同品牌同规格；超值区采购价≤20元、不含服饰/成人/其他；超值区＋新品可用同品牌≤2规格（品牌待查的单列提示）；补充品与超值、新品可用不重复。'
           '共享版无热度数据，超值区按小容量/旅行装优先＋推荐排序。未使用未确认的秋冬候选。价格均为建议，待Suwa定；只建议，未改线上。')
    done = {}
    card = (f'<div class="card s12"><div class="lbl">新品推荐 · 小新v1货盘（超值单品区优先）</div><p><b>{html.escape(summ)}</b></p>'
            f'<p>{html.escape(src)}</p><p>{html.escape(excl)}</p><p>新品覆盖：{html.escape(cov)}</p>'
            '<p>逐款见九板块第3表「新品推荐·超值单品区」「新品推荐·新品可用」「新品推荐·常规补充」与新品推荐页。</p></div>')
    subs = [(r'新品推荐\s*\d+\s*款（[^）]*）', f'新品推荐 {tot} 款（超值单品区{len(sv)}＋新品可用{len(nw)}＋常规补充{len(sp)}；小新v1货盘）'),
            (r'八板块候选数量按实列示；执照提醒\s*\d+\s*款', f'超值区本轮先报{n_act}款，其余先上架；上架前核实物、资质与供货'),
            ('候选已核对本店全量商品；上架前仍需复核规格、资质和供货。', cov + '；上架前仍需复核规格、资质和供货。'),
            ('逐款问题见库存与新品明细', '逐款问题见库存与新品明细（新品＝小新v1货盘本店未卖的品）')]
    # 2026-11-10 v3（Suwa pt297u）：不再自拼白底表格；按锁定样张灌数（np_page_wa08），原页 head/LOGO/货盘评分块原样沿用
    import np_page_wa08 as NPG
    meta = {'P_SV': P_SV, 'P_NEW': P_NEW, 'P_SUP': P_SUP, 'src': src, 'excl': excl, 'cov': cov}
    dd = NPG.prepare(t3, cfg, P_SV, P_NEW, P_SUP)
    for p in it.glob('新品推荐*.html'):
        m = re.search(r'执照提醒（统一说明）</h3>\s*<p>(.*?)</p>', p.read_text(encoding='utf-8'), re.S)
        if m: meta['licmsg'] = re.sub(r'^⚠?[^：]{0,6}提醒：', '', re.sub('<[^>]+>', '', m.group(1))).strip()
    for p in it.glob('*运营看板.html'):
        s = p.read_text(encoding='utf-8')
        meta['bst'] = NPG.bst_from_dashboard(s)
        m = re.search(r'营业执照：</b>[^<]*?经营范围：([^<]{1,600}?)；许可证', s); meta['lic_scope'] = m.group(1).strip() if m else '本店资料待核'
        meta.setdefault('licmsg', '上架前核实本店经营范围及所需证照，不据关键词认定超范围')
        s2, n = _replace_card(s, r'新品推荐', NPG.build_dash_card(dd, cfg, meta))
        if not n: raise SystemExit('看板缺新品推荐卡：不出包')
        for a, b in subs: s2 = re.sub(a, b, s2)
        p.write_text(s2, encoding='utf-8'); done[p.name] = n
    for p in it.glob('*.md'):
        s = p.read_text(encoding='utf-8'); s2 = s
        for a, b in subs: s2 = re.sub(a, b, s2)
        if s2 != s: p.write_text(s2, encoding='utf-8'); done[p.name] = 'text'
    for p in it.glob('新品推荐*.html'):
        s = p.read_text(encoding='utf-8')
        p.write_text(NPG.build_newprod(s, dd, cfg, meta), encoding='utf-8'); done[p.name] = 'locked-template'
    (out / '_internal_evidence').mkdir(exist_ok=True)
    (out / '_internal_evidence' / 'newprod_round_status.json').write_text(json.dumps(
        {'status': MODE, 'summary': summ, 'total': tot, 'new': len(nw), 'new_by_module': nwm, 'sv': len(sv), 'sv_activity': n_act, 'sv_by_module': svm, 'supplement': len(sp), 'supplement_by_module': spm, 'coverage': cov, 'files': done},
        ensure_ascii=False, indent=1), encoding='utf-8')
    return {'applied': True, 'files': done}
