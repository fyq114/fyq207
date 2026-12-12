"""
合成底座：音效（ui/audio.py）与配乐（ui/bgm.py）共用的一层。

为什么要把这几个函数单独拎出来：
  它们全是"跟内容无关"的零件 —— 带通、包络、归一化、放样。
  原本躺在 audio.py 里，配乐要复用就得 `from ui.audio import _band` 这种
  跨模块拿私有名的写法；一旦哪天想改 audio 的内部结构，配乐就跟着塌。
  分成一层之后，"声音怎么写"（背景乐）和"声音怎么放"（混音器通道）才分得开。

这里只放纯函数：输入数组，输出数组，不碰 pygame，不读写文件。
所有随机都走 _rng(种子)，所以同一个种子永远得到同一段波形 ——
配乐是缓存在磁盘上的，如果每次生成都不一样，就没法说"这一版"到底改了什么。
"""

from __future__ import annotations

# 网页版（pygbag）不带 numpy 的 wheel，见 ui/audio.py 里的同一段说明。
# 这里的函数签名在 `from __future__ import annotations` 下都是字符串，不求值，
# 所以 np 为 None 也不影响 import。
try:
    import numpy as np
except ImportError:
    np = None

SR = 44100                            # 全局采样率：合成、写出、混音器三处必须一致


def _rng(seed: int):
    return np.random.default_rng(seed)


def _noise(n: int, r) -> np.ndarray:
    return r.standard_normal(n)


def _band(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """
    频域带通。用 4 阶平滑滚降，不用硬截断 ——
    硬截断会在时域留下 ringing（听起来像金属"叮"的尾巴），
    我们只要"闷"或"亮"，不要那种电子味。
    """
    n = len(x)
    # 补到 2 的幂再变换。这一行不是微优化，是量级差别：
    # 21 秒的配乐约 100 万采样点，长度带个奇怪的质因子时 numpy 会走慢路径，
    # 一次带通要 0.7 秒；补到 2^21 之后是 0.1 秒以内。
    # 补零不改变频响，只是把循环卷积变成了线性卷积 —— 对滤波器来说更"正确"。
    m = 1 << (n - 1).bit_length()
    X = np.fft.rfft(x, m)
    f = np.fft.rfftfreq(m, 1 / SR)
    mask = np.ones_like(f)
    if lo > 0:
        mask = mask / (1 + (lo / np.maximum(f, 1e-6)) ** 4)
    if hi > 0:
        mask = mask / (1 + (f / hi) ** 4)
    return np.fft.irfft(X * mask, m)[:n]


def _env_ad(n: int, attack: float, decay: float) -> np.ndarray:
    """起音 + 指数衰减。attack 单位秒，decay 是衰减速度（越大越快没）。"""
    t = np.arange(n) / SR
    e = np.exp(-t * decay)
    a = max(1, int(attack * SR))
    if a < n:
        e[:a] *= np.linspace(0, 1, a)
    return e


def _loopify(x: np.ndarray, fade: float = 0.2) -> np.ndarray:
    """
    把尾巴淡回到开头，做成可无缝循环的片段。
    环境音要一直响，接缝处"咔"一声比音色难听更毁气氛。

    配乐也走这一条：一段曲子首尾接起来放，接缝必须听不出来。
    代价是末端的余响被叠进了开头 —— 但那本来就是上一轮留下的混响，
    叠上去反而更像"同一间屋子里还在响"。
    """
    n = int(fade * SR)
    if n * 2 >= len(x):
        return x
    head = x[:n].copy()
    tail = x[-n:].copy()
    ramp = np.linspace(0, 1, n)
    x = x[:-n].copy()
    x[:n] = head * ramp + tail * (1 - ramp)
    return x


def _mix(*parts) -> np.ndarray:
    n = max(len(p) for p in parts)
    out = np.zeros(n)
    for p in parts:
        out[:len(p)] += p
    return out


def _place(buf: np.ndarray, x: np.ndarray, at: float, gain: float = 1.0) -> None:
    """把 x 叠到 buf 的 at 秒处。超出末尾的部分截掉，不报错 —— 循环点附近常这样。"""
    i = int(at * SR)
    if i >= len(buf) or i < 0:
        return
    j = min(len(buf), i + len(x))
    buf[i:j] += x[:j - i] * gain


def _norm(x: np.ndarray, peak: float = 0.86) -> np.ndarray:
    m = float(np.max(np.abs(x))) or 1.0
    return x * (peak / m)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt((x ** 2).mean())) if len(x) else 0.0


def _space(x: np.ndarray, wet: float = 0.3, t60: float = 1.6,
           predelay: float = 0.02, seed: int = 7) -> np.ndarray:
    """
    一个便宜的"空间"：拿一段衰减噪声当脉冲响应，和声音做卷积。

    为什么不用正经混响：
      这一段要的只是"远"，不是"好听"。噪声卷积没有明确的前次反射，
      不会出现小房间那种"啪嗒"的染色，正好适合"远处的山坳里在敲鼓"。
      而且它是线性卷积，循环接缝处不会多出一条尾巴。

    t60 是"响到听不见"的时间（秒）。湿声按 ir 的能量归一化，
    所以 wet=0.3 大致就是"三成是空间"。
    """
    if wet <= 0:
        return x
    r = _rng(seed)
    n = max(1, int(t60 * SR))
    t = np.arange(n) / SR
    ir = _noise(n, r) * np.exp(-t * (6.9 / t60))
    ir[:int(predelay * SR)] = 0.0
    ir /= np.sqrt((ir ** 2).sum()) or 1.0

    L = len(x) + len(ir) - 1
    L2 = 1 << (L - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, L2) * np.fft.rfft(ir, L2), L2)[:len(x)]
    return x * (1 - wet) + y * (wet * 2.0)
