# -*- coding: utf-8 -*-
"""整合为完整研究论文：正文 + 公式 + 7 表 + 4 图 + 参考文献"""
import os, csv, re
import numpy as np
import pandas as pd
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn, nsdecls
from docx.oxml import OxmlElement, parse_xml

BASE = r"C:\Users\32639\WorkBuddy\金融大数据"
TAB = os.path.join(BASE, "output", "tabs")
FIG = os.path.join(BASE, "output", "figs")
OUT = os.path.join(BASE, "output", "研究论文_融资约束与企业专利产出.docx")

SONG, TNR, HEI = "宋体", "Times New Roman", "黑体"
C_MAIN = "#2B5C8A"

# ======================= 读估计结果 =======================
def read_est(path):
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    models = rows[0][1:]
    data = {m: {} for m in models}
    stats = {m: {} for m in models}
    cur = None
    for r in rows[2:]:
        name = r[0].strip(); vals = r[1:]
        if name in ("N", "r2_a"):
            for m, v in zip(models, vals):
                stats[m][name] = v
            cur = None; continue
        if name:
            cur = name
            for m, v in zip(models, vals):
                data[m].setdefault(cur, [v, ""])
        else:
            if cur:
                for m, v in zip(models, vals):
                    if v:
                        data[m][cur][1] = v
                cur = None
    return models, data, stats

M2, D2, S2 = read_est(os.path.join(TAB, "t2.csv"))
M3, D3, S3 = read_est(os.path.join(TAB, "t3.csv"))
M4, D4, S4 = read_est(os.path.join(TAB, "t4.csv"))
M5, D5, S5 = read_est(os.path.join(TAB, "t5.csv"))
M7, D7, S7 = read_est(os.path.join(TAB, "t7.csv"))

def c(data, m, var, i=0):
    v = data[m].get(var, ["", ""])
    return v[i] if v else ""

# ======================= 基础排版工具 =======================
def style_run(run, size=10.5, bold=False, font=SONG, italic=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.name = TNR
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font)

def body(doc, text, indent=True, size=10.5, ls=1.5, after=4, before=0,
         bold_prefix=None, align=WD_ALIGN_PARAGRAPH.JUSTIFY):
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = ls
    if indent:
        pf.first_line_indent = Pt(size * 2)
    if bold_prefix:
        r0 = p.add_run(bold_prefix)
        style_run(r0, size=size, bold=True, font=HEI)
    # 将 X_it / X_res 形式的记号转为真下标
    for part in re.split(r"([A-Za-z\u0370-\u03ff]+_[A-Za-z]+)", text):
        if not part:
            continue
        if "_" in part and re.fullmatch(r"[A-Za-z\u0370-\u03ff]+_[A-Za-z]+", part):
            base, subs = part.split("_", 1)
            rb = p.add_run(base); style_run(rb, size=size)
            rs = p.add_run(subs); style_run(rs, size=size); rs.font.subscript = True
        else:
            r = p.add_run(part); style_run(r, size=size)
    return p

def head1(doc, text):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(14); pf.space_after = Pt(6)
    pf.line_spacing = 1.4
    pf.keep_with_next = True
    style_run(p.add_run(text), 12, True, HEI)
    return p

def head2(doc, text):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(10); pf.space_after = Pt(4)
    pf.line_spacing = 1.4
    pf.keep_with_next = True
    style_run(p.add_run(text), 11, True, HEI)
    return p

# ======================= 公式（OMML） =======================
def R(t):
    return f'<m:r><m:t xml:space="preserve">{t}</m:t></m:r>'
def SUB(b, s):
    return f'<m:sSub><m:e>{b}</m:e><m:sub>{s}</m:sub></m:sSub>'
def SUP(b, s):
    return f'<m:sup><m:e>{b}</m:e></m:sup>'.replace("<m:e></m:e>", f"<m:e>{b}</m:e>")
def SUBSUP(b, sb, sp):
    return (f'<m:sSubSup><m:e>{b}</m:e><m:sub>{sb}</m:sub>'
            f'<m:sup>{sp}</m:sup></m:sSubSup>')

def add_eq(doc, inner, number):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(6); pf.space_after = Pt(6)
    pf.line_spacing = 1.5
    pf.tab_stops.add_tab_stop(Cm(7.6), WD_TAB_ALIGNMENT.CENTER)
    pf.tab_stops.add_tab_stop(Cm(15.6), WD_TAB_ALIGNMENT.RIGHT)
    p.add_run("\t")
    p._p.append(parse_xml(f'<m:oMath {nsdecls("m", "w")}>{inner}</m:oMath>'))
    r = p.add_run("\t(" + str(number) + ")")
    style_run(r, 10.5)
    return p

# ======================= 三线表 =======================
def set_cell(cell, text, size=9, bold=False, align="center"):
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER,
                   "left": WD_ALIGN_PARAGRAPH.LEFT}[align]
    pf = p.paragraph_format
    pf.space_before = Pt(1); pf.space_after = Pt(1); pf.line_spacing = 1.0
    style_run(p.add_run(text), size, bold)

def cell_border(cell, edge, sz):
    tcPr = cell._tc.get_or_add_tcPr()
    b = tcPr.find(qn("w:tcBorders"))
    if b is None:
        b = OxmlElement("w:tcBorders"); tcPr.append(b)
    el = b.find(qn("w:" + edge))
    if el is None:
        el = OxmlElement("w:" + edge); b.append(el)
    el.set(qn("w:val"), "single"); el.set(qn("w:sz"), str(sz)); el.set(qn("w:color"), "000000")

def no_borders(table):
    tblPr = table._tbl.tblPr
    for o in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(o)
    b = OxmlElement("w:tblBorders")
    for e in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement("w:" + e)
        el.set(qn("w:val"), "none"); el.set(qn("w:sz"), "0"); b.append(el)
    tblPr.append(b)

def keep_together(table, header_rows=1):
    for idx, row in enumerate(table.rows):
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
        if idx < header_rows:
            trPr.append(OxmlElement("w:tblHeader"))
    for row in list(table.rows)[:-1]:
        for cc in row.cells:
            for p in cc.paragraphs:
                p.paragraph_format.keep_with_next = True

def repeat_header(table, n=1):
    for idx, row in enumerate(table.rows):
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
        if idx < n:
            trPr.append(OxmlElement("w:tblHeader"))

def build_table(doc, ncol, group_row, sub_row, body_rows, widths=None,
                allow_split=False, first_col_left=True):
    if widths is None:
        widths = [4.2] + [2.0] * (ncol - 1)
    table = doc.add_table(rows=0, cols=ncol)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    r1 = table.add_row(); r2 = table.add_row()
    if group_row:
        i = 1
        for label, span in group_row:
            cc = r1.cells[i]
            if span > 1:
                cc = r1.cells[i].merge(r1.cells[i + span - 1])
            set_cell(cc, label, 9)
            i += span
        for j in range(ncol):
            set_cell(r2.cells[j], sub_row[j] if j < len(sub_row) else "", 9)
        hdr_idx = 1
    else:
        for j in range(ncol):
            set_cell(r2.cells[j], sub_row[j] if j < len(sub_row) else "", 9, bold=False)
        r1._tr.getparent().remove(r1._tr)
        hdr_idx = 0
    for row in body_rows:
        tr = table.add_row()
        for j, val in enumerate(row):
            al = "left" if (j == 0 and first_col_left) else "center"
            set_cell(tr.cells[j], val, 9, align=al)
    for row in table.rows:
        for j, cc in enumerate(row.cells):
            if j < len(widths):
                cc.width = Cm(widths[j])
    no_borders(table)
    for cc in table.rows[0].cells:
        cell_border(cc, "top", 12)
    for cc in table.rows[hdr_idx].cells:
        cell_border(cc, "bottom", 6)
    for cc in table.rows[-1].cells:
        cell_border(cc, "bottom", 12)
    if allow_split:
        repeat_header(table, 2 if group_row else 1)
    else:
        keep_together(table, 2 if group_row else 1)
    return table

def caption(doc, text, before=12):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf = p.paragraph_format
    pf.space_before = Pt(before); pf.space_after = Pt(4)
    pf.keep_with_next = True
    style_run(p.add_run(text), 10.5, True)

def note(doc, text, after=12):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf = p.paragraph_format
    pf.space_before = Pt(4); pf.space_after = Pt(after); pf.line_spacing = 1.0
    style_run(p.add_run(text), 8.5)

def add_figure(doc, fn, cap, nt, width=15.4):
    ip = doc.add_paragraph()
    ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ip.paragraph_format.space_before = Pt(8)
    ip.paragraph_format.space_after = Pt(4)
    ip.paragraph_format.keep_with_next = True
    ip.add_run().add_picture(os.path.join(FIG, "clean", fn), width=Cm(width))
    caption(doc, cap, before=2)
    note(doc, nt, after=14)

# ======================= 文档初始化 =======================
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(2.6)
sec.top_margin = sec.bottom_margin = Cm(2.4)

st = doc.styles["Normal"]
st.font.name = TNR
st.font.size = Pt(10.5)
st.element.rPr.rFonts.set(qn("w:eastAsia"), SONG)

# ======================= 标题、摘要 =======================
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(6); p.paragraph_format.space_after = Pt(4)
style_run(p.add_run("融资约束抑制了企业专利产出吗？"), 17, True, HEI)

p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(14)
style_run(p.add_run("——基于双向固定效应模型的经验证据"), 13, True, HEI)

body(doc, "本文以 2011—2024 年沪深 A 股非金融业上市公司为样本，采用企业与年份双向固定效应模型，"
          "考察融资约束对企业专利申请与专利授权的影响。研究发现：融资约束显著抑制企业专利产出，"
          "SA 指数每上升一个标准差，专利申请量约下降 15.7%、专利授权量约下降 17.0%，"
          "该结论在加入行业×年份交互固定效应、替换融资约束度量、滞后一期与控制疫情年份后依然成立。"
          "针对 SA 指数由企业规模与年龄构造所引致的机械共线性，本文将 SA 对规模、规模平方与年龄回归取残差，"
          "构造“超额融资约束”指标重新估计，核心系数的 t 值由 −3.34 提升至 −4.69，"
          "表明基准结论并非由规模—年龄的机械成分驱动。进一步的边际分解显示，"
          "融资约束的作用完全来自集约边际：它显著压缩了已有创新基础企业的专利产出规模，"
          "但对“是否发生专利活动”这一广延边际没有显著影响。这意味着融资约束并不会把企业挡在创新门外，"
          "而是压低了在位创新者的产出强度，相应的政策着力点应在于降低研发活动的边际融资成本，"
          "而非仅仅扩大创新的参与面。",
     size=10.5, ls=1.5, after=8, bold_prefix="摘要：")

body(doc, "融资约束；专利产出；双向固定效应；超额融资约束；广延边际与集约边际",
     indent=False, size=10.5, after=16, bold_prefix="关键词：")

# ======================= 一、引言 =======================
head1(doc, "一、引言")
body(doc, "创新是企业获得持续竞争优势的核心来源，也是经济由要素驱动转向创新驱动的关键。"
          "然而，创新活动具有投入规模大、研发周期长、不确定性高与信息不对称严重等特征，"
          "使其在外部融资市场上处于天然劣势。企业研发成果多以无形资产形式存在，"
          "抵押能力弱、价值评估困难，一旦研发中断又会造成前期投入的巨大沉没成本，"
          "因此创新活动对外部资金的可获得性高度敏感。在这样的背景下，融资约束是否以及如何抑制企业创新，"
          "成为公司金融与创新经济学共同关注的问题。")
body(doc, "既有研究对该问题尚未形成一致结论。一类文献从融资渠道切入，发现内部现金流、股权融资与银行信贷"
          "对企业研发投入具有显著影响；另一类文献通过构造融资约束指数，考察其与企业创新产出的相关性。"
          "贾俊生等（2017）在 RZ 框架下发现，信贷市场可得显著促进了企业专利产出，"
          "而资本市场融资功能的不完善限制了其作用发挥；钱雪松等（2021）以《物权法》出台为自然实验，"
          "发现担保物权制度改革引致的融资约束缓解显著提高了固定资产占比较低企业的专利申请数量，"
          "且这一效应主要出现在事件前已有专利基础的企业中。两篇文献共同指向一个判断："
          "融资约束确实影响创新，但其作用可能并非均匀地落在所有企业、所有边际上。")
body(doc, "已有研究在方法上仍存在两点可改进之处。其一，主流做法直接以 SA 指数度量融资约束，"
          "并在回归中同时控制企业规模与年龄；但 SA 指数本身即由规模与年龄构造而成，"
          "这种做法会使核心解释变量的变异被自身的构造成分吸收，系数含义随之模糊。"
          "其二，多数研究只报告对专利总量的平均效应，较少区分企业是“不创新了”还是“创新得少了”，"
          "而这两种情形对应的政策含义完全不同。")
body(doc, "本文的改进体现在三个方面。第一，剥离 SA 指数的机械成分：将 SA 对规模、规模平方与年龄回归，"
          "取残差构造“超额融资约束”，仅保留与规模—年龄无关的约束变异。第二，在计数模型与对数模型之间交叉验证："
          "考虑到专利数据为计数变量且约三成观测为零，本文同时报告面板负二项固定效应的发生率比与双向固定效应估计。"
          "第三，沿广延边际与集约边际分解总效应，回答融资约束究竟作用于“是否创新”还是“创新多少”。")
body(doc, "研究结果表明，融资约束显著抑制企业专利产出，且这一效应完全来自集约边际。"
          "本文的贡献在于：一方面以更干净的度量方式确认了融资约束对创新的负向作用，"
          "另一方面把这一作用定位到集约边际，从而与钱雪松等（2021）关于融资约束缓解主要惠及已有创新基础企业的发现"
          "形成方向相反、逻辑一致的印证。")

# ======================= 二、文献回顾与研究假设 =======================
head1(doc, "二、文献回顾与研究假设")
head2(doc, "（一）融资约束与企业创新")
body(doc, "创新活动的高调整成本特征使其融资问题不同于一般投资。Hall（2002）指出，"
          "研发投入形成的主要是无形资产，难以作为抵押品，且研发失败的风险难以通过分散化消除，"
          "因而企业研发面临显著高于固定资产投资的融资溢价。Brown 等（2012）基于跨国企业样本发现，"
          "内部现金流与外部股权融资对研发投入具有重要影响，融资约束越强的企业研发波动越大。"
          "Hsu 等（2014）则从跨国证据出发，指出在依赖外部融资的行业中，股权市场与信贷市场的发展对创新具有不同的作用。")
body(doc, "就中国情境而言，贾俊生等（2017）将专利部门引入内生增长框架，并在 RZ 框架下检验了"
          "行业外部融资依赖与地区金融发展的交互效应，发现信贷市场可得显著提升了企业专利申请数量。"
          "钱雪松等（2021）利用《物权法》出台这一外生冲击，识别出担保物权制度改革通过扩大可抵押资产范围"
          "缓解企业融资约束，进而提高固定资产占比较低企业的专利申请数量。"
          "两项研究均支持融资约束抑制创新的判断，但其识别分别依赖地区金融发展差异与一次性法律冲击，"
          "且未讨论效应落在创新的哪一个边际上。")
body(doc, "据此，本文提出：")
body(doc, "H1：融资约束显著抑制企业专利产出，即融资约束越强，企业专利申请量与专利授权量越低。",
     indent=False, ls=1.5, after=6)

head2(doc, "（二）广延边际与集约边际")
body(doc, "融资约束对创新的抑制可能通过两条渠道实现。一是广延边际，即约束使原本无力承担研发投入的企业"
          "彻底退出创新活动，表现为专利申请由有到无；二是集约边际，即已在从事创新的企业因资金受限而压缩研发规模，"
          "表现为专利申请量的下降，但并未退出创新。")
body(doc, "钱雪松等（2021）从“缓解”方向提供了间接证据：融资约束缓解并未使事件前无专利的企业开始申请专利，"
          "而是显著提高了已有专利基础企业的专利申请数量。若这一机制是对称的，那么在约束加剧的方向上，"
          "效应同样应集中于集约边际。由此提出：")
body(doc, "H2：融资约束对专利产出的抑制作用主要来自集约边际，对广延边际的影响不显著。",
     indent=False, ls=1.5, after=6)

# ======================= 三、研究设计 =======================
head1(doc, "三、研究设计")
head2(doc, "（一）样本与数据")
body(doc, "本文以 2011—2024 年沪深 A 股上市公司为初始样本，并按以下标准处理："
          "剔除金融业企业；剔除 ST、PT 类企业；剔除资不抵债与关键变量缺失的观测；"
          "对所有连续变量在 1% 与 99% 分位缩尾。专利数据来自国家知识产权局上市公司专利数据库，"
          "融资约束与财务数据来自 CSMAR 数据库。经过匹配，基准回归使用 42,207 个企业—年度观测，"
          "覆盖 4,868 家企业。")

head2(doc, "（二）变量定义")
body(doc, "被解释变量为企业专利产出，分别以专利申请量与专利授权量加一取自然对数度量。"
          "选择申请量是因为授权过程易受审查周期与官僚因素干扰，申请量更能反映企业当期的创新意愿与能力；"
          "同时报告授权量，以刻画经过审查筛选后的创新成果。核心解释变量为融资约束，"
          "以 SA 指数的绝对值度量，取值越大表示约束越强。控制变量包括企业规模、资产负债率、总资产收益率、"
          "成长性、现金流、总资产周转率、董事会规模、独立董事比例、两职合一、第一大股东持股比例、"
          "托宾 Q、上市年限、机构投资者持股比例与管理层持股比例。变量定义见表1。")

# ---- 表1 变量定义 ----
caption(doc, "表1  主要变量定义")
rows1 = [
    ["Patent_apply", "专利申请数量", "ln(1+企业当年专利申请总量)"],
    ["Patent_grant", "专利授权数量", "ln(1+企业当年专利授权总量)"],
    ["Inv_apply", "发明专利申请数量", "ln(1+企业当年独立申请的发明专利数)"],
    ["NonInv", "非发明专利申请数量", "ln(1+专利申请总量－发明专利申请数)"],
    ["AnyPatent", "是否申请专利", "当年专利申请量大于零取 1，否则取 0"],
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
h = t1.add_row()
for j, v in enumerate(["变量符号", "变量名称", "变量定义"]):
    set_cell(h.cells[j], v, 9)
for row in rows1:
    tr = t1.add_row()
    for j, v in enumerate(row):
        set_cell(tr.cells[j], v, 9, align="left")
for row in t1.rows:
    row.cells[0].width = Cm(3.3); row.cells[1].width = Cm(4.0); row.cells[2].width = Cm(8.5)
no_borders(t1)
for cc in t1.rows[0].cells:
    cell_border(cc, "top", 12); cell_border(cc, "bottom", 6)
for cc in t1.rows[-1].cells:
    cell_border(cc, "bottom", 12)
repeat_header(t1, 1)
note(doc, "注：连续变量已在 1% 与 99% 分位缩尾。")

head2(doc, "（三）模型设定")
body(doc, "为检验假设 H1，构建如下双向固定效应模型：")
add_eq(doc,
       SUB(R("Patent"), R("it")) + R(" = ") + R("α") + R(" + ") + R("β") + SUB(R("SA"), R("it"))
       + R(" + ") + R("γ") + R("′") + SUB(R("Controls"), R("it"))
       + R(" + ") + SUB(R("μ"), R("i")) + R(" + ") + SUB(R("λ"), R("t"))
       + R(" + ") + SUB(R("ε"), R("it")), 1)
body(doc, "式中，i 与 t 分别表示企业与年份；Patent_it 为企业专利产出；SA_it 为融资约束；"
          "Controls_it 为控制变量向量；μ_i 为企业固定效应，吸收企业层面不随时间变化的特征；"
          "λ_t 为年份固定效应，吸收宏观经济与政策冲击；ε_it 为随机扰动项。"
          "系数 β 是本文关注的核心参数，若 β<0 且显著，则 H1 成立。为控制行业层面的时变冲击，"
          "部分设定进一步引入行业×年份交互固定效应。标准误均聚类到企业层面。")
body(doc, "SA 指数由企业规模与年龄构造而成，若在回归中同时控制规模与年龄，核心解释变量的变异会被自身的构造成分吸收。"
          "为剥离这一机械成分，首先估计如下辅助方程：")
add_eq(doc,
       SUB(R("SA"), R("it")) + R(" = ") + SUB(R("φ"), R("0")) + R(" + ") + SUB(R("φ"), R("1"))
       + R("ln") + SUBSUP(R("Size"), R("it"), R("")) + R(" + ") + SUB(R("φ"), R("2"))
       + R("ln") + SUBSUP(R("Size"), R("it"), R("2")) + R(" + ") + SUB(R("φ"), R("3"))
       + R("ln") + SUB(R("Age"), R("it")) + R(" + ") + SUB(R("ν"), R("it")), 2)
body(doc, "取其残差构造超额融资约束：")
add_eq(doc,
       SUB(R("SA_res"), R("it")) + R(" = ") + SUB(R("ν"), R("it")) + R(" - ")
       + R("(") + SUB(R("φ̂"), R("0")) + R(" + ") + SUB(R("φ̂"), R("1")) + R("ln")
       + SUBSUP(R("Size"), R("it"), R("")) + R(" + ") + SUB(R("φ̂"), R("2")) + R("ln")
       + SUBSUP(R("Size"), R("it"), R("2")) + R(" + ") + SUB(R("φ̂"), R("3")) + R("ln")
       + SUB(R("Age"), R("it")) + R(")"), 3)
body(doc, "将式（1）中的 SA 替换为 SA_res，并相应剔除规模与年龄两个控制变量，得到：")
add_eq(doc,
       SUB(R("Patent"), R("it")) + R(" = ") + R("α") + R(" + ") + R("β") + SUB(R("SA_res"), R("it"))
       + R(" + ") + R("γ") + R("′") + SUB(R("Controls"), R("it"))
       + R(" + ") + SUB(R("μ"), R("i")) + R(" + ") + SUB(R("λ"), R("t")), 4)
body(doc, "考虑到专利数据为计数变量且存在大量零值，本文进一步采用面板负二项固定效应模型：")
add_eq(doc,
       R("ln") + SUB(R("μ"), R("it")) + R(" = ") + R("α") + R(" + ") + R("β") + SUB(R("SA"), R("it"))
       + R(" + ") + R("γ") + R("′") + SUB(R("Controls"), R("it")) + R(" + ") + SUB(R("λ"), R("t"))
       + R(",  ") + SUB(R("Patent"), R("it")) + R(" ~ NB(") + SUB(R("μ"), R("it")) + R(", ") + R("θ)"), 5)
body(doc, "式中 θ 为过度分散参数。估计系数经指数化后即为发生率比（IRR），"
          "其含义为融资约束每上升一个单位，专利产出变动为原来的多少倍，便于直接比较经济意义的大小。")
body(doc, "为区分广延边际与集约边际，设定如下两个方程。广延边际采用线性概率模型：")
add_eq(doc,
       SUB(R("AnyPatent"), R("it")) + R(" = ") + R("α") + R(" + ") + R("β") + SUB(R("SA_res"), R("it"))
       + R(" + ") + R("γ") + R("′") + SUB(R("Controls"), R("it"))
       + R(" + ") + SUB(R("μ"), R("i")) + R(" + ") + SUB(R("λ"), R("t"))
       + R(" + ") + SUB(R("ε"), R("it")), 6)
body(doc, "集约边际则在专利产出大于零的子样本中估计：")
add_eq(doc,
       R("E(") + SUB(R("Patent"), R("it")) + R(" | ") + SUB(R("Patent"), R("it")) + R(" > 0) = ")
       + R("α") + R(" + ") + R("β") + SUB(R("SA_res"), R("it")) + R(" + ") + R("γ") + R("′")
       + SUB(R("Controls"), R("it")) + R(" + ") + SUB(R("μ"), R("i")) + R(" + ") + SUB(R("λ"), R("t"))
       + R(" + ") + SUB(R("ε"), R("it")), 7)
body(doc, "式（6）中的 β 度量约束对“是否创新”的影响，式（7）中的 β 度量约束对“创新多少”的影响。"
          "若式（7）的 β 显著为负而式（6）不显著，则 H2 成立。")

# ======================= 四、实证结果 =======================
head1(doc, "四、实证结果")
head2(doc, "（一）描述性统计")

d = pd.read_stata(os.path.join(BASE, "output", "_final.dta"), convert_categoricals=False)
vars_desc = [("lpat", "Patent_apply"), ("lgrant", "Patent_grant"), ("linv", "Inv_apply"),
             ("lnongrant", "NonInv"), ("SA", "SA"), ("SA_res", "SA_res"), ("WW", "WW"),
             ("lnSize", "Size"), ("Lev", "Lev"), ("ROA", "ROA"), ("Growth", "Growth"),
             ("Cashflow", "Cashflow"), ("ATO", "ATO"), ("TobinQ", "TobinQ"),
             ("lnBoard", "Board"), ("Indep", "Indep"), ("Dual", "Dual"),
             ("Top1", "Top1"), ("lnAge", "Age"), ("INST", "INST"), ("Mshare", "Mshare")]
caption(doc, "表2  主要变量的描述性统计")
rows2 = []
for v, lab in vars_desc:
    s = d[v].dropna()
    rows2.append([lab, f"{len(s):,}", f"{s.mean():.3f}", f"{s.std():.3f}",
                  f"{s.min():.3f}", f"{s.median():.3f}", f"{s.max():.3f}"])
build_table(doc, 7, None, ["变量", "观测值", "均值", "标准差", "最小值", "中位数", "最大值"],
            rows2, widths=[3.4, 2.05, 2.05, 2.05, 2.05, 2.05, 2.05], allow_split=True)
note(doc, "注：专利类变量均已作加一取自然对数处理。")

body(doc, "表2 显示，专利申请量（对数）均值为 1.943，标准差为 1.677，最小值 0、最大值 6.059，"
          "说明企业间专利产出差异很大；专利授权量均值略低（1.755），反映授权环节存在时滞与筛选。"
          "值得注意的是，样本中有 31.0% 的观测当年专利申请量为零，这一特征意味着直接使用对数线性模型会损失大量信息，"
          "也是本文同时采用计数模型的理由。融资约束 SA 的均值为 3.865、标准差为 0.271，"
          "超额融资约束 SA_res 的均值为零、标准差为 0.224，二者分布均较为对称。")

head2(doc, "（二）基准回归")
body(doc, "表3 报告了基准回归结果。第(1)列仅控制企业与年份固定效应，SA 的系数为 −0.709，在 1% 水平显著；"
          "第(2)列加入企业层面控制变量后系数为 −0.626，显著性不变；第(3)列进一步引入行业×年份交互固定效应，"
          "系数为 −0.494，仍在 1% 水平显著。以授权量为被解释变量的第(4)、(5)列系数分别为 −0.690 与 −0.591，"
          "方向与显著性一致。以发明专利申请量为被解释变量的第(6)列系数为 −0.227，虽为负但不显著，"
          "说明融资约束的作用主要体现在专利产出的总量而非发明专利这一单一类别上。")

caption(doc, "表3  融资约束对企业专利产出的影响：基准回归")
group = [("专利申请量", 3), ("专利授权量", 2), ("发明专利", 1)]
sub = ["", "(1)", "(2)", "(3)", "(4)", "(5)", "(6)"]
rows3 = [["SA"] + [c(D2, m, "SA") for m in M2],
         ["  "] + [f"({c(D2, m, 'SA', 1)})" for m in M2],
         ["控制变量", "否", "是", "是", "是", "是", "是"],
         ["企业固定效应", "是", "是", "是", "是", "是", "是"],
         ["年份固定效应", "是", "是", "是", "是", "是", "是"],
         ["行业×年份固定效应", "否", "否", "是", "否", "是", "否"],
         ["观测值"] + [f"{float(S2[m]['N']):,.0f}" for m in M2],
         ["调整 R²"] + [f"{float(S2[m]['r2_a']):.3f}" for m in M2]]
build_table(doc, 7, group, sub, rows3, widths=[4.0, 1.95, 1.95, 1.95, 1.95, 1.95, 1.95])
note(doc, "注：被解释变量为 ln(1+专利数量)。SA 为 SA 指数的绝对值，数值越大表示融资约束越强。"
          "括号内为聚类到企业层面的稳健标准误；***、**、* 分别表示在 1%、5%、10% 的水平上显著。下同。")

body(doc, "从经济意义看，SA 的标准差为 0.271，据此计算，融资约束每上升一个标准差，"
          "专利申请量约下降 15.7%（e^(−0.626×0.271)−1），专利授权量约下降 17.0%。"
          "这一幅度与钱雪松等（2021）报告的效应量级具有可比性，说明估计结果具有现实意义。")

add_figure(doc, "fig1_分箱散点.png", "图1  融资约束与专利产出的十分位分组关系",
           "注：按 SA 指数从低到高将样本等分为十组，纵轴为组内专利产出均值，误差线为 95% 置信区间；"
           "第 1 组为融资约束最弱的企业，第 10 组为约束最强的企业。此图为未控制其他因素的原始均值。")

body(doc, "图1 以十分位分组的方式直观呈现了这一关系。随着融资约束由第 1 组升至第 10 组，"
          "专利申请量均值由 2.15 降至 1.56，降幅 27.4%；专利授权量由 1.91 降至 1.42，降幅 25.8%。"
          "两组曲线的下降并非均匀分布：前 3 组基本持平甚至略有上升，第 4 组之后开始持续下行，"
          "第 9、10 组降幅明显扩大，说明融资约束的抑制作用存在非线性，约束最强的企业受到的冲击更为剧烈。")

add_figure(doc, "fig2_分组趋势.png", "图2  高、低融资约束组专利产出的时间演变",
           "注：每年以 SA 指数中位数为界分组，图中为组内均值。")

body(doc, "图2 进一步从时间维度刻画两组企业的差异。在整个样本期内，高融资约束组的专利申请量与授权量"
          "始终低于低融资约束组，且两条曲线基本平行，未出现收敛迹象。这一方面说明两组差距是持续性的结构差异，"
          "而非某一年的偶然波动；另一方面也提示，仅靠时间趋势难以消除组间差异，"
          "必须在回归中同时控制企业与年份固定效应。")

head2(doc, "（三）稳健性检验")

caption(doc, "表4  剔除规模—年龄机械成分后的融资约束效应")
group4 = [("专利申请量", 2), ("专利授权量", 2), ("发明专利", 1), ("非发明", 1)]
rows4 = [["SA_res"] + [c(D3, m, "SA_res") for m in M3],
         ["  "] + [f"({c(D3, m, 'SA_res', 1)})" for m in M3],
         ["控制变量", "是", "是", "是", "是", "是", "是"],
         ["企业固定效应", "是", "是", "是", "是", "是", "是"],
         ["年份固定效应", "是", "是", "是", "是", "是", "是"],
         ["行业×年份固定效应", "否", "是", "否", "是", "否", "否"],
         ["观测值"] + [f"{float(S3[m]['N']):,.0f}" for m in M3],
         ["调整 R²"] + [f"{float(S3[m]['r2_a']):.3f}" for m in M3]]
build_table(doc, 7, group4, sub, rows4, widths=[4.0, 1.95, 1.95, 1.95, 1.95, 1.95, 1.95])
note(doc, "注：SA_res 为按式（3）构造的超额融资约束，已剔除企业规模与年龄的机械成分，"
          "故控制变量中不再纳入规模与年龄，以避免对核心解释变量的过度吸收。其余设定同表3。")

body(doc, "表4 报告了以超额融资约束为解释变量的估计结果。第(1)列系数为 −0.537，t 值为 −4.69；"
          "第(2)列加入行业×年份固定效应后系数为 −0.513，t 值为 −4.42；"
          "以授权量为被解释变量的第(3)、(4)列系数分别为 −0.613 与 −0.576，t 值分别为 −5.83 与 −5.39。"
          "与表3 相比，系数绝对值略有下降但显著性明显提升，说明在剔除规模与年龄的机械成分后，"
          "融资约束的负向作用不但没有消失，反而更加稳健。这一结果有效回应了“SA 指数只是规模的代理变量”的质疑。")

body(doc, "值得注意的是，第(5)列以发明专利申请量为被解释变量时，系数为 −0.435 且在 1% 水平显著，"
          "与表3 第(6)列的不显著形成对比。这说明表3 中发明专利申请方程的不显著，"
          "很可能源于原始 SA 指数与规模、年龄的共线性稀释了估计精度，而非融资约束对创新质量没有影响。"
          "换言之，融资约束同时压低了专利产出的数量与质量，只是质量维度的效应需要更干净的度量才能识别出来。")

caption(doc, "表5  面板负二项固定效应模型：发生率比（IRR）")
sub5 = ["", "(1)", "(2)", "(3)"]
rows5 = []
irr, seirr = [], []
for m in M4:
    bs = c(D4, m, "SA").replace("*", "")
    ses = c(D4, m, "SA", 1)
    stars = c(D4, m, "SA")[len(bs):]
    e = np.exp(float(bs))
    irr.append(f"{e:.3f}{stars}")
    seirr.append(f"({e*float(ses):.3f})")
rows5 = [["SA"] + irr, ["  "] + seirr,
         ["控制变量", "是", "是", "是"], ["年份固定效应", "是", "是", "是"],
         ["观测值", "37,172", "37,029", "34,814"]]
build_table(doc, 4, [("专利申请数", 1), ("专利授权数", 1), ("发明专利申请数", 1)], sub5,
            rows5, widths=[5.2, 3.5, 3.5, 3.5])
note(doc, "注：表中汇报发生率比，即对负二项回归系数作指数化处理后的结果，其含义为融资约束每上升一个单位，"
          "专利产出变动为原来的多少倍。括号内为标准误。")

body(doc, "表5 汇报面板负二项固定效应的估计结果。以专利申请数为被解释变量时，SA 的发生率比为 0.852，"
          "在 1% 水平显著，即融资约束每上升一个单位，专利申请数减少约 14.8%；"
          "以专利授权数为被解释变量时发生率为 0.783，即减少约 21.7%；以发明专利申请数为被解释变量时为 0.910。"
          "三个方向均为负，与表3 的对数线性模型结论一致。由于负二项模型保留了零专利观测，"
          "这一结果说明基准结论并非由样本选择造成。")

caption(doc, "表6  稳健性检验")
rows6 = []
for v, lab in [("WW", "WW 指数"), ("LSA", "L.SA"),
               ("SA_res", "SA_res"), ("LSA_res", "L.SA_res")]:
    if not any(v in D5[m] for m in M5):
        continue
    rows6.append([lab] + [c(D5, m, v) for m in M5])
    rows6.append(["  "] + [f"({c(D5, m, v, 1)})" if c(D5, m, v, 1) else "" for m in M5])
rows6 += [["控制变量", "是", "是", "是", "是", "是", "是"],
          ["企业固定效应", "是", "是", "是", "是", "是", "是"],
          ["年份固定效应", "是", "是", "是", "是", "是", "是"],
          ["观测值"] + [f"{float(S5[m]['N']):,.0f}" for m in M5],
          ["调整 R²"] + [f"{float(S5[m]['r2_a']):.3f}" for m in M5]]
build_table(doc, 7, None, ["", "(1)", "(2)", "(3)", "(4)", "(5)", "(6)"], rows6,
            widths=[4.6, 1.85, 1.85, 1.85, 1.85, 1.85, 1.85])
note(doc, "注：SA_res 为超额融资约束，前缀 L. 表示滞后一期。第(1)列以 WW 指数替换 SA 指数；第(2)列将核心解释变量滞后一期；第(3)列剔除 2020—2022 年疫情冲击年份；"
          "第(4)列为非国有企业子样本；第(5)列被解释变量替换为发明专利申请量；第(6)列同时采用滞后一期与超额融资约束。")

body(doc, "表6 从五个角度进行稳健性检验。替换为 WW 指数后系数为 −0.770，在 1% 水平显著；"
          "将解释变量滞后一期后系数为 −0.541，显著性不变，说明结论不太可能由反向因果驱动；"
          "剔除 2020—2022 年疫情冲击年份后系数为 −0.526；在非国有企业子样本中系数为 −0.896，"
          "显著性强于全样本；同时采用滞后一期与超额融资约束时系数为 −0.426。"
          "六组估计的符号与显著性保持一致，基准结论稳健。")

add_figure(doc, "fig3_系数图.png", "图3  不同设定下融资约束估计系数的稳健性",
           "注：圆点为点估计，横线为 95% 置信区间，被解释变量均为 ln(1+专利申请量)；"
           "蓝色为原始 SA 指数，红色为超额融资约束，灰色为滞后一期设定。")

body(doc, "图3 将上述估计放在同一坐标中比较。六个设定下的点估计全部位于零的左侧，"
          "且 95% 置信区间均不包含零，系数在 −0.43 至 −0.71 之间波动，"
          "说明设定变化只影响效应的大小而不改变其方向与显著性。")

# ======================= 五、进一步分析 =======================
head1(doc, "五、进一步分析：广延边际与集约边际")
body(doc, "前文的估计刻画的是平均效应，但融资约束究竟使企业“退出创新”还是“减少创新”，"
          "对应的政策含义截然不同。为此，本文按式（6）与式（7）分别估计广延边际与集约边际，结果见表7。")

caption(doc, "表7  广延边际与集约边际的分解")
group7 = [("广延边际：是否发生专利活动", 2), ("集约边际：专利活动规模", 2)]
rows7 = [["SA_res"] + [c(D7, m, "SA_res") for m in M7],
         ["  "] + [f"({c(D7, m, 'SA_res', 1)})" for m in M7],
         ["控制变量", "是", "是", "是", "是"],
         ["企业固定效应", "是", "是", "是", "是"],
         ["年份固定效应", "是", "是", "是", "是"],
         ["观测值"] + [f"{float(S7[m]['N']):,.0f}" for m in M7],
         ["调整 R²"] + [f"{float(S7[m]['r2_a']):.3f}" for m in M7]]
build_table(doc, 5, group7, ["", "(1) 是否申请", "(2) 是否授权", "(3) 申请量", "(4) 授权量"],
            rows7, widths=[4.2, 2.85, 2.85, 2.85, 2.85])
note(doc, "注：第(1)、(2)列被解释变量为二元虚拟变量，采用线性概率模型；第(3)、(4)列仅在专利产出大于零的子样本中估计。")

body(doc, "表7 第(1)、(2)列显示，融资约束对“是否申请专利”与“是否获得授权”的影响分别为 −0.021 与 −0.058，"
          "t 值分别为 −0.58 与 −1.62，均未通过 10% 显著性检验。这意味着融资约束的加剧并不会显著改变企业"
          "是否从事创新活动的概率。第(3)、(4)列则显示，在已经发生专利活动的子样本中，"
          "融资约束对申请量与授权量的影响分别为 −0.397 与 −0.382，t 值分别为 −3.59 与 −3.62，"
          "均在 1% 水平显著。可见，融资约束的全部作用都集中在集约边际，假设 H2 得到支持。")

add_figure(doc, "fig4_边际分解.png", "图4  融资约束作用于创新的广延边际与集约边际",
           "注：前两列被解释变量为二元变量（是否发生专利活动），后两列为对数化的专利数量；"
           "误差线为 95% 置信区间，n.s. 表示不显著。")

body(doc, "图4 直观展示了这一非对称性：代表广延边际的两个灰色柱几乎贴近零轴且置信区间横跨零，"
          "而代表集约边际的两个红色柱显著为负且远离零轴。这一结果具有明确的经济含义："
          "对于尚未开展专利活动的企业，融资约束并不是其不创新的主要原因，"
          "创新意愿、技术积累与人力资本可能是更关键的约束；而对于已具备研发基础的企业，"
          "融资条件直接决定了其研发投入的强度，进而影响专利产出规模。")
body(doc, "这一发现与钱雪松等（2021）形成对称印证。该文发现，融资约束缓解并未使事件前无专利的企业开始申请专利，"
          "而是显著推高了已有专利基础企业的专利申请量；本文则从约束加剧的方向发现，"
          "融资约束同样只作用于已有创新活动的企业。两个方向的结果共同表明，"
          "融资约束影响的是创新的“强度”而非“参与”，具有一定的持续性与路径依赖特征。")

# ======================= 六、结论 =======================
head1(doc, "六、结论与政策建议")
body(doc, "本文以 2011—2024 年沪深 A 股非金融业上市公司为样本，采用双向固定效应模型考察融资约束对企业专利产出的影响，"
          "得到三点结论。第一，融资约束显著抑制企业专利产出，SA 每上升一个标准差，专利申请量约下降 15.7%、"
          "授权量约下降 17.0%，该结论在多种设定下保持稳健。第二，在剥离 SA 指数由规模与年龄构造的机械成分后，"
          "核心系数的 t 值由 −3.34 提升至 −4.69，且发明专利申请方程的系数转为显著，"
          "说明融资约束同时压低专利产出的数量与质量。第三，融资约束的作用完全来自集约边际，"
          "对广延边际没有显著影响。")
body(doc, "上述结论具有明确的政策含义。其一，缓解企业融资约束的政策应重点关注已有研发基础的企业。"
          "这类企业的创新项目已进入实施阶段，资金链的稳定性直接决定产出规模，"
          "针对性的信贷支持、研发费用加计扣除与知识产权质押融资能够较快转化为专利产出。"
          "其二，对于尚未开展创新活动的企业，单纯改善融资条件的效果有限，"
          "需要配合技术服务平台、人才引进与创新意愿激励等供给侧政策。"
          "其三，由于融资约束同时影响创新数量与质量，政策评估不宜只看专利总量，"
          "还应关注发明专利占比等结构性指标。")
body(doc, "本文的局限在于：一是以 SA 指数度量融资约束，尽管通过残差化处理剥离了机械成分，"
          "但仍难以完全排除度量误差；二是样本期内的专利数据来自商业数据库，"
          "可能存在个别企业的匹配遗漏；三是本文识别的是条件相关关系，"
          "虽然采用了滞后一期设定，但严格的因果识别仍有待借助外生冲击进一步检验。")

# ======================= 参考文献 =======================
head1(doc, "参考文献")
refs = [
    "Brown J R, Martinsson G, Petersen B C. Do financing constraints matter for R&D?[J]. European Economic Review, 2012, 56(8): 1512-1529.",
    "Hadlock C J, Pierce J R. New evidence on measuring financial constraints: Moving beyond the KZ index[J]. Review of Financial Studies, 2010, 23(5): 1909-1940.",
    "Hall B H. The financing of research and development[J]. Oxford Review of Economic Policy, 2002, 18(1): 35-51.",
    "Hsu P H, Tian X, Xu Y. Financial development and innovation: Cross-country evidence[J]. Journal of Financial Economics, 2014, 112(1): 116-135.",
    "Rajan R G, Zingales L. Financial dependence and growth[J]. American Economic Review, 1998, 88(3): 559-586.",
    "贾俊生, 伦晓波, 林树. 金融发展、微观企业创新产出与经济增长——基于上市公司专利视角的实证分析[J]. 金融研究, 2017(1): 99-113.",
    "钱雪松, 丁滋芳, 陈琳琳. 缓解融资约束促进了企业创新吗？——基于中国《物权法》自然实验的经验证据[J]. 经济科学, 2021(1): 96-108.",
    "鞠晓生, 卢荻, 虞义华. 融资约束、营运资本管理与企业创新可持续性[J]. 经济研究, 2013(1).",
    "黎文靖, 郑曼妮. 实质性创新还是策略性创新？——宏观产业政策对微观企业创新的影响[J]. 经济研究, 2016(4).",
    "解维敏, 方红星. 金融发展、融资约束与企业研发投入[J]. 会计研究, 2011(5).",
]
for i, r in enumerate(refs, 1):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf = p.paragraph_format
    pf.space_before = Pt(0); pf.space_after = Pt(4); pf.line_spacing = 1.35
    pf.left_indent = Cm(0.85); pf.first_line_indent = Cm(-0.85)
    style_run(p.add_run(f"[{i}] "), 9)
    style_run(p.add_run(r), 9)

doc.save(OUT)
print("saved:", OUT)
