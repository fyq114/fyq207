"""
背景乐：三段鼓乐，按"闻鼓而进，闻金而退"来写。

────────────────────────────────────────────
为什么是"鼓 + 金"，而不是一段好听的旋律
────────────────────────────────────────────
古代战场靠听号令：鼓是**进**，金（钲、铙）是**退**。
所以这三段的区别不该是"配器换一换"，而是**这套号令还灵不灵**：

  calm   整备 —— 鼓点整齐、间隔清楚、由弱渐强。军队还在，号令还听得见。
  clash  总攻 —— 从"一步一鼓"加到连滚，多面鼓叠在一起，锣、角、人声全上。
  lose   劣势 —— 鼓点开始对不上拍：漏拍、拖拍、忽强忽弱，远处响起鸣金。
         这是三段里最要紧的一段：**它不是更猛的鼓，是敲不动的鼓**。
         玩家在劣势里不该被鼓舞，该听见自己的军队在散。

────────────────────────────────────────────
为什么把"谱"和"声音"分开
────────────────────────────────────────────
  score("calm") 只算出"第几秒敲哪件乐器、多大力"，不产生一个采样。
  render(谱)    才去合成波形。
分开的好处很实际：节奏对不对是**可以用数字检查的**（鼓点密度、偏离拍子的毫秒数、
有没有鸣金），而音色好不好只能靠耳朵。自检工具跑前者，人耳管后者。
如果谱和波形揉在一起，"这一段是不是真的变散了"就只能靠感觉。

────────────────────────────────────────────
几条自己定的规矩
────────────────────────────────────────────
  · 全部程序合成，不引入素材。理由同 ui/audio.py：版权、体积、可控。
  · 每段都是无缝循环（首尾交叉淡化）。玩家可能在同一段里待十分钟。
  · 鼓一律"低而不闷"：大鼓基频 65~82Hz，但必须带一层 150~1800Hz 的槌头，
    否则笔记本喇叭上只剩一点噗。这条和"战印落纸"踩过的是同一个坑。
  · 力度是算出来的弧线，不是随手 random：渐强要真的渐强，退潮要真的退。
"""

from __future__ import annotations

import math
import os
from pathlib import Path

# numpy 和 wave 都只在"合成"这一段用得上，而合成只在桌面版发生
# （网页版的 ogg 是打包时就转好的，`build()` 一看文件齐了就直接返回）。
# 所以两个都做成"缺了也不炸"：网页版（pygbag）的标准库包里没有 wave，
# 也没有 numpy 的 wheel，写在模块顶上会让整个游戏在 import 阶段就停住，
# 表现是"加载到一半没动静"，跟音频半点关系都看不出来。
try:
    import numpy as np
except ImportError:                   # 网页版没有 numpy：合成路径本来也走不到
    np = None

from ui import audio
from ui.dsp import SR, _band, _loopify, _norm, _noise, _place, _rng, _space

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "assets" / "bgm"

# 音频有改动就加一（和音效那套版本戳同一个道理：文件在，就不会重新生成）
_VERSION = 4

NAMES = ("calm", "clash", "lose")


# ============================================================
# 乐器
# ============================================================
def _bigdrum(r, f: float = 73.0, vel: float = 1.0, dark: bool = False) -> np.ndarray:
    """
    大鼓（抬鼓）。一声要能听出"四个人抬着、一个人抡"。

    三个成分缺一不可：
      · 鼓膜 —— 基频 + 约 1.6 倍的第二模态。皮革不是理想圆膜，第二个模态就在那附近；
        只做基频的话，听起来是"低音正弦"，不是鼓。
      · 鼓腔 —— 低通噪声。鼓不是只靠皮在响，腔里的空气也在动。
      · 槌头 —— 20 毫秒的"啪"，150~1800Hz。**这一层是给小喇叭的**：
        基频 73Hz 在笔记本上几乎听不见，人耳对 1kHz 附近才敏感。
        去掉它，手机上放出来就是"噗、噗"的一团。

    dark=True 是劣势用的同一面鼓：把 240Hz 以上压掉，起音也拉软。
    它不是"另一种鼓"，是"这面鼓今天敲不亮"。
    """
    dur = 1.9
    n = int(dur * SR)
    t = np.arange(n) / SR

    f0 = f * (1.0 + 0.55 * np.exp(-t * 18))          # 起音高一点，立刻落回去
    ph = 2 * np.pi * np.cumsum(f0) / SR
    body = np.sin(ph) * np.exp(-t * 3.5) + 0.35 * np.sin(1.62 * ph) * np.exp(-t * 5.0)

    air = _band(_noise(n, r), 35, 260) * np.exp(-t * 7) * 0.7

    m = int(0.020 * SR)
    hit = _band(_noise(m, r), 150, 2400) * np.exp(-np.arange(m) / (m * 0.25))

    x = body + air
    x[:m] += hit * 0.95
    if dark:
        x = _band(x, 0, 240) * np.minimum(1.0, t / 0.02)
    return _norm(x, 0.9) * vel


def _snare(r, f: float = 210.0, vel: float = 1.0) -> np.ndarray:
    """小鼓：短、干、带噪。它的作用不是"更响"，是让人听出鼓点变密了。"""
    dur = 0.30
    n = int(dur * SR)
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * f * t) * np.exp(-t * 26) * 0.7
    body += np.sin(2 * np.pi * f * 1.58 * t) * np.exp(-t * 34) * 0.4
    sn = _band(_noise(n, r), 600, 5200) * np.exp(-t * 24)
    h = int(0.004 * SR)
    sn[:h] *= np.linspace(0, 1, h)
    return _norm(body + sn * 0.9, 0.85) * vel


def _horn(r, f: float = 110.0, dur: float = 2.6, vel: float = 1.0,
          waver: float = 0.0) -> np.ndarray:
    """
    角：一根管子，不是一件乐器。

    泛音按奇次为主（管里的驻波就是这样），偶次给一点厚度；
    再加一层 500~2600Hz 的吹气噪声 —— 没有它，角声像合成器，
    有了它才像"有人在里面用力"。

    waver 是颤音深度。劣势那一段给 0.02：吹的人已经吹不稳了。
    """
    n = int(dur * SR)
    t = np.arange(n) / SR
    vib = 1.0 + waver * np.sin(2 * np.pi * 4.3 * t)
    ph = 2 * np.pi * np.cumsum(f * vib) / SR
    x = np.zeros(n)
    for k, a in ((1, 1.0), (2, 0.30), (3, 0.45), (4, 0.14), (5, 0.22), (6, 0.08)):
        x += a * np.sin(k * ph)
    x += _band(_noise(n, r), 500, 2600) * 0.10
    env = np.minimum(1.0, t / 0.30) * np.minimum(1.0, np.maximum(0.0, (dur - t) / 0.55))
    return _norm(x * env, 0.8) * vel


def _jin(r, f: float = 740.0, vel: float = 1.0) -> np.ndarray:
    """
    金（钲/铙）：收兵的信号。

    为什么它的泛音比鼓"难听"：金属敲出来就不是整数倍。
    整数倍听着像乐器在定音高，差一点点才是"一块被打的铜"。
    衰减也要长 —— 鼓是"打一下"，金是"一直在那儿响"，撤退的时候最怕的就是这个声音。
    """
    dur = 2.6
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for k, a, d in ((1.0, 1.0, 2.4), (2.37, 0.62, 3.2), (3.61, 0.42, 4.0),
                    (5.20, 0.26, 5.4), (7.10, 0.14, 7.2)):
        x += a * np.sin(2 * np.pi * f * k * t + r.uniform(0, 6.28)) * np.exp(-t * d)
    st = _band(_noise(int(0.015 * SR), r), 1800, 7000)
    x[:len(st)] += st * 0.5
    return _norm(x, 0.72) * vel


def _cymbal(r, vel: float = 1.0) -> np.ndarray:
    """钹：一片噪声加几个不和谐的金属音。总攻时用来"劈开"空气。"""
    dur = 2.2
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = _band(_noise(n, r), 2500, 9000) * np.exp(-t * 3.2)
    for f, a, d in ((420, 0.5, 2.2), (611, 0.35, 2.6), (893, 0.25, 3.0)):
        x += a * np.sin(2 * np.pi * f * t) * np.exp(-t * d)
    return _norm(x, 0.8) * vel


def _crowd(r, dur: float, level: float = 0.12, far: bool = False) -> np.ndarray:
    """
    千军呐喊：一团被风带着走的噪声，不是"很多人在说话"。

    做法是三个共振峰（人声的能量就集中在那几段）+ 慢速随机起伏。
    起伏必须慢（周期 2~9 秒）：快了像海浪，慢了才像"一阵一阵地喊"。
    """
    n = int(dur * SR)
    base = _band(_noise(n, r), 250, 1500)
    voice = (_band(base, 280, 520)
             + 0.7 * _band(base, 560, 980)
             + 0.3 * _band(base, 1100, 2400))
    t = np.arange(n) / SR
    env = (0.55 + 0.45 * np.sin(2 * np.pi * 0.31 * t + 1.1)) \
        * (0.60 + 0.40 * np.sin(2 * np.pi * 0.11 * t + 2.7))
    y = voice * env
    if far:
        y = _band(y, 0, 700)
    return _norm(y, 1.0) * level


def _windbed(seed: int, dur: float, level: float = 0.06) -> np.ndarray:
    r = _rng(seed)
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = _band(_noise(n, r), 70, 800)
    x *= 0.55 + 0.45 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.13 * t + 0.7))
    return _norm(x, 1.0) * level


# ============================================================
# 谱：只算"第几秒、敲什么、多大力"
# ============================================================
def _score_calm() -> dict:
    """
    整备。60 BPM，一拍一秒，一小节四拍 —— 这个速度正好是"一步一鼓"的缓行：
    鼓落下去，队伍走一步，鼓再落下去。

    力度是一条**拱形**：0.55 → 0.82 → 0.62。
    为什么不是一路渐强到底：这段要循环放，渐强到最后接回最弱会"啪"地掉一档。
    拱形回去，接缝就听不出来 —— 而"由弱渐强"这件事在前二十秒已经说完了。
    """
    beat = 1.0
    bars = 6
    dur = bars * 4 * beat
    ev = []
    arc = (0.55, 0.62, 0.72, 0.82, 0.74, 0.62)

    for b in range(bars):
        t0 = b * 4 * beat
        v = arc[b]
        # 一拍一记重击，三拍一记轻的 —— 中间那两拍的空，就是"呼吸"
        ev.append((t0, "drum", v, 73.0))
        ev.append((t0 + 2 * beat, "drum", v * 0.52, 73.0))
        # 小鼓极少：两小节里补一下，让人知道后面还有人在跟
        if b in (2, 4):
            ev.append((t0 + 2.5 * beat, "snare", 0.28, 210.0))
        if b in (1, 4):
            ev.append((t0 + 3 * beat, "snare", 0.16, 210.0))

    # 角声：只在起手处，一长一短。远处来的，所以力度低、混响重（在 render 里）
    ev.append((0.0, "horn", 0.26, 110.0))          # A2
    ev.append((3 * 4 * beat, "horn", 0.17, 146.8))  # D3，五度上去一点，不喧宾夺主

    return {"name": "calm", "dur": dur, "beat": beat, "bpm": 60, "ev": ev,
            "wet": 0.34, "t60": 2.2, "peak": 0.62, "loop": 0.6}


def _score_clash() -> dict:
    """
    总攻。132 BPM —— 一拍只剩 0.45 秒，"一步一鼓"已经被甩在身后了。

    结构是三层叠出来的，不是"把鼓敲快"：
      · 主鼓三面（65/73/82Hz，彼此错开 11、23 毫秒）—— 错开才有"多面鼓"，
        对齐了只是一面鼓加了音量。
      · 小鼓从第 5 小节起八分音符、第 9 小节起十六分音符 —— 密度是唯一的"急"。
      · 锣、钹、角、人声、零星兵刃 —— 它们在频谱的上方，让低频不至于糊成一团。
    """
    beat = 60.0 / 132.0
    bars = 12
    dur = bars * 4 * beat
    ev = []
    drums = ((73.0, 0.0), (65.4, 0.011), (82.0, 0.023))

    for b in range(bars):
        t0 = b * 4 * beat
        ramp = 0.70 + 0.30 * min(1.0, b / 8.0)
        for bt in (0, 2):
            for f, off in drums:
                ev.append((t0 + bt * beat + off, "drum",
                           ramp * (1.0 if bt == 0 else 0.85), f))
        for bt in (1, 3):
            ev.append((t0 + bt * beat, "drum", ramp * 0.42, 78.0))
        if b >= 4:
            k = 0.18 + 0.22 * min(1.0, (b - 4) / 6.0)
            for i in range(8):
                ev.append((t0 + i * beat / 2, "snare", k, 210.0))
        if b >= 8:
            for i in range(16):
                ev.append((t0 + i * beat / 4, "snare", 0.22 + 0.20 * i / 15, 235.0))

    for b in (0, 3, 6, 9):
        ev.append((b * 4 * beat, "cymbal", 0.5 if b < 8 else 0.72, 0.0))
    # 两声短角："上——上"，第二声高一个三度。总攻时号角不吹长音，长的拖不动人
    ev.append((3 * 4 * beat, "horn", 0.42, 146.8))
    ev.append((3 * 4 * beat + 0.55, "horn", 0.40, 174.6))
    ev.append((9 * 4 * beat, "horn", 0.50, 146.8))

    # 兵刃：第 8 小节之后零星几下，位置随机但种子固定
    r = _rng(2002)
    for _ in range(7):
        ev.append((r.uniform(8 * 4 * beat, dur - 0.6), "clang", 0.10, 0.0))

    return {"name": "clash", "dur": dur, "beat": beat, "bpm": 132, "ev": ev,
            "wet": 0.20, "t60": 1.3, "peak": 0.80, "loop": 0.5,
            "crowd": 0.13}


def _score_lose() -> dict:
    """
    劣势。52 BPM，比整备还慢 —— 因为鼓已经敲不动了，不是敲得快。

    骨架仍然是"一步一鼓"，但每一步都写死在下面这张表里：
      None = 没人敲（漏拍）；0.0 = 准时；正数 = 拖了多少秒。
    为什么不用随机去撒"拖拍"：随机只能得到"平均来说比较乱"，
    而这一段要的是**越来越乱** —— 第一小节还撑着，第四小节彻底掉队。
    乱的形状本身才是内容，所以它是写死的，不是撒出来的。

    第五小节那一记是全曲唯一一次"想撑一下"：力度给满 1.0，然后下一拍直接没有。
    撑一下又掉下去，比一路虚弱更像"撑不住"。

    鸣金在第三、第六小节各三声：三声是退兵的号令，不是一声警报。
    它必须**远**（wet 0.45、再压掉高频），因为吹号令的人在阵后。
    """
    beat = 60.0 / 52.0
    bars = 6
    dur = bars * 4 * beat
    r = _rng(3003)
    ev = []

    PLAN = (
        (0.000, 0.000),   # 第 1 小节：还撑得住，两下都在点上
        (0.000, 0.045),   # 第 2 小节：后半拍开始拖
        (None, 0.000),    # 第 3 小节：起手那一记没人敲
        (0.090, 0.130),   # 第 4 小节：两下都拖，越拖越远
        (0.000, None),    # 第 5 小节：一记重击之后，没人接
        (0.070, None),    # 第 6 小节：散了
    )
    VEL = ((0.62, 0.34), (0.58, 0.30), (None, 0.40),
           (0.52, 0.26), (1.00, None), (0.45, None))

    for b, (row, vel_row) in enumerate(zip(PLAN, VEL)):
        t0 = b * 4 * beat
        for i, late in enumerate(row):
            if late is None:
                continue
            v = vel_row[i] * r.uniform(0.94, 1.06)
            ev.append((t0 + i * 2 * beat + late, "drum", v, 70.0))

    # 第四小节末：一声没跟上的小鼓，像是有人犹豫着补了一下
    ev.append((3 * 4 * beat + 3.55 * beat, "snare", 0.14, 205.0))

    for b0 in (2, 5):
        t0 = b0 * 4 * beat
        for i in range(3):
            ev.append((t0 + i * 0.62, "jin", 0.34, 740.0 * (1 + 0.012 * i)))

    ev.append((4 * 4 * beat + 0.4, "horn", 0.15, 110.0))   # 一声发虚的角

    return {"name": "lose", "dur": dur, "beat": beat, "bpm": 52, "ev": ev,
            "wet": 0.45, "t60": 2.6, "peak": 0.55, "loop": 0.7,
            "crowd": 0.05, "crowd_far": True}


_SCORES = {"calm": _score_calm, "clash": _score_clash, "lose": _score_lose}
_SEED = {"calm": 1101, "clash": 2202, "lose": 3303}


def score(name: str) -> dict:
    """拿到一段的谱。渲染用，自检也用 —— 两边看的是同一份东西。"""
    return _SCORES[name]()


# ============================================================
# 渲染
# ============================================================
# 同一件乐器的波形缓存：键 -> 几条不同种子的样本，轮流取用。
# 为什么要缓存：一段总攻有 200 多下鼓，每下都从头合成（两次 FFT 带通）要十秒。
# 为什么不是只缓存一条：一模一样地重复 200 次，听起来是机器在敲。
# 所以每种音色存 4 条、循环取 —— 人的耳朵分不出第 5 下和第 1 下是同一份采样，
# 但分得出"每一模一样"。
_VOICES: dict = {}


def _voice(key, make, i: int) -> np.ndarray:
    lst = _VOICES.get(key)
    if lst is None:
        lst = _VOICES[key] = [make(k) for k in range(4)]
    return lst[i % 4]


def render(sc: dict) -> np.ndarray:
    """把谱变成波形。"""
    # 固定种子：同一条谱永远渲染出同一段波形。
    # 用 hash(name) 会让每次进程的种子都不同（PYTHONHASHSEED 随机），
    # 于是"这一版到底改了什么"就永远说不清。
    r = _rng(_SEED[sc["name"]])
    dur = sc["dur"]
    buf = np.zeros(int(dur * SR))
    dark = sc["name"] == "lose"
    count = 0

    for t0, inst, vel, f in sc["ev"]:
        count += 1
        if inst == "drum":
            wav = _voice(("drum", round(f, 1), dark),
                         lambda k: _bigdrum(_rng(k * 31 + 7), f, 1.0, dark=dark),
                         count)
            _place(buf, wav * vel, t0)
        elif inst == "snare":
            wav = _voice(("snare", round(f or 210.0, 1)),
                         lambda k: _snare(_rng(k * 17 + 3), f or 210.0, 1.0),
                         count)
            _place(buf, wav * vel, t0)
        elif inst == "horn":
            wav = 0.022 if sc["name"] == "lose" else 0.0     # 劣势的角已经吹不稳
            _place(buf, _horn(r, f, 2.9 if sc["name"] != "clash" else 1.0, vel, wav), t0)
        elif inst == "jin":
            _place(buf, _jin(r, f, vel), t0)
        elif inst == "cymbal":
            _place(buf, _cymbal(r, vel), t0)
        elif inst == "clang":
            _place(buf, audio._clang(r, r.uniform(900, 1800)), t0, vel)

    if sc.get("crowd"):
        buf += _crowd(r, dur, sc["crowd"], far=sc.get("crowd_far", False))
    buf += _windbed(7 if sc["name"] == "calm" else 11, dur,
                    0.055 if sc["name"] == "calm" else (0.085 if dark else 0.03))

    x = _space(buf, wet=sc["wet"], t60=sc["t60"],
               predelay=0.03 if sc["name"] != "clash" else 0.012)
    # 劣势的鸣金要在"阵后"，所以整体再压一道高频：远 = 高频先没
    if dark:
        x = x * 0.85 + _band(x, 0, 2600) * 0.15
    # 小喇叭补偿。三段的能量九成压在 80Hz 以下 —— 那是鼓的物理事实，
    # 但笔记本外放在 400Hz 以下几乎没有力气，不补的话玩家听到的是"嗡"。
    # 补法不是加低频（只会更闷），是把中频那一层提上来：一把固定的高架 EQ。
    # 系数 0.7 是量出来的：再高，鼓就变成"纸箱"；再低，小喇叭上又听不见。
    x = x + _band(x, 420, 3200) * 0.7
    return _loopify(_norm(x, sc["peak"]), sc["loop"])


# ============================================================
# 生成 / 读写
# ============================================================
def _write(name: str, x: np.ndarray) -> Path:
    """
    单声道 16bit。为什么不写立体声：
      这三段本来就没有声场（鼓在正前方），写两遍等于把文件翻一倍。
      混音器是立体声的，单声道进去会被自动铺到两个声道上。
    """
    BANK.mkdir(parents=True, exist_ok=True)
    p = BANK / f"{name}.wav"
    tmp = p.with_name(p.name + ".tmp")
    # 局部 import：见文件头，网页版没有 wave 模块，而这里它永远不会被调用。
    import wave

    s = (np.clip(x, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(s.tobytes())
    # 先写临时文件再改名：背景乐是在后台线程里合成的，
    # 主线程可能同一时刻就去 load 了。没这一步，偶尔会读到一个半截的 wav。
    os.replace(tmp, p)
    return p


def build(force: bool = False) -> int:
    """把三段合成到 assets/bgm。返回生成了几个（0 = 都已存在）。"""
    stamp = BANK / "_ver.txt"
    try:
        old = stamp.read_text(encoding="utf-8").strip()
    except Exception:
        old = ""
    if old != str(_VERSION):
        force = True

    made = 0
    for name in NAMES:
        # 网页版把配乐转成了 .ogg（体积差十倍）。这里只认 .wav 的话，
        # 打开页面会当场重合成三段配乐 —— 浏览器里那是几秒钟的卡死。
        p = BANK / f"{name}.wav"
        if (p.exists() or (BANK / f"{name}.ogg").exists()) and not force:
            continue
        _write(name, render(score(name)))
        made += 1
    if made or force:
        try:
            stamp.write_text(str(_VERSION), encoding="utf-8")
        except Exception:
            pass
    return made


if __name__ == "__main__":
    import time

    t0 = time.time()
    made = build(True)
    print(f"合成 {made} 段背景乐 -> {BANK}（{time.time() - t0:.1f}s）")
    for name in NAMES:
        sc = score(name)
        p = BANK / f"{name}.wav"
        print(f"  {name:<6} {sc['bpm']:>3} BPM  {sc['dur']:5.1f}s  "
              f"{len(sc['ev']):4d} 个音  {p.stat().st_size / 1024 / 1024:.1f} MB")
