"""
战场形貌：地形底图、城池、营垒。

────────────────────────────────────────────
为什么单独一层
────────────────────────────────────────────
以前形势图上所有东西都是同一个形状：城池是菱形、部队是圆角方块、
背景是一层方格。于是赤壁和街亭是同一张图 —— 除了城名，没有任何东西
告诉你这是"江湖"还是"陇右"。玩家读不出地势，也就读不出这一仗在赌什么。

这一层只负责"看得出这是什么地方"，不碰规则：
  画错了不会算错胜负，但会让人看错局势（把山口的关看成平原的城，
  就会觉得"我这五万人凭什么打不进去"）。所以：
    城池  跟着 terrain（关 / 水 / 原）与 wall（城防厚薄）变
    营垒  跟着势力色与状态（发兵 / 防守 / 屯田 / 待命 / 溃散）变
    底图  跟着战役的战场名（江湖 / 陇右 / 渭南 / 平原）变

────────────────────────────────────────────
为什么底图要缓存
────────────────────────────────────────────
底图是几百条线画出来的渐变与山脊，每帧重画要几毫秒；而它一局之内
只跟"哪一场战役、面板多大"有关，跟回合、兵力、归属全都无关。
所以画一次存一张 Surface，重开同一场才重建。城池和营垒反过来：
它们每帧都要动（旗在摆、金框在闪），而且只有十几个，直接画。

确定性：底图里的山、田、树用固定种子的随机，同一场每次进来长得一样。
不用固定种子的结果很微妙 —— 读一次档，山就换了个形状，玩家会以为
"读档读坏了"，而这种怀疑一旦产生，后面所有异常都会怪到存档头上。
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Sequence, Tuple

import pygame

from ui import theme
from ui.widgets import mix

Color = Tuple[int, int, int]

# ---------- 尺寸 ----------
# 这几个数也是命中区的依据（scene.layout 里的 52×52 城、108×34 牌），
# 两处各写一份迟早会出现"看着在这里、点下去没反应"。
CITY_HIT = 52          # 城池命中框（正方形，以城心为中心）
# 部队牌。高度仍是 34 —— 这不是懒得改：地图上两个相邻城（夷陵 / 武陵）
# 的标签框只差 35 像素，牌一旦长到 38 就会互相压住 3 像素（check_art 会报）。
# 空间不够就压字号：名字 11 号（行高 15）、状态 9 号（行高 12），
# 2 + 15 + 2 + 12 = 31，上下还各留 3 像素。
TAG_W, TAG_H = 108, 34  # 部队牌
CAMP_W = 22            # 牌左侧那列"营盘"的宽度，右边才是名字
TEXT_X = 26            # 牌里文字的起点（= CAMP_W + 4）

# 城池三等：按城防分。用 wall 而不是 store —— store 是粮、会变；
# wall 是城墙本身，"这座城多厚"打到最后一回合也不变。
TIERS = ((78, 2), (45, 1), (0, 0))
# 按 tier 索引：0 = 据点、1 = 城、2 = 大城。所以是递增的。
# 第一版写成了 (46, 38, 30) —— 顺序照着"大中小"顺手写下来，
# 结果 tier2（城防最高的大城）拿到的是 30 像素，大城画成了最小的一座。
# 这种错不会崩、也不会有人报，只有把三档摆在一起看才看得出来。
TIER_W = (30, 38, 46)
TIER_H = (11, 13, 15)
TIER_TOWER = (11, 15, 18)


def tier_of(wall: int) -> int:
    for floor, tier in TIERS:
        if wall >= floor:
            return tier
    return 0


# ============================================================
# 这一局是什么地貌
# ============================================================
def biome_of(terrain: str, cities: Sequence[dict]) -> str:
    """
    山 / 水 / 原。

    两条线一起看，因为哪一条单独都不够：
      · 战役名（"江湖""关陇""渭南"）是作者写的一句话，粗但总在；
      · 城池地形（关/水/原）细，可很多老剧本压根没写（赤壁八座城全是空的）。
    所以先按城池投票，投不出多数再退回战役名。反过来会让街亭这种
    "五座关城"的图被战役名一句话盖掉。
    """
    votes: Dict[str, int] = {"水": 0, "关": 0, "原": 0}
    for c in cities:
        t = c.get("terrain") or ""
        if t in votes:
            votes[t] += 1
        elif c.get("water"):
            # 旧数据只有 water 布尔（赤壁就是这么写的），当成水城
            votes["水"] += 1

    n = max(1, len(cities))
    top = max(votes, key=lambda k: votes[k])
    if votes[top] >= 2 and votes[top] * 2 >= n:
        return {"水": "水", "关": "山", "原": "原"}[top]

    t = terrain or ""
    if any(k in t for k in ("江湖", "江淮", "荆", "水", "江")):
        return "水"
    if any(k in t for k in ("关", "陇", "汉中", "阴平", "山")):
        return "山"
    return "原"


# 底图的两端颜色。同一套明度、不同色相：山偏冷，水偏青，原偏暖。
# 差别很小是有意的 —— 一眼看过去该觉得"还是那张墨色地图"，只是地势不同。
_GRAD = {
    "山": ((34, 35, 41), (20, 21, 26)),
    "水": ((31, 39, 47), (20, 26, 33)),
    "原": ((36, 35, 31), (23, 22, 19)),
}

_GROUND: Dict[tuple, pygame.Surface] = {}


def clear_cache() -> None:
    """换了战役/改了数据时清一遍。目前只有自检会用到。"""
    _GROUND.clear()


def ground(inner: pygame.Rect, campaign: str, terrain: str,
           cities: Sequence[dict], pos: Dict[str, Tuple[int, int]]) -> pygame.Surface:
    """这一局的地形底图（缓存）。返回的 Surface 与 inner 同尺寸，按 inner.topleft 贴。"""
    b = biome_of(terrain, cities)
    key = (campaign, b, inner.width, inner.height)
    hit = _GROUND.get(key)
    if hit is not None:
        return hit

    # 固定种子：同一场战役每次进来山形一致。种子只取战役名与地貌，
    # 不取 pid（Python 的 str hash 每进程不同），否则截图与复现全乱。
    rng = random.Random(f"{campaign}|{b}")
    surf = _build_ground(inner.size, b, cities, pos, rng)
    _GROUND[key] = surf
    if len(_GROUND) > 8:            # 只玩十场，够用就够
        _GROUND.pop(next(iter(_GROUND)))
    return surf


def _build_ground(size, biome: str, cities, pos, rng: random.Random) -> pygame.Surface:
    w, h = size
    # convert() 让它和屏幕同格式：底图每帧都要整张 blit 一次，
    # 不转换的话每次 blit 都要在驱动里做一遍像素格式转换。
    try:
        surf = pygame.Surface(size).convert()
    except pygame.error:            # 没有显示表面时（纯 headless 自检）
        surf = pygame.Surface(size)
    top, bot = _GRAD[biome]

    # 1) 底色：由远（上）及近（下）的一层渐变。
    #    单色平铺在这个尺寸上会显得很"塑料"，一条 1 像素的渐变线就够救回来。
    for y in range(h):
        pygame.draw.line(surf, mix(top, bot, y / max(1, h - 1)), (0, y), (w, y))

    # 2) 地貌
    if biome == "山":
        _ridges(surf, w, h, rng)
        _peaks(surf, w, h, rng)
    elif biome == "水":
        _river(surf, w, h, _water_path(cities, pos, w, h), rng)
    else:
        _fields(surf, w, h, rng)
        _road(surf, w, h, rng)

    # 3) 压角：四周比中间暗一点，视线自然落到城与部队上。
    #    不用 alpha 蒙版（每帧 blit 一张带透明的图要慢一倍），直接按行改色。
    _vignette(surf, w, h)
    return surf


def _water_path(cities, pos, w, h):
    """
    河道走向：一条横贯的缓 S 形，腰线对齐水城的平均高度。

    为什么不直接把水城连成河：它们的坐标不是河道，是城址 ——
    赤壁的三座水城（樊口、乌林、赤壁）在图上是一个竖直的三角，
    连起来画出的"江"是一条回折的怪线，比不画还糟。
    所以取它们的平均纬度当河的腰线，河道本身按一条好看的 S 形走，
    城再落回岸边 —— 看得出来"这几座城挨着江"，但江自己不扭。
    """
    ws = [pos[c["id"]] for c in cities
          if (c.get("terrain") == "水" or (not c.get("terrain") and c.get("water")))
          and c["id"] in pos]
    mid = sum(p[1] for p in ws) / len(ws) if ws else h * 0.58
    mid = max(h * 0.24, min(h * 0.82, mid))
    return [(-30, mid + 26), (w * 0.26, mid - 8),
            (w * 0.60, mid + 18), (w * 0.84, mid - 4), (w + 30, mid - 14)]


def _resample(pts: List[Tuple[float, float]], step: float = 10.0):
    """把控制点拉成密集采样点，顺便加点起伏，免得像折线。"""
    out: List[Tuple[float, float]] = []
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg = math.hypot(x1 - x0, y1 - y0)
        n = max(2, int(seg / step))
        for k in range(n):
            t = k / n
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    out.append(pts[-1])
    return out


def _river(surf, w, h, path, rng):
    pts = _resample([(float(x), float(y)) for x, y in path], 9.0)
    if len(pts) < 2:
        return

    left, right = [], []
    for i, p in enumerate(pts):
        prev = pts[max(0, i - 1)]
        nxt = pts[min(len(pts) - 1, i + 1)]
        dx, dy = nxt[0] - prev[0], nxt[1] - prev[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        # 河宽轻微吞吐，看起来像水不像带子
        half = 13 + 4 * math.sin(i * 0.22) + 2 * math.sin(i * 0.07)
        left.append((p[0] + nx * half, p[1] + ny * half))
        right.append((p[0] - nx * half, p[1] - ny * half))

    pygame.draw.polygon(surf, (26, 40, 53), left + right[::-1])
    # 两岸：亮一档，江岸线是这张图里最该看清的一笔
    pygame.draw.lines(surf, (56, 78, 96), False, left, 1)
    pygame.draw.lines(surf, (56, 78, 96), False, right, 1)

    # 波纹：只用短线，不用圆点 —— 圆点在这个尺度上像噪点，短线才像水。
    n = max(6, int(len(pts) * 0.35))
    for _ in range(n):
        i = rng.randrange(len(pts))
        px, py = pts[i]
        ln = rng.randint(3, 8)
        off = rng.randint(-9, 9)
        pygame.draw.line(surf, (66, 92, 112), (px - ln / 2, py + off), (px + ln / 2, py + off), 1)

    # 江心一两条远帆，赤壁这种水战才有的事
    for _ in range(2):
        i = rng.randrange(len(pts))
        px, py = pts[i]
        pygame.draw.polygon(surf, (96, 104, 112),
                            [(px, py - 1), (px + 3, py + 3), (px - 3, py + 3)])
        pygame.draw.line(surf, (86, 94, 102), (px, py - 5), (px, py + 3), 1)


def _ridges(surf, w, h, rng):
    """
    三层山脊：远层暗、中层亮、近层再暗一点，各自由脊线一路填到画面底部。

    为什么要填到底：只填"脊线到基线"这一条带的话，带与带之间会露出
    中间那道底色，整张图变成三条平行的横杠 —— 试过，很难看。
    填到底、按远→近的顺序盖，前一层只露出脊以上的部分，才是"层峦"的样子。

    为什么脊线用 abs(sin) 而不是折线：折线是一段段直线，放大看像心电图；
    abs(sin) 的尖圆中带尖，正好是山头的形状，接缝也不会露出折角。
    """
    for fy, base_wob, amp, shade in ((0.17, 9, 32, 12),
                                     (0.45, 13, 46, 22),
                                     (0.76, 8, 24, 15)):
        p1, p2 = rng.uniform(0, 6.3), rng.uniform(0, 6.3)
        top = []
        for x in range(0, w + 1, 4):
            base = h * fy + base_wob * math.sin(x * 0.004 + p1)
            peak = abs(math.sin(x * 0.0125 + p1)) * (0.55 + 0.45 * abs(math.sin(x * 0.031 + p2)))
            top.append((x, base - amp * (0.18 + 0.82 * peak)))
        col = mix((26, 27, 32), (52, 54, 61), shade / 22)
        pygame.draw.polygon(surf, col, top + [(w, h), (0, h)])
        pygame.draw.lines(surf, mix(col, (120, 124, 134), 0.42), False, top, 1)


def _peaks(surf, w, h, rng):
    """
    散在山谷里的几簇小尖峰。

    光有三层脊线，整张图还是"三条横带"——因为每一层都是左右贯通的。
    散几簇不连贯的尖峰进去，视线才有东西可落，才不会把它读成条纹。
    峰要小（高 8~16）、要淡：它们只是提醒"这里是山地"，
    真要比城池还显眼，就成了噪声。
    """
    for _ in range(13):
        cx, cy = rng.randint(30, w - 30), rng.randint(30, h - 30)
        for k in range(rng.randint(2, 3)):
            pw = rng.randint(9, 18)
            ph = rng.randint(8, 16)
            bx = cx + k * rng.randint(6, 12)
            pts = [(bx - pw // 2, cy), (bx, cy - ph), (bx + pw // 2, cy)]
            pygame.draw.polygon(surf, (43, 45, 52), pts)
            pygame.draw.lines(surf, (62, 65, 73), False, pts[1:], 1)


def _fields(surf, w, h, rng):
    """平原：田垄 + 树丛。都是极淡的短线，只做"这一带是熟地"的暗示。"""
    for _ in range(26):
        cx, cy = rng.randint(10, w - 10), rng.randint(10, h - 10)
        ang = rng.choice((0, 0, 90, 90, 30, -30)) + rng.uniform(-6, 6)
        n = rng.randint(3, 5)
        ln = rng.randint(14, 30)
        gap = rng.randint(4, 6)
        ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        for i in range(n):
            ox, oy = -sa * (i - n / 2) * gap, ca * (i - n / 2) * gap
            pygame.draw.line(surf, (54, 52, 43),
                             (cx + ox - ca * ln / 2, cy + oy - sa * ln / 2),
                             (cx + ox + ca * ln / 2, cy + oy + sa * ln / 2), 1)
    for _ in range(14):
        cx, cy = rng.randint(12, w - 12), rng.randint(12, h - 12)
        for _ in range(rng.randint(2, 4)):
            pygame.draw.circle(surf, (50, 58, 46),
                               (cx + rng.randint(-4, 4), cy + rng.randint(-3, 3)),
                               rng.randint(2, 3), 1)


def _road(surf, w, h, rng):
    """一条淡到几乎看不见的官道。有了它，平原才不是"什么都没画"。"""
    pts = [(-10, rng.randint(int(h * .25), int(h * .55)))]
    x = 0
    y = pts[0][1]
    while x < w + 20:
        x += rng.randint(60, 110)
        y += rng.randint(-46, 46)
        y = max(20, min(h - 20, y))
        pts.append((x, y))
    dense = _resample([(float(a), float(b)) for a, b in pts], 8.0)
    for i in range(0, len(dense) - 3, 3):     # 断续的土色，比实线像古道
        pygame.draw.line(surf, (60, 57, 47), dense[i], dense[i + 2], 1)


def _vignette(surf, w, h):
    """
    四周压暗。

    必须用乘法混合（BLEND_MULT），不能用"画一条深色线"：
    画线是不透明的，画完四周就是一块死黑的板子 —— 第一版正是如此，
    地图上于是出现一个"中间亮、四周黑"的方框，比没有压角难看十倍。
    乘法是"按比例变暗"，地形的纹理还留着，只是边缘沉下去。
    """
    span = 96
    for i in range(span):
        k = int(178 + 77 * (i / span))      # 最外圈乘 0.70，到 span 处乘 1.0
        c = (k, k, k)
        surf.fill(c, pygame.Rect(0, i, w, 1), special_flags=pygame.BLEND_MULT)
        surf.fill(c, pygame.Rect(0, h - 1 - i, w, 1), special_flags=pygame.BLEND_MULT)
        surf.fill(c, pygame.Rect(i, 0, 1, h), special_flags=pygame.BLEND_MULT)
        surf.fill(c, pygame.Rect(w - 1 - i, 0, 1, h), special_flags=pygame.BLEND_MULT)


# ============================================================
# 城池
# ============================================================
def city_bbox(cx: int, cy: int, tier: int, terrain: str = "") -> pygame.Rect:
    """
    一座城画出来占多大。绘制与自检都用它，免得"算一遍画一遍"两边对不上。
    横向多留 12 像素给旗与山岩，纵向上面留 30（城楼 + 旗）、下面留 10（水纹）。
    """
    w = TIER_W[tier] + 12
    return pygame.Rect(cx - w // 2, cy - 30, w, 42)


def city(surf, cx: int, cy: int, tier: int, col: Color, terrain: str,
         in_reach: bool, now: int, water: bool = False) -> pygame.Rect:
    """
    画一座城：城墙 + 城齿 + 城门洞 + 城楼 + 势力旗。

    为什么不再用菱形：菱形是"点"，不是"城"。玩家看到菱形只会读成
    "这里有个东西可以点"，读不出这是一座有墙的城、墙有多厚、城里有没有人守。
    城齿细、门洞黑、旗有颜色，这三样加起来才有"据点"的感觉。

    竖向的层次是死的（从下往上）：墙脚 → 墙身 h → 城齿 3 → 城楼 7 → 屋脊 4 → 旗。
    城齿和城楼的宽度必须拉开（楼比齿宽），否则 1× 下会糊成一个圆顶 ——
    第一版就是这样，放大看像个馒头。
    """
    terrain = terrain or ("水" if water else "")
    w = TIER_W[tier]
    if terrain == "关":
        # 关隘的墙比城略短：两侧要让出山岩，不然"两山夹关"挤成一坨。
        # 只让 6 像素 —— 让到 10 的时候，一城的关城缩成 28 像素宽，
        # 远看只剩一面旗，反倒不如不画。
        w = max(24, w - 6)
    h = TIER_H[tier]
    left = cx - w // 2
    base = cy + 8                      # 城墙脚线
    # 势力色占比不能再低了：0.32 的时候，1× 下城墙和夜色几乎同色，
    # 一整张图看过去只剩几面旗在飘，城反而看不见了。
    body_col = mix((33, 35, 42), col, 0.46)
    top_col = mix((44, 47, 55), col, 0.56)

    # 地基：一圈比底色更暗的台。两个作用 ——
    # 一是"站在地上"的重量，二是把城墙从地形纹理里托出来：
    # 没有它，暗色的城墙压在暗色的山脊上，远看只剩一面旗在飘。
    pygame.draw.ellipse(surf, (13, 14, 17),
                        pygame.Rect(left - 8, base - 5, w + 16, 11))

    if terrain == "关":
        _pass_rocks(surf, cx, base, w, tier)
    if terrain == "原":
        _field_marks(surf, cx, base, w)

    # 城墙正面（上沿亮一点：光从上面来，墙才有厚度）
    pygame.draw.rect(surf, body_col, pygame.Rect(left, base - h, w, h))
    pygame.draw.rect(surf, top_col, pygame.Rect(left, base - h, w, 3))
    pygame.draw.rect(surf, mix(col, (0, 0, 0), 0.12),
                     pygame.Rect(left, base - h, w, h), 1)

    # 城齿：细、等距。1× 下看不清也没关系 —— 它让墙顶不再是一条直线。
    n = max(3, w // 7)
    gap = (w - 2) / n
    for i in range(n):
        tx = int(left + 1 + i * gap)
        pygame.draw.rect(surf, top_col, pygame.Rect(tx, base - h - 3, max(3, int(gap) - 2), 4))

    # 城门洞：门窄、拱低。第一版做了 9 宽 9 高 + 半圆，1× 下像个洞口，
    # 整座城读成"桥"——城门的要点是"窄得只过得去一队人"。
    gw = 7 if tier == 2 else 6
    pygame.draw.rect(surf, (20, 21, 25), pygame.Rect(cx - gw // 2, base - gw, gw, gw))
    pygame.draw.circle(surf, (20, 21, 25), (cx, base - gw), gw // 2)

    # 城楼：压在城门正上方，比城齿宽两档，屋顶再比楼身宽 4（出檐）
    tw = TIER_TOWER[tier]
    ty = base - h - 8
    pygame.draw.rect(surf, mix((32, 34, 40), col, 0.36),
                     pygame.Rect(cx - tw // 2, ty, tw, 7))
    roof = [(cx - tw // 2 - 4, ty), (cx + tw // 2 + 4, ty),
            (cx + tw // 2 - 2, ty - 4), (cx - tw // 2 + 2, ty - 4)]
    pygame.draw.polygon(surf, mix(col, (0, 0, 0), 0.34), roof)
    pygame.draw.line(surf, mix(col, theme.INK, 0.22), (cx - tw // 2 + 2, ty - 4),
                     (cx + tw // 2 - 2, ty - 4), 1)

    # 势力旗：会摆。静止的旗子看起来像图标，摆一下才像有人在守。
    px = cx + tw // 2 + 2
    top = ty - 15
    pygame.draw.line(surf, (108, 104, 96), (px, ty - 5), (px, top), 1)
    wave = int(2 * math.sin(now / 240.0 + cx * 0.3))
    pygame.draw.polygon(surf, col, [(px, top), (px + 9, top + 3 + wave), (px, top + 7)])

    if terrain == "水":
        _ripples(surf, cx, base, now)

    if in_reach:
        # 可攻：四角刻线，不描整圈。
        # 描整圈的话，城墙本身也有描边，玩家分不清那圈金线是"选中"还是"墙"。
        b = city_bbox(cx, cy, tier, terrain).inflate(6, 6)
        pulse = 0.5 + 0.5 * math.sin(now / 220.0)
        gc = mix(theme.GOLD, (96, 80, 44), 0.55 - 0.45 * pulse)
        for ox, oy, dx, dy in ((b.left, b.top, 1, 1), (b.right, b.top, -1, 1),
                               (b.left, b.bottom, 1, -1), (b.right, b.bottom, -1, -1)):
            pygame.draw.line(surf, gc, (ox, oy), (ox + dx * 8, oy), 2)
            pygame.draw.line(surf, gc, (ox, oy), (ox, oy + dy * 8), 2)

    return city_bbox(cx, cy, tier, terrain)


def _pass_rocks(surf, cx: int, base: int, w: int, tier: int):
    """
    关隘：墙两侧各一座山岩，把城夹在中间 —— 关口就是"过不去的一道缝"。

    画成三角峰而不是竖条：第一版是四边形的窄条，放大看像两根柱子，
    反而更像城的一部分。三角才有"这是山"的意思。
    """
    hgt = 15 + 4 * tier
    for sx in (-1, 1):
        x0 = cx + sx * (w // 2 + 1)
        tip = (x0 + sx * 6, base - hgt)
        pts = [(x0 - sx * 1, base), (x0 + sx * 11, base), tip]
        pygame.draw.polygon(surf, (69, 70, 78), pts)
        # 只亮"朝外"的那条棱：光从侧面来，山才有体积
        pygame.draw.line(surf, (104, 106, 114), tip, pts[1], 1)


def _field_marks(surf, cx: int, base: int, w: int):
    """
    平原城：墙根两侧各一小片田垄。

    画三笔而不是一笔：一笔像一道划痕，三笔并排才读得出"这是一块田"。
    颜色也要够亮 —— 压在城的投影上，比底色亮三四个数就看不见了。
    """
    for sx in (-1, 1):
        x = cx + sx * (w // 2 + 3)
        for i in range(3):
            yy = base - 4 + i * 4
            pygame.draw.line(surf, (62, 59, 48), (x, yy), (x + sx * 11, yy), 1)


def _ripples(surf, cx: int, base: int, now: int):
    """水城：墙根三道水纹，随时间轻微错位 —— 城是立在岸上的。"""
    for i in range(3):
        half = 9 + i * 4
        y = base + 2 + i * 3
        off = int(2 * math.sin(now / 300.0 + i * 1.7))
        pygame.draw.line(surf, (44, 60, 72), (cx - half + off, y), (cx + half + off, y), 1)


# ============================================================
# 营垒（部队牌左侧那一列）
# ============================================================
def camp(surf, r: pygame.Rect, col: Color, state: str, now: int):
    """
    一支部队在图上长什么样：一杆军旗，旗下是一座小营。

    为什么把旗当主角、营当配角：
      22×34 里放不下"很多士兵"，但放得下一面旗。旗是这个尺寸下
      唯一能一眼认出"这是一支部队"的符号；帐只负责补一句"他扎在这儿"。
      第一版反过来 —— 帐画了 16×13 当主角，两顶错开一摆，
      整块看起来是一排山头（三角 + 地面线 = 山，这个联想躲不掉）。

    溃散时旗杆是倒的：图上最容易读错的一件事，是"这支部队已经没了，
    可它看起来还站得挺精神"。
    """
    gx = r.x + 3
    base = r.y + 28

    # 旗杆
    if state == "溃散":
        pygame.draw.line(surf, (104, 98, 88), (gx + 1, base), (gx + 10, r.y + 15), 1)
    else:
        pygame.draw.line(surf, (122, 116, 104), (gx + 2, base), (gx + 2, r.y + 3), 1)

    # 旗面：非溃散时随风摆，溃散时耷拉在倒下的杆上
    wave = int(2 * math.sin(now / 260.0 + r.x * 0.05))
    if state == "溃散":
        pygame.draw.polygon(surf, mix(col, (0, 0, 0), 0.30),
                            [(gx + 10, r.y + 15), (gx + 16, r.y + 18), (gx + 10, r.y + 20)])
    else:
        pygame.draw.polygon(surf, col,
                            [(gx + 3, r.y + 4), (gx + 17, r.y + 7 + wave), (gx + 3, r.y + 15)])

    # 帐：一团"三角形屋顶 + 一小截帐身"，压在旗杆脚下 —— 补一句"营在这儿"。
    #
    # 为什么不是一个纯三角：纯三角在 20 像素以内和"山"是同一种形状，
    # 试过，整块看起来是旗插在山头上。加一截 3 像素高的帐身，
    # 轮廓变成"凸"，才读得出是顶帐。
    # 也试过换成三个小人（| | |）：更糟，那三个竖道看上去像"111"。
    ty = base - 3
    tent = [(gx + 6, base), (gx + 6, ty), (gx + 12, base - 10), (gx + 18, ty), (gx + 18, base)]
    pygame.draw.polygon(surf, mix((30, 33, 39), col, 0.34), tent)
    pygame.draw.lines(surf, mix(col, (14, 15, 18), 0.15), False, tent, 1)
    # 帐门
    pygame.draw.rect(surf, (18, 19, 23), pygame.Rect(gx + 11, base - 3, 2, 3))

    # 地面线：没有它，帐像是浮在牌子上
    pygame.draw.line(surf, mix(col, (0, 0, 0), 0.55), (gx, base), (gx + 21, base), 1)


def tag_card(surf, r: pygame.Rect, col: Color, state: str, selected: bool, now: int):
    """
    部队牌的底：一块木牌 + 左侧的营。

    牌面颜色跟着势力走一点点（十几分之一），不做成纯势力色 ——
    六支部队三色底铺满地图，会把底图上的山与水全盖掉，
    那就又回到"一堆方块压在图上"的老样子。
    """
    fill = mix((28, 31, 37), col, 0.16 if not selected else 0.24)
    pygame.draw.rect(surf, fill, r, border_radius=4)
    pygame.draw.rect(surf, theme.GOLD if selected else mix(col, (62, 66, 74), 0.45),
                     r, 2 if selected else 1, border_radius=4)
    # 上沿一线亮：木牌有厚度，不是一块色片
    pygame.draw.line(surf, mix(fill, (255, 255, 255), 0.10),
                     (r.x + 4, r.y + 1), (r.right - 4, r.y + 1), 1)
    camp(surf, r, col, state, now)
    if state == "溃散":
        pygame.draw.line(surf, theme.CINNABAR, (r.x + 4, r.bottom - 4), (r.right - 4, r.y + 4), 1)


# 牌上两行字的字号。11/9 是量出来的：11 号行高 15、9 号行高 12，
# 在 34 高的牌里排成 2 + 15 + 2 + 12 = 31，上下各剩 3 像素。
# 原来是 12/11：名字占 3~19、状态占 18~33 —— 两个矩形实打实叠了 1 像素，
# 汉字下缘和数字上缘贴在一起，看着就是"名字和状态重叠"。
TAG_NAME_SIZE = 11
TAG_SUB_SIZE = 9


def tag_text(surf, r: pygame.Rect, name: str, sub: str,
             sub_color: Color) -> tuple:
    """
    部队牌上的两行字：上面是部队名，下面是"兵力 · 状态"。

    为什么把它从 scene 里搬出来：这两行以前是在绘制时按写死的 y+3 / y+18 摆的，
    换个字号就叠在一起，而"叠了"这件事没人测得到 —— 它不报错、不崩，
    只是难看。现在位置由字号和牌高算，并且把两个矩形交回去，
    自检可以直接断言"名字的下沿不许碰到状态的上沿"。
    """
    name_h = theme.font(TAG_NAME_SIZE).get_height()
    top = label(surf, name, (r.x + TEXT_X, r.y + 2), TAG_NAME_SIZE, theme.INK)
    bot = label(surf, sub, (r.x + TEXT_X, r.y + 2 + name_h + 2), TAG_SUB_SIZE, sub_color)
    return top, bot


# ============================================================
# 文字：带一寸墨影
# ============================================================
def label(surf, s: str, pos, size: int, color: Color, bold: bool = False,
          anchor: str = "topleft") -> pygame.Rect:
    """
    地图上的字。底色现在是山脊和田垄，纯色字会"陷进去"，所以垫一层墨影。

    为什么不用半透明底板：八座城就是八块小牌子，一眼看过去像八张卡，
    又回到"全是方块"的老问题上。一层 1 像素的影够了。
    """
    img = theme.font(size, bold).render(str(s), True, color)
    r = img.get_rect(**{anchor: pos})
    sh = theme.font(size, bold).render(str(s), True, (10, 11, 13))
    surf.blit(sh, r.move(1, 1))
    surf.blit(img, r)
    return r
