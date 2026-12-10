# 加盟商版看板外发扫描（5.6／5.12.5／5.13.4）：命中即 FAIL。用法: python3 scan_franchisee_wa07.py a.html [b.html ...]
import sys, re
BAN = ['权重', '阈值', '满分', '公式', '分档', '封顶', '红线', '相似度', '≥85', '70–85', '待定', '得库国贸', '多店汇总', '标准库',
       '强转化', '强曝光', '强覆盖', '强利润', '1+2+3+4', 'WA0', '4.9', '4.10', '5.12', '5.13', '5.6', '5.9', '<script']
CLAUSE = re.compile(r'(?<![\d.¥%])(?:4\.(?:9|10)|5\.(?:6|9|12|13))(?![\d%])')
ok = True
for f in sys.argv[1:]:
    s = open(f, encoding='utf-8').read()
    s = re.sub(r'data:image/[^"\')]+', '', s)
    t = re.sub(r'<style.*?</style>', '', s, flags=re.S); t = re.sub(r'<[^>]+>', ' ', t)
    hits = []
    for w in BAN:
        if w in ('4.9', '4.10', '5.12', '5.13', '5.6', '5.9'): continue
        src = s if w == '<script' else t
        if w in src: hits.append(w)
    # 条款号：只在「第x条/条款/见 x.x」语境中判命中（价格、比例中的 4.9 等不算）
    for m in re.finditer(r'(?:见|第|条款|按)\s*(4\.(?:9|10)|5\.(?:6|9|12|13))', t): hits.append('条款号' + m.group(1))
    print(('PASS ' if not hits else 'FAIL ') + f, hits)
    ok &= not hits
print('SCAN_OK', ok); sys.exit(0 if ok else 1)
