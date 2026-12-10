#!/usr/bin/env python3
"""一店一配：prepare → intake → build_store_pack → WA07 货盘/店铺评分 → 注入看板 → HTML/Excel/MD单包、截图与zip（不出PDF）。
用法: python3 run_wa07_store.py --config configs/dongzhimen_20261105.json
      使用 run_wa07_store.py --config 指定配置；禁止以 --skip-build 绕过真实构建与自检
离线；不改线上；不外发；不归档到知识库。
"""
import argparse, json, os, sys, shutil, subprocess, glob, re
HERE = os.path.dirname(os.path.abspath(__file__))
WA07 = os.path.join(HERE, 'wa07')
_RULE_CANDIDATES = [
    '/workspace/wa08_build/执行纪律与格式资料_WA08/',
    '/cursor/stores/store-769d212c-e669-44c1-8aa8-1b32be09a23d/knowledge/执行纪律与格式资料_WA08/',
    '/workspace/wa08_build/执行纪律与格式资料_WA08/',
    '/cursor/stores/store-769d212c-e669-44c1-8aa8-1b32be09a23d/knowledge/执行纪律与格式资料_WA07/',
]
RULES = next((d for d in _RULE_CANDIDATES if __import__('os').path.isdir(d) and (
    __import__('os').path.isfile(d+'01_纪律现行_WA08/执行纪律_全店通用_WA08.md') or
    __import__('os').path.isfile(d+'01_纪律现行_WA07/执行纪律_全店通用_WA07.md')
)), _RULE_CANDIDATES[-1])

def run(cmd, env=None, check=True):
    print(' $', ' '.join(cmd))
    r = subprocess.run(cmd, cwd=HERE, env=env or os.environ.copy())
    if check and r.returncode:
        raise SystemExit(r.returncode)
    return r.returncode

def main():
    if os.environ.get('WA08_TRANSACTION') != '1':
        raise SystemExit('私有worker：请使用 run_wa07_store.py，禁止绕过70项发布门禁')
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True)
    ap.add_argument('--skip-build', action='store_true')
    ap.add_argument('--skip-prepare', action='store_true')
    a = ap.parse_args()
    cfgp = a.config if os.path.isabs(a.config) else os.path.join(HERE, a.config)
    cfg = json.load(open(cfgp, encoding='utf-8'))
    review_staging=bool(cfg.get('_review_staging_only')) and os.environ.get('WA08_REVIEW_STAGING')=='1'
    raw = cfg['raw'].rstrip('/') + '/'
    out = cfg['out'].rstrip('/') + '/'
    os.makedirs(out, exist_ok=True)
    print(f"=== {cfg['store_full']} mt={cfg['mt_id']} → {out}")

    # ---- WA08·5.16 全量硬门禁（含 5.14 E 表）：不齐则停，不出包 ----
    from validate_all_inputs import validate_all as _vall, scan_outputs as _sscan
    # raw 可能是 pipeline_raw；全量门禁以门店根目录为准（含 page_reads/）
    _store_root = raw.rstrip('/')
    if _store_root.endswith('pipeline_raw'):
        _store_root = os.path.dirname(_store_root)
    _ok, _issues, _det = _vall(
        _store_root,
        mt_id=str(cfg.get('mt_id') or ''),
        store=cfg.get('store_full') or cfg.get('store_short'),
        e10_nodata_ok=bool(cfg.get('e10_missing')),
    )
    print(f"[5.16] gate on {_store_root}: {'PASS' if _ok else 'FAIL'}")
    if not _ok and not review_staging:
        for _i in _issues: print('  -', _i)
        raise SystemExit('WA08·5.16 诊断数据未齐/校验失败，不出包（见上）')
    cfg['_core_exports_gate'] = {'ok': bool(_det.get('exports')), 'exports': _det.get('exports'), 'files': (_det.get('exports_detail') or {}).get('files')}
    cfg['_all_inputs_gate'] = {'ok': bool(_ok and (cfg.get('_input_gate_result') or {'ok':True}).get('ok')), 'detail': {k: _det.get(k) for k in ('exports','page_reads','weather','page_status')}}

    if not a.skip_prepare:
        run([sys.executable, 'prepare_store_raw.py', '--raw', raw.rstrip('/'), '--mt-id', str(cfg['mt_id'])])

    if not a.skip_build:
        run([sys.executable, 'intake_from_exports.py', '--config', cfgp, '--raw', raw.rstrip('/'), '--out', out.rstrip('/')])
        # Self-check nonzero is fatal; all outputs stay in a private transaction.
        rc = run([sys.executable, 'build_store_pack.py', '--config', cfgp, '--raw', raw, '--out', out,
                  '--rules-dir', RULES], check=False)
        if rc != 0:
            raise SystemExit(rc)

    # ---- WA07 scores ----
    inp = os.path.join(out, 'inputs')
    prod = os.path.join(raw, 'products_all.xlsx')
    prof = os.path.join(inp, 'store_profile_wa07.json')
    hp_out = os.path.join(inp, 'huopan_score_wa07.json')
    st_in = os.path.join(inp, 'store_score_input.json')
    st_out = os.path.join(inp, 'store_score_wa07.json')
    print('[score] 货盘评分 score_wa07')
    env = os.environ.copy(); env['PYTHONPATH'] = WA07 + os.pathsep + env.get('PYTHONPATH', '')
    r = subprocess.run([sys.executable, os.path.join(WA07, 'score_wa08.py'), prod, prof, cfg['date8']],
                       cwd=WA07, env=env, capture_output=True, text=True)
    if r.returncode:
        print(r.stderr); raise SystemExit(r.returncode)
    open(hp_out, 'w', encoding='utf-8').write(r.stdout)
    hp = json.loads(r.stdout)
    import newprod_v1_wa08 as _NV1
    if _NV1.on(cfg):
        # 2026-11-09 v2（Suwa pt294u）：新品覆盖按本次真实推荐池重算，不再用旧候选
        from activity_wa08 import load_e8 as _le8v
        from supplement_wa08 import build as _sbv
        from hotdb_v1 import load_catalog as _lcv, V1_DEFAULT as _V1v
        _e8v, _ = _le8v(raw.rstrip('/'))
        _xbv, _xnv = _NV1.supplement_excludes(cfg, _e8v)
        _supv, _ = _sbv(_e8v, _lcv(cfg.get('hot_db') or _V1v), int(cfg.get('supplement_total', 100)),
                        exclude_bars=_xbv, exclude_modules=cfg.get('supplement_exclude_modules'), exclude_names=_xnv)
        hp = _NV1.rescore(hp, cfg, _e8v, len(_supv))
        json.dump(hp.pop('_rescore_tmp'), open(os.path.join(inp, 'newprod_coverage_rescore.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        open(hp_out, 'w', encoding='utf-8').write(json.dumps(hp, ensure_ascii=False, indent=1))
    print(f"  货盘 {hp.get('总分')} {hp.get('等级')} 款数={hp.get('评分款数')}")

    sin = json.load(open(st_in, encoding='utf-8'))
    sin['huopan_result'] = 'huopan_score_wa07.json'
    sin['_base_dir'] = inp
    json.dump(sin, open(st_in, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('[score] 店铺综合评分 store_score')
    r = subprocess.run([sys.executable, os.path.join(WA07, 'store_score.py'), st_in],
                       cwd=WA07, env=env, capture_output=True, text=True)
    if r.returncode:
        print(r.stderr); raise SystemExit(r.returncode)
    open(st_out, 'w', encoding='utf-8').write(r.stdout)
    st = json.loads(r.stdout)
    print(f"  店铺 {st.get('总分')} {st.get('等级')} 完整度={st.get('数据完整度')}")

    # ---- inject into franchisee + internal stage ----
    for tag, stage in [('franchisee', 'stage/franchisee'), ('internal', 'stage/internal')]:
        src = os.path.join(out, stage)
        tmp = os.path.join(out, f'_wa07_inject_{tag}')
        if os.path.isdir(tmp): shutil.rmtree(tmp)
        os.makedirs(tmp, exist_ok=True)
        env2 = env.copy()
        env2['DIAG_STORE_SHORT'] = cfg['store_short']
        env2['DIAG_DATE8'] = cfg['date8']
        env2['DIAG_SHOP_TYPE_NOTE'] = '店型待确认（按综合美妆店）'
        env2['DIAG_SCORE_INPUT'] = st_in
        env2['DIAG_DATA_RANGE'] = str((sin.get('_meta') or {}).get('finance_range') or '')
        run([sys.executable, os.path.join(WA07, 'make_preview_wa08.py'), st_out, hp_out, src, tmp], env=env2)
        # overwrite stage html with injected versions
        # IMPORTANT: match by 运营看板 / 新品推荐 only.
        # Do NOT use bare '评分'/'货盘评分' — 新品推荐_货盘评分_WA07.html contains
        # both and previously overwrote the store dashboard (packaging bug 20261105).
        for f in glob.glob(tmp + '/*.html'):
            bn = os.path.basename(f)
            if '新品推荐' in bn:
                cands = glob.glob(src + '/新品推荐*.html')
                if cands:
                    shutil.copy(f, cands[0])
                    print(f'  injected → {cands[0]}')
            elif '运营看板' in bn:
                cands = glob.glob(src + '/*运营看板*.html')
                if cands:
                    shutil.copy(f, cands[0])
                    print(f'  injected → {cands[0]}')
        # also keep inject copies under review/
        rev = os.path.join(out, 'review')
        os.makedirs(rev, exist_ok=True)
        for f in glob.glob(tmp + '/*.html'):
            shutil.copy(f, os.path.join(rev, f'{tag}_' + os.path.basename(f)))

    # ---- hard dashboard assertions BEFORE any final packaging ----
    for _tag in ('internal', 'franchisee'):
        _base = os.path.join(out, 'stage', _tag)
        _dash = glob.glob(_base + '/*运营看板.html')
        _newp = glob.glob(_base + '/新品推荐*.html')
        if not _dash or not _newp:
            raise SystemExit('看板/新品页缺失：不出包')
        _d = open(_dash[0], encoding='utf-8').read()
        _n = open(_newp[0], encoding='utf-8').read()
        if not all(x in _d for x in ('店铺综合评分', '货盘评分')) or _d == _n or '店铺综合评分' in _n:
            raise SystemExit('看板双评分/新品页独立断言失败：不出包')
    from wa08_enrich import enrich
    enrich(cfg, cfgp, out, _store_root, RULES)
    from nine_sheets import build_nine
    _nine_result = build_nine(out, cfg, _store_root)
    # WA08·2026-11-09 F：新品货盘本轮未提供 → 新品区如实披露（不改模板版式）
    from newprod_disclosure import apply as _np_disclose
    _ejp = os.path.join(out, 'stage', 'internal', '货盘执行建议.json')
    _sups = (json.load(open(_ejp, encoding='utf-8')).get('_补充推荐统计') if os.path.isfile(_ejp) else None)
    if _NV1.on(cfg):
        _NV1.apply_pages(out, cfg, _sups)
    else:
        _np_disclose(out, cfg, _sups)
    from sv_card_wa08 import apply as _sv_card
    _sv_card(out, cfg, _nine_result)
    from wa08_cleanup import clean_stage
    clean_stage(out, cfg, final=True)
    from singlepack import finalize_stage, zip_single
    finalize_stage(out,cfg)
    # WA08·2026-11-10 格式锁定（Suwa pt297u）：打包前与锁定样张比对，不一致直接停，不出包
    from html_lock_wa08 import check_dir as _fmt_check
    _fmt = {k: v for _st in ('single',) for k, v in _fmt_check(os.path.join(out, 'stage', _st)).items() if v}
    json.dump(_fmt_check(os.path.join(out, 'stage', 'single')), open(os.path.join(out, 'review', '格式锁定比对.json') if os.path.isdir(os.path.join(out, 'review')) else os.path.join(out, '格式锁定比对.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if _fmt:
        raise SystemExit('格式锁定门禁 FAILED（与锁定样张不一致，不出包）：' + json.dumps(_fmt, ensure_ascii=False))
    print('[format-lock] 新品页/看板与锁定样张一致')
    # WA08·5.19 出包前断言：活动改价/报名只落在本店在售且库存>0 的商品；本店未有新品只能仅采购推荐
    import pandas as pd
    from stock_gate_wa08 import check_nine as _sg519
    from activity_wa08 import load_e8 as _le8_519
    _x519 = glob.glob(os.path.join(out, 'stage', 'single', '*九板块*.xlsx'))
    _e8_519, _ = _le8_519(raw.rstrip('/'))
    _b519 = _sg519({s: pd.read_excel(_x519[0], sheet_name=s, dtype=str) for s in pd.ExcelFile(_x519[0]).sheet_names}, _e8_519) if _x519 else ['缺九板块xlsx']
    if _b519:
        raise SystemExit(f'5.19 在售有货门禁 FAILED（{len(_b519)}行，不出包）：' + '；'.join(_b519[:5]))
    print('[5.19] 第3/4/5/9表待执行行均在售有货')

    if review_staging:
        from pathlib import Path
        for audience in ('single',):
            stage=Path(out)/'stage'/audience
            (stage/'暂存核对说明.md').write_text('仅供核对的暂存版本，完整验收尚未通过。禁止对外发送或照表执行。推广流水无导出入口按规则豁免；所有建议均待确认。\n',encoding='utf-8')
            for html_file in stage.glob('*.html'):
                text=html_file.read_text(encoding='utf-8')
                banner='<div style="background:#fff0cc;border:2px solid #b36b00;padding:12px;font-weight:bold">暂存核对版｜尚未通过完整验收，禁止发送或直接执行</div>'
                text=re.sub(r'(<body[^>]*>)',lambda m:m.group(1)+banner,text,count=1)
                html_file.write_text(text,encoding='utf-8')

    # ---- 单包HTML／Excel／MD、内部审阅截图及ZIP（t244u：不出PDF） ----
    hp_score, st_score = hp, st
    print('[pack] HTML／Excel／MD＋截图／zip；不出PDF（Suwa t244u）')
    SH = cfg['store_short']; D8 = cfg['date8']; V = '_' + D8
    # Incognito + fresh temporary profile: no session restore, no desktop session/CDP.
    from wa08_render import render_args
    def chrome(args):
        return render_args(args,log_path=os.path.join(out,'review','local_render.jsonl'))
    IN = out + 'stage/single/'; FR = IN; RV = out + 'review/'
    for d, tag in [(IN, '整套包')]:
        htmlp = d + f'{SH}_运营看板.html'
        if not os.path.exists(htmlp):
            print('  missing', htmlp); continue
        chrome(['--window-size=1280,1600', f'--screenshot={RV}{tag}_看板首屏{V}.png', 'file://' + htmlp])
    if os.path.exists(FR + '请微信回复确认.html'):
        chrome(['--window-size=430,1500', f'--screenshot={RV}加盟商版_确认页_手机{V}.png', 'file://' + FR + '请微信回复确认.html'])
    if os.path.exists(FR + '新品推荐_小新选品.html'):
        chrome(['--window-size=1280,1100', f'--screenshot={RV}新品页_八板块{V}.png', 'file://' + FR + '新品推荐_小新选品.html'])
        chrome(['--window-size=1280,1000', f'--screenshot={RV}新品页_首屏_执照提醒{V}.png', 'file://' + FR + '新品推荐_小新选品.html'])

    import zipfile
    PKG = '缺口包'
    for f in glob.glob(out + '*.pdf') + glob.glob(out + '*.zip'):
        os.remove(f)
    _gaps=json.load(open(os.path.join(inp,'gap_list.json'),encoding='utf-8')).get('gaps',[])
    ZI=zip_single(out,cfg,gaps=bool(_gaps) or review_staging)
    print('  整套包:',ZI)

    # ---- WA07 packaging assertions (append to self-check; prevent dashboard/newprod swap) ----
    def _read(p):
        return open(p, encoding='utf-8').read() if os.path.exists(p) else ''
    extra = []
    dash_ok = True; diff_ok = True; detail = []
    for tag, stage in [('single', IN)]:
        dh = _read(stage + f'{SH}_运营看板.html')
        nh = _read(stage + '新品推荐_小新选品.html')
        has_both = ('店铺综合评分' in dh) and ('货盘评分' in dh)
        differs = bool(dh) and bool(nh) and dh != nh and ('店铺综合评分' not in nh)
        if not has_both:
            dash_ok = False; detail.append(f'{tag}:看板缺店铺综合或货盘')
        if not differs:
            diff_ok = False; detail.append(f'{tag}:新品页与看板相同或含店铺综合')
    extra.append(('WA07: 运营看板含店铺综合评分＋货盘评分（内/外）', 'PASS' if dash_ok else 'FAIL', '' if dash_ok else ','.join(detail)))
    extra.append(('WA07: 新品推荐页≠运营看板页（内/外）', 'PASS' if diff_ok else 'FAIL', '' if diff_ok else ','.join(detail)))
    # WA07·5.14 核心表自检（第 69 项；硬门禁已在入口拦过，此处落盘）
    _g = cfg.get('_core_exports_gate') or {}
    extra.append(('WA07·5.14: 核心表齐且校验通过（E1/E2/E4/E5/E6/E7/E8；E2含订单编号+下单时间；表间不重复）',
                  'PASS' if _g.get('ok') else 'FAIL',
                  '' if _g.get('ok') else '入口门禁未写入通过标记'))

    _all_ok = bool((cfg.get('_all_inputs_gate') or {}).get('ok'))
    extra.append(('WA08·5.16/5.17: 诊断全量输入齐（E＋R＋天气＋活动报价A1/A2/A3）',
                  'PASS' if _all_ok else 'FAIL', '' if _all_ok else '入口门禁应已拦截'))
    from html_lock_wa08 import check_dir as _fmt_check2
    _fmt2 = {k: v for k, v in _fmt_check2(IN).items() if v}
    extra.append(('WA08·格式锁定: 新品页/看板＝锁定样张结构/类名/LOGO/样式', 'PASS' if not _fmt2 else 'FAIL', '' if not _fmt2 else json.dumps(_fmt2, ensure_ascii=False)[:300]))
    if _fmt2: detail.append('格式锁定不通过')
    from wa08_text import scan as _body_scan
    _counts = [(x.get('basis_hot',0)+x.get('basis_deku',0),x['rows']) for x in _nine_result['discount_stats'].values()]
    _scan_hits = _body_scan(IN,_counts)
    _scan_ok = not _scan_hits
    extra.append(('WA08·5.16: 输出不含未取/未读/页面未取字样',
                  'PASS' if _scan_ok else 'FAIL', '' if _scan_ok else ';'.join(_scan_hits[:5])))
    scf = glob.glob(RV + f'自检结果_{D8}.txt') or glob.glob(RV + '自检结果*.txt')
    if scf:
        lines = open(scf[0], encoding='utf-8').read().rstrip().splitlines()
        # drop old total / prior WA07 packaging lines then re-append
        body = [l for l in lines if not l.startswith('合计 ') and not l.startswith(('PASS\tWA07:', 'FAIL\tWA07:', 'PASS\tWA07·5.14:', 'FAIL\tWA07·5.14:', 'PASS\tWA08·5.16:', 'FAIL\tWA08·5.16:', 'PASS\tWA07·5.16:', 'FAIL\tWA07·5.16:', 'PASS\tWA08·格式锁定:', 'FAIL\tWA08·格式锁定:'))]
        for name, st, note in extra:
            body.append(f'{st}\t{name}\t{note}')
        n_pass = sum(1 for l in body if l.startswith('PASS\t'))
        n_tot = sum(1 for l in body if l.startswith(('PASS\t', 'FAIL\t')))
        body.append(f'合计 {n_pass}/{n_tot} PASS')
        open(scf[0], 'w', encoding='utf-8').write('\n'.join(body) + '\n')
        print('\n'.join(f'{st}\t{name}\t{note}' for name, st, note in extra))
        print(f'合计 {n_pass}/{n_tot} PASS')
        sc_pass, sc_total = n_pass, n_tot
    else:
        sc_pass = sc_total = None
        print('WARN: no self-check file to append WA07 asserts')
    if not dash_ok or not diff_ok or _fmt2:
        raise SystemExit('WA07 packaging assertions FAILED: ' + ','.join(detail))

    # summary json for parent report
    gaps = json.load(open(os.path.join(inp, 'gap_list.json'), encoding='utf-8')).get('gaps', [])
    # newprod count
    nrec = None
    for j in glob.glob(out + '新品推荐/去重统计_*.json'):
        nrec = json.load(open(j, encoding='utf-8')).get('推荐合计')
    # self-check
    scf = glob.glob(RV + f'自检结果_{D8}.txt') or glob.glob(RV + '自检结果*.txt')
    sc_pass = sc_total = None
    if scf:
        L = open(scf[0], encoding='utf-8').read().splitlines()
        sc_total = sum(1 for l in L if l.startswith(('PASS', 'FAIL')))
        sc_pass = sum(1 for l in L if l.startswith('PASS'))
    summary = {
        'store': cfg['store_full'], 'short': SH, 'mt_id': cfg['mt_id'],
        'store_score': st_score.get('总分'), 'store_grade': st_score.get('等级'), 'completeness': st_score.get('数据完整度'),
        'huopan_score': hp_score.get('总分'), 'huopan_grade': hp_score.get('等级'),
        'newprod': nrec, 'gaps': gaps,
        'selfcheck_pass': sc_pass, 'selfcheck_total': sc_total,
        'zip_single': ZI,
        'review_pngs': sorted(glob.glob(RV + '*.png')),
        'store_closed': cfg.get('store_closed'),
        'review_staging_only': review_staging, 'published': False,
    }
    json.dump(summary, open(out + 'BATCH_SUMMARY.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))

if __name__ == '__main__':
    main()
