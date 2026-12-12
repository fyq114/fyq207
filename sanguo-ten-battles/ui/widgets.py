"""
界面小零件：面板、文字、换行、按钮。

为什么要单独一个文件：
  按钮这种东西一旦散落在各个绘制函数里，就会出现"这个按钮能点、那个看起来一样却点不了"
  的情况。统一在这里定义，样式和命中区就永远一致（命中区就是画出来的那个矩形）。
"""

from __future__ import annotations

from typing import Tuple

import pygame

from ui import theme


# ---------- 颜色 ----------
def hex_rgb(s: str, fallback: Tuple[int, int, int] = theme.INK) -> Tuple[int, int, int]:
    """把 "#4a7ba7" 转成 (74,123,167)。存档/剧本里写的是字符串，画图要元组。"""
    try:
        s = s.lstrip("#")
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except Exception:
        return fallback


def mix(c1, c2, t: float):
    """两色按比例混合，用来做悬停高亮（比手写第二套颜色省事，也不会配歪）。"""
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


# ---------- 文字 ----------
def text(surf, s: str, pos, size=17, color=theme.INK, bold=False, anchor="topleft"):
    img = theme.font(size, bold).render(str(s), True, color)
    r = img.get_rect(**{anchor: pos})
    surf.blit(img, r)
    return r


def wrap(s: str, size: int = 17, max_w: int = 400, bold: bool = False):
    """
    按像素宽度折行。为什么不用 textwrap：
      它是按"字符数"折的。中文一个字约等于两个英文宽，按字符数折，
      中英混排的行会长短不齐，甚至超出面板。
      这里逐字累加宽度，超了就换行，中英混排都准。

    标点不另起一行（行首禁则）：
      "……适足以为吾奉也" 刚好占满，"。" 就被挤到下一行，单独一个句号。
      排版上这是硬错，读起来像漏字。所以标点超宽也粘在当前行尾，
      宁可让那一行多出几个像素 —— 面板本来就有 padding。
    """
    f = theme.font(size, bold)
    out, cur = [], ""
    for ch in str(s):
        if ch == "\n":
            out.append(cur)
            cur = ""
            continue
        if cur and f.size(cur + ch)[0] > max_w:
            if ch in "，。、；：！？）」』”’":
                cur += ch
                continue
            out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur or not out:
        out.append(cur)
    return out


def para(surf, s: str, x: int, y: int, max_w: int, size=17,
         color=theme.INK, bold=False, gap=4) -> int:
    """画一段自动折行的文字，返回下一行的起始 y（方便接着往下排）。"""
    lh = theme.font(size, bold).get_linesize()
    for line in wrap(s, size, max_w, bold):
        text(surf, line, (x, y), size, color, bold)
        y += lh + gap
    return y


# ---------- 容器 ----------
def panel(surf, rect, fill=theme.PANEL, line=theme.PANEL_LINE, radius=8):
    pygame.draw.rect(surf, fill, rect, border_radius=radius)
    pygame.draw.rect(surf, line, rect, width=1, border_radius=radius)


def bar(surf, rect, ratio: float, color, bg=(45, 48, 55), radius=3):
    """进度条。ratio 会被夹在 0~1，免得数值异常时画出面板。"""
    r = max(0.0, min(1.0, float(ratio)))
    pygame.draw.rect(surf, bg, rect, border_radius=radius)
    if r > 0:
        w = int(rect.width * r)
        if w > 0:
            pygame.draw.rect(surf, color, pygame.Rect(rect.x, rect.y, w, rect.height),
                             border_radius=radius)


# ---------- 按钮 ----------
class Button:
    """
    一个按钮就是"矩形 + 文字 + 一个动作名"。

    variant 只说"它是什么性质的按钮"，颜色由 theme 决定：
      ghost   普通操作
      primary 主要操作（结束回合、出战）
      warn    会造成损失的操作（不决、退出）
      choice  剧情选项
    """

    def __init__(self, rect, label: str, action: str, payload=None,
                 enabled: bool = True, variant: str = "ghost",
                 sub: str = "", hotkey: str = "", size: int = 18):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.action = action
        self.payload = payload
        self.enabled = enabled
        self.variant = variant
        self.sub = sub          # 副标题（不可选的原因 / 史实标注）
        self.hotkey = hotkey
        self.size = size        # 字号：顶栏的小胶囊按钮装不下 18 号字，会顶出边框

    def hovered(self, pos) -> bool:
        return self.enabled and self.rect.collidepoint(pos)

    def draw(self, surf, pos=None):
        hov = pos is not None and self.hovered(pos)
        base = {
            "primary": (58, 50, 32),
            "warn": (56, 34, 32),
            "choice": (38, 41, 48),
            "ghost": (40, 43, 50),
        }.get(self.variant, (40, 43, 50))
        line = {
            "primary": theme.GOLD,
            "warn": theme.CINNABAR,
            "choice": theme.GOLD,
            "ghost": theme.PANEL_LINE,
        }.get(self.variant, theme.PANEL_LINE)

        if not self.enabled:
            fill, line_c, txt = (30, 32, 37), (55, 58, 64), theme.INK_DIM
        else:
            fill = mix(base, (255, 255, 255), 0.10 if hov else 0.0)
            line_c = line
            txt = theme.INK if self.variant != "primary" else theme.GOLD
            if self.variant == "warn":
                txt = (216, 150, 142)

        pygame.draw.rect(surf, fill, self.rect, border_radius=6)
        pygame.draw.rect(surf, line_c, self.rect, width=1, border_radius=6)

        if self.sub:
            text(surf, self.label, (self.rect.x + 14, self.rect.y + 10), 18, txt, True)
            text(surf, self.sub, (self.rect.x + 14, self.rect.y + 34), 14,
                 theme.INK_DIM if self.enabled else (96, 92, 88))
        else:
            text(surf, self.label, self.rect.center, self.size, txt,
                 self.variant == "primary", "center")

        if self.hotkey and self.enabled:
            text(surf, self.hotkey, (self.rect.right - 10, self.rect.y + 6),
                 13, theme.INK_DIM, False, "topright")
