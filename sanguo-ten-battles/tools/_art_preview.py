"""
（内部工具）把 art.py 的图元单独画出来，放大几倍看细节。

为什么不直接看整张地图截图：城池只有 40 像素宽，城齿 4 像素，
在 1280×800 的截图里是一小团，看不清"这到底是城还是方块"。
这里按 1× / 3× 各出一版，3× 那版才是用来看形状的。

用法：
  python -m tools._art_preview          出三张图到 assets/_art_*.png
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from ui import art, theme
from ui.widgets import hex_rgb, mix, text

COL = {"曹": hex_rgb("#b0554a"), "孙": hex_rgb("#4a8f7a"), "刘": hex_rgb("#7a8ab0")}
TERRAINS = ("关", "水", "原", "")


def _city_sheet(zoom: int, path: str, now: int):
    """城池样张：三档城防 × 四种地形。"""
    cw, ch = 96, 96
    w = cw * (len(TERRAINS) * 2) + 40
    h = ch * 3 + 60
    surf = pygame.Surface((w, h))
    surf.fill((25, 26, 30))
    text(surf, "城池：三档城防（上→下 高/中/低） × 四类地貌（关/水/原/无）", (14, 10), 14,
         theme.GOLD, True)
    for row, tier in enumerate((2, 1, 0)):
        for i, tname in enumerate(TERRAINS):
            for k, who in enumerate(("曹", "孙")):
                cx = 40 + (i * 2 + k) * cw + cw // 2
                cy = 44 + row * ch + ch // 2
                art.city(surf, cx, cy, tier, COL[who], tname,
                         in_reach=(tier == 2 and tname == "关" and who == "孙"), now=now)
                text(surf, f"{tname or '无'}·{who}", (cx, cy + 24), 10, theme.INK_DIM, False, "midtop")
    if zoom != 1:
        surf = pygame.transform.scale(surf, (w * zoom, h * zoom))
    pygame.image.save(surf, path)


def _tag_sheet(zoom: int, path: str, now: int):
    """部队牌样张：五种状态。"""
    states = ("发兵", "防守", "屯田", "待命", "溃散")
    w, h = art.TAG_W * len(states) + 24, art.TAG_H * 3 + 40
    surf = pygame.Surface((w, h))
    surf.fill((25, 26, 30))
    for r_i, who in enumerate(("曹", "孙", "刘")):
        for i, st in enumerate(states):
            r = pygame.Rect(12 + i * art.TAG_W, 20 + r_i * art.TAG_H, art.TAG_W, art.TAG_H)
            pygame.draw.rect(surf, (30, 33, 39), r, border_radius=4)
            pygame.draw.rect(surf, mix((62, 66, 74), COL[who], 0.6), r, 1, border_radius=4)
            art.camp(surf, r, COL[who], st, now)
            text(surf, "张郃", (r.x + art.TEXT_X, r.y + 3), 12, theme.INK)
            text(surf, f"2.5万 · {st}", (r.x + art.TEXT_X, r.y + 18), 11, (200, 170, 120))
    if zoom != 1:
        surf = pygame.transform.scale(surf, (w * zoom, h * zoom))
    pygame.image.save(surf, path)


def main():
    pygame.init()
    pygame.display.set_mode((200, 200))
    now = 1234

    _city_sheet(1, "assets/_art_city_1x.png", now)
    _city_sheet(3, "assets/_art_city_3x.png", now)
    _tag_sheet(1, "assets/_art_tag_1x.png", now)
    _tag_sheet(3, "assets/_art_tag_3x.png", now)
    print("saved assets/_art_city_1x.png / _city_3x / _tag_1x / _tag_3x")


if __name__ == "__main__":
    main()


def ground_sheet(path: str):
    """底图样张：三种地貌各一张，缩到一半拼起来看整体。"""
    from core import scenario
    from ui import scene
    arts = []
    for f in ("chibi.json", "jieting.json", "guandu.json"):
        cp = scenario.load(f)
        cities = [{"id": c.id, "x": c.x, "y": c.y, "terrain": c.terrain,
                   "water": c.water} for c in cp.cities.values()]
        inner = scene._map_scale(cities)["inner"]
        pos = scene._map_scale(cities)["pos"]
        art.clear_cache()
        g = art.ground(inner, cp.name, cp.terrain, cities, pos)
        arts.append((cp.name, g))
    w = arts[0][1].get_width() // 2
    h = arts[0][1].get_height() // 2
    out = pygame.Surface((w, h * len(arts) + 8 * (len(arts) - 1)))
    out.fill((12, 13, 16))
    for i, (name, g) in enumerate(arts):
        out.blit(pygame.transform.smoothscale(g, (w, h)), (0, i * (h + 8)))
        text(out, name, (6, i * (h + 8) + 4), 13, (240, 220, 170), True)
    pygame.image.save(out, path)
