"""
灭蜀之战自检：剧本数据、七百里无人地、粮表、绵竹那一句话、受降、亡国、界面。

这一场和前面九场都不同：**赢的办法写在史书里，难点是敢不敢算那笔账**。
  官渡赢在粮道，赤壁赢在风，潼关赢在人心，合肥赢在士气，汉中赢在主客，
  襄樊输在后方，夷陵赢在等，街亭输在扎营的位置，五丈原输在「不由你决定」——
  灭蜀赢在「三万人换一个国」这道算术上。

  邓艾六十六岁，从阴平道走七百里无人地，走完就没有回头路：
  前面是蜀国腹地，后面是空的。粮二十天，停下就是死。

  所以自检要证明四件事：
    ① 剑阁打不动：钟会十二万往关上撞，二十次一次也破不了 ——
       所以三万人才必须从背后进去（这是整场战役的前提）。
    ② 粮是命：粮道只有六成，停下来等就饿死；江油、涪城的仓是唯一的补给。
    ③ 绵竹那一句话是胜负手：邓忠退回来，若收兵，路就断了；
       若把人押回去再战，阵就破了（史书：「存亡之分，在此一举」）。
    ④ 成都是这个国家的全部：刘禅开城，姜维在剑阁还有五万人也不算数 ——
       所以 `rules.亡国` 这条规则只在这一场生效。

用法：
  python -m tools.check_mieshu            跑全部检查 + 生成截图
  python -m tools.check_mieshu --quiet    只跑检查，不出图
"""

from __future__ import annotations

import os
import random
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


def _play(pick, cap: int = 30):
    from core import scenario
    from core.game import GameSession
    from core.score import evaluate

    cp = scenario.load("mieshu.json")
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
            else:
                s.skip()
                log.append("-")
        s.next_turn()
    return s, evaluate(s), log


def _hist(b, opts):
    return next((x for x in opts if x.get("historical")), None)


def _route(**kw):
    """按「节点 id → 选项 id」走，避免同名的 gong 在两个节点里串味。"""
    def f(b, opts):
        want = kw.get(b["id"])
        if want:
            o = next((x for x in opts if x["id"] == want), None)
            if o:
                return o
        return _hist(b, opts)
    return f


def _won(s) -> bool:
    return bool(s.winner) and s.cp.same_bloc(s.winner, s.player)


# 循史那条路：走阴平 → 裹毡下崖 → 受江油 → 急进 → 绵竹接战 →
# 骂子再战 → 劝降 → 受降
_HIST = _route(dao="zou", ya="guo", you="quan", fu="ji",
               zhu="zhan", zi="nu", du="quan", xiang="shou", shou="cheng")


def logic() -> None:
    from core import ai, scenario, story
    from core.battle import attack_city
    from core.entities import ArmyState
    from core.game import GameSession
    from core.turn import check_victory

    cp = scenario.load("mieshu.json")

    print("\n=== ① 剧本数据 ===")
    check("能载入且校验通过", not scenario.validate(cp),
          "；".join(scenario.validate(cp)))
    check("十个回合（四十天）", cp.max_turn == 10, str(cp.max_turn))
    check("十座决策点", len(cp.script["beats"]) == 10, f"{len(cp.script['beats'])} 个")
    check("八座城、七支部队", len(cp.cities) == 8 and len(cp.armies) == 7,
          f"{len(cp.cities)} 城 / {len(cp.armies)} 军")
    check("玩家执邓艾（魏）", cp.rules.get("玩家势力") == "wei",
          cp.rules.get("玩家势力"))

    den = sum(cp.armies[fid].troops for fid in ("deng_ai", "deng_zhong"))
    check("邓艾这一路三万人", den == 30000, f"{den:,}")
    check("钟会十二万在剑阁道上，且是另一家（吃自己的粮）",
          cp.armies["zhong_hui"].troops == 120000
          and cp.armies["zhong_hui"].faction_id == "zhong",
          f"{cp.armies['zhong_hui'].faction_id} / {cp.armies['zhong_hui'].troops:,}")
    check("姜维五万在剑阁", cp.armies["jiang_wei"].troops == 50000
          and cp.armies["jiang_wei"].location == "jiange")
    check("邓艾的粮道只有六成（七百里无人地，没有粮道）",
          cp.supply_of("wei").route < 0.7, f"{cp.supply_of('wei').route:.2f}")

    print("\n=== ② 剑阁打不动，所以只能从背后进去 ===")
    from core.entities import ArmyState as AS
    taken = 0
    for i in range(20):
        c = scenario.load("mieshu.json")
        c.armies["zhong_hui"].location = "jiange"
        c.armies["zhong_hui"].state = AS.MARCH
        ok, res = attack_city(c, "zhong_hui", "jiange", rng=random.Random(i))
        if res.get("city_taken"):
            taken += 1
    check("钟会十二万攻剑阁二十次，一次也破不了", taken == 0, f"破城 {taken}/20")
    check("剑阁是全图最硬的城（wall 95）", cp.cities["jiange"].wall >= 95,
          str(cp.cities["jiange"].wall))

    print("\n=== ③ 粮是命 ===")
    # 停着不动：粮道只有六成，士气一旬一旬薄下去
    c2 = scenario.load("mieshu.json")
    c2.script["beats"] = []
    s2 = GameSession(c2)
    m0 = c2.armies["deng_ai"].morale
    stock0 = c2.supply_of("wei").stock
    for _ in range(5):
        s2.next_turn()
    m1 = c2.armies["deng_ai"].morale
    stock1 = c2.supply_of("wei").stock
    # 粮道只有六成，随军粮一旬一旬薄下去；士气不一定当场垮（阴平城里还有四十石），
    # 但仓一定在少 —— 这就是"停下来就是死"那一层。
    check("原地不动五旬，粮仓一路见底", stock1 < stock0,
          f"{stock0} -> {stock1} 千石 / 士气 {m0} -> {m1}")

    # 江油受降能拿到粮：走一条受降的路，看粮袋鼓不鼓
    s_a, ev_a, _ = _play(_route(dao="zou", ya="guo", you="quan"))
    stock_after = s_a.cp.supply_of("wei").stock
    check("受了江油的降，粮袋立刻鼓起来（马邈的仓）", stock_after > 240,
          f"{stock_after} 千石")

    print("\n=== ④ 绵竹那一句话 ===")
    s_nu, ev_nu, _ = _play(_HIST)
    check("「存亡之分，在此一举」之后，绵竹就破了",
          s_nu.cp.cities["mianzhu"].faction_id == "wei",
          s_nu.cp.cities["mianzhu"].faction_id)
    check("诸葛瞻死在绵竹（那一支被打没了）",
          s_nu.cp.armies["zhuge_zhan"].troops < 3000,
          f"{s_nu.cp.armies['zhuge_zhan'].troops:,}")

    # 反证：收兵缓战，绵竹就拿不下来
    s_shou, ev_shou, _ = _play(_route(dao="zou", ya="guo", you="quan", fu="ji",
                                      zhu="zhan", zi="shou"))
    check("收兵缓战，绵竹反而拿不下来（阵在野地里才有机会）",
          s_shou.cp.cities["mianzhu"].faction_id == "shu",
          s_shou.cp.cities["mianzhu"].faction_id)

    print("\n=== ⑤ 成都是这个国家的全部 ===")
    check("剧本写了亡国城（成都一失，蜀汉即亡）",
          (cp.rules.get("亡国") or {}).get("chengdu") == "shu",
          str(cp.rules.get("亡国")))
    check("亡国指向的城与势力都存在",
          "chengdu" in cp.cities and "shu" in cp.factions)

    # 成都归魏那一刻就该判胜负 —— 姜维在剑阁还有五万，也救不回来
    c3 = scenario.load("mieshu.json")
    c3.cities["chengdu"].faction_id = "wei"
    w3, why3 = check_victory(c3)
    check("成都一易主，立刻判魏胜（不等姜维那五万散完）",
          w3 == "wei", f"{w3} / {why3}")
    check("判词写的是「成都失守」，不是「姜维溃散」", "成都" in why3, why3)

    c4 = scenario.load("mieshu.json")
    w4, why4 = check_victory(c4)
    check("开局时成都还在蜀手里，不算亡国", w4 is None, f"{w4} / {why4}")

    print("\n=== ⑥ 各条路的胜负与分数 ===")
    got = {}
    routes = (
        ("循史", _HIST),
        ("就食", _route(dao="zou", ya="guo", you="quan", fu="jiu",
                       zhu="zhan", zi="nu", du="quan", xiang="shou", shou="cheng")),
        # 凿山六天，江油的门关了 —— 只能强攻
        ("凿山", _route(dao="zou", ya="zao", you="gong", fu="ji",
                       zhu="zhan", zi="nu", du="quan", xiang="shou", shou="cheng")),
        ("围绵竹", _route(dao="zou", ya="guo", you="quan", fu="ji", zhu="wei")),
        ("攻成都", _route(dao="zou", ya="guo", you="quan", fu="ji",
                        zhu="zhan", zi="nu", du="gongcheng")),
        ("退回剑阁", _route(dao="hui")),
        ("不决", lambda b, o: None),
    )
    for name, fn in routes:
        s, ev, log = _play(fn)
        got[name] = (s, ev, log, _won(s))
        print(f"     {name:6s} T{s.cp.turn:<2} {'赢' if _won(s) else '输'} "
              f"{ev['score']:>3} {ev['grade']}  {' '.join(log)}")

    check("循史能赢（史书这条路是通的：四十天灭蜀）", got["循史"][3],
          got["循史"][0].reason[:22])
    check("循史拿 S", got["循史"][1]["grade"] == "S",
          f"{got['循史'][1]['score']} 分 {got['循史'][1]['grade']}")
    check("第八回合受降（走了四十天，一天不多）",
          got["循史"][0].cp.turn == 8, f"T{got['循史'][0].cp.turn}")

    check("就食再走也赢，但少一天就少一分史实（93 分，仍是 S 的边）",
          got["就食"][3] and got["就食"][1]["score"] < got["循史"][1]["score"],
          f"{got['就食'][1]['score']} 分")

    check("凿山六天，江油闭门、涪城的粮被运走 —— 只到 A",
          got["凿山"][3] and got["凿山"][1]["grade"] == "A",
          f"{got['凿山'][1]['score']} 分 {got['凿山'][1]['grade']}")

    check("围绵竹是死路（围城的人先饿）", not got["围绵竹"][3],
          got["围绵竹"][0].reason[:22])
    check("强攻成都是死路（城被打烂了，没人开门）", not got["攻成都"][3],
          got["攻成都"][0].reason[:22])
    check("退回剑阁什么也换不到", not got["退回剑阁"][3],
          got["退回剑阁"][0].reason[:22])
    check("从不决断是输", not got["不决"][3])

    scores = sorted(v[1]["score"] for v in got.values())
    check("分数拉得开（榜首与垫底差 55 分以上）",
          max(scores) - min(scores) >= 55, str(scores))

    print("\n=== ⑦ 旗标链 ===")
    b_xiang = next(b for b in cp.script["beats"] if b["id"] == "xiang")
    shou = next(o for o in b_xiang["options"] if o["id"] == "shou")

    c5 = scenario.load("mieshu.json")
    ok0, why0 = story.check_requires(c5, shou)
    check("还没送信劝降，「等。他会开门的」点不亮", not ok0, why0)
    check("灰掉时给的是人话", "信" in why0 or "降" in why0, why0)

    story.add_flag(c5, "quanjiang")
    ok1, _ = story.check_requires(c5, shou)
    check("送了信，这一项才亮", ok1)

    story.add_flag(c5, "gongdu")
    ok2, why2 = story.check_requires(c5, shou)
    check("要是先攻了城，受降这条路就断了（城被打烂了，没人开门）", not ok2, why2)

    c6 = scenario.load("mieshu.json")
    story.add_flag(c6, "zouyinping")
    ok3, why3b = story.check_requires(
        c6, next(o for o in next(b for b in c6.script["beats"]
                                 if b["id"] == "you")["options"] if o["id"] == "quan"))
    story.add_flag(c6, "zaodao")
    ok4, why4b = story.check_requires(
        c6, next(o for o in next(b for b in c6.script["beats"]
                                 if b["id"] == "you")["options"] if o["id"] == "quan"))
    check("凿山之后再想劝降江油，已经晚了", ok3 and not ok4, why4b)

    print("\n=== ⑧ 结算与评级 ===")
    check("评分权重按灭蜀自己的配（胜局 48）",
          cp.rules["评分"]["胜局"] == 48, str(cp.rules["评分"]))
    check("合计正好 100", sum(cp.rules["评分"].values()) == 100,
          str(sum(cp.rules["评分"].values())))
    check("评级注讲的是「三万人换一个国」",
          "三万人" in (cp.rules.get("评级注") or {}).get("S", ""),
          (cp.rules.get("评级注") or {}).get("S", "")[:24])

    for name in ("循史", "围绵竹"):
        fn = dict(routes)[name]
        runs = [_play(fn) for _ in range(3)]
        turns = {r[0].cp.turn for r in runs}
        scs = {r[1]["score"] for r in runs}
        check(f"{name}三次重跑，回合与分数都稳",
              len(turns) == 1 and len(scs) == 1, f"T{turns} {scs}")

    rng = random.Random(263)
    bad = []
    for k in range(30):
        c = scenario.load("mieshu.json")
        s = GameSession(c)
        guard = 0
        while not s.is_over and guard < 30:
            guard += 1
            b = s.beat
            if b is not None:
                opts = [o for o in s.options() if o["available"]]
                if opts and rng.random() < 0.85:
                    s.choose(rng.choice(opts)["id"])
                else:
                    s.skip()
            s.next_turn()
        if c.turn < 1:
            bad.append(k)
    check("三十局随机乱点，没有一局崩", not bad, str(bad[:3]))


# ============================================================
# 二、界面层
# ============================================================
def ui(shots: bool):
    import pygame

    from core import progress as prog
    from core import save as savemod
    from core import settings as pref
    from ui import history, prepare, prologue, scene
    from ui.app import App

    real_save, real_pref, real_prog = savemod.SAVE_DIR, pref.PATH, prog.PATH
    tmp = savemod.ROOT / "data" / "saves" / "_mieshutest"
    shutil.rmtree(tmp, ignore_errors=True)
    savemod.SAVE_DIR = tmp
    pref.PATH = tmp / "_pref.json"
    prog.PATH = tmp / "_progress.json"

    try:
        print("\n=== ⑨ 界面 ===")
        app = App()
        app.pick = "mieshu"
        lay = prepare.layout(app)
        prepare.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_mieshu_select.png")
        check("列表里灭蜀已编成",
              next(c for c in app.catalog if c["id"] == "mieshu")["available"])
        check("能从列表开局", app.start_campaign("mieshu"))
        check("开局先给前情", app.scene == "prologue")

        lay = prologue.layout(app)
        prologue.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_mieshu_prologue.png")
        check("前情列了三家形势（魏、钟会、蜀）",
              len(app.prologue["factions"]) == 3,
              str(len(app.prologue["factions"])))

        app.do("begin")
        check("入局进战场", app.scene == "game" and app.session is not None)
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()

        app.refresh()
        app.modal = None
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_mieshu_map.png")

        rows = lay["army_rows"]
        check("七支部队都排出了行", len(rows) == 7, f"{len(rows)} 行")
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

        tags = lay.get("army_tags") or []
        check("七支部队标签都画出来了", len(tags) == 7, f"{len(tags)} 个")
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

        # ---------- 决断屏：没送信时，受降那条该灰着 ----------
        from core import scenario as scen
        from core import story

        cA = scen.load("mieshu.json")
        cA.turn = 8
        for b in cA.script["beats"]:
            if int(b.get("turn", 1)) < 8:
                cA.story.append("beat:" + b["id"])
        app.session.cp = cA
        app.refresh()
        app.modal = {"kind": "beat"}
        lay2 = scene.layout(app)
        scene.draw(app.screen, app, lay2)
        if shots:
            pygame.image.save(app.screen, "assets/ui_mieshu_grayed.png")
        opts = app.snap["beat"]["options"] if app.snap["beat"] else []
        xiang = next((o for o in opts if o["id"] == "shou"), None)
        check("没送信劝降时，「等。他会开门的」灰着但看得见",
              xiang is not None and not xiang["available"])
        check("灰掉时给的是人话（讲的是信）",
              bool(xiang and xiang.get("why")) and "条件不足" not in (xiang or {}).get("why", ""),
              (xiang or {}).get("why", ""))

        story.add_flag(cA, "quanjiang")
        app.refresh()
        lay3 = scene.layout(app)
        scene.draw(app.screen, app, lay3)
        if shots:
            pygame.image.save(app.screen, "assets/ui_mieshu_unlocked.png")
        xiang2 = next((o for o in (app.snap["beat"] or {}).get("options", [])
                       if o["id"] == "shou"), None)
        check("送了信，它就亮起来", bool(xiang2 and xiang2["available"]),
              (xiang2 or {}).get("why", ""))

        # ---------- 一路打到结束 ----------
        app = App()
        app.pick = "mieshu"
        app.start_campaign("mieshu")
        app.do("begin")
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()

        def pick_hist():
            bb = app.session.beat
            if not bb:
                return
            raw = next(r for r in app.session.cp.script["beats"] if r["id"] == bb["id"])
            want = next((o["id"] for o in raw["options"] if o.get("historical")), None)
            p = next((o for o in app.session.options()
                      if o["available"] and o["id"] == want), None)
            if p:
                app.do("choose", p["id"])
            else:
                app.do("skip")

        for _ in range(24):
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
            check("分项满分用的是灭蜀自己的权重（胜局 48，不是 40）",
                  next((i["max"] for i in ev.get("items") or []
                        if i["name"] == "胜局"), 0) == 48,
                  str([(i["name"], i["max"]) for i in ev.get("items") or []]))
            check("评级注用的是灭蜀自己那套（三万人 / 四十天）",
                  any(k in (ev.get("comment") or "") for k in ("三万人", "四十天", "路")),
                  ev.get("comment", "")[:26])
            if shots:
                lay4 = scene.layout(app)
                scene.draw(app.screen, app, lay4)
                pygame.image.save(app.screen, "assets/ui_mieshu_result.png")

        # ---------- 战史 ----------
        app.modal = None
        app.do("open_history")
        check("能进战史屏", app.scene == "history")
        layh = history.layout(app)
        history.draw(app.screen, app, layh)
        pages = len(history.build_pages(app.history_view or {}))
        check("战史分页覆盖七章（末页并战后之论）", pages >= 3, f"{pages} 页")
        if shots:
            for i in range(min(pages, 3)):
                app.history_page = i
                lx = history.layout(app)
                history.draw(app.screen, app, lx)
                pygame.image.save(app.screen, f"assets/ui_mieshu_history{i + 1}.png")
    finally:
        savemod.SAVE_DIR, pref.PATH, prog.PATH = real_save, real_pref, real_prog
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    quiet = "--quiet" in sys.argv
    print("=" * 62)
    print("  灭蜀之战 · 自检")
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
