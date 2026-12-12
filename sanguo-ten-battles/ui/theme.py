"""
全局配色与字体。整个项目里所有颜色、字体都从这里取。
想换风格（水墨 -> 竹简 -> 战报红），只改这个文件，其他文件不用动。
"""

import os
import sys
from pathlib import Path

import pygame

# ---------- 配色 ----------
BG = (18, 20, 24)          # 墨黑底
PANEL = (32, 35, 41)       # 面板
PANEL_LINE = (58, 62, 70)  # 面板描边
INK = (232, 226, 214)      # 正文（宣纸白）
INK_DIM = (138, 134, 125)  # 次要文字
GOLD = (200, 168, 96)      # 标题/强调
CINNABAR = (176, 58, 46)   # 朱红：进攻、溃败
JADE = (98, 156, 122)      # 青碧：防守、屯田、得胜

# ---------- 字体 ----------
# Windows 自带的中文字体，按优先级找第一个存在的
_FONT_CANDIDATES = (
    "microsoftyahei",   # 微软雅黑，最通用
    "msyh",
    "simhei",           # 黑体
    "simsun",           # 宋体
    "notosanscjksc",    # 部分机器装的思源
    "arialunicodems",
)

_cache = {}


# ---------- 内置字体（网页版必需） ----------
# 浏览器里没有"系统字体"这回事：pygame.font.match_font 一个都匹配不到，
# SysFont(None) 拿到的是 ASCII 点阵字模 —— 整屏中文会变成一片方块，
# 而且它不报错，只是"字变成了豆腐"。所以把项目真正用到的汉字裁成
# 一个子集随包发出去（裁法见 tools/make_web.py）。
#
# 桌面版仍然用系统字体：那份字是玩家看惯的样子，为一个分享链接换掉它
# 不划算。但两边得能跑同一套自检（字宽差几像素就会顶破布局），
# 所以留 SANGUO_FONT 这个环境变量当开关 —— check_art 用它按网页的字体量一遍。
_FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _bundled(bold: bool):
    p = _FONT_DIR / ("zh_bold.ttf" if bold else "zh.ttf")
    return p if p.exists() else None


def _need_bundled() -> bool:
    return sys.platform == "emscripten" or bool(os.environ.get("SANGUO_FONT"))


def font(size, bold=False):
    """按字号取字体，带缓存（每次 new 一个 Font 很慢）。"""
    key = (size, bold)
    if key in _cache:
        return _cache[key]

    if not pygame.font.get_init():
        pygame.font.init()

    if _need_bundled():
        p = _bundled(bold) or _bundled(False)
        if p is not None:
            f = pygame.font.Font(str(p), size)
            if bold and p.name != "zh_bold.ttf":
                # 只有一档字重时用合成加粗顶一下；合成加粗的宽度和真粗体
                # 不完全一样，所以能裁出 zh_bold.ttf 就优先用它。
                f.set_bold(True)
            _cache[key] = f
            return f

    for name in _FONT_CANDIDATES:
        path = pygame.font.match_font(name, bold=bold)
        if path:
            f = pygame.font.Font(path, size)
            _cache[key] = f
            return f

    # 兜底：没有任何中文字体。中文会显示方块，但至少不崩
    f = pygame.font.SysFont(None, size, bold=bold)
    _cache[key] = f
    return f
