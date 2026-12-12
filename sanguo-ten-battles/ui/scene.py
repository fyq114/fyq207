"""
界面绘制与布局。

这里只有一个职责：把 app 里的状态画到屏幕上，并算出"哪些地方能点"。

关键约定：**布局（layout）和绘制（draw）用的是同一组矩形**。
  如果绘制时自己算一遍位置、点击判定时再算一遍，两边只要有一点偏差，
  就会出现"按钮看着在这里、点下去没反应、或者点空白处误触"的问题。
  这种 bug 很难查，因为画面永远是对的，错的是看不见的命中区。
"""

from __future__ import annotations

import math
from typing import Dict, List

import pygame

from ui import audio
from ui import art
from ui import fx
from ui import theme
from ui import tutorial
from ui.widgets import Button, bar, hex_rgb, mix, panel, para, text, wrap

W, H = 1280, 800

TOP = pygame.Rect(0, 0, W, 68)
MAP = pygame.Rect(20, 84, 760, 560)
LOG = pygame.Rect(20, 656, 760, 124)
SIDE = pygame.Rect(800, 84, 460, 696)

# 执方难度的配色：易用青碧、中用金、难用朱红。
# 不借用"涨红跌绿"那套股票约定 —— 这里红不是"涨"，是"这局会很疼"。
DIFF_COLOR = {"易": theme.JADE, "中": theme.GOLD, "难": theme.CINNABAR}

# 顶栏中段（回合 / 天气 / 情报）从哪儿起、退出按钮最靠左能到哪儿。
# 这三个数以前散在 layout 与 _draw_top 两处，各写一份的结果是：
# 「有斥候情报」本来就落在 (610, 40)，而「退出」按钮正好从 612 起 ——
# 情报被按钮整个盖住，只在按钮下沿露出一条字头。
# 现在两处都读 top_bar_metrics()，摆位只有一个来源。
TOP_TX = 420
QUIT_MIN_X = 700
QUIT_W = 76


def top_bar_metrics(snap) -> dict:
    """
    顶栏每一段文字的位置与「退出」按钮的横坐标，全都现算。

    为什么必须算：第二行是"一回合 = 10 天 + 天气 + 地形 + 有没有斥候情报"拼起来的，
    而天气地形是每场战役的数据 —— 官渡写"平原"、潼关写"渭南"，
    字数一变，这一行就到不了同一个位置。写死一个 612 的按钮位置，
    迟早会盖住它右边那截字；盖住了也不报错，玩家只看到"退出"压在一条怪线上。

    第一行同理：「玩家执曹操 · 易」比「玩家执孙权」多两个字，加上难度后缀
    （" · 易"），实测能一直顶到 419 —— 而回合数正好从 420 起。
    写死 420 的结果是"易"字和"第 1 / 12 回合"叠在一起，看着像两行字撞了一下。
    """
    f13, f15 = theme.font(13), theme.font(15)
    lead = f"公元 {snap['year']} 年　·　玩家执{snap['player_name']}"
    lv = (snap.get("difficulty") or {}).get("level") or ""
    lead_w = f15.size(lead)[0] + (f15.size(f" · {lv}")[0] if lv else 0)
    # 执方那一行后面至少留 22 像素，回合数才不像贴着它写。
    tx = max(TOP_TX, 188 + lead_w + 22)

    sub = f"一回合 = 10 天　{snap['weather']}　{snap['terrain']}"
    intel = "· 有斥候情报" if snap.get("has_intel") else ""
    intel_x = tx + f13.size(sub)[0] + 14
    end = intel_x + f13.size(intel)[0] if intel else tx + f13.size(sub)[0]
    return {"tx": tx, "sub": sub, "sub_x": tx, "intel": intel, "intel_x": intel_x,
            "text_end": end,
            # 退出要离"结束回合"远些（那一行是自愿退出，误触代价太大），
            # 但也不能反过头去压第二行的字。
            "quit_x": max(QUIT_MIN_X, end + 16)}



# 地图底部那条"下一步做什么"的提示条。它要占掉地图面板底下的一条，
# 所以 _map_scale 里的内框必须先把这条让出来，否则最南边的城池会被压在提示条下面
# —— 那正是"看着有座城、点上去没反应"的那类 bug。
HINT = pygame.Rect(MAP.x + 14, MAP.bottom - 44, MAP.width - 28, 32)

STATE_COLOR = {
    "发兵": theme.CINNABAR,
    "防守": theme.JADE,
    "屯田": theme.GOLD,
    "待命": theme.INK_DIM,
    "溃散": (120, 52, 48),
}

# F1 说明的正文。放在模块级常量里，是因为"排版算行数"和"绘制"两处都要用它 ——
# 各写一份的结果一定是改了一处忘了另一处，然后按钮压在第 8 条文字上。
HELP_ROWS = (
    "① 点右侧「军队」里的一行 → 选中这支部队（整行亮金框）",
    "② 只有你自己这一家能下命令；标着「AI / 同盟·AI」的部队只可查看",
    "③ 选中后点行下方的状态：发兵 / 屯田 / 防守 / 待命",
    "④ 点「发兵」后，地图上出现朱红虚线，连着的敌城就是这回合打得着的城",
    "⑤ 点那座敌城 → 确认出战（胜负由兵力、统率、士气、疲劳、城防、地形、天气共同决定）",
    "⑥ 「劫粮」：发兵状态下分轻骑去烧敌方粮道；几成把握不告诉你，看对方护粮的兵自己掂量",
    "⑦ 「屯田」产粮省粮但战力大减；「防守」最抗打；「待命」原地不动",
    "⑧ 特定回合会强制弹出「决断」，不选完不能结束回合；选「不决」＝主动放弃这件事",
    "⑨ Space 结束回合　F5 存档（5 槽）　F9 读档　ESC 退出／暂停　F1 说明",
)


def fmt_troops(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.1f}万"
    return f"{n:,}"


# ============================================================
# 布局
# ============================================================
# 城池与地图内框之间要留的余地（像素）：
#   上：城楼 + 旗在城心上方 30 像素；
#   下：城名 + 「粮 xxx」在城心下方 55 像素；
#   左右：城模型半宽 29、最长的「粮3000」半宽 20。
# 这三个数以前没有 —— 城池坐标是直接铺满整个内框的，于是最南那座城的
# 「粮120」正好骑在内框边线上：一半在框里、一半在框外，看着像被裁了一截。
# 留出余地之后，缩放比例几乎没变（省掉了原来那个"+2 格"的经验余量），
# 但每一座城的名字与粮都在框内。
MAP_PAD_TOP, MAP_PAD_BOTTOM, MAP_PAD_X = 32, 57, 34


def _map_scale(cities: List[dict]) -> dict:
    """按城池坐标算地图缩放：等比、居中，保证城池与城名都不会跑到面板外。"""
    # 上边留出面板标题，下边留出提示条 —— 城池只准画在中间这一块里。
    # 底部那条提示条高 44（HINT 贴在内框下沿），所以内框到 MAP.bottom-48 为止。
    inner = pygame.Rect(MAP.x + 22, MAP.y + 32,
                        MAP.width - 44, MAP.height - 32 - 48)
    if not cities:
        return {"inner": inner, "s": 1.0, "pos": {}}

    # 城池真正能落的范围：内框再让出"城本身与城名"的厚度。
    # 注意不能用 inflate —— 它是四边对称收缩的，上下各让 44，
    # 而这里上下要的余量不一样（上 32 放城楼，下 57 放城名与粮）。
    # 第一版用了 inflate，结果最南那座城的粮正好探出 13 像素。
    area = pygame.Rect(inner.left + MAP_PAD_X, inner.top + MAP_PAD_TOP,
                       inner.width - 2 * MAP_PAD_X,
                       inner.height - MAP_PAD_TOP - MAP_PAD_BOTTOM)
    xs = [c["x"] for c in cities]
    ys = [c["y"] for c in cities]
    dx = max(xs) - min(xs)
    dy = max(ys) - min(ys)
    sx = area.width / dx if dx else float("inf")
    sy = area.height / dy if dy else float("inf")
    s = min(sx, sy)
    if s == float("inf"):           # 所有城挤在同一个点上（不该发生）
        s = 30.0
    cx = (min(xs) + max(xs)) / 2
    cy = (min(ys) + max(ys)) / 2

    pos = {}
    for c in cities:
        pos[c["id"]] = (int(area.centerx + (c["x"] - cx) * s),
                        int(area.centery + (c["y"] - cy) * s))
    return {"inner": inner, "s": s, "pos": pos}


def _side_metrics(snap) -> dict:
    """
    侧栏的尺寸全部现算，不写死。

    官渡是两方六军；赤壁是三方六军。写死那套（势力卡 96 高、军队从 344 起）
    在赤壁会被第三张卡压住"军 队"标题 —— 而且这种错不会报错，
    只会让玩家看到两行字叠在一起。凡是"几方势力"决定的数字，都必须算。
    """
    n = len(snap["factions"])
    card_h = 96 if n <= 2 else 78
    gap = 8
    card_top = SIDE.y + 34
    cards_bottom = card_top + n * (card_h + gap)

    if n <= 2:
        # 两方沿用已经验收过的排法，不去动它
        army_title, row_h = 322, 58
    else:
        army_title = cards_bottom + 10
        row_h = 52

    army_top = army_title + 22
    rows = max(1, len(snap["armies"]))
    avail = SIDE.bottom - 12 - army_top
    # 选中行要多 34 放四个状态按钮，这段空间必须先扣掉，否则最后一行会被切掉。
    fit = (avail - 6 * (rows - 1) - 34) // rows
    row_h = max(44, min(row_h, fit))
    return {"card_top": card_top, "card_h": card_h, "card_gap": gap,
            "army_title": army_title, "army_top": army_top, "row_h": row_h,
            "compact": n > 2}


def layout(app) -> dict:
    snap = app.snap
    lay: Dict[str, object] = {"buttons": [], "army_rows": [], "city_hits": []}
    btns: List[Button] = lay["buttons"]

    over = snap["over"]
    has_beat = snap["beat"] is not None

    # ---------- 顶栏 ----------
    btns.append(Button((1114, 13, 140, 42), "结束回合", "end_turn",
                       enabled=not over, variant="primary"))
    btns.append(Button((1024, 13, 90, 42), "读档", "slots_load", enabled=True))
    # 退出单独放在左边一点，离「结束回合」远些：
    # 这两个按钮一个是"再走一旬"、一个是"这一局不打了"，隔开才不至于手滑。
    # 横向位置由 top_bar_metrics 算（见那里的注释：写死会盖住第二行的情报）。
    btns.append(Button((top_bar_metrics(snap)["quit_x"], 13, QUIT_W, 42),
                       "退出", "quit", variant="ghost"))
    btns.append(Button((924, 13, 90, 42), "存档", "slots_save", enabled=not over))
    if has_beat and not over:
        btns.append(Button((812, 13, 104, 42), "待决断 1", "open_beat",
                           variant="choice", sub=""))

    # ---------- 地图 ----------
    lay["map"] = _map_scale(snap["cities"])
    for c in snap["cities"]:
        p = lay["map"]["pos"][c["id"]]
        # 命中框跟着画出来的形状走，不再写死 52×52。
        # 城池现在是"城墙 + 城楼 + 旗"，比原来的菱形高出一截；
        # 还按菱形那 52 方格算，玩家点的就是旗子下面那块空气 ——
        # 而"看着在这里、点下去没反应"最难查，因为画面永远是对的。
        b = art.city_bbox(p[0], p[1], art.tier_of(c.get("wall", 60)),
                          c.get("terrain") or "")
        lay["city_hits"].append({"id": c["id"],
                                 "rect": b.inflate(6, 6).clip(lay["map"]["inner"])})
    # 随时能再看的操作指引入口。只写在 F1 里等于没有（玩家不会去按一个没听说过的键），
    # 所以必须有一个看得见的按钮，而且就贴在地图——"不知道怎么点"最先发生在这一块。
    # 音效开关：放在指引左边，一个字的按钮，不抢戏。
    # 用「音」不用「♪」：微软雅黑里没有 ♪（U+266A），画出来是个空心方块 ——
    # 而它正好在按钮上，玩家会以为"这个按钮坏了"。字库里有的字才画得出字。
    _snd = "音 开" if getattr(app, "sound_on", True) else "音 关"
    btns.append(Button((MAP.right - 214, MAP.y + 6, 70, 24), _snd, "sound_toggle",
                       variant="ghost"))
    btns.append(Button((MAP.right - 136, MAP.y + 6, 120, 24), "? 操作指引", "help",
                       size=13))

    # ---------- 侧栏军队行 ----------
    m = _side_metrics(snap)
    y = m["army_top"]
    for a in snap["armies"]:
        rh = m["row_h"] + (34 if app.selected == a["id"] else 0)
        row = pygame.Rect(SIDE.x + 12, y, SIDE.width - 24, rh)
        lay["army_rows"].append({"id": a["id"], "rect": row, "base_h": m["row_h"]})
        # 只有自己这一家的部队给按钮。敌军的行照样能点开（看士气、疲劳、位置），
        # 但点开之后只读 —— 这一条是"AI 接管"在界面上的落点：
        # 若还留着按钮，玩家会以为自己能替袁绍下命令，点了没反应又以为是 bug。
        if app.selected == a["id"] and a.get("mine", True):
            acts = ("发兵", "屯田", "防守", "待命", "劫粮")
            bw = (row.width - 20 - 6 * (len(acts) - 1)) // len(acts)
            for i, st in enumerate(acts):
                r = pygame.Rect(row.x + 10 + i * (bw + 6), row.bottom - 34, bw, 28)
                btns.append(Button(
                    r, st,
                    "raid" if st == "劫粮" else "set_state",
                    a["id"] if st == "劫粮" else (a["id"], st),
                    variant="warn" if st == "劫粮" else "ghost",
                    # 劫粮另有两个条件（够不够得着、分不分得出轻骑），
                    # 这里只拦最明显的一种，其余的点了会给一句人话说明原因。
                    enabled=(a["state"] != "溃散"
                             and (st != "劫粮" or a["state"] == "发兵"))))
        y += rh + 6

    # ---------- 弹窗 ----------
    lay["modal"] = None
    if app.modal:
        lay["modal"] = _layout_modal(app, btns)

    return lay


def _layout_modal(app, btns: List[Button]) -> dict:
    m = app.modal
    kind = m["kind"]

    if kind == "tutorial":
        # 引导卡自己管布局（三页、示意图、翻页按钮），scene 只管把它挂进这一层。
        return tutorial.layout(app, btns)

    if kind == "beat":
        b = app.snap["beat"] or {"title": "", "text": "", "options": []}
        w = 760
        lines = wrap(b["text"], 18, w - 72)
        opts = b["options"]
        h = 96 + len(lines) * 27 + 34 + len(opts) * 70 + 66
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (640, 400)

        y = rect.y + 96 + len(lines) * 27 + 34
        for o in opts:
            # 这里刻意不带任何"史实/★"标记：玩家该按局势判断，不该照着答案点。
            # 数据层也已经不把 historical 传过来了（story.option_view(with_history=False)），
            # 所以就算以后有人想加图标，也拿不到那个字段。
            sub = "" if o["available"] else (o["why"] or "条件不足")
            btns.append(Button((rect.x + 36, y, w - 72, 60), o["label"], "choose", o["id"],
                               enabled=o["available"], variant="choice", sub=sub))
            y += 70

        # 只有这一个出口。原先右边还并着一个「稍后再议」，两个按钮挨在一起，
        # 一个"这次不做（作废）"、一个"过一会儿再做（保留）"，字面上像近义词，
        # 玩家得读完括号才知道差别；而点「稍后再议」之后，一结束回合它又弹回来问一遍
        # —— 同一件事问两次，等于把犹豫当成了错误。
        # 想晚点做按 ESC 就行：_close_modal 里走的是同一条路（不拦结束回合、
        # 那一轮不再自动弹），右上「待决断」也随时能重新打开。
        btns.append(Button((rect.centerx - 120, rect.bottom - 54, 240, 38),
                           "不决（此事遂废）", "skip", variant="warn"))
        return {"kind": kind, "rect": rect, "lines": lines, "beat": b}

    if kind in ("report", "battle"):
        w = 700
        lines = m["lines"]
        shown = lines[:13]
        # 小标题（"── 突发事件 ──"）上下各留一点空，否则三段挤成一坨，
        # 分段就白分了。高度要把它算进去，不然最后一行会被切掉。
        n_head = sum(1 for x in shown if x.startswith("──"))
        h = 80 + len(shown) * 25 + n_head * 6 + (26 if len(lines) > 13 else 0) + 74
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (640, 400)
        btns.append(Button((rect.centerx - 70, rect.bottom - 56, 140, 38),
                           "继 续", "close_modal", variant="primary"))
        return {"kind": kind, "rect": rect, "lines": shown,
                "more": max(0, len(lines) - 13), "title": m.get("title", "")}

    if kind == "confirm_attack":
        rect = pygame.Rect(0, 0, 560, 236)
        rect.center = (640, 400)
        btns.append(Button((rect.centerx - 190, rect.bottom - 60, 170, 42),
                           "出 战", "attack_go", variant="primary"))
        btns.append(Button((rect.centerx + 20, rect.bottom - 60, 170, 42),
                           "取 消", "close_modal"))
        return {"kind": kind, "rect": rect, "text": m["text"],
                "detail": m.get("detail", "")}

    if kind == "raid":
        ts = m.get("targets") or []
        w = 640
        h = 122 + max(1, len(ts)) * 62 + 64
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (640, 400)
        y = rect.y + 108
        for t in ts:
            btns.append(Button((rect.right - 136, y, 100, 44), "劫 其 粮",
                               "raid_go", t["faction"], variant="warn"))
            y += 62
        btns.append(Button((rect.centerx - 70, rect.bottom - 54, 140, 38),
                           "再 想 想", "close_modal"))
        return {"kind": kind, "rect": rect, "targets": ts,
                "army": m.get("army") or {}}

    if kind == "omen":
        # 突发事件：这一旬的意外，**在结算之前**先报。
        # 版面刻意比结算面板窄、比它"重"（深色底、朱红边）：
        # 玩家要能一眼分清"这是还没发生、等你按继续的事"，
        # 而不是"这是已经发生、给你看的战报"。
        plans = m.get("plans") or []
        w = 660
        body = []
        for p in plans:
            lines = []
            for ln in p.get("lines") or []:
                lines += wrap(ln, 16, w - 96)
            body.append({"p": p, "lines": lines})
        nlines = sum(len(b["lines"]) for b in body)
        # 每条 = 色标标题 40 + 正文 24/行；顶部标题区 100；底部按钮 76。
        # 这个数要和 _draw_modal 里的 y 递进对齐，否则最后一行会被按钮压住。
        h = 100 + len(body) * 40 + nlines * 24 + 76
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (640, 400)
        if rect.top < 20:
            rect.top = 20
        btns.append(Button((rect.centerx - 92, rect.bottom - 58, 184, 42),
                           "知 道 了 · 继 续", "omen_go", variant="primary"))
        return {"kind": kind, "rect": rect, "body": body,
                "turn": m.get("turn", app.snap.get("turn", 0))}

    if kind == "over":
        ev = m.get("score") or {}
        items = ev.get("items") or []
        stats = m.get("stats", [])
        w = 820
        # 高度要按内容算：有的局 12 回合打完（理由短），有的第 9 回合就崩了；
        # 分项固定 5 条，但点评/最短板那句不一定有。
        rlines = wrap(m.get("reason", ""), 16, w - 88)
        h = 62 + len(rlines) * 24 + 8 + len(stats) * 21 + 16
        if ev:
            h += 30 + 62 + 24 + len(items) * 24 + (24 if ev.get("tip") else 0)
        h += 82
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (640, 400)
        if rect.top < 16:
            rect.top = 16

        by = rect.bottom - 60
        btns.append(Button((rect.x + 40, by, 196, 44), "战 史 与 复 盘",
                           "open_history", variant="primary"))
        btns.append(Button((rect.x + 246, by, 178, 44), "再 战 一 场", "restart"))
        btns.append(Button((rect.x + 434, by, 178, 44), "战 役 列 表", "menu"))
        btns.append(Button((rect.x + 622, by, 158, 44), "退 出", "quit", variant="warn"))
        return {"kind": kind, "rect": rect, "items": items,
                "winner": m.get("winner", ""), "reason": m.get("reason", ""),
                "stats": stats, "score": ev}

    if kind == "quit":
        # 退出确认：这一屏只有三句话和三颗按钮，所以版面必须小、必须快读。
        # 存一次盘的代价（几秒）远小于重打几回合（十分钟），
        # 所以「存档并退出」是主按钮，摆在最左、用主色。
        w = 680
        lines = wrap(m.get("text", ""), 16, w - 72)
        note = wrap(m.get("note", ""), 13, w - 72)
        h = 118 + len(lines) * 26 + len(note) * 20 + 76
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (640, 400)
        bw, gap = 176, 14
        x0 = rect.centerx - (bw * 3 + gap * 2) // 2
        by = rect.bottom - 60
        btns.append(Button((x0, by, bw, 42), "存 档 并 退 出", "quit_save",
                           variant="primary"))
        btns.append(Button((x0 + bw + gap, by, bw, 42), "直 接 退 出", "quit_now",
                           variant="warn"))
        btns.append(Button((x0 + (bw + gap) * 2, by, bw, 42), "再 打 一 会",
                           "close_modal"))
        return {"kind": kind, "rect": rect, "lines": lines, "note": note,
                "slot": m.get("slot", "slot1")}

    if kind == "help":
        w = 720
        blocks = [wrap(r, 15, w - 72) for r in HELP_ROWS]
        nlines = sum(len(b) for b in blocks)
        h = 84 + nlines * 21 + (len(blocks) - 1) * 10 + 70
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (640, 400)
        if rect.top < 20:
            rect.top = 20
        btns.append(Button((rect.centerx - 70, rect.bottom - 56, 140, 38),
                           "知 道 了", "close_modal", variant="primary"))
        return {"kind": kind, "rect": rect, "blocks": blocks}

    return {"kind": kind, "rect": pygame.Rect(0, 0, 0, 0)}


# ============================================================
# 绘制
# ============================================================
def draw(surf, app, lay: dict):
    surf.fill(theme.BG)
    _draw_top(surf, app, lay)
    _draw_map(surf, app, lay)
    _draw_hint(surf, app)
    _draw_log(surf, app)
    _draw_side(surf, app, lay)

    if lay.get("modal"):
        _draw_modal(surf, app, lay)
    _draw_toast(surf, app)


def top_texts(snap) -> List[dict]:
    """
    顶栏这一行行字：文本、位置、字号、颜色，一处算清楚。

    绘制与自检读同一份 —— 以前是绘制时各写一段、自检时再照抄一段，
    抄漏一个坐标就会出现"自检验着没问题、图上其实叠着"。
    """
    f15 = theme.font(15)
    tm = top_bar_metrics(snap)
    lead = f"公元 {snap['year']} 年　·　玩家执{snap['player_name']}"
    out = [{"text": lead, "pos": (188, 24), "size": 15, "color": theme.INK_DIM,
            "bold": False}]
    lv = (snap.get("difficulty") or {}).get("level") or ""
    if lv:
        out.append({"text": f" · {lv}",
                    "pos": (188 + f15.size(lead)[0], 24), "size": 15,
                    "color": DIFF_COLOR.get(lv, theme.GOLD), "bold": True})
    out.append({"text": f"第 {snap['turn']} / {snap['max_turn']} 回合",
                "pos": (tm["tx"], 12), "size": 19, "color": theme.INK, "bold": True})
    out.append({"text": tm["sub"], "pos": (tm["sub_x"], 40), "size": 13,
                "color": theme.INK_DIM, "bold": False})
    if tm["intel"]:
        out.append({"text": tm["intel"], "pos": (tm["intel_x"], 40), "size": 13,
                    "color": theme.JADE, "bold": False})
    return out


def top_text_rects(snap) -> List[pygame.Rect]:
    """上一步那些字占的矩形（自检用）。"""
    return [pygame.Rect(t["pos"], theme.font(t["size"], t["bold"]).size(t["text"]))
            for t in top_texts(snap)]


def _draw_top(surf, app, lay):
    snap = app.snap
    pygame.draw.rect(surf, (24, 26, 31), TOP)
    pygame.draw.line(surf, theme.PANEL_LINE, (0, TOP.bottom - 1), (W, TOP.bottom - 1), 1)
    pygame.draw.line(surf, theme.GOLD, (20, TOP.bottom - 1), (20, TOP.bottom - 1), 1)

    text(surf, snap["campaign"], (24, 12), 30, theme.GOLD, True)
    # 执方 → 难度 → 回合 / 天时 / 情报，位置全由 top_bar_metrics 算
    # （难度跟在执方后面：换人之后玩家第一眼该知道的是"这一局有多硬"）。
    for t in top_texts(snap):
        text(surf, t["text"], t["pos"], t["size"], t["color"], t["bold"])

    pos = pygame.mouse.get_pos()
    for b in lay["buttons"]:
        if b.action in ("end_turn", "slots_load", "slots_save", "open_beat", "quit"):
            b.draw(surf, pos)


# ============================================================
# 部队牌摆位
# ============================================================
# 为什么把摆位从绘制循环里拆出来：
#   以前是"四个候选、挑遮挡最少的一个"。四选一里常常没有干净的位 ——
#   于是它挑了"最不坏"的那个：压住半个「粮1600」、或者盖住另一座城的城墙。
#   画面上就是牌子和城名叠在一起：不报错、不崩，只有人眼看截图才发现。
#   拆成纯函数之后，自检才能把十场 × 每城 1~3 支部队的组合全部穷举一遍。
TAG_GAP = 10      # 同城两支牌之间的缝（横向）
TAG_ROW_GAP = 4   # 折成两排时，上下两排之间的缝
_TAG_PAD = 4      # 候选框比牌组宽出来 / 高出来的余量
_TAG_PAD_W = 8

# 摆位结果缓存。布局每帧重算一次，而摆位只跟"谁在哪座城、城名有多宽"有关 ——
# 一局之内真正变化的次数以"回合"计，不以"帧"计。没有缓存的话，
# 兜底那次全图扫描（几千个矩形）会一帧一次地跑，界面直接卡成幻灯片。
_PLACE_CACHE: Dict[tuple, Dict[str, List[pygame.Rect]]] = {}


def _layouts(n: int) -> List[tuple]:
    """
    一组牌有几种排法：单排优先，三支以上再给一个"两排"。

    为什么要两排：单排三支宽 344，两座同纬度的城各三支就必然交叠 ——
    716 宽的地图上放不下两个 344，上下让又因为是同一纬度而撞在一起。
    折成两排（2+1）宽 226、高 72，才找得到空位。
    单排永远先试，所以地图不挤时排法一个像素都不变。
    """
    plans = [[n]]
    if n >= 3:
        k = (n + 1) // 2
        rows = [k] * (n // k)
        if n % k:
            rows.append(n % k)
        plans.append(rows)
    if n >= 5:
        # 五支以上再允许"每排三支"：八支部队挤在一座城时，两排要 462 宽，
        # 地图上很难找到这么宽的一条空地，三排 344 宽才落得下。
        rows = [3] * (n // 3)
        if n % 3:
            rows.append(n % 3)
        plans.append(rows)
    out = []
    for rows in plans:
        per = max(rows)
        w = per * art.TAG_W + max(0, per - 1) * TAG_GAP + _TAG_PAD_W
        h = len(rows) * art.TAG_H + (len(rows) - 1) * TAG_ROW_GAP + 2 * _TAG_PAD
        out.append((rows, w, h))
    return out


def _cand_boxes(px: int, py: int, box_w: int, box_h: int) -> List[pygame.Rect]:
    """
    一组牌的候选位置：纵向六档 × 横向五档。

    纵向那六个数是有来历的（以 38 高的框为例）：
      py-90   城上（默认位，地图不挤时都在这儿）—— 框底停在 py-52，
              正好在城模型（顶 py-30）之上 22 像素
      py+61   城下 —— 城名与「粮 xxx」占到 py+57，再往上就压自己的城名了
      再各让 42，给"同城两三支、左右躲不开"的场合用
    横向那五档：原先只往上/下让，同城两支宽 226 的牌组摆在窄城里，
    上下三个位置全被邻城占住时就无路可走 —— 现在可以整体挪到城的左/右侧。

    顺序即优先级：先把 dx=0 的六档试完，再试左右。
    这样"不挤的地图"摆法与旧版逐像素一致，官渡赤壁的截图不会集体挪位。
    """
    above = py - 52 - box_h
    # 上下档位的间距必须跟着框高走：原来是死写 42（正好够 38 高的单排框留 4 像素缝），
    # 两排框高 72 时，"更上一档"会和上一档叠住 30 像素 —— 于是两组各三支部队
    # 同纬度的城上，无论怎么摆都有一块牌被压住。
    pitch = box_h + 6
    dys = (above, py + 61,
           above - pitch, py + 61 + pitch,
           above - 2 * pitch, py + 61 + 2 * pitch)
    dxs = (0, -(box_w // 2 + TAG_GAP), box_w // 2 + TAG_GAP,
           -(box_w + TAG_GAP), box_w + TAG_GAP)
    out = []
    for dx in dxs:
        for dy in dys:
            out.append(pygame.Rect(int(round(px + dx - box_w / 2)), dy, box_w, box_h))
    return out


def _hard_hit(r: pygame.Rect, fixed, blocked, inner) -> int:
    """
    硬冲突：压住城池文字、盖住城池模型、或者跑出地图内框。

    这些不是"扣点分"的事 —— 城池名是死信息，挪不开；城模型被盖住，
    玩家就看不出那儿有座城。沾一点都不行，所以单独算、单独判。
    """
    hit = 0
    for q in fixed:
        c = r.clip(q)
        if c.width > 0 and c.height > 0:
            hit += c.width * c.height
    for q in blocked:
        c = r.clip(q)
        if c.width > 0 and c.height > 0:
            hit += c.width * c.height
    if not inner.contains(r):
        # 出界按"越出去多少"罚，而且一像素当一百像素算：标签画到面板外，
        # 比压住一座城的名字更难接受。
        over = (max(0, inner.left - r.left) + max(0, r.right - inner.right)
                + max(0, inner.top - r.top) + max(0, r.bottom - inner.bottom))
        hit += over * 100
    return hit


def _soft_hit(r: pygame.Rect, placed) -> int:
    """软冲突：和别的牌叠在一起。牌与牌可以算面积，压一角总比压一半好。"""
    hit = 0
    for q in placed:
        c = r.clip(q)
        if c.width > 0 and c.height > 0:
            hit += 5000 + c.width * c.height
    return hit


def _scan_free(px: int, py: int, box_w: int, box_h: int,
               fixed, blocked, placed, inner):
    """
    所有候选位都硬冲突时的兜底：整块地图扫一遍，取离自己城最近的空位。

    为什么需要这一层：候选位再密也是有限的，而"每城几支部队"的组合是玩家
    打出来的 —— 街亭八支、夷陵同城三支，挤到什么程度事先算不全。
    兜底不追求好看，只保证一条：**任何情况下都不许压住城池文字**。
    放得远会靠引线接回城上，玩家读得出归属。
    """
    best = None
    step = 10
    for y in range(inner.top + 2, inner.bottom - box_h - 1, step):
        for x in range(inner.left + 2, inner.right - box_w - 1, step):
            r = pygame.Rect(x, y, box_w, box_h)
            if _hard_hit(r, fixed, blocked, inner) or _soft_hit(r, placed):
                continue
            d = (r.centerx - px) ** 2 + (r.centery - py) ** 2
            if best is None or d < best[0]:
                best = (d, r)
    return best[1] if best else None


def _split(box: pygame.Rect, rows: List[int]) -> List[pygame.Rect]:
    """把一整块候选框拆成每支部队各自的牌位。"""
    out: List[pygame.Rect] = []
    y = box.y + _TAG_PAD
    for k in rows:
        w = k * art.TAG_W + max(0, k - 1) * TAG_GAP
        x = box.centerx - w // 2
        for i in range(k):
            out.append(pygame.Rect(x + i * (art.TAG_W + TAG_GAP), y,
                                   art.TAG_W, art.TAG_H))
        y += art.TAG_H + TAG_ROW_GAP
    return out


def _place_singles(px, py, n, fixed, blocked, placed, inner):
    """
    一张一张地摆（整块摆不下时的退路）。

    什么情况下会用到：七、八支部队全压在一座城上 —— 三四排的整块有 118 像素高，
    而地图上每一横条都压着某座城的名，确实找不到这么宽这么高的一条空地。
    这时"排得整齐"要让位给"城名读得出来"：每张牌各自找最近的干净位置，
    引线照旧把它接回城上。
    """
    out: List[pygame.Rect] = []
    taken = list(placed)
    # 候选框比牌大 4 像素：两张牌挨着摆的时候，边框不会贴成一条线。
    # 返回的仍然是"牌"本身（108×34）—— 曾经直接返回了带余量的候选框，
    # 于是这几张牌被画成 116×42，比别的牌大一圈，字也撑不满。
    bw, bh = art.TAG_W + 4, art.TAG_H + 4
    for _ in range(n):
        best = None
        for r in _cand_boxes(px, py, bw, bh):
            score = (_hard_hit(r, fixed, blocked, inner), _soft_hit(r, taken))
            if best is None or score < best[0]:
                best = (score, r)
                if score == (0, 0):
                    break
        r = best[1]
        if best[0][0] or best[0][1]:
            alt = _scan_free(px, py, bw, bh, fixed, blocked, taken, inner)
            if alt is not None:
                r = alt
        taken.append(r)
        out.append(pygame.Rect(r.x + 2, r.y + 2, art.TAG_W, art.TAG_H))
    return out


def place_tags(groups, fixed, blocked, inner) -> Dict[str, List[pygame.Rect]]:
    """
    groups: [(城 id, 城心 x, 城心 y, [部队...]), ...]
    返回  {城 id: [每支部队一个矩形]}（顺序与传入的部队顺序一致）

    两条规矩：
      · 城池文字与城模型是硬约束，一条都不许碰；
      · 牌与牌之间不许叠。真的无解时才退一步（只可能发生在几百像素的挤法里），
        也仍然守住第一条 —— 宁可两块牌挨着，也不能让城名少一个字。
    """
    # 缓存键用数字元组：pygame.Rect 不可哈希（它要能随时被改），
    # 直接塞进 key 会 TypeError —— 而这个错只在缓存第一次写的时候才炸。
    key = (inner.size,
           tuple((q.x, q.y, q.w, q.h) for q in fixed),
           tuple((q.x, q.y, q.w, q.h) for q in blocked),
           tuple((cid, len(armies), tuple(a["id"] for a in armies))
                 for cid, _px, _py, armies in groups))
    hit = _PLACE_CACHE.get(key)
    if hit is not None:
        return hit

    placed: List[pygame.Rect] = []
    boxes: Dict[str, List[pygame.Rect]] = {}
    # 先摆人多的那组：三支一排宽 344，它挑剩下的才是单支的活路。
    # 反过来（先来先占）会让三支部队绕开一堆单支，最后无处可去。
    order = sorted(groups, key=lambda g: (-len(g[3]), g[2], g[1]))
    for cid, px, py, armies in order:
        best = None
        for rows, box_w, box_h in _layouts(len(armies)):
            # 折成两排要略贵一点：能一行排开就别折 —— 单排读起来更快。
            rank = 0 if len(rows) == 1 else 1
            for r in _cand_boxes(px, py, box_w, box_h):
                score = (_hard_hit(r, fixed, blocked, inner),
                         _soft_hit(r, placed), rank)
                if best is None or score < best[0]:
                    best = (score, rows, r)
                    if score == (0, 0, 0):
                        break
            if best[0][0] == 0 and best[0][1] == 0:
                break               # 这一档已经摆干净了，别再折腾造型
        score, rows, r = best
        if (score[0] or score[1]) and len(armies) > 1:
            # 整块找不到干净位置（七八支部队挤一城那种极端）→ 拆成单张各摆各的。
            # 一排牌排得好看是次要的，城名读不出来才是硬伤。
            single = _place_singles(px, py, len(armies), fixed, blocked, placed, inner)
            if all(not _hard_hit(q, fixed, blocked, inner) for q in single):
                boxes[cid] = single
                placed.extend(single)
                continue
        if score[0] or score[1]:
            # 候选位里没有干净的了（压着字、压着城、或者和别的牌叠着）——
            # 整块地图扫一遍，找一个真正干净的位置。
            # 注意条件是"硬冲突 **或** 软冲突"：只看硬冲突的话，
            # 两块牌叠在一起（soft）也会被当成可接受，于是又回到老样子。
            box_w = max(rows) * art.TAG_W + max(0, max(rows) - 1) * TAG_GAP + _TAG_PAD_W
            box_h = len(rows) * art.TAG_H + (len(rows) - 1) * TAG_ROW_GAP + 2 * _TAG_PAD
            alt = _scan_free(px, py, box_w, box_h, fixed, blocked, placed, inner)
            if alt is not None:
                r = alt
        placed.append(r)
        boxes[cid] = _split(r, rows)

    if len(_PLACE_CACHE) > 6:
        _PLACE_CACHE.pop(next(iter(_PLACE_CACHE)))
    _PLACE_CACHE[key] = boxes
    return boxes


def _draw_map(surf, app, lay):
    snap = app.snap
    panel(surf, MAP)
    text(surf, "战 场 形 势 图", (MAP.x + 18, MAP.y + 12), 15, theme.INK_DIM, True)

    mp = lay["map"]
    inner = mp["inner"]
    colors = {f["id"]: hex_rgb(f["color"]) for f in snap["factions"]}

    # 地形底图：山脊 / 河道 / 田垄，按这一场的战场名与城池地形定，画一次存一张。
    # 以前这里是一层方格 —— 方格只说明"这是一张图"，不说明"这是哪儿"。
    # 赤壁和街亭在同一层方格上，玩家就只能靠城名猜自己在打什么仗。
    surf.blit(art.ground(inner, snap["campaign"], snap["terrain"],
                         snap["cities"], mp["pos"]), inner.topleft)
    pygame.draw.rect(surf, theme.PANEL_LINE, inner, 1)

    # 天气画在城池下面：雨丝挡住"粮 1200"这种数字比没有雨更难受，
    # 而雨在城"之后"（远处）本来也是对的。
    now = pygame.time.get_ticks()
    fx.WEATHER.draw(surf, mp, snap["weather"], now)

    by_id = {c["id"]: c for c in snap["cities"]}
    reach = app.reach_set()

    # 选中部队 -> 画可达箭头
    sel = app.selected_army()
    if sel and sel["location_id"] in mp["pos"]:
        p0 = mp["pos"][sel["location_id"]]
        for cid in reach:
            p1 = mp["pos"][cid]
            _dashed_line(surf, theme.CINNABAR, p0, p1)

    # 城池
    #
    # 城池名字和"粮 xxx"占的这块地方要先登记下来。赤壁有八座城、六支部队，
    # 比官渡密一倍：部队牌固定画在城上方 56 像素，就会压住上一座城的名字
    # （江陵的"粮1600"被夏口的部队牌盖住）。所以这里先把城池文字当成占位，
    # 下面的部队牌再挑一个不撞的位置。
    f_name = theme.font(15, True)
    f_sub = theme.font(12)
    # 两条硬约束，分开收：
    #   fixed   城名与「粮 xxx」—— 死信息，挪不开，一个像素都不许压；
    #   blocked 城池模型（含旗）—— 盖住了玩家就看不出那儿有座城。
    # 以前只登记了 fixed，于是"牌子正好盖在自己城的墙上、只露出旗尖"
    # 这种情况一直没人发现（玩家截图里那座城看起来只剩一根旗杆）。
    fixed: List[pygame.Rect] = []
    blocked: List[pygame.Rect] = []

    for c in snap["cities"]:
        p = mp["pos"][c["id"]]
        col = colors.get(c["owner"], theme.INK_DIM)
        d = 17
        # 城：城墙 + 城齿 + 门洞 + 城楼 + 势力旗（关/水/原 各有各的长法）。
        # 城防越高，画得越大 —— 墙有多厚是这一仗最该一眼看到的信息之一。
        bbox = art.city_bbox(p[0], p[1], art.tier_of(c.get("wall", 60)),
                             c.get("terrain") or "")
        art.city(surf, p[0], p[1], art.tier_of(c.get("wall", 60)), col,
                 c.get("terrain") or "", c["id"] in reach, now, bool(c.get("water")))
        blocked.append(bbox)

        name_col = theme.INK if c["owner"] == snap["player"] else (206, 198, 186)
        art.label(surf, c["name"], (p[0], p[1] + d + 4), 15, name_col, True, "midtop")
        sub = f"粮{c['store']}" if c["store"] > 0 else ""
        bw = max(f_name.size(c["name"])[0], f_sub.size(sub)[0] if sub else 0) + 8
        # 内缩 3 像素：bw 是"文字宽 + 8"，两侧各留了 4 像素空白。
        # 不内缩的话，标签贴着城名走过会算出"1 像素重叠"，把候选位白白挤走一格。
        fixed.append(pygame.Rect(p[0] - bw // 2 + 3, p[1] + d + 2, bw - 6, 38))
        if sub:
            art.label(surf, sub, (p[0], p[1] + d + 22), 12, theme.GOLD, False, "midtop")

    # 部队
    groups: List[tuple] = []
    seen_city: Dict[str, List[dict]] = {}
    for a in snap["armies"]:
        seen_city.setdefault(a["location_id"], []).append(a)
    for cid, armies in seen_city.items():
        if cid not in mp["pos"]:
            continue
        px, py = mp["pos"][cid]
        groups.append((cid, px, py, armies))

    # 摆位由 place_tags 统一决定（见那里的注释）。这里只管照着画。
    boxes = place_tags(groups, fixed, blocked, inner)

    for cid, armies in seen_city.items():
        if cid not in mp["pos"]:
            continue
        px, py = mp["pos"][cid]
        rects = boxes[cid]
        # 整组（单排就是一条，两排就是一块）的外框，引线和"离城多远"都按它算。
        bbox = rects[0].unionall(rects[1:]) if len(rects) > 1 else rects[0]

        # 引线：标签被挤到离城较远的地方时，一条细线把它接回城上。
        # 为什么需要：八座城的地图上，部队标签常常被顶到半空，
        # 玩家会以为"庞德在潼关"，其实他在渭南 —— 这种错不会报错，
        # 只会让人做出错误的判断。线不用粗，能指明归属就够。
        #
        # 但"就在城正上/正下方、离得不远"时不画：那条线从牌顶拉到城心，
        # 正好竖着穿过"城名"和「粮 xxx」，像一道划痕把字劈开。
        # 放远了（中间隔着别的城）就必须画，否则牌子会被读成下面那座城的；
        # 这时线头落到城侧的空白处（px±26），免得又从字上划过去。
        dx = bbox.centerx - px
        anchor_y = bbox.bottom if bbox.bottom <= py else bbox.top
        edge_y = py - 17 if anchor_y <= py else py + 17
        near = abs(dx) < 10 and abs(anchor_y - edge_y) <= 60
        if not near and abs(anchor_y - edge_y) > 10:
            end_x = px if abs(dx) >= 10 else px + (26 if px < W // 2 else -26)
            pygame.draw.line(surf, (86, 90, 100),
                             (int(bbox.centerx), int(anchor_y)),
                             (int(end_x), int(edge_y)), 1)

        for a, r0 in zip(armies, rects):
            r = r0.copy()
            # 记下真实画出来的框：自检要拿它验"标签之间不重叠、不压城名"。
            # 上一版只验了侧栏行和城池标记，图上那一层谁也没验过 ——
            # 于是夷陵这种"同城三支 + 邻近一城"的排法要靠人眼看截图才发现。
            lay.setdefault("army_tags", []).append({"id": a["id"], "rect": r.copy()})
            col = colors.get(a["faction"], theme.INK_DIM)
            sel_me = app.selected == a["id"]
            # 牌：木牌 + 左侧军旗与小营（见 art.camp）。旗的摆幅每帧都在变，
            # 于是这张图"活着"——以前满屏方块一动不动，看着像表格。
            art.tag_card(surf, r, col, a["state"], sel_me, now)
            # 两行字的位置与字号都由 art.tag_text 决定（见那里的注释）。
            # 摆法的道理在 art 里，不在绘制循环里 —— 这样 check_art 能拿它单独量。
            art.tag_text(surf, r, a["name"],
                         f"{fmt_troops(a['troops'])} · {a['state']}",
                         STATE_COLOR.get(a["state"], theme.INK_DIM))

    # 动画压在最上层（但仍在地图内框里）：交战的火星、城破的闪光
    # 只活一两秒，盖住部队标签一下是应该的 —— 那正是玩家要看的。
    fx.FX.update(now)
    fx.FX.draw(surf, mp, now)

    pos = pygame.mouse.get_pos()
    for b in lay["buttons"]:
        if b.action in ("help", "sound_toggle"):
            b.draw(surf, pos)


# ============================================================
# 常驻提示：现在该点哪儿
# ============================================================
def next_hint(app) -> dict:
    """
    按当前局面给一句"下一步做什么"。

    为什么光有说明书不够：
      说明书解决的是"这些东西是什么"，解决不了"我现在该点哪"。
      玩家卡住的地方永远是同一个：选中了部队、状态还是「待命」，
      于是点城没反应，以为点错了地方 —— 其实少点了一个「发兵」。
      所以这条提示必须跟着操作变，而不是一份静态清单。

    返回 (序号, 一句话, 颜色)。序号用 1/2/3/4 对应「一回合四步」，
    这样提示条和引导卡的第二页是同一套编号，不用再学一遍。
    """
    snap = app.snap

    if snap.get("over"):
        return {"step": "终", "col": theme.GOLD,
                "text": "战役已终 —— 结算里有史实对照，可「再战一场」或回列表换一场"}

    if snap.get("beat") is not None:
        return {"step": "!", "col": theme.GOLD,
                "text": "本回合有「决断」未做 —— 先决断（或选「不决」），才能结束回合"}

    sel = app.selected_army()
    if sel is None:
        return {"step": "1", "col": theme.INK,
                "text": "点右侧「军队」里的一行，选中一支部队（整行会亮金框）"}

    if not sel.get("mine", True):
        return {"step": "阅", "col": theme.INK_DIM,
                "text": (f"{sel['name']} 由{sel['faction_name']}自行调度 —— "
                         f"这一行只能看，命令不归你下")}

    if getattr(app, "acted_turn", -1) == snap.get("turn"):
        return {"step": "4", "col": theme.JADE,
                "text": "本回合已用兵 —— 按 Space 或点右上「结束回合」，推进这 10 天"}

    if sel["state"] == "溃散":
        return {"step": "!", "col": theme.CINNABAR,
                "text": f"{sel['name']} 已溃散，不能再指挥 —— 换一支部队吧"}

    if sel["state"] != "发兵":
        return {"step": "2", "col": theme.GOLD,
                "text": f"{sel['name']} 现在是「{sel['state']}」—— 点「发兵」才攻得动城"}

    if not app.reach_set():
        return {"step": "2", "col": theme.CINNABAR,
                "text": f"{sel['name']} 周围没有可攻的敌城 —— 结束回合让它推进，或改守"}

    return {"step": "3", "col": theme.JADE,
            "text": "点地图上金框圈住的敌城（有朱红虚线连着）→ 确认出战"}


def _draw_hint(surf, app):
    h = next_hint(app)
    r = HINT
    c = h["col"]
    pygame.draw.rect(surf, (30, 33, 39), r, border_radius=6)
    pygame.draw.rect(surf, mix(theme.PANEL_LINE, c, 0.55), r, width=1, border_radius=6)

    chip = pygame.Rect(r.x + 5, r.y + 5, 26, 22)
    pygame.draw.rect(surf, mix((24, 26, 31), c, 0.22), chip, border_radius=4)
    text(surf, h["step"], chip.center, 12, c, True, "center")

    # 朱红在墨底上偏暗，和正文色混一点才读得清（纯朱红只适合画线，不适合当字）
    text(surf, h["text"], (r.x + 40, r.y + 7), 14, mix(c, theme.INK, 0.32))


def _dashed_line(surf, color, p0, p1, dash=7, gap=5, width=1):
    x0, y0 = p0
    x1, y1 = p1
    dist = math.hypot(x1 - x0, y1 - y0)
    if dist < 1:
        return
    ux, uy = (x1 - x0) / dist, (y1 - y0) / dist
    t = 0.0
    while t < dist:
        a = (x0 + ux * t, y0 + uy * t)
        b = (x0 + ux * min(t + dash, dist), y0 + uy * min(t + dash, dist))
        pygame.draw.line(surf, color, a, b, width)
        t += dash + gap


def _draw_log(surf, app):
    panel(surf, LOG)
    text(surf, "战 报", (LOG.x + 16, LOG.y + 8), 14, theme.INK_DIM, True)
    text(surf, "Space 结束回合　F5 存档　F9 读档　F1 说明　ESC 退出",
         (LOG.right - 16, LOG.y + 9), 12, theme.INK_DIM, False, "topright")

    lines = app.snap["log"][-5:]
    if not lines:
        text(surf, "（尚无战报）", (LOG.x + 70, LOG.y + 8), 13, theme.INK_DIM)
        return
    y = LOG.y + 30
    for ln in lines:
        col = theme.INK_DIM
        if "溃散" in ln or "败" in ln or "破" in ln or "断粮" in ln:
            col = (208, 132, 120)
        elif "胜" in ln or "得" in ln or "入" in ln:
            col = (140, 190, 158)
        txt = ln if len(ln) <= 52 else ln[:50] + "…"
        text(surf, txt, (LOG.x + 16, y), 14, col)
        y += 18


def army_row_metrics(height: int, selected: bool = False) -> dict:
    """
    侧栏一行里，名字 / 状态色块 / 第二行文字的纵向位置（相对行顶）。

    为什么抽成函数：这些数原来是三处写死的常数（7、dy2、+2），
    而行高是算出来的 —— 八支部队时压到 44 像素，写死的色块 y 就跑到了名字身上，
    "李盛部"只剩上半截。自检要验"名字和色块不相交"，就得能拿到同一份数，
    不能让它去猜。所有返回值都以行顶为原点，调用方加 r.y。
    """
    name_size = 15 if height >= 54 else 13
    name_h = theme.font(name_size).get_height()
    name_y = 5 if height >= 54 else 4
    chip_h = 20 if height >= 54 else 18
    # 选中的行下面还要放四个状态按钮，第二行固定从 28 起，给按钮让位。
    chip_y = 28 if selected else name_y + name_h + 2
    if chip_y + chip_h > height - 4:        # 还是挤，就把色块压薄，字不压字
        chip_h = max(16, height - 4 - chip_y)
    return {"name_size": name_size, "name_y": name_y, "name_h": name_h,
            "chip_y": chip_y, "chip_h": chip_h, "body_y": chip_y + 2}


def _draw_side(surf, app, lay):
    snap = app.snap
    panel(surf, SIDE)
    text(surf, "势 力 态 势", (SIDE.x + 16, SIDE.y + 12), 14, theme.INK_DIM, True)

    m = _side_metrics(snap)
    # 卡内四行的纵向偏移。78 高的卡沿用 96 那套会把"汇总"一行推到边框外。
    dy_name, dy_route, dy_morale, dy_sum = ((6, 33, 55, 74) if not m["compact"]
                                            else (5, 26, 44, 58))

    y = m["card_top"]
    for f in snap["factions"]:
        col = hex_rgb(f["color"])
        card = pygame.Rect(SIDE.x + 12, y, SIDE.width - 24, m["card_h"])
        fill = mix((30, 33, 39), col, 0.10)
        pygame.draw.rect(surf, fill, card, border_radius=6)
        pygame.draw.rect(surf, theme.PANEL_LINE, card, width=1, border_radius=6)
        pygame.draw.rect(surf, col, pygame.Rect(card.x, card.y + 4, 4, card.height - 8))

        # 四行排布：名字/兵力 -> 粮道 -> 士气 -> 汇总。
        # 之前把"兵""城""仓储"都挤在右侧两行里，字叠在一起了。
        text(surf, f["name"], (card.x + 14, card.y + dy_name),
             18 if not m["compact"] else 16, col, True)
        tag = "（你）" if f["is_player"] else ("（同盟）" if f.get("is_ally") else "")
        if tag:
            text(surf, tag, (card.x + 16 + 18 * len(f["name"]), card.y + dy_name + 3),
                 11, theme.GOLD if f["is_player"] else theme.JADE)
        text(surf, f"兵 {fmt_troops(f['effective'])}", (card.right - 12, card.y + dy_name + 2),
             14, theme.INK, False, "topright")

        text(surf, "粮道", (card.x + 14, card.y + dy_route), 12, theme.INK_DIM)
        bar(surf, pygame.Rect(card.x + 50, card.y + dy_route + 3, 150, 8), f["route"],
            theme.JADE if f["route"] >= 0.7 else theme.CINNABAR)
        text(surf, f"{f['route']:.0%}", (card.x + 208, card.y + dy_route - 2), 12, theme.INK_DIM)

        text(surf, "士气", (card.x + 14, card.y + dy_morale), 12, theme.INK_DIM)
        bar(surf, pygame.Rect(card.x + 50, card.y + dy_morale + 3, 150, 8), f["morale"] / 100,
            theme.JADE if f["morale"] >= 50 else theme.CINNABAR)
        text(surf, f"{f['morale']}", (card.x + 208, card.y + dy_morale - 2), 12, theme.INK_DIM)

        text(surf, f"城 {f['cities']} · 仓储 {f['stock']} 千石 · 实力 {f['power']}",
             (card.right - 12, card.y + dy_sum), 12, theme.INK_DIM, False, "topright")

        y += m["card_h"] + m["card_gap"]

    text(surf, "军 队", (SIDE.x + 16, m["army_title"]), 14, theme.INK_DIM, True)
    text(surf, "点一行可选中（他部只可查看）", (SIDE.right - 16, m["army_title"]), 12,
         theme.INK_DIM, False, "topright")

    pos = pygame.mouse.get_pos()
    for row in lay["army_rows"]:
        a = next(x for x in snap["armies"] if x["id"] == row["id"])
        col = hex_rgb(next(f["color"] for f in snap["factions"] if f["id"] == a["faction"]))
        r = row["rect"]
        selected = app.selected == a["id"]
        hov = r.collidepoint(pos)
        fill = mix((31, 34, 40), (255, 255, 255), 0.05 if hov else 0.0)
        pygame.draw.rect(surf, fill, r, border_radius=5)
        pygame.draw.rect(surf, theme.GOLD if selected else theme.PANEL_LINE, r,
                         width=1, border_radius=5)
        pygame.draw.rect(surf, col, pygame.Rect(r.x, r.y + 5, 3, min(r.height - 10, 50)))

        # 一行两段：上段是名字与兵力，下段是状态、士气、疲劳、驻地。
        # 位置全部由 army_row_metrics 算，不写死 —— 八支部队时行高压到 44，
        # 原来写死的 dy2=20 会让状态色块（20~40）盖住名字（7~27）。
        mm = army_row_metrics(r.height, selected)
        name_size, name_y = mm["name_size"], r.y + mm["name_y"]
        dy2, chip_h = mm["chip_y"], mm["chip_h"]
        body_y = r.y + mm["body_y"]

        text(surf, a["name"], (r.x + 14, name_y), name_size, theme.INK, selected)

        # 敌军的名字旁边标一句"谁在指挥"。没有这一句，玩家会盯着袁绍的行
        # 找按钮，找了半天找不到，以为界面坏了。
        # 位置按量出来的字宽算：原来按"每个字 15 像素"估，字号一小就飘出去老远。
        nw = theme.font(name_size).size(a["name"])[0]
        if not a.get("mine", True):
            tag = "同盟·AI" if a.get("ally") else "AI"
            text(surf, f"（{tag}）", (r.x + 14 + nw + 4, name_y + 2), 10,
                 theme.JADE if a.get("ally") else theme.INK_DIM)
        elif a.get("garrison"):
            # 守粮部队不出战，也不屯田 —— 说了它才不用猜
            text(surf, "守粮", (r.x + 14 + nw + 4, name_y + 2), 10, theme.GOLD)

        text(surf, fmt_troops(a["troops"]), (r.right - 12, name_y),
             14 if r.height >= 54 else 13,
             theme.INK if a["troops"] > 0 else theme.INK_DIM, False, "topright")

        sc = STATE_COLOR.get(a["state"], theme.INK_DIM)
        chip = pygame.Rect(r.x + 14, r.y + dy2, 44, chip_h)
        pygame.draw.rect(surf, mix((20, 22, 26), sc, 0.18), chip, border_radius=3)
        pygame.draw.rect(surf, sc, chip, width=1, border_radius=3)
        text(surf, a["state"], chip.center, 12 if chip_h >= 20 else 11, sc, False, "center")

        text(surf, f"士气 {a['morale']}", (r.x + 70, body_y), 12, theme.INK_DIM)
        bar(surf, pygame.Rect(r.x + 128, body_y + 2, 70, 7), a["morale"] / 100,
            theme.JADE if a["morale"] >= 50 else theme.CINNABAR)
        text(surf, f"疲劳 {a['fatigue']}", (r.x + 208, body_y), 12, theme.INK_DIM)
        text(surf, a["location"], (r.right - 12, body_y), 12, theme.INK_DIM, False, "topright")

    # 侧栏按钮（状态切换 / 劫粮）
    for b in lay["buttons"]:
        if b.action in ("set_state", "raid"):
            b.draw(surf, pos)


def _draw_modal(surf, app, lay):
    m = lay["modal"]
    veil = pygame.Surface((W, H), pygame.SRCALPHA)
    veil.fill((6, 7, 9, 216))
    surf.blit(veil, (0, 0))

    if m["kind"] == "tutorial":
        # 引导卡自带卡片边框和按钮，scene 不再套一层（套了会多出一圈金边）
        tutorial.draw(surf, app, m)
        return

    rect = m["rect"]
    pygame.draw.rect(surf, (26, 28, 33), rect, border_radius=10)
    pygame.draw.rect(surf, theme.GOLD, rect, width=1, border_radius=10)

    pos = pygame.mouse.get_pos()

    if m["kind"] == "beat":
        b = m["beat"]
        text(surf, f"第 {app.snap['turn']} 回合 · 决 断", (rect.x + 36, rect.y + 24),
             14, theme.INK_DIM, True)
        text(surf, b["title"], (rect.x + 36, rect.y + 46), 26, theme.GOLD, True)
        text(surf, "此处的取舍会改变兵力、粮道与城池归属 —— 没有标注哪条是「正确答案」",
             (rect.right - 36, rect.y + 52), 12, theme.INK_DIM, False, "topright")

        y = rect.y + 96
        for ln in m["lines"]:
            text(surf, ln, (rect.x + 36, y), 16, theme.INK)
            y += 27

        text(surf, "你的决断：", (rect.x + 36, y + 10), 13, theme.INK_DIM)
        for btn in lay["buttons"]:
            if btn.action in ("choose", "skip", "close_modal"):
                btn.draw(surf, pos)

    elif m["kind"] in ("report", "battle"):
        text(surf, m.get("title", "战 报"), (rect.x + 32, rect.y + 22), 22, theme.GOLD, True)
        y = rect.y + 66
        for ln in m["lines"]:
            if ln.startswith("──"):
                # 小标题：金色、留白、不加粗细以外的修饰。
                # 它不参与"溃散/得城"的染色规则 —— 标题不是内容。
                y += 4
                text(surf, ln, (rect.x + 32, y), 13, theme.GOLD, True)
                y += 26
                continue
            col = theme.INK
            if "溃散" in ln or "败" in ln or "折损" in ln or "断粮" in ln:
                col = (208, 132, 120)
            elif "胜" in ln or "入" in ln or "得" in ln:
                col = (140, 190, 158)
            text(surf, ln if len(ln) < 58 else ln[:56] + "…", (rect.x + 32, y), 15, col)
            y += 25
        if m.get("more"):
            text(surf, f"……另有 {m['more']} 条，见左下战报", (rect.x + 32, y), 13, theme.INK_DIM)
        for btn in lay["buttons"]:
            if btn.action == "close_modal":
                btn.draw(surf, pos)

    elif m["kind"] == "omen":
        # 深色底 + 朱红边：和"战报"区分开 —— 这是还没发生、等他点头的事。
        pygame.draw.rect(surf, (30, 24, 22), rect, border_radius=10)
        pygame.draw.rect(surf, theme.CINNABAR, rect, width=1, border_radius=10)

        text(surf, f"第 {m['turn']} 回合 · 天 时 有 变", (rect.x + 32, rect.y + 22),
             13, (198, 168, 150), True)
        text(surf, "突 发 事 件", (rect.x + 32, rect.y + 44), 26, (226, 172, 96), True)
        text(surf, "尚未发生 —— 你看过之后，才结算这一旬",
             (rect.right - 32, rect.y + 52), 12, theme.INK_DIM, False, "topright")

        tone_col = {"good": theme.JADE, "bad": (214, 116, 96),
                    "weather": (140, 168, 196), "fire": (228, 152, 84)}
        y = rect.y + 100
        for blk in m["body"]:
            p = blk["p"]
            col = tone_col.get(p.get("tone"), theme.INK)
            # 左侧一条竖色标：不用图标，色标已经够分类了，图标反而更花
            pygame.draw.rect(surf, col, pygame.Rect(rect.x + 30, y - 2, 3, 24), border_radius=2)
            text(surf, p.get("title", ""), (rect.x + 44, y), 17, col, True)
            y += 30
            for ln in blk["lines"]:
                text(surf, ln, (rect.x + 44, y), 15, theme.INK)
                y += 24
            y += 10

        for btn in lay["buttons"]:
            if btn.action == "omen_go":
                btn.draw(surf, pos)

    elif m["kind"] == "confirm_attack":
        text(surf, "出 战 确 认", (rect.x + 32, rect.y + 24), 22, theme.GOLD, True)
        y = para(surf, m["text"], rect.x + 32, rect.y + 70, rect.width - 64, 17)
        if m["detail"]:
            text(surf, m["detail"], (rect.x + 32, y + 6), 14, theme.INK_DIM)
        text(surf, "此战一开，本回合即已用兵；再有变故只能下回合应对。",
             (rect.x + 32, y + 26), 13, theme.INK_DIM)
        for btn in lay["buttons"]:
            if btn.action in ("attack_go", "close_modal"):
                btn.draw(surf, pos)

    elif m["kind"] == "raid":
        army = m.get("army") or {}
        text(surf, "劫 粮", (rect.x + 32, rect.y + 22), 22, theme.GOLD, True)
        text(surf, f"{army.get('name', '')} 分出轻骑，绕到敌后烧其粮车",
             (rect.x + 32, rect.y + 54), 15, theme.INK)
        text(surf, "劫完即收兵 —— 本回合它不能再攻城。守备森严则劫不成，反折兵马。",
             (rect.x + 32, rect.y + 78), 12, theme.INK_DIM)

        ts = m.get("targets") or []
        if not ts:
            text(surf, "眼下没有够得着、又还有粮可劫的敌手。",
                 (rect.x + 32, rect.y + 116), 15, theme.INK_DIM)
        for i, t in enumerate(ts):
            y = rect.y + 108 + i * 62
            row = pygame.Rect(rect.x + 28, y - 4, rect.width - 56, 52)
            pygame.draw.rect(surf, (31, 34, 40), row, border_radius=5)
            pygame.draw.rect(surf, mix(theme.PANEL_LINE, theme.CINNABAR, 0.45),
                             row, width=1, border_radius=5)

            text(surf, t["name"], (row.x + 14, row.y + 8), 16, theme.INK, True)
            text(surf, f"粮道 {t['route']:.0%}", (row.x + 150, row.y + 7), 13,
                 theme.JADE if t["route"] >= 0.6 else theme.CINNABAR)
            bar(surf, pygame.Rect(row.x + 150, row.y + 28, 110, 7), t["route"],
                theme.JADE if t["route"] >= 0.6 else theme.CINNABAR)
            text(surf, f"仓储 {t['stock']} 千石", (row.x + 286, row.y + 7), 13,
                 theme.INK_DIM)
            # 刻意不显示胜算。
            # 一显示，这一步就不再是"你敢不敢赌"，而变成"按数字点最划算的那个"——
            # 与「决断」不标注哪条是史实是同一条原则：给局势，不给答案。
            # 玩家能看到的仍然足够判断：他的粮道多通、仓里还有多少，
            # 护粮的兵多不多，看地图上那他那一堆部队就知道。
            if t.get("alert"):
                text(surf, "已有戒备，护粮加倍", (row.x + 286, row.y + 27), 12,
                     (196, 150, 120))

        for btn in lay["buttons"]:
            if btn.action in ("raid_go", "close_modal"):
                btn.draw(surf, pos)

    elif m["kind"] == "over":
        ev = m.get("score") or {}
        text(surf, "战 役 已 终", (rect.centerx, rect.y + 14), 12, theme.INK_DIM,
             True, "midtop")
        text(surf, m["winner"], (rect.centerx, rect.y + 32), 38, theme.GOLD,
             True, "midtop")

        y = para(surf, m["reason"], rect.x + 44, rect.y + 92, rect.width - 88, 16,
                 theme.INK)
        yy = y + 4
        for s in m.get("stats", []):
            text(surf, s, (rect.x + 44, yy), 13, theme.INK_DIM)
            yy += 21

        # ---- 评分块（第 9 步加的）----
        # 史实对照从这里挪到了「战史与复盘」那一屏：弹窗塞不下六条对照 + 五项评分，
        # 硬塞的结果是两边都变成小字。分开放，各自都有足够的空间。
        if ev:
            block = yy + 14
            pygame.draw.line(surf, theme.PANEL_LINE, (rect.x + 40, block),
                             (rect.right - 40, block), 1)
            text(surf, "本 局 评 分", (rect.x + 44, block + 10), 12, theme.INK_DIM, True)
            # 这个分数是在什么难度下拿的，写在标题行右侧。
            # 不乘进分里，但必须显示 —— 否则执袁绍的 99 分和执曹操的 99 分
            # 看起来一样，而这两局的重量差得远。
            lv = ev.get("difficulty") or ""
            if lv:
                # 带上"难度"两个字：只写"孙权 · 易"会被读成"孙权很容易"，
                # 而不是"你执孙权、这一局是易"。
                who = f"难度 {lv} · {app.snap.get('player_name', '')}"
                text(surf, who, (rect.right - 44, block + 10), 12,
                     DIFF_COLOR.get(lv, theme.GOLD), True, "topright")
            text(surf, str(ev.get("score", 0)), (rect.x + 44, block + 28), 46,
                 theme.GOLD, True)
            text(surf, f"{ev.get('grade', '')} 级", (rect.x + 152, block + 42), 20,
                 theme.GOLD, True)
            cmt = ev.get("comment", "")
            text(surf, cmt if len(cmt) <= 34 else cmt[:33] + "…",
                 (rect.x + 152, block + 70), 13, theme.INK_DIM)

            iy = block + 100
            for it in m.get("items", []):
                _score_row(surf, rect, iy, it)
                iy += 24

            tip = ev.get("tip") or ""
            if tip:
                text(surf, tip if len(tip) <= 46 else tip[:45] + "…",
                     (rect.x + 44, iy + 2), 12, (196, 150, 120))

        for btn in lay["buttons"]:
            if btn.action in ("open_history", "restart", "menu", "quit"):
                btn.draw(surf, pos)

    elif m["kind"] == "quit":
        # 不画金边、画灰边：这不是战事的一部分，是"离开"。
        pygame.draw.rect(surf, (24, 25, 28), rect, border_radius=10)
        pygame.draw.rect(surf, theme.PANEL_LINE, rect, width=1, border_radius=10)
        text(surf, f"第 {app.snap['turn']} 回合 · 暂 停", (rect.x + 36, rect.y + 22),
             13, theme.INK_DIM, True)
        text(surf, "退 出 战 场", (rect.x + 36, rect.y + 44), 26, theme.INK, True)
        text(surf, "ESC 取 消", (rect.right - 36, rect.y + 30), 12, theme.INK_DIM, False, "topright")

        y = rect.y + 92
        for ln in m["lines"]:
            text(surf, ln, (rect.x + 36, y), 16, theme.INK)
            y += 26
        y += 4
        for ln in m.get("note") or []:
            text(surf, ln, (rect.x + 36, y), 13, theme.INK_DIM)
            y += 20
        for btn in lay["buttons"]:
            if btn.action in ("quit_save", "quit_now", "close_modal"):
                btn.draw(surf, pos)

    elif m["kind"] == "help":
        text(surf, "操 作 说 明", (rect.x + 36, rect.y + 24), 22, theme.GOLD, True)
        text(surf, "随时按 F1 再看", (rect.right - 36, rect.y + 30), 12,
             theme.INK_DIM, False, "topright")
        y = rect.y + 78
        for block in m["blocks"]:
            for ln in block:
                text(surf, ln, (rect.x + 36, y), 15, theme.INK)
                y += 21
            y += 10
        for btn in lay["buttons"]:
            if btn.action == "close_modal":
                btn.draw(surf, pos)


def _score_row(surf, rect, y, it):
    """评分明细一行：项目名 / 进度条 / 得分 / 依据。
    依据放得下就放，放不下截断 —— 让玩家知道每分怎么来的，但不指望在这一行读完整句。"""
    x = rect.x + 44
    got, mx = int(it.get("got", 0)), max(1, int(it.get("max", 1)))
    ratio = got / mx
    col = theme.JADE if ratio >= 0.8 else (theme.GOLD if ratio >= 0.5 else theme.CINNABAR)

    text(surf, it.get("name", ""), (x, y), 12, theme.INK_DIM)
    bar(surf, pygame.Rect(x + 52, y + 6, 340, 8), ratio, col)
    text(surf, f"{got}/{mx}", (x + 402, y), 12,
         theme.INK if ratio >= 0.5 else theme.INK_DIM)

    note = it.get("note", "")
    if len(note) > 26:
        note = note[:25] + "…"
    text(surf, note, (x + 462, y), 11, theme.INK_DIM)


def _draw_toast(surf, app):
    if not app.toast[0]:
        return
    if pygame.time.get_ticks() > app.toast[1]:
        app.toast = ("", 0)
        return
    msg = app.toast[0]
    f = theme.font(15)
    w = f.size(msg)[0] + 40
    r = pygame.Rect(0, 0, w, 36)
    r.center = (640, H - 40)
    pygame.draw.rect(surf, (44, 40, 34), r, border_radius=18)
    pygame.draw.rect(surf, theme.GOLD, r, width=1, border_radius=18)
    text(surf, msg, r.center, 15, theme.GOLD, False, "center")
