#!/usr/bin/env python3
"""从导出表生成 backend.json / gap_page_reads.json / promo_check stub / 店铺评分输入 / 门店画像。
页面读数本轮未取 → 相关字段 null／空，并写入缺口清单。
用法: python3 intake_from_exports.py --config configs/xxx.json --raw ... --out ...
"""
import argparse, glob, json, os, re
import pandas as pd
import numpy as np

def rd_csv(path):
    for enc in ('utf-8-sig', 'gb18030', 'gbk'):
        try:
            d = pd.read_csv(path, dtype=str, encoding=enc, keep_default_na=False); break
        except Exception:
            d = None
    if d is None: raise SystemExit('read fail '+path)
    d.columns = [c.strip() for c in d.columns]
    for c in d.columns:
        d[c] = d[c].astype(str).str.replace('\t', '', regex=False).str.strip()
    return d

def num(s):
    return pd.to_numeric(s.replace({'--': None, 'null': None, '': None, 'NaN': None}), errors='coerce')

def agg_fin(d):
    return dict(gmv=round(float(d['营业额'].sum()), 2), o=int(d['有效订单数'].sum()),
                inc=round(float(d['收入'].sum()), 2), exp=round(float(d['营业支出'].sum()), 2),
                sub=round(float(d['商家补贴金额'].sum()), 2), com=round(float(d['佣金'].sum()), 2),
                cx=int(d['已取消订单数'].sum()), cxl=round(float(d['已取消订单损失金额'].sum()), 2),
                paid=round(float(d['实付交易额'].sum()), 2),
                au=round(float(d['实付交易额'].sum()) / max(int(d['有效订单数'].sum()), 1), 2))

def build(cfg, raw, out):
    EX = os.path.join(raw, 'exports')
    os.makedirs(os.path.join(out, 'inputs'), exist_ok=True)
    F = rd_csv(glob.glob(os.path.join(EX, '门店财务明细_*.csv'))[0])
    for c in F.columns[6:]:
        if c in F.columns: F[c] = num(F[c])
    F = F.sort_values('开始时间')
    F['日期'] = F['开始时间'].str[4:6] + '-' + F['开始时间'].str[6:8]
    Pm, Pw, Py = agg_fin(F), agg_fin(F.tail(7)), agg_fin(F.tail(1))
    def blk(p, lbl):
        return dict(lbl=lbl, gmv=p['gmv'], chg=None, o=p['o'], au=p['au'], inc=p['inc'], exp=p['exp'],
                    sub=p['sub'], com=p['com'], cancel=f"{p['cx']} 单 · 损失 ¥{p['cxl']:,.2f}")
    drm = f"{F.iloc[0]['开始时间'][4:6]}-{F.iloc[0]['开始时间'][6:8]}~{F.iloc[-1]['开始时间'][4:6]}-{F.iloc[-1]['开始时间'][6:8]}"
    BK = {
        'y': blk(Py, f"昨日 {F.iloc[-1]['日期']}"),
        'w': blk(Pw, f"近7日（表尾7天）"),
        'm': blk(Pm, f"近30日（导出表 {drm}，{len(F)}天）"),
    }
    # 流量
    T = rd_csv(glob.glob(os.path.join(EX, '流量明细数据_分天_*.csv'))[0]).sort_values('日期')
    for c in T.columns[1:]:
        T[c] = num(T[c])
    def tr_block(df, label):
        exp = int(df['曝光人数'].sum()); ent = int(df['入店人数'].sum()); ord_ = int(df['下单人数'].sum())
        eir = ent / exp if exp else 0; cvr = ord_ / ent if ent else 0; eor = ord_ / exp if exp else 0
        return dict(周期=label, 曝光人数=f'{exp:,}', 入店人数=f'{ent:,}', 下单人数=f'{ord_}',
                    曝光入店率=f'{eir*100:.2f}%', 入店下单率=f'{cvr*100:.2f}%', 曝光下单率=f'{eor*100:.2f}%',
                    搜索占比='—', 同行=None)  # 同行页面未取
    TR = [tr_block(T.tail(1), '昨日（表）'), tr_block(T.tail(7), '近7日（表）'), tr_block(T, '近30日（表·按日相加）')]
    # 曝光下单率数值供评分
    exp_m = int(T['曝光人数'].sum()); ent_m = int(T['入店人数'].sum()); ord_m = int(T['下单人数'].sum())
    exp_to_order = (ord_m / exp_m) if exp_m else None
    enter_to_order = (ord_m / ent_m) if ent_m else None

    backend = {
        '_来源': f"仅导出表（{cfg['date8']}）；页面读数本轮未取。财务/流量以表格为准。",
        'BK': BK, 'TR': TR,
        'TODAY': {'营业额': None, '收入': None, '有效订单': None, '更新': '页面未取'},
        '成交分析': {'_说明': '成交分析页未取；经营数字以 E1 为准'},
    }
    json.dump(backend, open(os.path.join(out, 'inputs', 'backend.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # products metrics
    prod = os.path.join(raw, 'products_all.xlsx')
    X = pd.read_excel(prod, header=0, dtype=str).iloc[1:].copy()
    for c in ['价格', '库存', '月售']:
        X[c] = pd.to_numeric(X[c], errors='coerce')
    S = X[X['售卖状态'] == '售卖中'].copy()
    n_on = len(S); n0 = int((S['库存'] == 0).sum()); zrate = (n0 / n_on) if n_on else None
    bc = S['条形码(upc/ean等)'].fillna('').astype(str).str.strip()
    bc_ok = bc.str.match(r'^\d{8,14}$') & ~bc.str.match(r'^0+$')
    barcode_fill = float(bc_ok.mean()) if n_on else None
    # 超值单品：有超值单品价 或 折扣价很低
    val_n = None
    if '超值单品价' in S.columns:
        v = pd.to_numeric(S['超值单品价'], errors='coerce')
        val_n = int((v > 0).sum())
    # 审核未通过近似无法售卖
    unsellable = int((X['审核状态'].fillna('').astype(str).str.contains('无法售卖|未通过')).sum()) if '审核状态' in X.columns else None

    # 评价
    rev_p = glob.glob(os.path.join(EX, '*评价分析明细*'))
    review_score = None; n_rev = 0; n_bad = 0
    if rev_p:
        R = rd_csv(rev_p[0]); n_rev = len(R)
        if '商家评分' in R.columns:
            R['商家评分'] = num(R['商家评分'])
            review_score = float(R['商家评分'].mean()) if len(R) else None
            n_bad = int((R['商家评分'] <= 2).sum())

    # E9
    e9p = glob.glob(os.path.join(EX, f'E9_服务分析_门店{cfg["mt_id"]}.csv')) or glob.glob(os.path.join(EX, '*服务分析*'))
    e9row = {}
    if e9p:
        E9 = rd_csv(e9p[0])
        if '门店ID' in E9.columns:
            E9 = E9[E9['门店ID'] == str(cfg['mt_id'])]
        if len(E9):
            e9row = E9.iloc[0].to_dict()

    cancel_rate = (Pm['cx'] / max(Pm['o'] + Pm['cx'], 1)) if Pm else None
    subsidy_rate = (Pm['sub'] / Pm['gmv']) if Pm and Pm['gmv'] else None
    daily_orders = Pm['o'] / max(len(F), 1)
    # 环比：前半 vs 后半
    mid = len(F) // 2
    revenue_mom = None
    if mid >= 3:
        a, b = float(F.iloc[:mid]['营业额'].sum()), float(F.iloc[mid:]['营业额'].sum())
        if a > 0: revenue_mom = (b - a) / a

    store_closed = bool(cfg.get('store_closed'))
    climate = cfg.get('climate') or []
    season = cfg.get('season') or ['入秋入冬']

    # gap page reads stub
    gaps_page = {
        '_来源': '本轮无页面读数；结构占位，数值多为空，由 profile 记缺口',
        '读数时间': '未取（仅导出表）',
        '配送': {'方式': '未取', '时段': '未取', '恶劣天气临时时段': '未取', '减配活动': '未取',
               '取货地址': cfg.get('addr') or '未取', '截图': '', '档': [], '缺口': True},
        '推广': {'模式': '未取', '日预算': None, '出价': None, '出价区间': '未取', '余额': None,
               '自动充值': '未取', '仅营业时段推广': None, '恶意曝光': None, '恶意点击': None,
               '今日': {}, '近7日': {'花费': None, '曝光': None, '进店': None, '进店率': None},
               '近30日': {'花费': None, '曝光': None, '进店': None, '进店率': None}, '缺口': True},
        '低质': {'低质': None, '占比': None, '优质': None, '无法售卖': unsellable, '影响流量': None,
               '高危投诉': None, '影响活动': None, '未单列': None, '即将售罄': None, '库存不足': None,
               '审核中': None, '类型': '商品管家页未取', '精确计数': '未取', '缺口': True},
        '违规': {'待处理条目': '未取', '弹窗': '未取', '过期时间说明': '违规中心页未取', '缺口': True},
        '商家等级': {'体验分': None, '周期': '未取', '展示': '未取', '服务': [None, None], '商品': [None, None],
                 '履约': [None, None], '管控': '未取', '分项': [], '缺口': True,
                 'E9一行': e9row},
        '服务分析7日': {'区间': 'E9 仅有单日' if e9row else '未取', '服务损失': None, '缺货退款率': e9row.get('综合缺货退款率(%)'),
                    '缺货退款订单': None, '缺货整单取消': None, '缺货部分退款': None,
                    '超时配送': e9row.get('超时配送率(%)'), '顾客投诉': e9row.get('售后投诉订单率(%)')},
        '门店信息': {'地址': cfg.get('addr') or '未取', '营业时间': '未取', '门店状态': '停业中' if store_closed else '未取（页面）'},
        '执照': {'主体': '未取', '经营范围': cfg.get('lic_scope_assumed') or '化妆品零售；日用品销售（页面未取，按综合美妆店常用范围提醒）',
               '许可证': '未取', '特许证件': '未取', '有效期': '未取', '成立': '未取', '缺口': True},
        '评价': {'条数': n_rev, '差评': n_bad, '均分': review_score},
        '进行中活动': {'超值单品': val_n, '缺口': True},
        '即将无法售卖': [],
        '无法售卖': [],
        '活动P2P3': [],
        '站内信': [],
        '站内信说明': '站内信页本轮未取',
    }
    gap_name = cfg.get('page_reads', 'gap_exports_only.json')
    json.dump(gaps_page, open(os.path.join(out, 'inputs', gap_name), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # promo stub
    promo = {
        'file': None, 'range': None, 'page': {}, 'table': {'ndays': 0, 'd30': 0, 'd7': 0, 's30': 0, 's7': 0},
        'diffs': [], 'recharge': {'次数': 0, '金额': None, '日间': 0}, 'low_bal': [], 'corr': {},
        'weeks': [], 'daily': [], 'eff': {'w1_spend': 0, 'w4_spend': 0, 'w1_gmv': Pm['gmv']/4, 'w4_gmv': Pm['gmv']/4,
                                          'w1_exp': 0, 'w4_exp': 0, 'cpc30': None, 'cpc7': None, 'roas30': None, 'ratio30': '—'},
        'bills': {}, 'note': '推广账户流水平台未生成下载任务；推广页未读 → 记缺口',
        'missing': True,
    }
    json.dump(promo, open(os.path.join(out, 'inputs', 'promo_check.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump({'_来源': '天气未取', 'days': []}, open(os.path.join(out, 'inputs', 'wx.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # 门店画像（货盘评分）
    profile = {
        '店型': '综合美妆店',
        '店型已确认': False,
        '气候': climate,
        '季节': season,
        '城市': cfg.get('city'),
        '门店': cfg.get('store_full'),
        '美团门店ID': cfg.get('mt_id'),
    }
    json.dump(profile, open(os.path.join(out, 'inputs', 'store_profile_wa07.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # 店铺评分输入（huopan_result 稍后填）
    score_in = {
        '_来源': f"E1/E4/E8 导出 {cfg['date8']}；页面读数未取的项为 null",
        'daily_orders': round(daily_orders, 3),
        'revenue_mom': None if revenue_mom is None else round(revenue_mom, 3),
        'exp_to_order': None if exp_to_order is None else round(exp_to_order, 5),
        'peer_exp_to_order': None,  # 页面未取
        'enter_to_order': None if enter_to_order is None else round(enter_to_order, 5),
        'peer_enter_to_order': None,
        'zero_stock_rate': None if zrate is None else round(zrate, 5),
        'low_quality_rate': None,
        'barcode_fill_rate': None if barcode_fill is None else round(barcode_fill, 5),
        'traffic_affected_rate': None,
        'exp_score': None,
        'review_score': None if review_score is None else round(review_score, 2),
        'cancel_rate': None if cancel_rate is None else round(cancel_rate, 5),
        'open_hours': None,
        'subsidy_rate': None if subsidy_rate is None else round(subsidy_rate, 5),
        'must_report_rate': None,
        'value_items': val_n,
        'promo_balance': None,
        'promo_daily_spend': None,
        'promo_auto_recharge': None,
        'promo_share': None,
        'unsellable': unsellable,
        'violations': None,
        'qualification': 'reminder',  # 执照页未取，按只提醒
        'store_closed': store_closed,
        'class13_untreated': False,
        'huopan_result': 'huopan_score_wa07.json',
        '_meta': {
            'finance_days': len(F), 'finance_range': drm, 'gmv30': Pm['gmv'], 'orders30': Pm['o'],
            'on_sale': n_on, 'zero_stock': n0, 'products_rows': len(X),
            'reviews': n_rev, 'bad_reviews': n_bad,
            'exp30': exp_m, 'enter30': ent_m, 'order_users30': ord_m,
        }
    }
    json.dump(score_in, open(os.path.join(out, 'inputs', 'store_score_input.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # 缺口清单（给 profile / 报告）
    gap_list = [
        '推广账户流水（平台未生成下载任务）',
        '配送设置10档（页面未读）',
        '活动待报名全页（页面未读）',
        '违规中心（页面未读）',
        '站内信（页面未读）',
        '资质页（页面未读；经营范围按综合美妆店常用范围只提醒）',
        '门店等级/体验分页（页面未读）',
        '商品管家低质/影响流量分页（页面未读）',
        '成本价（需小新补采购价；活动价一律待核成本）',
        '店型未确认（按综合美妆店计分并标注）',
        '同行对比（流量页未读 → 标平台未提供）',
        '天气（未取）',
    ]
    if cfg.get('mt_id') in ('', None):
        gap_list.append('需补录花名册')
    if not cfg.get('mcn_id') or cfg.get('mcn_id') == '需补录花名册':
        gap_list.append('需补录花名册（迷你橙ID）')
    if cfg.get('e10_missing'):
        gap_list.append('E10 缺货商品明细（任务执行无数据）')
    json.dump({'gaps': gap_list, 'store_closed': store_closed}, open(os.path.join(out, 'inputs', 'gap_list.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    score_in, gap_list = _merge_page_reads(cfg, raw, out, score_in, gap_list)
    print(json.dumps({
        'gmv30': Pm['gmv'], 'orders30': Pm['o'], 'daily_orders': round(daily_orders, 2),
        'on_sale': n_on, 'zero_stock_rate': zrate, 'barcode_fill': barcode_fill,
        'exp_to_order': exp_to_order, 'enter_to_order': enter_to_order,
        'subsidy_rate': subsidy_rate, 'gaps': len(gap_list),
    }, ensure_ascii=False))

def _parse_hours(s):
    """'周一至周日 07:00–23:00' → 16.0"""
    if not s or not isinstance(s, str):
        return None
    m = re.search(r'(\d{1,2}):(\d{2})\s*[–\-—~至到]\s*(\d{1,2}):(\d{2})', s)
    if not m:
        return None
    h1, m1, h2, m2 = map(int, m.groups())
    start = h1 + m1/60; end = h2 + m2/60
    if end <= start: end += 24
    return round(end - start, 2)

def _merge_page_reads(cfg, raw, out, score_in, gap_list):
    """若门店根目录 page_reads/ 已有结构化读数，覆盖 stub，并回填评分字段。不削弱门禁。"""
    store_root = os.path.dirname(raw.rstrip('/'))
    pr_dir = os.path.join(store_root, 'page_reads')
    gap_name = cfg.get('page_reads') or 'gap_feidong_1106.json'
    candidates = [
        os.path.join(pr_dir, gap_name),
        os.path.join(out, 'inputs', gap_name),
        os.path.join(pr_dir, 'gap_feidong_1106.json'),
    ]
    gap_path = next((c for c in candidates if os.path.isfile(c)), None)
    if not gap_path:
        print('[intake] 无页面读数 gap 文件，保留 stub')
        return score_in, gap_list
    G = json.load(open(gap_path, encoding='utf-8'))
    from prepare_wa08_local import overlay_legacy_readings
    G = overlay_legacy_readings(G,store_root)
    rt = str(G.get('读数时间') or '')
    if (not rt) or ('未取' in rt) or ('仅导出' in rt):
        print('[intake] gap 读数时间仍为占位，保留 stub')
        return score_in, gap_list
    # 写 gap 到 out/inputs（配置名）
    dest = os.path.join(out, 'inputs', gap_name)
    json.dump(G, open(dest, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'[intake] 已合并页面读数 → {dest}（{rt}）')

    # 天气
    for wx_cand in (os.path.join(pr_dir, 'weather.json'), os.path.join(store_root, 'inputs', 'wx.json'),
                    os.path.join(out, 'inputs', 'wx.json')):
        if os.path.isfile(wx_cand):
            W = json.load(open(wx_cand, encoding='utf-8'))
            if W.get('status') == '已取' or W.get('daily') or W.get('days'):
                if '_来源' not in W: W['_来源'] = 'open-meteo'
                W.setdefault('status', '已取')
                json.dump(W, open(os.path.join(out, 'inputs', 'wx.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                print('[intake] 已合并天气 wx.json')
                break

    # 推广 stub → 页面推广
    PG = G.get('推广') or {}
    p30 = PG.get('近30日') or {}; p7 = PG.get('近7日') or {}
    if PG.get('缺口') is False or PG.get('余额') is not None:
        spend30 = float(p30.get('花费') or 0); spend7 = float(p7.get('花费') or 0)
        promo = {
            'file': None, 'range': p30.get('区间') or rt, 'page': PG,
            'table': {'ndays': 30, 'd30': round(spend30/30, 4), 'd7': round(spend7/7, 4),
                      's30': spend30, 's7': spend7},
            'diffs': [], 'recharge': {'次数': 0, '金额': None, '日间': 0}, 'low_bal': [], 'corr': {},
            'weeks': [], 'daily': [],
            'eff': {'w1_spend': 0, 'w4_spend': 0, 'w1_gmv': 0, 'w4_gmv': 0,
                    'w1_exp': 0, 'w4_exp': 0, 'cpc30': None, 'cpc7': None, 'roas30': None, 'ratio30': '—'},
            'bills': {},
            'note': f'推广页已取（{rt}）；账户流水 xlsx 下载任务仍可能无，花费/曝光以推广页为准',
            'missing': False,
        }
        json.dump(promo, open(os.path.join(out, 'inputs', 'promo_check.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('[intake] 已按推广页回填 promo_check.json')

    # 回填评分
    LQ = G.get('低质') or {}
    LV = G.get('商家等级') or {}
    MI = G.get('门店信息') or {}
    VIO = G.get('违规') or {}
    LIC = G.get('执照') or {}
    gmv30 = (score_in.get('_meta') or {}).get('gmv30') or 0

    # 低质率：页面占比优先
    pct = LQ.get('占比')
    if isinstance(pct, str) and pct.endswith('%'):
        try: score_in['low_quality_rate'] = round(float(pct.strip('%'))/100, 5)
        except Exception: pass
    elif LQ.get('低质') is not None:
        den = (LQ.get('优质') or 0) + (LQ.get('低质') or 0)
        if den: score_in['low_quality_rate'] = round(LQ['低质']/den, 5)
    if LQ.get('影响流量') is not None:
        den = (LQ.get('优质') or 0) + (LQ.get('低质') or 0) + (LQ.get('影响流量') or 0)
        if den: score_in['traffic_affected_rate'] = round(LQ['影响流量']/den, 5)

    if LV.get('体验分') is not None:
        score_in['exp_score'] = float(LV['体验分'])
    oh = _parse_hours(MI.get('营业时间') or '')
    if oh is not None:
        score_in['open_hours'] = oh

    # 必报报名率：待报名里带「必报」的均未报名 → 0.0（有读数，不是 None）
    act = G.get('活动P2P3') or []
    rows = []
    for page in act:
        if isinstance(page, list) and page and isinstance(page[0], (list, tuple)):
            rows.extend(page)
        elif isinstance(page, list) and page and isinstance(page[0], str):
            rows.append(page)
    must = [r for r in rows if isinstance(r, (list, tuple)) and len(r) > 1 and '必报' in str(r[1])]
    if must:
        # 待报名页＝未报名；报名率 0
        score_in['must_report_rate'] = 0.0
    elif rows:
        score_in['must_report_rate'] = 0.0

    if PG.get('余额') is not None:
        score_in['promo_balance'] = float(PG['余额'])
        score_in['promo_daily_spend'] = round(float(p30.get('花费') or 0)/30, 4) if p30.get('花费') is not None else None
        score_in['promo_auto_recharge'] = bool(PG.get('自动充值') and '未' not in str(PG.get('自动充值')))
        if gmv30 and p30.get('花费') is not None:
            score_in['promo_share'] = round(float(p30['花费'])/float(gmv30), 5)

    if LQ.get('无法售卖') is not None:
        score_in['unsellable'] = int(LQ['无法售卖'])

    # 违规待处理：从文案解析 0
    vt = str(VIO.get('待处理条目') or '')
    m = re.search(r'门店违规待处理\s*(\d+)', vt)
    if VIO.get('本次待处理条数') is not None:
        _vc=VIO['本次待处理条数']
        _vm=re.fullmatch(r'\s*(\d+)(?:条)?\s*',str(_vc))
        if isinstance(_vc,(int,float)):score_in['violations']=int(_vc)
        elif _vm:score_in['violations']=int(_vm.group(1))
        else:raise ValueError('R3待处理条数不是可核对的数值，不能回落为0')
    elif m:
        score_in['violations'] = int(m.group(1))
    elif VIO.get('缺口') is False:
        score_in['violations'] = 0

    if LIC.get('缺口') is False:
        # 有经营范围提醒时仍用 reminder
        score_in['qualification'] = 'reminder' if (cfg.get('lic_scope_assumed') or LIC.get('经营范围')) else 'ok'

    if (cfg.get('newprod') or {}).get('source_kind')=='XP03':
        # A pending page alone is NOT the denominator of all mandatory activities.
        from pathlib import Path
        a3=next((Path(store_root)/'exports_activity').glob('A3_*.xlsx'),None)
        if a3:
            pending=pd.read_excel(a3,sheet_name='待报名活动总览',dtype=str).fillna('')
            active=pd.read_excel(a3,sheet_name='进行中活动明细',dtype=str).fillna('')
            pm=set(pending.loc[pending['活动名称'].str.contains('必报'),'活动ID'])
            am=set(active.loc[active['活动名'].str.contains('必报'),'活动ID'])
            if am or pm:score_in['must_report_rate']=len(am)/(len(am|pm))
            score_in.setdefault('_meta',{})['must_report_scope']={'basis':'当前页活动名明确含必报，不冒充其他隐含应报政策；活动ID去重，不按SKU计数','registered_ids':sorted(am),'pending_ids':sorted(pm),'registered':len(am),'total':len(am|pm)}
        # Finance and page-promotion windows differ here; do not fabricate a reconciled spend ratio.
        dates=re.findall(r'\d{4}-\d{2}-\d{2}',str(p30.get('区间','')))
        finance_dates=re.findall(r'\d{4}-\d{2}-\d{2}',str((score_in.get('_meta') or {}).get('finance_range','')))
        if len(dates)>=2 and (len(finance_dates)<2 or dates[:2]!=finance_dates[:2]):
            score_in['promo_share']=None
            score_in['_meta']['promo_share_unknown_reason']='推广页窗口'+str(p30.get('区间'))+'与财务窗口'+str((score_in.get('_meta') or {}).get('finance_range'))+'不同；且真实流水缺，不做同口径占比/对账'
    score_in['_来源'] = f"E1/E4/E8 导出 {cfg['date8']}；页面读数 {rt} 已合并"
    # 同步 backend 来源说明（避免 stub「页面读数本轮未取」残留）
    _bp = os.path.join(out, 'inputs', 'backend.json')
    if os.path.isfile(_bp):
        try:
            _bk = json.load(open(_bp, encoding='utf-8'))
            _bk['_来源'] = f"导出表 {cfg['date8']}＋页面读数 {rt}；财务/流量以表格为准"
            if isinstance(_bk.get('TODAY'), dict):
                _bk['TODAY']['更新'] = '读数时非营业时段快照（不计）'
            json.dump(_bk, open(_bp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        except Exception as e:
            print('[intake] backend 来源回写跳过', e)

    json.dump(score_in, open(os.path.join(out, 'inputs', 'store_score_input.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # 缺口清单：去掉已页面补齐项；保留真实仍缺
    done_sub = ('配送设置', '活动待报名', '违规中心', '站内信', '资质页', '门店等级', '体验分',
                '商品管家', '天气', '推广页')
    new_gaps = []
    for g in gap_list:
        if any(s in g for s in done_sub) and '流水' not in g:
            continue
        # 天气/页面措辞清洗
        g2 = g.replace('未读', '未采').replace('未取', '未采')
        new_gaps.append(g2)
    # 保留推广账户流水（xlsx）若仍缺
    if not any('推广账户流水' in x for x in new_gaps):
        new_gaps.insert(0, '推广账户流水（平台未生成下载任务；推广页已取，花费以页面为准）')
    if not any('同行' in x for x in new_gaps):
        new_gaps.append('同行对比（流量分析页同行未采 → 标平台未提供）')
    if not any('商品违规历史' in x for x in new_gaps):
        new_gaps.append('商品违规历史页（仅核对待处理=0；原因：本轮未点开商品历史页签）')
    gap_list = new_gaps
    json.dump({'gaps': gap_list, 'store_closed': score_in.get('store_closed', False),
               'page_reads_merged': True, '读数时间': rt},
              open(os.path.join(out, 'inputs', 'gap_list.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('[intake] gap_list 已按页面读数刷新，剩余', len(gap_list))
    return score_in, gap_list


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True); ap.add_argument('--raw', required=True); ap.add_argument('--out', required=True)
    a = ap.parse_args(); cfg = json.load(open(a.config, encoding='utf-8'))
    build(cfg, a.raw.rstrip('/'), a.out.rstrip('/'))

if __name__ == '__main__':
    main()
