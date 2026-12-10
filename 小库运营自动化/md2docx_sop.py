import re, sys, copy
import docx
from docx.shared import RGBColor, Pt
from docx.oxml.ns import qn
src, base, out = sys.argv[1:4]
d = docx.Document(base)
body = d.element.body
for el in list(body):
    if el.tag.endswith('sectPr'): continue
    body.remove(el)
styles = {s.name for s in d.styles}
RED = RGBColor(0xC0, 0, 0)
def add_runs(p, text, red):
    parts = re.split(r'(\*\*[^*]+\*\*)', text)
    for part in parts:
        if not part: continue
        bold = part.startswith('**') and part.endswith('**')
        t = part[2:-2] if bold else part
        t = t.replace('`', '')
        r = p.add_run(t)
        if bold: r.bold = True
        if red: r.font.color.rgb = RED
def para(text, style, red):
    if style not in styles: style = 'List Bullet 3' if 'List Bullet 3' in styles else 'List Bullet'
    p = d.add_paragraph(style=style)
    add_runs(p, text, red); return p
lines = open(src, encoding='utf-8').read().split('\n')
i = 0
in_wa4_block = False
cur_red = False
while i < len(lines):
    ln = lines[i]
    if not ln.strip() or ln.strip() == '---': i += 1; continue
    red = '【WA05】' in ln
    if ln.startswith('# '):
        para(ln[2:], 'Title', False)
    elif ln.startswith('> '): para(ln[2:], 'Normal', False)
    elif ln.startswith('### '): para(ln[4:], 'Heading 3', red); cur_red = red
    elif ln.startswith('## '): para(ln[3:], 'Heading 2', red); cur_red = red
    elif ln.lstrip().startswith('|'):
        rows = []
        while i < len(lines) and lines[i].lstrip().startswith('|'):
            cells = [c.strip() for c in lines[i].strip().strip('|').split('|')]
            if not all(re.fullmatch(r'-+', c) for c in cells): rows.append(cells)
            i += 1
        t = d.add_table(rows=len(rows), cols=len(rows[0]))
        try: t.style = 'Table Grid'
        except Exception: pass
        for ri, row in enumerate(rows):
            for ci, c in enumerate(row):
                cell = t.cell(ri, ci); cell.text = ''
                r = cell.paragraphs[0].add_run(c); r.font.size = Pt(9)
                if cur_red or '【WA05】' in c: r.font.color.rgb = RED
                if ri == 0: r.bold = True
        continue
    else:
        m = re.match(r'^( *)- (.*)$', ln)
        n = re.match(r'^( *)(\d+)\. (.*)$', ln)
        if m:
            lvl = len(m.group(1)) // 2 + 1
            st = 'List Bullet' if lvl == 1 else f'List Bullet {min(lvl,3)}'
            text = m.group(2)
            if lvl > 3: text = '· ' * (lvl - 3) + text
            # child lines of a WA03 parent are also WA03 changes
            para(text, st, red or (in_wa4_block and len(m.group(1)) > wa_indent and '【WA05】' not in ln and '【WA03】' not in ln and '【WA02】' not in ln))
        elif n:
            para(n.group(2) + '. ' + n.group(3), 'List Number' if 'List Number' in styles else 'List Bullet', red or (in_wa4_block and '【WA03】' not in ln))
        else:
            para(ln, 'Normal', red)
    # track WA03 parent block for coloring children
    m2 = re.match(r'^( *)- ', ln)
    if m2:
        ind = len(m2.group(1))
        if '【WA05】' in ln and not ln.startswith('#'):
            if not (in_wa4_block and ind > wa_indent):
                in_wa4_block, wa_indent = True, ind
        elif in_wa4_block and ind <= wa_indent:
            in_wa4_block = False
    elif ln.startswith('#'):
        in_wa4_block = False
        if '【WA05】' in ln and ln.startswith('### '):
            in_wa4_block, wa_indent = True, -1
    i += 1
d.core_properties.title = '门店诊断数据包 · 标准流程包（草案）'
d.core_properties.revision = 5
d.save(out)
print('saved', out)
