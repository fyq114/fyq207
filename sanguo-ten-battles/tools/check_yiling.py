"""
夷陵之战自检：剧本数据、正面打不动、史实闸门、火攻、士气曲线、两条赢法、旗标链、界面。

这一场和前六场都不一样的，是"赢的那一下之前有四个月的什么都不做"。
  官渡赢在粮道，赤壁赢在风，潼关赢在人心，合肥赢在士气，汉中赢在主客，襄樊输在后方——
  夷陵赢在**等**：陆逊五万人据守夷陵，四个月不出战，等蜀军从山上下来、等兵疲、等六月把林子晒干。

  所以自检要证明三件事：
    ① 正面打不动：陆逊两万六千仰攻猇亭，二十次零破城，绝大多数自己先溃；
    ② 所以胜负不在阵前，在士气 —— 火攻一档就把刘备中军砸掉三十二点，
       后面每一步都在往那个数上补，补到零，人就散了（不是被砍光的）；
    ③ 循史是满分（100 S），但也有第二条赢法：水军绕出峡口断秭归之道，
       让八万人自己饿散（94 S）。两条都不是"猛冲"，都不是"不等"。

用法：
  python -m tools.check_yiling            跑全部检查 + 生成截图
  python -m tools.check_yiling --quiet      只跑检查，不出图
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
    """把「五万」「八千」「二万六千」读成数字，用来对账前情那句兵力。"""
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
    from core import scenario
    from core.game import GameSession
    from core.score import evaluate

    cp = scenario.load("yiling.json")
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
    def f(b, opts):
        for oid in oids:
            o = next((x for x in opts if x["id"] == oid), None)
            if o:
                return o
        return _hist(b, opts)
    return f


def _won(s) -> bool:
    return bool(s.winner) and s.cp.same_bloc(s.winner, s.player)


def logic() -> None:
    import json

    from core import ai
    from core import scenario
    from core.battle import army_power, attack_city
    from core.entities import ArmyState
    from core.game import GameSession

    print("\n=== ① 剧本数据 ===")
    cp = scenario.load("yiling.json")
    check("剧本能载入并通过 validate", cp.id == "yiling", cp.name)
    check("两方势力：孙权 / 刘备", sorted(cp.factions) == ["shu", "wu"],
          " / ".join(f.name for f in cp.factions.values()))
    check("玩家执陆逊（吴）", cp.rules.get("玩家势力") == "wu")
    check("五万对八万（与索引的对比一致）",
          cp.bloc_troops("wu") == 50000 and cp.bloc_troops("shu") == 80000,
          f"{cp.bloc_troops('wu'):,} / {cp.bloc_troops('shu'):,}")
    check("九回合、八个决断点",
          cp.max_turn == 9 and len(cp.script["beats"]) == 8,
          f"{cp.max_turn} 回合 / {len(cp.script['beats'])} 个")
    check("每个决断点都有且只有一个史实选项",
          all(sum(1 for o in b["options"] if o.get("historical")) == 1
              for b in cp.script["beats"]))
    check("决断回合不超上限", all(1 <= int(b["turn"]) <= cp.max_turn
                                  for b in cp.script["beats"]))
    check("八座城、八支部队", len(cp.cities) == 8 and len(cp.armies) == 8,
          f"{len(cp.cities)} 城 / {len(cp.armies)} 军")
    check("关键点是猇亭（刘备连营处）", cp.rules.get("关键点") == "xiaoting")
    check("猇亭是险地（据险，仰攻者吃亏）",
          cp.cities["xiaoting"].terrain == "关")
    check("天气钉死在晴（那场雨要是随机的，火就没了根）",
          cp.weather == "晴" and (cp.rules.get("天时") or {}).get("固定") == "晴")
    check("史实约束、地名注、评级注都写了",
          all(cp.rules.get(k) for k in ("史实约束", "地名注", "评级注")))

    # 前情那句兵力要对得上账 —— 改过兵力却忘改文案，这个坑汉中踩过一次
    order = cp.prologue["order"]
    allowed = {a.troops for a in cp.armies.values()} | {
        cp.bloc_troops("wu"), cp.bloc_troops("shu")}
    nums = _cn_nums(order)
    bad = [x for x in nums if x not in allowed]
    check("前情那段的兵力数字都能在军队里找到", not bad,
          f"读到的数字 {nums}；对不上的 {bad}")

    print("\n=== ② 正面打不动猇亭 ===")
    taken = routed = 0
    for i in range(20):
        c2 = scenario.load("yiling.json")
        c2.armies["lu_xun"].state = ArmyState.MARCH
        ok, res = attack_city(c2, "lu_xun", "xiaoting", rng=random.Random(i))
        taken += 1 if res.get("city_taken") else 0
        routed += 1 if c2.armies["lu_xun"].state is ArmyState.ROUT else 0
    check("两万六千仰攻猇亭，二十次一次也没打下来", taken == 0, f"{taken}/20")
    check("而且多半是自己先溃（所以不能靠硬打）", routed >= 15, f"{routed}/20 次溃")

    pa = army_power(cp, cp.armies["lu_xun"])
    pd = army_power(cp, cp.armies["liu_main"], cp.cities["xiaoting"])
    check("强度比远低于五五开", pa / (pa + pd) < 0.35,
          f"攻 {pa:,.0f} / 守 {pd:,.0f} = {pa / (pa + pd):.0%}")

    print("\n=== ③ 史实闸门：刘备不攻夷陵 ===")
    # 史书上他一次也没并力攻过夷陵 —— 他要的是吴军出来，不是拿八万人去填山城
    why = ai.gate_reason(cp, "shu", cp.cities["yiling"],
                         cp.armies["liu_main"].troops, cp.armies["lu_xun"].troops)
    check("刘备的 AI 被闸门挡在夷陵之外", bool(why), why or "（没有被挡）")

    # 反证：把守拙拆掉，AI 就会出手 —— 否则"被挡住"可能只是它本来就不想打
    c4 = scenario.load("yiling.json")
    c4.rules["AI"]["守拙"] = []
    c4.script["beats"] = []
    s4 = GameSession(c4)
    for _ in range(8):
        if s4.is_over:
            break
        s4.next_turn()
    hurt = cp.armies_of("wu") and any(
        a.troops < scenario.load("yiling.json").armies[a.id].troops
        for a in c4.armies_of("wu"))
    check("拆掉守拙，蜀军立刻动手（证明闸门真的在挡）", hurt,
          " / ".join(f"{a.name}{a.troops:,}" for a in c4.armies_of("wu")))

    print("\n=== ④ 火攻：一营起火，四十营皆燃 ===")
    c5, _ev, _log = _play(_hist)
    # 走到火攻那一步之前，先单独看这一下砸了多少
    c6 = scenario.load("yiling.json")
    beat6 = next(b for b in c6.script["beats"] if b["id"] == "huo")
    opt6 = next(o for o in beat6["options"] if o["id"] == "huo")
    d_troops = sum(-e["delta"] for e in opt6["effects"]
                   if e.get("type") == "troops" and e.get("army") == "liu_main")
    d_morale = sum(-e["delta"] for e in opt6["effects"]
                   if e.get("type") == "morale" and e.get("faction") == "shu")
    check("火攻一战折掉刘备中军两万四千人", d_troops == 24000, f"{d_troops:,}")
    check("火攻把蜀军全军士气砸掉三十二点（全篇最大的一档）",
          d_morale == 32, f"-{d_morale}")
    check("猇亭随火易主（四十余营尽为吴有）",
          c5.cp.cities["xiaoting"].faction_id == "wu",
          c5.cp.cities["xiaoting"].faction_id)
    check("沙摩柯的五溪蛮随营烧尽",
          c5.cp.armies["sha_moke"].troops == 0
          or c5.cp.armies["sha_moke"].state is ArmyState.ROUT,
          f"{c5.cp.armies['sha_moke'].troops:,} / {c5.cp.armies['sha_moke'].state.value}")

    print("\n=== ⑤ 胜负吃的是士气，不是人头 ===")
    # 逐回合看刘备中军的士气：必须一路往下，而且最大的一跌在火攻那一回合
    cp7 = scenario.load("yiling.json")
    s7 = GameSession(cp7)
    curve = [cp7.armies["liu_main"].morale]
    drops = []
    while not s7.is_over and cp7.turn <= 9:
        b = s7.beat
        if b is not None:
            p = _hist(b, [o for o in s7.options() if o["available"]])
            if p:
                s7.choose(p["id"])
        s7.next_turn()
        cur = cp7.armies["liu_main"].morale
        drops.append(cur - curve[-1])
        curve.append(cur)
    check("刘备中军的士气一路往下（不是忽高忽低）",
          all(d <= 0 for d in drops), " → ".join(str(x) for x in curve))
    check("跌得最狠的那一档就是火攻（三十二点）",
          min(drops) <= -32, f"最狠 {min(drops)}，曲线 {curve}")
    check("最后是士气归零而散，不是被砍光",
          cp7.armies["liu_main"].state is ArmyState.ROUT and cp7.armies["liu_main"].troops > 0,
          f"士气 {cp7.armies['liu_main'].morale} / 余兵 {cp7.armies['liu_main'].troops:,}")
    check("循史打完，蜀军还剩两万人上下（人没死绝，胆先破了）",
          15000 < sum(a.troops for a in c5.cp.armies_of("shu")) < 30000,
          f"余 {sum(a.troops for a in c5.cp.armies_of('shu')):,} / 开局 80,000")
    check("吴军几乎没折损（史书：破四十余营，斩获数万）",
          sum(a.troops for a in c5.cp.armies_of("wu")) >= 48000,
          f"余 {sum(a.troops for a in c5.cp.armies_of('wu')):,}")

    print("\n=== ⑥ 两条赢法，一个输 ===")
    got = {}
    for name, fn in (("循史", _hist),
                     ("断粮", _prefer("shui", "duan")),
                     ("纵敌", _prefer("zong", "huan")),
                     ("决战", _prefer("jue")),
                     ("另途", _alt),
                     ("不决", lambda b, o: None)):
        s, ev, log = _play(fn)
        got[name] = (s, ev, log, _won(s))
        print(f"     {name:4s} T{s.cp.turn:<2} {'赢' if _won(s) else '输'} "
              f"{ev['score']:>3} {ev['grade']}  {' '.join(log)}")

    check("循史能赢（史书那一条走得通）", got["循史"][3])
    check("循史是满分 S", got["循史"][1]["score"] >= 95 and got["循史"][1]["grade"] == "S",
          f"{got['循史'][1]['score']} 分 {got['循史'][1]['grade']}")
    check("循史在第 8 回合收场（夜遁那一夜）", got["循史"][0].cp.turn == 8,
          f"T{got['循史'][0].cp.turn}")
    check("断粮也是赢法（另辟之途，不是史书那条）", got["断粮"][3])
    check("断粮拿不到满分（另途给分，但不是榜首）",
          0 < got["断粮"][1]["score"] < got["循史"][1]["score"],
          f"循史 {got['循史'][1]['score']} / 断粮 {got['断粮'][1]['score']}")
    check("放走刘备（不围）是输 —— 四万人回去了，这仗等于没打完",
          not got["纵敌"][3], got["纵敌"][0].reason[:30])
    check("倾军决战是输", not got["决战"][3])
    check("专挑另途是输", not got["另途"][3])
    check("从不决断是输", not got["不决"][3])

    scores = sorted({v[1]["score"] for v in got.values()})
    check("分数拉得开（榜首与垫底差 40 分以上）",
          max(scores) - min(scores) >= 40, str(scores))

    # 两条赢法要稳：各跑五遍，回合与分数不该跳
    for name, fn in (("循史", _hist), ("断粮", _prefer("shui", "duan"))):
        runs = [_play(fn) for _ in range(5)]
        turns = {r[0].cp.turn for r in runs}
        scs = {r[1]["score"] for r in runs}
        check(f"{name}五次重跑，回合与分数都稳",
              len(turns) == 1 and len(scs) == 1, f"T{turns} {scs}")

    print("\n=== ⑦ 旗标链：一步错，火就点不着 ===")
    from core import story

    c8 = scenario.load("yiling.json")
    b6 = next(b for b in c8.script["beats"] if b["id"] == "huo")
    o_fire = next(o for o in b6["options"] if o["id"] == "huo")
    ok0, why0 = story.check_requires(c8, o_fire)
    check("开局时「火攻」点不亮", not ok0, why0)

    # 链子：探营 -> 识破诱兵 -> 等到兵疲 -> 才能举火
    story.add_flag(c8, "guanzhen")
    o_shipo = next(o for b in c8.script["beats"] if b["id"] == "youbing"
                   for o in b["options"] if o["id"] == "shipo")
    ok1, _ = story.check_requires(c8, o_shipo)
    check("探过营，「识破诱兵」才亮", ok1)

    o_dai = next(o for b in c8.script["beats"] if b["id"] == "kushu"
                 for o in b["options"] if o["id"] == "dai")
    ok2, why2 = story.check_requires(c8, o_dai)
    check("没识破诱兵，「再等一等」仍不亮（诸将先乱）", not ok2, why2)

    story.add_flag(c8, "shipo")
    ok3, _ = story.check_requires(c8, o_dai)
    check("识破了，才按得住诸将", ok3)

    ok4, why4 = story.check_requires(c8, o_fire)
    check("还没等到兵疲，「火攻」仍不亮（烧的是空营）", not ok4, why4)

    story.add_flag(c8, "bipu")
    ok5, _ = story.check_requires(c8, o_fire)
    check("探营 + 识破 + 等到六月，三环齐了火才点得着", ok5)

    # 断粮那条岔路要独立：没有军心，就分不出船
    c9 = scenario.load("yiling.json")
    b6b = next(b for b in c9.script["beats"] if b["id"] == "huo")
    o_shui = next(o for o in b6b["options"] if o["id"] == "shui")
    ok6, why6 = story.check_requires(c9, o_shui)
    check("诸将未服时，「水军断粮」不亮", not ok6, why6)
    story.add_flag(c9, "junxin")
    ok7, _ = story.check_requires(c9, o_shui)
    check("按剑止住诸将，水军才分得出来", ok7)

    # 两条岔路不许串味：烧了营的人不该还能去断粮，反之亦然
    json_ok = True
    for bid, oid in (("mashan", "wei"), ("mashan", "duan")):
        cA = scenario.load("yiling.json")
        cB = scenario.load("yiling.json")
        bA = next(b for b in cA.script["beats"] if b["id"] == bid)
        oA = next(o for o in bA["options"] if o["id"] == oid)
        nA, _ = story.check_requires(cA, oA)
        story.add_flag(cB, "huo" if oid == "wei" else "duanliang")
        bB = next(b for b in cB.script["beats"] if b["id"] == bid)
        oB = next(o for o in bB["options"] if o["id"] == oid)
        nB, _ = story.check_requires(cB, oB)
        json_ok &= (not nA) and nB
    check("「围马鞍山」与「粮尽尾击」各认各的旗标，不串味", json_ok)


def ui(shots: bool):
    import pygame

    from core import progress as prog
    from core import save as savemod
    from core import settings as pref
    from ui import history, prepare, prologue, scene
    from ui.app import App

    real_save, real_pref, real_prog = savemod.SAVE_DIR, pref.PATH, prog.PATH
    tmp = savemod.ROOT / "data" / "saves" / "_yilingtest"
    shutil.rmtree(tmp, ignore_errors=True)
    savemod.SAVE_DIR = tmp
    pref.PATH = tmp / "_pref.json"
    prog.PATH = tmp / "_progress.json"

    try:
        print("\n=== ⑧ 界面 ===")
        app = App()
        app.pick = "yiling"
        lay = prepare.layout(app)
        prepare.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_yiling_select.png")
        check("列表里夷陵已编成",
              next(c for c in app.catalog if c["id"] == "yiling")["available"])
        check("能从列表开局", app.start_campaign("yiling"))
        check("开局先给前情", app.scene == "prologue")

        lay = prologue.layout(app)
        prologue.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_yiling_prologue.png")
        check("前情列了两方形势", len(app.prologue["factions"]) == 2)

        app.do("begin")
        check("入局进战场", app.scene == "game" and app.session is not None)
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()

        app.refresh()
        app.modal = None
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_yiling_map.png")

        rows = lay["army_rows"]
        check("八支部队都排出了行", len(rows) == 8, f"{len(rows)} 行")
        check("最后一行没有溢出侧栏", rows[-1]["rect"].bottom <= scene.SIDE.bottom - 4,
              f"bottom={rows[-1]['rect'].bottom} / 面板 {scene.SIDE.bottom}")
        check("行高没被压到 44 以下",
              all(r["base_h"] >= 44 for r in rows), f"{rows[0]['base_h']}px")

        hits = lay["city_hits"]
        check("八座城都排上了地图", len(hits) == 8, f"{len(hits)} 个")
        inner = lay["map"]["inner"]
        check("城池标记都在地图内框里",
              all(inner.contains(h["rect"]) for h in hits),
              ", ".join(h["id"] for h in hits if not inner.contains(h["rect"])))

        # ---------- 地图上那一层：标签不许重叠、不许压城名 ----------
        # 这条是夷陵逼出来的。前七场只验了"侧栏行不溢出、城池在框内"，
        # 图上的部队标签谁也没验过 —— 而它的排法（四个候选位 + 遮挡分）
        # 恰恰最容易在"同城三支 + 邻近还有一城"时崩掉。
        tags = lay.get("army_tags") or []
        check("八支部队标签都画出来了", len(tags) == 8, f"{len(tags)} 个")
        clash = []
        for i in range(len(tags)):
            for j in range(i + 1, len(tags)):
                c2 = tags[i]["rect"].clip(tags[j]["rect"])
                if c2.width > 0 and c2.height > 0:
                    clash.append(f"{tags[i]['id']}×{tags[j]['id']}")
        check("部队标签互不重叠", not clash, ", ".join(clash))

        from ui import theme
        fn, fs = theme.font(15, True), theme.font(12)
        covered = []
        for t in tags:
            for c in app.snap["cities"]:
                p = lay["map"]["pos"][c["id"]]
                sub = f"粮{c['store']}" if c["store"] > 0 else ""
                bw = max(fn.size(c["name"])[0], fs.size(sub)[0] if sub else 0)
                r = pygame.Rect(p[0] - bw // 2, p[1] + 19, bw, 38)
                c2 = t["rect"].clip(r)
                if c2.width > 0 and c2.height > 0:
                    covered.append(f"{t['id']}压{c['name']}")
        check("部队标签不压城名与「粮 xxx」", not covered, ", ".join(covered))

        app.on_click(rows[0]["rect"].center, scene.layout(app))
        check("点军队行能选中", app.selected == rows[0]["id"], str(app.selected))
        app.selected = None

        # ---------- 决断链：火攻那一屏，链没走完就该灰着 ----------
        from core import scenario as scen
        from core import story

        cA = scen.load("yiling.json")
        cA.turn = 6
        for b in cA.script["beats"]:
            if int(b.get("turn", 1)) < 6:
                cA.story.append("beat:" + b["id"])
        app.session.cp = cA
        app.refresh()
        app.modal = {"kind": "beat"}
        lay2 = scene.layout(app)
        scene.draw(app.screen, app, lay2)
        if shots:
            pygame.image.save(app.screen, "assets/ui_yiling_grayed.png")
        opts = app.snap["beat"]["options"] if app.snap["beat"] else []
        fire = next((o for o in opts if o["id"] == "huo"), None)
        check("链没走完时，「火攻」灰着但看得见", fire is not None and not fire["available"])
        check("灰掉时给的是人话，不是「条件不足」",
              bool(fire and fire.get("why")) and "条件不足" not in (fire or {}).get("why", ""),
              (fire or {}).get("why", ""))

        story.add_flag(cA, "guanzhen")
        story.add_flag(cA, "shipo")
        story.add_flag(cA, "bipu")
        app.refresh()
        lay3 = scene.layout(app)
        scene.draw(app.screen, app, lay3)
        if shots:
            pygame.image.save(app.screen, "assets/ui_yiling_fire.png")
        fire2 = next((o for o in (app.snap["beat"] or {}).get("options", [])
                      if o["id"] == "huo"), None)
        check("三环齐了，「火攻」就亮起来", bool(fire2 and fire2["available"]),
              (fire2 or {}).get("why", ""))

        # ---------- 一路打到结束 ----------
        app = App()
        app.pick = "yiling"
        app.start_campaign("yiling")
        app.do("begin")
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()

        def pick_hist():
            bb = app.session.beat
            if not bb:
                return
            raw = next(r for r in app.session.cp.script["beats"] if r["id"] == bb["id"])
            want = next((o["id"] for o in raw["options"] if o.get("historical")), None)
            p = next((o for o in app.session.options() if o["available"] and o["id"] == want), None)
            if p:
                app.do("choose", p["id"])
            else:
                app.do("skip")

        for _ in range(20):
            if app.session.is_over:
                break
            pick_hist()
            app.modal = None
            app.advance_turn()

        check("能一路点到战役结束", app.session.is_over,
              f"第 {app.session.cp.turn} 回合 / {app.session.reason}")
        if app.modal and app.modal["kind"] == "over":
            check("结束时有结算弹窗", True, app.modal["winner"])
            ev = app.modal.get("score") or {}
            check("结算里带本局评分", ev.get("score", 0) > 0,
                  f"{ev.get('score')} 分 · {ev.get('grade')} 级")
            check("结算里写了五条分项", len(ev.get("items") or []) == 5)
            check("评级注用的是夷陵自己那套（不是「史书怎么写你就怎么打」）",
                  "等" in (ev.get("comment") or "") or "风" in (ev.get("comment") or ""),
                  ev.get("comment", "")[:24])
            if shots:
                lay4 = scene.layout(app)
                scene.draw(app.screen, app, lay4)
                pygame.image.save(app.screen, "assets/ui_yiling_result.png")

        # ---------- 战史 ----------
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
                lx = history.layout(app)
                history.draw(app.screen, app, lx)
                pygame.image.save(app.screen, f"assets/ui_yiling_history{i + 1}.png")
    finally:
        savemod.SAVE_DIR, pref.PATH, prog.PATH = real_save, real_pref, real_prog
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    quiet = "--quiet" in sys.argv
    print("=" * 62)
    print("  夷陵之战 · 自检")
    print("=" * 62)
    logic()
    ui(shots=not quiet)
    print("\n" + "=" * 62)
    if FAIL:
        print(f"  {PASS} 项通过，{FAIL} 项失败")
    else:
        print(f"  全部 {PASS} 项通过")
    print("=" * 62)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
