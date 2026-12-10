#!/usr/bin/env python3
"""WA09：在 WA08 锁定样张灌数基础上，板块明细内置顶分区（神价缺品／超值单品新品／礼品类新品），不改模块顺序。
锁定样张＝泰安万达店_新品推荐看板_货盘评分标准样张_20261105.html（Suwa 11-05 确认）：
LOGO(vi) → h1 → p.note 抬头 → ⚠执照提醒（统一说明）红框 → np-card 货盘评分 → 怎么挑的 → 板块汇总表 → 地域参考 → bd-grid 折叠明细。
<head>/<style>、LOGO、货盘评分块全部取自本次流水线已生成的页面（make_preview 注入版），只换数据。数据来自九板块第3表，原样搬运，一款不改。
对外不写相似度阈值、权重、内部打分数字。"""
from __future__ import annotations
import html, re
import pandas as pd
from html_lock_wa08 import _block

E = lambda v: '—' if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() in ('', 'nan', 'None') else html.escape(str(v))
SV_FIRST = ['个护家清', '彩妆护肤', '日用百货']
ALL_BOARDS = ['个护家清', '彩妆护肤', '日用百货', '礼品玩具', '3C数码', '时尚潮玩', '服饰穿搭', '成人用品']
RED = 'border:2px solid #c62828;background:#fff4f4;border-radius:12px;padding:12px 16px;margin:12px 0'


def lic_tag(cfg, board, name):
    for R in ((cfg.get('newprod') or {}).get('lic_rules') or []):
        hit = (R.get('board') and board in R['board']) or (R.get('name') and re.search(R['name'], str(name)))
        if hit and not (R.get('x') and re.search(R['x'], str(name))): return R['cat'], R.get('extra', '')
    return '', ''


def _tbl(head, rows):
    return ('<div style="overflow:auto"><table><tr>' + ''.join(f'<th>{h}</th>' for h in head) + '</tr>' +
            ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>' for r in rows) + '</table></div>')


def prepare(t3, cfg, P_SV, P_NEW, P_SUP, extra_partitions=None):
    P_GAP = '神价缺品·重点新品采购推荐'
    P_GIFT = '礼品类新品'
    allow = [P_GAP, P_SV, P_GIFT, P_NEW, P_SUP] + list(extra_partitions or [])
    d = t3.loc[t3['分区'].isin(allow)].copy()
    d['_p'] = d['分区'].map(lambda x: {P_GAP: 0, P_SV: 1, P_GIFT: 2, P_NEW: 3, P_SUP: 4}.get(str(x), 9))
    d['_act'] = d['本轮先报超值'].astype(str).str.startswith('是')
    d['_o'] = range(len(d))
    d = d.sort_values(['_p', '_act', '_o'], ascending=[True, False, True], kind='stable')
    lt = [lic_tag(cfg, b, n) for b, n in zip(d['板块'], d['商品名称'])]
    d['_lic'] = [a for a, _ in lt]; d['_licx'] = [b for _, b in lt]
    return d


def _zone(r, P_SV, P_NEW):
    pz = str(r['分区'])
    if pz == '神价缺品·重点新品采购推荐': return '神价缺品·重点采购推荐'
    if pz == P_SV or '超值单品' in pz: return '超值单品新品·<b>本轮先报</b>' if r['_act'] else '超值单品新品·先上架作新品'
    if pz == '礼品类新品': return '礼品类新品（置顶）'
    return '新品可用（小新）' if r['分区'] == P_NEW else '常规补充'


def _rows(d, P_SV, P_NEW, licmsg):
    out = []
    for i, (_, r) in enumerate(d.iterrows()):
        lic = f'⚠{E(r["_lic"])}：{html.escape(licmsg)}' + (f'（{E(r["_licx"])}）' if r['_licx'] else '') if r['_lic'] else ''
        # WA09：神价缺品／采购推荐行不输出数字供货价或申报价（列留空为 —）
        def _cell(col, force_blank=False):
            if force_blank: return '—'
            return E(r[col]) if col in r.index else '—'
        is_gap = str(r['分区']) == '神价缺品·重点新品采购推荐'
        out.append([str(i + 1), _zone(r, P_SV, P_NEW), E(r['商品名称'] if '商品名称' in r.index else ''), _cell('规格名称'), _cell('条形码'), _cell('品牌'),
                    '—', _cell('参考零售价'), '—' if is_gap else _cell('建议超值申报价'), _cell('建议折扣'), _cell('每单限购'),
                    _cell('原因'), (_cell('备注') if str(r['备注'] if '备注' in r.index else '') not in ('nan', '', '—') else '—') + (('<br>' + lic) if lic else ''),
                    _cell('待执行动作')])
    return out


HEAD = ['#', '分区', '商品名称', '规格', '条码', '品牌', '采购价（小新货盘参考）', '参考零售价', '建议超值申报价', '建议折扣', '每单限购', '推荐理由', '备注', '待执行']


def build_newprod(orig, d, cfg, meta):
    """orig＝流水线生成的新品页（含 head/style、LOGO、货盘评分注入块）。"""
    P_SV, P_NEW, P_SUP = meta['P_SV'], meta['P_NEW'], meta['P_SUP']
    head = orig[:orig.index('<body')]
    head = re.sub(r'<title>.*?</title>', f'<title>{html.escape(cfg["store_short"])} 新品推荐 · 得库AI智能运营</title>', head, count=1, flags=re.S)
    m = re.search(r'<div class="vi"[^>]*>', orig); vi = _block(orig, m.start()) if m else ''
    m = re.search(r'<div class="np-card">', orig); np_card = _block(orig, m.start()) if m else ''
    if not vi or not np_card: raise SystemExit('新品页源页缺 LOGO 或货盘评分块：不出包（不另造版式）')
    licmsg = meta['licmsg']; tot = len(d)
    gap = d[d['分区'] == '神价缺品·重点新品采购推荐']; gift = d[d['分区'] == '礼品类新品']
    sv = d[d['分区'] == P_SV]; nw = d[d['分区'] == P_NEW]; sp = d[d['分区'] == P_SUP]
    n_act = int(sv['_act'].sum()); nl = int((d['_lic'] != '').sum())
    by_cat = d.loc[d['_lic'] != '', '_lic'].value_counts().to_dict(); by_bd = d.loc[d['_lic'] != '', '板块'].value_counts().to_dict()
    cnt = lambda x: '、'.join(f'{k} {v}' for k, v in x['板块'].value_counts().reindex(ALL_BOARDS).dropna().astype(int).items())
    h1 = f'<h1>新品推荐 · 小新v1货盘去重（{html.escape(cfg["store_short"])}）</h1>'
    note = (f'<p class="note">美团{E(cfg.get("mt_id"))}｜{E(cfg.get("city"))}｜数据取数日 2026-11-07（只读取数，本包 2026-11-09 离线生成，未重新采集）｜'
            f'共 {tot} 款推荐（WA09 置顶：神价缺品 {len(gap)} ＋超值单品新品 {len(sv)} ＋礼品类新品 {len(gift)}，再接常规）：超值单品区 {len(sv)} 款（本轮先报 {n_act} 款）＋礼品类 {len(gift)} 款＋新品可用 {len(nw)} 款＋常规补充 {len(sp)} 款｜其中 ⚠执照提醒 {nl} 款｜'
            '<b style="color:#c62828">采购价为小新货盘参考价，本店进货渠道和价格待核；申报价与折扣均为建议，待Suwa定</b></p>')
    lic = (f'<div style="{RED}"><b style="color:#c62828;font-size:15px">⚠ 执照提醒（统一说明）</b><br>⚠执照提醒：{html.escape(licmsg)}。'
           f'本店执照经营范围：{E(meta.get("lic_scope"))}。本次推荐 {tot} 款中 {nl} 款涉及需核资质的类别（' + '、'.join(f'{k} {v}' for k, v in by_cat.items()) +
           '；按板块：' + '、'.join(f'{k} {v}' for k, v in by_bd.items()) + '），已在对应行标 ⚠。<br>只提醒，不限制推荐：这些商品照常排序、照常推荐。'
           '彩妆护肤不单独标注；3C数码、电器、儿童玩具上架前核 3C 证书。</div>')
    how = (f'<p><b>怎么挑的：</b>{html.escape(meta["src"])}{html.escape(meta["excl"])}<br>'
           f'WA09 置顶顺序：① 神价缺品·重点新品采购推荐 {len(gap)} 款（有官方清单才逐款抽出，无清单只披露缺口、不编造 SKU）；'
           f'② 超值单品新品 {len(sv)} 款（{cnt(sv)}，本轮先报 {n_act} 款，其余先上架作新品）；'
           f'③ 礼品类新品 {len(gift)} 款（{cnt(gift)}，按小新类目／礼品关键词置顶）；'
           f'其后新品可用 {len(nw)} 款（{cnt(nw)}）；常规／秋冬补充 {len(sp)} 款（{cnt(sp)}）。分区之间不重复。'
           f'<br>新品覆盖：{html.escape(meta["cov"])}。神价与超值按 5.26 忽略采购成本；未到货只进采购推荐，不写申报价（5.19／5.25）。</p>')
    srow = []
    for b in ALL_BOARDS:
        x = d[d['板块'] == b]
        if not len(x): continue
        s1, s2, s3 = (x['分区'] == P_SV).sum(), (x['分区'] == P_NEW).sum(), (x['分区'] == P_SUP).sum()
        parts = [f'超值 {s1}（先报 {int(x["_act"].sum())}）' if s1 else '', f'新品可用 {s2}' if s2 else '', f'补充 {s3}' if s3 else '']
        srow.append([b, f'{len(x)}｜' + '／'.join(p for p in parts if p), str(int((x['_lic'] != '').sum())),
                     '<br>'.join(('⚠ ' if l else '') + E(str(n)[:28]) for n, l in zip(x['商品名称'].head(3), x['_lic'].head(3) != ''))])
    summary = _tbl(['板块', '推荐', '其中 ⚠执照提醒', 'Top 3'], srow)
    geo = (f'<p class="note">地域参考：{E(cfg.get("city"))}入冬干燥降温 → 保湿、润唇、护手、身体乳方向优先；超值单品区小容量/旅行装优先。</p>')
    det = []
    # WA09：置顶分区仍放在锁定模块「板块明细」内部（bd-grid），不插入新的模块以免打乱 LOGO→标题→执照→货盘评分→怎么挑的→板块明细
    det.append(f'<details class="bd" open><summary><span class="bn">① 神价缺品·重点新品采购推荐</span><span class="bc">{len(gap)}</span><span class="bu">款／条 · 无官方清单不编造 SKU · 点开看说明</span></summary>'
               f'<div class="bdx">{_tbl(HEAD, _rows(gap, P_SV, P_NEW, licmsg)) if len(gap) else "<p class=note>本轮无该分区行。</p>"}'
               f'<p class="note">有官方清单且本店缺品时自动抽出，置顶建议店长／加盟商采购，到货上架后再报神价（5.25／5.19）。无官方清单只披露缺口，不编造 SKU，不写申报价。报神价忽略采购成本（5.26）。</p></div></details>')
    det.append(f'<details class="bd" open><summary><span class="bn">② 超值单品新品</span><span class="bc">{len(sv)}</span><span class="bu">款推荐 · 本轮先报 {n_act} 款排最前 · 点开看明细</span></summary>'
               f'<div class="bdx">{_tbl(HEAD, _rows(sv, P_SV, P_NEW, licmsg))}<p class="note">个护家清／彩妆护肤／日用百货：{cnt(sv)}。用于补超值引流位。申报价、折扣为建议，待Suwa定；每单限购按超值单品平台规则。报超值忽略采购成本（5.26）；店里没有的只进采购推荐（5.19）。</p></div></details>')
    det.append(f'<details class="bd" open><summary><span class="bn">③ 礼品类新品</span><span class="bc">{len(gift)}</span><span class="bu">款推荐 · 高客单／节礼属性置顶 · 点开看明细</span></summary>'
               f'<div class="bdx">{_tbl(HEAD, _rows(gift, P_SV, P_NEW, licmsg)) if len(gift) else "<p class=note>本轮无识别为礼品类的新品行。</p>"}'
               f'<p class="note">识别来源：小新货盘「礼品玩具」类目或品名含礼品／礼盒／伴手礼／节日礼等关键词。其后才排常规高动销与季节补充。</p></div></details>')
    for b in ALL_BOARDS:
        x = d[(d['板块'] == b) & (~d['分区'].isin([P_SV, '神价缺品·重点新品采购推荐', '礼品类新品']))]
        if not len(x): continue
        xl = int((x['_lic'] != '').sum())
        det.append(f'<details class="bd"><summary><span class="bn">{b}</span><span class="bc">{len(x)}</span><span class="bu">款推荐 · 点开看明细'
                   + (f' · ⚠执照提醒 {xl}' if xl else '') + '</span></summary><div class="bdx">' + _tbl(HEAD, _rows(x, P_SV, P_NEW, licmsg)) +
                   f'<p class="note">新品可用 {(x["分区"] == P_NEW).sum()}／常规补充 {(x["分区"] == P_SUP).sum()}' +
                   (f'；本店在售：{E(meta["bst"].get(b))}' if meta.get('bst', {}).get(b) else '') +
                   (f'；本板块 {xl} 款标 ⚠：上架前核实本店经营范围及所需资质（只提醒，不限制推荐）' if xl else '') + '</p></div></details>')
    tail = '<p class="note">只建议，未改线上；上架、报名、改价均须店长＋Suwa 双确认。逐款亦见九板块第3表「神价缺品·重点新品采购推荐／超值单品新品／礼品类新品／新品可用／常规补充」。</p>'
    body = f'<body><div class="wrap">{vi}{h1}{note}{lic}{np_card}{how}{summary}{geo}<div class="bd-grid">{"".join(det)}</div>{tail}</div></body></html>'
    return head + body


def bst_from_dashboard(s):
    """原看板新品卡里各板块「本店在售」底数（流水线算好的，原样沿用）。"""
    out = {}
    for b, t in re.findall(r'<span class="bn">([^<]+)</span>.*?本店在售：([^<]+)</p>', s, re.S): out.setdefault(b.strip(), t.strip())
    return out


def build_dash_card(d, cfg, meta):
    P_SV, P_NEW, P_SUP = meta['P_SV'], meta['P_NEW'], meta['P_SUP']
    gap = d[d['分区'] == '神价缺品·重点新品采购推荐']; gift = d[d['分区'] == '礼品类新品']
    sv = d[d['分区'] == P_SV]; nw = d[d['分区'] == P_NEW]; sp = d[d['分区'] == P_SUP]
    n_act = int(sv['_act'].sum()); nl = int((d['_lic'] != '').sum())
    bd = []
    for b in ALL_BOARDS:
        x = d[d['板块'] == b]
        if not len(x): continue
        xl = int((x['_lic'] != '').sum()); s1 = int((x['分区'] == P_SV).sum())
        top = '<br>'.join(('⚠ ' if l else '') + E(str(n)[:28]) for n, l in zip(x['商品名称'].head(3), x['_lic'].head(3) != ''))
        bd.append(f'<details class="bd"><summary><span class="bn">{b}</span><span class="bc">{len(x)}</span><span class="bu">款推荐'
                  + (f' · 超值 {s1}' if s1 else '') + (f' · ⚠执照提醒 {xl}' if xl else '') + f'</span></summary><div class="bdx"><p class="note">{top}</p>'
                  + (f'<p class="note">本店在售：{E(meta["bst"].get(b))}</p>' if meta.get('bst', {}).get(b) else '') + '</div></details>')
    return (f'<div class="card s12"><div class="lbl">新品推荐 · 小新v1货盘去重（WA09 置顶：神价缺品／超值新品／礼品新品）</div>'
            f'<p>本店现有商品 × 小新热销品库／新品库逐款核对，去掉本店在售同条码／同品牌同规格 → 推荐 <b>{len(d)}</b> 款（WA09 置顶）：'
            f'神价缺品 <b>{len(gap)}</b> ＋超值单品新品 <b>{len(sv)}</b> 款（本轮先报 {n_act} 款）＋礼品类新品 <b>{len(gift)}</b> 款＋新品可用 {len(nw)} 款＋常规补充 {len(sp)} 款。<br>'
            f'<b class="warn">⚠执照提醒 {nl} 款（只提醒，不限制推荐）。申报价与折扣均为建议，待Suwa定。</b>新品覆盖：{html.escape(meta["cov"])}。明细见新品推荐看板。</p>'
            f'<div class="bd-grid">{"".join(bd)}</div></div>')
