"""
街亭之战自检：剧本数据、上山必死、谷口守得住、一条水、粮尽自退、旗标链、界面。

这一场和前七场都不一样：**史书上的选择就是死路**。
  官渡赢在粮道，赤壁赢在风，潼关赢在人心，合肥赢在士气，汉中赢在主客，
  襄樊输在后方，夷陵赢在等 —— 街亭输在一个扎营的位置上。

  马谡不蠢。他读过很多兵书，「居高临下，势如破竹」背得出来；
  他错在兵书上没写"山上有没有井"。张郃到了不攻营，先占水；
  第三天兵士喝马血；第四天驱兵下山，冲到自己挖的壕沟前就散了。

  所以自检要证明三件事：
    ① 上山那条路必死：循史打完 T7 溃散，兵员归零，D 级 —— 这不是操作失误；
    ② 谷口守得住：张郃三万人仰攻二十次一次也破不了，他破不了就只能等粮；
    ③ 赢法不在山上：当道扎营 + 守住汲道 + 弃列柳城 + 顶住最后一攻，
       五万人在这条谷里展不开，第八天他们自己走了（91 S）。

  另外还验一件新东西：评分权重可以按战役覆盖（rules.评分）。
  街亭的"循史"只值 9 分 —— 照抄史书必然拿 0 胜局，那 25 分默认权重
  会让满分永远够不着，玩家会以为 S 不存在。

用法：
  python -m tools.check_jieting            跑全部检查 + 生成截图
  python -m tools.check_jieting --quiet      只跑检查，不出图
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
    """把「五万」「八千」「二万五千」读成数字，用来对账前情那句兵力。"""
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

    cp = scenario.load("jieting.json")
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


def logic() -> None:
    from core import ai
    from core import scenario
    from core.battle import army_power, attack_city
    from core.entities import ArmyState
    from core.game import GameSession
    from core.score import WEIGHTS

    print("\n=== ① 剧本数据 ===")
    cp = scenario.load("jieting.json")
    check("剧本能载入并通过 validate", cp.id == "jieting", cp.name)
    check("两方势力：蜀汉 / 魏", sorted(cp.factions) == ["shu", "wei"],
          " / ".join(f.name for f in cp.factions.values()))
    check("玩家执马谡（蜀）", cp.rules.get("玩家势力") == "shu")
    check("二万五千对五万（与索引的对比一致）",
          cp.bloc_troops("shu") == 25000 and cp.bloc_troops("wei") == 50000,
          f"{cp.bloc_troops('shu'):,} / {cp.bloc_troops('wei'):,}")
    check("八回合、八个决断点",
          cp.max_turn == 8 and len(cp.script["beats"]) == 8,
          f"{cp.max_turn} 回合 / {len(cp.script['beats'])} 个")
    # 末节点是"史书之外的那一天"：史书写到第七天就完了，第八天怎么收场
    # 是这款游戏自己接上去的，所以它没有史实选项 —— 这一点必须写在数据里，
    # 而不是让校验器对最后一节点睁一只眼。
    hist_ok = all(sum(1 for o in b["options"] if o.get("historical")) == 1
                  for b in cp.script["beats"] if not b.get("shiwai"))
    shiwai = [b["id"] for b in cp.script["beats"] if b.get("shiwai")]
    check("除「史外」节点外，每个决断点都有且只有一个史实选项", hist_ok)
    check("而且「史外」只标了最后一个节点", shiwai == ["shoubing"], str(shiwai))
    check("决断回合不超上限", all(1 <= int(b["turn"]) <= cp.max_turn
                                  for b in cp.script["beats"]))
    check("七座城、八支部队", len(cp.cities) == 7 and len(cp.armies) == 8,
          f"{len(cp.cities)} 城 / {len(cp.armies)} 军")
    check("关键点是街亭（两山夹一谷）", cp.rules.get("关键点") == "jieting")
    check("街亭是险地（当道守住，五万人展不开）",
          cp.cities["jieting"].terrain == "关")
    check("天气钉死在晴（下雨就有水，这条轴就断了）",
          cp.weather == "晴" and (cp.rules.get("天时") or {}).get("固定") == "晴")
    check("史实约束、地名注、评级注、评分注都写了",
          all(cp.rules.get(k) for k in ("史实约束", "地名注", "评级注", "评分注")))

    order = cp.prologue["order"]
    allowed = {a.troops for a in cp.armies.values()} | {
        cp.bloc_troops("shu"), cp.bloc_troops("wei")}
    nums = _cn_nums(order)
    bad = [x for x in nums if x not in allowed]
    check("前情那段的兵力数字都能在军队里找到", not bad,
          f"读到的数字 {nums}；对不上的 {bad}")

    # ---------- 评分权重：这一仗的"循史"必须便宜 ----------
    w = cp.rules.get("评分") or {}
    check("街亭自己写了评分权重，合计正好 100",
          w and sum(int(w.get(k, WEIGHTS[k])) for k in WEIGHTS) == 100,
          " / ".join(f"{k}{w.get(k, WEIGHTS[k])}" for k in WEIGHTS))
    check("「胜局」压过「循史」（史书那条路是死路，不能靠背课文拿分）",
          int(w.get("胜局", 0)) > int(w.get("循史", 0)) * 3,
          f"胜局 {w.get('胜局')} / 循史 {w.get('循史')}")
    check("别场没写权重，默认值一分不动",
          (scenario.load("yiling.json").rules.get("评分") is None))

    print("\n=== ② 上山那条路必死 ===")
    s_hist, ev_hist, log_hist = _play(_hist)
    check("循史打完是输", not _won(s_hist), s_hist.reason)
    check("而且是在第七回合一击而溃", s_hist.cp.turn == 7, f"T{s_hist.cp.turn}")
    check("溃的是马谡中军（史书：「士卒离散，将校不能止」）",
          "马谡" in (s_hist.reason or ""), s_hist.reason)
    check("循史 7 处决断全对（照史书走，一分不差）",
          ev_hist["detail"]["faithful"] == 7 and ev_hist["detail"]["missed"] == 0,
          f"{ev_hist['detail']['faithful']}/7")
    # 山上的主力散完了，剩下的是道口那千人、列柳城退回来的残部。
    check("二万五千人只剩不到七千（能打的只有道口与列柳城的残部）",
          ev_hist["detail"]["troops_keep"] < 0.3,
          f"余 {s_hist.cp.effective_troops('shu'):,} / 开局 25,000")
    check("分数落在 D 级（史书写的那一页）",
          ev_hist["grade"] == "D" and ev_hist["score"] < 40,
          f"{ev_hist['score']} 分 {ev_hist['grade']}")

    print("\n=== ③ 谷口守得住：他破不了，就只能等粮 ===")
    taken = routed = 0
    for i in range(20):
        c2 = scenario.load("jieting.json")
        c2.armies["zhang_he"].state = ArmyState.MARCH
        c2.armies["zhang_he"].location = "jieting"
        ok, res = attack_city(c2, "zhang_he", "jieting", rng=random.Random(i))
        taken += 1 if res.get("city_taken") else 0
        routed += 1 if c2.armies["zhang_he"].state is ArmyState.ROUT else 0
    check("三万人仰攻街亭，二十次一次也没打下来", taken == 0, f"{taken}/20")
    check("自己也没崩（他不是打不下来，是不肯拿人填）", routed == 0, f"{routed}/20 次溃")

    pa = army_power(cp, cp.armies["zhang_he"])
    pd = army_power(cp, cp.armies["ma_su"], cp.cities["jieting"])
    check("攻守强度比不到六成五（守方有城，攻方展不开）", pa / (pa + pd) < 0.65,
          f"攻 {pa:,.0f} / 守 {pd:,.0f} = {pa / (pa + pd):.0%}")

    print("\n=== ④ 史实闸门：到了谷口，也一次不攻坚 ===")
    why = ai.gate_reason(cp, "wei", cp.cities["jieting"],
                         cp.armies["zhang_he"].troops, cp.armies["ma_su"].troops)
    check("开局时张郃被闸门挡在街亭之外", bool(why), why or "（没有被挡）")
    c4 = scenario.load("jieting.json")
    c4.turn = 7
    check("打到第七回合，闸门仍然不放（他一仗也没强攻）",
          bool(ai.gate_reason(c4, "wei", c4.cities["jieting"], 30000, 5000)),
          "第七回合仍被挡")

    # 他到了没有？——到了，就在谷口。剧情把他搬过去（引擎不会千里行军），
    # 到了以后怎么打仍归引擎，而闸门写着"不攻坚"，所以他只是压着。
    check("张郃开战时还在陈仓（两百里的山道之外）",
          cp.armies["zhang_he"].location == "chencang",
          cp.armies["zhang_he"].location)
    check("第三回合之后他已经在街亭谷外（否则地图与战报是两张脸）",
          s_hist.cp.armies["zhang_he"].location == "jieting",
          s_hist.cp.armies["zhang_he"].location)

    # 反证：拆掉守拙，他就会真的攻城 —— 否则"被挡住"可能只是他打不动
    c5 = scenario.load("jieting.json")
    c5.rules["AI"]["守拙"] = []
    c5.script["beats"] = []
    c5.armies["zhang_he"].location = "jieting"
    s5 = GameSession(c5)
    before = {a.id: a.troops for a in c5.armies_of("shu")}
    for _ in range(3):
        if s5.is_over:
            break
        s5.next_turn()
    hurt = any(a.troops < before[a.id] for a in c5.armies_of("shu"))
    check("拆掉守拙，他立刻动手（证明闸门真的在挡，不是他打不动）", hurt,
          " / ".join(f"{a.name}{a.troops:,}" for a in c5.armies_of("shu")))

    print("\n=== ⑤ 一条水：断水之后一路往下 ===")
    b3 = next(b for b in cp.script["beats"] if b["id"] == "zhanghe")
    o3 = next(o for o in b3["options"] if o["id"] == "duanshui")
    d_mor = sum(-e["delta"] for e in o3["effects"]
                if e.get("type") == "morale" and e.get("army") == "ma_su")
    d_all = sum(-e["delta"] for e in o3["effects"]
                if e.get("type") == "morale" and e.get("faction") == "shu")
    check("断水一战砸掉马谡中军十八点士气", d_mor == 18, f"-{d_mor}")
    check("山下的人只听到消息，只掉六点（水在谷底，他们在谷底）",
          d_all == 6, f"-{d_all}")
    check("李盛下山夺水，折八百人", any(
        e.get("type") == "troops" and e["army"] == "li_sheng" and e["delta"] == -800
        for e in o3["effects"]))

    cp6 = scenario.load("jieting.json")
    s6 = GameSession(cp6)
    curve = [cp6.armies["ma_su"].morale]
    drops = []
    while not s6.is_over and cp6.turn <= 8:
        b = s6.beat
        if b is not None:
            p = _hist(b, [o for o in s6.options() if o["available"]])
            if p:
                s6.choose(p["id"])
            else:
                s6.skip()
        s6.next_turn()
        cur = cp6.armies["ma_su"].morale
        drops.append(cur - curve[-1])
        curve.append(cur)
    # 张郃没到之前（T1~T3）有水喝，士气是会回一点的；
    # 从断水那一回合起才不许回血 —— 这条线就是"一条水"的证明。
    check("断水之后，马谡中军的士气一路往下（没有一回合回血）",
          all(d <= 0 for d in drops[2:]), " → ".join(str(x) for x in curve))
    check("一回合里砸得最狠的一档是下山死战（三十点）", min(drops) <= -30,
          f"最狠 {min(drops)}，曲线 {curve}")
    check("最后是士气归零而散，不是被砍光",
          cp6.armies["ma_su"].state is ArmyState.ROUT
          and cp6.armies["ma_su"].troops > 3000,
          f"士气 {cp6.armies['ma_su'].morale} / 余兵 {cp6.armies['ma_su'].troops:,}")
    check("王平的人没有打光（史书：鸣鼓自守，收散兵而还）",
          cp6.armies["wang_ping"].troops > 500,
          f"余 {cp6.armies['wang_ping'].troops:,} / 士气 {cp6.armies['wang_ping'].morale}"
          f" / {cp6.armies['wang_ping'].state.value}")

    print("\n=== ⑥ 粮：五万人从陈仓运，路上走十五天 ===")
    check("张郃的粮道起点是陈仓（他来得快，粮跟不上）",
          cp.supply_of("wei").hub == "chencang")
    c7 = scenario.load("jieting.json")
    c7.script["beats"] = []
    s7 = GameSession(c7)
    stock0 = c7.supply_of("wei").stock
    for _ in range(4):
        s7.next_turn()
    check("空跑四回合，魏军仓储在往下走", c7.supply_of("wei").stock < stock0,
          f"{stock0} -> {c7.supply_of('wei').stock} 千石")

    s_win, ev_win, log_win = _play(_prefer("dangdao", "bie", "kouguan",
                                          "shou", "qi", "dai", "zaigong", "hui"))
    check("守到第八天，张郃全军溃散（他没被打败，是粮完了）",
          _won(s_win) and "张郃" in (s_win.reason or ""), s_win.reason)
    check("收场那句写的是「粮尽，士卒逃散」",
          any(e.get("state") == "溃散" and "粮" in (e.get("why") or "")
              for b in cp.script["beats"] for o in b["options"]
              for e in o["effects"] if e.get("type") == "state"))

    print("\n=== ⑦ 五条赢法，三条死路 ===")
    got = {}
    routes = (
        ("全当道", _prefer("dangdao", "bie", "kouguan", "shou", "qi", "dai",
                         "zaigong", "hui")),
        ("王平三千", _prefer("dangdao", "dang", "kouguan", "shou", "jiu", "dai",
                          "zaigong", "hui")),
        ("半循史", _prefer("shangshan", "bie", "qishan", "shou", "qi", "dai",
                         "zaigong", "hui")),
        ("追出去", _prefer("dangdao", "bie", "kouguan", "shou", "qi", "dai",
                         "zaigong", "zhui")),
        ("循史", _hist),
        ("不听王平", _prefer("shangshan", "quan", "duanshui", "xiazhan", "qi",
                           "tuwei", "shandis")),
        ("另途", _alt),
        ("不决", lambda b, o: None),
    )
    for name, fn in routes:
        s, ev, log = _play(fn)
        got[name] = (s, ev, log, _won(s))
        print(f"     {name:5s} T{s.cp.turn:<2} {'赢' if _won(s) else '输'} "
              f"{ev['score']:>3} {ev['grade']}  {' '.join(log)}")

    check("当道扎营 + 守住汲道，能赢", got["全当道"][3])
    check("而且拿得到 S（这是这一仗唯一的满分路）",
          got["全当道"][1]["grade"] == "S", 
          f"{got['全当道'][1]['score']} 分 {got['全当道'][1]['grade']}")
    check("第八天收场（张郃粮尽那一夜）", got["全当道"][0].cp.turn == 8,
          f"T{got['全当道'][0].cp.turn}")
    check("多给王平两千人也赢，但折的人更多、分数更低",
          got["王平三千"][3]
          and got["王平三千"][1]["score"] < got["全当道"][1]["score"],
          f"{got['王平三千'][1]['score']} < {got['全当道'][1]['score']}")
    check("先上山、再连夜下山合营，也救得回来（代价四千五百人）",
          got["半循史"][3], got["半循史"][0].reason[:24])
    # 上山本来就是史书那个错处。补救了能赢，但补不回来：夜里的山道只容两人并行，
    # 走散、踩空、趁黑投魏的，天亮清点少四千五。所以它只能是 A，不能是 S。
    check("上山补救最高只到 A（错误可以挽回，不能白拿）",
          got["半循史"][1]["grade"] != "S",
          f"{got['半循史'][1]['score']} 分 {got['半循史'][1]['grade']}")
    check("而且比一开始就扎在谷口、比追出去的分数都低",
          got["半循史"][1]["score"] < got["全当道"][1]["score"]
          and got["半循史"][1]["score"] < got["追出去"][1]["score"],
          f"半循史 {got['半循史'][1]['score']} / 全当道 {got['全当道'][1]['score']}"
          f" / 追出去 {got['追出去'][1]['score']}")

    # 一仗只该有一条满分路，否则玩家永远不知道自己在赌什么。
    s_routes = [k for k, v in got.items() if v[1]["grade"] == "S"]
    check("所有走法里只有一条 S（营扎在谷口、王平别屯千人道口）",
          s_routes == ["全当道"], str(s_routes))
    check("追出去三十里也是赢（多杀八千人，多折一千五）", got["追出去"][3])
    check("循史是输（山上的水不是兵书能背出来的）", not got["循史"][3])
    check("不听王平更是输", not got["循史"][3] and not got["不听王平"][3])
    check("从不决断是输（不介入，八回合后被五万人碾过去）", not got["不决"][3])
    check("专挑另途也能赢（但拿不到榜首）",
          got["另途"][3] and got["另途"][1]["score"] < got["全当道"][1]["score"],
          f"另途 {got['另途'][1]['score']} / 全当道 {got['全当道'][1]['score']}")

    scores = sorted(v[1]["score"] for v in got.values())
    check("分数拉得开（榜首与垫底差 55 分以上）",
          max(scores) - min(scores) >= 55, str(scores))

    check("「王平别屯」这条史实选项，在当道路上也点得亮（史书就是这么做的）",
          got["全当道"][1]["detail"]["faithful"] >= 1,
          f"{got['全当道'][1]['detail']['faithful']}/8")

    for name in ("全当道", "循史"):
        runs = [_play(routes[[r[0] for r in routes].index(name)][1])
                for _ in range(3)]
        turns = {r[0].cp.turn for r in runs}
        scs = {r[1]["score"] for r in runs}
        check(f"{name}三次重跑，回合与分数都稳",
              len(turns) == 1 and len(scs) == 1, f"T{turns} {scs}")

    print("\n=== ⑧ 旗标链：一步错，路就断 ===")
    from core import story

    def opt(bid, oid):
        b = next(x for x in cp.script["beats"] if x["id"] == bid)
        return next(o for o in b["options"] if o["id"] == oid)

    c8 = scenario.load("jieting.json")
    ok0, why0 = story.check_requires(c8, opt("zhanghe", "duanshui"))
    check("营还没上山，「下山夺汲道」点不亮", not ok0, why0)

    c8b = scenario.load("jieting.json")
    story.add_flag(c8b, "shangshan")
    ok1, _ = story.check_requires(c8b, opt("zhanghe", "duanshui"))
    check("上了山，才谈得上「下山夺水」", ok1)

    ok2, why2 = story.check_requires(c8b, opt("ke", "xiazhan"))
    check("水还没断，「驱兵下山死战」不亮", not ok2, why2)
    story.add_flag(c8b, "duanshui")
    ok3, _ = story.check_requires(c8b, opt("ke", "xiazhan"))
    check("水断了，才轮得到下山死战", ok3)

    ok4, why4 = story.check_requires(c8b, opt("liang", "tuwei"))
    check("还没打崩，「突围」不亮", not ok4, why4)
    story.add_flag(c8b, "xiazhan")
    ok5, _ = story.check_requires(c8b, opt("liang", "tuwei"))
    check("打崩了，才谈得上突围", ok5)

    ok6, why6 = story.check_requires(c8b, opt("san", "shandis"))
    check("没突围，「山上的兵不听号令」还不到时候", not ok6, why6)
    story.add_flag(c8b, "tuwei")
    ok7, _ = story.check_requires(c8b, opt("san", "shandis"))
    check("突围之后，才知道人是散在路上的", ok7)

    # 当道那条链：谷口立营 -> 补栅顶攻 -> 他粮尽 -> 顶住最后一攻 -> 收兵
    c9 = scenario.load("jieting.json")
    ok8, why8 = story.check_requires(c9, opt("zhanghe", "kouguan"))
    check("营还在山上，「严守谷口」不亮", not ok8, why8)
    story.add_flag(c9, "dangdao")
    ok9, _ = story.check_requires(c9, opt("zhanghe", "kouguan"))
    check("当道立营，才守得住谷口", ok9)

    ok10, why10 = story.check_requires(c9, opt("ke", "shou"))
    check("仗还没打，「补栅等他再攻」不亮", not ok10, why10)
    story.add_flag(c9, "kouguan")
    ok11, _ = story.check_requires(c9, opt("ke", "shou"))
    check("打过一场，才谈得上补栅", ok11)

    ok12, why12 = story.check_requires(c9, opt("liang", "dai"))
    check("营没立稳，「再守一旬」只是给自己壮胆", not ok12, why12)
    story.add_flag(c9, "shou")
    ok13, _ = story.check_requires(c9, opt("liang", "dai"))
    check("营立稳了，才敢赌谁的粮先断", ok13)

    ok14, why14 = story.check_requires(c9, opt("shoubing", "hui"))
    check("他还没退，「收兵」不亮", not ok14, why14)
    story.add_flag(c9, "zaigong")
    ok15, _ = story.check_requires(c9, opt("shoubing", "hui"))
    check("顶住最后一攻，才收得了兵", ok15)

    # 两条岔路不许串味
    cA = scenario.load("jieting.json")
    story.add_flag(cA, "dangdao")
    okA, _ = story.check_requires(cA, opt("zhanghe", "duanshui"))
    cB = scenario.load("jieting.json")
    story.add_flag(cB, "shangshan")
    okB, _ = story.check_requires(cB, opt("zhanghe", "kouguan"))
    check("「上山」与「当道」两条岔路各认各的旗标，不串味",
          not okA and not okB)

    # 王平一千是史书上的做法，两条路都该点得亮
    cC = scenario.load("jieting.json")
    story.add_flag(cC, "shangshan")
    okC, _ = story.check_requires(cC, opt("wangping", "bie"))
    cD = scenario.load("jieting.json")
    story.add_flag(cD, "dangdao")
    okD, _ = story.check_requires(cD, opt("wangping", "bie"))
    check("「分兵一千，使王平别屯」两条路都点得亮（史书就是这么做的）",
          okC and okD)

    okE, whyE = story.check_requires(scenario.load("jieting.json"),
                                     opt("zhanghe", "qishan"))
    check("山下没有营接应，「连夜弃山」就是被人追着砍", not okE, whyE)


def ui(shots: bool):
    import pygame

    from core import progress as prog
    from core import save as savemod
    from core import settings as pref
    from ui import history, prepare, prologue, scene
    from ui.app import App

    real_save, real_pref, real_prog = savemod.SAVE_DIR, pref.PATH, prog.PATH
    tmp = savemod.ROOT / "data" / "saves" / "_jietingtest"
    shutil.rmtree(tmp, ignore_errors=True)
    savemod.SAVE_DIR = tmp
    pref.PATH = tmp / "_pref.json"
    prog.PATH = tmp / "_progress.json"

    try:
        print("\n=== ⑨ 界面 ===")
        app = App()
        app.pick = "jieting"
        lay = prepare.layout(app)
        prepare.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_jieting_select.png")
        check("列表里街亭已编成",
              next(c for c in app.catalog if c["id"] == "jieting")["available"])
        check("能从列表开局", app.start_campaign("jieting"))
        check("开局先给前情", app.scene == "prologue")

        lay = prologue.layout(app)
        prologue.draw(app.screen, app, lay)
        if shots:
            pygame.image.save(app.screen, "assets/ui_jieting_prologue.png")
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
            pygame.image.save(app.screen, "assets/ui_jieting_map.png")

        rows = lay["army_rows"]
        check("八支部队都排出了行", len(rows) == 8, f"{len(rows)} 行")
        check("最后一行没有溢出侧栏", rows[-1]["rect"].bottom <= scene.SIDE.bottom - 4,
              f"bottom={rows[-1]['rect'].bottom} / 面板 {scene.SIDE.bottom}")
        check("行高没被压到 44 以下",
              all(r["base_h"] >= 44 for r in rows), f"{rows[0]['base_h']}px")

        hits = lay["city_hits"]
        check("七座城都排上了地图", len(hits) == 7, f"{len(hits)} 个")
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

        # ---------- 决断屏：上山之后，谷口那条链该灰着 ----------
        from core import scenario as scen
        from core import story

        cA = scen.load("jieting.json")
        cA.turn = 4
        for b in cA.script["beats"]:
            if int(b.get("turn", 1)) < 4:
                cA.story.append("beat:" + b["id"])
        story.add_flag(cA, "shangshan")
        app.session.cp = cA
        app.refresh()
        app.modal = {"kind": "beat"}
        lay2 = scene.layout(app)
        scene.draw(app.screen, app, lay2)
        if shots:
            pygame.image.save(app.screen, "assets/ui_jieting_grayed.png")
        opts = app.snap["beat"]["options"] if app.snap["beat"] else []
        xia = next((o for o in opts if o["id"] == "xiazhan"), None)
        check("水还没断时，「下山死战」灰着但看得见",
              xia is not None and not xia["available"])
        check("灰掉时给的是人话，不是「条件不足」",
              bool(xia and xia.get("why")) and "条件不足" not in (xia or {}).get("why", ""),
              (xia or {}).get("why", ""))

        story.add_flag(cA, "duanshui")
        app.refresh()
        lay3 = scene.layout(app)
        scene.draw(app.screen, app, lay3)
        if shots:
            pygame.image.save(app.screen, "assets/ui_jieting_thirst.png")
        xia2 = next((o for o in (app.snap["beat"] or {}).get("options", [])
                     if o["id"] == "xiazhan"), None)
        check("水一断，「下山死战」就亮起来", bool(xia2 and xia2["available"]),
              (xia2 or {}).get("why", ""))

        # ---------- 一路打到结束 ----------
        app = App()
        app.pick = "jieting"
        app.start_campaign("jieting")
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
            check("分项满分用的是街亭自己的权重（胜局 52，不是 40）",
                  next((i["max"] for i in ev.get("items") or []
                        if i["name"] == "胜局"), 0) == 52,
                  str([(i["name"], i["max"]) for i in ev.get("items") or []]))
            check("评级注用的是街亭自己那套（不是「史书怎么写你就怎么打」）",
                  "水" in (ev.get("comment") or "") or "山" in (ev.get("comment") or ""),
                  ev.get("comment", "")[:24])
            if shots:
                lay4 = scene.layout(app)
                scene.draw(app.screen, app, lay4)
                pygame.image.save(app.screen, "assets/ui_jieting_result.png")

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
                pygame.image.save(app.screen, f"assets/ui_jieting_history{i + 1}.png")
    finally:
        savemod.SAVE_DIR, pref.PATH, prog.PATH = real_save, real_pref, real_prog
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    quiet = "--quiet" in sys.argv
    print("=" * 62)
    print("  街亭之战 · 自检")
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
