"""
战场动画层：让"形势图"不再是一张贴在窗口里的静态图。

────────────────────────────────────────────
为什么动画要单独一层，而不是塞进 scene.py
────────────────────────────────────────────
scene.py 已经八百多行，管的是"这一屏长什么样"。动画管的是
"刚才那一下到底发生了什么"——两件事生命周期完全不同：
  画面     每帧从 snap 重算，无状态
  动画     一次点击生成、几秒后自己消失，有状态
混在一起最典型的下场是：动画的状态被写进了 snap，于是读档之后
上一局的火还在烧。所以这里只有一份 items 列表，谁也别往里塞持久数据。

────────────────────────────────────────────
动画从哪来（三条来源，优先级从高到低）
────────────────────────────────────────────
  1. 玩家自己的动作   app.do() 里直接调 FX.xxx()，最准（知道起点终点）
  2. 引擎广播         core/fxbus 的 battle/raid/weather，玩家和 AI 共用
  3. 天气常驻         不是"事件"，每帧按当前天气画，停了就停

为什么 2 和 1 会重复：玩家攻城走的是 core 的 battle，引擎也会广播一次。
所以 app 里对玩家自己的动作只做"加强"（音效、震屏），不重复加事件动画 ——
否则一次攻城会画出两道箭头。

────────────────────────────────────────────
性能
────────────────────────────────────────────
所有效果都是 pygame.draw 直接画：没有 Surface 复制、没有 alpha 混合层。
每帧最多几十条线段/圆，60fps 毫无压力。这也是为什么不用"发光""模糊"这类
需要离屏渲染的效果 —— 在这个体量上不值得。
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple

import pygame

from ui import theme

Color = Tuple[int, int, int]


def _mix(a: Color, b: Color, t: float) -> Color:
    t = max(0.0, min(1.0, t))
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def _ease_out(t: float) -> float:
    return 1 - (1 - t) ** 2


def _ease_in_out(t: float) -> float:
    return t * t * (3 - 2 * t)


class Fx:
    def __init__(self):
        self.items: List[dict] = []
        # 预生成的粒子参数：用确定性随机，避免每帧重新掷导致粒子"抽搐"
        self._spark = [(random.Random(i * 7919).uniform(0, math.tau),
                        random.Random(i * 104729).uniform(0.5, 1.0),
                        random.Random(i * 15485863).uniform(0.6, 1.0))
                       for i in range(24)]

    # ---------------- 生命周期 ----------------
    def clear(self) -> None:
        self.items.clear()

    def add(self, kind: str, dur: float = 1.0, **kw) -> dict:
        it = {"kind": kind, "t0": pygame.time.get_ticks(), "dur": max(0.05, dur)}
        it.update(kw)
        self.items.append(it)
        if len(self.items) > 40:          # 连点也不会堆成一座山
            self.items = self.items[-40:]
        return it

    def update(self, now: int) -> None:
        self.items = [i for i in self.items if (now - i["t0"]) / 1000.0 < i["dur"]]

    def busy(self) -> bool:
        return bool(self.items)

    # ---------------- 对外的"戏" ----------------
    def march(self, a: str, b: str, color: Color, dur: float = 1.1,
              label: str = "") -> None:
        """行军：从 a 城到 b 城的一道流光，末段带一个代表部队的小方块。"""
        self.add("dash", dur, a=a, b=b, color=color, label=label)

    def rally(self, city: str, color: Color) -> None:
        """集结：点「发兵」时城上一圈金环，表示"这支部队动起来了"。"""
        self.add("rally", 0.9, at=city, color=color)

    def clash(self, city: str, color: Color, win: bool = True) -> None:
        """交战：目标城上的冲击环 + 火星。赢的红里透金，输的偏灰。"""
        self.add("impact", 1.0, at=city, color=color, win=win)

    def take(self, city: str, color: Color) -> None:
        """城破：菱形放大一闪，配上扩散的方框。"""
        self.add("take", 1.2, at=city, color=color)

    def raid(self, a: str, b: str, color: Color) -> None:
        """劫粮：轻骑沿路奔袭，到了就起火。"""
        self.add("dash", 1.3, a=a, b=b, color=color, label="轻骑", raid=True)
        self.add("fire", 2.2, at=b, delay=1.1, small=True)

    def fire(self, city: str, dur: float = 2.4, small: bool = False) -> None:
        self.add("fire", dur, at=city, small=small)

    def wave(self, city: str, dur: float = 1.6) -> None:
        """水波：赤壁的水城被冲击时，涟漪一圈圈荡开。"""
        self.add("wave", dur, at=city)

    def rout(self, city: str) -> None:
        """溃散：几点残兵四散。"""
        self.add("rout", 1.3, at=city)

    def banner(self, city: str, color: Color) -> None:
        """易主：城池上方升起新旗。"""
        self.add("banner", 1.4, at=city, color=color)

    # ---------------- 绘制 ----------------
    def draw(self, surf, mp: Dict, now: int) -> None:
        pos = mp.get("pos") or {}
        for it in self.items:
            t = (now - it["t0"]) / 1000.0
            # delay：让"先赶到、再起火"这种两步效果排上队
            t -= it.get("delay", 0.0)
            if t < 0:
                continue
            k = min(1.0, t / it["dur"])
            fn = getattr(self, "_draw_" + it["kind"], None)
            if fn is not None:
                fn(surf, pos, it, k, t)

    # ---- 行军流光 ----
    def _draw_dash(self, surf, pos, it, k, t) -> None:
        p0 = pos.get(it.get("a"))
        p1 = pos.get(it.get("b"))
        if not p0 or not p1:
            return
        col = it.get("color") or theme.GOLD
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist

        # 起止各退一个城池半径：从菱形边出发、到菱形边为止。
        # 从圆心画到圆心，线头会从城名和粮数上划过去，看着像划掉了一行字。
        pad = 20
        p0 = (p0[0] + ux * pad, p0[1] + uy * pad)
        p1 = (p1[0] - ux * pad, p1[1] - uy * pad)
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist

        # 走一条微弯的弧，不走直线。
        # 理由很实际：官渡→乌巢的直线正好穿过城与城之间的部队标签，
        # 一条红线压在"于禁前部 4,635"上，像给人划了道删除线。
        # 弯出去 44 像素就绕开了，而且看起来像"绕道行军"，更像那么回事。
        side = -1.0 if it.get("a", "") < it.get("b", "") else 1.0
        mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
        cx, cy = mx - uy * 44 * side, my + ux * 44 * side

        def curve(t: float):
            u = 1 - t
            return (u * u * p0[0] + 2 * u * t * cx + t * t * p1[0],
                    u * u * p0[1] + 2 * u * t * cy + t * t * p1[1])

        # 底纹：一条很淡的路，先让玩家看见"往哪去"
        pts = [curve(i / 22) for i in range(23)]
        pygame.draw.lines(surf, _mix(col, theme.BG, 0.45), False, pts, 2)

        # 流光：三段短划沿弧线移动，头亮尾暗
        head = _ease_in_out(min(1.0, k / 0.85))
        for i in range(3):
            off = (k * 2.0 - i * 0.09) % 1.0
            if off > head:
                continue
            x, y = curve(off)
            px, py = curve(max(0.0, off - 0.02))
            vx, vy = x - px, y - py
            vl = math.hypot(vx, vy) or 1.0
            vx, vy = vx / vl, vy / vl
            ln = 20 - i * 5
            c = _mix(col, theme.BG, 0.05 + i * 0.18)
            pygame.draw.line(surf, c, (x - vx * ln, y - vy * ln), (x, y),
                             4 if i == 0 else 2)
            if i == 0:
                # 头部一点亮芯：暗底图上纯红太重，加一线近白才"发光"
                pygame.draw.line(surf, _mix((255, 236, 200), col, 0.35),
                                 (x - vx * 8, y - vy * 8), (x, y), 2)

        # 箭头：只在头部画一个小三角，不写部队名。
        # 原先在这里挂了一个 30×16 的方块 + 名字，结果它压住了沿途的部队标签，
        # 成了"用一块新的字去盖旧的字"。行军方向靠箭头就能说清，
        # 这支部队是谁，玩家从右侧列表和出发城本来就知道。
        hx, hy = curve(head)
        ax, ay = curve(max(0.0, head - 0.03))
        vx, vy = hx - ax, hy - ay
        vl = math.hypot(vx, vy) or 1.0
        vx, vy = vx / vl, vy / vl
        tip = (hx + vx * 7, hy + vy * 7)
        left = (hx - uy * 6 - vx * 2, hy + ux * 6 - vy * 2)
        right = (hx + uy * 6 - vx * 2, hy - ux * 6 - vy * 2)
        pygame.draw.polygon(surf, col, [tip, left, right])

    # ---- 集结 ----
    def _draw_rally(self, surf, pos, it, k, t) -> None:
        p = pos.get(it.get("at"))
        if not p:
            return
        col = it.get("color") or theme.GOLD
        rad = int(20 + 26 * _ease_out(k))
        pygame.draw.circle(surf, _mix(col, theme.BG, 0.3 + 0.6 * k),
                           (int(p[0]), int(p[1])), rad, 2)
        # 几个上升的小点：尘土，或者"人站起来了"
        for i in range(5):
            ang = -math.pi / 2 + (i - 2) * 0.5
            d = 16 + 10 * k
            x = p[0] + math.cos(ang) * d
            y = p[1] + math.sin(ang) * d - 10 * k
            pygame.draw.circle(surf, _mix(col, theme.BG, 0.5 + 0.4 * k),
                               (int(x), int(y)), max(1, int(2.2 * (1 - k))))

    # ---- 交战冲击 ----
    def _draw_impact(self, surf, pos, it, k, t) -> None:
        p = pos.get(it.get("at"))
        if not p:
            return
        col = it.get("color") or theme.CINNABAR
        if not it.get("win", True):
            col = _mix(col, (120, 116, 108), 0.45)

        # 冲击环：一大一小，外圈慢、内圈快，看着像"砸下去"
        for mul, w in ((1.0, 2), (0.62, 3)):
            rad = int((10 + 44 * _ease_out(k)) * mul)
            c = _mix(col, theme.BG, 0.15 + 0.75 * k)
            if rad > 2:
                pygame.draw.circle(surf, c, (int(p[0]), int(p[1])), rad, w)

        # 火星：短线段向外飞，前 60% 时间内可见
        if k < 0.6:
            fade = 1 - k / 0.6
            for i, (ang, spd, ln) in enumerate(self._spark[:14]):
                a = ang + it["t0"] * 0.0001
                d = (6 + 34 * _ease_out(k) * spd)
                x0 = p[0] + math.cos(a) * d
                y0 = p[1] + math.sin(a) * d
                x1 = x0 + math.cos(a) * 5 * ln * fade
                y1 = y0 + math.sin(a) * 5 * ln * fade
                c = _mix((240, 196, 120), theme.BG, 0.25 + 0.7 * (1 - fade))
                pygame.draw.line(surf, c, (x0, y0), (x1, y1), 1)

    # ---- 城破 ----
    def _draw_take(self, surf, pos, it, k, t) -> None:
        p = pos.get(it.get("at"))
        if not p:
            return
        col = it.get("color") or theme.GOLD
        # 菱形放大：跟城池是同一个形状，玩家一眼看出"变的是这座城"
        d = 17 + 26 * _ease_out(min(1.0, k * 1.6))
        c = _mix(col, theme.BG, 0.9 * k)
        pts = [(p[0], p[1] - d), (p[0] + d, p[1]), (p[0], p[1] + d), (p[0] - d, p[1])]
        pygame.draw.polygon(surf, c, pts, 2)
        if k < 0.5:
            d2 = 17 + 60 * _ease_out(k * 2)
            pts2 = [(p[0], p[1] - d2), (p[0] + d2, p[1]), (p[0], p[1] + d2), (p[0] - d2, p[1])]
            pygame.draw.polygon(surf, _mix(col, theme.BG, 0.55), pts2, 1)

    # ---- 火 ----
    def _draw_fire(self, surf, pos, it, k, t) -> None:
        p = pos.get(it.get("at"))
        if not p:
            return
        small = it.get("small")
        n = 10 if small else 18
        # 火光底：一团会呼吸的暖色，让城"亮"起来
        # 火头整体抬到城的上方：城名画在菱形下方 20 像素处，
        # 火苗若从城心往上烧，正好把那三个字吞掉 —— 玩家会不知道是哪座城在烧。
        base_y = p[1] - 12
        r = (18 if small else 24) + 4 * math.sin(t * 9)
        glow = pygame.Surface((int(r * 2), int(r * 2)), pygame.SRCALPHA)
        pygame.draw.circle(glow, (230, 120, 50, int(46 * (1 - k))), (int(r), int(r)), int(r))
        surf.blit(glow, (p[0] - r, base_y - r))

        for i in range(n):
            ph = i * 1.7
            rise = ((t * 1.4 + i * 0.11) % 1.0)
            x = p[0] + math.sin(ph + t * 3.1) * (13 if small else 18) * (0.3 + rise)
            y = base_y - rise * (30 if small else 44)
            sz = max(1, int((1 - rise) * (5 if small else 7)))
            c = _mix((250, 210, 110), (186, 52, 30), rise)
            c = _mix(c, theme.BG, 0.35 * k)
            if sz > 1:
                pygame.draw.circle(surf, c, (int(x), int(y)), sz)

    # ---- 水波 ----
    def _draw_wave(self, surf, pos, it, k, t) -> None:
        p = pos.get(it.get("at"))
        if not p:
            return
        for i in range(3):
            kk = (k + i * 0.22) % 1.0
            rad = int(8 + 46 * _ease_out(kk))
            c = _mix((110, 156, 178), theme.BG, 0.15 + 0.8 * kk)
            pygame.draw.circle(surf, c, (int(p[0]), int(p[1])), rad, 1)

    # ---- 溃散 ----
    def _draw_rout(self, surf, pos, it, k, t) -> None:
        p = pos.get(it.get("at"))
        if not p:
            return
        for i in range(9):
            ang = i * 0.698 + it["t0"] * 0.0002
            d = 8 + 40 * _ease_out(k) * (0.6 + 0.4 * ((i % 3) / 2))
            x = p[0] + math.cos(ang) * d
            y = p[1] + math.sin(ang) * d
            c = _mix((176, 120, 110), theme.BG, 0.25 + 0.7 * k)
            pygame.draw.circle(surf, c, (int(x), int(y)), max(1, int(3 * (1 - k))))

    # ---- 新旗 ----
    def _draw_banner(self, surf, pos, it, k, t) -> None:
        p = pos.get(it.get("at"))
        if not p:
            return
        col = it.get("color") or theme.GOLD
        h = 26 * _ease_out(min(1.0, k * 1.4))
        x, y = p[0] + 12, p[1] - 18
        pygame.draw.line(surf, _mix(col, theme.BG, 0.4), (x, y), (x, y - h), 2)
        if h > 6:
            w = 12 + 8 * math.sin(t * 5)
            pts = [(x, y - h), (x + w, y - h + 4), (x, y - h + 10)]
            pygame.draw.polygon(surf, _mix(col, theme.BG, 0.2 * k), pts)


# ============================================================
# 常驻天气：不是"事件"，是按当前天气一直画
# ============================================================
class Weather:
    """
    风 / 雨 / 雾 / 雪 的持续表现。

    为什么用"公式算位置"而不是维护粒子数组：
      粒子数组要 update、要回收、要处理窗口尺寸变化，一堆状态。
      这里每个雨滴的位置只由 (序号, 时间) 决定，不存任何东西，
      停就停、换就换，也不会有"上一局的雨还在下"。
    """

    def __init__(self):
        self._seed = [(random.Random(i * 9301 + 49297).uniform(0, 1),
                       random.Random(i * 233 + 1721).uniform(0, 1),
                       random.Random(i * 877).uniform(0.7, 1.3))
                      for i in range(90)]

    def draw(self, surf, mp: Dict, weather: str, now: int) -> None:
        if weather not in ("雨", "雾", "大风", "北风", "东南风"):
            return
        r = mp.get("inner")
        if r is None:
            return
        t = now / 1000.0
        clip = surf.get_clip()
        surf.set_clip(r)

        if weather in ("大风", "北风", "东南风"):
            # 风纹：一组长短不一的横线，整体往右飘（东南风就是往西北推，这里只表意）
            for i, (rx, ry, sp) in enumerate(self._seed[:26]):
                x = r.x + ((rx * r.width + t * 130 * sp) % (r.width + 120)) - 60
                y = r.y + ry * r.height
                ln = 26 + 46 * sp
                c = (58, 64, 74) if i % 3 else (72, 78, 88)
                pygame.draw.line(surf, c, (x, y), (x + ln, y - 3 * sp), 1)

        elif weather == "雨":
            for i, (rx, ry, sp) in enumerate(self._seed):
                x = r.x + rx * r.width + 26 * math.sin(t * 1.4 + i)
                y = r.y + ((ry * r.height + t * 520 * sp) % r.height)
                pygame.draw.line(surf, (64, 74, 86), (x, y), (x - 5, y + 14), 1)

        elif weather == "雾":
            # 雾不做粒子，做几条横向的淡带，缓慢横移
            veil = pygame.Surface((r.width, r.height), pygame.SRCALPHA)
            for i in range(4):
                y = int((i * r.height / 4 + t * 6) % r.height)
                pygame.draw.rect(veil, (150, 152, 158, 16),
                                 pygame.Rect(0, y, r.width, 46))
            surf.blit(veil, (r.x, r.y))

        surf.set_clip(clip)


FX = Fx()
WEATHER = Weather()
