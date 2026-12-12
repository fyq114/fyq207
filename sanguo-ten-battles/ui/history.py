"""
战史（通关之后的那一屏）：完整讲一遍这一仗到底怎么打的，以及你当时怎么选的。

为什么和"结算弹窗"分开、单独占一屏：
  结算弹窗要同时放胜负、理由、兵力、粮道、评分、史实对照、按钮 ——
  780 宽的弹窗塞不下八成，最后一定是挤成一团小字。
  而"完整历史故事"是玩家真的会逐段读的东西，它需要整屏的宽度与安静。

为什么分页而不是滚动：
  滚动条在 pygame 里要自己实现命中、拖拽、滚轮，还要处理"内容不满一屏"的情况，
  出错的地方多。分页只有"上一页/下一页"，而且章节本身就是天然的页。
  八章分三页，加一页战后之论，四页读完。

为什么左边固定是"你的决断"、右边才是史实：
  这是这一屏唯一能同时回答两个问题的地方：
    · 历史上发生了什么（右）
    · 你当时选了什么、和史书差在哪（左）
  左右对照着看，比读完故事再回去翻复盘印象深得多。
"""

from __future__ import annotations

import pygame

from ui import theme
from ui.widgets import Button, panel, para, text, wrap

W, H = 1280, 800

LEFT = pygame.Rect(36, 130, 424, 578)
RIGHT = pygame.Rect(480, 130, 764, 578)

BTN_Y = 726
CHUNK = 3                    # 每页放几章


def build_pages(h: dict) -> list:
    """
    分页。最后一页若没排满（不足 CHUNK 章），把「战后之论」并进去 ——
    否则八章 = 3/3/2，最后一页只有两章、下半屏空着，看起来像漏画了。
    """
    chs = list(h.get("chapters") or [])
    pages = [chs[i:i + CHUNK] for i in range(0, len(chs), CHUNK)]
    am = h.get("aftermath")
    if am:
        if pages and len(pages[-1]) < CHUNK:
            pages[-1] = pages[-1] + [{"aftermath": am}]
        else:
            pages.append([{"aftermath": am}])
    return pages or [[]]


def layout(app) -> dict:
    h = app.history_view or {}
    pages = build_pages(h)
    page = max(0, min(int(getattr(app, "history_page", 0) or 0), len(pages) - 1))

    btns = [
        Button((480, BTN_Y, 120, 44), "上 一 页", "hist_prev", enabled=page > 0),
        Button((612, BTN_Y, 120, 44), "下 一 页", "hist_next",
               enabled=page < len(pages) - 1),
        Button((880, BTN_Y, 180, 44), "返回结算", "hist_back"),
        Button((1072, BTN_Y, 172, 44), "再战一场", "restart", variant="primary"),
    ]
    return {"buttons": btns, "page": page, "pages": pages,
            "left": LEFT, "right": RIGHT}


def draw(surf, app, lay: dict):
    surf.fill(theme.BG)
    h = app.history_view or {}
    pages = lay["pages"]
    page = lay["page"]

    # ---------- 头部 ----------
    text(surf, f"{app.snap.get('campaign', '')}", (36, 26), 15, theme.GOLD, True)
    text(surf, h.get("title") or "战 史", (36, 46), 32, theme.GOLD, True)
    text(surf, "战 史 与 复 盘", (1244, 56), 13, theme.INK_DIM, True, "topright")

    lead = h.get("lead") or ""
    if lead:
        # 只说两行。第三行会压到下面的面板上 —— 而"引言被面板盖住一行"
        # 这种错不会报错，只是玩家读到的句子突然断在半截。
        lines = wrap(lead, 14, 1180)
        if len(lines) > 2:
            lines = lines[:2]
            lines[-1] = lines[-1][:-1] + "…"      # 截断要说一声，别让句子无声地断掉
        for i, ln in enumerate(lines):
            text(surf, ln, (36, 88 + i * 20), 14, theme.INK_DIM)

    _draw_left(surf, app, lay)
    _draw_right(surf, app, lay, pages[page])
    _draw_footer(surf, app, lay)

    pos = pygame.mouse.get_pos()
    for b in lay["buttons"]:
        b.draw(surf, pos)


# ---------- 左：你的决断 ----------
def _draw_left(surf, app, lay):
    r = lay["left"]
    panel(surf, r)
    text(surf, "你 的 决 断", (r.x + 18, r.y + 12), 14, theme.INK_DIM, True)
    text(surf, "与史书逐条对照", (r.right - 18, r.y + 13), 12, theme.INK_DIM,
         False, "topright")

    review = app.review_rows or []
    # 每条决断占多高，要按条数算。官渡 6 条、每条 80 刚好填满；
    # 赤壁 8 条照抄 80 会溢出九十多个像素，把"本局评分"压在最后两条上。
    avail = (r.bottom - 68) - (r.y + 42)
    n = max(1, len(review))
    step = min(80, avail // n)
    compact = step < 76

    y = r.y + 42
    for it in review:
        _review_row(surf, r, y, it, compact)
        y += step

    # 成绩条：这一屏是"打完才看"的，分数放在这里正好
    ev = app.score_ev or {}
    if ev:
        by = r.bottom - 58
        pygame.draw.line(surf, theme.PANEL_LINE, (r.x + 18, by - 10),
                         (r.right - 18, by - 10), 1)
        text(surf, "本 局 评 分", (r.x + 18, by), 11, theme.INK_DIM, True)
        # 难度跟着成绩一起写。回看战史的人最想确认的就是"我这一局有多硬"，
        # 而分数本身看不出这一点（执袁绍的 99 和执曹操的 99 是两回事）。
        lv = ev.get("difficulty") or ""
        if lv:
            text(surf, f"难度 {lv}", (r.right - 18, by), 11,
                 {"易": theme.JADE, "中": theme.GOLD,
                  "难": theme.CINNABAR}.get(lv, theme.GOLD), True, "topright")
        text(surf, str(ev.get("score", 0)), (r.x + 18, by + 13), 26, theme.GOLD, True)
        text(surf, f"{ev.get('grade', '')} 级", (r.x + 58, by + 21), 13, theme.GOLD, True)
        cmt = ev.get("comment", "")
        text(surf, cmt if len(cmt) <= 22 else cmt[:21] + "…",
             (r.x + 112, by + 21), 11, theme.INK_DIM)


def _review_row(surf, r, y, it, compact: bool = False):
    faithful = bool(it.get("faithful")) and not it.get("missed")
    if it.get("future"):
        tag, col = "未及此节", theme.INK_DIM
    elif it.get("missed"):
        tag, col = "未决", (188, 120, 110)
    elif faithful:
        tag, col = "与史书同", theme.JADE
    else:
        tag, col = "另辟", (198, 132, 116)

    text(surf, it.get("title", ""), (r.x + 18, y), 14, theme.INK, True)
    text(surf, tag, (r.right - 18, y + 1), 12, col, False, "topright")

    yours = it.get("yours", "")
    hist = it.get("history") or ""
    if compact:
        # 八条决断挤在一栏里，只能讲重点：标题 / 你选的 / （与史不同时）史书作的。
        # 与史书相同时不再重复一遍"史书作 xxx" —— 两行字一模一样，
        # 玩家读到的不是对照，是废话；标签已经写着「与史书同」了。
        text(surf, "你的", (r.x + 18, y + 21), 11, theme.INK_DIM)
        y1 = yours if len(yours) <= 23 else yours[:22] + "…"
        text(surf, y1, (r.x + 52, y + 19), 13, theme.INK)
        if hist and not faithful:
            text(surf, "史书", (r.x + 18, y + 40), 11, theme.INK_DIM)
            h2 = hist if len(hist) <= 23 else hist[:22] + "…"
            text(surf, h2, (r.x + 52, y + 38), 11,
                 theme.INK_DIM if not it.get("future") else (104, 100, 94))
        return

    text(surf, "你的决断", (r.x + 18, y + 22), 11, theme.INK_DIM)
    for i, ln in enumerate(wrap(yours, 13, r.width - 96)):
        if i >= 2:                     # 抉择名太长就截断，不能让它吃掉史书那一行
            break
        text(surf, ln, (r.x + 82, y + 21 + i * 18), 13, theme.INK)

    if hist:
        text(surf, "史书作", (r.x + 18, y + 58), 11, theme.INK_DIM)
        h2 = hist if len(hist) <= 18 else hist[:17] + "…"
        text(surf, h2, (r.x + 82, y + 57), 12,
             theme.INK_DIM if not it.get("future") else (104, 100, 94))


# ---------- 右：史实 ----------
def _draw_right(surf, app, lay, page_data):
    r = lay["right"]
    panel(surf, r)

    # 一页里可能既有章节、又有战后之论（最后一页），所以逐块判断类型来画。
    items = page_data if isinstance(page_data, list) else [page_data]
    y = r.y + 20
    for i, item in enumerate(items):
        # 章节和"战后之论"都是 dict —— 不能用 isinstance 分辨（第一版就是这么错的，
        # 三块全画成了战后之论，标题印了三遍）。认键，不认类型。
        is_tail = isinstance(item, dict) and "aftermath" in item
        if is_tail:                                     # 战后之论
            text(surf, "战 后 之 论", (r.x + 24, y), 12, theme.GOLD, True)
            y = para(surf, item.get("aftermath", ""), r.x + 24, y + 26,
                     r.width - 48, 16, theme.INK, gap=8)
            text(surf, "—— 史书对这场战役的总结", (r.x + 24, y + 10), 12, theme.INK_DIM)
            y += 34
        else:
            text(surf, item.get("when", ""), (r.x + 24, y), 12, theme.GOLD, True)
            text(surf, item.get("title", ""), (r.x + 24, y + 18), 21, theme.INK, True)
            y = para(surf, item.get("text", ""), r.x + 24, y + 50, r.width - 48, 15,
                     theme.INK, gap=6)
            y += 22

        if i < len(items) - 1:
            pygame.draw.line(surf, (54, 58, 66), (r.x + 24, y - 12),
                             (r.right - 24, y - 12), 1)


def _draw_footer(surf, app, lay):
    pages = lay["pages"]
    page = lay["page"]
    total = len(pages)
    # 页码放按钮右边、不居中：中间那块被"上一页/下一页"占了，
    # 居中写"第 1 / 4 页"会被按钮直接盖住（第一版就是这样，根本看不见）。
    text(surf, f"第 {page + 1} / {total} 页", (744, BTN_Y + 14), 13, theme.INK_DIM)

    text(surf, "← → 翻页　Esc 返回结算", (36, H - 4), 11, theme.INK_DIM, False, "bottomleft")


# ---------- 输入 ----------
def click(app, pos, lay) -> bool:
    for b in lay["buttons"]:
        if b.enabled and b.rect.collidepoint(pos):
            app.do(b.action, b.payload)
            return True
    return False


def key(app, e) -> None:
    if e.key == pygame.K_ESCAPE:
        app.do("hist_back")
    elif e.key in (pygame.K_LEFT, pygame.K_a):
        app.do("hist_prev")
    elif e.key in (pygame.K_RIGHT, pygame.K_d, pygame.K_SPACE):
        app.do("hist_next")
