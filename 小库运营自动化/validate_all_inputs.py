#!/usr/bin/env python3
"""WA08·5.16＋5.17 诊断数据全量门禁（写死）：
  5.16: E 表 + 页面读数 R + 天气 齐才能出包
  5.17: 活动与报价（A1 进行中明细 / A2 待报名全量规则 / A3 每款建议活动价）齐，
        且摘要「匹配 N/M」与明细实算一致，才能出包。
用法:
  python3 validate_all_inputs.py --raw /workspace/feidong_20261106 [--mt-id 32454665] [--store 肥东店]
  python3 validate_all_inputs.py --raw ... --scan-outputs /workspace/out_feidong_20261106
退出码 0=通过；2=硬门禁失败（不出包）。
也可: from validate_all_inputs import validate_all
"""
from __future__ import annotations
import argparse, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from validate_core_exports import validate as validate_exports  # 5.14 E1–E8

# 5.16 必取页面读数 / 天气（看板每一模块所需）
REQUIRED_PAGE_ITEMS = [
    ('R1', '推广页/推广流水'),
    ('R2', '活动待报名/营销分析'),
    ('R3', '违规中心'),
    ('R4', '商品管家'),
    ('R5', '资质/证照'),
    ('R6', '配送设置'),
    ('R7', '营业时长'),
    ('R8', '体验分/商家等级页'),
    ('R9', '站内信'),
    ('W1', '天气'),
]

# 允许的终态：已取；或平台客观「无数据/未开通/页面无入口」（须附截图证明字段）
OK_STATUS = {
    '已取', 'ok', 'OK', 'done',
    '无数据', '后台无数据', '任务执行无数据',
    '未开通', '页面无入口', '平台无此入口',
}
BAD_STATUS_SUBSTR = ('未取', '失败', '未读', '超时', '报错', '空白', '缺')

# 输出扫描禁词（看板/PDF 文本不得出现）
FORBIDDEN_OUTPUT = re.compile(r'(页面未取|未取|未读到|未读)')


def _find_exports(raw: str):
    cands = [
        os.path.join(raw, 'exports'),
        os.path.join(raw, 'pipeline_raw', 'exports'),
    ]
    parent = os.path.dirname(raw.rstrip('/'))
    # raw 本身就是 pipeline_raw 时
    sib = os.path.join(parent, 'exports')
    if sib not in cands:
        cands.append(sib)
    for d in cands:
        if os.path.isdir(d) and any(
            x.endswith(('.csv', '.xlsx', '.xls')) for x in os.listdir(d)
        ):
            return d
    return None


def _find_page_reads(raw: str):
    """返回 (page_reads.json path or None, weather.json path or None, dir)."""
    dirs = [
        os.path.join(raw, 'page_reads'),
        os.path.join(os.path.dirname(raw.rstrip('/')), 'page_reads'),
        os.path.join(raw, '..', 'page_reads'),
    ]
    # also if raw is pipeline_raw, sibling page_reads under store root
    store_root = raw.rstrip('/')
    if store_root.endswith('pipeline_raw'):
        dirs.insert(0, os.path.join(os.path.dirname(store_root), 'page_reads'))
    pr = wx = pr_dir = None
    for d in dirs:
        d = os.path.abspath(d)
        if not os.path.isdir(d):
            continue
        pr_dir = d
        jp = os.path.join(d, 'page_reads.json')
        wp = os.path.join(d, 'weather.json')
        if os.path.isfile(jp):
            pr = jp
        if os.path.isfile(wp):
            wx = wp
        if pr or wx:
            break
    return pr, wx, pr_dir


def _status_ok(st: str, item: dict) -> tuple[bool, str]:
    s = (st or '').strip()
    if not s:
        return False, '状态为空'
    if s in OK_STATUS:
        # 客观无数据类须有证明字段（截图或 proof）
        if s in ('无数据', '后台无数据', '任务执行无数据', '未开通', '页面无入口', '平台无此入口'):
            proof = item.get('proof') or item.get('截图') or item.get('screenshot') or item.get('note')
            if not proof:
                return False, f'状态={s} 但缺截图/证明（proof）'
        return True, s
    # 含坏词
    for bad in BAD_STATUS_SUBSTR:
        if bad in s:
            return False, f'状态={s}'
    # 其他未知
    return False, f'未知状态={s}（只接受 已取 / 无数据|未开通|页面无入口+证明）'


def _check_e9_e10(ex_dir: str, mt_id=None, root=None) -> list[str]:
    issues = []
    # E9：服务分析
    e9 = glob.glob(os.path.join(ex_dir, '*服务分析*.csv')) + glob.glob(os.path.join(ex_dir, 'E9_*.csv'))
    e9 = [p for p in e9 if os.path.getsize(p) > 0]
    if not e9:
        # WA08·2026-11-10 Suwa t322：本店后台无E9导出入口 → 只认 sha 绑定的本店 Suwa 豁免授权（见 wa08_rule_policy.e9_exempt）
        _ok, _note = False, ''
        if mt_id is not None:
            try:
                from wa08_rule_policy import e9_exempt
                for _r in [x for x in (root, os.path.dirname(os.path.abspath(ex_dir)), os.path.dirname(os.path.dirname(os.path.abspath(ex_dir)))) if x]:
                    _ok, _note = e9_exempt(_r, mt_id)
                    if _ok: break
            except ImportError:
                pass
        if not _ok:
            issues.append('缺 E9 门店服务分析指标明细（或文件大小为 0）' + (f'；{_note}' if _note and _note != '无E9豁免授权文件' else ''))
    # E10：缺货明细；允许「后台无数据」标记文件
    e10 = glob.glob(os.path.join(ex_dir, '*缺货*.csv')) + glob.glob(os.path.join(ex_dir, 'E10_*.csv'))
    e10_ok = any(os.path.getsize(p) > 0 for p in e10)
    e10_nodata = (
        os.path.isfile(os.path.join(ex_dir, 'E10_后台无数据.txt'))
        or os.path.isfile(os.path.join(ex_dir, 'E10_NODATA.md'))
        or any('无数据' in os.path.basename(p) for p in glob.glob(os.path.join(ex_dir, 'E10*')))
    )
    # 也认 page_reads / export_index 旁路标记：由调用方把 e10_missing 写入 page_reads meta
    if not e10_ok and not e10_nodata:
        issues.append('缺 E10 缺货商品明细（若平台「任务执行无数据」请落盘 E10_后台无数据.txt 并附证明）')
    return issues


def _load_page_items(pr_path: str) -> dict:
    data = json.load(open(pr_path, encoding='utf-8'))
    by_id = {}
    for it in data.get('items') or []:
        by_id[it.get('id')] = it
    # also allow dict form
    if not by_id and isinstance(data.get('reads'), dict):
        for k, v in data['reads'].items():
            if isinstance(v, dict):
                by_id[k] = {'id': k, **v}
            else:
                by_id[k] = {'id': k, 'status': str(v)}
    return by_id



# ---------- WA08·5.17 活动与报价数据门禁 ----------
MATCH_CLAIM_RE = re.compile(
    r'(?:参考成本)?匹配\s*(\d+)\s*/\s*(\d+)'
)
# A2: declare page/total count
A2_TOTAL_RE = re.compile(
    r'(?:页面总数|待报名总数|活动总数|声明总数|total|page_total)\s*[:：=]\s*(\d+)',
    re.I,
)
A2_ACT_RE = re.compile(
    r'(?:^|\n)\s*(?:#{1,6}\s*)?(?:活动|待报名)\s*[:：]?\s*(\d+)|(?:^|\n)\s*[-*]\s*(?:活动ID|活动id|act[_ ]?id)\s*[:：]',
    re.I,
)


def _find_activity_dir(raw: str):
    """Locate exports_activity/ under store raw (or siblings)."""
    raw = os.path.abspath(raw.rstrip('/') + '/')
    cands = [
        os.path.join(raw, 'exports_activity'),
        os.path.join(raw, 'pipeline_raw', 'exports_activity'),
        os.path.join(os.path.dirname(raw.rstrip('/')), 'exports_activity'),
    ]
    if raw.rstrip('/').endswith('pipeline_raw'):
        cands.insert(0, os.path.join(os.path.dirname(raw.rstrip('/')), 'exports_activity'))
    for d in cands:
        d = os.path.abspath(d)
        if os.path.isdir(d):
            return d
    return None


def _is_nodata_marker(path: str) -> bool:
    bn = os.path.basename(path)
    return any(k in bn for k in ('后台无数据', 'NODATA', '无数据'))


def _data_rows(path: str):
    """表格数据行数（不含首行表头）；读不了返回 None（不当作 0）。"""
    bn = path.lower()
    try:
        if bn.endswith(('.xlsx', '.xls')):
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True); ws = wb.active
            try: ws.reset_dimensions()
            except AttributeError: pass
            n = sum(1 for r in ws.iter_rows(values_only=True) if any(v not in (None, '') for v in r)); wb.close()
            return max(n - 1, 0)
        if bn.endswith(('.csv', '.tsv')):
            with open(path, encoding='utf-8-sig', errors='ignore') as f:
                return max(sum(1 for line in f if line.strip()) - 1, 0)
    except Exception:
        return None
    return None


def _check_a1(act_dir: str) -> list[str]:
    """A1: 进行中活动商品明细 — 下载表(csv/xlsx) 或 全页截图(png/jpg)，或后台无数据+证明。"""
    issues = []
    keys = ('A1', '进行中', '在售折扣', '单品折扣', '超值单品', '神价', '活动商品', '折扣商品')
    tables = []
    for pat in ('*.csv', '*.xlsx', '*.xls', '*.tsv', '*.json'):
        tables.extend(glob.glob(os.path.join(act_dir, pat)))
    tables = [
        f for f in tables
        if os.path.getsize(f) > 0 and not _is_nodata_marker(f)
        and not any(k in os.path.basename(f) for k in ('A2_', 'A3_', '待报名', '报价'))
    ]
    # WA08·2026-11-10：待报名准入清单（子活动清单/准入原表）不是 A1；只有表头、0 行商品的导出不算 A1 明细
    tables = [f for f in tables if not any(k in os.path.basename(f) for k in ('子活动清单', '准入'))]
    tables = [f for f in tables if _data_rows(f) != 0]
    a1_tables = [f for f in tables if any(k in os.path.basename(f) for k in keys)] or tables
    shots = []
    for pat in ('*.png', '*.jpg', '*.jpeg', '*.webp'):
        shots.extend(glob.glob(os.path.join(act_dir, pat)))
    a1_shots = [
        f for f in shots
        if os.path.getsize(f) > 10_000  # 全页截图应明显大于图标
        and any(k in os.path.basename(f) for k in keys)
    ]
    nodata = [
        p for p in glob.glob(os.path.join(act_dir, '*'))
        if os.path.isfile(p) and _is_nodata_marker(p)
        and (os.path.basename(p).startswith('A1_') or any(k in os.path.basename(p) for k in keys))
    ]
    if a1_tables or a1_shots:
        return issues
    if nodata:
        ok_proof = any(os.path.getsize(n) > 20 for n in nodata) or bool(a1_shots) or bool(shots)
        if ok_proof:
            return issues
        issues.append('A1 标记后台无数据但缺证明（文件过短且无截图）')
        return issues
    issues.append('缺 A1 进行中活动商品明细（exports_activity/ 下 csv|xlsx 下载表，或 A1/超值/折扣 全页截图，或 A1_后台无数据 证明）')
    return issues


def _count_a2_activities(md_text: str) -> tuple[int, int | None]:
    """Return (counted_activities, declared_total_or_None)."""
    declared = None
    m = A2_TOTAL_RE.search(md_text)
    if m:
        declared = int(m.group(1))
    # count activity blocks: lines starting with ### 活动 / - 活动ID / 「活动N」
    counts = set()
    for i, line in enumerate(md_text.splitlines()):
        s = line.strip()
        if re.match(r'#{1,6}\s*活动\s*\d+', s):
            counts.add(i)
        elif re.match(r'[-*]\s*活动\s*[:：]', s) or re.match(r'[-*]\s*活动ID\s*[:：]', s, re.I):
            counts.add(i)
        elif re.match(r'^\d+[\.、]\s*.+', s) and ('活动' in md_text[:200] or True):
            # numbered list under activities — only if file looks like activity list
            pass
    # also count fenced blocks with 活动ID
    id_hits = re.findall(r'活动\s*ID\s*[:：]\s*\S+', md_text, flags=re.I)
    id_hits += re.findall(r'活动id\s*[:：]\s*\S+', md_text, flags=re.I)
    id_hits += re.findall(r'act(?:ivity)?[_ ]?id\s*[:：=]\s*\S+', md_text, flags=re.I)
    n = max(len(counts), len(set(id_hits)))
    # fallback: count markdown headings that look like activity titles after a 待报名 marker
    if n == 0:
        heads = re.findall(r'^#{2,6}\s+.+$', md_text, flags=re.M)
        # exclude the doc title / 规则 / 说明 headings
        heads = [h for h in heads if not re.search(r'规则说明|总览|目录|后台无数据', h)]
        if len(heads) >= 1:
            n = len(heads)
    return n, declared


def _check_a2(act_dir: str) -> list[str]:
    issues = []
    md = os.path.join(act_dir, 'A2_待报名活动规则.md')
    nodata = os.path.join(act_dir, 'A2_后台无数据.md')
    nodata2 = os.path.join(act_dir, 'A2_后台无数据.txt')
    if os.path.isfile(nodata) or os.path.isfile(nodata2):
        path = nodata if os.path.isfile(nodata) else nodata2
        if os.path.getsize(path) > 20:
            return issues
        issues.append('A2 标记后台无数据但证明过短')
        return issues
    if not os.path.isfile(md):
        issues.append('缺 A2_待报名活动规则.md（待报名全量＋每活动规则／准入清单）')
        return issues
    if os.path.getsize(md) < 40:
        issues.append('A2_待报名活动规则.md 过短，不像完整规则清单')
        return issues
    body = open(md, encoding='utf-8', errors='ignore').read()
    n, declared = _count_a2_activities(body)
    if declared is None:
        issues.append('A2_待报名活动规则.md 未声明页面总数／待报名总数（需含「待报名总数: N」或「页面总数: N」）')
    elif n != declared:
        issues.append(f'A2 待报名条数与声明总数不一致：明细约 {n} 条，声明 {declared} 条')
    elif declared == 0 and n == 0:
        # empty is ok only with 后台无数据 wording
        if '后台无数据' not in body and '无待报名' not in body:
            issues.append('A2 声明总数为 0 但未写明后台无数据／无待报名')
    # each activity should have some rule/price hint — soft check: require 规则 or 价格 or 折扣 or 准入 somewhere
    if declared and declared > 0:
        if not re.search(r'规则|价格|折扣|准入|可报', body):
            issues.append('A2 全文未见规则／价格／折扣／准入字样，缺少每活动规则或准入清单')
    return issues


def _load_a3_rows(path: str) -> list[dict]:
    """Load A3 quote table as list of dicts."""
    bn = os.path.basename(path).lower()
    if bn.endswith('.json'):
        data = json.load(open(path, encoding='utf-8'))
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            for k in ('rows', 'items', 'data', 'candidates', '报价'):
                if isinstance(data.get(k), list):
                    return [x for x in data[k] if isinstance(x, dict)]
            return [data]
        return []
    if bn.endswith(('.xlsx', '.xls')):
        try:
            import openpyxl
        except ImportError:
            # fallback: treat as present but unreadable → caller handles
            return [{'_unreadable': True, 'path': path}]
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            headers = [str(c).strip() if c is not None else '' for c in next(rows_iter)]
        except StopIteration:
            return []
        out = []
        for row in rows_iter:
            d = {}
            empty = True
            for i, h in enumerate(headers):
                if not h:
                    continue
                v = row[i] if i < len(row) else None
                if v is not None and str(v).strip() != '':
                    empty = False
                d[h] = v
            if not empty:
                out.append(d)
        return out
    if bn.endswith(('.csv', '.tsv')):
        import csv
        delim = '\t' if bn.endswith('.tsv') else ','
        with open(path, encoding='utf-8-sig', errors='ignore') as f:
            r = csv.DictReader(f, delimiter=delim)
            return [dict(row) for row in r]
    return []


def _a3_row_ok(row: dict) -> bool:
    if row.get('_unreadable'):
        return False
    # suggested price keys
    price_keys = ('建议活动价', '建议价', '报名价', '活动价建议', 'suggested_price', 'quote')
    reason_keys = ('原因', '不可报原因', '不可改原因', 'reason', '备注', '说明', '状态')
    for k in price_keys:
        for rk, rv in row.items():
            if k in str(rk) and rv is not None and str(rv).strip() not in ('', 'None'):
                return True
    for k in reason_keys:
        for rk, rv in row.items():
            if k in str(rk) and rv is not None and str(rv).strip() not in ('', 'None'):
                # explicit reason counts
                return True
    # 可执行=否 with 无参考成本 style
    for rk, rv in row.items():
        if '可执行' in str(rk) and str(rv).strip() in ('否', '否（无参考成本）', '否(无参考成本)'):
            return True
    return False


def _a3_match_counts(rows: list[dict]) -> tuple[int, int] | None:
    """Compute matched/total for 参考成本 from rows if possible."""
    if not rows or rows[0].get('_unreadable'):
        return None
    import math,re
    price_names=('参考供货价','参考成本','采购价','ref_cost','成本')
    present=False;matched=0
    for row in rows:
        keys=[k for k in row if any(n in str(k) for n in price_names) and not any(x in str(k) for x in ('依据','来源','备注','匹配','毛利','说明','标签'))]
        if not keys:continue
        present=True
        v=row[keys[0]]
        try:
            text=str(v).replace('¥','').replace('￥','').replace(',','').strip()
            m=re.fullmatch(r'(\d+(?:\.\d+)?)(?:元)?',text)
            if m and math.isfinite(float(m.group(1))):matched+=1
        except (TypeError,ValueError):pass
    return (matched,len(rows)) if present else None


def _check_a3(act_dir: str) -> tuple[list[str], tuple[int, int] | None]:
    issues = []
    cands = []
    for pat in ('A3_*.xlsx', 'A3_*.xls', 'A3_*.json', 'A3_*.csv', '*报价*.xlsx', '*报价*.json', '*建议活动价*.xlsx', '*建议活动价*.json'):
        cands.extend(glob.glob(os.path.join(act_dir, pat)))
    cands = [c for c in cands if os.path.isfile(c) and os.path.getsize(c) > 0]
    nodata = [
        p for p in glob.glob(os.path.join(act_dir, 'A3*'))
        if os.path.isfile(p) and _is_nodata_marker(p)
    ]
    if not cands:
        if nodata and os.path.getsize(nodata[0]) > 20:
            return issues, None
        issues.append('缺 A3 报价表（A3_*.xlsx|json 或 *报价*；每行须有建议活动价或明确原因）')
        return issues, None
    # validate first usable
    rows = _load_a3_rows(cands[0])
    if rows and rows[0].get('_unreadable'):
        issues.append(f'A3 表无法读取（缺 openpyxl？）: {os.path.basename(cands[0])}')
        return issues, None
    if not rows:
        issues.append(f'A3 表无数据行: {os.path.basename(cands[0])}')
        return issues, None
    bad = 0
    for row in rows:
        if not _a3_row_ok(row):
            bad += 1
    if bad:
        issues.append(f'A3 有 {bad}/{len(rows)} 行缺少建议活动价或明确原因（文件 {os.path.basename(cands[0])}）')
    counts = _a3_match_counts(rows)
    return issues, counts


def _check_activity_gate(raw: str) -> tuple[list[str], dict]:
    """5.17 checks. Returns (issues, detail)."""
    detail = {'exports_activity': None, 'a3_match': None}
    issues = []
    act = _find_activity_dir(raw)
    detail['exports_activity'] = act
    if not act:
        issues.append('缺 exports_activity/ 目录（5.17 A1/A2/A3 活动与报价门禁）')
        return issues, detail
    issues.extend(_check_a1(act))
    issues.extend(_check_a2(act))
    a3_issues, a3_match = _check_a3(act)
    issues.extend(a3_issues)
    detail['a3_match'] = a3_match
    return issues, detail


def check_match_claims(text: str, a3_match: tuple[int, int] | None) -> list[str]:
    """If text claims 匹配 N/M, require equality with a3_match when available; always flag 30/30-style when a3 says otherwise."""
    issues = []
    if not text:
        return issues
    for m in MATCH_CLAIM_RE.finditer(text):
        n, tot = int(m.group(1)), int(m.group(2))
        if a3_match is None:
            # no A3 counts — still fail if we cannot verify? only when A3 present
            continue
        an, at = a3_match
        if n != an or tot != at:
            issues.append(f'匹配声明 {n}/{tot} 与 A3 明细实算 {an}/{at} 不一致（原文片段「{m.group(0)}」）')
    return issues


def validate_all(raw: str, mt_id=None, store=None, e10_nodata_ok=False):
    """返回 (ok, issues, detail)."""
    issues = []
    detail = {'raw': raw, 'exports': None, 'page_reads': None, 'weather': None}
    raw = os.path.abspath(raw.rstrip('/') + '/')

    ex = _find_exports(raw)
    detail['exports'] = ex
    if not ex:
        issues.append('找不到 exports 目录（E1–E8）')
    else:
        ok_e, iss_e, det_e = validate_exports(ex, mt_id=mt_id, store=store)
        detail['exports_detail'] = det_e
        if not ok_e:
            issues.extend([f'[E表] {x}' for x in iss_e])
        # E9 / E10
        e910 = _check_e9_e10(ex, mt_id=mt_id, root=raw)
        if e10_nodata_ok:
            e910 = [x for x in e910 if 'E10' not in x]
            detail['e10'] = 'config.e10_missing=true → 记后台无数据'
        else:
            # 若 page_reads meta 声明 e10_missing
            pass
        issues.extend([f'[E9/E10] {x}' for x in e910])

    pr_path, wx_path, pr_dir = _find_page_reads(raw)
    detail['page_reads'] = pr_path
    detail['weather'] = wx_path
    detail['page_reads_dir'] = pr_dir

    if not pr_path:
        issues.append('缺 page_reads/page_reads.json（5.16 页面读数清单）')
        by_id = {}
    else:
        try:
            by_id = _load_page_items(pr_path)
            meta = json.load(open(pr_path, encoding='utf-8'))
            if meta.get('e10_missing') or (meta.get('meta') or {}).get('e10_missing'):
                # 去掉刚才 E10 缺失
                issues = [x for x in issues if 'E10' not in x]
                detail['e10'] = 'page_reads 声明 e10_missing'
        except Exception as e:
            issues.append(f'page_reads.json 无法读取: {e}')
            by_id = {}

    for rid, rname in REQUIRED_PAGE_ITEMS:
        if rid == 'W1':
            # weather 单独文件或 items 内 W1
            if wx_path and os.path.getsize(wx_path) > 20:
                try:
                    w = json.load(open(wx_path, encoding='utf-8'))
                    st = w.get('status') or ('已取' if w.get('daily') else '未取')
                    ok_s, msg = _status_ok(st, w)
                    detail.setdefault('page_status', {})[rid] = msg
                    if not ok_s:
                        issues.append(f'[天气] {rname}: {msg}')
                    elif not (w.get('daily') or w.get('summary_7d')):
                        issues.append(f'[天气] weather.json 无 daily/summary_7d')
                except Exception as e:
                    issues.append(f'[天气] weather.json 解析失败: {e}')
            else:
                it = by_id.get('W1') or {}
                st = it.get('status') or '未取'
                ok_s, msg = _status_ok(st, it)
                detail.setdefault('page_status', {})[rid] = msg
                if not ok_s:
                    issues.append(f'[天气] {rname}: {msg}（且无 weather.json）')
            continue

        it = by_id.get(rid)
        if not it:
            issues.append(f'[页面] 缺 {rid} {rname}')
            detail.setdefault('page_status', {})[rid] = '缺条目'
            continue
        st = it.get('status') or it.get('状态') or ''
        ok_s, msg = _status_ok(st, it)
        detail.setdefault('page_status', {})[rid] = msg
        if not ok_s:
            issues.append(f'[页面] {rid} {rname}: {msg}')

    # ---- WA08·5.17 活动与报价 ----
    act_issues, act_detail = _check_activity_gate(raw)
    detail['activity'] = act_detail
    for x in act_issues:
        issues.append(f'[5.17活动] {x}')

    ok = not issues
    detail['ok'] = ok
    detail['issues'] = issues
    return ok, issues, detail


def scan_outputs(out_dir: str, a3_match=None):
    from wa08_text import scan
    counts = [a3_match] if a3_match is not None else []
    hits = []
    stages = [os.path.join(out_dir, 'stage', tag) for tag in ('internal', 'franchisee')]
    if not all(os.path.isdir(x) for x in stages):
        return False, ['缺内/外stage，不能按无输出放行']
    for d in stages:
        hits.extend(scan(d, counts))
    return not hits, hits


def main():
    ap = argparse.ArgumentParser(description='WA08 5.16＋5.17 诊断数据全量硬门禁（含活动与报价）')
    ap.add_argument('--raw', required=True, help='门店原始目录，如 /workspace/feidong_20261106')
    ap.add_argument('--mt-id', default=None)
    ap.add_argument('--store', default=None)
    ap.add_argument('--e10-nodata', action='store_true', help='本店 E10 平台无数据（已核实）')
    ap.add_argument('--scan-outputs', default=None, help='可选：扫描已生成包文本禁词')
    ap.add_argument('--json-out', default=None)
    a = ap.parse_args()

    ok, issues, detail = validate_all(
        a.raw, mt_id=a.mt_id, store=a.store, e10_nodata_ok=a.e10_nodata
    )
    print(f"[5.16/5.17] raw={a.raw}")
    print(f"  exports: {detail.get('exports')}")
    print(f"  page_reads: {detail.get('page_reads')}")
    print(f"  weather: {detail.get('weather')}")
    print(f"  exports_activity: {(detail.get('activity') or {}).get('exports_activity')}")
    print(f"  a3_match: {(detail.get('activity') or {}).get('a3_match')}")
    for rid, msg in (detail.get('page_status') or {}).items():
        print(f"  {rid}: {msg}")

    scan_ok, hits = True, []
    if a.scan_outputs:
        a3_match = (detail.get('activity') or {}).get('a3_match')
        scan_ok, hits = scan_outputs(a.scan_outputs, a3_match=a3_match)
        detail['output_scan'] = {'ok': scan_ok, 'hits': hits[:50]}
        if not scan_ok:
            for h in hits[:30]:
                issues.append(f'[输出扫描] {h}')
            ok = False

    if ok:
        print('[5.16/5.17] PASS 诊断全量齐（E+R+天气＋活动报价），允许出包')
        rc = 0
    else:
        print('[5.16/5.17] FAIL 数据未齐 → 不出任何包（内部/加盟商）；先自查自试，仍不行报 Suwa')
        for i in issues:
            print(f'  - {i}')
        rc = 2

    if a.json_out:
        json.dump(detail, open(a.json_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    sys.exit(rc)


if __name__ == '__main__':
    main()
