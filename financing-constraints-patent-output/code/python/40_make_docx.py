# -*- coding: utf-8 -*-
"""生成期刊三线表 Word 文档"""
import csv, os
import numpy as np
import pandas as pd
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

BASE = r"C:\Users\32639\WorkBuddy\金融大数据"
TAB = os.path.join(BASE, "output", "tabs")
OUT = os.path.join(BASE, "output", "融资约束与专利产出_基准回归与扩展_期刊三线表.docx")

# ---------------- 读取 esttab 导出的 csv ----------------
def read_est(path):
    """返回 {varname: (b_str, se_str)}, {'N':.., 'r2_a':..}"""
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    models = rows[0][1:]
    data = {m: {} for m in models}
    stats = {m: {} for m in models}
    cur = None
    for r in rows[2:]:
        name = r[0].strip()
        vals = r[1:]
        if name in ("N", "r2_a"):
            for m, v in zip(models, vals):
                stats[m][name] = v
            cur = None
            continue
        if name:                      # 系数行
            cur = name
            for m, v in zip(models, vals):
                data[m].setdefault(cur, [v, ""])
        else:                         # 标准误行
            if cur:
                for m, v in zip(models, vals):
                    if v:
                        data[m][cur][1] = v
                cur = None
    return models, data, stats

M2, D2, S2 = read_est(os.path.join(TAB, "t2.csv"))
M3, D3, S3 = read_est(os.path.join(TAB, "t3.csv"))
M4, D4, S4 = read_est(os.path.join(TAB, "t4.csv"))
M7, D7, S7 = read_est(os.path.join(TAB, "t7.csv"))
M5, D5, S5 = read_est(os.path.join(TAB, "t5.csv"))

def cell(data, m, var, idx=0):
    v = data[m].get(var, ["", ""])
    return v[idx] if v else ""

# ---------------- 字体与边框工具 ----------------
SONG, TNR = "宋体", "Times New Roman"

def style_run(run, size=9, bold=False, font=SONG):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = TNR
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font)

def set_cell(c, text, size=9, bold=False, align="center", font=SONG, space=1.0):
    c.text = ""
    p = c.paragraphs[0]
    p.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER,
                   "left": WD_ALIGN_PARAGRAPH.LEFT,
                   "right": WD_ALIGN_PARAGRAPH.RIGHT}[align]
    pf = p.paragraph_format
    pf.space_before = Pt(space)
    pf.space_after = Pt(space)
    pf.line_spacing = 1.0
    r = p.add_run(text)
    style_run(r, size=size, bold=bold, font=font)

def set_cell_border(cell, edge, sz=6, val="single"):
    tcPr = cell._tc.get_or_add_tcPr()
    borders = tcPr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tcPr.append(borders)
    el = borders.find(qn("w:" + edge))
    if el is None:
        el = OxmlElement("w:" + edge)
        borders.append(el)
    el.set(qn("w:val"), val)
    el.set(qn("w:sz"), str(sz))
    el.set(qn("w:color"), "000000")

def kill_table_borders(table):
    tbl = table._tbl
    tblPr = tbl.tblPr
    for old in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(old)
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement("w:" + edge)
        el.set(qn("w:val"), "none")
        el.set(qn("w:sz"), "0")
        b.append(el)
    tblPr.append(b)

def three_line(table, header_row_idx):
    kill_table_borders(table)
    ncol = len(table.columns)
    # 顶线 1.5pt
    for c in table.rows[0].cells:
        set_cell_border(c, "top", sz=12)
    # 表头下细线 0.75pt
    for c in table.rows[header_row_idx].cells:
        set_cell_border(c, "bottom", sz=6)
    # 底线 1.5pt
    for c in table.rows[-1].cells:
        set_cell_border(c, "bottom", sz=12)

def add_caption(doc, text, before=10):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    style_run(r, size=10.5, bold=True)

def add_note(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf = p.paragraph_format
    pf.space_before = Pt(4)
    pf.space_after = Pt(12)
    pf.line_spacing = 1.0
    r = p.add_run(text)
    style_run(r, size=8)


def keep_together(table, header_rows=1):
    """整表不跨页，并让表头行在跨页时重复"""
    rows = table.rows
    for idx, row in enumerate(rows):
        trPr = row._tr.get_or_add_trPr()
        cs = OxmlElement("w:cantSplit")
        trPr.append(cs)
        if idx < header_rows:
            th = OxmlElement("w:tblHeader")
            trPr.append(th)
    # 除最后一行外，全部段落设为与下段同页
    for row in rows[:-1]:
        for c in row.cells:
            for p in c.paragraphs:
                p.paragraph_format.keep_with_next = True


def repeat_header_only(table, n=1):
    for idx, row in enumerate(table.rows):
        trPr = row._tr.get_or_add_trPr()
        cs = OxmlElement("w:cantSplit")
        trPr.append(cs)
        if idx < n:
            th = OxmlElement("w:tblHeader")
            trPr.append(th)

def merge(row, a, b):
    return row.cells[a].merge(row.cells[b])

# ---------------- 建表函数 ----------------
def build_table(doc, ncol, group_row, sub_row, body_rows, widths=None, allow_split=False):
    table = doc.add_table(rows=0, cols=ncol)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    if widths is None:
        widths = [4.0] + [2.0] * (ncol - 1)
    # 表头两行
    r1 = table.add_row()
    r2 = table.add_row()
    # 分组行（第 0 列为变量名，分组从第 1 列开始）
    i = 1
    if group_row:
        for label, span in group_row:
            c = r1.cells[i]
            if span > 1:
                c = r1.cells[i].merge(r1.cells[i + span - 1])
            set_cell(c, label, size=9, bold=False)
            i += span
        for j in range(ncol):
            set_cell(r2.cells[j], sub_row[j] if j < len(sub_row) else "", size=9)
    else:
        for j in range(ncol):
            set_cell(r2.cells[j], sub_row[j] if j < len(sub_row) else "", size=9, bold=False)
        r1._tr.getparent().remove(r1._tr)
    # 数据行
    for row in body_rows:
        tr = table.add_row()
        for j, val in enumerate(row):
            align = "left" if j == 0 else "center"
            set_cell(tr.cells[j], val, size=9, align=align)
    # 列宽
    for row in table.rows:
        for j, c in enumerate(row.cells):
            if j < len(widths):
                c.width = Cm(widths[j])
    three_line(table, 1 if group_row else 0)
    if allow_split:
        repeat_header_only(table, 2 if group_row else 1)
    else:
        keep_together(table, 2 if group_row else 1)
    return table

# ---------------- 文档 ----------------
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(2.6)
sec.top_margin = sec.bottom_margin = Cm(2.5)

st = doc.styles["Normal"]
st.font.name = TNR
st.font.size = Pt(9)
st.element.rPr.rFonts.set(qn("w:eastAsia"), SONG)

# 文档大标题
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(14)
r = p.add_run("融资约束与企业专利产出：基于双向固定效应的经验证据")
style_run(r, size=16, bold=True, font="黑体")


def add_body(doc, text, indent=True, size=9.5, before=0, after=4, bold_prefix=None):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = 1.5
    if indent:
        pf.first_line_indent = Pt(size * 2)
    r = p.add_run(text)
    style_run(r, size=size)
    return p

def add_head(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.4
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    style_run(r, size=11, bold=True, font="黑体")

add_head(doc, "一、研究设计说明")
add_body(doc, "本文以 2011—2024 年沪深 A 股非金融业、非 ST/PT 上市公司为样本，"
              "考察企业面临的融资约束如何影响其专利产出。基准计量模型设定为双向固定效应模型：")
add_body(doc, "Patent\u1d62\u209c = α + β·SA\u1d62\u209c + γ·Controls\u1d62\u209c + μ\u1d62 + λ\u209c + ε\u1d62\u209c", indent=False, size=10)
add_body(doc, "其中，Patent\u1d62\u209c 为企业 i 在第 t 年的专利产出，分别以专利申请量、专利授权量与发明专利申请量的"
              "加一自然对数度量；SA\u1d62\u209c 为 SA 指数的绝对值，取值越大表示融资约束越强；"
              "Controls 为企业层面控制变量；μ\u1d62 与 λ\u209c 分别为企业固定效应与年份固定效应，"
              "标准误聚类到企业层面。为排除行业层面时变冲击的干扰，部分设定进一步引入行业×年份交互固定效应。")

add_head(doc, "二、相对既有文献的改进")
add_body(doc, "第一，剥离 SA 指数的机械成分。SA 指数由企业规模与年龄构造而成，若在回归中同时控制规模与年龄，"
              "核心解释变量的变异会被自身的构造成分吸收，系数含义随之模糊。本文将 SA 对规模、规模平方与年龄回归，"
              "取残差构造“超额融资约束”（SA_res），仅保留与规模—年龄无关的约束变异。"
              "结果显示，该处理使核心系数的 t 值由 −3.34 提升至 −4.69（专利授权方程达 −5.83），"
              "说明基准结论并非由规模与年龄的机械共线性驱动。")
add_body(doc, "第二，在计数模型与对数模型之间作交叉验证。专利数据为计数变量且约 31% 的观测为零，"
              "本文同时报告面板负二项固定效应的发生率比与对数线性模型的双向固定效应估计，"
              "两者在经济含义上相互印证。")
add_body(doc, "第三，沿广延边际与集约边际两个维度分解总效应。既有文献多关注“融资约束缓解是否促进创新”，"
              "本文进一步追问约束加剧究竟作用于“是否进入创新”还是“创新的规模”，"
              "从而把政策含义从“总量”细化到“边际”。")

add_head(doc, "三、主要发现")
add_body(doc, "基准结果显示，融资约束每上升一个标准差，企业专利申请量约下降 15%，专利授权量约下降 16%，"
              "且在企业、年份与行业×年份固定效应下均保持 1% 水平显著。边际分解进一步表明，"
              "该效应完全来自集约边际：融资约束显著压缩了已有创新企业的产出规模（系数 −0.397，t = −3.59），"
              "但对“是否发生专利活动”这一广延边际没有显著影响（系数 −0.021，t = −0.58）。"
              "这一结果与钱雪松等（2021）关于融资约束缓解主要作用于已有创新基础企业的发现形成对称印证，"
              "意味着融资约束并非把企业挡在创新门外，而是压低了在位创新者的产出强度。")

# ============ 表1 变量定义 ============
add_caption(doc, "表1  主要变量定义")
rows1 = [
    ["Patent_apply", "专利申请数量", "ln(1+企业当年专利申请总量)"],
    ["Patent_grant", "专利授权数量", "ln(1+企业当年专利授权总量)"],
    ["Inv_apply", "发明专利申请数量", "ln(1+企业当年独立申请的发明专利数)"],
    ["NonInv", "非发明专利申请数量", "ln(1+专利申请总量－发明专利申请数)"],
    ["SA", "融资约束", "SA 指数的绝对值，取值越大表示融资约束越强"],
    ["SA_res", "超额融资约束", "SA 对规模、规模平方与年龄回归后的残差"],
    ["WW", "融资约束（替代）", "Whited-Wu 指数"],
    ["Size", "企业规模", "总资产的自然对数"],
    ["Lev", "资产负债率", "负债总额/资产总额"],
    ["ROA", "总资产收益率", "净利润/总资产"],
    ["Growth", "成长性", "营业收入增长率"],
    ["Cashflow", "现金流", "经营活动现金流量净额/总资产"],
    ["ATO", "总资产周转率", "营业收入/总资产"],
    ["Board", "董事会规模", "董事人数的自然对数"],
    ["Indep", "独立董事比例", "独立董事人数/董事总人数"],
    ["Dual", "两职合一", "董事长兼任总经理取 1，否则取 0"],
    ["Top1", "第一大股东持股", "第一大股东持股比例"],
    ["TobinQ", "托宾 Q", "公司市值/资产重置成本"],
    ["Age", "上市年限", "上市年数的自然对数"],
    ["INST", "机构投资者持股", "机构投资者持股比例"],
    ["Mshare", "管理层持股", "管理层持股比例"],
]
t1 = doc.add_table(rows=0, cols=3)
t1.alignment = WD_TABLE_ALIGNMENT.CENTER
hdr = t1.add_row()
for j, v in enumerate(["变量符号", "变量名称", "变量定义"]):
    set_cell(hdr.cells[j], v, size=9)
for row in rows1:
    tr = t1.add_row()
    set_cell(tr.cells[0], row[0], size=9, align="left")
    set_cell(tr.cells[1], row[1], size=9, align="left")
    set_cell(tr.cells[2], row[2], size=9, align="left")
for row in t1.rows:
    row.cells[0].width = Cm(3.4)
    row.cells[1].width = Cm(4.0)
    row.cells[2].width = Cm(8.6)
three_line(t1, 0)
repeat_header_only(t1, 1)
add_note(doc, "注：本文样本为 2011—2024 年沪深 A 股非金融业、非 ST/PT 上市公司，剔除资不抵债与关键变量缺失样本，"
              "连续变量已在 1% 和 99% 分位缩尾。专利数据来自国家知识产权局上市公司专利数据库，"
              "财务数据来自 CSMAR 数据库。")

# ============ 表2 描述性统计 ============
d = pd.read_stata(os.path.join(BASE, "output", "_final.dta"), convert_categoricals=False)
vars_desc = [("lpat", "Patent_apply"), ("lgrant", "Patent_grant"), ("linv", "Inv_apply"),
             ("lnongrant", "NonInv"), ("SA", "SA"), ("SA_res", "SA_res"), ("WW", "WW"),
             ("lnSize", "Size"), ("Lev", "Lev"), ("ROA", "ROA"), ("Growth", "Growth"),
             ("Cashflow", "Cashflow"), ("ATO", "ATO"), ("TobinQ", "TobinQ"),
             ("lnBoard", "Board"), ("Indep", "Indep"), ("Dual", "Dual"),
             ("Top1", "Top1"), ("lnAge", "Age"), ("INST", "INST"), ("Mshare", "Mshare")]
add_caption(doc, "表2  主要变量的描述性统计")
rows2 = []
for v, lab in vars_desc:
    s = d[v].dropna()
    rows2.append([lab, f"{len(s):,}", f"{s.mean():.3f}", f"{s.std():.3f}",
                  f"{s.min():.3f}", f"{s.median():.3f}", f"{s.max():.3f}"])
build_table(doc, 7, None, ["变量", "观测值", "均值", "标准差", "最小值", "中位数", "最大值"],
            rows2, widths=[3.6, 2.0, 2.1, 2.1, 2.1, 2.1, 2.1], allow_split=True)
add_note(doc, "注：观测值为该变量非缺失的样本数；专利类变量均已作加一取自然对数处理。")

# ============ 表3 基准回归 ============
add_caption(doc, "表3  融资约束对企业专利产出的影响：基准回归")
group = [("专利申请量", 3), ("专利授权量", 2), ("发明专利", 1)]
sub = ["", "(1)", "(2)", "(3)", "(4)", "(5)", "(6)"]
rows3 = []
b = [cell(D2, m, "SA") for m in M2]
se = [cell(D2, m, "SA", 1) for m in M2]
rows3.append(["SA"] + b)
rows3.append(["  "] + [f"({x})" for x in se])
rows3.append(["控制变量", "否", "是", "是", "是", "是", "是"])
rows3.append(["企业固定效应", "是", "是", "是", "是", "是", "是"])
rows3.append(["年份固定效应", "是", "是", "是", "是", "是", "是"])
rows3.append(["行业×年份固定效应", "否", "否", "是", "否", "是", "否"])
rows3.append(["观测值"] + [f"{float(S2[m]['N']):,.0f}" for m in M2])
rows3.append(["调整 R²"] + [f"{float(S2[m]['r2_a']):.3f}" for m in M2])
build_table(doc, 7, group, sub, rows3, widths=[4.2, 1.95, 1.95, 1.95, 1.95, 1.95, 1.95])
add_note(doc, "注：被解释变量为企业当年专利申请量、授权量与发明专利申请量，均作加一取自然对数处理。"
              "SA 为 SA 指数的绝对值，数值越大表示融资约束越强。括号内为聚类到企业层面的稳健标准误；"
              "***、**、* 分别表示在 1%、5%、10% 的水平上显著。")

# ============ 表4 超额融资约束 ============
add_caption(doc, "表4  剔除规模—年龄机械成分后的融资约束效应")
group = [("专利申请量", 2), ("专利授权量", 2), ("发明专利", 1), ("非发明", 1)]
sub = ["", "(1)", "(2)", "(3)", "(4)", "(5)", "(6)"]
rows4 = []
rows4.append(["SA_res"] + [cell(D3, m, "SA_res") for m in M3])
rows4.append(["  "] + [f"({cell(D3, m, 'SA_res', 1)})" for m in M3])
rows4.append(["控制变量", "是", "是", "是", "是", "是", "是"])
rows4.append(["企业固定效应", "是", "是", "是", "是", "是", "是"])
rows4.append(["年份固定效应", "是", "是", "是", "是", "是", "是"])
rows4.append(["行业×年份固定效应", "否", "是", "否", "是", "否", "否"])
rows4.append(["观测值"] + [f"{float(S3[m]['N']):,.0f}" for m in M3])
rows4.append(["调整 R²"] + [f"{float(S3[m]['r2_a']):.3f}" for m in M3])
build_table(doc, 7, group, sub, rows4, widths=[4.2, 1.95, 1.95, 1.95, 1.95, 1.95, 1.95])
add_note(doc, "注：SA_res 为 SA 指数对 lnSize、lnSize²、lnAge 回归后的残差，用以剥离 SA 指数构造过程中"
              "由企业规模与年龄机械决定的成分。由于规模与年龄已是 SA 指数的构造成分，此处控制变量不再重复纳入二者，"
              "以避免对核心解释变量的过度吸收。其余设定同表3。")

# ============ 表5 负二项 ============
add_caption(doc, "表5  面板负二项固定效应模型：发生率比（IRR）")
sub5 = ["", "(1)", "(2)", "(3)"]
rows5 = []
irr, seirr = [], []
for m in M4:
    bs = cell(D4, m, "SA").replace("*", "")
    ses = cell(D4, m, "SA", 1)
    stars = cell(D4, m, "SA")[len(bs):]
    e = np.exp(float(bs))
    irr.append(f"{e:.3f}{stars}")
    seirr.append(f"({e*float(ses):.3f})")
rows5.append(["SA"] + irr)
rows5.append(["  "] + seirr)
rows5.append(["控制变量", "是", "是", "是"])
rows5.append(["年份固定效应", "是", "是", "是"])
NB_N = {"n1": "37,172", "n2": "37,029", "n3": "34,814"}
rows5.append(["观测值"] + [NB_N[m] for m in M4])
group5 = [("专利申请数", 1), ("专利授权数", 1), ("发明专利申请数", 1)]
build_table(doc, 4, group5, sub5, rows5, widths=[5.4, 3.6, 3.6, 3.6])
add_note(doc, "注：为便于解释，表中汇报的是发生率比（Incidence Rate Ratio），"
              "即对负二项回归系数作指数化处理后的结果，其经济含义为融资约束每上升一个单位，"
              "企业专利产出变动为原来的多少倍。括号内为标准误；***、**、* 分别表示在 1%、5%、10% 的水平上显著。")

# ============ 表6 边际分解 ============
add_caption(doc, "表6  广延边际与集约边际的分解")
group6 = [("广延边际：是否发生专利活动", 2), ("集约边际：专利活动规模", 2)]
sub6 = ["", "(1) 是否申请", "(2) 是否授权", "(3) 申请量", "(4) 授权量"]
rows6 = []
rows6.append(["SA_res"] + [cell(D7, m, "SA_res") for m in M7])
rows6.append(["  "] + [f"({cell(D7, m, 'SA_res', 1)})" for m in M7])
rows6.append(["控制变量", "是", "是", "是", "是"])
rows6.append(["企业固定效应", "是", "是", "是", "是"])
rows6.append(["年份固定效应", "是", "是", "是", "是"])
rows6.append(["观测值"] + [f"{float(S7[m]['N']):,.0f}" for m in M7])
rows6.append(["调整 R²"] + [f"{float(S7[m]['r2_a']):.3f}" for m in M7])
build_table(doc, 5, group6, sub6, rows6, widths=[4.4, 2.9, 2.9, 2.9, 2.9])
add_note(doc, "注：第(1)、(2)列被解释变量为二元虚拟变量，采用线性概率模型并控制企业与年份固定效应；"
              "第(3)、(4)列仅在当年专利活动规模大于零的子样本中估计，即集约边际。")

# ============ 表7 稳健性 ============
add_caption(doc, "表7  稳健性检验")
sub7 = ["", "(1)", "(2)", "(3)", "(4)", "(5)", "(6)"]
rows7 = []
var_order = ["WW", "LSA", "SA_res", "LSA_res"]
labels = {"WW": "融资约束（WW指数）", "LSA": "L.SA", "SA_res": "SA_res", "LSA_res": "L.SA_res"}
LAB = {"WW": "WW", "LSA": "L.SA", "SA_res": "SA_res", "LSA_res": "L.SA_res"}
for v in var_order:
    if not any(v in D5[m] for m in M5):
        continue
    rows7.append([LAB[v]] + [cell(D5, m, v) for m in M5])
    rows7.append(["  "] + [f"({cell(D5, m, v, 1)})" if cell(D5, m, v, 1) else "" for m in M5])
rows7.append(["控制变量", "是", "是", "是", "是", "是", "是"])
rows7.append(["企业固定效应", "是", "是", "是", "是", "是", "是"])
rows7.append(["年份固定效应", "是", "是", "是", "是", "是", "是"])
rows7.append(["观测值"] + [f"{float(S5[m]['N']):,.0f}" for m in M5])
rows7.append(["调整 R²"] + [f"{float(S5[m]['r2_a']):.3f}" for m in M5])
build_table(doc, 7, None, sub7, rows7, widths=[5.0, 1.85, 1.85, 1.85, 1.85, 1.85, 1.85])
add_note(doc, "注：SA_res 为超额融资约束，L. 表示滞后一期。第(1)列以 WW 指数替换 SA 指数；第(2)列将核心解释变量滞后一期；"
              "第(3)列剔除 2020—2022 年疫情冲击年份；第(4)列为非国有企业子样本；"
              "第(5)列被解释变量替换为发明专利申请量；第(6)列同时采用滞后一期与超额融资约束。"
              "所有回归均控制企业与年份固定效应，标准误聚类到企业层面。")

doc.save(OUT)
print("saved:", OUT)
