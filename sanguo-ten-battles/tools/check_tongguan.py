"""
潼关之战自检：剧本数据、关西铁骑与地形、离间条件链、五种走法、界面排版。

为什么官渡、赤壁之外还要再来一份：
  潼关没有引入"新系统"，它引入的是三件更容易出错的事 ——
    ① 地形系数从"水战"泛化成"水/原/关"三档，赤壁与官渡必须一分不动；
    ② 关西铁骑在平原上强、在关城下撞墙，所以"正面打不赢"必须是算出来的，
       不能靠剧本硬送。自检直接跑二十次强攻，看它是不是真的打不下来；
    ③ 离间是一环扣一环的（坚壁 -> 伪许和 -> 阵前交语 -> 决战），
       缺任何一环，后面那步就该点不亮。这条链断了不会崩，只会变成
       "点一下就赢"，玩家也就学不到这场仗到底难在哪。

用法：
  python -m tools.check_tongguan            跑全部检查 + 生成截图
  python -m tools.check_tongguan --quiet     只跑检查，不出图
"""

from __future__ import annotations

import os
import random
import shutil
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
# 测试不等开场动画：二十来个用例，每个等三秒就是一分多钟的干等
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


# ============================================================
# 一、数据层
# ============================================================
def logic():
    from core import scenario, story
    from core.entities import ArmyState
    from core.game import GameSession
    from core.score import evaluate

    print("\n=== ① 剧本数据 ===")
    cp = scenario.load("tongguan.json")
    check("潼关剧本能载入且通过校验", cp.id == "tongguan")
    check("十二回合", cp.max_turn == 12)
    check("三方势力（曹操 / 马超 / 韩遂）", len(cp.factions) == 3,
          "、".join(f.name for f in cp.factions.values()))
    check("马超韩遂同属「关中联军」",
          cp.bloc_of("ma") == cp.bloc_of("han") == "guanzhong",
          f"{cp.bloc_of('ma')} / {cp.bloc_of('han')}")
    check("曹操独成一营", cp.bloc_of("cao") == "cao")
    check("十万对十万", cp.bloc_troops("cao") == 100000 and
          cp.bloc_troops("ma") == 100000,
          f"{cp.bloc_troops('cao'):,} vs {cp.bloc_troops('ma'):,}")
    check("八座城", len(cp.cities) == 8)
    check("潼关是关隘、渭南是平原、蒲阪津是渡口",
          cp.cities["tongguan"].terrain == "关"
          and cp.cities["weinan"].terrain == "原"
          and cp.cities["puban"].terrain == "水")
    check("八个决策点", len(cp.script["beats"]) == 8)
    check("战史八章", len(cp.history["chapters"]) == 8)
    check("前情六节", len(cp.prologue["timeline"]) == 6)
    check("玩家执曹操", cp.rules.get("玩家势力") == "cao")

    print("\n=== ② 地形系数 ===")
    from core.battle import terrain_coef, terrain_of
    check("潼关认作「关」", terrain_of(cp.cities["tongguan"]) == "关")
    check("守关者据险占优（马超 1.20 > 曹操 1.00）",
          terrain_coef(cp, "ma", cp.cities["tongguan"]) > 1.0
          and terrain_coef(cp, "cao", cp.cities["tongguan"]) == 1.0,
          f"马 {terrain_coef(cp, 'ma', cp.cities['tongguan']):.2f} / "
          f"曹 {terrain_coef(cp, 'cao', cp.cities['tongguan']):.2f}")
    check("平原上关西骑兵强、中原步骑弱",
          terrain_coef(cp, "ma", cp.cities["weinan"]) > 1.2
          and terrain_coef(cp, "cao", cp.cities["weinan"]) < 0.95,
          f"马 {terrain_coef(cp, 'ma', cp.cities['weinan']):.2f} / "
          f"曹 {terrain_coef(cp, 'cao', cp.cities['weinan']):.2f}")
    check("渡口不比骑战（双方都是 1.00）",
          terrain_coef(cp, "ma", cp.cities["puban"]) == 1.0)

    # 这是最要紧的一条回归：泛化不能把赤壁的数值改掉
    cpb = scenario.load("chibi.json")
    check("赤壁水战系数一分未变（曹操 0.90 / 周瑜 1.20）",
          abs(terrain_coef(cpb, "cao", cpb.cities["wulin"]) - 0.9) < 1e-9
          and abs(terrain_coef(cpb, "sun", cpb.cities["wulin"]) - 1.2) < 1e-9)
    check("赤壁陆城不受影响（江陵 1.0）",
          terrain_coef(cpb, "cao", cpb.cities["jiangling"]) == 1.0)
    cpg = scenario.load("guandu.json")
    check("官渡一座城都不沾地形（全部 1.0）",
          all(terrain_coef(cpg, f, c) == 1.0
              for f in cpg.factions for c in cpg.cities.values()))

    print("\n=== ③ 正面真的打不下潼关 ===")
    from core.battle import attack_city
    taken, lost = 0, []
    for i in range(20):
        c2 = scenario.load("tongguan.json")
        c2.armies["cao_main"].state = ArmyState.MARCH
        ok, res = attack_city(c2, "cao_main", "tongguan", rng=random.Random(i))
        if res.get("city_taken"):
            taken += 1
        lost.append(58000 - c2.armies["cao_main"].troops)
    avg = sum(lost) / len(lost)
    check("五万八千人强攻潼关 20 次，一次也下不来", taken == 0, f"夺关 {taken}/20")
    check("每次要折损一万上下", avg > 8000, f"均折 {avg:,.0f}")

    # 打渭南的韩遂也不该一鼓而下（守军退入城中，得再攻）
    c3 = scenario.load("tongguan.json")
    c3.armies["cao_main"].state = ArmyState.MARCH
    ok, r3 = attack_city(c3, "cao_main", "weinan", rng=random.Random(3))
    check("打渭南也破不了城（守军退入城中）",
          not r3.get("city_taken"), r3.get("msgs", [""])[-1])

    print("\n=== ④ 离间是一条一环扣一环的链 ===")
    def fresh():
        c = scenario.load("tongguan.json")
        return c, GameSession(c)

    def opt(c, bid, oid):
        raw = next(b for b in c.script["beats"] if b["id"] == bid)
        return next(o for o in raw["options"] if o["id"] == oid)

    c4, _ = fresh()
    ok, why = story.check_requires(c4, opt(c4, "qinghe", "fake"))
    check("未坚壁相持，「伪许其和」点不亮", not ok, why)
    story.add_flag(c4, "jianbi")
    ok, why = story.check_requires(c4, opt(c4, "qinghe", "fake"))
    check("坚壁之后可以伪许其和", ok, why)
    ok, why = story.check_requires(c4, opt(c4, "lijian", "divide"))
    check("未许和就无从阵前交语", not ok, why)
    story.add_flag(c4, "xuhe")
    ok, why = story.check_requires(c4, opt(c4, "lijian", "divide"))
    check("许和之后可以阵前离间", ok, why)
    ok, why = story.check_requires(c4, opt(c4, "juezhan", "pincer"))
    check("未离间时决战点不亮（十万对十万，胜负在彼）", not ok, why)
    check("灰掉的原因说的是实话（不是「条件未满足」这种空话）",
          "十万" in why or "犹合" in why, why)
    story.add_flag(c4, "lijian")
    ok, why = story.check_requires(c4, opt(c4, "juezhan", "pincer"))
    check("离间之后决战可选", ok, why)

    # 渡河：没有佯攻就渡不过去，但硬渡也留一条路（不锁死）
    c5, _ = fresh()
    ok, why = story.check_requires(c5, opt(c5, "duhe", "secure"))
    check("未佯攻潼关，稳稳当当渡河这一项点不亮", not ok, why)
    rush = opt(c5, "duhe", "rush")
    ok_rush, _ = story.check_requires(c5, rush)
    check("硬渡始终可选（不给玩家一条死路）", ok_rush)

    print("\n=== ⑤ 五种走法：胜负与分数 ===")
    hist = lambda raw, b: next((o["id"] for o in raw["options"]
                                if o.get("historical")), None)
    none = lambda raw, b: None
    storm = lambda raw, b: {"tongguan": "storm", "duhe": "rush",
                            "weinan": "fight", "juezhan": "now"}.get(
                                raw["id"], hist(raw, b))
    deviate = lambda raw, b: next((o["id"] for o in raw["options"]
                                   if not o.get("historical")), None)
    half = lambda raw, b: (hist(raw, b) if raw["id"] in
                           ("guanzhong", "tongguan", "duhe", "wengu",
                            "weinan", "qinghe") else None)

    def play(policy):
        c = scenario.load("tongguan.json")
        s = GameSession(c)
        g = 0
        while not s.is_over and g < 40:
            g += 1
            b = s.beat
            if b:
                raw = next(x for x in c.script["beats"] if x["id"] == b["id"])
                w = policy(raw, b)
                if w:
                    if not story.choose(c, b["id"], w)[0]:
                        s.skip()
                else:
                    s.skip()
            if s.next_turn().get("over"):
                break
        return c, s, evaluate(s)

    c_hist, s_hist, ev_hist = play(hist)
    check("全循史：曹操胜", s_hist.winner == "cao",
          f"T{s_hist.cp.turn} {s_hist.reason}")
    check("全循史拿满分 S（100 分）",
          ev_hist["score"] == 100 and ev_hist["grade"] == "S",
          f"{ev_hist['score']} {ev_hist['grade']}")
    check("循史八处全中", next(i for i in ev_hist["items"]
                              if i["name"] == "循史")["got"] == 25)

    c_none, s_none, ev_none = play(none)
    check("不干预：关中联军胜", s_none.winner in ("ma", "han"),
          f"T{s_none.cp.turn} {s_none.reason}")
    check("不干预分数很低（≤30）", ev_none["score"] <= 30,
          f"{ev_none['score']} 分")
    # 这一条是刚修过的坑：韩遂曾守着满仓的粮饿死，玩家什么都不做就赢了
    check("韩遂不会自己饿死（联军同营共粮）",
          c_none.effective_troops("han") > 0,
          f"韩遂余 {c_none.effective_troops('han'):,}")

    c_st, s_st, ev_st = play(storm)
    check("全程硬打：打不赢", s_st.winner in ("ma", "han"),
          f"T{s_st.cp.turn} {s_st.reason}")
    check("全程硬打折兵过半", c_st.effective_troops("cao") < 70000,
          f"余 {c_st.effective_troops('cao'):,}")

    c_dv, s_dv, _ = play(deviate)
    check("专挑另途：打不赢", s_dv.winner in ("ma", "han"),
          f"T{s_dv.cp.turn} {s_dv.reason}")

    # 这条最要紧：史实走完前六步、就是不用离间，也该输。
    # 若它能赢，说明"离间"只是剧本里的一句漂亮话，不是这一仗的胜负手。
    c_hf, s_hf, ev_hf = play(half)
    check("循史但不离间：仍然输（离间是唯一解）",
          s_hf.winner in ("ma", "han"),
          f"T{s_hf.cp.turn} {s_hf.reason} / {ev_hf['score']} 分")
    check("五种走法的分数拉开梯度",
          ev_hist["score"] - ev_hf["score"] >= 30,
          f"循史 {ev_hist['score']} / 循史不离间 {ev_hf['score']} / "
          f"不干预 {ev_none['score']}")


# ============================================================
# 二、界面
# ============================================================
def ui(shots: bool):
    import pygame

    from core import story
    from core import progress as prog
    from core import save as savemod
    from core import settings as pref
    from ui import history, prepare, prologue, scene
    from ui.app import App

    real_save, real_pref, real_prog = savemod.SAVE_DIR, pref.PATH, prog.PATH
    tmp = savemod.ROOT / "data" / "saves" / "_tongguantest"
    shutil.rmtree(tmp, ignore_errors=True)
    savemod.SAVE_DIR = tmp
    pref.PATH = tmp / "_pref.json"
    prog.PATH = tmp / "_progress.json"

    try:
        print("\n=== ⑥ 界面 ===")
        app = App()
        app.pick = "tongguan"
        lay = prepare.layout(app)
        prepare.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_tongguan_prepare.png")
        check("列表里潼关已编成",
              next(c for c in app.catalog if c["id"] == "tongguan")["available"])
        check("能从列表开局潼关", app.start_campaign("tongguan"))
        check("开局先给前情", app.scene == "prologue")

        lay = prologue.layout(app)
        prologue.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_tongguan_prologue.png")
        check("前情列了三方形势", len(app.prologue["factions"]) == 3)

        app.do("begin")
        check("入局进战场", app.scene == "game" and app.session is not None)
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()

        app.refresh()
        app.modal = None
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_tongguan_map.png")

        rows = lay["army_rows"]
        side_bottom = scene.SIDE.bottom
        check("六支部队都排出了行", len(rows) == 6, f"{len(rows)} 行")
        check("最后一行没有溢出侧栏", rows[-1]["rect"].bottom <= side_bottom - 4,
              f"bottom={rows[-1]['rect'].bottom} / 面板 {side_bottom}")
        m = scene._side_metrics(app.snap)
        cards_bottom = m["card_top"] + 3 * (m["card_h"] + m["card_gap"])
        check("「军 队」标题在三张势力卡之下",
              m["army_title"] >= cards_bottom,
              f"标题 {m['army_title']} / 卡底 {cards_bottom}")

        # 八座城的标签不许压成一团
        hits = lay["city_hits"]
        check("八座城都排上了地图", len(hits) == 8, f"{len(hits)} 个")
        mp = lay["map"]["inner"]
        inside = all(mp.contains(h["rect"]) for h in hits)
        check("城池标记都在地图内框里", inside,
              ", ".join(f"{h['id']}" for h in hits if not mp.contains(h["rect"])))

        app.on_click(rows[0]["rect"].center, scene.layout(app))
        check("点军队行能选中", app.selected == rows[0]["id"], str(app.selected))
        lay2 = scene.layout(app)
        scene.draw(app.screen, app, lay2)
        if shots:
            pygame.image.save(app.screen, "assets/ui_tongguan_select.png")
        app.selected = None

        # ---------- 决战那一屏：没离间时点不亮 ----------
        from core import scenario as scen
        from core.game import GameSession

        cp8 = scen.load("tongguan.json")
        for f in ("shengdong", "duhe", "jianbi", "xuhe"):
            story.add_flag(cp8, f)
        cp8.turn = 8
        for b8 in cp8.script["beats"]:
            if int(b8.get("turn", 1)) < 8:
                cp8.story.append("beat:" + b8["id"])
        app.scene = "game"
        app.session = GameSession(cp8)
        app.campaign_id = "tongguan"
        app.refresh()
        app.modal = {"kind": "beat"}
        pincer = next((o for o in app.session.options() if o["id"] == "pincer"),
                      None)
        check("未离间时「纵虎骑夹击」点不亮",
              pincer is not None and not pincer["available"],
              (pincer or {}).get("why", ""))
        check("灰掉的选项写明了原因",
              "十万" in (pincer or {}).get("why", ""), (pincer or {}).get("why", ""))
        layf = scene.layout(app)
        scene.draw(app.screen, app, layf)
        if shots:
            pygame.image.save(app.screen, "assets/ui_tongguan_juezhan.png")

        story.add_flag(cp8, "lijian")
        app.refresh()
        app.modal = {"kind": "beat"}
        pincer2 = next((o for o in app.session.options() if o["id"] == "pincer"),
                       None)
        check("离间之后夹击可选", pincer2 is not None and pincer2["available"])

        # ---------- 打到底：结算与战史 ----------
        app.start_campaign("tongguan")
        app.do("begin")
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()
        for _ in range(40):
            if app.session.is_over:
                break
            bb = app.session.beat
            if bb:
                raw = next(r for r in app.session.cp.script["beats"]
                           if r["id"] == bb["id"])
                want = next((o["id"] for o in raw["options"]
                             if o.get("historical")), None)
                opts = app.session.options()
                pick = next((o for o in opts if o["available"] and o["id"] == want),
                            None)
                if pick:
                    app.do("choose", pick["id"])
                else:
                    app.do("skip")
            app.advance_turn()

        check("能打到战役结束", app.session.is_over,
              f"T{app.session.cp.turn} / {app.session.reason}")
        check("结束后弹结算", bool(app.modal) and app.modal["kind"] == "over")
        if app.modal:
            check("结算胜方是曹操", app.modal.get("winner", "").startswith("曹操"),
                  app.modal.get("winner", ""))
            check("结算带评分（五项）",
                  len((app.modal.get("score") or {}).get("items", [])) == 5)
            check("结算给了史实对照（八处决断）", len(app.review_rows or []) == 8,
                  f"{len(app.review_rows or [])} 条")
        lay4 = scene.layout(app)
        scene.draw(app.screen, app, lay4)
        if shots:
            pygame.image.save(app.screen, "assets/ui_tongguan_result.png")

        app.do("open_history")
        check("能进战史屏", app.scene == "history")
        layh = history.layout(app)
        history.draw(app.screen, app, layh)
        pages = len(history.build_pages(app.history_view or {}))
        check("战史分页覆盖八章（末页并战后之论）", pages == 3, f"{pages} 页")
        if shots:
            for i in range(pages):
                app.history_page = i
                layx = history.layout(app)
                history.draw(app.screen, app, layx)
                pygame.image.save(app.screen,
                                  f"assets/ui_tongguan_history{i + 1}.png")

        pygame.quit()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        savemod.SAVE_DIR, pref.PATH, prog.PATH = real_save, real_pref, real_prog


def main():
    quiet = "--quiet" in sys.argv
    print("=" * 62)
    print("潼 关 之 战 · 自 检")
    print("=" * 62)

    logic()
    if not quiet:
        ui(shots=True)
    else:
        ui(shots=False)

    print("\n" + "-" * 62)
    print(f"通过 {PASS} 项，失败 {FAIL} 项")
    print("-" * 62)
    print("潼关之战自检通过 [OK]" if FAIL == 0
          else "潼关之战自检有失败项 [FAIL]")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
