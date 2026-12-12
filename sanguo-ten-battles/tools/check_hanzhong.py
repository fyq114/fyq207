"""
汉中之战自检：剧本数据、主客之势、史实闸门、旗标链、六种走法、界面。

为什么这一场和前四场都不是一回事：
  官渡赢在粮道，赤壁赢在风，潼关赢在人心，合肥赢在士气——
  而汉中，**刘备从头到尾只赢过一次**，其余十几个月都在守山、运粮、不出战。

  所以自检要证明的不是"怎么打赢"，而是：
    ① 正面打不赢（五万五攻阳平关，二十次零破城）；
    ② 赢的那一次必须是"夏侯渊把兵分给了张郃"之后（旗标链缺一环就点不亮）；
    ③ 不斩夏侯渊就一定输 —— 两局只差一处决断，结局相反。

  第三条是这一场的骨头。如果"不斩夏侯渊"也能赢，那定军山就不是胜负手，
  这仗就退化成"照着史书点按钮"，而不是"看懂为什么只有那一下能赢"。

用法：
  python -m tools.check_hanzhong            跑全部检查 + 生成截图
  python -m tools.check_hanzhong --quiet      只跑检查，不出图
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
    """把「十万」「万五」「三万」读成数字，用来对账前情那句兵力。"""
    out = []
    for m in re.finditer(r"([一二三四五六七八九十])?万([一二三四五六七八九])?", text):
        a, b = m.group(1), m.group(2)
        val = _CN[a or "一"] * 10000
        if b:
            val += _CN[b] * 1000
        out.append(val)
    for m in re.finditer(r"([一二三四五六七八九十])?千([一二三四五六七八九])?", text):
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

    cp = scenario.load("hanzhong.json")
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


def _prefer(oid):
    """优先选某个 id，选不到就按史书。"""
    def f(b, opts):
        o = next((x for x in opts if x["id"] == oid), None)
        return o or _hist(b, opts)
    return f


def logic():
    from core import ai, scenario, story
    from core.battle import attack_city
    from core.entities import ArmyState

    print("\n=== ① 剧本数据 ===")
    cp = scenario.load("hanzhong.json")
    check("汉中剧本能载入且通过校验", cp.id == "hanzhong")
    check("十二回合", cp.max_turn == 12, f"{cp.max_turn}")
    check("两方势力（刘备 / 曹操）", len(cp.factions) == 2,
          "、".join(f.name for f in cp.factions.values()))
    check("十万对十五万",
          cp.bloc_troops("liu") == 100000 and cp.bloc_troops("cao") == 150000,
          f"{cp.bloc_troops('liu'):,} vs {cp.bloc_troops('cao'):,}")
    check("八座城", len(cp.cities) == 8)
    check("三座关城（定军山 / 阳平关 / 马鸣阁）",
          all(cp.cities[c].terrain == "关" for c in ("dingjun", "yangping", "maming")),
          "、".join(f"{cp.cities[c].name}" for c in ("dingjun", "yangping", "maming")))
    check("九个决策点", len(cp.script["beats"]) == 9)
    check("战史八章", len(cp.history["chapters"]) == 8)
    check("前情六节", len(cp.prologue["timeline"]) == 6)
    check("玩家执刘备", cp.rules.get("玩家势力") == "liu")
    check("刘备中军是全军主力（他一溃，汉中就没得打）",
          max(cp.armies_of("liu"), key=lambda a: a.troops).id == "liu_main")
    check("关键点是定军山", cp.rules.get("关键点") == "dingjun")
    check("曹操占着要道（五城对三城）",
          len(cp.cities_of("cao")) == 5 and len(cp.cities_of("liu")) == 3,
          f"曹 {len(cp.cities_of('cao'))} / 刘 {len(cp.cities_of('liu'))}")
    # 这一条是这场战役的经济学：曹操的粮仓全部摆在前线（南郑），
    # 刘备的大仓在成都——隔着几百里山路，但打不到。所以"劫粮"对两边不等价。
    check("曹操的粮仓在前线（南郑），刘备的粮仓在后方（成都）",
          cp.supply_of("cao").hub == "nanzheng" and cp.supply_of("liu").hub == "chengdu",
          f"曹 hub={cp.cities[cp.supply_of('cao').hub].name} / "
          f"刘 hub={cp.cities[cp.supply_of('liu').hub].name}")

    # 前情那句兵力不能是旧账：改兵忘改文案，总数常常不变，硬断言抓不住
    order = cp.prologue.get("order", "")
    nums = _cn_nums(order)
    allowed = {a.troops for a in cp.armies.values()} | {
        cp.bloc_troops("liu"), cp.bloc_troops("cao")}
    bad = [n for n in nums if n not in allowed]
    check("前情那句兵力与剧本里的军队对得上", bool(nums) and not bad,
          f"文案读到 {nums}" + (f"，对不上 {bad}" if bad else ""))

    print("\n=== ② 主客之势：正面打不动的账 ===")
    pl = cp.armies["liu_main"].troops
    check("刘备全部十万，曹操十五万（多三成）",
          cp.bloc_troops("cao") == cp.bloc_troops("liu") * 1.5)
    took = 0
    for i in range(20):
        c2 = scenario.load("hanzhong.json")
        c2.armies["liu_main"].state = ArmyState.MARCH
        ok, res = attack_city(c2, "liu_main", "yangping", rng=random.Random(i))
        took += 1 if res.get("city_taken") else 0
    check("五万五强攻阳平关 20 次，一次也没破城", took == 0, f"{took}/20")
    check("阳平关城防高于定军山（关比山硬）",
          cp.cities["yangping"].wall > cp.cities["dingjun"].wall,
          f"{cp.cities['yangping'].wall} vs {cp.cities['dingjun'].wall}")

    print("\n=== ③ 史实闸门：曹操十二回合不来攻 ===")
    c3 = scenario.load("hanzhong.json")
    why = ai.gate_reason(c3, "cao", c3.cities["mianyang"], 80000, 75000)
    check("有闸门时，曹操不许攻沔阳", bool(why), why or "")
    check("闸门给的理由说的是史实，不是「条件不足」",
          bool(why) and ("粮" in why or "战" in why or "持" in why), why or "")
    c3.rules["AI"]["守拙"] = []
    why2 = ai.gate_reason(c3, "cao", c3.cities["mianyang"], 80000, 75000)
    check("拆掉闸门，曹操立刻就来（开关真的接着线）", not why2, why2 or "放行")

    c3b = scenario.load("hanzhong.json")
    attacked = []
    for t in range(1, 7):
        c3b.turn = t
        lines = ai.act(c3b)
        attacked += [x for x in lines if "攻" in x and ("沔阳" in x or "葭萌" in x)]
    check("前六回合，AI 一次也没下令攻刘备的城", not attacked,
          "、".join(attacked) if attacked else "各军按兵于南郑、阳平")

    print("\n=== ④ 胜负手：斩不斩夏侯渊，是两局 ===\n")
    s_h, ev_h, log_h = _play(_hist)
    check("循史：刘备胜", s_h.winner == s_h.player,
          f"T{s_h.cp.turn} {s_h.reason[:26]}")
    check("循史打到「鸡肋」那一回合才结束（不是提前崩）",
          "tuibing" in log_h and s_h.cp.turn == 9, f"T{s_h.cp.turn} 路：{','.join(log_h)}")
    check("循史拿满分 S", ev_h.get("grade") == "S", f"{ev_h.get('score')} 分")
    check("循史九处决断全中",
          all(i["got"] == i["max"] for i in ev_h["items"]
              if i["name"] in ("胜局", "循史", "决断")),
          "；".join(f"{i['name']} {i['got']}/{i['max']}" for i in ev_h["items"]))

    s_x, ev_x, log_x = _play(_prefer("xuji"))
    check("同一局，只把「乘高鼓噪」换成「对峙不攻」，就输了",
          s_x.winner != s_x.player,
          f"T{s_x.cp.turn} {s_x.reason[:26]} / {ev_x.get('score')} 分")
    check("输掉的那局只差一处决断（不是全盘皆输）",
          len([1 for a, b in zip(log_h, log_x) if a != b]) == 1,
          f"差异 {[1 for a, b in zip(log_h, log_x) if a != b]}")

    # 士气曲线：曹军一路下滑，最大单回合跌幅正是定军山那一下
    c5 = scenario.load("hanzhong.json")
    from core.game import GameSession as GS
    g5 = GS(c5)
    curve = [c5.armies["cao_main"].morale]
    while not g5.is_over and len(curve) < 14:
        b = g5.beat
        if b is not None:
            o = _hist(b, [x for x in g5.options() if x["available"]])
            if o:
                g5.choose(o["id"])
        g5.next_turn()
        curve.append(c5.armies["cao_main"].morale)
    check("曹操中军士气逐回合下滑", all(curve[i] >= curve[i + 1] for i in range(len(curve) - 1)),
          " → ".join(str(x) for x in curve))
    drop = max(curve[i] - curve[i + 1] for i in range(len(curve) - 1))
    check("定军山那一档跌得最狠（≥20）", drop >= 20, f"最大单回合跌幅 {drop}")
    check("曹操是「士气归零」而退，不是被砍光",
          s_h.cp.armies["cao_main"].morale == 0
          and s_h.cp.armies["cao_main"].state is ArmyState.ROUT,
          f"士气 {s_h.cp.armies['cao_main'].morale} / "
          f"{s_h.cp.armies['cao_main'].state.value} / "
          f"余兵 {s_h.cp.armies['cao_main'].troops:,}")

    print("\n=== ⑤ 七种走法：胜负与分数 ===\n")
    cases = [
        ("循史", _hist),
        ("取北山之粮", _prefer("qubei")),
        ("不斩夏侯渊", _prefer("xuji")),
        ("强攻阳平关", _prefer("qiangong")),
        ("下山决战", _prefer("yingzhan")),
        ("闭营不出", _prefer("bizhan")),
        ("专挑另途", _alt),
        ("从不决断", lambda b, o: None),
    ]
    got = {}
    for nm, fn in cases:
        s, ev, _ = _play(fn)
        got[nm] = (s.winner == s.player, ev.get("score"), s.cp.turn)
        print(f"     {nm:12s} {'赢' if got[nm][0] else '输'} "
              f"{ev.get('score'):>3} 分 T{s.cp.turn}")
    check("取北山之粮：也能赢（断粮是另一条路）", got["取北山之粮"][0])
    check("取粮不如循史（另途给分，但不是满分）",
          0 < got["取北山之粮"][1] < got["循史"][1],
          f"循史 {got['循史'][1]} / 取粮 {got['取北山之粮'][1]}")
    for nm in ("不斩夏侯渊", "强攻阳平关", "下山决战", "闭营不出", "专挑另途", "从不决断"):
        check(f"{nm}：输", not got[nm][0], f"{got[nm][1]} 分 T{got[nm][2]}")
    check("不干预的分数最低（≤30）", got["从不决断"][1] <= 30,
          f"{got['从不决断'][1]} 分")
    check("结局能拉开梯度",
          len({v[1] for v in got.values()}) >= 5,
          " / ".join(f"{k} {v[1]}" for k, v in got.items()))

    print("\n=== ⑥ 旗标链：缺一环就点不亮 ===")
    def at(file_turn: int, flags):
        c6 = scenario.load("hanzhong.json")
        for f in flags:
            story.add_flag(c6, f)
        c6.turn = file_turn
        for b in c6.script["beats"]:
            if int(b.get("turn", 1)) < file_turn:
                c6.story.append("beat:" + b["id"])
        return c6

    c6 = at(7, ["jinbing", "wudou", "nandu", "jujun", "zhengshan", "lujiao"])
    ok6, why6 = story.check_requires(c6, next(
        o for b in c6.script["beats"] if b["id"] == "caogong"
        for o in b["options"] if o["id"] == "jianbi"))
    check("没占上风就敛众，点不亮（那不是拒险，是退）", not ok6, why6)
    story.add_flag(c6, "sheng")
    ok6b, _ = story.check_requires(c6, next(
        o for b in c6.script["beats"] if b["id"] == "caogong"
        for o in b["options"] if o["id"] == "jianbi"))
    check("占了上风，才敛众拒险", ok6b)

    c7 = at(8, ["jinbing", "nandu", "jujun", "lujiao", "zhanyuan", "sheng"])
    ok7, why7 = story.check_requires(c7, next(
        o for b in c7.script["beats"] if b["id"] == "kongying"
        for o in b["options"] if o["id"] == "kongying"))
    check("没敛众拒险，空营计点不亮（那就是真的空营）", not ok7, why7)
    story.add_flag(c7, "jianbi")
    ok7b, _ = story.check_requires(c7, next(
        o for b in c7.script["beats"] if b["id"] == "kongying"
        for o in b["options"] if o["id"] == "kongying"))
    check("拒过险，才有那座空营", ok7b)

    c8 = at(9, ["jinbing", "nandu", "jujun", "lujiao", "zhanyuan", "sheng", "jianbi"])
    ok8, why8 = story.check_requires(c8, next(
        o for b in c8.script["beats"] if b["id"] == "jilei"
        for o in b["options"] if o["id"] == "tuibing"))
    check("没空营计那一下，曹操不会退（鸡肋点不亮）", not ok8, why8)
    story.add_flag(c8, "kongying")
    ok8b, _ = story.check_requires(c8, next(
        o for b in c8.script["beats"] if b["id"] == "jilei"
        for o in b["options"] if o["id"] == "tuibing"))
    check("挫过锐气，才等得到鸡肋", ok8b)

    c9 = at(6, ["jinbing", "nandu"])
    ok9, why9 = story.check_requires(c9, next(
        o for b in c9.script["beats"] if b["id"] == "dingjun"
        for o in b["options"] if o["id"] == "huangzhong"))
    check("夏侯渊没分兵，冲下去就是硬碰（斩将点不亮）", not ok9, why9)
    check("灰掉的理由说的是战况，不是「条件不足」",
          bool(why9) and "条件" not in why9, why9)

    print("\n=== ⑦ 阳平关：不是想打就能打 ===")
    c10 = scenario.load("hanzhong.json")
    gate = (c10.rules.get("隐秘要地") or {}).get("yangping") or {}
    check("阳平关写成「隐秘要地」", bool(gate.get("flag")), gate.get("flag", ""))
    check("有旗标，也有说法", bool(gate.get("flag")) and bool(gate.get("why")))
    # 旗标必须真有来源，否则这城永远打不了（validate 查不出这种错）
    src = set()
    for b in c10.script["beats"]:
        for o in b["options"]:
            for ef in o.get("effects", []):
                if ef.get("type") == "flag":
                    src.add(ef.get("name"))
    check("这道门的钥匙真有地方给（nandu 记 jujun）",
          gate.get("flag") in src, gate.get("flag", ""))


# ============================================================
# 二、界面层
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
    tmp = savemod.ROOT / "data" / "saves" / "_hanzhongtest"
    shutil.rmtree(tmp, ignore_errors=True)
    savemod.SAVE_DIR = tmp
    pref.PATH = tmp / "_pref.json"
    prog.PATH = tmp / "_progress.json"

    try:
        print("\n=== ⑧ 界面 ===")
        app = App()
        app.pick = "hanzhong"
        lay = prepare.layout(app)
        prepare.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hanzhong_prepare.png")
        check("列表里汉中已编成",
              next(c for c in app.catalog if c["id"] == "hanzhong")["available"])
        check("能从列表开局汉中", app.start_campaign("hanzhong"))
        check("开局先给前情", app.scene == "prologue")

        lay = prologue.layout(app)
        prologue.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hanzhong_prologue.png")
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
            pygame.image.save(app.screen, "assets/ui_hanzhong_map.png")

        rows = lay["army_rows"]
        check("八支部队都排出了行", len(rows) == 8, f"{len(rows)} 行")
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
        lay2 = scene.layout(app)
        scene.draw(app.screen, app, lay2)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hanzhong_select.png")
        app.selected = None

        # ---------- 决断那一屏：没占上风时「敛众拒险」是灰的 ----------
        cp8 = scen.load("hanzhong.json")
        for f in ("jinbing", "wudou", "nandu", "jujun", "zhengshan", "lujiao"):
            story.add_flag(cp8, f)
        cp8.turn = 7
        for b8 in cp8.script["beats"]:
            if int(b8.get("turn", 1)) < 7:
                cp8.story.append("beat:" + b8["id"])
        app.scene = "game"
        app.session = GameSession(cp8)
        app.campaign_id = "hanzhong"
        app.refresh()
        app.modal = {"kind": "beat"}
        jb = next((o for o in app.session.options() if o["id"] == "jianbi"), None)
        check("没占上风时「敛众拒险」点不亮",
              jb is not None and not jb["available"], (jb or {}).get("why", ""))
        layf = scene.layout(app)
        scene.draw(app.screen, app, layf)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hanzhong_grayed.png")
        story.add_flag(cp8, "sheng")
        app.refresh()
        jb2 = next((o for o in app.session.options() if o["id"] == "jianbi"), None)
        check("占了上风就能选", jb2 is not None and jb2["available"])

        # ---------- 打到底 ----------
        app.start_campaign("hanzhong")
        app.do("begin")
        if app.modal and app.modal["kind"] == "tutorial":
            app.finish_tutorial()
        app.refresh()
        guard = 0
        while not app.session.is_over and guard < 40:
            guard += 1
            if app.modal and app.modal["kind"] == "beat":
                pick = next((o for o in app.session.options()
                             if o["available"] and o.get("historical")), None)
                if pick:
                    app.do("choose", pick["id"])
                else:
                    app.do("skip")
            app.advance_turn()

        check("能打到战役结束", app.session.is_over,
              f"T{app.session.cp.turn} / {app.session.reason[:20]}")
        check("结束后弹结算", bool(app.modal) and app.modal["kind"] == "over")
        if app.modal:
            check("结算胜方是刘备", app.modal.get("winner", "").startswith("刘备"),
                  app.modal.get("winner", ""))
            check("结算带评分（五项）",
                  len((app.modal.get("score") or {}).get("items", [])) == 5)
            check("结算给了史实对照", len(app.review_rows or []) >= 8,
                  f"{len(app.review_rows or [])} 条")
        lay4 = scene.layout(app)
        scene.draw(app.screen, app, lay4)
        if shots:
            pygame.image.save(app.screen, "assets/ui_hanzhong_result.png")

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
                pygame.image.save(app.screen, f"assets/ui_hanzhong_history{i + 1}.png")

        pygame.quit()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        savemod.SAVE_DIR, pref.PATH, prog.PATH = real_save, real_pref, real_prog


def main():
    quiet = "--quiet" in sys.argv
    print("=" * 62)
    print("汉 中 之 战 · 自 检")
    print("=" * 62)

    logic()
    ui(shots=not quiet)

    print("\n" + "-" * 62)
    print(f"通过 {PASS} 项，失败 {FAIL} 项")
    print("-" * 62)
    print("汉中之战自检通过 [OK]" if FAIL == 0
          else "汉中之战自检有失败项 [FAIL]")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
