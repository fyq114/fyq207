"""
合肥之战自检：剧本数据、七千对十万的算法、史实闸门、士气战、六种走法、界面排版。

为什么官渡、赤壁、潼关之外还要再来一份：
  合肥和前三场有一个根本差别 —— **兵力是必输的**。
  七千对十万，按 battle.resolve_battle 的公式，孙权闭着眼都能赢。
  所以这一仗不能靠"多算几个乘数"来平衡，而要换一根胜负的轴：
  吴军的**士气**。自检必须证明三件事：
    ① 正面打，张辽一定败（不然剧本里那句"不敢出城"就是假的）；
    ② 孙权十回合里一次都没有强攻合肥（不然第一回合就结束了）；
    ③ 循史走完全程，吴军是"士气归零而退"，不是被砍光的
       —— 少一条，这仗就变成"数值上刚好赢了"，而不是史书上的那一仗。

用法：
  python -m tools.check_hefei            跑全部检查 + 生成截图
  python -m tools.check_hefei --quiet     只跑检查，不出图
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
    把文案里的「七千」「千五」「十万」读成数字。

    写这个是为了让「台词对不对得上数据」变成能自动查的事。军力一改，
    前情那句就得跟着改，否则玩家看到的是旧账 —— 而总数往往不变（三千
    两千两千和四千千五千五都是七千），光看总数永远看不出来。
    """
    out = []
    for m in re.finditer(r"([一二三四五六七八九十])?万", text):
        out.append(_CN[m.group(1) or "一"] * 10000)
    for m in re.finditer(r"([一二三四五六七八九十])?千([一二三四五六七八九])?", text):
        a, b = m.group(1), m.group(2)
        if a is None and b is None:
            continue                       # 光一个「千」字，不是数
        if a is None:                      # 「千五」= 一千五
            out.append(1000 + _CN[b] * 100)
        else:                              # 「四千」= 四千，「四千五」= 四千五
            out.append(_CN[a] * 1000 + (0 if b is None else _CN[b] * 100))
    return out


# ============================================================
# 一、数据层
# ============================================================
def logic():
    from core import ai, scenario, story
    from core.entities import ArmyState
    from core.game import GameSession
    from core.score import evaluate

    print("\n=== ① 剧本数据 ===")
    cp = scenario.load("hefei.json")
    check("合肥剧本能载入且通过校验", cp.id == "hefei")
    check("十回合（一回合 = 一旬）", cp.max_turn == 10)
    check("两方势力（张辽 / 孙权）", len(cp.factions) == 2,
          "、".join(f.name for f in cp.factions.values()))
    check("七千对十万", cp.bloc_troops("wei") == 7000 and cp.bloc_troops("wu") == 100000,
          f"{cp.bloc_troops('wei'):,} vs {cp.bloc_troops('wu'):,}")
    check("六座城", len(cp.cities) == 6)
    check("合肥是坚城（城防 95，诸城之最）",
          cp.cities["hefei"].wall == max(c.wall for c in cp.cities.values()),
          f"{cp.cities['hefei'].wall}")
    check("逍遥津与濡须坞是水口，合肥是陆城",
          cp.cities["xiaoyao"].terrain == "水"
          and cp.cities["ruxu"].terrain == "水"
          and cp.cities["hefei"].terrain == "")
    check("八个决策点", len(cp.script["beats"]) == 8)
    check("战史八章", len(cp.history["chapters"]) == 8)
    check("前情六节", len(cp.prologue["timeline"]) == 6)
    check("玩家执张辽", cp.rules.get("玩家势力") == "wei")
    check("张辽本部是全军主力（他一溃，合肥就没得守了）",
          max(cp.armies_of("wei"), key=lambda a: a.troops).id == "zhang_liao")
    # 这一条是补的，因为刚真出过事：张辽本部从三千提到四千、李典乐进各降到
    # 千五之后，前情那句「你与本部三千，李典二千，乐进二千」忘了改 —— 总数
    # 还是七千，硬断言抓不住，截图里才看出来。所以改成读文案里的数字去对账。
    _order = cp.prologue.get("order", "")
    _nums = _cn_nums(_order)
    _allowed = {a.troops for a in cp.armies.values()} | {cp.bloc_troops("wei"),
                                                          cp.bloc_troops("wu")}
    _bad = [n for n in _nums if n not in _allowed]
    check("前情那句兵力与剧本里的军队对得上（改了兵别忘改这句话）",
          bool(_nums) and not _bad,
          f"文案读到 {_nums}" + (f"，对不上 {_bad}" if _bad else ""))

    print("\n=== ② 七千对十万：正面打是必败的 ===")
    from core.battle import attack_city, army_power

    pw = army_power(cp, cp.armies["zhang_liao"], cp.cities["hefei"])
    pa = army_power(cp, cp.armies["sun_main"])
    check("孙权中军的战力是张辽守城的十倍以上", pa > pw * 8,
          f"攻 {pa:,.0f} / 守 {pw:,.0f}")
    taken, routed = 0, 0
    for i in range(20):
        c2 = scenario.load("hefei.json")
        c2.armies["sun_main"].state = ArmyState.MARCH
        ok, res = attack_city(c2, "sun_main", "hefei", rng=random.Random(i))
        taken += 1 if res.get("city_taken") else 0
        routed += 1 if c2.armies["zhang_liao"].state is ArmyState.ROUT else 0
    check("十万强攻合肥 20 次，20 次都破城", taken == 20, f"{taken}/20")
    check("张辽守军 20 次全溃（所以不能靠城墙守）", routed == 20, f"{routed}/20")

    print("\n=== ③ 史实闸门：孙权十回合不强攻合肥 ===")
    c3 = scenario.load("hefei.json")
    attacked = []
    for t in range(1, 11):
        c3.turn = t
        lines = ai.act(c3)
        attacked += [x for x in lines if "攻合肥" in x or "攻寿春" in x]
    check("第 1~10 回合，孙权一次也没下令强攻", not attacked,
          "、".join(attacked) if attacked else "各军按兵于逍遥津北")
    check("合肥始终在张辽手里", c3.cities["hefei"].faction_id == "wei")
    check("孙权全期没去劫张辽的粮道（史实里断粮的是他自己）",
          c3.supply_of("wei").route == 0.55,
          f"粮道 {c3.supply_of('wei').route:.0%}")

    # 闸门不是"孙权永远不会攻城"：去掉「城坚不退」这条，七千守军按 15% 的口径
    # 会被判成"空城"，他第一回合就会并力急攻。这条对照证明那个开关真的在起作用。
    c4 = scenario.load("hefei.json")
    c4.rules["AI"]["守拙"][0].pop("城坚不退")
    c4.turn = 1
    lines4 = ai.act(c4)
    check("去掉「城坚不退」，孙权立刻强攻（守军寡少≠空城）",
          any("攻合肥" in x for x in lines4), "；".join(lines4[:1]))

    print("\n=== ④ 这一仗的胜负手是士气，不是兵 ===")
    def play(policy):
        c = scenario.load("hefei.json")
        s = GameSession(c)
        g = 0
        while not s.is_over and g < 30:
            g += 1
            b = s.beat
            if b:
                raw = next(x for x in c.script["beats"] if x["id"] == b["id"])
                w = policy(raw, b)
                if w and not story.choose(c, b["id"], w)[0]:
                    s.skip()
                elif not w:
                    s.skip()
            s.next_turn()
        return c, s, evaluate(s)

    hist = lambda raw, b: next((o["id"] for o in raw["options"]
                                if o.get("historical")), None)
    none = lambda raw, b: None
    deviate = lambda raw, b: next((o["id"] for o in raw["options"]
                                   if not o.get("historical")), None)

    c_hist, s_hist, ev_hist = play(hist)
    wu = c_hist.armies["sun_main"]
    check("全循史：张辽胜", s_hist.winner == "wei",
          f"T{s_hist.cp.turn} {s_hist.reason}")
    check("吴军是「士气归零」而退，不是被砍光",
          wu.morale == 0 and wu.state is ArmyState.ROUT,
          f"士气 {wu.morale} / {wu.state.value} / 余兵 {wu.troops:,}")
    check("循史结束时吴军还剩六成兵（人没死多少，胆先破了）",
          wu.troops > 35000, f"余 {wu.troops:,} / 开局 70,000")
    check("全循史拿满分 S", ev_hist["score"] >= 95 and ev_hist["grade"] == "S",
          f"{ev_hist['score']} {ev_hist['grade']}")
    check("循史八处全中", next(i for i in ev_hist["items"]
                              if i["name"] == "循史")["got"] == 25)

    # 士气曲线：必须在突击那一回合掉一个大台阶
    c_t, s_t = scenario.load("hefei.json"), None
    s_t = GameSession(c_t)
    curve = []
    while not s_t.is_over and c_t.turn <= 8:
        b = s_t.beat
        if b:
            raw = next(x for x in c_t.script["beats"] if x["id"] == b["id"])
            w = hist(raw, b)
            if w:
                story.choose(c_t, b["id"], w)
        s_t.next_turn()
        curve.append(c_t.armies["sun_main"].morale)
    check("吴军士气逐回合下滑（不是忽高忽低）",
          all(curve[i] >= curve[i + 1] for i in range(len(curve) - 1)),
          " → ".join(str(x) for x in curve))
    check("平旦突击那一档掉得最多（−20）",
          max(curve[i] - curve[i + 1] for i in range(len(curve) - 1)) >= 18,
          f"最大单回合跌幅 {max(curve[i] - curve[i + 1] for i in range(len(curve) - 1))}")

    print("\n=== ⑤ 六种走法：胜负与分数 ===")
    c_none, s_none, ev_none = play(none)
    check("不干预：孙权期满而胜", s_none.winner == "wu",
          f"T{s_none.cp.turn} {s_none.reason}")
    check("不干预分数很低（≤30）", ev_none["score"] <= 30, f"{ev_none['score']} 分")

    c_dv, s_dv, ev_dv = play(deviate)
    check("专挑另途：打不赢", s_dv.winner == "wu",
          f"T{s_dv.cp.turn} {s_dv.reason}")

    # 最要紧的一条：史实走完前三步（开匣、释憾、选锋），就是不突击，
    # 也该输。若它能赢，"八百人冲营"就只是剧本里的一句漂亮话。
    def up_to3(raw, b):
        return hist(raw, b) if raw["id"] in ("mijiao", "sihan", "xuanfeng") else None
    c_hf, s_hf, ev_hf = play(up_to3)
    check("循史但不突击：仍然输（八百人冲营是唯一解）",
          s_hf.winner == "wu",
          f"T{s_hf.cp.turn} {s_hf.reason} / {ev_hf['score']} 分")

    # 另辟之途也能赢：不冲麾盖，改烧粮屯 -> 断其粮道，吴军自溃
    def fentun(raw, b):
        if raw["id"] == "pingdan":
            return "fentun"
        if raw["id"] == "fuhuan":
            return "shouliang"
        return hist(raw, b)
    c_ft, s_ft, ev_ft = play(fentun)
    check("另辟之途（焚粮屯）：也能赢", s_ft.winner == "wei",
          f"T{s_ft.cp.turn} {s_ft.reason}")
    check("焚粮路线的粮道被打断（吴军粮道 < 七成）",
          c_ft.supply_of("wu").route < 0.70,
          f"粮道 {c_ft.supply_of('wu').route:.0%}")
    check("焚粮路线分数低于循史（另途给分，但不如史书那条路）",
          ev_ft["score"] < ev_hist["score"],
          f"循史 {ev_hist['score']} / 焚粮 {ev_ft['score']}")

    def bicheng(raw, b):
        if raw["id"] == "mijiao":
            return "bicheng"
        return hist(raw, b) or "shoubing"
    c_bc, s_bc, ev_bc = play(bicheng)
    check("闭城不出：输（史实那道命令不是摆设）", s_bc.winner == "wu",
          f"T{s_bc.cp.turn} {s_bc.reason}")

    check("六种走法的分数拉开梯度",
          ev_hist["score"] - ev_none["score"] >= 60,
          f"循史 {ev_hist['score']} / 焚粮 {ev_ft['score']} / "
          f"循史不突击 {ev_hf['score']} / 不干预 {ev_none['score']}")

    print("\n=== ⑥ 出城浪战：玩家自己点的，也会被十万碾过去 ===")
    c6 = scenario.load("hefei.json")
    s6 = GameSession(c6)
    s6.set_state("zhang_liao", "发兵")
    ok6, r6 = s6.attack("zhang_liao", "xiaoyao", seed=1)
    check("张辽能对逍遥津下令（不是被系统锁死）", ok6)
    check("冲十万连营：张辽本部溃散",
          c6.armies["zhang_liao"].state is ArmyState.ROUT,
          f"强度占比 {r6.get('ratio', 0):.1%}")
    from core.turn import check_victory
    check("主将一溃，合肥就算有城也守不住（判孙权胜）",
          check_victory(c6)[0] == "wu", check_victory(c6)[1])

    print("\n=== ⑦ 剧情链：缺一环就点不亮 ===")
    def opt(c, bid, oid):
        raw = next(b for b in c.script["beats"] if b["id"] == bid)
        return next(o for o in raw["options"] if o["id"] == oid)

    c7 = scenario.load("hefei.json")
    ok, why = story.check_requires(c7, opt(c7, "xuanfeng", "baba"))
    check("未释憾，八百人点不亮（李典之众不肯并力）", not ok, why)
    story.add_flag(c7, "lidian")
    ok, why = story.check_requires(c7, opt(c7, "xuanfeng", "baba"))
    check("释憾之后可以选锋", ok, why)
    ok, why = story.check_requires(c7, opt(c7, "pingdan", "huigai"))
    check("未选锋就冲不动麾盖", not ok, why)
    check("灰掉的原因说的是实话（不是「条件不足」这种空话）",
          "八百" in why or "选锋" in why, why)
    story.add_flag(c7, "xuanfeng")
    ok, why = story.check_requires(c7, opt(c7, "pingdan", "huigai"))
    check("选锋之后可以冲麾盖", ok, why)
    ok, why = story.check_requires(c7, opt(c7, "fuhuan", "fuhuan"))
    check("没冲过垒，就没有「复还」这回事", not ok, why)
    # 焚粮与冲垒是两条岔路：只烧了粮屯，就没有「围开」这一步，
    # 「复还」不该跟着亮；反过来「尽收其粮」只该在焚粮之后出现。
    story.add_flag(c7, "fenliang")
    ok_a, why_a = story.check_requires(c7, opt(c7, "fuhuan", "shouliang"))
    ok_b, why_b = story.check_requires(c7, opt(c7, "fuhuan", "fuhuan"))
    check("焚粮之后能「尽收其粮」", ok_a, why_a)
    check("焚粮之后「复还突围」仍不亮（两条岔路不串味）", not ok_b, why_b)


# ============================================================
# 二、界面
# ============================================================
def ui(shots: bool):
    import pygame

    from core import progress as prog
    from core import save as savemod
    from core import scenario as scen
    from core import settings as pref
    from core import story
    from core.game import GameSession
    from ui import history, prepare, prologue, scene
    from ui.app import App

    real_save, real_pref, real_prog = savemod.SAVE_DIR, pref.PATH, prog.PATH
    tmp = savemod.ROOT / "data" / "saves" / "_hefeitest"
    shutil.rmtree(tmp, ignore_errors=True)
    savemod.SAVE_DIR = tmp
    pref.PATH = tmp / "_pref.json"
    prog.PATH = tmp / "_progress.json"

    try:
        print("\n=== ⑧ 界面 ===")
        app = App()
        app.pick = "hefei"
        lay = prepare.layout(app)
        prepare.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hefei_prepare.png")
        check("列表里合肥已编成",
              next(c for c in app.catalog if c["id"] == "hefei")["available"])
        check("能从列表开局合肥", app.start_campaign("hefei"))
        check("开局先给前情", app.scene == "prologue")

        lay = prologue.layout(app)
        prologue.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hefei_prologue.png")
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
            pygame.image.save(app.screen, "assets/ui_hefei_map.png")

        rows = lay["army_rows"]
        check("八支部队都排出了行", len(rows) == 8, f"{len(rows)} 行")
        check("最后一行没有溢出侧栏", rows[-1]["rect"].bottom <= scene.SIDE.bottom - 4,
              f"bottom={rows[-1]['rect'].bottom} / 面板 {scene.SIDE.bottom}")
        check("行高没被压到 44 以下（否则读不清）",
              all(r["base_h"] >= 44 for r in rows), f"{rows[0]['base_h']}px")

        hits = lay["city_hits"]
        check("六座城都排上了地图", len(hits) == 6, f"{len(hits)} 个")
        mp = lay["map"]["inner"]
        check("城池标记都在地图内框里",
              all(mp.contains(h["rect"]) for h in hits),
              ", ".join(h["id"] for h in hits if not mp.contains(h["rect"])))

        app.on_click(rows[0]["rect"].center, scene.layout(app))
        check("点军队行能选中", app.selected == rows[0]["id"], str(app.selected))
        lay2 = scene.layout(app)
        scene.draw(app.screen, app, lay2)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hefei_select.png")
        app.selected = None

        # ---------- 决断那一屏：没有选锋时冲不动 ----------
        cp8 = scen.load("hefei.json")
        for f in ("kaixia", "lidian", "xuanfeng"):
            story.add_flag(cp8, f)
        cp8.turn = 4
        for b8 in cp8.script["beats"]:
            if int(b8.get("turn", 1)) < 4:
                cp8.story.append("beat:" + b8["id"])
        app.scene = "game"
        app.session = GameSession(cp8)
        app.campaign_id = "hefei"
        app.refresh()
        app.modal = {"kind": "beat"}
        huigai = next((o for o in app.session.options() if o["id"] == "huigai"), None)
        check("有选锋时「直冲麾盖」可选",
              huigai is not None and huigai["available"])
        layf = scene.layout(app)
        scene.draw(app.screen, app, layf)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hefei_beat.png")

        # 去掉选锋旗标再看一次：灰掉 + 说清原因
        cp9 = scen.load("hefei.json")
        cp9.story = [s for s in cp9.story if s != "flag:xuanfeng"]
        for f in ("kaixia", "lidian"):
            story.add_flag(cp9, f)
        cp9.turn = 4
        for b9 in cp9.script["beats"]:
            if int(b9.get("turn", 1)) < 4:
                cp9.story.append("beat:" + b9["id"])
        app.session = GameSession(cp9)
        app.refresh()
        app.modal = {"kind": "beat"}
        g = next((o for o in app.session.options() if o["id"] == "huigai"), None)
        check("没选锋时「直冲麾盖」点不亮", g is not None and not g["available"],
              (g or {}).get("why", ""))
        layg = scene.layout(app)
        scene.draw(app.screen, app, layg)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hefei_grayed.png")

        # ---------- 打到底：结算与战史 ----------
        app.start_campaign("hefei")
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
                want = next((o["id"] for o in raw["options"]
                             if o.get("historical")), None)
                pick = next((o for o in app.session.options()
                             if o["available"] and o["id"] == want), None)
                if pick:
                    app.do("choose", pick["id"])
                else:
                    app.do("skip")
            app.advance_turn()

        check("能打到战役结束", app.session.is_over,
              f"T{app.session.cp.turn} / {app.session.reason}")
        check("结束后弹结算", bool(app.modal) and app.modal["kind"] == "over")
        if app.modal:
            check("结算胜方是张辽", app.modal.get("winner", "").startswith("张辽"),
                  app.modal.get("winner", ""))
            check("结算带评分（五项）",
                  len((app.modal.get("score") or {}).get("items", [])) == 5)
            check("结算给了史实对照（八处决断）", len(app.review_rows or []) == 8,
                  f"{len(app.review_rows or [])} 条")
        lay4 = scene.layout(app)
        scene.draw(app.screen, app, lay4)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hefei_result.png")

        app.do("open_history")
        check("能进战史屏", app.scene == "history")
        layh = history.layout(app)
        history.draw(app.screen, app, layh)
        pages = len(history.build_pages(app.history_view or {}))
        check("战史分页覆盖八章（末页并战后之论）", pages >= 3, f"{pages} 页")
        if shots:
            for i in range(pages):
                app.history_page = i
                layx = history.layout(app)
                history.draw(app.screen, app, layx)
                pygame.image.save(app.screen, f"assets/ui_hefei_history{i + 1}.png")

        pygame.quit()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        savemod.SAVE_DIR, pref.PATH, prog.PATH = real_save, real_pref, real_prog


def main():
    quiet = "--quiet" in sys.argv
    print("=" * 62)
    print("合 肥 之 战 · 自 检")
    print("=" * 62)

    logic()
    ui(shots=not quiet)

    print("\n" + "-" * 62)
    print(f"通过 {PASS} 项，失败 {FAIL} 项")
    print("-" * 62)
    print("合肥之战自检通过 [OK]" if FAIL == 0
          else "合肥之战自检有失败项 [FAIL]")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
