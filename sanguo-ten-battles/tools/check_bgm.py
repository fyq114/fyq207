"""
背景乐自检：三段鼓乐在不在、循环接不接得上、节奏有没有照着"闻鼓而进"来写。

用法：python -m tools.check_bgm   或双击 check_bgm.bat

为什么这一份自检要和音效那份分开：
  音效是"点一下响一下"，错了立刻听得出来；配乐是铺在背景里放着的东西，
  前三个音听着没问题，放到第三十秒才发现它一直在原地打转 —— 而那时
  玩家已经在同一个调子上待了十分钟。所以配乐必须有一份能跑到"整段"的检查。

为什么节奏部分不看波形、看谱：
  波形里有混响、有风声、有循环交叉淡化，想从里面数出"第几秒敲了鼓"
  要么很脆（阈值一抖就数错），要么很贵。而"节奏对不对"本来就是个谱面上的问题：
  鼓点密度、偏离拍子多少毫秒、有没有鸣金 —— 这些直接问 score() 就有确定答案。
  波形那一侧只查它擅长的：电平、频谱、接缝。
"""

from __future__ import annotations

import os
import sys
import wave

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SANGUO_MUTE"] = "1"
os.environ.setdefault("SANGUO_SKIP_SPLASH", "1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
import pygame

from ui import audio, bgm

OK = 0
BAD = 0


def check(name: str, cond, detail: str = "") -> None:
    global OK, BAD
    if cond:
        OK += 1
        print(f"[OK]  {name}" + (f"  {detail}" if detail else ""))
    else:
        BAD += 1
        print(f"[FAIL] {name}  {detail}")


def load(name: str):
    p = bgm.BANK / f"{name}.wav"
    with wave.open(str(p)) as w:
        n, sr, ch = w.getnframes(), w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(n), dtype="<i2").astype(float) / 32768
    return x, sr, ch


def rms(x):
    return float(np.sqrt((x ** 2).mean())) if len(x) else 0.0


def a_weight_share(x: np.ndarray, sr: int, lo: float = 300.0) -> float:
    """
    A 计权之后，lo 赫兹以上占多少。

    为什么要计权：裸能量里九成压在 80Hz 以下，那是鼓的物理事实，不是缺陷 ——
    但人耳对 60Hz 的敏感度比对 1kHz 低三十多分贝。按裸能量算，一段"小喇叭上
    明明听得清"的鼓乐会被判成"全是低频"；按 A 计权算，才对应"人听到的是什么"。
    """
    X = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    f2 = f ** 2
    ra = (12194 ** 2 * f2 ** 2) / (
        (f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2))
        * (f2 + 12194 ** 2))
    w = np.maximum(ra, 1e-12) ** 2          # 功率域权重（20log -> 平方）
    W = X * w
    return float(W[f >= lo].sum() / (W.sum() or 1.0))


# ============================================================
print("=" * 66)
print("① 文件：三段都在、格式对、不是静音")
print("=" * 66)
bgm.build(False)
missing = [n for n in bgm.NAMES if not (bgm.BANK / f"{n}.wav").exists()]
check("三段背景乐齐全", not missing, f"缺 {missing}")

tracks = {}
for n in bgm.NAMES:
    if (bgm.BANK / f"{n}.wav").exists():
        tracks[n] = load(n)

bad_fmt = [n for n, (_x, sr, ch) in tracks.items() if sr != 44100 or ch != 1]
check("都是 44.1k 单声道", not bad_fmt, f"{bad_fmt}")

lens = {n: len(x) / 44100 for n, (x, _sr, _ch) in tracks.items()}
check("每段 18~32 秒", all(18 <= d <= 32 for d in lens.values()),
      " / ".join(f"{n} {d:.1f}s" for n, d in lens.items()))

peaks = {n: float(np.abs(x).max()) for n, (x, _sr, _ch) in tracks.items()}
check("都不削波", all(p <= 0.99 for p in peaks.values()),
      " / ".join(f"{n} {p:.2f}" for n, p in peaks.items()))

levels = {n: rms(x) for n, (x, _sr, _ch) in tracks.items()}
check("都不是静音", all(v > 0.02 for v in levels.values()),
      " / ".join(f"{n} {v:.3f}" for n, v in levels.items()))

# ============================================================
print()
print("=" * 66)
print("② 循环：首尾接得上（这段要一直放，接缝一响就毁了）")
print("=" * 66)
seam_bad = []
for n, (x, _sr, _ch) in tracks.items():
    edge = int(0.10 * 44100)
    d = abs(rms(x[:edge]) - rms(x[-edge:]))
    if d > levels[n] * 0.40:
        seam_bad.append(f"{n} 差 {d:.3f}")
check("首尾 100ms 的电平接近", not seam_bad, f"{seam_bad}")

# ============================================================
print()
print("=" * 66)
print("③ 听感：笔记本喇叭上听得见，且三段有明显的轻重")
print("=" * 66)
shares = {n: a_weight_share(x, 44100) for n, (x, _sr, _ch) in tracks.items()}
check("A 计权后 300Hz 以上 ≥65%（小喇叭听得见）",
      all(v >= 0.65 for v in shares.values()),
      " / ".join(f"{n} {v:.0%}" for n, v in shares.items()))

# 三段必须是三种分量：总攻最响，劣势最轻。反过来说明动态弧线写错了
check("总攻 > 整备 > 劣势（响度）",
      levels["clash"] > levels["calm"] > levels["lose"],
      f"{levels['clash']:.3f} / {levels['calm']:.3f} / {levels['lose']:.3f}")

# ============================================================
print()
print("=" * 66)
print("④ 节奏：鼓点从「一步一鼓」到连滚，劣势那一段开始对不上拍")
print("=" * 66)
sc = {n: bgm.score(n) for n in bgm.NAMES}
dens = {n: sum(1 for e in s["ev"] if e[1] in ("drum", "snare")) / s["dur"]
        for n, s in sc.items()}
check("总攻的鼓点密度是整备的 4 倍以上",
      dens["clash"] >= dens["calm"] * 4,
      f"{dens['clash']:.1f} 次/秒 vs {dens['calm']:.1f} 次/秒")

# "十步一鼓是急进" -> 总攻里必须真的出现连续滚奏，而不只是"快一点"
win = 1.0
best = 0
ev = sorted(t for t, i, _v, _f in sc["clash"]["ev"] if i in ("drum", "snare"))
j = 0
for i, t0 in enumerate(ev):
    while ev[i] - ev[j] > win:
        j += 1
    best = max(best, i - j + 1)
check("总攻里有一秒内的连滚（≥8 下）", best >= 8, f"最密一秒 {best} 下")

def grid_dev(s):
    """鼓点离最近一整拍有多远（秒）。这就是"拖拍、错位"的量。"""
    beat = s["beat"]
    out = []
    for t0, inst, _v, _f in s["ev"]:
        if inst != "drum":
            continue
        out.append(abs(t0 - round(t0 / beat) * beat))
    return out

dev_calm = grid_dev(sc["calm"])
dev_lose = grid_dev(sc["lose"])
m_calm = sum(dev_calm) / max(1, len(dev_calm))
m_lose = sum(dev_lose) / max(1, len(dev_lose))
check("整备的鼓全踩在拍上（偏离 <15ms）", max(dev_calm) < 0.015,
      f"最大 {max(dev_calm) * 1000:.0f}ms")
check("劣势的鼓明显错位（平均 ≥20ms，且是整备的 5 倍以上）",
      m_lose >= 0.020 and m_lose >= m_calm * 5 + 0.005,
      f"劣势 {m_lose * 1000:.0f}ms vs 整备 {m_calm * 1000:.0f}ms")

# 漏拍：整备每小节两下，一下不少；劣势该有人没跟上
per_bar_calm = sum(1 for e in sc["calm"]["ev"] if e[1] == "drum") / 6
per_bar_lose = sum(1 for e in sc["lose"]["ev"] if e[1] == "drum") / 6
check("劣势有漏拍（每小节鼓数少于两下）", per_bar_lose < 2.0,
      f"{per_bar_lose:.1f} 下/小节（整备 {per_bar_calm:.1f}）")

# "闻金而退"：鸣金只能出现在劣势，而且是三声一组
n_jin = {n: sum(1 for e in s["ev"] if e[1] == "jin") for n, s in sc.items()}
check("只有劣势有鸣金", n_jin["lose"] >= 3 and n_jin["calm"] == 0 and n_jin["clash"] == 0,
      f"{n_jin}")

# ============================================================
print()
print("=" * 66)
print("⑤ 接进游戏：界面说该放哪段，音频层就得跟着换")
print("=" * 66)
check("静音时 bgm() 不抛异常", audio.bgm("calm") is None)

from ui.app import App          # noqa: E402  （放在后面：它要初始化 pygame）
from pathlib import Path        # noqa: E402
from core import progress as prog, settings as pref  # noqa: E402

real_prog, real_pref = prog.PATH, pref.PATH
prog.PATH = Path("assets") / "_bgmcheck_prog.json"
pref.PATH = Path("assets") / "_bgmcheck_pref.json"
try:
    app = App()
    app.scene = "prepare"
    m_prepare = app.mood()
    app.start_campaign("guandu", with_prologue=False)
    app.settings["tutorial_seen"] = True
    app.modal = None
    app.refresh()
    m_open = app.mood()

    app._clash_until = pygame.time.get_ticks() + 5000
    m_clash = app.mood()
    app._clash_until = 0

    me = next(f for f in app.snap["factions"] if f.get("is_player"))
    me["route"] = 0.30
    m_lose = app.mood()
    me["route"] = 0.95

    app.session.winner = "wu"
    m_over = app.mood()

    check("选战界面放整备", m_prepare == "calm", f"{m_prepare}")
    check("开局（还没打）放整备", m_open == "calm", f"{m_open}")
    check("交战窗口放总攻", m_clash == "clash", f"{m_clash}")
    check("粮道断了放劣势", m_lose == "lose", f"{m_lose}")
    check("结算不放（有自己的鼓）", m_over is None, f"{m_over}")
finally:
    prog.PATH.unlink(missing_ok=True)
    pref.PATH.unlink(missing_ok=True)
    prog.PATH, pref.PATH = real_prog, real_pref

# ============================================================
print()
print(f"通过 {OK} 项，失败 {BAD} 项")
if BAD:
    print("背景乐自检未通过 [FAIL]")
    sys.exit(1)
print("背景乐自检通过 [OK]")
