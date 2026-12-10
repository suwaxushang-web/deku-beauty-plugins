#!/usr/bin/env python3
"""解析商家上传的商品表（美团闪购「下载全部商品」导出 xlsx/csv；淘宝闪购未核实，按同义词匹配后请商家确认）。
输出统一字段：商品名, 规格, 条码, 品类(一级), 品牌, 售价, 库存, 状态(在售/库存为0/已下架), 违规提示, 原类目
字段说明依据《商品表导出入口与字段说明（公开版）》2026-11-05；列名以后台为准。
"""
import csv, os, re

# 美团闪购导出列名（已核实）；其后为同义词（淘宝闪购等未核实来源，匹配后须请商家确认）
COLS = {
 '商品名': ['商品名称', '商品名', '商品标题', '宝贝标题', '名称'],
 '规格': ['规格名称', '规格', 'sku名称'],
 '条码': ['条形码(upc/ean等)', '条形码', '条码', 'upc', '商品条码', '69码'],
 '售价': ['价格', '售价', '销售价', '零售价', '标价'],
 '库存': ['库存', '库存数量', '可售库存'],
 '状态': ['售卖状态', '上下架状态', '商品状态', '状态'],
 '类目': ['商品类目名称', '类目', '平台类目', '叶子类目'],
 '店内分类': ['店内分类', '店铺分类'],
 '品牌': ['品牌', '品牌名称'],
 '违规下架': ['违规下架'], '合规状态': ['合规状态'], '审核状态': ['审核状态'],
}
MT_KEYS = {'商品名称', '售卖状态', '条形码(upc/ean等)', '价格', '库存'}

# 平台三级类目/店内分类 → 热销货盘一级类目（关键词归类；归不上的记"未归类"，请商家确认）
LEAF = [
 ('个护电器', ['吹风','卷发棒','直发','夹板','剃须','电动牙刷','冲牙','洁牙器','美容仪','脱毛仪']),
 ('美容护肤', ['面膜','精华','面霜','乳液','爽肤水','化妆水','洁面','洗面','卸妆','防晒','眼霜','护肤','套装','面部','鼻贴','唇膜','润唇']),
 ('彩妆香水', ['口红','唇釉','唇膏','粉底','气垫','眼影','眼线','睫毛','眉','腮红','高光','修容','定妆','粉扑','美妆蛋','化妆刷','香水','美甲','假睫毛','彩妆','遮瑕','隔离','妆前']),
 ('个人洗护', ['洗发','护发','发膜','沐浴','身体乳','护手','牙膏','牙刷','漱口','卫生巾','护垫','棉条','止汗','脱毛','男士','洗护','发圈','染发']),
 ('家庭清洁', ['洗衣','清洁剂','纸巾','湿巾','抽纸','驱蚊','芳香','除湿']),
 ('家居日用', ['收纳','日用','一次性','雨伞','镜']),
 ('服饰鞋包', ['内衣','内裤','袜','打底','胸贴','饰品','包']),
 ('手机通讯', ['数据线','充电','耳机','手机']),
]
def map_cat(*names):
    for n in names:
        for c, kws in LEAF:
            if n and any(k in n for k in kws): return c
    return '未归类'

def _read_rows(path):
    # 美团「下载全部商品」xlsx 在 openpyxl read_only 下常被读成单列；优先用 pandas 读全列。
    if path.lower().endswith(('.xlsx', '.xlsm')):
        try:
            import pandas as pd
            df = pd.read_excel(path, header=None, dtype=str)
            return [[('' if v is None or (isinstance(v, float) and pd.isna(v)) else str(v)) for v in row] for row in df.values.tolist()]
        except Exception:
            import openpyxl
            ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
            return [[('' if v is None else str(v)) for v in row] for row in ws.iter_rows(values_only=True)]
    for enc in ('utf-8-sig', 'gbk', 'gb18030'):
        try: return list(csv.reader(open(path, encoding=enc)))
        except UnicodeDecodeError: continue
    raise ValueError('无法识别文件编码')

def _num(v):
    try: return float(str(v).replace(',', '').strip())
    except: return None

def parse(path, catalog_index=None):
    rows = _read_rows(path)
    head = [h.strip() for h in rows[0]]
    col = {}
    for k, alts in COLS.items():
        for a in alts:
            hit = next((i for i, h in enumerate(head) if h.lower() == a.lower()), None)
            if hit is not None: col[k] = hit; break
    is_mt = MT_KEYS <= set(head)
    data = rows[1:]
    # 美团闪购导出第 2 行为字段说明：库存列不是数字即视为说明行，跳过
    skipped = False
    if data and ('库存' in col) and _num(data[0][col['库存']]) is None:
        data = data[1:]; skipped = True
    g = lambda r, k: (r[col[k]].strip() if k in col and col[k] < len(r) else '')
    out = []
    for r in data:
        if not any(x.strip() for x in r): continue
        st, q = g(r, '状态'), _num(g(r, '库存'))
        if st in ('已下架', '下架'): s = '已下架'
        elif q is not None and q <= 0: s = '库存为0'
        else: s = '在售'
        bc = g(r, '条码')
        cat, cbrand = '', ''
        if catalog_index:
            for b in re.split(r'[,，;；\s]+', bc):
                if b in catalog_index: cat, cbrand = catalog_index[b]; break
        if not cat: cat = map_cat(g(r, '类目'), g(r, '店内分类'), g(r, '商品名'))
        vio = '；'.join(x for x in (
            '违规下架：' + g(r, '违规下架') if g(r, '违规下架') not in ('', '否', '无', '-') else '',
            '合规状态：' + g(r, '合规状态') if g(r, '合规状态') not in ('', '合规', '正常', '无', '-') else '',
            '审核状态：' + g(r, '审核状态') if g(r, '审核状态') not in ('', '审核通过', '通过', '无', '-') else '') if x)
        out.append({'商品名': g(r, '商品名'), '规格': g(r, '规格'), '条码': bc, '品类': cat, '品牌': g(r, '品牌') or cbrand,
                    '售价': g(r, '售价'), '库存': '' if q is None else str(int(q)),
                    '状态': s, '违规提示': vio, '原类目': g(r, '类目')})
    meta = {'来源': '美团闪购导出' if is_mt else '未核实来源（同义词匹配，请商家确认列对应关系，以后台为准）',
            '识别列': {k: head[i] for k, i in col.items()}, '跳过说明行': skipped, '行数': len(out)}
    return out, meta
