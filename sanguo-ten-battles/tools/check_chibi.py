"""
赤壁之战自检：战役数据、三方同盟、风向与火攻、评分梯度、界面排版。

为什么官渡的 smoke_ui 之外还要单独一份：
  官渡验的是"这套引擎能不能跑通一场仗"，赤壁验的是三件新东西 ——
    ① 三方势力（曹、孙、刘）里，孙刘结盟后胜负必须合成一账算；
    ② 火攻必须"诈降已定 + 东南风起"两样齐全才点得亮；
    ③ 不干预必输、循史必赢，且两者分数要拉开。
  这三件事任何一件坏了，游戏都不会崩，只会变得"看着能玩、其实不对"。

用法：
  python -m tools.check_chibi            跑全部检查 + 生成截图
  python -m tools.check_chibi --quiet     只跑检查，不出图
"""

from __future__ import annotations

import os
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
    from core.turn import check_victory

    print("\n=== ① 剧本数据 ===")
    cp = scenario.load("chibi.json")
    check("赤壁剧本能载入且通过校验", cp.id == "chibi")
    check("十二回合", cp.max_turn == 12)
    check("三方势力", len(cp.factions) == 3,
          "、".join(f.name for f in cp.factions.values()))
    check("孙刘同盟：同属一阵营",
          cp.bloc_of("sun") == cp.bloc_of("liu") == "sunliu")
    check("曹操独成一营", cp.bloc_of("cao") == "cao")
    check("联军兵力 5 万、曹操 22 万",
          cp.bloc_troops("sun") == 50000 and cp.bloc_troops("cao") == 220000,
          f"{cp.bloc_troops('sun'):,} vs {cp.bloc_troops('cao'):,}")
    check("八座城", len(cp.cities) == 8)
    check("乌林与赤壁是水城",
          cp.cities["wulin"].water and cp.cities["chibi"].water)
    check("江陵是陆城（水战系数不该在这里生效）", not cp.cities["jiangling"].water)
    check("八个决策点", len(cp.script["beats"]) == 8)
    check("战史八章", len(cp.history["chapters"]) == 8,
          f"{len(cp.history['chapters'])} 章")
    check("前情六节", len(cp.prologue["timeline"]) == 6)
    check("隐秘要地只有乌林",
          list((cp.rules.get("隐秘要地") or {}).keys()) == ["wulin"])

    print("\n=== ② 同盟计胜 ===")
    # 曹操主力被打散，剩下的曹仁不该能"替曹操翻盘"
    cp.armies["cao_main"].state = ArmyState.ROUT
    cp.armies["cao_navy"].state = ArmyState.ROUT
    w, why = check_victory(cp)
    check("曹操两主力皆溃 -> 孙刘胜", w == "sun", f"{w} / {why}")
    check("胜利原因写的是曹操大势已去", "曹操" in why, why)
    check("阵营名是「孙刘联军」", cp.bloc_name("sun") == "孙刘联军")

    # 只有一路溃散时，不能判负（另一路还在打）
    cp2 = scenario.load("chibi.json")
    cp2.armies["cao_navy"].state = ArmyState.ROUT
    w2, why2 = check_victory(cp2)
    check("只溃一路水军，战事继续", w2 is None, str(why2))

    print("\n=== ③ 火攻的条件链 ===")
    cp3 = scenario.load("chibi.json")
    s3 = GameSession(cp3)
    burn = next(o for o in cp3.script["beats"]
                if o["id"] == "wulin_fire")["options"][0]
    # 先测"还没诈降时"的乌林城门，再加旗标 —— 顺序反了就把自己要测的状态改掉了
    gate = s3.gate_reason("wulin")
    check("没诈降时乌林被「隐秘要地」拦住", bool(gate), gate or "")
    cp3.weather = "北风"
    ok, why = story.check_requires(cp3, burn)
    check("没诈降、北风：火攻点不亮", not ok, why)
    story.add_flag(cp3, "huanggai_feint")
    check("诈降之后乌林开门", s3.gate_reason("wulin") is None)
    ok, why = story.check_requires(cp3, burn)
    check("诈降已定但仍是北风：仍点不亮", not ok, why)
    check("原因里点明是风不对", "东南风" in why, why)
    cp3.weather = "东南风"
    ok, why = story.check_requires(cp3, burn)
    check("诈降 + 东南风：火攻可选", ok, why)

    print("\n=== ④ 三种走法：胜负与分数 ===")

    def run(policy):
        c = scenario.load("chibi.json")
        sess = GameSession(c)
        for _ in range(40):
            if sess.is_over:
                break
            b = sess.beat
            if b:
                raw = next(x for x in c.script["beats"] if x["id"] == b["id"])
                want = policy(raw)
                if want and story.choose(c, b["id"], want)[0]:
                    pass
                else:
                    sess.skip()
            if sess.next_turn().get("over"):
                break
        return sess, evaluate(sess)

    def hist(raw):
        if raw["id"] == "wulin_fire":
            return "burn"
        return next((o["id"] for o in raw["options"] if o.get("historical")), None)

    def passive(raw):
        return None

    def rush(raw):
        if raw["id"] == "houfeng":
            return "now"
        if raw["id"] == "wulin_fire":
            return "force"
        return next((o["id"] for o in raw["options"] if o.get("historical")), None)

    def deviate(raw):
        return next((o["id"] for o in raw["options"] if not o.get("historical")), None)

    s_h, ev_h = run(hist)
    s_p, ev_p = run(passive)
    s_r, ev_r = run(rush)
    s_d, ev_d = run(deviate)

    check("循史：孙刘胜", s_h.winner == "sun", s_h.reason)
    check("循史：第 9 回合结束（官渡是 8~9，同一节奏）", s_h.cp.turn == 9,
          f"第 {s_h.cp.turn} 回合")
    check("不干预：曹操胜", s_p.winner == "cao", s_p.reason)
    check("不等风硬烧：曹操胜", s_r.winner == "cao", s_r.reason)
    check("专挑另途：曹操胜", s_d.winner == "cao", s_d.reason)

    check("循史分数最高", ev_h["score"] > ev_r["score"] > 0,
          f"{ev_h['score']} / {ev_r['score']}")
    check("循史拿 S（90+）", ev_h["grade"] == "S", f"{ev_h['score']} 分 {ev_h['grade']}")
    check("硬烧与另途落在 D", ev_r["grade"] == "D" and ev_d["grade"] == "D",
          f"{ev_r['grade']}/{ev_d['grade']}")
    check("循史满分不是刷出来的：胜局 40 分是靠真赢",
          next(i for i in ev_h["items"] if i["name"] == "胜局")["got"] == 40)

    print("\n=== ⑤ 风向机制 ===")
    from core import events
    cpw = scenario.load("chibi.json")
    # 把窗口调成"必不中"，只留保底，确认旗标 + 冬至能兑现史书上的那一阵风。
    # roll() 掷的是下一回合的风，所以要让"下一回合"正好是第 8 回合。
    cpw.turn = 7
    story.add_flag(cpw, "wait_wind")
    cpw.rules["季风"]["窗口"] = [{"from": 8, "to": 8, "p": 0.0}]
    cpw.weather = "北风"
    events.roll(cpw)
    check("候过风 + 到冬至：风必起（保底不是运气）", cpw.weather == "东南风",
          f"第 {cpw.turn + 1} 回合风向 {cpw.weather}")

    cpw2 = scenario.load("chibi.json")
    cpw2.turn = 3
    cpw2.weather = "北风"
    for _ in range(3):
        events.roll(cpw2)
    check("未到窗口的回合只有北风", cpw2.weather == "北风", cpw2.weather)

    print("\n=== ⑥ 水战系数只在水城生效 ===")
    from core.battle import water_coef
    cp6 = scenario.load("chibi.json")
    coef_cao = water_coef(cp6, "cao", cp6.cities["wulin"])
    coef_sun = water_coef(cp6, "sun", cp6.cities["wulin"])
    check("曹操在水城吃亏", coef_cao < 1.0, f"{coef_cao:.2f}")
    check("孙吴在水城占优", coef_sun > 1.0, f"{coef_sun:.2f}")
    check("陆城一律不生效", water_coef(cp6, "cao", cp6.cities["jiangling"]) == 1.0)
    check("水城差距足以抵消一部分兵力差", coef_sun / coef_cao > 1.25,
          f"{coef_sun / coef_cao:.2f} 倍")

    return {"hist": ev_h, "passive": ev_p, "rush": ev_r, "deviate": ev_d}


# ============================================================
# 二、界面层（渲染截图 + 点得通）
# ============================================================
def ui(shots: bool):
    import pygame

    from core import story
    from core import progress as prog
    from core import save as savemod
    from core import settings as pref
    from ui import prepare, prologue, scene
    from ui.app import App

    real_save, real_pref, real_prog = savemod.SAVE_DIR, pref.PATH, prog.PATH
    tmp = savemod.ROOT / "data" / "saves" / "_chibitest"
    shutil.rmtree(tmp, ignore_errors=True)
    savemod.SAVE_DIR = tmp
    pref.PATH = tmp / "_pref.json"
    prog.PATH = tmp / "_progress.json"

    try:
        app = App()
        app.pick = "chibi"
        lay = prepare.layout(app)
        prepare.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_chibi_prepare.png")
        check("准备界面能选中赤壁",
              next(c for c in app.catalog if c["id"] == "chibi")["available"])

        check("能从列表开局赤壁", app.start_campaign("chibi"))
        check("开局先给前情", app.scene == "prologue")
        lay = prologue.layout(app)
        prologue.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_chibi_prologue.png")
        check("前情讲了六节", len(app.prologue["timeline"]) == 6)
        check("前情列了三方形势", len(app.prologue["factions"]) == 3)

        app.do("begin")
        check("入局进战场", app.scene == "game" and app.session is not None)
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()

        app.refresh()
        # 截图要拍"可操作的那一屏"：入局时自动弹的决断会盖住整块地图，
        # 拍出来什么都看不清（玩家自己也是点过决断才看到全貌）。
        app.modal = None
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_chibi_map.png")

        # 侧栏排版：三方势力 + 六军必须全部落在侧栏内，不得互相压住
        side_bottom = scene.SIDE.bottom
        rows = lay["army_rows"]
        check("六支部队都排出了行", len(rows) == 6, f"{len(rows)} 行")
        last = rows[-1]["rect"]
        check("最后一行没有溢出侧栏", last.bottom <= side_bottom - 4,
              f"bottom={last.bottom} / 面板 {side_bottom}")
        # 势力卡与"军 队"标题之间的顺序（标题不能压在卡上）
        m = scene._side_metrics(app.snap)
        cards_bottom = m["card_top"] + 3 * (m["card_h"] + m["card_gap"])
        check("「军 队」标题在第三张势力卡之下",
              m["army_title"] >= cards_bottom,
              f"标题 {m['army_title']} / 卡底 {cards_bottom}")
        check("军队区没有和势力卡重叠", m["army_top"] > cards_bottom)

        # 选中一行 -> 多出四个状态按钮，且不越界
        # 先把入局时自动弹出的决断关掉：弹窗会拦住所有对侧栏的点击，
        # 这不是 bug，是设计（不决断不许干别的）。这里要测的是布局。
        app.modal = None
        app.on_click(rows[0]["rect"].center, scene.layout(app))
        check("点军队行能选中", app.selected == rows[0]["id"], str(app.selected))
        lay2 = scene.layout(app)
        sel = next(r for r in lay2["army_rows"] if r["id"] == app.selected)
        check("选中后行变高、按钮排得下",
              sel["rect"].height > rows[0]["rect"].height,
              f"{rows[0]['rect'].height} -> {sel['rect'].height}")
        check("选中行仍在侧栏内", sel["rect"].bottom <= side_bottom - 4,
              f"bottom={sel['rect'].bottom}")
        scene.draw(app.screen, app, lay2)
        if shots:
            pygame.image.save(app.screen, "assets/ui_chibi_select.png")
        app.selected = None

        # 决断弹窗
        app.refresh()
        b = app.session.beat
        check("第 1 回合有决断", b is not None, b["title"] if b else "")
        app.modal = {"kind": "beat"}
        app.refresh()
        lay3 = scene.layout(app)
        scene.draw(app.screen, app, lay3)
        if shots:
            pygame.image.save(app.screen, "assets/ui_chibi_beat.png")

        # 一路循史打到底
        for _ in range(30):
            if app.session.is_over:
                break
            bb = app.session.beat
            if bb:
                opts = app.session.options()
                pick = next((o for o in opts if o["available"] and
                             o["id"] in {x["id"] for x in next(
                                 r for r in app.session.cp.script["beats"]
                                 if r["id"] == bb["id"])["options"]
                                 if x.get("historical")}), None)
                if pick:
                    app.do("choose", pick["id"])
                else:
                    app.do("skip")
            app.advance_turn()

        check("能打到战役结束", app.session.is_over,
              f"第 {app.session.cp.turn} 回合 / {app.session.reason}")
        check("结束后弹结算", app.modal and app.modal["kind"] == "over",
              str(app.modal.get("kind") if app.modal else None))
        if app.modal:
            check("结算写的是「孙刘联军 胜」", "孙刘联军" in app.modal.get("winner", ""),
                  app.modal.get("winner", ""))
            check("结算带评分（五项）",
                  len((app.modal.get("score") or {}).get("items", [])) == 5)
            check("结算给了史实对照（八处决断）", len(app.review_rows or []) == 8,
                  f"{len(app.review_rows or [])} 条")
        app.refresh()
        lay4 = scene.layout(app)
        scene.draw(app.screen, app, lay4)
        if shots:
            pygame.image.save(app.screen, "assets/ui_chibi_result.png")

        # 战史屏
        app.do("open_history")
        check("能进战史屏", app.scene == "history")
        from ui import history
        layh = history.layout(app)
        history.draw(app.screen, app, layh)
        # 分页数要在"出不出图"之外算：否则 --quiet 会少跑一项，
        # 两种模式验的就不是同一套东西了。
        pages = len(history.build_pages(app.history_view or {}))
        check("战史分页覆盖八章（每页三章 + 末页并战后之论）", pages == 3,
              f"{pages} 页")
        if shots:
            pygame.image.save(app.screen, "assets/ui_chibi_history.png")
            for i in range(pages):
                app.history_page = i
                layx = history.layout(app)
                history.draw(app.screen, app, layx)
                pygame.image.save(app.screen, f"assets/ui_chibi_history{i + 1}.png")

        # ---------- 火攻那一屏：风没起 / 风起了 ----------
        # 这是赤壁的核心交互：不是"有没有这个按钮"，而是"风不对就点不亮，且说明为什么"。
        from core.game import GameSession
        from core import scenario as scen

        cp8 = scen.load("chibi.json")
        story.add_flag(cp8, "huanggai_feint")
        cp8.turn = 8
        cp8.weather = "北风"
        # 前六处视为已决断，否则 pending_beat 还停在"荆州之变"，
        # 界面上根本轮不到火攻这一屏（这条也顺便验证了"节点按回合依次弹"）
        for b8 in cp8.script["beats"]:
            if int(b8.get("turn", 1)) < 8:
                cp8.story.append("beat:" + b8["id"])
        app.scene = "game"
        app.session = GameSession(cp8)
        app.campaign_id = "chibi"
        app.refresh()
        app.modal = {"kind": "beat"}
        opts = app.session.options()
        burn = next((o for o in opts if o["id"] == "burn"), None)
        check("北风时「乘风纵火」点不亮", burn is not None and not burn["available"],
              (burn or {}).get("why", ""))
        check("灰掉的选项写明了原因（不是默默变灰）",
              "东南风" in (burn or {}).get("why", ""), (burn or {}).get("why", ""))
        layf = scene.layout(app)
        scene.draw(app.screen, app, layf)
        if shots:
            pygame.image.save(app.screen, "assets/ui_chibi_fire_nowind.png")

        cp8.weather = "东南风"
        app.refresh()
        app.modal = {"kind": "beat"}
        burn2 = next((o for o in app.session.options() if o["id"] == "burn"), None)
        check("东南风起后火攻可选", burn2 is not None and burn2["available"])
        layf2 = scene.layout(app)
        scene.draw(app.screen, app, layf2)
        if shots:
            pygame.image.save(app.screen, "assets/ui_chibi_fire_wind.png")

        pygame.quit()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        savemod.SAVE_DIR, pref.PATH, prog.PATH = real_save, real_pref, real_prog


def main():
    quiet = "--quiet" in sys.argv
    print("=" * 62)
    print("赤 壁 之 战 · 自 检")
    print("=" * 62)
    ev = logic()
    print("\n=== ⑦ 界面 ===")
    ui(shots=not quiet)

    print("\n" + "-" * 62)
    print(f"通过 {PASS} 项，失败 {FAIL} 项")
    for k, v in ev.items():
        print(f"  {k:<8} {v['score']:>3} 分 {v['grade']}")
    print("赤壁之战自检通过 [OK]" if FAIL == 0 else "赤壁之战自检有失败项 [FAIL]")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
