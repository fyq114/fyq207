"""
存档位界面（第 8 步）：5 个槽位，存档与读档共用同一屏。

为什么存档和读档做成同一屏、只换一个 mode：
  两者的信息完全一样（哪一格、第几回合、谁的兵、什么时候存的），
  区别只有"点下去是写入还是读取"。写两套界面 = 两种排版会慢慢跑偏，
  最后变成"存档页看着挺好，读档页挤成一团"。

为什么卡上要显示回合和兵力，而不是只写"存档 1 / 存档 2"：
  玩家真正要判断的是"我该从哪个进度接着打"。只给编号，他得挨个读一遍才知道。

为什么覆盖要两步（已经有档的格子要点两次）：
  这个界面里"点一下"就等于写入磁盘。误触一次，几十回合的进度就没了，
  而且没有第二次机会。多一次确认，代价是一次点击，换掉的是不可逆的损失。
"""

from __future__ import annotations

import pygame

from ui import theme
from ui.widgets import Button, mix, text

W, H = 1280, 800

HEAD = pygame.Rect(36, 28, 1208, 84)
CARD_X, CARD_W, CARD_H, CARD_GAP = 36, 1208, 100, 12
CARD_TOP = 130

MODE_TITLE = {"save": "存 档", "load": "读 档"}
MODE_SUB = {
    "save": "选一个槽位，把当前这一局的回合、兵力、粮草与剧情进度存进去",
    "load": "选一个槽位，回到那一回合的兵力、粮草与剧情进度",
}


def fmt_troops(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.1f}万"
    return f"{n:,}"


def layout(app) -> dict:
    cards = []
    y = CARD_TOP
    for i, info in enumerate(app.slot_list):
        cards.append({
            "slot": info["slot"],
            "info": info,
            "rect": pygame.Rect(CARD_X, y, CARD_W, CARD_H),
            "index": i + 1,
        })
        y += CARD_H + CARD_GAP

    btns = [Button((1044, 716, 200, 50), "返 回", "back")]
    for c in cards:
        if c["info"]["exists"]:
            btns.append(Button((c["rect"].right - 86, c["rect"].y + 58, 62, 30),
                               "清空", "slot_del", c["slot"], variant="ghost"))

    return {"buttons": btns, "cards": cards, "head": HEAD}


def draw(surf, app, lay: dict):
    surf.fill(theme.BG)
    mode = app.slotmode

    # ---------- 顶栏 ----------
    pygame.draw.rect(surf, (24, 26, 31), HEAD)
    pygame.draw.rect(surf, theme.PANEL_LINE, HEAD, width=1, border_radius=6)
    text(surf, MODE_TITLE.get(mode, "存 档"), (HEAD.x + 24, HEAD.y + 12), 30, theme.GOLD, True)
    text(surf, MODE_SUB.get(mode, ""), (HEAD.x + 24, HEAD.y + 52), 14, theme.INK_DIM)

    n_used = sum(1 for c in lay["cards"] if c["info"]["exists"])
    text(surf, f"已用 {n_used} / {len(lay['cards'])}", (HEAD.right - 24, HEAD.y + 14),
         14, theme.INK_DIM, False, "topright")
    text(surf, "F5 存档　F9 读档　Esc 返回", (HEAD.right - 24, HEAD.y + 44),
         12, theme.INK_DIM, False, "topright")

    _draw_cards(surf, app, lay)

    # ---------- 底部提示 ----------
    hint = ("点一个槽位即存入当前进度 —— 已有存档的槽位需再点一次确认覆盖"
            if mode == "save" else
            "点一个槽位即读取 —— 空槽位不能读；点「清空」可删掉一个旧档")
    text(surf, hint, (36, 706), 13, theme.INK_DIM)
    if app.slot_confirm:
        act, slot = app.slot_confirm
        label = dict((c["slot"], c["info"]["label"]) for c in lay["cards"]).get(slot, slot)
        warn = (f"{label} 已有存档：再点一次即【覆盖】" if act == "save"
                else f"{label} ：再点一次即【删除】")
        text(surf, warn, (36, 726), 14, theme.CINNABAR, True)

    pos = pygame.mouse.get_pos()
    for b in lay["buttons"]:
        b.draw(surf, pos)


def _draw_cards(surf, app, lay):
    pos = pygame.mouse.get_pos()
    mode = app.slotmode

    for c in lay["cards"]:
        info = c["info"]
        r = c["rect"]
        has = info["exists"]
        meta = info.get("meta") or {}
        hov = r.collidepoint(pos)

        confirm = app.slot_confirm == ("save", c["slot"]) or app.slot_confirm == ("del", c["slot"])
        if confirm:
            border, fill = theme.CINNABAR, mix((36, 30, 30), theme.CINNABAR, 0.12)
        elif hov and (has or mode == "save"):
            border, fill = theme.GOLD, mix((31, 34, 40), theme.GOLD, 0.06)
        else:
            border, fill = theme.PANEL_LINE, (30, 33, 39)

        # 空槽位在读档模式里明显变暗：点下去没有结果的事，不该看着像能点
        if not has and mode == "load":
            fill = (26, 28, 33)

        pygame.draw.rect(surf, fill, r, border_radius=7)
        pygame.draw.rect(surf, border, r, width=1, border_radius=7)

        # 槽号
        text(surf, f"槽 {c['index']}", (r.x + 22, r.y + 18), 26,
             theme.GOLD if (has or mode == "save") else (110, 106, 100), True)
        if has:
            text(surf, meta.get("saved_at", ""), (r.x + 22, r.y + 58), 12, theme.INK_DIM)
        else:
            text(surf, "空", (r.x + 22, r.y + 58), 12, theme.INK_DIM)

        # 主体
        if has and info.get("broken"):
            # 坏档必须和"正常档"长得不一样。
            # 画成一个正常的"第 0/0 回合"最糟——玩家会以为进度丢了，还会去点它。
            text(surf, "档 已 损 坏", (r.x + 130, r.y + 16), 21, theme.CINNABAR, True)
            text(surf, "读不出来（文件不完整）—— 可清空后重存",
                 (r.x + 130, r.y + 48), 14, theme.INK_DIM)
            text(surf, "损坏", (r.right - 110, r.y + 16), 14, theme.CINNABAR, False, "topright")
        elif has:
            text(surf, meta.get("campaign", "（未知战役）"), (r.x + 130, r.y + 16),
                 21, theme.INK, True)
            turn = meta.get("turn", 0)
            mx = meta.get("max_turn", 0)
            line = (f"第 {turn} / {mx} 回合　·　{meta.get('player') or '—'} "
                    f"{fmt_troops(meta.get('troops', 0))} 兵")
            text(surf, line, (r.x + 130, r.y + 48), 14, theme.INK_DIM)

            win = meta.get("winner") or ""
            if win:
                text(surf, f"已终 · {win} 胜", (r.right - 110, r.y + 16), 14,
                     theme.INK_DIM, False, "topright")
            else:
                text(surf, "进行中", (r.right - 110, r.y + 16), 14, theme.JADE, False, "topright")

            # 回合进度条：比数字更容易一眼判断"打到哪了"
            if mx:
                pygame.draw.rect(surf, (46, 49, 56), pygame.Rect(r.x + 130, r.y + 76, 700, 6),
                                 border_radius=3)
                w = int(700 * min(1.0, turn / mx))
                pygame.draw.rect(surf, theme.GOLD, pygame.Rect(r.x + 130, r.y + 76, max(2, w), 6),
                                 border_radius=3)
        else:
            text(surf, "空 位", (r.x + 130, r.y + 16), 21, theme.INK_DIM, True)
            tip = ("点此存入当前进度" if mode == "save" else "没有内容可读")
            text(surf, tip, (r.x + 130, r.y + 48), 14, theme.INK_DIM)

        # 战役颜色条（取自势力色，让玩家一眼认出这是哪一局的档）
        if has:
            pygame.draw.rect(surf, theme.GOLD, pygame.Rect(r.x, r.y + 10, 3, r.height - 20))


# ============================================================
# 点击
# ============================================================
def click(app, pos, lay: dict) -> bool:
    for b in lay["buttons"]:
        if b.enabled and b.rect.collidepoint(pos):
            if b.action == "back":
                app.close_slots()
            elif b.action == "slot_del":
                # 清空也要两步：删档是这个界面里唯一不可撤销的操作。
                if app.slot_confirm == ("del", b.payload):
                    app.slot_confirm = None
                    app.slot_delete(b.payload)
                else:
                    app.slot_confirm = ("del", b.payload)
                    app.say("再点一次「清空」即删除此档")
            return True

    for c in lay["cards"]:
        if not c["rect"].collidepoint(pos):
            continue
        slot, info = c["slot"], c["info"]
        if app.slotmode == "save":
            if info["exists"] and app.slot_confirm != ("save", slot):
                app.slot_confirm = ("save", slot)
                app.say(f"{info['label']} 已有存档，再点一次即覆盖")
                return True
            app.slot_confirm = None
            app.slot_save(slot)
        else:
            if not info["exists"]:
                app.say(f"{info['label']} 是空的")
                return True
            app.slot_confirm = None
            app.slot_load(slot)
        return True
    return False


def key(app, e) -> None:
    if e.key == pygame.K_ESCAPE:
        app.close_slots()
        return
    # 数字键 1~5 直接选槽：键盘玩家不用挪鼠标
    if pygame.K_1 <= e.key <= pygame.K_5:
        idx = e.key - pygame.K_1
        if idx < len(app.slot_list):
            info = app.slot_list[idx]
            if app.slotmode == "save":
                app.slot_save(info["slot"])
            elif info["exists"]:
                app.slot_load(info["slot"])
            else:
                app.say(f"{info['label']} 是空的")
