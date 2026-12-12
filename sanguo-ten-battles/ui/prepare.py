"""
准备界面：进游戏之前的那一屏。

为什么要有它（不只是为了好看）：
  1. 十大战役必须"能选"，而不是把官渡写死在代码里 —— 选哪一场由玩家决定
  2. 开局前得知道"我是谁、我多少兵、对方多少兵、打几回合"
     否则第一回合就被一堆数字砸晕，不知道自己在干什么
  3. 存档入口放在这里最自然：只有还没开局的时候，才需要"接着上次打"

和游戏界面共用 widgets 里的 Button/panel/text，但布局自己一套。
准备界面没有"每帧变化的战况"，所以不需要每帧取快照，只需要一份缓存的战役简报。
"""

from __future__ import annotations

from typing import Dict

import pygame

from core import scenario
from ui import theme
from ui.widgets import Button, hex_rgb, mix, panel, para, text

W, H = 1280, 800

LIST = pygame.Rect(36, 108, 556, 572)
BRIEF = pygame.Rect(616, 108, 628, 572)


def fmt_troops(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.1f}万"
    return f"{n:,}"


# ============================================================
# 战役简报（带缓存）
# ============================================================
def brief(app, meta: dict) -> dict:
    """
    取一场战役的简报。

    为什么缓存：这个界面每帧都重画，如果每帧都去 load() 一遍剧本 JSON，
    60 帧就是一秒读 60 次文件。第一次算完存起来，之后只读字典。

    为什么可玩的战役要真去 load 而不是照抄 index：
    因为 index 里的兵力数字是死的，剧本一调数值就对不上了。
    以剧本为准，玩家在准备界面看到的兵力和进游戏后看到的就永远一致。
    """
    cid = meta["id"]
    if cid in app._brief_cache:
        return app._brief_cache[cid]

    d: Dict[str, object] = {
        "id": cid,
        "name": meta.get("name", cid),
        "year": meta.get("year", 0),
        "era": meta.get("era", ""),
        "available": bool(meta.get("available")),
        "player": meta.get("player", ""),
        "clash": meta.get("clash", ""),
        "intro": meta.get("intro", ""),
        "tags": meta.get("tags", []),
        "note": meta.get("note", ""),
        "max_turn": 0,
        "beats": 0,
        "cities": 0,
    }

    if d["available"]:
        try:
            cp = scenario.load(meta["file"])
        except Exception as e:                      # 剧本写坏了也不能让准备界面崩
            d["available"] = False
            d["intro"] = f"剧本载入失败：{e}"
        else:
            play = cp.factions.get(str(cp.rules.get("玩家势力", "")))
            d.update({
                "player": play.name if play else d["player"],
                "player_color": play.color if play else "#cccccc",
                "intro": cp.intro,
                "note": cp.rules.get("史实约束", ""),
                "max_turn": cp.max_turn,
                "beats": len(cp.script.get("beats", [])),
                "cities": len(cp.cities),
                "faction_n": len(cp.factions),
                # 可选执方：界面把这一行画成可点的势力卡，点了就换一边。
                # 从 scenario.roles 取，而不是界面自己遍历 factions ——
                # 攻守定位、史书胜负、本方视角那句话都写在剧本里，界面不该猜。
                "roles": scenario.roles(cp),
                "clash": "　·　".join(
                    f"{f.name} {fmt_troops(cp.effective_troops(fid))}"
                    for fid, f in cp.factions.items()),
            })

    app._brief_cache[cid] = d
    return d


# ============================================================
# 布局
# ============================================================
def layout(app) -> dict:
    rows = []
    y = LIST.y + 46
    for i, c in enumerate(app.catalog):
        rows.append({
            "id": c["id"],
            "rect": pygame.Rect(LIST.x + 12, y, LIST.width - 24, 48),
            "index": i + 1,
            "meta": c,
        })
        y += 52

    resume_label = f"继续存档 {app.save_count}/5" if app.save_exists else "继续存档"
    btns = [
        Button((BRIEF.x + 16, BRIEF.bottom - 74, 196, 50), "开 始 战 役", "start",
               variant="primary"),
        # 存档数写进标题，不用 sub：50 高的按钮放两行会压住下边框
        Button((BRIEF.x + 222, BRIEF.bottom - 74, 176, 50), resume_label, "resume",
               enabled=app.save_exists),
        Button((BRIEF.x + 408, BRIEF.bottom - 74, 120, 50), "退 出", "quit",
               variant="warn"),
    ]

    # 执方卡：这一战的每一方都能点。点一下，准备界面右侧那一屏就换成
    # 那一方眼里的兵力、处境与开场白 —— 这是"多角度"在界面上的落点。
    roles = []
    meta = next((c for c in app.catalog if c["id"] == app.pick), None)
    if meta is not None:
        rs = brief(app, meta).get("roles") or []
        if rs:
            gap = 8
            cw = (BRIEF.width - 48 - gap * (len(rs) - 1)) / len(rs)
            for i, r in enumerate(rs):
                roles.append({
                    "faction": r["faction"],
                    "rect": pygame.Rect(int(BRIEF.x + 24 + i * (cw + gap)),
                                        BRIEF.y + 110, int(cw), 46),
                })

    return {"buttons": btns, "rows": rows, "list": LIST, "brief": BRIEF,
            "roles": roles}


# ============================================================
# 绘制
# ============================================================
def draw(surf, app, lay: dict):
    surf.fill(theme.BG)

    # 顶部：标题
    text(surf, "三 国 · 十 大 战 役", (36, 30), 32, theme.GOLD, True)
    text(surf, "以第一人称入局，按自己的判断走完一场战役 —— 史书只提供条件，不替你决定",
         (38, 70), 15, theme.INK_DIM)
    text(surf, "每一回合 = 10 天", (1244, 36), 13, theme.INK_DIM, False, "topright")

    _draw_list(surf, app, lay)
    _draw_brief(surf, app, lay)

    pos = pygame.mouse.get_pos()
    for b in lay["buttons"]:
        b.draw(surf, pos)

    text(surf, "↑ ↓ 选战役　Enter 开战　F9 读档　Esc 退出", (36, H - 42), 13, theme.INK_DIM)
    # "其余九战"这种数字必须数出来：赤壁编成之后就是八战。
    todo = sum(1 for c in app.catalog if not c.get("available"))
    text(surf, f"打完一场会留下成绩，并可读完整战史；其余 {todo} 战为目录占位，剧本数据待补",
         (1244, H - 42), 13, theme.INK_DIM, False, "topright")

def _draw_list(surf, app, lay):
    panel(surf, LIST)
    text(surf, "战 役 目 录", (LIST.x + 16, LIST.y + 12), 15, theme.INK_DIM, True)
    text(surf, f"共 {len(lay['rows'])} 战", (LIST.right - 16, LIST.y + 13), 13,
         theme.INK_DIM, False, "topright")

    pos = pygame.mouse.get_pos()
    for row in lay["rows"]:
        meta = row["meta"]
        r = row["rect"]
        picked = app.pick == row["id"]
        avail = meta["available"]
        hov = r.collidepoint(pos)

        if picked:
            fill = mix((34, 37, 44), theme.GOLD, 0.12)
        elif hov and avail:
            fill = (34, 37, 44)
        else:
            fill = (28, 31, 37)
        pygame.draw.rect(surf, fill, r, border_radius=5)
        pygame.draw.rect(surf, theme.GOLD if picked else theme.PANEL_LINE, r,
                         width=1, border_radius=5)

        # 序号：用淡色，不抢名字
        text(surf, f"{row['index']:02d}", (r.x + 12, r.y + 13), 14,
             theme.GOLD if picked else theme.INK_DIM, True)

        name_col = theme.INK if avail else (150, 146, 138)
        text(surf, meta["name"], (r.x + 46, r.y + 5), 18, name_col, picked)
        text(surf, f"{meta.get('era', '')} · {meta.get('year', '')}", (r.x + 46, r.y + 29),
             12, theme.INK_DIM)

        if not avail:
            text(surf, "待 编", (r.right - 14, r.y + 15), 13, (104, 100, 94),
                 False, "topright")
        else:
            # 原来这里写的是"可玩"——十个行里九个字都一样，等于没写。
            # 换成进度：通关过的显示最好成绩，打到一半的显示第几回合。
            st = app.campaign_badge(row["id"])
            text(surf, st["text"], (r.right - 14, r.y + 15), 13, st["col"],
                 True, "topright")


def _draw_brief(surf, app, lay):
    meta = next((c for c in app.catalog if c["id"] == app.pick), None)
    if meta is None:
        panel(surf, BRIEF)
        text(surf, "目录为空：data/campaigns/index.json 没有读到任何战役",
             (BRIEF.x + 24, BRIEF.y + 24), 15, theme.INK_DIM)
        return

    d = brief(app, meta)
    panel(surf, BRIEF)

    text(surf, d["name"], (BRIEF.x + 24, BRIEF.y + 20), 30, theme.GOLD, True)
    text(surf, f"公元 {d['year']} 年 · {d['era']}", (BRIEF.x + 26, BRIEF.y + 60),
         14, theme.INK_DIM)

    # 执方卡：这一战能执哪几方，一眼看完、一点就换。
    # 为什么把"兵力对比"做成按钮而不是一行灰字：
    #   原来看完"曹操 3.5万 · 袁绍 13.1万"只能心里叹一句，然后照剧本执曹操。
    #   现在这一行本身就是选择器 —— 你点袁绍，右边这一屏就换成袁绍眼里的
    #   官渡，连"此战之要"都会换成那一方的处境。多角度不该藏在菜单里。
    rs = d.get("roles") or []
    cur = app.role_of(d["id"], rs)
    mine = next((r for r in rs if r["faction"] == cur), None)
    y = BRIEF.y + 92
    text(surf, "执 方 —— 点 一 方，换 个 位 置", (BRIEF.x + 24, y), 13,
         theme.INK_DIM, True)
    # 当前所选这一方的难度，写在标题行右端。
    # 为什么先说难度再说立场：难度是"这一局有多硬"，立场是"你坐哪把椅子"。
    # 玩家换人时真正在权衡的是前者 —— 想看曹操视角不难，难的是扛不扛得住。
    if mine is not None and mine.get("difficulty"):
        text(surf, f"难 度 · {mine['difficulty']}",
             (BRIEF.right - 24, y), 13,
             hex_rgb(scenario.DIFFICULTY_COLOR.get(mine["difficulty"], "#c8a049")),
             True, "topright")

    pos = pygame.mouse.get_pos()
    for slot in lay.get("roles", []):
        r = next((x for x in rs if x["faction"] == slot["faction"]), None)
        if r is None:
            continue
        rect = slot["rect"]
        on = r["faction"] == cur
        hov = rect.collidepoint(pos)
        if on:
            fill = mix((34, 37, 44), theme.GOLD, 0.14)
        elif hov:
            fill = (33, 36, 43)
        else:
            fill = (28, 31, 37)
        pygame.draw.rect(surf, fill, rect, border_radius=6)
        pygame.draw.rect(surf, theme.GOLD if on else theme.PANEL_LINE, rect,
                         width=1, border_radius=6)
        # 左侧一道势力色：三方战役里，颜色比名字更快认人
        pygame.draw.rect(surf, hex_rgb(r["color"]),
                         (rect.x + 9, rect.y + 10, 4, rect.h - 20), border_radius=2)
        text(surf, r["name"], (rect.x + 21, rect.y + 5), 16,
             theme.INK if on else (196, 192, 184), on)
        if on:
            tag = "你执"
        elif mine is not None and r["bloc"] == mine["bloc"]:
            tag = "盟友"
        else:
            tag = "AI 对手"
        sub = fmt_troops(r["troops"]) + (f" · {r['stance']}" if r["stance"] else "")
        text(surf, f"{sub} · {tag}", (rect.x + 21, rect.y + 25), 11,
             theme.GOLD if on else theme.INK_DIM)
        # 难度角标：右上角一个字。
        # 卡片宽只有一百八十几（三方局），写"难度：难"会挤掉势力名 ——
        # 一个字反而更好扫：三张卡并排，一眼看到哪张是"难"。
        lv = r.get("difficulty") or ""
        if lv:
            text(surf, lv, (rect.right - 10, rect.y + 6), 12,
                 hex_rgb(scenario.DIFFICULTY_COLOR.get(lv, "#c8a049")),
                 True, "topright")

    y += 76
    pygame.draw.line(surf, theme.PANEL_LINE, (BRIEF.x + 24, y), (BRIEF.right - 24, y), 1)

    # 简介
    y = para(surf, d["intro"], BRIEF.x + 24, y + 16, BRIEF.width - 48, 16,
             theme.INK if d["available"] else theme.INK_DIM, gap=6)

    # 三行数据卡：身份 / 回合 / 规模
    y += 12
    col_w = (BRIEF.width - 64) / 3
    if d["available"]:
        items = [
            ("位 置", ((mine or {}).get("stance") or "—") + "方", theme.GOLD),
            ("回 合", f"{d['max_turn']} 回 · {d['max_turn'] * 10} 天", theme.INK),
            ("规 模", f"{d['cities']} 城 · {d['beats']} 个决断", theme.INK),
        ]
    else:
        items = [
            ("你 执", d["player"] or "未定", theme.INK_DIM),
            ("回 合", "—", theme.INK_DIM),
            ("规 模", "—", theme.INK_DIM),
        ]
    for i, (k, v, c) in enumerate(items):
        x = BRIEF.x + 24 + i * col_w
        card = pygame.Rect(int(x), int(y), int(col_w - 12), 62)
        pygame.draw.rect(surf, (29, 32, 38), card, border_radius=6)
        pygame.draw.rect(surf, theme.PANEL_LINE, card, width=1, border_radius=6)
        text(surf, k, (card.x + 12, card.y + 10), 12, theme.INK_DIM)
        text(surf, v, (card.x + 12, card.y + 30), 17, c, True)

    # 此战之要：正史视角说局势，换到对面就说"这一方眼里"的话。
    # 二者只显示一个 —— 面板就这么高，塞两段会挤掉标签与按钮。
    say = (mine or {}).get("brief") or ""
    if say and not (mine or {}).get("canonical"):
        ky, klabel, ktext, kcolor = y + 74, "换 个 位 置", say, (214, 205, 178)
    else:
        ky, klabel, ktext, kcolor = y + 74, "此 战 之 要", str(d.get("note") or ""), theme.INK
    if ktext:
        text(surf, klabel, (BRIEF.x + 24, int(ky)), 12, theme.INK_DIM, True)
        para(surf, ktext, BRIEF.x + 24, int(ky) + 20, BRIEF.width - 48, 14, kcolor, gap=4)

    # 标签
    y = BRIEF.bottom - 122
    if d["tags"]:
        x = BRIEF.x + 24
        for tag in d["tags"]:
            f = theme.font(12)
            w = f.size(tag)[0] + 20
            chip = pygame.Rect(x, int(y), w, 24)
            pygame.draw.rect(surf, (36, 34, 30), chip, border_radius=12)
            pygame.draw.rect(surf, mix((36, 34, 30), theme.GOLD, 0.45), chip,
                             width=1, border_radius=12)
            text(surf, tag, chip.center, 12, theme.GOLD, False, "center")
            x += w + 8

    if not d["available"]:
        text(surf, "此战尚未编成 —— 目录里已有位置，剧本数据待补",
             (BRIEF.x + 24, BRIEF.bottom - 88), 14, (170, 140, 120))


# ============================================================
# 输入
# ============================================================
def click(app, pos, lay: dict) -> bool:
    """返回 True 表示这次点击被准备界面吃掉了。"""
    for b in lay["buttons"]:
        if b.enabled and b.rect.collidepoint(pos):
            app.do(b.action, b.payload)
            return True
    for slot in lay.get("roles") or []:
        if slot["rect"].collidepoint(pos):
            app.set_role(app.pick, slot["faction"])
            return True
    for row in lay["rows"]:
        if row["rect"].collidepoint(pos):
            app.pick = row["id"]
            return True
    return False


def key(app, e) -> None:
    ids = [c["id"] for c in app.catalog]
    if not ids:
        if e.key == pygame.K_ESCAPE:
            app.running = False
        return

    i = ids.index(app.pick) if app.pick in ids else 0
    if e.key in (pygame.K_UP, pygame.K_w):
        app.pick = ids[(i - 1) % len(ids)]
    elif e.key in (pygame.K_DOWN, pygame.K_s):
        app.pick = ids[(i + 1) % len(ids)]
    elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
        app.do("start", app.pick)
    elif e.key == pygame.K_ESCAPE:
        app.running = False
    elif e.key == pygame.K_F9:
        app.do("resume")
