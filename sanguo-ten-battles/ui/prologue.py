"""
前情提要（第 8 步）：开局之前的那一屏，讲清楚"你接手的是个什么局面"。

为什么不在游戏里用弹窗，而是单独一屏：
  弹窗的阅读空间只有半屏，前情要交代的是"此前两年发生了什么"，
  挤在弹窗里只能截成一句话，而一句话说不清"为什么这一仗非打不可"。
  单独一屏可以让玩家先读完再入局，也可以停下来想想。

为什么文案全部来自剧本 JSON（Campaign.prologue），不写在界面里：
  换一场战役就要换一份前情。赤壁的前情是曹操下荆州，官渡的前情是袁绍并河北。
  如果写在界面里，第二场战役就得改界面代码。

为什么"双方形势"的数字是现算的，不是抄文案里的：
  剧本一调兵力，前情那一屏就跟着变。抄在文案里，改了数值忘了改文案，
  玩家开局前看到的"袁绍十万"和进去后的"十一万五"就对不上。
"""

from __future__ import annotations

from typing import Optional

import pygame

from ui import theme
from ui.widgets import Button, hex_rgb, mix, panel, para, text, wrap

W, H = 1280, 800

COL_L = pygame.Rect(36, 0, 736, 0)      # 高度按内容算，见 layout
COL_R = pygame.Rect(796, 0, 448, 0)

BTN_BEGIN = pygame.Rect(830, 712, 200, 52)
BTN_BACK = pygame.Rect(1044, 712, 200, 52)


def fmt_troops(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.1f}万"
    return f"{n:,}"


def view(cp) -> Optional[dict]:
    """把剧本里的前情提要整理成界面能直接画的结构；缺内容就返回 None。"""
    p = cp.prologue or {}
    if not (p.get("lead") or p.get("timeline")):
        return None

    pid = str(cp.rules.get("玩家势力", ""))
    facs = []
    for fid, f in cp.factions.items():
        sup = cp.supply_of(fid)
        facs.append({
            "id": fid,
            "name": f.name,
            "color": f.color,
            "is_player": fid == pid,
            "troops": cp.effective_troops(fid),
            "cities": len(cp.cities_of(fid)),
            "route": sup.route,
            "stock": sup.stock,
        })
    facs.sort(key=lambda x: -x["troops"])

    return {
        "title": cp.name,
        "kicker": p.get("kicker") or f"公元 {cp.year} 年",
        "lead": p.get("lead", ""),
        "timeline": p.get("timeline", []),
        "stake": p.get("stake", ""),
        "order": p.get("order", ""),
        "factions": facs,
        "max_turn": cp.max_turn,
    }


def _when_col(items) -> int:
    """
    时间线左栏（"建安十六年 · 三月"那一列）该留多宽。

    为什么要算：原先写死 128 像素，"建安十六年 · 四月至六月"比它长，
    正文就从它身上压过去 —— 两段字叠在一起，读起来是"四月至马超、韩遂……"。
    换一场战役就换一批日期写法，凡是日期决定的东西，都不能写死。
    """
    f = theme.font(13, True)
    widest = max((f.size(it.get("when", ""))[0] for it in items), default=0)
    return max(128, min(int(widest) + 18, 200))


def layout(app) -> dict:
    d = app.prologue or {}
    lead_lines = wrap(d.get("lead", ""), 17, W - 96)

    # 时间线的实际高度要算，不能写死：条目数会随战役变（官渡 6 条，赤壁可能 5 条）。
    wcol = _when_col(d.get("timeline", []))
    tl_h = 44
    for it in d.get("timeline", []):
        lines = wrap(it.get("what", ""), 15, COL_L.width - wcol - 40)
        tl_h += max(30, len(lines) * 22) + 16

    top = 116 + len(lead_lines) * 28 + 26

    # 面板高度：内容装得下就撑满到 676（否则半屏空白，像没画完），
    # 装不下才按内容长 —— 绝不写死一个数字，条目数会随战役变。
    avail = 676 - top
    h = avail if tl_h + 20 <= avail else min(tl_h + 20, 700 - top)

    left = pygame.Rect(COL_L.x, top, COL_L.width, h)
    right = pygame.Rect(COL_R.x, top, COL_R.width, h)

    btns = [
        Button(BTN_BEGIN, "入 局", "begin", variant="primary"),
        Button(BTN_BACK, "返回战役列表", "menu"),
    ]
    return {"buttons": btns, "left": left, "right": right,
            "lead_lines": lead_lines, "return_y": top + h}


def draw(surf, app, lay: dict):
    surf.fill(theme.BG)
    d = app.prologue or {}

    # 背景：一道极淡的渐变，暗示"这是在时间之前"
    for i in range(0, 260, 4):
        k = 1 - i / 260
        pygame.draw.rect(surf, (int(18 + 10 * k), int(20 + 9 * k), int(24 + 8 * k)),
                         pygame.Rect(0, i, W, 4))

    # ---------- 头部 ----------
    text(surf, d.get("kicker", ""), (48, 40), 14, theme.GOLD, True)
    text(surf, d.get("title", ""), (48, 64), 40, theme.GOLD, True)
    text(surf, "前 情 提 要", (1244, 74), 15, theme.INK_DIM, True, "topright")

    y = 116
    for ln in lay["lead_lines"]:
        text(surf, ln, (48, y), 17, theme.INK)
        y += 28

    pygame.draw.line(surf, theme.PANEL_LINE, (48, y + 10), (1244, y + 10), 1)

    _draw_timeline(surf, app, lay)
    _draw_situation(surf, app, lay)

    # ---------- 底部：你的处境 ----------
    order = d.get("order", "")
    if order:
        text(surf, "你 的 处 境", (48, 706), 12, theme.INK_DIM, True)
        para(surf, order, 48, 724, 740, 15, theme.INK, gap=4)

    pos = pygame.mouse.get_pos()
    for b in lay["buttons"]:
        b.draw(surf, pos)

    text(surf, "Enter 入局　Esc 返回", (1244, 686), 12, theme.INK_DIM, False, "topright")


def _draw_timeline(surf, app, lay):
    d = app.prologue or {}
    r = lay["left"]
    panel(surf, r)
    text(surf, "此 前 之 事", (r.x + 20, r.y + 12), 15, theme.INK_DIM, True)
    text(surf, f"共 {len(d.get('timeline', []))} 节", (r.right - 20, r.y + 13), 12,
         theme.INK_DIM, False, "topright")

    y = r.y + 44
    items = d.get("timeline", [])
    n = len(items)
    wcol = _when_col(items)          # 与 layout 用同一个宽度，否则算高与画字会对不上
    # 条目均分面板高度：6 条挤在上半屏、下半屏空着，看起来像漏画了内容。
    slot = (r.height - 52) / n if n else 0

    for i, it in enumerate(items):
        y = int(r.y + 40 + i * slot)
        text(surf, it.get("when", ""), (r.x + 20, y + 2), 13, theme.GOLD, True)
        lines = wrap(it.get("what", ""), 15, r.width - wcol - 40)
        yy = y
        for ln in lines:
            text(surf, ln, (r.x + 20 + wcol, yy), 15, theme.INK)
            yy += 22
        if i < n - 1:
            ly = int(y + slot - 12)
            pygame.draw.line(surf, (44, 47, 54), (r.x + 20, ly), (r.right - 20, ly), 1)


def _draw_situation(surf, app, lay):
    d = app.prologue or {}
    r = lay["right"]
    panel(surf, r)

    # 官渡是"双方"，赤壁是三家人同桌（孙、刘、曹）。标题跟着人数走，
    # 否则赤壁开局那一屏写着"双方形势"、底下却排着三张卡。
    n = len(d.get("factions", []))
    text(surf, "各 方 形 势" if n >= 3 else "双 方 形 势",
         (r.x + 20, r.y + 12), 15, theme.INK_DIM, True)
    text(surf, f"一回合 = 10 天 · 上限 {d.get('max_turn', 0)} 回合",
         (r.right - 20, r.y + 13), 12, theme.INK_DIM, False, "topright")

    y = r.y + 44
    for f in d.get("factions", []):
        col = hex_rgb(f["color"])
        card = pygame.Rect(r.x + 20, y, r.width - 40, 92)
        pygame.draw.rect(surf, mix((30, 33, 39), col, 0.10), card, border_radius=6)
        pygame.draw.rect(surf, theme.PANEL_LINE, card, width=1, border_radius=6)
        pygame.draw.rect(surf, col, pygame.Rect(card.x, card.y + 6, 3, card.height - 12))

        text(surf, f["name"], (card.x + 16, card.y + 10), 19, col, True)
        if f["is_player"]:
            text(surf, "你 执", (card.right - 16, card.y + 13), 12, theme.GOLD, True, "topright")

        text(surf, f"兵 {fmt_troops(f['troops'])}", (card.x + 16, card.y + 40), 14, theme.INK)
        text(surf, f"城 {f['cities']} 座", (card.x + 150, card.y + 40), 14, theme.INK)
        text(surf, f"仓储 {f['stock']} 千石", (card.x + 232, card.y + 40), 13, theme.INK_DIM)

        text(surf, "粮道", (card.x + 16, card.y + 66), 12, theme.INK_DIM)
        bar_w = 190
        pygame.draw.rect(surf, (46, 49, 56), pygame.Rect(card.x + 56, card.y + 70, bar_w, 7),
                         border_radius=3)
        pygame.draw.rect(surf, theme.JADE if f["route"] >= 0.7 else theme.CINNABAR,
                         pygame.Rect(card.x + 56, card.y + 70,
                                     max(2, int(bar_w * f["route"])), 7), border_radius=3)
        text(surf, f"{f['route']:.0%}", (card.x + 254, card.y + 65), 12, theme.INK_DIM)

        y += 100

    stake = d.get("stake", "")
    if stake:
        y += 6
        pygame.draw.line(surf, theme.PANEL_LINE, (r.x + 20, y), (r.right - 20, y), 1)
        text(surf, "此 战 之 要", (r.x + 20, y + 12), 12, theme.INK_DIM, True)
        para(surf, stake, r.x + 20, y + 32, r.width - 40, 14, theme.INK, gap=5)

    # 收尾一句：告诉玩家"读到这里就够了，接下来是你的判断"。
    # 不给任何"该怎么做"的暗示——那是玩家自己的事。
    text(surf, "前情到此。此后之事，由你决断。", (r.x + 20, r.bottom - 30),
         13, theme.INK_DIM)


# ============================================================
# 输入
# ============================================================
def click(app, pos, lay: dict) -> bool:
    for b in lay["buttons"]:
        if b.enabled and b.rect.collidepoint(pos):
            app.do(b.action, b.payload)
            return True
    return False


def key(app, e) -> None:
    if e.key == pygame.K_ESCAPE:
        app.back_to_menu()
    elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
        app.do("begin")
