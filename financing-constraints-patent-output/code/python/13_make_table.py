# -*- coding: utf-8 -*-
"""由 Stata 导出的 bench_coef.csv / bench_stat.csv 生成期刊三线表 Word 文档"""
import csv, os
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

OUT = r"C:\Users\32639\WorkBuddy\金融大数据\output"
COEF = os.path.join(OUT, "bench_coef.csv")
STAT = os.path.join(OUT, "bench_stat.csv")
DOCX = os.path.join(OUT, "表1_基准回归_融资约束与专利产出.docx")

# ---------- 读取 ----------
coef = {}
with open(COEF, encoding="utf-8") as f:
    for r in csv.DictReader(f):
        coef[(r["model"], r["var"])] = (float(r["b"]), float(r["se"]), float(r["p"]))

stat = {}
with open(STAT, encoding="utf-8") as f:
    for r in csv.DictReader(f):
        stat[r["model"]] = r

MODELS = ["m1", "m2", "m3", "m4", "m5", "m6"]
VARS = ["SA", "lnSize", "Lev", "ROA", "Growth", "Cashflow", "ATO",
        "lnBoard", "Indep", "Dual", "Top1", "TobinQ", "lnAge", "INST", "Mshare", "_cons"]
LABEL = {
    "SA": "SA（融资约束）", "lnSize": "企业规模", "Lev": "资产负债率", "ROA": "总资产收益率",
    "Growth": "营业收入增长率", "Cashflow": "现金流比率", "ATO": "总资产周转率",
    "lnBoard": "董事会规模", "Indep": "独立董事占比", "Dual": "两职合一",
    "Top1": "第一大股东持股", "TobinQ": "托宾Q值", "lnAge": "上市年限",
    "INST": "机构投资者持股", "Mshare": "管理层持股", "_cons": "常数项",
}


def star(p):
    return "***" if p < 0.01 else ("**" if p < 0.05 else ("*" if p < 0.1 else ""))


def cell_text(model, var):
    if (model, var) not in coef:
        return None, None
    b, se, p = coef[(model, var)]
    t = b / se
    return f"{b:.3f}{star(p)}", f"({t:.2f})"


# ---------- 文档 ----------
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(2.5)
sec.top_margin = sec.bottom_margin = Cm(2.5)

style = doc.styles["Normal"]
style.font.name = "Times New Roman"
style.font.size = Pt(9)
style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")


def set_run(run, size=9, bold=False, cn="宋体", west="Times New Roman"):
    run.font.name = west
    run.font.size = Pt(size)
    run.bold = bold
    run._element.rPr.rFonts.set(qn("w:eastAsia"), cn)


def set_border(cell, edge, sz=8, val="single"):
    tcPr = cell._tc.get_or_add_tcPr()
    borders = tcPr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tcPr.append(borders)
    el = borders.find(qn(f"w:{edge}"))
    if el is None:
        el = OxmlElement(f"w:{edge}")
        borders.append(el)
    el.set(qn("w:val"), val)
    el.set(qn("w:sz"), str(sz))
    el.set(qn("w:space"), "0")
    el.set(qn("w:color"), "000000")


def write_cell(cell, text, align="center", bold=False, size=9, second=None):
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER,
                   "left": WD_ALIGN_PARAGRAPH.LEFT}[align]
    pf = p.paragraph_format
    pf.space_before = Pt(1)
    pf.space_after = Pt(1)
    pf.line_spacing = 1.0
    r = p.add_run(text)
    set_run(r, size=size, bold=bold)
    if second:
        r.add_break()
        r2 = p.add_run(second)
        set_run(r2, size=size, bold=False)


# 表题
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(4)
r = p.add_run("表1　融资约束对企业专利产出的影响：基准回归结果")
set_run(r, size=10.5, bold=True)

nrow = 2 + len(VARS) + 5
table = doc.add_table(rows=nrow, cols=7)
table.alignment = WD_TABLE_ALIGNMENT.CENTER
table.autofit = False

# 取消默认边框
tblPr = table._tbl.tblPr
borders = OxmlElement("w:tblBorders")
for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
    el = OxmlElement(f"w:{edge}")
    el.set(qn("w:val"), "none")
    el.set(qn("w:sz"), "0")
    borders.append(el)
tblPr.append(borders)

widths = [Cm(3.4)] + [Cm(1.95)] * 6
for row in table.rows:
    for i, c in enumerate(row.cells):
        c.width = widths[i]

# 表头两行
write_cell(table.cell(0, 0), "变量", bold=True)
header_top = table.cell(0, 1).merge(table.cell(0, 3))
write_cell(header_top, "专利申请量 ln(1+申请数)", bold=True)
header_top2 = table.cell(0, 4).merge(table.cell(0, 6))
write_cell(header_top2, "专利授权量 ln(1+授权数)", bold=True)

write_cell(table.cell(1, 0), "")
for i in range(6):
    write_cell(table.cell(1, i + 1), f"({i+1})")

# 变量行
for j, v in enumerate(VARS):
    row = 2 + j
    write_cell(table.cell(row, 0), LABEL[v], align="left")
    for i, m in enumerate(MODELS):
        b, t = cell_text(m, v)
        write_cell(table.cell(row, i + 1), b if b else "", second=t)

# 固定效应与统计量
base = 2 + len(VARS)
fe_rows = [
    ("企业固定效应", ["是"] * 6),
    ("年份固定效应", ["是"] * 6),
    ("行业×年份固定效应", ["否", "否", "是", "否", "否", "是"]),
]
for k, (name, vals) in enumerate(fe_rows):
    write_cell(table.cell(base + k, 0), name, align="left")
    for i, val in enumerate(vals):
        write_cell(table.cell(base + k, i + 1), val)

write_cell(table.cell(base + 3, 0), "观测值", align="left")
for i, m in enumerate(MODELS):
    write_cell(table.cell(base + 3, i + 1), f"{int(float(stat[m]['N'])):,}")

write_cell(table.cell(base + 4, 0), "调整 R²", align="left")
for i, m in enumerate(MODELS):
    write_cell(table.cell(base + 4, i + 1), f"{float(stat[m]['r2_a']):.3f}")

# 三线：顶线、表头下线、底线
for c in table.rows[0].cells:
    set_border(c, "top", sz=12)
for c in table.rows[1].cells:
    set_border(c, "bottom", sz=8)
for c in table.rows[nrow - 1].cells:
    set_border(c, "bottom", sz=12)

# 注释
p = doc.add_paragraph()
p.paragraph_format.space_before = Pt(4)
p.paragraph_format.line_spacing = 1.15
note = ("注：被解释变量分别为 ln(1+企业当年专利申请数量) 与 ln(1+企业当年专利授权数量)；"
        "核心解释变量 SA 为 SA 指数的绝对值，取值越大表示企业面临的融资约束越强。"
        "括号内为聚类到企业层面的稳健 t 值；***、**、* 分别表示在 1%、5%、10% 的水平上显著。"
        "第（1）、（4）列仅控制企业与年份双向固定效应，第（2）、（5）列在此基础上加入企业层面控制变量，"
        "第（3）、（6）列进一步加入行业×年份交互固定效应。样本为 2011—2024 年沪深 A 股非金融业、"
        "非 ST/PT 上市公司，连续变量已在 1% 和 99% 分位缩尾。"
        "数据来源：上市公司控制变量库、《上市公司融资约束（2000—2025）》、《企业专利申请与获得数量》。")
r = p.add_run(note)
set_run(r, size=8)

doc.save(DOCX)
print("saved:", DOCX)
