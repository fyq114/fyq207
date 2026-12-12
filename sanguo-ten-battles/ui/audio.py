"""
音效层：全部由程序合成，不依赖任何音频素材。

────────────────────────────────────────────
为什么不用现成的音效包
────────────────────────────────────────────
三个理由，按重要性排：
  1. 版权。网上找的"古战场音效"来路不明，一旦要发给别人玩就是麻烦。
  2. 体积。几十个 wav 塞进仓库，比代码本身还大；合成只要一个 numpy。
  3. 可控。要把"马蹄声"调得像马蹄，靠的是"低频撞击 + 高频碎响 + 节奏"，
     这三样都是参数。用现成素材反而改不动 —— 太响、太长、太现代，只能忍。

合成结果缓存在 assets/sfx/*.wav：第一次启动生成一次（约一两秒），
之后只读文件，秒开。删掉了也会自己长回来，不会因为缺文件就哑掉。

────────────────────────────────────────────
为什么所有音都短、且允许循环
────────────────────────────────────────────
一回合是玩家点一下"结束回合"，不是实时战场。所以：
  · 事件音（马踏、交战、城破）控制在一两秒 —— 长了会拖住节奏，
    玩家连点两下就叠成一团噪音。
  · 环境音（风、水、雨、火）必须能无缝循环，因为它要一直响。
    做法是首尾各取 0.2 秒交叉淡化，接缝处听不出来。

────────────────────────────────────────────
听不见也不能崩
────────────────────────────────────────────
没声卡、被远程桌面占用、混音器初始化失败 —— 一律静默降级。
这个模块对外只暴露"播一下"和"设置环境音"，调用方不需要判断有没有声音。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional

# numpy 只在「合成音效」时用，而网页版（pygbag）根本不带 numpy 的 wheel
# （省 12 MB 的下载）。这里做成「缺了也不炸」：模块照样 import 成功，
# 合成路径在网页版永远走不到 —— ogg 是打包时转好的，`build()` 一看文件齐了
# 就直接返回。写在模块顶上硬 import，会让整个游戏在启动阶段就停住，
# 表现是「加载到一半没动静」，跟音频半点关系都看不出来。
try:
    import numpy as np
except ImportError:
    np = None

from ui.dsp import (SR, _band, _env_ad, _loopify, _mix, _norm, _noise,
                    _place, _rng)

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "assets" / "sfx"
MUSIC = ROOT / "assets" / "bgm"          # 背景乐（合成见 ui/bgm.py）


def _audio_file(folder: Path, name: str) -> Optional[Path]:
    """
    找一个音源文件。桌面版是程序合成的 .wav，网页版为了下载体积换成了 .ogg。

    为什么两种都要认：网页版那 11 MB 的 wav 换成 ogg 只要 1 MB 出头，
    而播放代码完全一样 —— 换格式只该是"打包时转一下"，不该是"两套音频逻辑"。
    认不到就返回 None，调用方照旧降级成没声，不会崩。
    """
    for ext in (".wav", ".ogg"):
        p = folder / f"{name}{ext}"
        if p.exists():
            return p
    return None

# 混音器没起来（无声卡 / 被占用）时，所有调用变成空操作
_ok = False
_sounds: Dict[str, "object"] = {}
_enabled = True
_env: Dict[str, "object"] = {}       # 正在循环的环境音：名字 -> Channel
# 环境声的总音量。这个数是从"谁该让谁"倒推出来的，不是随手拧的：
#
#   实测四条环境声的 A 计权 RMS（人耳实际听到的响度，不是峰值）：
#       风 0.0684 / 水 0.0766 / 雨 0.1164 / 火 0.0485
#   而背景乐 calm 0.0174、clash 0.0243（按 0.62 推子推出去 ≈ 0.0108 / 0.0151）。
#   原来的 0.34 推出来：风 0.0233、雨 0.0396 —— 比背景乐响 2.4 到 4 倍。
#   于是"有风声的那几场"听起来像没有音乐，"晴天那几场"音乐又很清楚，
#   玩家看到的现象是"有些战役有背景乐，有些没有"。
#
#   现在把环境声压到背景乐之下约 6 分贝（0.075 × 等响配平后 ≈ 0.0051），
#   音乐是底，环境声是"这地方有点风"的提示，不是主角。
_vol_env = 0.075

# 四条环境声的等响配平。同一个推子上，雨比风响 4.6dB、火比风轻 3dB ——
# 不配平的话，"调到刚好听见风"和"调到刚好不吵"会是两个完全不同的数，
# 换一场战役天气一变，音量就得重新猜一次。配平之后只剩一个旋钮。
AMBIENT_TRIM = {"wind": 1.00, "water": 0.88, "rain": 0.50, "fire": 1.25}

# 背景乐：0/1 两个预留通道轮流用，换曲时旧的淡出、新的淡入，接缝听不出来。
# 为什么不用 pygame.mixer.music：它只有一条流，换曲必须先停旧的，
# 那一下就是"咔"。两个普通声道反而能做真正的交叉。
_music: Dict[str, "object"] = {}
_music_name: Optional[str] = None
_music_slot = 0
# 背景乐推子。0.55 → 0.62 是和环境声一起定的：环境声压到 0.075 之后，
# 这一档才真正是"底下那层"，而不是和风雨抢耳朵。
_music_vol = 0.62


# ============================================================
# 合成工具
# ============================================================
# ============================================================
# 具体的音
# ============================================================
def _hoof(r, pitch: float = 1.0) -> np.ndarray:
    """
    一声马蹄 = 低频"闷响" + 高频"碎响"。
    只做低频像敲鼓，只做高频像拍手 —— 两样叠起来才是蹄铁砸在土路上。
    """
    n = int(0.13 * SR)
    t = np.arange(n) / SR
    f = 74 * pitch
    body = np.sin(2 * np.pi * f * t + 0.7 * np.sin(2 * np.pi * f * 2.6 * t))
    body *= np.exp(-t * 30)
    click = _band(_noise(n, r), 500, 3200) * np.exp(-t * 62) * 0.5
    return body * 0.8 + click


def _march() -> np.ndarray:
    """行军：一队骑兵由远及近的蹄声。节奏略有不齐，才像一队人而不是一台机器。"""
    r = _rng(11)
    dur = 1.7
    buf = np.zeros(int(dur * SR))
    t = 0.02
    k = 0
    while t < dur - 0.12:
        pitch = 0.94 + 0.12 * (k % 3) / 2 + r.uniform(-0.03, 0.03)
        g = 0.65 + 0.35 * min(1.0, t / 0.7)      # 由远及近
        _place(buf, _hoof(r, pitch), t, g * r.uniform(0.85, 1.0))
        t += r.uniform(0.105, 0.135)
        k += 1
    # 一层很轻的土路底噪，让蹄声不悬在空中
    buf += _band(_noise(len(buf), r), 80, 700) * 0.045
    return _norm(buf, 0.8)


def _clang(r, f0: float) -> np.ndarray:
    """一记兵刃相交：几个不和谐泛音 + 起音噪声。和谐了就像铃铛，不像铁。"""
    n = int(1.1 * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for mult, amp in ((1.0, 1.0), (1.51, 0.55), (2.33, 0.4), (3.71, 0.22), (5.2, 0.12)):
        x += amp * np.sin(2 * np.pi * f0 * mult * t + r.uniform(0, 6.28))
    x *= np.exp(-t * r.uniform(8, 13))
    n0 = int(0.03 * SR)
    x[:n0] += _noise(n0, r) * 0.7 * np.exp(-np.arange(n0) / (n0 * 0.3))
    return x


def _clash() -> np.ndarray:
    """交战：十几下碰撞挤在一秒半里，中间垫两记闷鼓。"""
    r = _rng(23)
    dur = 1.6
    buf = np.zeros(int(dur * SR))
    for i in range(13):
        at = 0.03 + i * r.uniform(0.07, 0.13)
        if at > dur - 0.2:
            break
        _place(buf, _clang(r, r.uniform(820, 1900)), at, r.uniform(0.35, 1.0))
    for at in (0.0, 0.55):
        n = int(0.5 * SR)
        t = np.arange(n) / SR
        d = np.sin(2 * np.pi * 58 * t + 0.6 * np.sin(2 * np.pi * 92 * t)) * np.exp(-t * 9)
        _place(buf, d, at, 0.55)
    return _norm(buf, 0.9)


def _raid() -> np.ndarray:
    """劫粮：马蹄更急（间隔短），尾巴上一声火起。"""
    r = _rng(37)
    dur = 1.5
    buf = np.zeros(int(dur * SR))
    t = 0.0
    k = 0
    while t < 1.0:
        _place(buf, _hoof(r, 1.05 + r.uniform(-0.04, 0.06)), t, 0.55 + 0.4 * r.random())
        t += r.uniform(0.075, 0.095)
        k += 1
    fire = _fire(0.7)
    _place(buf, fire, 0.85, 0.45)
    return _norm(buf, 0.85)


def _fire(dur: float = 2.6) -> np.ndarray:
    """火：低频呼呼 + 随机爆裂。爆裂不能太密，密了像下雨。"""
    r = _rng(51)
    n = int(dur * SR)
    base = _band(_noise(n, r), 60, 900) * 0.55
    t = np.arange(n) / SR
    base *= 0.75 + 0.25 * np.sin(2 * np.pi * 0.7 * t + 1.2)
    for _ in range(int(dur * 14)):
        at = r.uniform(0, dur - 0.05)
        m = int(0.05 * SR)
        crack = _band(_noise(m, r), 900, 6500) * np.exp(-np.arange(m) / (m * 0.22))
        _place(base, crack, at, r.uniform(0.25, 1.0) * 0.8)
    return _loopify(_norm(base, 0.72), 0.25)


def _wind() -> np.ndarray:
    """风：低通噪声，包络用两个不同频率的正弦相乘 —— 产生"一阵一阵"的起伏。"""
    r = _rng(63)
    dur = 3.4
    n = int(dur * SR)
    x = _band(_noise(n, r), 70, 900)
    t = np.arange(n) / SR
    env = 0.55 + 0.45 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.31 * t - 1.0)) \
        * (0.6 + 0.4 * np.sin(2 * np.pi * 0.13 * t + 2.0))
    x = x * env
    # 偶尔一阵尖一点的风哨
    for at in (0.7, 2.1):
        m = int(0.5 * SR)
        whistle = _band(_noise(m, r), 700, 1800) * np.hanning(m)
        _place(x, whistle, at, 0.25)
    return _loopify(_norm(x, 0.6), 0.4)


def _water() -> np.ndarray:
    """水：带通噪声 + 慢涌。周期约 3 秒一次，像江面拍岸。"""
    r = _rng(77)
    dur = 3.6
    n = int(dur * SR)
    x = _band(_noise(n, r), 180, 1400)
    t = np.arange(n) / SR
    env = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.27 * t - 0.6))
    x *= env
    # 浪头碎沫
    for at in (0.6, 1.7, 2.9):
        m = int(0.6 * SR)
        foam = _band(_noise(m, r), 1200, 5200) * np.hanning(m)
        _place(x, foam, at, 0.2)
    return _loopify(_norm(x, 0.6), 0.4)


def _rain() -> np.ndarray:
    """雨：宽带噪声 + 稀疏的雨滴（高频短点）。"""
    r = _rng(89)
    dur = 3.0
    n = int(dur * SR)
    x = _band(_noise(n, r), 400, 7000) * 0.5
    for _ in range(90):
        at = r.uniform(0, dur - 0.02)
        m = int(0.012 * SR)
        drop = _band(_noise(m, r), 1800, 8000) * np.exp(-np.arange(m) / (m * 0.3))
        _place(x, drop, at, r.uniform(0.1, 0.35))
    return _loopify(_norm(x, 0.6), 0.3)


def _gong(f: float = 196.0, dur: float = 2.4) -> np.ndarray:
    """钟：低频基音 + 几个非整数泛音，衰减长。决断/预警用。"""
    r = _rng(101)
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for mult, amp, dec in ((1.0, 1.0, 2.2), (2.02, 0.5, 3.0), (2.98, 0.35, 4.0),
                           (4.1, 0.2, 5.5), (5.6, 0.12, 7.0)):
        x += amp * np.sin(2 * np.pi * f * mult * t + r.uniform(0, 6.28)) * np.exp(-t * dec)
    strike = _band(_noise(int(0.06 * SR), r), 200, 3000)
    x[:len(strike)] += strike * 0.4
    return _norm(x, 0.7)


def _drum(f: float = 62.0, dur: float = 0.9) -> np.ndarray:
    """战鼓：低频下滑的"咚"，带一点鼓皮的噪声。"""
    r = _rng(113)
    n = int(dur * SR)
    t = np.arange(n) / SR
    pitch = f * (1.0 + 0.35 * np.exp(-t * 18))     # 起音高一点，迅速落回去
    x = np.sin(2 * np.pi * pitch * t) * np.exp(-t * 6.5)
    x += _band(_noise(n, r), 60, 900) * np.exp(-t * 25) * 0.25
    return _norm(x, 0.85)


def _stamp() -> np.ndarray:
    """
    战印落纸：一块沉东西砸在木桌上，然后一切安静下来。

    为什么必须是"闷"而不是"响"：
      它是全场唯一一个由画面驱动的声音 —— 玩家看见朱红战印砸下来，
      听到的就不能是"敲钟"，得是"砸"。所以能量压在 40~70Hz，
      高频只留 25 毫秒一层"啪"来交代"接触"；再长一点就变成拍手了。

    为什么低频要往下滑（70 → 40Hz）而不是定在一个音高：
      定音高的低频听着像贝斯，滑下去才像"一块东西压到了桌上"。
      能量往低处走，就是重量在听觉上的翻译。

    笔记本喇叭基本放不出 40Hz，所以真正让人"听见砸"的是那层 300~3600Hz
    的接触噪声；低频只在好一点的音箱上加分量。这与"叮"取 1318Hz 是同一个
    道理的两面：先保证小喇叭能听清，再谈厚度。

    有一条可以量化的线：300Hz 以上的能量占总能量三成以上（实测约 34%）。
    第一版只占 10%，听起来像"远处有人关了车门"—— 因为 94% 的能量都堆在
    60Hz，而那正是笔记本喇叭最没力气的一段。厚度是给好音箱的，可听性必须先保证。
    """
    r = _rng(181)
    dur = 0.85
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)

    # ① 主体：70Hz 迅速滑到 40Hz，衰减偏快 —— 重物不是钟，不会余音两秒。
    #    只给 0.32：这一层是"分量"，不是"主体"。给多了整条音会全挤在 60Hz，
    #    笔记本喇叭放不出来，玩家听到的就是"没声"。
    f = 40 + 30 * np.exp(-t * 22)
    body = np.sin(2 * np.pi * f * t + 0.5 * np.sin(2 * np.pi * f * 2.1 * t))
    x += body * np.exp(-t * 12) * 0.32

    # ② 接触：32 毫秒的宽频"啪"。下沿压到 300Hz，避免和 ① 的低频糊在一起
    m = int(0.032 * SR)
    x[:m] += _band(_noise(m, r), 300, 3600) * np.exp(-np.arange(m) / (m * 0.20)) * 1.3

    # ③ 木头桌面的"梆"：一条 240Hz 的短音。低频听不见的时候，是它在撑"这是一张桌子"
    x += np.sin(2 * np.pi * 240 * t) * np.exp(-t * 38) * 0.30

    # ④ 印面吃进纸的"噗"：420~1500Hz，给"软"的那一下，不然只剩硬碰硬。
    #    这一层最"小喇叭友好"，所以给得比 ① 还重 —— 它是"听见盖章"而不是"听见咚"的关键
    m2 = int(0.075 * SR)
    x[:m2] += _band(_noise(m2, r), 420, 1500) * np.hanning(m2) * 0.95

    # ⑤ 桌面余震：极低频的一层薄雾。没有它，声音像悬在空中
    x += _band(_noise(n, r), 45, 260) * np.exp(-t * 9) * 0.06
    return _norm(x, 0.94)


def _open() -> np.ndarray:
    """
    开战：三通鼓，末通压一记钟。

    为什么用鼓而不用别的：这个音只在一件事上响 —— 你按下"开始这一战"。
    它要回答的不是"发生了什么"，而是"你要上战场了"。
    鼓正好是这个意思：不描述情景，只给一个开始。

    三层，缺一层就塌：
      · 刀刃出鞘（0~90ms，2.4k~7kHz）—— "清脆"是它给的。
        只有低频鼓时起手是闷的，像隔着一层布；这一线金属擦音把声音"点开"。
      · 三通鼓（52/56/60Hz，间隔 0.26 → 0.24 略收紧）—— "宏大"是它给的。
        三下之所以听成"一句话"而不是"三个声"，靠的就是最后一下提前 20ms。
      · 钟磬（196Hz + 五度 294Hz）—— "这是一场仗，不是一次点击"是它给的。
        鼓只有皮和腔，衰减短；钟的非整数泛音拖出两秒尾巴，才有庙堂感。
    """
    r = _rng(157)
    dur = 2.6
    buf = np.zeros(int(dur * SR))

    for at, f, g in ((0.00, 52, 0.85), (0.26, 56, 0.9), (0.50, 60, 1.0)):
        _place(buf, _drum(f, 0.85), at, g)

    _place(buf, _gong(196.0, 2.1), 0.50, 0.55)
    _place(buf, _gong(294.0, 1.6), 0.52, 0.26)

    n = int(0.09 * SR)
    t = np.arange(n) / SR
    shine = _band(_noise(n, r), 2400, 7000) * np.exp(-t * 55) * 0.35
    _place(buf, shine, 0.0, 0.8)

    return _norm(buf, 0.9)


def _victory() -> np.ndarray:
    """胜：三声鼓 + 一记钟，音高往上走。"""
    r = _rng(127)
    dur = 2.8
    buf = np.zeros(int(dur * SR))
    for i, f in enumerate((70, 78, 88)):
        _place(buf, _drum(f, 0.7), i * 0.22, 0.8)
    _place(buf, _gong(262.0, 2.0), 0.55, 0.6)
    return _norm(buf, 0.85)


def _defeat() -> np.ndarray:
    """败：一声闷鼓 + 下滑的铜管感，然后归于沉寂。"""
    r = _rng(131)
    dur = 2.4
    n = int(dur * SR)
    t = np.arange(n) / SR
    slide = np.sin(2 * np.pi * (150 * np.exp(-t * 0.9) + 55) * t) * np.exp(-t * 1.8)
    buf = slide * 0.5
    _place(buf, _drum(52, 1.0), 0.0, 0.7)
    buf += _band(_noise(n, r), 60, 500) * np.exp(-t * 1.2) * 0.12
    return _norm(buf, 0.8)


def _rout() -> np.ndarray:
    """溃散：杂乱的人声噪 + 渐远的脚步，整体往下掉。"""
    r = _rng(139)
    dur = 1.6
    n = int(dur * SR)
    t = np.arange(n) / SR
    crowd = _band(_noise(n, r), 200, 2600) * (0.4 + 0.6 * np.exp(-t * 2.0))
    buf = crowd * 0.5
    _place(buf, _drum(50, 0.8), 0.0, 0.5)
    return _norm(buf, 0.75)


def _click() -> np.ndarray:
    """
    按钮轻响：一段 45 毫秒的木头"嗒"。

    为什么这么短：这个音一局要响几百次（每个按钮都响）。
    70 毫秒听单次是有质感的，连着点四下就是"嗒、嗒、嗒、嗒"拖尾巴，
    到第三下就开始烦人。压到 45 毫秒以内、尾巴收得比人耳的分辨还快，
    听感就从"一声响"变成"指尖的触感"——这正是按钮反馈该有的分量。

    三段结构：极短的宽频"嗒"（接触瞬间）+ 一点 900Hz 的木质体 + 无低频。
    不加低频是有意的：低频在笔记本喇叭上听不见，却会糊住上一层音。
    """
    r = _rng(149)
    n = int(0.045 * SR)
    t = np.arange(n) / SR
    x = _band(_noise(n, r), 900, 4200) * np.exp(-t * 320)
    x += np.sin(2 * np.pi * 900 * t) * np.exp(-t * 380) * 0.34
    return _norm(x, 0.46)


# 波形有改动就加一，见 build() 的说明。
_VERSION = 7

_BANK = {
    "march": (_march, "行军马蹄"),
    "raid": (_raid, "轻骑劫粮"),
    "clash": (_clash, "兵刃相交"),
    "fire": (_fire, "火起"),
    "wind": (_wind, "风声"),
    "water": (_water, "水声"),
    "rain": (_rain, "雨声"),
    "gong": (_gong, "钟"),
    "drum": (_drum, "战鼓"),
    "victory": (_victory, "得胜"),
    "defeat": (_defeat, "败阵"),
    "rout": (_rout, "溃散"),
    "click": (_click, "轻响"),
    "open": (_open, "开战鼓"),
    "stamp": (_stamp, "战印落纸"),
}

# 环境音：这些会循环播放，同一时刻最多两层（比如"风 + 水"）
AMBIENT = ("wind", "water", "rain", "fire")


# ============================================================
# 生成 / 加载
# ============================================================
def _to_pcm(x: np.ndarray) -> bytes:
    """单声道 float -> 16bit 立体声 PCM。左右声道相同，不做什么空间感。"""
    x = np.clip(x, -1.0, 1.0)
    s = (x * 32767).astype("<i2")
    st = np.repeat(s[:, None], 2, axis=1).reshape(-1)
    return st.tobytes()


def _write(name: str, x: np.ndarray) -> Path:
    # `wave` 在这里才 import，不在模块顶上：网页版（pygbag）的标准库打包里
    # 没有 wave 模块，而网页版**永远不会**走到这个函数 —— 音频是打包时就转好的
    # ogg。放在顶上会让整个 game 在 import 阶段就 ModuleNotFoundError，
    # 表现是"加载到一半停住"，跟音频一点关系都看不出来。
    import wave

    BANK.mkdir(parents=True, exist_ok=True)
    p = BANK / f"{name}.wav"
    pcm = _to_pcm(x)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm)
    return p


def build(force: bool = False) -> int:
    """
    把所有音合成到 assets/sfx。返回生成了几个（0 = 全部已存在）。

    带一个版本戳：改过波形却没换文件名时，旧 wav 还在，
    按"文件已存在就跳过"的逻辑，你永远听的是第一版 ——
    而你只会以为"调参没效果"。所以调过音色就把 _VERSION 加一。
    """
    stamp = BANK / "_ver.txt"
    try:
        old = stamp.read_text(encoding="utf-8").strip()
    except Exception:
        old = ""
    if old != str(_VERSION):
        force = True

    made = 0
    for name, (fn, _label) in _BANK.items():
        # 「文件在不在」要看两种扩展名：网页版只有 .ogg，如果这里只认 .wav，
        # 打开页面就会当场把 16 个音效重新合成一遍（几秒白屏），
        # 合成完还写不进只读的打包目录。
        if _audio_file(BANK, name) and not force:
            continue
        _write(name, fn())
        made += 1
    if made or force:
        try:
            stamp.write_text(str(_VERSION), encoding="utf-8")
        except Exception:
            pass
    return made


def pre_init() -> None:
    """在 pygame.init() 之前调用，把混音器参数定死。"""
    try:
        import pygame
        pygame.mixer.pre_init(SR, -16, 2, 512)
    except Exception:
        pass


def init(mute: Optional[bool] = None) -> bool:
    """
    启动混音器并装载音效。失败返回 False，之后一切调用都是空操作。

    为什么要吞掉异常：这个游戏跑在别人的机器上，
    可能是远程桌面、可能是没声卡的虚拟机。为了"放不出马蹄声"白屏，
    是这一整块代码最不该犯的错。
    """
    global _ok, _enabled
    if mute is not None:
        _enabled = not mute
    if os.environ.get("SANGUO_MUTE") == "1":
        _enabled = False
        return False
    if not _enabled:
        return False
    if _ok:
        return True
    try:
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init(SR, -16, 2, 512)
        pygame.mixer.set_num_channels(16)
        # 前两个声道留给背景乐，别让哪一声马蹄把音乐挤掉
        pygame.mixer.set_reserved(2)
        build(False)
        _warm_bgm()
        # 逐个加载、逐个吞异常：一个 wav 坏了只该让那一个没声，
        # 不该把整套音效一起拖下水（整体 try 会把"一个坏文件"放大成"全静音"）。
        for name in _BANK:
            p = _audio_file(BANK, name)
            if p is None:
                continue
            try:
                _sounds[name] = pygame.mixer.Sound(str(p))
            except Exception:
                pass
        _ok = True
        return True
    except Exception:
        _ok = False
        return False


def enabled() -> bool:
    return bool(_ok and _enabled)


def enable() -> bool:
    """打开音效并确保混音器真的起来了。返回"现在能不能响"。"""
    global _enabled
    _enabled = True
    return init()


def toggle() -> bool:
    """
    开 / 关。关的时候把所有正在响的都掐掉，别留一个尾巴在响。
    返回切换之后的状态 —— 但"开"不等于"能响"：
    没声卡的机器上，这个函数会返回 False，调用方要据此提示玩家。
    """
    global _enabled
    if _enabled:
        _enabled = False
        stop_all()
        return False
    return enable()


def play(name: str, vol: float = 0.75) -> None:
    """
    播一次。名字不在音库里就当没这回事。

    环境声那几个名字（风 / 水 / 雨 / 火）在这里也走一遍等响配平：
    它们既能循环当底噪，也会被"天时变了"当成一次性提示播一声。
    两处若用两套音量，同一个风声在"一直响"时轻、"刚刮起来"时炸 ——
    而这种不一致，耳朵一听就知道不对，代码里却谁也看不出来。
    """
    if not enabled():
        return
    s = _sounds.get(name)
    if s is None:
        return
    if name in AMBIENT_TRIM:
        vol = vol * AMBIENT_TRIM[name]
    try:
        ch = s.play()
        if ch is not None:
            ch.set_volume(vol)
    except Exception:
        pass


# ============================================================
# 背景乐
# ============================================================
def _warm_bgm() -> None:
    """
    在后台把三段配乐合成出来。

    为什么不在 init 里直接合：第一次启动要 3~4 秒，那会让黑屏多挂四秒，
    而玩家根本不知道程序在干什么。丢到后台线程里，它和入场动画同时跑完；
    没合成完的时候 bgm() 就当"还没有"，下一帧再试 —— 迟几秒有音乐，比开局卡着好。
    """
    import sys
    import threading

    # 网页版（pygbag）不要在这里起线程：它把 threading 模拟成了 async 生成器，
    # 普通函数式的 target 会在 gthread.wrap 里炸
    # （TypeError: 'NoneType' object is not iterable）。而网页版的配乐 ogg
    # 是打包时就转好的，根本没有"要现场合成"这回事。
    if sys.platform == "emscripten":
        return

    def work():
        try:
            from ui import bgm as bgmmod
            bgmmod.build(False)
        except Exception:
            pass

    try:
        threading.Thread(target=work, daemon=True, name="bgm-build").start()
    except Exception:
        pass


def _music_load(name: str):
    s = _music.get(name)
    if s is not None:
        return s
    p = _audio_file(MUSIC, name)
    if p is None:
        return None                      # 还在后台合成
    try:
        import pygame
        s = pygame.mixer.Sound(str(p))
        _music[name] = s
        return s
    except Exception:
        return None


def bgm(name: Optional[str], vol: Optional[float] = None, fade: int = 1800) -> None:
    """
    换一段背景乐。name=None 就淡出。

    调用方每帧都可以喊一次（界面就是这么做的），名字没变就什么都不做 ——
    它只认"现在该放哪一段"，不认"换了几次"。
    """
    global _music_name, _music_slot, _music_vol
    if vol is not None:
        _music_vol = vol
    if name == _music_name:
        return
    if not enabled():
        return                           # 静音时不动状态，开声后下一帧会自己接上
    snd = _music_load(name) if name else None
    if name and snd is None:
        return                           # 文件还没生成好
    try:
        import pygame
        if _music_name is not None:
            pygame.mixer.Channel(_music_slot).fadeout(fade)
        _music_slot ^= 1
        ch = pygame.mixer.Channel(_music_slot)
        if name:
            # 先定音量再播：淡入是"从 0 升到**当前声道音量**"，
            # 播完再 set_volume 会被淡入过程一路盖掉，最后停在满音量上（实测 1.0）。
            ch.set_volume(_music_vol)
            ch.play(snd, loops=-1, fade_ms=fade)
        _music_name = name
    except Exception:
        pass


def bgm_name() -> Optional[str]:
    return _music_name


def mix_levels() -> Dict[str, object]:
    """
    当前这套混音的三个数：背景乐推子、环境声推子、四条环境声的等响配平。

    为什么要把它们交出去，而不是让自检去读模块私有变量：
      自检要验的不是"0.075 小于 0.62"（那是废话），而是
      "实测的 A 计权响度乘上这些推子之后，环境声仍在背景乐之下"。
      那就要同时拿到推子和配平表 —— 只在同一个地方取，才不会出现
      "常量改了、自检还在验旧值"。
    """
    return {"bgm": _music_vol, "env": _vol_env, "trim": dict(AMBIENT_TRIM)}


def _stop_env(name: str) -> None:
    ch = _env.pop(name, None)
    if ch is not None:
        try:
            ch.fadeout(400)
        except Exception:
            pass


def _env_channel():
    """
    给环境声找一条空闲声道，且**不碰 0 / 1**。

    0、1 是留给背景乐轮换的两条（见 bgm()）。pygame 的 set_reserved(2)
    本来说好了要把它们藏起来，实测 find_channel() 照样会把 0 号递出来 ——
    环境声一旦骑到音乐那条道上，下一次换曲就会把它掐掉，
    而 _env 里还记着"这层在响"，之后再也不重启：雨停了、雨声却没了。
    所以这里自己从 2 号往后找，宁可找不到也不越界。
    """
    try:
        import pygame
        for i in range(2, pygame.mixer.get_num_channels()):
            ch = pygame.mixer.Channel(i)
            if not ch.get_busy():
                return ch
    except Exception:
        pass
    return None


def ambient(names: List[str], vol: float = _vol_env) -> None:
    """
    设置当前环境音。传进来的就是全部 —— 不在列表里的会淡出。
    为什么用"全量设置"而不是"add/remove"：
      调用方只说"现在是什么天气、什么地形"，不该维护一份状态。
      状态放在这里，只有一处，不会出现"雨停了但雨声还在"。
    """
    if not enabled():
        return
    want = [n for n in names if n in AMBIENT and n in _sounds]
    for n in list(_env):
        if n not in want:
            _stop_env(n)
    for n in want:
        level = min(1.0, vol * AMBIENT_TRIM.get(n, 1.0))
        if n in _env:
            # 已经在响的也要重设音量：天气从"风"换到"雨"时名字变了会新开声道，
            # 但若是同一个名字被调过推子（比如以后加了"夜里更轻"），
            # 不更新就还是老音量 —— 而"声音不对但代码没错"最难查。
            try:
                _env[n].set_volume(level)
            except Exception:
                pass
            continue
        try:
            # 必须先拿到声道、先把音量定好，再 play(fade_ms)。
            # 用 Sound.play(fade_ms=...) 的话，淡入的终点是"声道当前音量"，
            # 而新声道默认是 1.0 —— 播完再 set_volume 会被淡入曲线一路盖回去，
            # 最后停在满音量上（实测读回来就是 1.000）。
            # 这正是"风声雨声盖住背景乐"的真凶：配平算得再准，
            # 只要这一步还在满音量上响，0.075 就只是个摆设。
            ch = _env_channel()
            if ch is None:              # 声道全忙：这一层不响，不去抢音乐那两条
                continue
            ch.set_volume(level)
            ch.play(_sounds[n], loops=-1, fade_ms=600)
            _env[n] = ch
        except Exception:
            pass


def stop_all() -> None:
    global _music_name
    for n in list(_env):
        _stop_env(n)
    _music_name = None          # 通道都被 stop 掉了，记的名字也要一起清，否则再开时不会重放
    try:
        import pygame
        pygame.mixer.stop()
    except Exception:
        pass


if __name__ == "__main__":
    import time

    t0 = time.time()
    made = build(force=True)
    print(f"合成 {made} 个音效 -> {BANK}（{time.time() - t0:.1f}s）")
    for name, (_fn, label) in _BANK.items():
        p = BANK / f"{name}.wav"
        print(f"  {label:<6} {p.name:<12} {p.stat().st_size / 1024:6.0f} KB")
    total = sum((BANK / f'{n}.wav').stat().st_size for n in _BANK)
    print(f"合计 {total / 1024 / 1024:.1f} MB")
