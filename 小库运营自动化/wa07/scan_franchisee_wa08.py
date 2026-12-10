#!/usr/bin/env python3
"""WA08 franchisee scanner, invoked by normal pipeline; every text/xlsx/PDF, fail on extraction errors."""
import sys,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
# 格式资料目录的同名镜像也可直接执行，统一使用现行流水线提取器。
_current=Path(__file__).resolve().parents[2]/'06_门店诊断流程包/scripts'
if _current.is_dir():sys.path.insert(0,str(_current))
from wa08_text import pack_files,extract,RULE_CITATION
# 11-07：只保护内部方法；成本、货盘来源、供应商、他店数据公开。
BAN=['纪律全文','铁律源码','权重','阈值','满分','公式','分档','封顶','红线','强转化','强曝光','强覆盖','强利润','1+2+3+4','待定阈值','等级区间','档位分界','算法推导','条款号','规则出处','等级分数区间']
# 看不见2.0 is a real product name, not a rule citation; 不见 is a verb.
PAT=re.compile(r'WA\s*0?\d+|(?:条款|按|(?<!不)见|第)\s*\d+\.\d+(?:\.\d+)?|(?:S|A|B|C|D)\s*[≥≤]\s*\d|得分\s*/\s*满分|(?<![\d.])(?!20\d{2}\.(?:0?[1-9]|1[0-2])\.(?:0?[1-9]|[12]\d|3[01])(?![\d.]))\d+\.\d+\.\d+(?![\d.])|相似度[^\n]{0,12}\d|(?:得分率|等级|档位)[^\n]{0,15}[≥≤<>]\s*\d')
def scan(path):
    p=Path(path); fs=pack_files(p) if p.is_dir() else [p]; hits=[]
    if not fs: return ['整套包为空']
    if p.is_dir():
        for f in p.rglob('*'):
            if f.is_file() and f.suffix=='.json' and not re.search(r'(?:货盘诊断|货盘评分|评分历史|货盘执行建议|零元福利不改价审计|活动与报价_A1_A2_A3)\.json$',f.name):hits.append(f'{f}:非白名单JSON')
            if f.is_file() and f.suffix=='.pdf':hits.append(f'{f}:Suwa t244u禁止PDF')
            if f.is_file() and (f.suffix in {'.py','.pyc','.js','.sh','.mm','.opml','.docx'} or '执行纪律' in f.name or '脑图' in f.name): hits.append(f'{f}: 禁带文件')
    for f in fs:
        try:
            t=extract(f)
            if f.suffix.lower()=='.xlsx':
                import openpyxl
                wb=openpyxl.load_workbook(f,read_only=True,data_only=False)
                if any(c.data_type=='f' for ws in wb for row in ws for c in row):hits.append(f'{f}:公式单元格')
                wb.close()
        except Exception as e: hits.append(f'{f}:提取失败 {e}');continue
        prose=t.replace('纪律全文不随包','依据文件不随包')
        if f.suffix.lower()=='.xlsx':
            # WA08·2026-11-09：商品名/规格/活动名是平台原文（如「红线丝袜」），不按内部方法词误拦；其余列照扫。
            import openpyxl
            NAMECOLS={'商品名称','规格名称','得库商品名','品名','活动名称','活动名','子活动名称','规格'}
            wb=openpyxl.load_workbook(f,read_only=True,data_only=True);parts=[]
            for ws in wb:
                hdr=None
                for row in ws.iter_rows(values_only=True):
                    if hdr is None:hdr=[str(x or '') for x in row];parts.append(' '.join(hdr));continue
                    parts.append(' '.join(str(v) for k,v in zip(hdr,row) if v is not None and k not in NAMECOLS))
            wb.close();prose='\n'.join(parts).replace('纪律全文不随包','依据文件不随包')
        for word in BAN:
            if word in prose: hits.append(f'{f}:{word}')
        for m in RULE_CITATION.finditer(t): hits.append(f'{f}:条款编号 {m.group()}')
        for m in PAT.finditer(t): hits.append(f'{f}:内部口径 {m.group()}')
    return hits
if __name__=='__main__':
    h=[]
    for p in sys.argv[1:]: h.extend(scan(p))
    print('\n'.join(h) if h else 'PASS franchisee scanner (all text/xlsx/PDF)');sys.exit(2 if h else 0)
