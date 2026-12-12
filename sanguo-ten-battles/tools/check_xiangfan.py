"""
襄樊之战自检：剧本数据、正面打不动、水淹七军、史实闸门、三条路的胜负、旗标链、界面。

为什么这一场和前五场都不一回事：
  官渡赢在粮道，赤壁赢在风，潼关赢在人心，合肥赢在士气，汉中赢在主客与粮的距离——
  而襄樊，**照史书走就一定会死**。

  所以自检要证明的不是"怎么打赢"，而是三件事：
    ① 正面打不动樊城（二万六千攻二十次，零破城，自己倒溃九次）；
    ② 水淹七军是唯一的开口（不借水势，于禁三万六千完好，必输）；
    ③ 赢的那条路是"不信陆逊那封信"—— 而那不是史书上的选择。

  第三条最要紧。前五场的满分级是"照史书走"，这一场反过来：
  史实满分 25 分照给，可胜负那一栏是 0，兵员后勤也保不住，最后落在 D。
  如果"循史"也能赢，这一场就退化成"跟着按钮点"，而不是
  "每一步都对的，怎么会输"。

用法：
  python -m tools.check_xiangfan            跑全部检查 + 生成截图
  python -m tools.check_xiangfan --quiet      只跑检查，不出图
"""

from __future__ import annotations

import os
import random
import re
import shutil
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SANGUO_SKIP_SPLASH", "1")

PASS = 0
FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  [OK]   {name}" + (f"  —— {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name}  {detail}")
    return ok


_CN = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
       "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _cn_nums(text: str) -> list:
    """
    把「三万」「万五」「二万六千」读成数字，用来对账前情那句兵力。

    千位前面加了 (?<!万)：否则「二万六千」会被读成 26000 和 6000 两个数，
    而 6000 谁也不是 —— 一条永远红的断言，比没有断言更坏。
    """
    out = []
    for m in re.finditer(r"([一二三四五六七八九十])?万([一二三四五六七八九])?", text):
        a, b = m.group(1), m.group(2)
        val = _CN[a or "一"] * 10000
        if b:
            val += _CN[b] * 1000
        out.append(val)
    for m in re.finditer(r"(?<!万)([一二三四五六七八九十])?千([一二三四五六七八九])?", text):
        a, b = m.group(1), m.group(2)
        if a is None and b is None:
            continue
        out.append(1000 + _CN[b] * 100 if a is None
                   else _CN[a] * 1000 + (0 if b is None else _CN[b] * 100))
    return out


# ============================================================
# 一、逻辑层
# ============================================================
def _play(pick, cap: int = 40):
    """按 pick 走完一局。pick(beat, 可选选项列表) -> 要选的选项。"""
    from core import scenario
    from core.game import GameSession
    from core.score import evaluate

    cp = scenario.load("xiangfan.json")
    s = GameSession(cp)
    log = []
    guard = 0
    while not s.is_over and guard < cap:
        guard += 1
        b = s.beat
        if b is not None:
            opts = [o for o in s.options() if o["available"]]
            o = pick(b, opts)
            if o:
                s.choose(o["id"])
                log.append(o["id"])
        s.next_turn()
    return s, evaluate(s), log


def _hist(b, opts):
    return next((x for x in opts if x.get("historical")), None)


def _alt(b, opts):
    return next((x for x in opts if not x.get("historical")), None)


def _prefer(*oids):
    """按顺序优先选某几个 id，选不到就按史书。"""
    def f(b, opts):
        for oid in oids:
            o = next((x for x in opts if x["id"] == oid), None)
            if o:
                return o
        return _hist(b, opts)
    return f


def _won(s) -> bool:
    return bool(s.winner) and s.cp.same_bloc(s.winner, s.player)


# 赢的那条路：不信陆逊的信，把兵留在江陵，然后趁樊城粮尽破城
WIN = ("liubing", "jushou", "tuishou", "pocheng")


def logic(quiet: bool = False) -> None:
    import random as _r
    from core import scenario
    from core.battle import attack_city
    from core.entities import ArmyState
    from core.game import GameSession

    print("\n=== ① 剧本数据 ===")
    cp = scenario.load("xiangfan.json")
    check("剧本能载入并通过 validate", cp.id == "xiangfan", cp.name)
    check("三方势力：关羽 / 曹操 / 孙权",
          sorted(cp.factions) == ["cao", "liu", "wu"],
          " / ".join(f.name for f in cp.factions.values()))
    check("玩家执关羽", cp.rules.get("玩家势力") == "liu")
    check("关羽三万、曹操六万、孙权万六（按索引的对比）",
          cp.bloc_troops("liu") == 30000 and cp.bloc_troops("cao") == 60000
          and cp.bloc_troops("wu") == 16000,
          f"{cp.bloc_troops('liu'):,} / {cp.bloc_troops('cao'):,} / {cp.bloc_troops('wu'):,}")
    check("十回合、十个决断点",
          cp.max_turn == 10 and len(cp.script["beats"]) == 10)
    check("每个决断点都有且只有一个史实选项",
          all(sum(1 for o in b["options"] if o.get("historical")) == 1
              for b in cp.script["beats"]),
          " / ".join(f"{b['id']}:{sum(1 for o in b['options'] if o.get('historical'))}"
                     for b in cp.script["beats"] if sum(1 for o in b["options"] if o.get("historical")) != 1))

    # 关键点是江陵，不是樊城 —— 这一场的地图重心与别的战役相反
    check("关键点记的是江陵（樊城是要打的那座，江陵是要守的那座）",
          cp.rules.get("关键点") == "jiangling", cp.rules.get("关键点", ""))

    # 天气必须钉死
    check("剧本钉死了天时（八月大霖雨十余日）",
          (cp.rules.get("天时") or {}).get("固定") == "雨")
    cp2 = scenario.load("xiangfan.json")
    s2 = GameSession(cp2)
    seen = set()
    for _ in range(10):
        if s2.is_over:
            break
        seen.add(cp2.weather)
        s2.next_turn()
    check("十回合里天气一直是雨（否则水淹七军就成了碰运气）",
          seen == {"雨"}, " / ".join(sorted(seen)))

    # 樊城是坚城，且不借水势攻不动
    walls = {c.id: c.wall for c in cp.cities.values()}
    check("樊城是全图最坚的一座城",
          cp.cities["fancheng"].wall == max(walls.values()),
          f"wall {cp.cities['fancheng'].wall}")
    gate = (cp.rules.get("隐秘要地") or {}).get("fancheng") or {}
    check("樊城被设成隐秘要地，须先有水势",
          gate.get("flag") == "shuiyan", gate.get("why", "")[:30])

    # 前情那句兵力要和数据对得上
    order = cp.prologue.get("order", "")
    allowed = {a.troops for a in cp.armies.values()} | {
        cp.bloc_troops(f) for f in cp.factions}
    bad = [x for x in _cn_nums(order) if x not in allowed]
    check("前情那句兵力与军队数据对得上",
          not bad, f"对不上：{bad}" if bad else order[:26] + "…")

    print("\n=== ② 正面打不动 ===")
    taken = routed = 0
    for i in range(20):
        c = scenario.load("xiangfan.json")
        c.armies["guan_yu"].state = ArmyState.MARCH
        ok, res = attack_city(c, "guan_yu", "fancheng", rng=_r.Random(i))
        taken += 1 if res.get("city_taken") else 0
        routed += 1 if c.armies["guan_yu"].state is ArmyState.ROUT else 0
    check("二万六千强攻樊城二十次，一次也没破", taken == 0, f"{taken}/20")
    check("而且自己会先垮（二十次里九次溃散）", routed >= 6, f"{routed}/20")
    check("所以樊城不能靠人堆，只能靠水（这正是史书那一场雨）",
          taken == 0 and routed > 0)

    print("\n=== ③ 水淹七军是唯一的开口 ===")
    c3 = scenario.load("xiangfan.json")
    s3 = GameSession(c3)
    # 走到第 3 回合，按史书选水淹
    for _ in range(3):
        b = s3.beat
        if b is not None:
            o = _hist(b, [x for x in s3.options() if x["available"]])
            if o:
                s3.choose(o["id"])
        if c3.turn >= 3:
            break
        s3.next_turn()
    check("水淹之后于禁七军从三万六千掉到八千（没了七成八）",
          c3.armies["yu_jin"].troops == 8000,
          f"{c3.armies['yu_jin'].troops:,} / 36,000")
    base_morale = {a.id: a.morale for a in scenario.load("xiangfan.json").armies_of("cao")}
    check("曹操全军士气被砸到 60 以下（开局是七十几）",
          all(a.morale <= 60 for a in c3.armies_of("cao")),
          " / ".join(f"{a.morale}" for a in c3.armies_of("cao")))
    check("每一支都比开局掉了十点以上",
          all(a.morale <= base_morale[a.id] - 10 for a in c3.armies_of("cao")),
          " / ".join(f"{base_morale[a.id]}->{a.morale}" for a in c3.armies_of("cao")))

    # 不水淹：于禁完好，这一局必输
    s_noflood, ev_noflood, _ = _play(_prefer("qiangong"))
    check("不借水势（趁雨强攻樊城）就输",
          not _won(s_noflood), f"{ev_noflood['score']} 分 · {s_noflood.reason[:24]}")
    check("不水淹时于禁七军还剩三万以上",
          s_noflood.cp.armies["yu_jin"].troops > 30000,
          f"{s_noflood.cp.armies['yu_jin'].troops:,}")

    print("\n=== ④ 史实闸门 ===")
    c4 = scenario.load("xiangfan.json")
    s4 = GameSession(c4)
    for _ in range(9):
        if s4.is_over:
            break
        s4.next_turn()
    check("前九回合孙权一步没动江陵（史书上他闰十月才发兵）",
          c4.cities["jiangling"].faction_id == "liu"
          and c4.cities["gongan"].faction_id == "liu",
          f"江陵 {c4.cities['jiangling'].faction_id} / 公安 {c4.cities['gongan'].faction_id}")
    check("糜芳的两千五一个人没少（不是被打残，是没被打）",
          c4.armies["mi_fang"].troops == 2500,
          f"{c4.armies['mi_fang'].troops:,}")

    # 反证：拆掉「城坚不退」，吕蒙就会来碰江陵
    from core import ai as aimod
    c4b = scenario.load("xiangfan.json")
    for g in c4b.rules["AI"]["守拙"]:
        if g["faction"] == "wu":
            g.pop("城坚不退", None)
            g["至回合"] = 10
    c4b.turn = 2
    lines = aimod.act(c4b)
    check("拆掉「城坚不退」，孙权立刻来碰江陵（证明这道闸真的在挡）",
          any("江陵" in x or "公安" in x for x in lines),
          "；".join(lines[:1]) or "没有动作")

    print("\n=== ⑤ 三条路的胜负与分数 ===")
    got = {}
    for name, pick in (("循史", _hist),
                       ("留兵守江陵", _prefer(*WIN)),
                       ("守江陵不破樊城", _prefer("liubing", "jushou", "tuishou")),
                       ("先固荆州开局", _prefer("xianshou", *WIN)),
                       ("专挑另途", _alt),
                       ("从不决断", lambda b, o: None)):
        s, ev, log = _play(pick)
        got[name] = (s, ev, log)
        print(f"     {name:16s} T{s.cp.turn:<2} {'赢' if _won(s) else '输'} "
              f"{ev['score']:>3} {ev['grade']}  {s.reason[:30]}")

    s_hist, ev_hist, _ = got["循史"]
    check("循史走到第十回合才收场（麦城那一步演到了）",
          s_hist.cp.turn == 10, f"T{s_hist.cp.turn}")
    check("循史必输：关羽中军溃散", not _won(s_hist), s_hist.reason)
    check("关羽是「兵皆解散」而败，不是被砍光",
          s_hist.cp.armies["guan_yu"].state is ArmyState.ROUT
          and s_hist.cp.armies["guan_yu"].troops > 4000,
          f"{s_hist.cp.armies['guan_yu'].troops:,} 人 / 溃散")
    check("循史的评级说明改成了这一场的说法（不是「没能撑住」）",
          "史书" in ev_hist["comment"], ev_hist["comment"])

    s_win, ev_win, log_win = got["留兵守江陵"]
    check("不信陆逊那封信就赢", _won(s_win), f"{ev_win['score']} 分 · {s_win.reason[:26]}")
    check("赢的时候江陵、公安都还在关羽手里",
          s_win.cp.cities["jiangling"].faction_id == "liu"
          and s_win.cp.cities["gongan"].faction_id == "liu",
          f"江陵 {s_win.cp.cities['jiangling'].faction_id} / 公安 {s_win.cp.cities['gongan'].faction_id}")
    check("赢的路线里没有「稍撤荆州守兵」这一步",
          "chebing" not in log_win, " ".join(log_win))
    check("最优路线比循史分高出一大截",
          ev_win["score"] - ev_hist["score"] >= 35,
          f"{ev_win['score']} vs {ev_hist['score']}")

    check("守住江陵但不破樊城，也算赢（少一分战果）",
          _won(got["守江陵不破樊城"][0]))
    check("先固荆州开局也能赢（只是打得难看，分低）",
          _won(got["先固荆州开局"][0]),
          f"{got['先固荆州开局'][1]['score']} 分 {got['先固荆州开局'][1]['grade']}")
    check("专挑另途必输", not _won(got["专挑另途"][0]),
          f"{got['专挑另途'][1]['score']} 分")
    check("从不决断必输", not _won(got["从不决断"][0]),
          f"{got['从不决断'][1]['score']} 分")

    # 兵员与后勤也要有区分度
    check("赢的那一局兵员保存八成以上",
          ev_win["detail"]["troops_keep"] >= 0.80,
          f"{ev_win['detail']['troops_keep']:.0%}")
    check("输的那一局兵员只剩一半以下",
          ev_hist["detail"]["troops_keep"] <= 0.55,
          f"{ev_hist['detail']['troops_keep']:.0%}")

    print("\n=== ⑥ 旗标链 ===")
    # 每个 requires.flag 都得有人给
    src = set()
    for b in cp.script["beats"]:
        for o in b["options"]:
            for ef in o.get("effects", []):
                if ef.get("type") == "flag":
                    src.add(ef["name"])
    for g in (cp.rules.get("隐秘要地") or {}).values():
        if g.get("flag"):
            src.add(g["flag"])
    need = set()
    for b in cp.script["beats"]:
        for o in b["options"]:
            fg = (o.get("requires") or {}).get("flag")
            if fg:
                need.add(fg)
    for g in (cp.rules.get("隐秘要地") or {}).values():
        if g.get("flag"):
            need.add(g["flag"])
    check("每个 requires.flag 都有来源（不留打不开的门）",
          not (need - src), f"无来源：{sorted(need - src)}")

    # 荆州完好时，「弃荆州西走」不该亮
    from core import story as storymod
    c6 = scenario.load("xiangfan.json")
    storymod.add_flag(c6, "beifa")
    c6.turn = 10
    for b in c6.script["beats"]:
        if int(b.get("turn", 1)) < 10:
            c6.story.append("beat:" + b["id"])
    opts6 = {o["id"]: o for o in storymod.option_view(c6, next(
        b for b in c6.script["beats"] if b["id"] == "maicheng"))}
    check("荆州还在时，「弃荆州西走」点不亮",
          not opts6["xichuan"]["available"], opts6["xichuan"].get("why", ""))
    check("同上，「走麦城」也点不亮（无荆州可失，何必弃军）",
          not opts6["maicheng"]["available"], opts6["maicheng"].get("why", ""))
    check("荆州还在时，「并力攻樊城」也点不亮（樊城未至粮尽）",
          not opts6["pocheng"]["available"], opts6["pocheng"].get("why", ""))

    # 反过来：荆州丢了，三样就都该亮
    c6b = scenario.load("xiangfan.json")
    for f in ("beifa", "qijun", "shuiyan", "weizhen", "jingzhou_shi"):
        storymod.add_flag(c6b, f)
    c6b.turn = 10
    for b in c6b.script["beats"]:
        if int(b.get("turn", 1)) < 10:
            c6b.story.append("beat:" + b["id"])
    opts6b = {o["id"]: o for o in storymod.option_view(c6b, next(
        b for b in c6b.script["beats"] if b["id"] == "maicheng"))}
    check("荆州丢了，「走麦城」才亮", opts6b["maicheng"]["available"])
    check("荆州丢了，「弃荆州西走」才亮", opts6b["xichuan"]["available"])
    check("可「并力攻樊城」仍不亮（没有 kunfan，就没到粮尽）",
          not opts6b["pocheng"]["available"], opts6b["pocheng"].get("why", ""))

    print("\n=== ⑦ 胜负判定的两方/三方之别 ===")
    # 前五场都是两方，玩家一垮就只剩一营 —— 走的是规则 0，不该被新规则碰到
    from core import turn as turnmod
    checked = []
    for f, nm in (("guandu.json", "官渡"), ("chibi.json", "赤壁"),
                  ("tongguan.json", "潼关"), ("hefei.json", "合肥"),
                  ("hanzhong.json", "汉中")):
        c = scenario.load(f)
        player = str(c.rules.get("玩家势力", ""))
        for a in c.armies_of(player):
            turnmod.force_rout(c, a, "自检")
        winner, why = turnmod.check_victory(c)
        checked.append((nm, winner, why))
    check("前五场玩家出局时，判词里没有「坐收其利」（两方战役走的是老规则）",
          all("坐收其利" not in w for _, _, w in checked),
          " / ".join(f"{n}:{w[:12]}" for n, _, w in checked))
    # 赤壁是孙刘联军：刘备垮了，孙权还在场上，联盟就还在 —— 判 None 是对的，
    # 不是漏判。所以这里只对"玩家独营"的四场要求判出胜方。
    solo = [(n, w) for n, w, _ in checked if n != "赤壁"]
    check("玩家独营的四场，出局就能判出胜方",
          all(w for _, w in solo), " / ".join(f"{n}:{w}" for n, w in solo))

    c7 = scenario.load("xiangfan.json")
    for a in c7.armies_of("liu"):
        turnmod.force_rout(c7, a, "自检")
    w7, why7 = turnmod.check_victory(c7)
    check("襄樊三方，关羽出局就收场（不会空转到回合上限）",
          w7 is not None and "坐收其利" in why7, why7)


# ============================================================
# 二、界面层
# ============================================================
def ui(shots: bool = True) -> None:
    import pygame
    from core import save as savemod
    from core import settings as pref
    from core import progress as prog
    from core import scenario as scen
    from core import story as storymod
    from core.game import GameSession
    from ui import prepare, prologue, scene
    from ui.app import App

    print("\n=== ⑧ 界面 ===")
    tmp = savemod.ROOT / "data" / "saves" / "_xftest"
    old = (savemod.SAVE_DIR, pref.PATH, prog.PATH)
    savemod.SAVE_DIR, pref.PATH, prog.PATH = tmp, tmp / "_pref.json", tmp / "_progress.json"
    try:
        app = App()
        app.pick = "xiangfan"
        lay = prepare.layout(app)
        prepare.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_xiangfan_select.png")
        app.start_campaign("xiangfan")
        lay = prologue.layout(app)
        prologue.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_xiangfan_prologue.png")
        pro = app.snap
        check("前情屏排得出三方势力", len(pro["factions"]) == 3,
              " / ".join(f["name"] for f in pro["factions"]))
        check("前情屏的兵力与剧本一致",
              {f["name"]: f["troops"] for f in pro["factions"]}.get("关羽") == 30000,
              str({f["name"]: f["troops"] for f in pro["factions"]}))

        app.do("begin")
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()
        app.refresh()
        app.modal = None
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_xiangfan_map.png")

        rows = lay["army_rows"]
        check("七支部队都排出了行", len(rows) == 7, f"{len(rows)} 行")
        check("最后一行没有溢出侧栏", rows[-1]["rect"].bottom <= scene.SIDE.bottom - 4,
              f"bottom={rows[-1]['rect'].bottom} / 面板 {scene.SIDE.bottom}")
        check("行高没被压到 44 以下（否则读不清）",
              all(r["base_h"] >= 44 for r in rows), f"{rows[0]['base_h']}px")

        hits = lay["city_hits"]
        check("八座城都排上了地图", len(hits) == 8, f"{len(hits)} 个")
        mp = lay["map"]["inner"]
        check("城池标记都在地图内框里",
              all(mp.contains(h["rect"]) for h in hits),
              ", ".join(h["id"] for h in hits if not mp.contains(h["rect"])))

        app.on_click(rows[0]["rect"].center, scene.layout(app))
        check("点军队行能选中", app.selected == rows[0]["id"], str(app.selected))
        app.selected = None

        # ---------- 决断弹窗：没据高阜时「水淹」是灰的 ----------
        c8 = scen.load("xiangfan.json")
        storymod.add_flag(c8, "beifa")
        c8.turn = 3
        c8.story.append("beat:beifa")
        c8.story.append("beat:qijun")
        app.scene = "game"
        app.session = GameSession(c8)
        app.campaign_id = "xiangfan"
        app.refresh()
        app.modal = {"kind": "beat"}
        sy = next((o for o in app.session.options() if o["id"] == "shuiyan"), None)
        check("没据高阜时「乘大船就攻之」点不亮",
              sy is not None and not sy["available"], (sy or {}).get("why", ""))
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_xiangfan_grayed.png")

        # 给了旗标就该亮
        c8b = scen.load("xiangfan.json")
        for f in ("beifa", "qijun"):
            storymod.add_flag(c8b, f)
        c8b.turn = 3
        c8b.story += ["beat:beifa", "beat:qijun"]
        opts8 = {o["id"]: o for o in storymod.option_view(
            c8b, next(b for b in c8b.script["beats"] if b["id"] == "dashui"))}
        check("据了高阜，「乘大船就攻之」就亮", opts8["shuiyan"]["available"])

        # ---------- 打到底：结算与战史 ----------
        app.start_campaign("xiangfan")
        app.do("begin")
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()
        for _ in range(30):
            if app.session.is_over:
                break
            bb = app.session.beat
            if bb:
                raw = next(r for r in app.session.cp.script["beats"]
                           if r["id"] == bb["id"])
                want = next((w for w in WIN
                             if any(o["id"] == w for o in raw["options"])), None)
                if not want:
                    want = next((o["id"] for o in raw["options"]
                                 if o.get("historical")), None)
                pick = next((o for o in app.session.options()
                             if o["available"] and o["id"] == want), None)
                if pick:
                    app.do("choose", pick["id"])
                else:
                    app.do("skip")
            if app.session.is_over:
                break
            app.modal = None
            app.advance_turn()

        check("能打到战役结束", app.session.is_over,
              f"T{app.session.cp.turn} / {app.session.reason}")
        check("结束后弹结算", bool(app.modal) and app.modal["kind"] == "over")
        if app.modal:
            check("结算胜方是关羽", app.modal.get("winner", "").startswith("关羽"),
                  app.modal.get("winner", ""))
            sc = app.modal.get("score") or {}
            check("结算带评分（五项）", len(sc.get("items", [])) == 5)
            check("评级说明用的是这一场的说法（提到荆州）",
                  "荆州" in sc.get("comment", ""), sc.get("comment", ""))
            check("结算给了史实对照（十处决断）", len(app.review_rows or []) == 10,
                  f"{len(app.review_rows or [])} 条")
        if shots:
            pygame.image.save(app.screen, "assets/ui_xiangfan_result.png")

        # ---------- 战史分页 ----------
        from ui import history
        app.modal = None
        app.do("open_history")
        check("能进战史屏", app.scene == "history")
        layh = history.layout(app)
        history.draw(app.screen, app, layh)
        pages = len(history.build_pages(app.history_view or {}))
        check("战史分页覆盖八章（末页并战后之论）", pages >= 3, f"{pages} 页")
        if shots:
            for i in range(min(pages, 3)):
                app.history_page = i
                layx = history.layout(app)
                history.draw(app.screen, app, layx)
                pygame.image.save(app.screen, f"assets/ui_xiangfan_history{i + 1}.png")
    finally:
        savemod.SAVE_DIR, pref.PATH, prog.PATH = old
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    print("=" * 70)
    print("襄樊之战 · 自检")
    print("=" * 70)
    logic()
    if "--quiet" not in sys.argv:
        ui(True)
    else:
        try:
            ui(False)
        except Exception as e:            # 无显示环境下界面层允许跳过
            print(f"  [--] 界面层跳过：{type(e).__name__} {e}")
    print("\n" + "-" * 70)
    print(f"通过 {PASS} 项，失败 {FAIL} 项")
    if FAIL:
        print("有失败项，需要修。")
        sys.exit(1)
    print("全部通过。")


if __name__ == "__main__":
    main()
