"""
操作指引（第一次进战场时自动弹的那张卡）。

为什么要做成"三页卡片"而不是直接把说明塞在 F1 里：
  原来的 F1 说明是一屏 7 条文字。问题是 —— 玩家不知道有 F1。
  而"说明放在一个没人会按的键后面"，等于没有说明。
  所以入口必须是**自动弹出来**的：不问、不等，先讲完再放你进去。

为什么分三页而不是一页：
  一页要讲"界面认哪几块、一回合做什么、规则是什么"，只能挤成 20 行小字。
  分三页后每页只说一件事，配一张示意图，玩家扫一眼就能对上画面。
  代价是要多点两次鼠标 —— 比看不懂强。

为什么最后一页还有"以后不再提示"：
  看过一遍的人，每次开新局都再念一遍会烦。但"烦"这件事玩家自己该有选择权，
  所以给一个明确的出口，而不是我们替他决定"看一次就够了"。
  （记在 data/settings.json，不写进存档 —— 见 core/settings.py 的注释）

为什么示意图是现画的，不是截图：
  截图会随界面改版过期，而且带上一局的兵力数字，容易让人误以为是教程里的数据。
  现画的框只要跟着布局改，永远是对的。
"""

from __future__ import annotations

import pygame

from ui import theme
from ui.widgets import Button, mix, panel, text, wrap

W, H = 1280, 800

CARD_W, CARD_H = 980, 600
CARD_X = (W - CARD_W) // 2          # 150
CARD_Y = (H - CARD_H) // 2          # 100


def _card() -> pygame.Rect:
    return pygame.Rect(CARD_X, CARD_Y, CARD_W, CARD_H)


def _sketch() -> pygame.Rect:
    return pygame.Rect(CARD_X + 36, CARD_Y + 102, 452, 384)


def _textcol() -> pygame.Rect:
    return pygame.Rect(CARD_X + 520, CARD_Y + 102, 424, 384)


# ============================================================
# 三页内容
# 每一行 = (徽章, 标题, 说明)。说明控制在 60 字内 ——
# 超过 60 字在这个宽度下会折到第三行，五行的页就装不下了。
# ============================================================
PAGES = [
    {
        "title": "先认五块地方",
        "sub": "这一屏不用懂兵法 —— 认准这几块地方，就能打完这一仗。",
        "kind": "overview",
        "rows": [
            ("①", "顶栏", "回合数、天气、地形。右上角那个「结束回合」，是每回合最后要点的东西。"),
            ("②", "地图", "菱形是城池，边框颜色代表归属，方块是一支部队。朱红虚线连着的，是这支部队这回合能打到的城。"),
            ("③", "势力态势", "各方各有多少兵、粮道通不通、士气高低。同盟的会标「同盟」。先看条越长越好，看不懂也无妨。"),
            ("④", "军队", "你自己的部队都在这，选中、改状态、出兵都从这块开始。标「AI」的由对方自己调度，只能看不能改。"),
            ("⑤", "战报", "左下角，每回合发生了什么。打输打赢的原因、别人做了什么，都写在这里。"),
        ],
    },
    {
        "title": "一回合，就四步",
        "sub": "一回合 = 10 天，整场战役 {max_turn} 回合。",
        "kind": "flow",
        "rows": [
            ("1", "选部队", "点右侧「军队」里的一行，整行亮金框，行下多出五个按钮（四个状态 + 劫粮）。"),
            ("2", "定状态", "点「发兵」「屯田」「防守」「待命」之一。不发兵，就打不了城。"),
            ("3", "打城", "点地图上金框圈住的敌城（有朱红虚线连着），确认后出战。"),
            ("4", "结束回合", "按 Space，或点右上角「结束回合」。系统结算这 10 天，进入下一回合。"),
        ],
    },
    {
        "title": "五条不能不知道的规则",
        "sub": "其余细节不用背，边打边看战报就懂了。",
        "kind": "rules",
        "rows": [
            ("兵", "只有「发兵」能攻", "「屯田」产粮但战力大减，「防守」最抗打，「待命」原地不动。状态选错，仗就打不动。"),
            ("粮", "粮道断了会溃散", "粮道一断士气就掉；士气归零部队溃散，溃散的部队不能再指挥。主力溃散，这仗就输了。"),
            ("劫", "劫粮是把双刃剑", "发兵时点「劫粮」，分轻骑去烧敌方粮道。几成把握不预先告诉你 —— 看他的粮道通不通、护粮的兵多不多，自己掂量。劫完即收兵，这回合不能再攻城。敌军也会来劫你的。"),
            ("决", "决断是强制的", "特定回合会自动弹出「决断」，不选完不能结束回合。也可以选「不决」——但那等于放弃这件事。"),
            ("键", "按键与声音", "F5 存档　F9 读档　F1 或右上「?」看指引　ESC 退出（会先问要不要存盘）；右上的「音」按钮开关音效 —— 开局三通鼓、下令一声清响、攻城有兵刃声。"),
        ],
    },
]

PAGES_N = len(PAGES)


# ============================================================
# 布局（只有按钮需要命中区）
# ============================================================
def layout(app, btns) -> dict:
    page = max(0, min(int(getattr(app, "tut_page", 0) or 0), PAGES_N - 1))
    card = _card()
    y = card.bottom - 60

    btns.append(Button((card.x + 36, y, 124, 40), "上一步", "tut_prev",
                       enabled=page > 0))
    label = "入 局 开 战" if page == PAGES_N - 1 else "下 一 步  →"
    btns.append(Button((card.x + 172, y, 158, 40), label, "tut_next",
                       variant="primary"))
    # 「以后不再提示」故意做得小、做得灰：它不是主路径，但必须看得见。
    btns.append(Button((card.right - 200, y, 164, 40), "以后不再提示",
                       "tut_never", size=14))

    return {"kind": "tutorial", "rect": card, "page": page, "_btns": btns}


# ============================================================
# 绘制
# ============================================================
def draw(surf, app, m: dict):
    card = m["rect"]
    page = m["page"]
    p = PAGES[page]

    pygame.draw.rect(surf, (26, 28, 33), card, border_radius=12)
    pygame.draw.rect(surf, theme.GOLD, card, width=1, border_radius=12)

    # ---------- 标题 ----------
    text(surf, p["title"], (card.x + 36, card.y + 22), 25, theme.GOLD, True)
    # 页脚那句"12 回合"原来写死在常量里（官渡 12）。换成从当场战役取：
    # 赤壁也是 12，但下一场未必是 —— 写死的数字迟早会和实际对不上。
    mt = int(app.snap.get("max_turn") or 12)
    text(surf, p["sub"].replace("{max_turn}", str(mt)), (card.x + 36, card.y + 60), 14,
         theme.INK_DIM)
    text(surf, f"操 作 指 引 · {page + 1} / {PAGES_N}",
         (card.right - 36, card.y + 30), 13, theme.INK_DIM, True, "topright")
    pygame.draw.line(surf, theme.PANEL_LINE,
                     (card.x + 36, card.y + 92), (card.right - 36, card.y + 92), 1)

    # ---------- 左：示意图 ----------
    sk = _sketch()
    panel(surf, sk)
    {"overview": _sketch_overview, "flow": _sketch_flow,
     "rules": _sketch_rules}.get(p["kind"], _sketch_overview)(surf, sk, mt)

    # ---------- 右：文字 ----------
    _draw_rows(surf, _textcol(), p["rows"])

    # ---------- 底部 ----------
    pos = pygame.mouse.get_pos()
    for b in m.get("_btns", []):
        b.draw(surf, pos)

    text(surf, "按 ESC 也可跳过", (card.x + 36, card.bottom - 86), 12, theme.INK_DIM)


def _draw_rows(surf, tx: pygame.Rect, rows):
    """右侧说明列。先算总高再垂直居中 —— 五条的页和四条的页都能落在视觉中心，
    否则条数少的页会全部挤在上半截，右下角空一大块，看起来像没画完。"""
    lh = theme.font(13).get_linesize() + 2
    blocks = [(b, t, wrap(d, 13, tx.width - 32)) for b, t, d in rows]
    total = sum(24 + len(ls) * lh for _, _, ls in blocks) + 10 * (len(blocks) - 1)

    y = tx.y + max(0, (tx.height - total) // 2)
    for badge, title, lines in blocks:
        b = pygame.Rect(tx.x, y + 2, 22, 22)
        pygame.draw.rect(surf, mix((30, 33, 39), theme.GOLD, 0.16), b, border_radius=4)
        pygame.draw.rect(surf, mix(theme.GOLD, (60, 60, 60), 0.45), b, width=1, border_radius=4)
        text(surf, badge, b.center, 13, theme.GOLD, True, "center")

        text(surf, title, (tx.x + 32, y), 16, theme.INK, True)
        yy = y + 24
        for ln in lines:
            text(surf, ln, (tx.x + 32, yy), 13, theme.INK_DIM)
            yy += lh
        y = yy + 10


# ---------------- 示意图：整屏缩略 ----------------
def _sketch_overview(surf, sk: pygame.Rect, mt: int = 12):
    """把整个战场界面缩成一个小图。玩家看到的第一眼是"满屏东西"，
    这张图的作用是告诉他：满屏东西其实只有五块。"""
    x, y, w = sk.x + 8, sk.y + 10, sk.width - 16
    col = {"wei": (74, 123, 167), "yuan": (176, 90, 62), "line": theme.PANEL_LINE}

    def box(r, label, num):
        """label 一律贴块顶，不居中 —— 地图块高 200，居中会把标题压在菱形上。"""
        pygame.draw.rect(surf, (37, 40, 47), r, border_radius=4)
        pygame.draw.rect(surf, col["line"], r, width=1, border_radius=4)
        n = pygame.Rect(r.x + 6, r.y + 4, 18, 18)
        pygame.draw.rect(surf, mix((30, 33, 39), theme.GOLD, 0.22), n, border_radius=3)
        text(surf, num, n.center, 11, theme.GOLD, True, "center")
        text(surf, label, (r.x + 30, r.y + 7), 12, theme.INK_DIM)

    gap = 8
    left_w = w - 152

    # 顶栏
    box(pygame.Rect(x, y, w, 26), "回合 / 天气 / 结束回合", "①")

    # 左列：地图 + 战报，总高与右侧栏齐平（276）
    mp = pygame.Rect(x, y + 34, left_w, 206)
    box(mp, "战 场 形 势 图", "②")
    for dx, dy, c in [(0.22, 0.34, col["wei"]), (0.44, 0.58, col["wei"]),
                      (0.66, 0.26, col["yuan"]), (0.86, 0.62, col["yuan"]),
                      (0.40, 0.82, (120, 110, 96)), (0.74, 0.86, col["yuan"])]:
        cx = int(mp.x + mp.width * dx)
        cy = int(mp.y + mp.height * dy)
        d = 8
        pts = [(cx, cy - d), (cx + d, cy), (cx, cy + d), (cx - d, cy)]
        pygame.draw.polygon(surf, mix((26, 28, 33), c, 0.35), pts)
        pygame.draw.polygon(surf, c, pts, 1)

    lg = pygame.Rect(x, mp.bottom + gap, left_w, 62)
    box(lg, "战 报", "⑤")
    for i in range(2):
        ly = lg.y + 34 + i * 13
        pygame.draw.line(surf, (52, 56, 64), (lg.x + 12, ly), (lg.right - 12, ly), 1)

    # 右列：势力态势 + 军队
    sd_w = 144
    fx = x + w - sd_w
    fb = pygame.Rect(fx, y + 34, sd_w, 96)
    box(fb, "势 力", "③")
    for i, c in enumerate((col["wei"], col["yuan"])):
        yy = fb.y + 34 + i * 30
        pygame.draw.rect(surf, c, pygame.Rect(fb.x + 10, yy, 3, 22))
        pygame.draw.line(surf, (52, 56, 64), (fb.x + 20, yy + 11),
                         (fb.right - 10, yy + 11), 1)

    ab = pygame.Rect(fx, fb.bottom + gap, sd_w, 172)
    box(ab, "军 队", "④")
    for i in range(3):
        r = pygame.Rect(ab.x + 10, ab.y + 34 + i * 34, sd_w - 20, 26)
        pygame.draw.rect(surf, (44, 47, 54), r, border_radius=3)
        pygame.draw.rect(surf, col["line"], r, width=1, border_radius=3)

    text(surf, "整屏只有这五块，其余都是它们的细节。",
         (sk.x + 12, sk.bottom - 24), 12, theme.INK_DIM)


# ---------------- 示意图：四步流程 ----------------
def _sketch_flow(surf, sk: pygame.Rect, mt: int = 12):
    x = sk.x + 10
    w = sk.width - 20
    rows = [("1", "选中部队", "右侧「军队」点一行"),
            ("2", "定状态", "发兵 / 屯田 / 防守 / 待命"),
            ("3", "点敌城出战", "金框圈住 = 打得着"),
            ("4", "结束回合", "Space，或右上按钮")]
    y = sk.y + 8
    h, gap = 66, 26
    for i, (num, title, sub) in enumerate(rows):
        r = pygame.Rect(x, y, w, h)
        c = theme.CINNABAR if i == 2 else theme.GOLD
        pygame.draw.rect(surf, mix((30, 33, 39), c, 0.10), r, border_radius=6)
        pygame.draw.rect(surf, mix(theme.PANEL_LINE, c, 0.5), r, width=1, border_radius=6)

        cc = (r.x + 30, r.centery)
        pygame.draw.circle(surf, mix((26, 28, 33), c, 0.30), cc, 14)
        pygame.draw.circle(surf, c, cc, 14, 1)
        text(surf, num, cc, 14, c, True, "center")

        text(surf, title, (r.x + 56, r.y + 10), 16, theme.INK, True)
        text(surf, sub, (r.x + 56, r.y + 34), 12, theme.INK_DIM)

        if i < len(rows) - 1:
            p0 = (r.x + 30, r.bottom + 2)
            p1 = (r.x + 30, r.bottom + gap - 2)
            pygame.draw.line(surf, (70, 74, 82), p0, p1, 1)
            pygame.draw.polygon(surf, (90, 94, 102),
                                [(p1[0], p1[1] + 3), (p1[0] - 4, p1[1] - 3),
                                 (p1[0] + 4, p1[1] - 3)])
        y += h + gap


# ---------------- 示意图：状态色 + 回合条 ----------------
def _sketch_rules(surf, sk: pygame.Rect, mt: int = 12):
    x = sk.x + 10
    w = sk.width - 20
    cw, ch, gap = (w - 10) // 2, 84, 12

    cards = [("发兵", theme.CINNABAR, "能打城，耗粮快"),
             ("屯田", theme.GOLD, "不进攻，产粮省粮"),
             ("防守", theme.JADE, "最抗打，不推进"),
             ("待命", theme.INK_DIM, "原地不动")]
    for i, (name, c, sub) in enumerate(cards):
        r = pygame.Rect(x + (i % 2) * (cw + gap), sk.y + 6 + (i // 2) * (ch + gap),
                        cw, ch)
        pygame.draw.rect(surf, mix((30, 33, 39), c, 0.12), r, border_radius=5)
        pygame.draw.rect(surf, mix(theme.PANEL_LINE, c, 0.55), r, width=1, border_radius=5)
        chip = pygame.Rect(r.x + 10, r.y + 10, 52, 24)
        pygame.draw.rect(surf, mix((20, 22, 26), c, 0.20), chip, border_radius=3)
        pygame.draw.rect(surf, c, chip, width=1, border_radius=3)
        text(surf, name, chip.center, 13, c, False, "center")
        text(surf, sub, (r.x + 10, r.y + 46), 12, theme.INK_DIM)

    # 回合条：12 格，金格 = 会弹强制决断
    ty = sk.y + 6 + 2 * (ch + gap) + 14
    text(surf, f"{mt} 个回合，走到金色格会弹「决断」（示意）",
         (x, ty), 12, theme.INK_DIM)
    n = max(1, mt)
    bw = (w - (n - 1) * 3) // n
    by = ty + 30
    hot = {2, 5, 7, 10}
    for i in range(n):
        r = pygame.Rect(x + i * (bw + 3), by, bw, 30)
        is_hot = i + 1 in hot
        pygame.draw.rect(surf, mix((34, 37, 43), theme.GOLD, 0.30 if is_hot else 0.0),
                         r, border_radius=3)
        pygame.draw.rect(surf, theme.GOLD if is_hot else theme.PANEL_LINE, r,
                         width=1, border_radius=3)
        text(surf, str(i + 1), r.center, 10,
             theme.GOLD if is_hot else theme.INK_DIM, False, "center")

    text(surf, f"走完这 {mt} 回合还没决出胜负，就看谁的兵马粮草还剩得多。",
         (x, by + 42), 12, theme.INK_DIM)


# ============================================================
# 输入
# ============================================================
def click(app, pos, lay: dict) -> bool:
    for b in lay["buttons"]:
        if b.enabled and b.rect.collidepoint(pos):
            app.do(b.action, b.payload)
            return True
    return False
