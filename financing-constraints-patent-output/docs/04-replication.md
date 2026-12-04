# 04 复现指南

## 1. 环境

| 组件 | 版本 | 说明 |
|---|---|---|
| Stata | StataNow 19.5（StataMP 64-bit） | Stata 16+ 均可，需支持 `reghdfe` |
| Python | 3.13.14 | 3.9+ 均可 |
| pandas | 3.0.6 | 读 `.dta`、生成表格 |
| numpy | 2.5.3 | — |
| matplotlib | 3.11.2 | 绘图，中文字体用 Microsoft YaHei |
| python-docx | 1.2.0 | 生成 Word |
| pymupdf | 2.1 | Word→PDF→PNG 目检（可选） |

### Stata 外部命令

```
ssc install reghdfe, replace
ssc install ftools, replace
ssc install estout, replace
ssc install coefplot, replace     // 可选
```

`xtnbreg` 为 Stata 官方命令，无需安装。

---

## 2. 路径设置

所有脚本开头有两个 global，需要按自己的环境改：

```stata
global raw "D:/金融大数据"                                  // 原始数据目录
global out "C:/Users/32639/WorkBuddy/金融大数据/output"      // 中间文件与结果目录
```

Python 脚本用的是绝对路径，集中在文件头部：

```python
BASE = r"C:\Users\32639\WorkBuddy\金融大数据"
FIG  = os.path.join(BASE, "output", "figs")
```

---

## 3. 运行顺序

### 3.1 最小可复现路径（生成论文里的全部数字）

```bash
cd code/stata

# ① 合并三张原始表 → _base.dta / _fc.dta / _pat.dta
StataMP-64.exe /e do 01_prep.do

# ② 构建论文分析样本 → _final2.dta（含自检）
StataMP-64.exe /e do 02_build_analysis.do

# ③ 正式估计 → results/tables/t2.csv … t7.csv
#    注意：30_final.do 读的是 _ana.dta / _final.dta
#    若只跑了 ①②，请把第 7 行的 use "$out/_ana.dta" 改为 use "$out/_final2.dta"
StataMP-64.exe /e do 30_final.do

# ④ 边际分解（表 7）
StataMP-64.exe /e do 32_margin_export.do

# ⑤ 负二项精确样本量与 IRR（表 5 的 N）
StataMP-64.exe /e do 33_nbN.do
```

> `30_final.do` 与 `32_margin_export.do` 默认读 `_final.dta`，
> 那是原始执行路径中由 `06_pairs.do` 生成 `_ana.dta`、再由 `30_final.do`
> 后半段派生出来的版本。两者内容一致（已验证），
> 若想完全按最小路径跑，把 `use` 语句改成 `_final2.dta` 即可。

### 3.2 生成文档

```bash
cd code/python

python 40_make_docx.py    # 表 2—表 7 的三线表 Word（读 results/tables/*.csv）
python 50_figs.py         # 图 1—图 4（PNG，含 clean/ 无标题版）
python 51_fig_docx.py     # 图集 Word
python 60_paper.py        # 完整论文（含 OMML 公式、表格、插图、参考文献）
```

### 3.3 选题筛查（可选，跑得慢）

```bash
cd code/stata
StataMP-64.exe /e do 02_test.do           # 检查数据自带 DID 的编码
StataMP-64.exe /e do 03_compare.do        # 两种政策冲击对比
StataMP-64.exe /e do 04_battery.do        # 漂绿数据变量结构
StataMP-64.exe /e do 05_battery2.do       # DID 九变量筛查（需辅助数据）
StataMP-64.exe /e do 06_pairs.do          # 候选组合筛查 → _ana.dta
StataMP-64.exe /e do 07_pairs2.do … 11_topicA.do
```

这些脚本会产生大量不显著结果，是"否决留痕"，不必重跑即可理解结论
（直接读 `results/logs/` 里对应的日志更快）。

---

## 4. 预期产出与核对点

跑完后请对照下表，数字对不上说明数据口径不同。

| 产出 | 文件 | 核对值 |
|---|---|---|
| 基准：SA → 专利申请 | `t2.csv` 列 m2 | **−0.6262**，se 0.1875，N 42,207 |
| 基准：SA → 专利授权 | `t2.csv` 列 m4 | **−0.6895**，se 0.1726，N 42,207 |
| 行业×年份 FE 版 | `t2.csv` 列 m3 | **−0.4944**，se 0.1843，N 42,196 |
| 超额融资约束 → 申请 | `t3.csv` 列 e1 | **−0.5372**，se 0.1145，N 42,207 |
| 负二项 IRR | `t4.csv` 列 n1 | 系数 **−0.1597**，IRR 0.852 |
| 边际分解：广延 | `t7.csv` 列 g1 | **−0.0206**，se 0.0352，t=−0.58 |
| 边际分解：集约 | `t7.csv` 列 g3 | **−0.3970**，se 0.1107，t=−3.59 |
| 描述统计 | `desc_stats.csv` | SA 均值 3.8654、标准差 0.2715 |
| 论文 | `paper/*.docx` | 11 页，7 表 4 图 |

---

## 5. 关于 4,868 家企业

论文里写"4,868 家企业"，这个数字容易被质疑（合并样本是 5,214 家）。
它是这样得到的：

1. 列表删除后 42,280 个观测、4,941 家企业；
2. `reghdfe` 剔除 `firmid` 或 `year` 只出现一次的单例组，降到 42,207 个观测；
3. 此时剩余 4,868 家企业。

Python 复核代码：

```python
import pandas as pd
f = pd.read_stata(r"...\output\_final.dta", convert_categoricals=False)
X = "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare".split()
sub = f.dropna(subset=["lpat", "SA"] + X)[["stkcd", "year", "firmid"]]
prev = -1
while prev != len(sub):
    prev = len(sub)
    sub = sub[sub.groupby("firmid").firmid.transform("size") > 1]
    sub = sub[sub.groupby("year").year.transform("size") > 1]
print(len(sub), sub.stkcd.nunique())   # → 42207 4868
```

---

## 6. 常见报错

| 报错 | 原因 | 处理 |
|---|---|---|
| `r(111) variable not found` | merge 时键变量名不一致 | 两张表都 `rename` 成 `stkcd` / `year` |
| `r(459) repeated time values` | `xtset` 前有重复的 `stkcd`—`year` | `duplicates drop stkcd year, force` |
| `reghdfe not found` | 未装外部命令 | `ssc install reghdfe` + `ftools` |
| 中文乱码 | do 文件用了 GBK | 另存为 UTF-8 无 BOM |
| Git Bash 下 Stata 静默退出、无日志 | `/e` 被 MSYS 转成路径 | 加 `MSYS2_ARG_CONV_EXCL='*'` 前缀 |
| `use ... _ana.dta not found` | 只跑了最小路径 | 改用 `_final2.dta`，或先跑 `06_pairs.do` |

---

## 7. 从 Word 里核对数字的方法

论文中的表格不是手抄的，而是由 `40_make_docx.py` 直接读 `results/tables/*.csv` 生成。
若要核对某个数字，从 CSV 找到对应行列即可，二者应完全一致。

如需把 Word 转成 PDF 逐页目视检查（生成过程中就是这么做的）：

```powershell
$w = New-Object -ComObject Word.Application
$w.Visible = $false
$doc = $w.Documents.Open("...\paper\研究论文_融资约束与企业专利产出.docx")
$doc.SaveAs([ref]"...\_preview.pdf", [ref]17)
$doc.Close(); $w.Quit()
```

```python
import pymupdf
d = pymupdf.open("_preview.pdf")
for i in range(len(d)):
    d[i].get_pixmap(dpi=150).save(f"_p{i}.png")
```
