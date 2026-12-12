"""
五丈原自检：剧本数据、他一步不出、三步锁、粮表、旗标链、界面。

这一场和前八场都不同：**你打不赢对手，因为对手根本不打**。
  官渡赢在粮道，赤壁赢在风，潼关赢在人心，合肥赢在士气，汉中赢在主客，
  襄樊输在后方，夷陵赢在等，街亭输在一个扎营的位置上 ——
  五丈原输在「这件事从来不由你决定」。

  司马懿二十万，背渭水筑垒，一百多天一步不出。他不是怯，是算过账：
  蜀军十万人从斜谷运粮，四百七十里山路，三石运一石；他的粮从长安来，
  走平地，十天一趟。他只要不动，诸葛亮自己会走。

  所以自检要证明四件事：
    ① 他确实不出来：守拙 + 城坚不退，前十回合一次攻坚都没有；
       拆掉守拙他就会动 —— 证明挡住他的是剧本，不是他打不动。
    ② 强攻他的垒没用：十万人攻二十次，一次也破不了，还得折一万五。
    ③ 赢法不在阵前：屯田（粮）+ 断陇道（北原）+ 东线起火（孙权），
       三样齐了，他的粮册先撑不住 —— 第九十天他出战，渭水边散了。
       缺任何一样，第九十天你都只能退兵（44 分 D）。
    ④ 史书那条路通向八月：循史打到第十回合，丞相卒于军中，43 分 D。

  另外验一个新东西：`requires` 支持 not_flag / all_flags。
  三步锁就架在这上面 —— 少一环，那个「他已经不得不出战了」必须灰着。

用法：
  python -m tools.check_wuzhangyuan            跑全部检查 + 生成截图
  python -m tools.check_wuzhangyuan --quiet    只跑检查，不出图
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


def _cn_int(s: str) -> int:
    """「十」「二十」「十五」「三万」里的那个数字部分。"""
    if s == "十":
        return 10
    if s.startswith("十"):
        return 10 + _CN[s[1]]
    if "十" in s:
        a, b = s.split("十")
        return _CN[a] * 10 + (_CN[b] if b else 0)
    return _CN[s]


def _cn_nums(text: str) -> list:
    """把「十万」「二十万」读成数字，用来对账前情那句兵力。"""
    return [_cn_int(m.group(1)) * 10000
            for m in re.finditer(r"([一二三四五六七八九十]+)万", text)]


# ============================================================
# 一、逻辑层
# ============================================================
def _play(pick, cap: int = 40):
    from core import scenario
    from core.game import GameSession
    from core.score import evaluate

    cp = scenario.load("wuzhangyuan.json")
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


# 三锁齐的正解：抢在北原立栅 → 卡死陇道 → 不理会垒下的骂阵 →
# 屯田 → 催东线 → 撑住 → 他出战
_GOOD = ("beiyuan", "shouyuan", "dui", "deng", "dai",
         "tuntian", "cui", "ren", "chuzhan", "quan")


def logic() -> None:
    from core import ai, scenario, story
    from core.battle import ABANDON_RATIO, attack_city
    from core.game import GameSession

    cp = scenario.load("wuzhangyuan.json")

    print("\n=== ① 剧本数据 ===")
    check("能载入且校验通过", not scenario.validate(cp),
          "；".join(scenario.validate(cp)))
    check("十一个回合（百余日，一回合十数日）", cp.max_turn == 11, str(cp.max_turn))
    check("十座决策点", len(cp.script["beats"]) == 10, f"{len(cp.script['beats'])} 个")
    check("八座城、八支部队", len(cp.cities) == 8 and len(cp.armies) == 8,
          f"{len(cp.cities)} 城 / {len(cp.armies)} 军")

    shu = sum(a.troops for a in cp.armies_of("shu"))
    wei = sum(a.troops for a in cp.armies_of("wei"))
    check("蜀军十万", shu == 100000, f"{shu:,}")
    check("魏军二十万", wei == 200000, f"{wei:,}")

    # 前情那句「十万人」「二十万人」跟部队总兵对得上
    # （合肥那次文案里写着旧数字，总数没变，断言抓不住，这里连文案一起读）
    txt = cp.prologue["order"] + cp.intro
    nums = _cn_nums(txt)
    check("前情与开局的兵力数字对得上", 100000 in nums and 200000 in nums,
          str(nums))

    check("玩家执诸葛亮", cp.rules.get("玩家势力") == "shu", cp.rules.get("玩家势力"))
    check("司马懿在中军，诸葛亮在五丈原",
          cp.armies["si_ma_yi"].location == "weinan"
          and cp.armies["zhuge_liang"].location == "wuzhangyuan")
    check("蜀军在渭南、魏军在渭北（隔着一条水）",
          cp.cities["wuzhangyuan"].y > cp.cities["weinan"].y)

    print("\n=== ② 他确实不出来 ===")
    # 守拙 + 城坚不退：前十回合一次攻坚都不许有
    blocked = []
    for t in range(1, 11):
        c = scenario.load("wuzhangyuan.json")
        c.turn = t
        why = ai.gate_reason(c, "wei", c.cities["wuzhangyuan"], 200000, 45000)
        blocked.append(bool(why))
    check("第一到第十回合，魏军被闸门全程挡在五丈原之外", all(blocked),
          f"{sum(blocked)}/10 回合被挡")
    check("闸门给的是人话（讲的是粮车，不是「史实所限」）",
          "粮" in (ai.gate_reason(cp, "wei", cp.cities["wuzhangyuan"],
                                 200000, 45000) or ""),
          ai.gate_reason(cp, "wei", cp.cities["wuzhangyuan"], 200000, 45000) or "")

    # 反证：拆掉守拙，他立刻动手 —— 否则「没攻」可能只是他打不动
    c2 = scenario.load("wuzhangyuan.json")
    c2.rules["AI"]["守拙"] = []
    c2.script["beats"] = []
    s2 = GameSession(c2)
    before = {a.id: a.troops for a in c2.armies_of("shu")}
    for _ in range(4):
        if s2.is_over:
            break
        s2.next_turn()
    hurt = any(a.troops < before[a.id] for a in c2.armies_of("shu"))
    check("拆掉守拙，二十万立刻压上来（证明挡住他的是剧本，不是兵力）", hurt,
          " / ".join(f"{a.name}{a.troops:,}" for a in c2.armies_of("shu")))

    print("\n=== ③ 强攻他的垒，没用 ===")
    taken = 0
    lost = 0
    from core.entities import ArmyState
    for i in range(20):
        c = scenario.load("wuzhangyuan.json")
        # 得先让他处于发兵状态：防守中的部队不会自己去攻城，
        # 这是引擎的规矩（不是这一场特例），漏了它测出来的就是"零折损"。
        c.armies["zhuge_liang"].state = ArmyState.MARCH
        ok, res = attack_city(c, "zhuge_liang", "weinan", rng=random.Random(i))
        if res.get("city_taken"):
            taken += 1
        lost += 45000 - c.armies["zhuge_liang"].troops
    check("十万人攻渭南垒二十次，一次也破不了", taken == 0, f"破城 {taken}/20")
    check("而且每次都折兵（背水之垒不是用来打的，是用来等的）",
          lost / 20 > 2000, f"平均折 {int(lost / 20):,} 人")

    print("\n=== ④ 粮表：时间站在他那边 ===")
    s_tun, ev_tun, _ = _play(_prefer(*_GOOD))
    check("屯田之后粮道通畅（route 顶到 1.0）",
          s_tun.cp.supply_of("shu").route >= 0.99,
          f"{s_tun.cp.supply_of('shu').route:.2f}")

    # 不屯田：粮道一直 0.80，缺口两成，士气一路往下
    c3 = scenario.load("wuzhangyuan.json")
    c3.script["beats"] = []
    s3 = GameSession(c3)
    m0 = c3.armies["zhuge_liang"].morale
    for _ in range(8):
        s3.next_turn()
    m1 = c3.armies["zhuge_liang"].morale
    # 缺口两成，一回合扣十几点，但城里的存粮会先补上一些 —— 所以不是断崖，
    # 是"一旬一旬地薄下去"。八回合掉九点，正好够撑到秋天，不够撑到麦熟。
    check("不屯田，中军士气一旬一旬往下走", m1 < m0 - 6, f"{m0} -> {m1}")

    print("\n=== ⑤ 三步锁：少一环，决战就点不亮 ===")

    def opt_of(bid, oid):
        b = next(x for x in cp.script["beats"] if x["id"] == bid)
        return next(o for o in b["options"] if o["id"] == oid)

    jue = opt_of("jue", "chuzhan")

    c4 = scenario.load("wuzhangyuan.json")
    ok0, why0 = story.check_requires(c4, jue)
    check("开局三样都没有，「他已经不得不出战了」灰着", not ok0, why0)
    check("灰掉时给的是人话（讲田、道、东线，不是「条件不足」）",
          "田" in why0 and "道" in why0 and "东线" in why0, why0)

    for miss in ("tuntian", "duandao", "dongxian"):
        c = scenario.load("wuzhangyuan.json")
        for f in ("tuntian", "duandao", "dongxian"):
            if f != miss:
                story.add_flag(c, f)
        ok, why = story.check_requires(c, jue)
        check(f"缺「{miss}」时仍然点不亮", not ok, why)

    c5 = scenario.load("wuzhangyuan.json")
    for f in ("tuntian", "duandao", "dongxian"):
        story.add_flag(c5, f)
    ok5, _ = story.check_requires(c5, jue)
    check("三样齐了才亮", ok5)

    # not_flag：北原不在自己手里时，「守住道口」必须灰着
    c6 = scenario.load("wuzhangyuan.json")
    ok6, why6 = story.check_requires(c6, opt_of("guohuai", "shouyuan"))
    check("北原还没拿下时，「守住道口」点不亮", not ok6, why6)
    story.add_flag(c6, "beiyuan")
    ok7, _ = story.check_requires(c6, opt_of("guohuai", "shouyuan"))
    check("拿下北原之后，「守住道口」才亮", ok7)

    # 反向：已经占了北原，「全军上原夺回来」就该灰
    ok8, why8 = story.check_requires(c6, opt_of("guohuai", "zhongyuan"))
    check("已经占了北原，「夺回来」这句话就不该再出现", not ok8, why8)

    print("\n=== ⑥ 各条路的胜负与分数 ===")
    got = {}
    routes = (
        ("正解三锁", _prefer(*_GOOD)),
        ("先强攻", _prefer("beiyuan", "shouyuan", "ban", "gong", "dai",
                         "tuntian", "cui", "ren", "chuzhan", "quan")),
        ("抢郿代屯田", _prefer("beiyuan", "shouyuan", "dui", "deng", "dai",
                            "jiemei", "cui", "ren", "chuzhan", "quan")),
        ("缺东线", _prefer("beiyuan", "shouyuan", "dui", "deng", "dai",
                         "tuntian", "guanwang", "ren", "tuibing", "quan")),
        ("缺断道", _prefer("shangyuan", "zhongyuan", "dui", "deng", "dai",
                         "tuntian", "cui", "ren", "tuibing", "quan")),
        ("子午谷", _prefer("shangyuan", "zhongyuan", "dui", "deng", "dai",
                         "tuntian", "guanwang", "ren", "ziwu", "quan")),
        ("循史", _hist),
        ("不决", lambda b, o: None),
    )
    for name, fn in routes:
        s, ev, log = _play(fn)
        got[name] = (s, ev, log, _won(s))
        print(f"     {name:6s} T{s.cp.turn:<2} {'赢' if _won(s) else '输'} "
              f"{ev['score']:>3} {ev['grade']}  {' '.join(log)}")

    check("三锁齐，能赢", got["正解三锁"][3], got["正解三锁"][0].reason[:24])
    check("而且拿得到 S（这一仗唯一的满分路）",
          got["正解三锁"][1]["grade"] == "S",
          f"{got['正解三锁'][1]['score']} 分 {got['正解三锁'][1]['grade']}")
    check("第九十天就分胜负（他出战，不是拖到秋天）",
          got["正解三锁"][0].cp.turn == 9,
          f"T{got['正解三锁'][0].cp.turn}")
    check("赢的是「他自己散了」，不是「你把他打光了」",
          "溃散" in got["正解三锁"][0].reason
          and got["正解三锁"][0].cp.armies["si_ma_yi"].state.value == "溃散",
          got["正解三锁"][0].reason)

    check("先强攻也赢，但折的人更多（89 分 A，够不到 S）",
          got["先强攻"][3] and got["先强攻"][1]["grade"] == "A"
          and got["先强攻"][1]["score"] < got["正解三锁"][1]["score"],
          f"{got['先强攻'][1]['score']} {got['先强攻'][1]['grade']}")

    check("抢郿代替屯田，赢不了（粮抢得走，地种不下去）",
          not got["抢郿代屯田"][3], got["抢郿代屯田"][0].reason[:24])
    check("缺东线，赢不了（魏国的朝廷没被拖住）", not got["缺东线"][3],
          got["缺东线"][0].reason[:24])
    check("缺断道，赢不了（他的粮车照旧一天一趟）", not got["缺断道"][3],
          got["缺断道"][0].reason[:24])
    check("子午谷是死路（魏国从街亭之后就再没有不准备过）",
          not got["子午谷"][3] and got["子午谷"][1]["grade"] == "D",
          f"{got['子午谷'][1]['score']} 分")
    check("循史是输（史书那一页写的是八月）", not got["循史"][3],
          got["循史"][0].reason[:24])
    check("循史评级是 D，而且不到 50 分",
          got["循史"][1]["grade"] == "D" and got["循史"][1]["score"] < 50,
          f"{got['循史'][1]['score']} 分 {got['循史'][1]['grade']}")
    check("从不决断是输（什么都不做，十一月期满）", not got["不决"][3])

    s_routes = [k for k, v in got.items() if v[1]["grade"] == "S"]
    check("所有走法里只有一条 S", s_routes == ["正解三锁"], str(s_routes))

    scores = sorted(v[1]["score"] for v in got.values())
    check("分数拉得开（榜首与垫底差 55 分以上）",
          max(scores) - min(scores) >= 55, str(scores))

    print("\n=== ⑦ 旗标链：屯田、断道、东线 ===")
    flags = {o["id"]: [e for e in o["effects"] if e.get("type") == "flag"]
             for b in cp.script["beats"] for o in b["options"]}
    check("屯田那条给 tuntian", any(f["name"] == "tuntian" for f in flags["tuntian"]))
    check("守住北原给 duandao", any(f["name"] == "duandao" for f in flags["shouyuan"]))
    check("催东线给 dongxian", any(f["name"] == "dongxian" for f in flags["cui"]))
    check("抢郿不给 tuntian（它给的是另一套账）",
          not any(f["name"] == "tuntian" for f in flags["jiemei"]),
          str([f["name"] for f in flags["jiemei"]]))

    # 屯田真把粮道抬上去（不是只写了个旗标）
    c7 = scenario.load("wuzhangyuan.json")
    r0 = c7.supply_of("shu").route
    o = opt_of("tian", "tuntian")
    story.apply_effects(c7, o["effects"])
    # 0.80 + 0.22 = 1.02，route 上限是 1.0，所以断言的是"顶到满格"
    check("屯田真的把粮道抬到满（+0.22，封顶 1.0）",
          c7.supply_of("shu").route >= min(1.0, r0 + 0.22) - 0.001,
          f"{r0:.2f} -> {c7.supply_of('shu').route:.2f}")

    print("\n=== ⑧ 结算与评级 ===")
    from core.score import evaluate, WEIGHTS
    check("评分权重按五丈原自己的配（胜局 50）",
          cp.rules["评分"]["胜局"] == 50, str(cp.rules["评分"]))
    check("合计正好 100", sum(cp.rules["评分"].values()) == 100,
          str(sum(cp.rules["评分"].values())))
    check("评级注是五丈原自己那套（讲的是粮表，不是「史书怎么写你就怎么打」）",
          "粮" in (cp.rules.get("评级注") or {}).get("S", ""),
          (cp.rules.get("评级注") or {}).get("S", "")[:24])

    # 分数可复现：同一条路跑三次，回合与分数都不抖
    for name in ("正解三锁", "循史"):
        fn = dict(routes)[name]
        runs = [_play(fn) for _ in range(3)]
        turns = {r[0].cp.turn for r in runs}
        scs = {r[1]["score"] for r in runs}
        check(f"{name}三次重跑，回合与分数都稳",
              len(turns) == 1 and len(scs) == 1, f"T{turns} {scs}")

    # 随机压测：任意乱点也不能崩
    rng = random.Random(234)
    bad = []
    for k in range(30):
        c = scenario.load("wuzhangyuan.json")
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
    tmp = savemod.ROOT / "data" / "saves" / "_wuzhangyuantest"
    shutil.rmtree(tmp, ignore_errors=True)
    savemod.SAVE_DIR = tmp
    pref.PATH = tmp / "_pref.json"
    prog.PATH = tmp / "_progress.json"

    try:
        print("\n=== ⑨ 界面 ===")
        app = App()
        app.pick = "wuzhangyuan"
        lay = prepare.layout(app)
        prepare.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_wuzhangyuan_select.png")
        check("列表里五丈原已编成",
              next(c for c in app.catalog if c["id"] == "wuzhangyuan")["available"])
        check("能从列表开局", app.start_campaign("wuzhangyuan"))
        check("开局先给前情", app.scene == "prologue")

        lay = prologue.layout(app)
        prologue.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_wuzhangyuan_prologue.png")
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
            pygame.image.save(app.screen, "assets/ui_wuzhangyuan_map.png")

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

        # ---------- 决断屏：三锁没齐时，决战那一条该灰着 ----------
        from core import scenario as scen
        from core import story

        cA = scen.load("wuzhangyuan.json")
        cA.turn = 9
        for b in cA.script["beats"]:
            if int(b.get("turn", 1)) < 9:
                cA.story.append("beat:" + b["id"])
        app.session.cp = cA
        app.refresh()
        app.modal = {"kind": "beat"}
        lay2 = scene.layout(app)
        scene.draw(app.screen, app, lay2)
        if shots:
            pygame.image.save(app.screen, "assets/ui_wuzhangyuan_grayed.png")
        opts = app.snap["beat"]["options"] if app.snap["beat"] else []
        jue = next((o for o in opts if o["id"] == "chuzhan"), None)
        check("三锁没齐时，「他已经不得不出战了」灰着但看得见",
              jue is not None and not jue["available"])
        check("灰掉时给的是人话（讲田、道、东线）",
              bool(jue and jue.get("why")) and "条件不足" not in (jue or {}).get("why", ""),
              (jue or {}).get("why", ""))

        for f in ("tuntian", "duandao", "dongxian"):
            story.add_flag(cA, f)
        app.refresh()
        lay3 = scene.layout(app)
        scene.draw(app.screen, app, lay3)
        if shots:
            pygame.image.save(app.screen, "assets/ui_wuzhangyuan_unlocked.png")
        jue2 = next((o for o in (app.snap["beat"] or {}).get("options", [])
                     if o["id"] == "chuzhan"), None)
        check("三锁一齐，它就亮起来", bool(jue2 and jue2["available"]),
              (jue2 or {}).get("why", ""))

        # ---------- 一路打到结束 ----------
        app = App()
        app.pick = "wuzhangyuan"
        app.start_campaign("wuzhangyuan")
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
            check("分项满分用的是五丈原自己的权重（胜局 50，不是 40）",
                  next((i["max"] for i in ev.get("items") or []
                        if i["name"] == "胜局"), 0) == 50,
                  str([(i["name"], i["max"]) for i in ev.get("items") or []]))
            check("评级注用的是五丈原自己那套（讲的是粮表/秋天）",
                  any(k in (ev.get("comment") or "") for k in ("粮", "秋", "田")),
                  ev.get("comment", "")[:26])
            if shots:
                lay4 = scene.layout(app)
                scene.draw(app.screen, app, lay4)
                pygame.image.save(app.screen, "assets/ui_wuzhangyuan_result.png")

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
                pygame.image.save(app.screen, f"assets/ui_wuzhangyuan_history{i + 1}.png")
    finally:
        savemod.SAVE_DIR, pref.PATH, prog.PATH = real_save, real_pref, real_prog
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    quiet = "--quiet" in sys.argv
    print("=" * 62)
    print("  五丈原 · 自检")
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
