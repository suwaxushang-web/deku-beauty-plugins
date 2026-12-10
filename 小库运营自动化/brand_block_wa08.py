# -*- coding: utf-8 -*-
"""WA08 5.9（Suwa 2026-11-10 16:44 t323，全店通用）：门店补充推荐／新品推荐一律不推进口一二线美妆品牌
（含小样、旅行装）；国产品牌不受影响。货盘已移除也要在推荐流水线里再过滤一遍；出包检查命中即不出包。

名单 = Suwa t323 指定 29 个（至少）＋ 小新 t145u/t146u/t148u 预览「品牌名单」已判一线/二线 46 个（不含「待定品牌」）。
匹配：品牌栏／规范品牌栏／品名，中英文别名都匹配；短英文（TF、MAC、NARS、POLA、CPB、YSL）按词边界、区分大小写，
3C数码板块不按短英文匹配（防 TF卡、Mac 配件误杀）；「后」只按 Whoo／后Whoo／天气丹／拱辰享 或品牌栏恰为「后」匹配。
"""
import re

RULE = 'WA08 5.9 Suwa t323：进口一二线美妆品牌不推荐（含小样/旅行装）'
# 规范名: (中文/英文别名…)；短英文别名另列 SHORT
BRANDS = {
    '雅诗兰黛': ('雅诗兰黛', 'Estee Lauder', 'Estée Lauder', 'EsteeLauder'),
    '兰蔻': ('兰蔻', 'Lancome', 'Lancôme'),
    '圣罗兰YSL': ('圣罗兰', 'Yves Saint Laurent', 'YSL'),
    'SK-II': ('SK-II', 'SK-Ⅱ', 'SKII', 'SK-2', 'SK2', 'SK－II'),
    '植村秀': ('植村秀', 'shu uemura', 'shuuemura'),
    '迪奥': ('迪奥', 'Dior'),
    '香奈儿': ('香奈儿', 'Chanel'),
    '娇兰': ('娇兰', 'Guerlain'),
    '资生堂': ('资生堂', 'Shiseido'),
    '肌肤之钥CPB': ('肌肤之钥', 'Clé de Peau', 'Cle de Peau', 'CPB'),
    '海蓝之谜': ('海蓝之谜', 'La Mer', 'LAMER'),
    '科颜氏': ('科颜氏', "Kiehl's", 'Kiehls', 'Kiehl'),
    '碧欧泉': ('碧欧泉', 'Biotherm'),
    '赫莲娜': ('赫莲娜', 'Helena Rubinstein', 'HR赫莲娜'),
    '娇韵诗': ('娇韵诗', 'Clarins'),
    '欧舒丹': ('欧舒丹', "L'Occitane", 'L’Occitane', 'Loccitane', 'L Occitane'),
    '魅可MAC': ('魅可', 'M·A·C', 'MAC'),
    '纳斯NARS': ('纳斯', 'NARS', 'Nars'),
    '阿玛尼': ('阿玛尼', 'Giorgio Armani', 'Armani'),
    '汤姆福特TF': ('汤姆福特', 'Tom Ford', 'TomFord', 'TF'),
    '芭比波朗': ('芭比波朗', 'Bobbi Brown', 'BobbiBrown'),
    '倩碧': ('倩碧', 'Clinique'),
    '悦木之源': ('悦木之源', 'Origins'),
    '宝丽POLA': ('宝丽', 'POLA'),
    '黛珂': ('黛珂', 'Cosme Decorte', 'Decorte', 'DECORTÉ'),
    '雪花秀': ('雪花秀', 'Sulwhasoo'),
    '后Whoo': ('Whoo', '后Whoo', '天气丹', '拱辰享'),
    '修丽可': ('修丽可', 'SkinCeuticals', 'Skinceuticals'),
    # 小新预览（一线/二线，已判定；待定品牌不在内）
    'Creed': ('恺芮得', '克雷德', 'Creed'),
    '古驰': ('古驰', 'Gucci'),
    '宝格丽': ('宝格丽', 'Bvlgari', 'Bulgari'),
    '巴宝莉': ('巴宝莉', 'Burberry'),
    '普拉达': ('普拉达', 'Prada'),
    '爱马仕': ('爱马仕', 'Hermès', 'Hermes'),
    '祖玛珑': ('祖玛珑', 'Jo Malone', 'JoMalone'),
    '纪梵希': ('纪梵希', 'Givenchy'),
    '范思哲': ('范思哲', 'Versace'),
    '三熹玉3CE': ('三熹玉', '3CE'),
    '伊丽莎白雅顿': ('伊丽莎白雅顿', '雅顿', 'Elizabeth Arden'),
    '兰芝': ('兰芝', 'Laneige'),
    '卡诗': ('卡诗', 'Kérastase', 'Kerastase'),
    '奇士美': ('奇士美', 'Kiss Me', 'KissMe'),
    '安热沙': ('安热沙', 'Anessa'),
    '玫珂菲': ('玫珂菲', 'Make Up For Ever', 'MakeUpForEver', 'MUFE'),
    '珂莱欧': ('珂莱欧', 'CLIO'),
    '馥蕾诗': ('馥蕾诗',),
}
SHORT = {'TF', 'MAC', 'NARS', 'Nars', 'POLA', 'CPB', 'YSL', '3CE', 'CLIO', 'MUFE', 'SK2'}
EXACT_BRAND_FIELD = {'后': '后Whoo'}
NOT_BEFORE = {'纳斯': '维', '魅可': '唐'}  # 维纳斯(Venus 吉列)、唐魅可(国产) 不是 NARS/MAC
NOT_AFTER = {'TF': '卡', '宝丽': '来|金', '雅顿': ''}

def _pat(alias):
    a = re.escape(alias)
    if alias in SHORT:
        neg = NOT_AFTER.get(alias, '')
        return re.compile(r'(?<![A-Za-z0-9])' + a + r'(?![A-Za-z0-9' + ('' if not neg else '') + r'])' + (f'(?!{neg})' if neg else ''))
    if re.fullmatch(r'[\x00-\x7f’ÉéèôÔ·]+', alias):
        return re.compile(r'(?<![A-Za-z])' + a + r'(?![A-Za-z])', re.I)
    neg = NOT_AFTER.get(alias); nb = NOT_BEFORE.get(alias)
    return re.compile((f'(?<!{nb})' if nb else '') + a + (f'(?!{neg})' if neg else ''))

_PATS = [(canon, alias, alias in SHORT, _pat(alias)) for canon, al in BRANDS.items() for alias in al]

def _s(v):
    s = '' if v is None else str(v)
    return '' if s.strip().lower() in ('nan', 'none') else s

def hit(brand=None, name=None, std_brand=None, module=None):
    """命中返回 (规范品牌, 命中别名, 命中字段)；未命中 None。"""
    for f, v in (('品牌', brand), ('规范品牌', std_brand)):
        t = _s(v).strip()
        if t in EXACT_BRAND_FIELD: return EXACT_BRAND_FIELD[t], t, f
    short_ok = str(module or '') != '3C数码'
    for f, v in (('规范品牌', std_brand), ('品牌', brand), ('品名', name)):
        t = _s(v)
        if not t: continue
        for canon, alias, short, p in _PATS:
            if short and not short_ok: continue
            for m in p.finditer(t):
                if f == '品名' and re.match(r'\s*(同款|平替|替代|代替|对标)', t[m.end():]): continue  # 「Dior同款」等国产平替宣传语不算该品牌
                return canon, alias, f
    return None

def row_hit(r):
    g = r.get if hasattr(r, 'get') else (lambda k, d=None: d)
    return hit(g('品牌'), g('品名') if g('品名') is not None else g('商品名称'), g('规范品牌'), g('模块') if g('模块') is not None else g('板块'))

def filter_df(df):
    """返回 (保留df, 剔除明细list)。"""
    import pandas as pd
    if df is None or not len(df): return df, []
    keep = []; rm = []
    for i, r in df.iterrows():
        h = row_hit(r)
        keep.append(h is None)
        if h: rm.append({'品名': r.get('品名', r.get('商品名称')), '品牌': r.get('品牌'), '命中品牌': h[0], '命中别名': h[1], '命中字段': h[2]})
    return df.loc[pd.Series(keep, index=df.index)], rm

def scan_rows(rows):
    """出包检查：rows 为推荐行（dict/Series，含 品牌/商品名称/板块）；返回命中列表。命中即不出包。"""
    out = []
    for r in rows:
        h = row_hit(r)
        if h: out.append(f"{r.get('商品名称') or r.get('品名')}→{h[0]}({h[2]}:{h[1]})")
    return out

def gate_tables(tables, sheet):
    """出包硬拦截：tables={受众: {sheet名: DataFrame}}；sheet=第3表名。返回问题列表（空=通过）。
    检查第3表全部推荐行（门店补充/新品推荐/超值单品区/新品可用）；「建议重新上架」是本店自有商品重新上架，不在 t323 范围。"""
    bad = []
    for aud, t in (tables or {}).items():
        d = (t or {}).get(sheet)
        if d is None or not len(d): continue
        part = d['分区'].astype(str) if '分区' in d else None
        reco = d if part is None else d.loc[~part.str.contains('重新上架')]
        h = scan_rows([r for _, r in reco.iterrows()])
        if h: bad.append(f'{aud}推荐含进口一二线美妆品牌{len(h)}款(5.9 t323，不出包): ' + '；'.join(h[:5]))
    return bad
