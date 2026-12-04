# -*- coding: utf-8 -*-
"""把四张图汇编为 Word 图集（图题在下、图注在图下）"""
import os
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

BASE = r"C:\Users\32639\WorkBuddy\金融大数据"
FIG = os.path.join(BASE, "output", "figs")
OUT = os.path.join(BASE, "output", "图1-图4_融资约束与专利产出.docx")

SONG, TNR = "宋体", "Times New Roman"

def sr(run, size=10.5, bold=False, font=SONG):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = TNR
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font)

doc = Document()
s = doc.sections[0]
s.page_width, s.page_height = Cm(21.0), Cm(29.7)
s.left_margin = s.right_margin = Cm(2.4)
s.top_margin = s.bottom_margin = Cm(2.2)

st = doc.styles["Normal"]
st.font.name = TNR
st.font.size = Pt(10.5)
st.element.rPr.rFonts.set(qn("w:eastAsia"), SONG)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(18)
sr(p.add_run("融资约束与企业专利产出：图示证据"), 15, True, "黑体")

figs = [
    ("fig1_分箱散点.png", "图1  融资约束与专利产出的十分位分组关系",
     "注：按 SA 指数从低到高将样本等分为十组，纵轴为组内专利产出均值，误差线为 95% 置信区间；"
     "第 1 组为融资约束最弱的企业，第 10 组为约束最强的企业。"),
    ("fig2_分组趋势.png", "图2  高、低融资约束组专利产出的时间演变",
     "注：每年以 SA 指数中位数为界分组，图中为组内均值。两组差距在样本期内持续存在且未收敛。"),
    ("fig3_系数图.png", "图3  不同设定下融资约束估计系数的稳健性",
     "注：圆点为点估计，横线为 95% 置信区间，被解释变量均为 ln(1+专利申请量)；"
     "蓝色为原始 SA 指数，红色为剔除规模—年龄机械成分后的超额融资约束，灰色为滞后一期设定。"),
    ("fig4_边际分解.png", "图4  融资约束作用于创新的广延边际与集约边际",
     "注：前两列被解释变量为二元变量（是否发生专利活动），后两列为对数化的专利数量；"
     "误差线为 95% 置信区间，n.s. 表示不显著。"),
]

for i, (fn, cap, note) in enumerate(figs):
    path = os.path.join(FIG, fn)
    ip = doc.add_paragraph()
    ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ip.paragraph_format.space_before = Pt(6 if i else 0)
    ip.paragraph_format.space_after = Pt(6)
    ip.add_run().add_picture(path, width=Cm(15.6))

    cp = doc.add_paragraph()
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cp.paragraph_format.space_after = Pt(3)
    sr(cp.add_run(cap), 10.5, True)

    np_ = doc.add_paragraph()
    np_.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    np_.paragraph_format.space_after = Pt(16)
    np_.paragraph_format.line_spacing = 1.0
    sr(np_.add_run(note), 8.5)

doc.save(OUT)
print("saved:", OUT)
