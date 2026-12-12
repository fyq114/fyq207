"""
启动时的入场动画：黑场起，一记钟，标题落定，一枚战印砸下，然后散场。

为什么值得单独做这一幕：
  这游戏一局要打十几个回合、几十次点击，开场如果直接怼一张密密麻麻的地图，
  玩家连"这是三国"都还没进戏。黑场 + 钟声 + 战印，
  是把人从"我在点一个程序"拉到"我要打一场仗" —— 它不提供信息，只提供立场。

几条自己定的规矩：
  · 任何时候按任意键/点鼠标都能跳过。第一次看是仪式，第三次看就是路障。
    而且跳过不是"硬切"：它把时间轴快进到最后那半秒，让淡出照常演完，
    所以跳得快也不会闪一下。
  · 战印是这一幕的落点，所以它慢 —— 显形之后还要整整 0.62 秒才砸到底。
    快了就只是一张图从大到小，慢了才像东西落下来。
  · 不读任何存档/偏好，只认时间。这一幕出问题只会影响四秒半，
    不该让"能不能进游戏"依赖它 —— 所以它连音频失败都只是没声。
  · 文字与印章的位置全按屏幕宽高算，换窗口尺寸不用改代码。
"""

from __future__ import annotations

import math

import pygame

from ui import theme

DUR = 4.60                # 整幕时长（秒）
FADE = 0.50               # 末尾淡出占多长

# 战印的三个时刻。为什么单独拎出来而不是散在代码里硬写：
#   落定那一帧上压着一声"砸"，声音和画面差 50 毫秒，玩家就会听成
#   "先响后落"，一幕变成两个动作。所以落点只在这里写一次，画面与音效都引它。
SEAL_IN = 2.28            # 开始显形（之前是空镜，给刚落的标题留一口气）
SEAL_FALL = 2.40          # 开始下落
SEAL_LAND = 3.02          # 砸定
SEAL_SETTLE = 0.16        # 砸定后压进纸里的那点回弹

# 音效的时间点：(秒, 名字, 音量)
# 钟在 0.06 秒起，正好卡在黑场刚要亮的那一下；
# 鼓是"抬手"（印章离桌），砸是"落定"（砸在纸上）——
# 一抬手一落下，中间那 0.6 秒的等待就是重量本身。
CUES = (
    (0.06, "gong", 0.55),
    (SEAL_FALL - 0.02, "drum", 0.48),
    (SEAL_LAND, "stamp", 0.92),
)

_cache: dict = {}


def _mix(c1, c2, k: float):
    """按 k 向 c2 靠（0 = 全 c1，1 = 全 c2）。"""
    return (int(c1[0] + (c2[0] - c1[0]) * k),
            int(c1[1] + (c2[1] - c1[1]) * k),
            int(c1[2] + (c2[2] - c1[2]) * k))


def _ease_out(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _ease_slam(x: float) -> float:
    """
    越落越快，不是"被接住"。

    战印是砸下来的，所以位移要走加速度（这里用 2.3 次幂）：
    起手几乎不动，末段忽然到底 —— 那一下才有重量。
    反过来写成 ease-out（先快后慢）就成了气球落地，
    配上一声沉闷的撞击音，会像"音效和画面对不上"。
    """
    x = max(0.0, min(1.0, x))
    return x ** 2.3


def _span(t: float, a: float, b: float) -> float:
    """把 [a,b] 映射成 0~1，区间外截断。"""
    if b <= a:
        return 1.0 if t >= b else 0.0
    return max(0.0, min(1.0, (t - a) / (b - a)))


def _text(txt: str, size: int, color, bold: bool = True) -> pygame.Surface:
    key = (txt, size, tuple(color), bold)
    s = _cache.get(key)
    if s is None:
        s = theme.font(size, bold).render(txt, True, color)
        _cache[key] = s
    return s


def _glow(size) -> pygame.Surface:
    """一团很淡的暖光，垫在标题后面。只算一次，之后按屏宽缩放。"""
    key = ("glow", size)
    s = _cache.get(key)
    if s is None:
        n = 320
        s = pygame.Surface((n, n), pygame.SRCALPHA)
        for r in range(n // 2, 0, -2):
            k = r / (n / 2)                       # 1 = 边缘, 0 = 中心
            a = int(20 * (1 - k) ** 2)
            pygame.draw.circle(s, (255, 226, 176, a), (n // 2, n // 2), r)
        _cache[key] = s
    return s


def _seal() -> pygame.Surface:
    """朱红战印，略微倾斜。印章是这一屏唯一"实物"，转一点才像盖上去的。"""
    s = _cache.get("seal")
    if s is not None:
        return s
    n = 96
    s = pygame.Surface((n, n), pygame.SRCALPHA)
    pygame.draw.rect(s, theme.CINNABAR, (6, 6, n - 12, n - 12), border_radius=6)
    pygame.draw.rect(s, (214, 96, 78), (6, 6, n - 12, n - 12), 2, border_radius=6)
    ch = _text("战", 60, (248, 240, 226))
    s.blit(ch, (n // 2 - ch.get_width() // 2, n // 2 - ch.get_height() // 2 + 2))
    s = pygame.transform.rotate(s, -5)
    _cache["seal"] = s
    return s


def _spaced(surf, txt: str, size: int, color, cx: int, y: int,
            gap: int, alpha: int) -> None:
    """逐字排，字距可变。整块渲染做不出"字间透气"的感觉。"""
    if alpha <= 0:
        return
    glyphs = [_text(c, size, color) for c in txt]
    total = sum(g.get_width() for g in glyphs) + gap * (len(glyphs) - 1)
    x = cx - total / 2
    for g in glyphs:
        g.set_alpha(alpha)
        surf.blit(g, (x, y))
        x += g.get_width() + gap


def _dust(surf, W: int, H: int, t: float, alpha: float) -> None:
    """浮尘：位置由 (编号, 时间) 算出来，不留状态，跳过也不会残留。"""
    if alpha <= 0:
        return
    col = _mix(theme.GOLD, theme.BG, 0.72)
    for i in range(28):
        seed = i * 0.137
        x = (seed * W * 3.1 + math.sin(t * 0.5 + i) * 18 + t * 6 * (0.3 + (i % 5) / 5)) % W
        y = H - ((t * (0.02 + (i % 7) * 0.006) + seed) % 1.0) * H
        r = 1 if i % 3 else 2
        pygame.draw.circle(surf, col, (int(x), int(y)), r)


def _rule(surf, cx: int, y: int, half: float, color, alpha: int) -> None:
    """从中心向两边长出来的一条细线。"""
    if half <= 1 or alpha <= 0:
        return
    lay = pygame.Surface((int(half * 2) + 2, 3), pygame.SRCALPHA)
    pygame.draw.line(lay, (*color, alpha), (0, 1), (int(half * 2) + 2, 1), 1)
    surf.blit(lay, (cx - half - 1, y))


def draw(surf, t: float) -> None:
    """按秒数画这一帧。t 从 0 起。"""
    W, H = surf.get_size()
    surf.fill(theme.BG)
    cx, cy = W // 2, int(H * 0.40)

    # 整体淡出：末尾把一切都压暗，越到后面越黑
    out = 1.0 - _span(t, DUR - FADE, DUR)

    _dust(surf, W, H, t, int(70 * _ease_out(_span(t, 0.15, 1.2)) * out))

    # 暖光：0.3 秒起亮，1.1 秒到顶，之后轻微呼吸
    gl = _glow((W, H))
    gw = int(W * 0.72)
    gs = pygame.transform.smoothscale(gl, (gw, int(gw * gl.get_height() / gl.get_width())))
    ga = int(255 * _ease_out(_span(t, 0.30, 1.10)) * out)
    breathe = 1.0 + 0.02 * math.sin(t * 1.6)
    gw2, gh2 = int(gs.get_width() * breathe), int(gs.get_height() * breathe)
    gs = pygame.transform.smoothscale(gs, (gw2, gh2))
    gs.set_alpha(ga)
    surf.blit(gs, (cx - gw2 // 2, cy - gh2 // 2 - 10))

    # 上朱线（0.55 起长出来）
    p = _ease_out(_span(t, 0.55, 1.35))
    _rule(surf, cx, cy - 104, W * 0.13 * p, theme.CINNABAR, int(200 * out))

    # 标题「三 国」：0.75 起淡入、上浮 14px
    a = _ease_out(_span(t, 0.75, 1.35))
    if a > 0:
        rise = int(14 * (1 - a))
        _spaced(surf, "三国", 116, theme.GOLD, cx, cy - 66 + rise,
                int(40 + 10 * (1 - a)), int(255 * a * out))

    # 副题「十大战役」：1.05 起，字距从宽收到窄（一口气落定）
    a2 = _ease_out(_span(t, 1.05, 1.75))
    if a2 > 0:
        _spaced(surf, "十大战役", 40, theme.INK, cx, cy + 76,
                int(30 - 12 * a2), int(230 * a2 * out))

    # 下金线（1.25 起）
    p2 = _ease_out(_span(t, 1.25, 1.95))
    _rule(surf, cx, cy + 140, W * 0.17 * p2, theme.GOLD, int(150 * out))

    # 说明（1.45 起）
    a3 = _ease_out(_span(t, 1.45, 2.05))
    if a3 > 0:
        s = _text("单机推演 · 十场战役 · 每一场都可另择其道", 17, theme.INK_DIM, False)
        s.set_alpha(int(190 * a3 * out))
        surf.blit(s, (cx - s.get_width() // 2, cy + 168))

    # 战印：2.28 显形，2.40 起从 1.9 倍收下来，3.02 砸定，之后压一下再弹回。
    # 整段 0.74 秒 —— 慢是它唯一的表演，快了就只是"一张图变小了"。
    if t >= SEAL_IN:
        img = _seal()
        if t < SEAL_LAND:
            fall = _ease_slam(_span(t, SEAL_FALL, SEAL_LAND))
        else:
            fall = 1.0
        # 砸定后的挤压：宽一点点、矮一点点，像印面压进了纸里，0.16 秒弹回
        q0 = _span(t, SEAL_LAND, SEAL_LAND + SEAL_SETTLE)
        squash = math.sin(q0 * math.pi) * 0.035 if t >= SEAL_LAND else 0.0
        k = 1.0 + 0.9 * (1.0 - fall)                   # 1.9 -> 1.0
        w2 = max(1, int(img.get_width() * k * (1.0 + squash)))
        h2 = max(1, int(img.get_height() * k * (1.0 - squash)))
        img2 = pygame.transform.smoothscale(img, (w2, h2))
        img2.set_alpha(int(255 * _ease_out(_span(t, SEAL_IN, SEAL_IN + 0.18)) * out))
        base_x = cx + W * 0.19
        # 从上方 26px 处落下来。光靠缩放看不出"下落"，位移才看得出
        top = cy - 44 + (1.0 - fall) * 26
        surf.blit(img2, (int(base_x - w2 / 2), int(top - h2 / 2 + img.get_height() / 2)))
        if SEAL_LAND <= t <= SEAL_LAND + 0.55:
            q = _span(t, SEAL_LAND, SEAL_LAND + 0.55)
            ring = pygame.Surface((260, 260), pygame.SRCALPHA)
            pygame.draw.circle(ring, (*theme.CINNABAR, int(90 * (1 - q) * out)),
                               (130, 130), int(30 + 70 * _ease_out(q)), 2)
            surf.blit(ring, (int(base_x) - 130, int(cy) - 130))

    # 提示：砸定之后才出来。喘口气再招呼人按，别抢那一砸的余韵
    if t > SEAL_LAND + 0.42:
        a4 = _ease_out(_span(t, SEAL_LAND + 0.42, SEAL_LAND + 0.82))
        k = 0.55 + 0.45 * (0.5 + 0.5 * math.sin((t - SEAL_LAND - 0.42) * 3.9))
        s = _text("按任意键 · 或稍候片刻", 18, theme.INK, False)
        s.set_alpha(int(210 * a4 * k * out))
        surf.blit(s, (cx - s.get_width() // 2, int(H * 0.80)))

    if out < 1.0:
        veil = pygame.Surface((W, H))
        veil.fill((0, 0, 0))
        veil.set_alpha(int(255 * (1 - out)))
        surf.blit(veil, (0, 0))
