# -*- coding: utf-8 -*-
"""融资约束与专利产出：四张可视化图"""
import os, csv
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.ticker import FuncFormatter

BASE = r"C:\Users\32639\WorkBuddy\金融大数据"
FIG = os.path.join(BASE, "output", "figs")
os.makedirs(FIG, exist_ok=True)

# ---------- 中文字体 ----------
for f in [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc"]:
    if os.path.exists(f):
        fm.fontManager.addfont(f)
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.facecolor"] = "white"
plt.rcParams["axes.facecolor"] = "white"
plt.rcParams["axes.edgecolor"] = "#8a8a8a"
plt.rcParams["axes.labelcolor"] = "#1a1a1a"
plt.rcParams["text.color"] = "#1a1a1a"
plt.rcParams["xtick.color"] = "#333333"
plt.rcParams["ytick.color"] = "#333333"
plt.rcParams["font.size"] = 11

C_MAIN = "#2B5C8A"     # 主色：深蓝
C_ACC  = "#B5443A"     # 强调：砖红
C_GREY = "#7A7A7A"
C_LIGHT = "#A8C4DC"

# ---------- 读数据 ----------
d = pd.read_stata(os.path.join(BASE, "output", "_final.dta"), convert_categoricals=False)
d = d.dropna(subset=["lpat", "lgrant", "SA"]).copy()

def demean2(df, cols, g1="firmid", g2="year", iters=40):
    X = df[cols].astype(float).copy()
    for _ in range(iters):
        X = X - X.groupby(df[g1]).transform("mean")
        X = X - X.groupby(df[g2]).transform("mean")
    return X

# =====================================================================
# 图1  分箱散点（剔除企业与年份固定效应后的偏残差关系）
# =====================================================================
R = demean2(d, ["lpat", "lgrant", "SA"])
R["SA"] = R["SA"] / R["SA"].std()          # 标准化，便于读斜率
d["SA_z"] = R["SA"]
d["lpat_r"], d["lgrant_r"] = R["lpat"], R["lgrant"]

fig, axes = plt.subplots(1, 2, figsize=(12.4, 5.2))
d["dec"] = pd.qcut(d["SA"], 10, labels=False) + 1
specs = [("lpat", "专利申请量  ln(1+Patent)", "(a)"),
         ("lgrant", "专利授权量  ln(1+Patent_grant)", "(b)")]

for ax, (col, ylab, tag) in zip(axes, specs):
    g = d.groupby("dec").agg(y=(col, "mean"), n=(col, "size"), sa=("SA", "mean"))
    se = d.groupby("dec")[col].std() / np.sqrt(g["n"])
    ax.errorbar(g.index, g["y"], yerr=1.96 * se, fmt="o-", ms=7, lw=2,
                color=C_MAIN, ecolor=C_LIGHT, elinewidth=1.5, capsize=3,
                mfc="white", mew=1.8, zorder=3, label="分箱均值（95% 置信区间）")
    b = np.polyfit(g.index, g["y"], 1)
    xx = np.linspace(1, 10, 50)
    ax.plot(xx, np.polyval(b, xx), color=C_ACC, lw=1.8, ls="--", zorder=2,
            label="线性趋势")
    ax.set_xticks(range(1, 11))
    ax.set_xlabel("融资约束 SA 十分位组（1 = 约束最弱，10 = 约束最强）", fontsize=11)
    ax.set_ylabel(ylab, fontsize=11.5)
    ax.set_title(f"{tag}  {ylab.split('  ')[0]}", fontsize=13,
                 fontweight="bold", loc="left", pad=10)
    ax.legend(frameon=False, fontsize=9.5, loc="lower left")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", color="#f0f0f0", lw=0.8)
    ax.set_axisbelow(True)
    # 首末组差异标注
    y1, y10 = g["y"].iloc[0], g["y"].iloc[-1]
    ax.text(0.035, 0.38,
            f"第 10 组较第 1 组\n下降 {abs(y10/y1-1)*100:.1f}%",
            transform=ax.transAxes, ha="left", va="center",
            fontsize=10, color=C_ACC, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.35", fc="#FBF3F1", ec=C_ACC, lw=0.9))

fig.suptitle("融资约束越强，企业专利产出越低：十分位分组证据",
             fontsize=14, fontweight="bold", y=0.98)
fig.text(0.5, 0.005,
         "注：按 SA 指数从低到高将样本等分为十组，图中为组内专利产出均值；误差线为 95% 置信区间。"
         "此图为未控制其他因素的原始均值，控制企业与年份固定效应后的估计见回归表。",
         ha="center", fontsize=8.6, color=C_GREY)
fig.tight_layout(rect=[0, 0.045, 1, 0.93])
fig.savefig(os.path.join(FIG, "fig1_分箱散点.png"), dpi=200, bbox_inches="tight")
CLEAN = os.path.join(FIG, "clean")
os.makedirs(CLEAN, exist_ok=True)
if fig._suptitle is not None:
    fig._suptitle.set_visible(False)
for _t in fig.texts:
    _t.set_visible(False)
fig.savefig(os.path.join(CLEAN, "fig1_分箱散点.png"), dpi=200, bbox_inches="tight")
plt.close(fig)


# =====================================================================
# 图2  高/低约束组的时间趋势
# =====================================================================
med = d.groupby("year")["SA"].transform("median")
d["grp"] = np.where(d["SA"] > med, "高融资约束组", "低融资约束组")
tr = (d.groupby(["year", "grp"])[["lpat", "lgrant"]]
        .mean().reset_index())

fig, axes = plt.subplots(1, 2, figsize=(12.4, 5.0), sharex=True)
for ax, (col, ylab, tag) in zip(axes,
        [("lpat", "专利申请量  ln(1+Patent)", "(a)"),
         ("lgrant", "专利授权量  ln(1+Patent_grant)", "(b)")]):
    for grp, color, mk in [("低融资约束组", C_MAIN, "o"), ("高融资约束组", C_ACC, "s")]:
        sub = tr[tr["grp"] == grp]
        ax.plot(sub["year"], sub[col], marker=mk, ms=4.5, lw=2,
                color=color, label=grp)
    ax.set_title(f"{tag}  {ylab.split('  ')[0]}", fontsize=13,
                 fontweight="bold", loc="left", pad=10)
    ax.set_xlabel("年份", fontsize=12)
    ax.set_ylabel(ylab, fontsize=12)
    ax.legend(frameon=False, fontsize=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", color="#eeeeee", lw=0.8)
    ax.set_axisbelow(True)

fig.suptitle("高、低融资约束组的专利产出演变（按年度中位数分组）",
             fontsize=14, fontweight="bold", y=0.98)
fig.text(0.5, 0.005,
         "注：每年以 SA 指数中位数为界将样本分为高、低融资约束两组，图中为组内均值。"
         "两组差距的持续存在与基准回归结论一致。",
         ha="center", fontsize=8.6, color=C_GREY)
fig.tight_layout(rect=[0, 0.035, 1, 0.94])
fig.savefig(os.path.join(FIG, "fig2_分组趋势.png"), dpi=200, bbox_inches="tight")
CLEAN = os.path.join(FIG, "clean")
os.makedirs(CLEAN, exist_ok=True)
fig._suptitle.set_visible(False)
for _t in fig.texts:
    _t.set_visible(False)
fig.savefig(os.path.join(CLEAN, "fig2_分组趋势.png"), dpi=200, bbox_inches="tight")
plt.close(fig)

print("fig1, fig2 done")

# =====================================================================
# 图3  多设定系数图
# =====================================================================
def read_est(path):
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    models = rows[0][1:]
    data = {m: {} for m in models}
    cur = None
    for r in rows[2:]:
        name = r[0].strip(); vals = r[1:]
        if name in ("N", "r2_a"):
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
    return models, data

TAB = os.path.join(BASE, "output", "tabs")
_, D2 = read_est(os.path.join(TAB, "t2.csv"))
_, D3 = read_est(os.path.join(TAB, "t3.csv"))
_, D5 = read_est(os.path.join(TAB, "t5.csv"))

def num(s):
    return float(str(s).replace("*", "").replace(",", "") or 0)

items = [
    ("（1）基准：仅双向固定效应",     D2["m1"]["SA"],     C_MAIN),
    ("（2）+ 企业层面控制变量",       D2["m2"]["SA"],     C_MAIN),
    ("（3）+ 行业×年份固定效应",      D2["m3"]["SA"],     C_MAIN),
    ("（4）超额融资约束",             D3["e1"]["SA_res"], C_ACC),
    ("（5）超额融资约束 + 行业×年份", D3["e2"]["SA_res"], C_ACC),
    ("（6）滞后一期融资约束",         D5["r2"]["LSA"],    C_GREY),
]
labels = [i[0] for i in items]
bs = np.array([num(i[1][0]) for i in items])
ses = np.array([num(i[1][1]) for i in items])
cols = [i[2] for i in items]

fig, ax = plt.subplots(figsize=(10.8, 5.6))
fig.suptitle("不同设定下融资约束对专利申请的估计系数", fontsize=14.5,
             fontweight="bold", y=0.965)
ypos = np.arange(len(items))[::-1]
for b, y, s_, c_ in zip(bs, ypos, ses, cols):
    ax.errorbar([b], [y], xerr=1.96 * s_, fmt="none",
                ecolor=c_, elinewidth=1.8, capsize=4, zorder=3)
ax.scatter(bs, ypos, s=95, c=cols, zorder=4, edgecolor="white", linewidth=1.2)
ax.axvline(0, color="#999999", lw=1.1, ls="--", zorder=1)
for b, y in zip(bs, ypos):
    ax.text(b, y + 0.30, f"{b:.3f}", ha="center", va="bottom",
            fontsize=10, color="#1a1a1a", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.16", fc="white", ec="none"))
ax.set_yticks(ypos)
ax.set_yticklabels(labels, fontsize=10.5)
ax.set_xlabel("SA 系数估计值（被解释变量：ln(1+专利申请量)）", fontsize=12)
ax.set_ylim(-0.62, len(items) - 0.28)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.grid(axis="x", color="#eeeeee", lw=0.8)
ax.set_axisbelow(True)
fig.text(0.5, 0.005,
         "注：圆点为点估计，横线为 95% 置信区间，均以 ln(1+专利申请量) 为被解释变量；蓝色为原始 SA 指数，红色为剔除规模—年龄机械成分后的超额融资约束，灰色为滞后一期设定。",
         ha="center", fontsize=8.6, color=C_GREY)
fig.tight_layout(rect=[0, 0.05, 1, 0.93])
fig.savefig(os.path.join(FIG, "fig3_系数图.png"), dpi=200, bbox_inches="tight")
CLEAN = os.path.join(FIG, "clean")
os.makedirs(CLEAN, exist_ok=True)
if fig._suptitle is not None:
    fig._suptitle.set_visible(False)
for _t in fig.texts:
    _t.set_visible(False)
fig.savefig(os.path.join(CLEAN, "fig3_系数图.png"), dpi=200, bbox_inches="tight")
plt.close(fig)
print("fig3 done")

# =====================================================================
# 图4  广延边际 vs 集约边际
# =====================================================================
_, D7 = read_est(os.path.join(TAB, "t7.csv"))
m = ["g1", "g2", "g3", "g4"]
lab = ["是否申请专利\n（广延边际）", "是否获得授权\n（广延边际）",
       "申请量\n（集约边际）", "授权量\n（集约边际）"]
bs4 = np.array([num(D7[x]["SA_res"][0]) for x in m])
se4 = np.array([num(D7[x]["SA_res"][1]) for x in m])
c4 = [C_GREY, C_GREY, C_ACC, C_ACC]

fig, ax = plt.subplots(figsize=(9.6, 5.2))
x = np.arange(4)
bars = ax.bar(x, bs4, width=0.56, color=c4, alpha=0.88, zorder=3)
ax.errorbar(x, bs4, yerr=1.96 * se4, fmt="none", ecolor="#333333",
            elinewidth=1.6, capsize=5, zorder=4)
ax.axhline(0, color="#666666", lw=1.1)
for xi, b, s in zip(x, bs4, se4):
    sig = "***" if abs(b / s) > 2.58 else ("**" if abs(b / s) > 1.96 else
          ("*" if abs(b / s) > 1.645 else " n.s."))
    ytxt = b - 1.96 * s - 0.022 if b < 0 else b + 1.96 * s + 0.012
    ax.text(xi, ytxt, f"{b:.3f}{sig}", ha="center",
            va="top" if b < 0 else "bottom", fontsize=11, fontweight="bold",
            color="#1a1a1a",
            bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.9))
ax.set_xticks(x)
ax.set_xticklabels(lab, fontsize=10.5)
ax.set_ylabel("超额融资约束 SA_res 的估计系数", fontsize=12)
ax.set_title("融资约束作用于创新的哪一边际？", fontsize=14,
             fontweight="bold", loc="left", pad=12)
ax.set_ylim((bs4 - 1.96 * se4).min() - 0.11, (bs4 + 1.96 * se4).max() + 0.07)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.grid(axis="y", color="#eeeeee", lw=0.8)
ax.set_axisbelow(True)
fig.text(0.5, 0.005,
         "注：被解释变量中，前两列为二元变量（是否发生专利活动），后两列为对数化的专利数量；括号误差线为 95% 置信区间。",
         ha="center", fontsize=8.6, color=C_GREY)
fig.tight_layout(rect=[0, 0.045, 1, 1])
fig.savefig(os.path.join(FIG, "fig4_边际分解.png"), dpi=200, bbox_inches="tight")
CLEAN = os.path.join(FIG, "clean")
os.makedirs(CLEAN, exist_ok=True)
if fig._suptitle is not None:
    fig._suptitle.set_visible(False)
for _t in fig.texts:
    _t.set_visible(False)
fig.savefig(os.path.join(CLEAN, "fig4_边际分解.png"), dpi=200, bbox_inches="tight")
plt.close(fig)
print("fig4 done")
