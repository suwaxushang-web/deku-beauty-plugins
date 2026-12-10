"""Fail-closed text extraction for pack files; PDF via pdftotext, xlsx every cell."""
from pathlib import Path
import re, subprocess, html
import openpyxl
SUFFIXES={'.html','.htm','.md','.txt','.csv','.json','.xlsx','.pdf'}
def extract(p):
    p=Path(p)
    if p.suffix.lower()=='.pdf':
        r=subprocess.run(['pdftotext','-layout',str(p),'-'],capture_output=True,text=True,timeout=90,check=True)
        if not r.stdout.strip(): raise ValueError('PDF无可提取文本，不能跳过扫描')
        return r.stdout
    if p.suffix.lower()=='.xlsx':
        wb=openpyxl.load_workbook(p,read_only=True,data_only=False)
        text='\n'.join(ws.title+'\n'+'\n'.join('\t'.join(str(v) if v is not None else '' for v in r) for r in ws.iter_rows(values_only=True)) for ws in wb)
        wb.close(); return text
    s=p.read_text(encoding='utf-8-sig',errors='strict')
    if p.suffix.lower() in {'.html','.htm'}:
        s=re.sub(r'data:image/[^"\')]+','',s)
        s=re.sub(r'<style\b.*?</style>','',s,flags=re.S|re.I)
        s=html.unescape(re.sub(r'<[^>]+>',' ',s))
    return s

def pack_files(d):
    return sorted(p for p in Path(d).rglob('*') if p.is_file() and p.suffix.lower() in SUFFIXES)
BAD=re.compile(r'页面未取|未取|未读|(?<![A-Za-z0-9_])(?:nan|None|NaN|TODO)(?![A-Za-z0-9_])')
def scan(d,match_counts=None):
    hits=[]
    for p in pack_files(d):
        # Code is not report prose. All prose including README and PDF is scanned.
        try: t=extract(p)
        except Exception as e: hits.append(f'{p}: 提取失败 {e}'); continue
        m=BAD.search(t)
        if m: hits.append(f'{p}: 禁词 {m.group()}')
        for m in re.finditer(r'(?:参考成本)?匹配\s*(\d+)\s*/\s*(\d+)',t):
            got=tuple(map(int,m.groups()))
            if not match_counts or got not in {tuple(x) for x in match_counts}:
                hits.append(f'{p}: 匹配声明 {got} 与逐表实算 {match_counts} 不一致或无法核对')
    return hits

# 西厂复核修正：裸多级条款号与有语义上下文的二级条款号；4.9元/5.12折/4.9%为经营事实。
RULE_CITATION=re.compile(r'(?<![\d.])(?:2|4|5)\.\d+\.\d+(?:\.\d+)*(?![\d.])|(?:条款|规则|章节|按|第|(?<!不)见|新)\s*(?:2|4|5)\.\d+(?:\.\d+)*(?![\d.])|(?<![\d.])(?:2|4|5)\.\d+(?:\.\d+)*(?=条|口径|规则|章节|款)')
