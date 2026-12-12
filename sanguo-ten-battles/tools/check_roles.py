"""
执方自检：十场战役，每一方都能执；换位之后，剧本、AI、评分、存档、界面全都跟着换。

为什么需要单独一份：
  前十份 check_*.py 都在验"这一场战役打得对不对"，验的都是**一个人**的视角 ——
  剧本原稿那一方。这一作加了"开局挑一方来执"，于是多出一整类错法，
  它们不会崩，只会让人看不懂：

    · 选了袁绍，屏幕上却还是曹操的决断（剧本没跟着换）
    · 选了孙权，AI 的张辽站着不动（AI 只认非玩家势力，换人后没接上）
    · 照史书走了完，评分却夸你"循史" —— 可史书对这一方是输的
    · 执袁绍第一回合就把官渡打下来（守方一夜之间变成无敌攻方）
    · 存档读回来，你执的人变了

  这几条都是"看起来在跑、其实是坏的"，靠人点一遍很难全发现，所以钉在这里。

用法：
  python -m tools.check_roles            跑全部检查
  python -m tools.check_roles --quick    跳过"全部走完"的重活，只查数据与界面
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SANGUO_SKIP_AUDIO", "1")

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


# 十场战役。CIDS 与 data/campaigns/index.json 同序，改剧本时这里也要跟着改。
CIDES = ["guandu", "chibi", "tongguan", "hefei", "hanzhong",
         "yiling", "jieting", "wuzhangyuan", "xiangfan", "mieshu"]

# 史书里这一场谁赢。fate 写错不会崩，只会让评分反转落到错的一方 ——
# 所以拿一张人写的表钉住它，而不是让代码"自己判断"。
HIST_WINNER = {"guandu": "wei", "chibi": "sun", "tongguan": "cao", "hefei": "wei",
               "hanzhong": "liu", "yiling": "wu", "jieting": "wei",
               "wuzhangyuan": "wei", "xiangfan": "cao", "mieshu": "wei"}

# 正史视角循史走完的分数。这是全项目的回归基线：
# 加法（执方、镜像剧本、评分反转）不许动到它一分。
CANON_SCORE = {"guandu": 99, "chibi": 99, "tongguan": 100, "hefei": 99,
               "hanzhong": 100, "yiling": 100, "jieting": 36,
               "wuzhangyuan": 43, "xiangfan": 43, "mieshu": 94}


# ============================================================
# 工具：把一场战役按"照史书走"打完
# ============================================================
def play(cid: str, fid: str, max_turn: int = 40):
    """
    执 fid，每个决断都挑 historical 那一条，打完为止。返回 (cp, sess, score, 回合数)。

    为什么用"照史书走"当探针：它是唯一一条**结局已知**的路。
    史书说袁绍输，那这条路的结局就必须是输；否则评分里"避覆辙"这一项
    就无从谈起（照着旧路走反而赢，还有什么覆辙可避）。
    """
    from core import scenario, story
    from core.game import GameSession
    from core.score import evaluate

    cp = scenario.load(f"{cid}.json")
    cp.rules["玩家势力"] = fid
    sess = GameSession(cp)
    guard = 0
    while not sess.is_over and guard < max_turn:
        guard += 1
        b = sess.beat
        if b:
            raw = next((x for x in story.beats(cp) if x["id"] == b["id"]), None)
            want = next((o["id"] for o in (raw or {}).get("options", [])
                         if o.get("historical")), None)
            if want and not story.choose(cp, b["id"], want)[0]:
                sess.skip()
            elif not want:
                sess.skip()
        sess.next_turn()
    return cp, sess, evaluate(sess), guard


def item(ev: dict, name: str) -> dict:
    return next((i for i in ev.get("items", []) if i["name"] == name), {})


# ============================================================
# 一、每一方都能执
# ============================================================
def t_roles():
    from core import scenario

    print("\n=== ① 十场，每一方都站得上场 ===")
    total = 0
    for cid in CIDES:
        cp = scenario.load(f"{cid}.json")
        rs = scenario.roles(cp)
        base = str(cp.rules.get("剧本势力") or cp.rules.get("玩家势力") or "")
        total += len(rs)
        check(f"{cid} 至少两方可选", len(rs) >= 2,
              "、".join(r["name"] for r in rs))
        check(f"{cid} 正史那一方排在第一位（界面默认停在这里）",
              bool(rs) and rs[0]["faction"] == base,
              f"{rs[0]['name']} / 剧本势力 {base}")
        check(f"{cid} 每个可选方都写清了攻守与史书胜负",
              all(r["stance"] in ("攻", "守", "援") and r["fate"] in ("胜", "败")
                  for r in rs),
              "、".join(f"{r['name']}{r['stance']}{r['fate']}" for r in rs))
        # 界面那一行"换一个位置"的说明。空着不会崩，但玩家不知道自己换了个什么。
        check(f"{cid} 每个可选方都有一句话（换个位置看同一场仗）",
              all(len(r["brief"]) >= 12 for r in rs))

        # 史书胜负要落在对的人身上：胜方的 fate 必须是"胜"。
        winner = HIST_WINNER[cid]
        w = next((r for r in rs if r["faction"] == winner), None)
        check(f"{cid} 史书里赢的是 {cp.factions[winner].name}，fate 也这么写",
              w is not None and w["fate"] == "胜",
              f"fate={w and w['fate']}")
    print(f"  —— 十场共 {total} 个可执方")


# ============================================================
# 一之二、难度标注：这一方当时有多难赢
# ============================================================
def t_difficulty():
    """
    难度是人对**当时形势**的判断：谁更可能赢，而不是谁兵多，也不是谁最后赢了。

    这三件事必须分开，否则这一项就是在复述已有的字段：
      · 兵多 —— 赤壁曹操二十二万，纸面最易，实际中；襄樊孙权一万六，纸面最弱，实际易。
      · 史书赢 —— 官渡曹操赢了，但那是全场最难的一手；合肥张辽赢了，也是难。
      · 谁更可能赢 —— 这才是难度。它要能同时容下"兵最多却不易""兵最少却不难"。

    所以下面不只查"有没有标"，还专门钉住这两个反例：
    它们一旦被"改成按兵力"的实现悄悄覆盖，测试立刻红。
    """
    from core import scenario

    print("\n=== ①之二 执方难度：易 / 中 / 难 ===")
    seen = {}
    for cid in CIDES:
        cp = scenario.load(f"{cid}.json")
        rs = scenario.roles(cp)
        lv = [r["difficulty"] for r in rs]
        for r in rs:
            seen[(cid, r["faction"])] = r
        check(f"{cid} 每一方都标了难度，且只认 易/中/难",
              all(x in scenario.DIFFICULTIES for x in lv),
              "、".join(f"{r['name']}{r['difficulty']}" for r in rs))
        # 不写理由的难度等于一个没有出处的数字，玩家只能当它不存在。
        check(f"{cid} 每一方都写了'难在哪'",
              all(len(r["difficulty_note"]) >= 10 for r in rs),
              "；".join(r["difficulty_note"][:16] for r in rs if r["difficulty_note"]))
        # 同一场里全都一样 = 没有区分度，那这一栏就没必要存在。
        check(f"{cid} 同一场里不是所有方同档",
              len(set(lv)) >= 2, "/".join(lv))

    # 用户给的那把标尺：官渡曹操难、袁绍易。
    g = {r["faction"]: r for r in scenario.roles(scenario.load("guandu.json"))}
    check("官渡：执曹操为「难」", g["wei"]["difficulty"] == "难", g["wei"]["difficulty_note"])
    check("官渡：执袁绍为「易」", g["yuan"]["difficulty"] == "易", g["yuan"]["difficulty_note"])

    # 反例一：兵最多的那一方不是"易"。赤壁曹操二十二万对五万，
    # 若实现偷偷按兵力算，他是全场唯一该拿"易"的人 —— 所以拿他钉。
    c = {r["faction"]: r for r in scenario.roles(scenario.load("chibi.json"))}
    top = max(c.values(), key=lambda r: r["troops"])
    check("赤壁：兵最多的一方（曹操）不等于「易」",
          top["faction"] == "cao" and c["cao"]["difficulty"] != "易",
          f"曹操 兵{top['troops']:,} 判 {c['cao']['difficulty']}")
    # 反例二：兵最少的那一方是"易"。襄樊孙权一万六，偷的是空城。
    x = {r["faction"]: r for r in scenario.roles(scenario.load("xiangfan.json"))}
    low = min(x.values(), key=lambda r: r["troops"])
    check("襄樊：兵最少的一方（孙权）判「易」",
          low["faction"] == "wu" and x["wu"]["difficulty"] == "易",
          f"孙权 兵{low['troops']:,} 判 {x['wu']['difficulty']}")

    # 难度不是史书胜负的同义词：赢了也可以难，输了也可以易。
    hard_winners = [k for k, r in seen.items() if r["fate"] == "胜" and r["difficulty"] == "难"]
    easy_losers = [k for k, r in seen.items() if r["fate"] == "败" and r["difficulty"] == "易"]
    check("难度与史书胜负是两个维度：有'赢了却难'的一方",
          bool(hard_winners),
          "、".join(f"{c}·{f}" for c, f in hard_winners[:4]))
    check("难度与史书胜负是两个维度：有'输了却易'的一方",
          bool(easy_losers),
          "、".join(f"{c}·{f}" for c, f in easy_losers[:4]))

    # 三档都要有人站：全挤在"难"或全挤在"易"，这一栏就等于没有。
    from collections import Counter

    tally = Counter(r["difficulty"] for r in seen.values())
    check("三档都有（易/中/难 各至少三方）",
          all(tally.get(k, 0) >= 3 for k in scenario.DIFFICULTIES),
          " ".join(f"{k}{tally.get(k, 0)}" for k in scenario.DIFFICULTIES))

    # 兜底（按兵力估）只该在"新剧本什么都没写"时用。
    # 十场若有一方落到兜底，说明数据漏了 —— 而兜底恰恰是按兵力算的，
    # 正是这一项要防的那件事。
    guessed = []
    for cid in CIDES:
        cp = scenario.load(f"{cid}.json")
        for r in scenario.roles(cp):
            if not scenario.difficulty_of(cp, r["faction"])["declared"]:
                guessed.append(f"{cid}·{r['faction']}")
    check("十场每一方的难度都写在剧本里（没有一方靠兵力兜底）",
          not guessed, "、".join(guessed[:4]))

    # 结算与顶栏读的是同一份：换人之后，两个地方不能各说一套。
    from core.game import GameSession
    from core.score import evaluate

    cp = scenario.load("hefei.json")
    sess = GameSession(cp, "wu")
    snap_lv = sess.snapshot().get("difficulty", {}).get("level")
    check("合肥执孙权：顶栏与剧本说的是同一个难度",
          snap_lv == "易", f"顶栏 {snap_lv}")
    ev = evaluate(sess)
    check("合肥执孙权：结算里也带难度（与顶栏一致）",
          ev.get("difficulty") == snap_lv, f"结算 {ev.get('difficulty')}")
    # 难度只报不算：它不该悄悄变成第六个评分项。
    # "算什么"那部分留给 t_baseline —— 十场正史分数钉在那里，
    # 谁把难度乘进了总分，那一段立刻红。
    check("难度不进总分（五项之外没有第六项，总分仍是各项之和）",
          ev["score"] == sum(i["got"] for i in ev["items"])
          and len(ev["items"]) == 5
          and all("难度" not in i["name"] for i in ev["items"]),
          f"{len(ev['items'])} 项，合计 {ev['score']}")


# ============================================================
# 二、换了人，剧本真的换了
# ============================================================
def t_story():
    from core import scenario, story

    print("\n=== ② 换人之后，摆到面前的是这一方该做的决断 ===")
    for cid in CIDES:
        cp = scenario.load(f"{cid}.json")
        base = cp.rules.get("剧本势力")
        main_ids = [b["id"] for b in cp.script.get("beats", [])]
        for r in scenario.roles(cp):
            fid = r["faction"]
            cp2 = scenario.load(f"{cid}.json")
            cp2.rules["玩家势力"] = fid
            bs = story.beats(cp2)
            ids = [b["id"] for b in bs]
            check(f"{cid}·{r['name']} 有剧本可走", len(bs) > 0, f"{len(bs)} 个节点")
            check(f"{cid}·{r['name']} 节点回合都在剧本范围内",
                  all(1 <= b.get("turn", 1) <= cp2.max_turn + 1 for b in bs))
            check(f"{cid}·{r['name']} 节点 id 不重复", len(ids) == len(set(ids)))
            # 每一方看到的都该是"自己那一份"：正史方是主视角，
            # 换了人就不能还把主视角端上来 —— 那等于换个人名念同一份台词。
            same_as_main = ids == main_ids
            if cp.same_bloc(fid, base):
                # 同阵营（赤壁的刘备、灭蜀的钟会）共用主视角是有意的：
                # 联军开一次会，决断是共同的。所以这里只要求"有戏"，不要求"不同"。
                pass
            else:
                check(f"{cid}·{r['name']} 拿到的是自己那份剧本，不是主视角",
                      not same_as_main,
                      "与主视角相同" if same_as_main else f"{ids[:2]}…")


# ============================================================
# 三、没选中的那几方交给 AI，它们得会动
# ============================================================
def t_ai_moves():
    from core import ai, scenario
    from core.entities import ArmyState
    from core.game import GameSession

    print("\n=== ③ 没被选中的势力交给 AI，四回合内必须出手 ===")
    for cid in CIDES:
        cp0 = scenario.load(f"{cid}.json")
        for r in scenario.roles(cp0):
            fid = r["faction"]
            cp = scenario.load(f"{cid}.json")
            cp.rules["玩家势力"] = fid
            sess = GameSession(cp)
            lines = []
            snap = {a.id: (a.location, a.troops, a.state) for a in cp.armies.values()}
            for _ in range(4):
                if sess.is_over:
                    break
                lines += ai.act(cp)
                sess.next_turn()
            moved = [a.id for a in cp.armies.values()
                     if a.faction_id != fid and not cp.same_bloc(a.faction_id, fid)
                     and snap.get(a.id) != (a.location, a.troops, a.state)]
            # "AI 没动"有两种：一种是坏的（换人之后 AI 没人管了），
            # 一种是剧本要的（合肥的孙权十回合不攻、灭蜀的蜀军全线退守）。
            # 后者写在 rules.AI.守拙 里，所以有闸门就认它不是 bug ——
            # 但闸门要有"为什么"，一句空话不算。
            gates = [g for g in (cp.rules.get("AI", {}).get("守拙") or [])
                     if g.get("faction") != fid and not cp.same_bloc(g.get("faction", ""), fid)
                     and int(g.get("至回合", 0)) >= 4 and str(g.get("why") or "").strip()]
            check(f"{cid}·执{r['name']}时，AI 一方有军令或部队变化（或按史实按兵不动）",
                  bool(lines) or bool(moved) or bool(gates),
                  f"军令 {len(lines)} 条 / 变动 {len(moved)} 支"
                  + (f" / 史实闸门 {gates[0]['faction']} 按住 {gates[0]['至回合']} 回合"
                     if gates else ""))


# ============================================================
# 四、攻守互换：换到对面，第一旬不许攻城
# ============================================================
def t_swap():
    from core import scenario
    from core.entities import ArmyState
    from core.game import GameSession

    print("\n=== ④ 守方换攻方：先安营，不许一回合结束战斗 ===")

    def probe(cid: str, fid: str, turn: int, army: str = "", city: str = "") -> tuple:
        """
        让这一方最强的一支兵"发兵"，去打某座敌城，返回 (能不能打, 为什么)。

        为什么断言的是"为什么"而不是"能不能"：能不能打还要看路有多远 ——
        袁绍的主力第一旬离许都九里半，超出本回合行军能力，那是地图的事。
        整备闸门只该改一句话：把"太远/状态不对"换成"大军初至，先定方略"。
        所以比的是理由：第一旬的理由必须是整备，第二旬不能再是整备。
        """
        cp = scenario.load(f"{cid}.json")
        cp.rules["玩家势力"] = fid
        sess = GameSession(cp)
        cp.turn = turn
        aid = army or max(cp.armies_of(fid), key=lambda a: a.troops).id
        cp.armies[aid].state = ArmyState.MARCH
        target = city or next(c.id for c in cp.cities.values()
                              if not cp.same_bloc(c.faction_id, fid))
        return sess.can_attack(aid, target)

    gate = "大军初至"

    ok1, why1 = probe("guandu", "wei", 1)
    check("官渡执曹操：第一回合不受整备限制", gate not in why1, why1[:26])

    ok2, why2 = probe("guandu", "yuan", 1)
    ok3, why3 = probe("guandu", "yuan", 2)
    check("官渡执袁绍：第一回合被整备按住", gate in why2, why2[:26])
    check("官渡执袁绍：第二回合不再因整备被拦", gate not in why3, why3[:26])

    ok4, why4 = probe("hefei", "wu", 1)
    ok5, why5 = probe("hefei", "wu", 2, army="sun_main", city="hefei")
    check("合肥执孙权：第一回合被整备按住", gate in why4, why4[:26])
    check("合肥执孙权：第二回合真的能打合肥（五里，射程之内）", ok5, why5[:26])

    # 整备只该管"换到对面"的那个人。正史视角一分开局就不受这条约束，
    # 否则曹操执官渡也得先干等一旬 —— 那是把补丁打到了不该打的人身上。
    for cid, fid in (("guandu", "wei"), ("hefei", "wei"), ("hanzhong", "liu")):
        ok, why = probe(cid, fid, 1)
        check(f"{cid}·{scenario.load(cid + '.json').factions[fid].name} 第一回合不受整备限制",
              gate not in why, why[:26])


# ============================================================
# 五、照史书走，就得走到史书的结局去
# ============================================================
def t_faithful():
    from core import scenario

    print("\n=== ⑤ 照史书走完，结局要与史书同向 ===")
    for cid in CIDES:
        cp0 = scenario.load(f"{cid}.json")
        for r in scenario.roles(cp0):
            fid = r["faction"]
            cp, sess, ev, turns = play(cid, fid)
            got = item(ev, "胜局").get("got", 0)
            won = got > 0
            if r["fate"] == "败":
                check(f"{cid}·{r['name']}（史书里败）照史书走到底，没赢",
                      not won,
                      f"{ev['score']} {ev['grade']} · {sess.reason[:20]}")
                # 败方的"循史"必须反算成"避覆辙"，否则一路照抄还被夸循史。
                if not cp.same_bloc(fid, cp.rules.get("剧本势力")):
                    check(f"{cid}·{r['name']} 的史书项已反算（避覆辙）",
                          item(ev, "避覆辙").get("got", -1) == 0,
                          f"避覆辙 {item(ev, '避覆辙').get('got')}")
            else:
                check(f"{cid}·{r['name']}（史书里胜）照史书走，赢了",
                      won, f"{ev['score']} {ev['grade']} · {sess.reason[:20]}")


# ============================================================
# 六、正史基线：一分都不许动
# ============================================================
def t_baseline():
    from core import scenario

    print("\n=== ⑥ 正史十场分数与旧版一致 ===")
    for cid in CIDES:
        base = scenario.load(f"{cid}.json").rules.get("剧本势力")
        cp, sess, ev, turns = play(cid, base)
        want = CANON_SCORE[cid]
        check(f"{cid} 正史视角仍是 {want} 分 {ev['grade']} 级",
              ev["score"] == want, f"实际 {ev['score']}（{turns} 回合）")


# ============================================================
# 七、存档要记住你执的是谁
# ============================================================
def t_save():
    import pygame

    from core import save as savemod
    from core import scenario
    from core.game import GameSession

    print("\n=== ⑦ 存了再读，执的人还是那个人 ===")
    real = savemod.SAVE_DIR
    savemod.SAVE_DIR = real / "_roles_selftest"
    try:
        cp = scenario.load("guandu.json")
        cp.rules["玩家势力"] = "yuan"
        sess = GameSession(cp)
        sess.next_turn()
        savemod.save_session(sess, "slot1", stamp="2026-12-11 12:00")
        back = savemod.load_session("slot1")
        check("存档存在", back is not None)
        check("读回来还执袁绍", back is not None
              and back.cp.rules.get("玩家势力") == "yuan",
              back and back.cp.rules.get("玩家势力"))
        check("读回来剧本还是袁绍那一份", back is not None
              and [b["id"] for b in __import__("core.story", fromlist=["beats"]).beats(back.cp)]
              == [b["id"] for b in __import__("core.story", fromlist=["beats"]).beats(cp)])
    finally:
        shutil.rmtree(savemod.SAVE_DIR, ignore_errors=True)
        savemod.SAVE_DIR = real


# ============================================================
# 八、界面：那一排势力卡
# ============================================================
def t_ui():
    import pygame

    from core import progress as prog
    from core import scenario
    from core import settings as pref
    from ui import prepare
    from ui.app import App

    print("\n=== ⑧ 准备界面上的势力卡 ===")
    pygame.init()
    pygame.display.set_mode((1080, 676))
    real_pref, real_prog = pref.PATH, prog.PATH
    pref.PATH = Path("assets") / "_roles_pref.json"
    prog.PATH = Path("assets") / "_roles_prog.json"
    try:
        app = App()
        app.scene = "prepare"
        app.pick = "guandu"
        meta = next(c for c in app.catalog if c["id"] == "guandu")
        br = prepare.brief(app, meta)
        lay = prepare.layout(app)

        check("简报里带上了可选执方", len(br.get("roles") or []) == 2,
              "、".join(r["name"] for r in br.get("roles") or []))
        check("界面上每个可选方都有一格", len(lay.get("roles") or []) == len(br["roles"]))
        rs = br["roles"]
        check("默认光标停在曹操（剧本原稿那一方）",
              app.role_of("guandu", rs) == "wei", app.role_of("guandu", rs))

        # 点第二格（袁绍）—— 换位只应该"记下来"，不能当场换局。
        app.set_role("guandu", rs[1]["faction"])
        check("点了袁绍，选择被记住", app.role_of("guandu", rs) == "yuan",
              app.role_of("guandu", rs))
        check("只是记下，还没开局", app.session is None)

        check("点了袁绍，开局执的就是袁绍", app.start_campaign("guandu")
              or app.session.player == "yuan", app.session.player)
        check("开局后剧本是袁绍那份",
              app.session.beat is None or app.session.cp.rules.get("玩家势力") == "yuan")

        # 存的选择失效时要回默认，不能带着一个不存在的势力开局。
        app.set_role("guandu", "不存在的人")
        check("记下的势力不在可选清单里就回正史",
              app.role_of("guandu", rs) == "wei", app.role_of("guandu", rs))

        # 灭蜀这种"正史方不止一家"的局：默认必须是邓艾，不是兵力最多的钟会。
        app2 = App()
        app2.scene = "prepare"
        meta2 = next(c for c in app2.catalog if c["id"] == "mieshu")
        br2 = prepare.brief(app2, meta2)
        check("灭蜀默认执邓艾（不是十二万的钟会）",
              app2.role_of("mieshu", br2["roles"]) == "wei",
              app2.role_of("mieshu", br2["roles"]))
    finally:
        pref.PATH, prog.PATH = real_pref, real_prog
        pygame.quit()


# ============================================================
# 九、随机乱点：换人之后不许有哪条路崩
# ============================================================
def t_random():
    import random

    from core import scenario, story
    from core.game import GameSession
    from core.score import evaluate

    print("\n=== ⑨ 每一方随机乱点三局，不许崩 ===")
    bad = []
    for cid in CIDES:
        cp0 = scenario.load(f"{cid}.json")
        for r in scenario.roles(cp0):
            for seed in range(3):
                rng = random.Random(f"{cid}|{r['faction']}|{seed}")
                cp = scenario.load(f"{cid}.json")
                cp.rules["玩家势力"] = r["faction"]
                sess = GameSession(cp)
                try:
                    guard = 0
                    while not sess.is_over and guard < 40:
                        guard += 1
                        b = sess.beat
                        if b:
                            opts = [o for o in sess.options() if o["available"]]
                            if opts and rng.random() < 0.75:
                                sess.choose(b["id"], rng.choice(opts)["id"])
                            else:
                                sess.skip()
                        sess.next_turn()
                    evaluate(sess)
                except Exception as e:                       # noqa: BLE001
                    bad.append(f"{cid}/{r['faction']}/{seed}: {type(e).__name__} {e}")
    check("十场 × 每一方 × 三局随机乱点，没有一局崩", not bad,
          "；".join(bad[:3]))


def main() -> int:
    quick = "--quick" in sys.argv
    print("=" * 62)
    print("  执 方 · 自 检（十场 × 每一方）")
    print("=" * 62)

    t_roles()
    t_difficulty()
    t_story()
    t_ai_moves()
    t_swap()
    if not quick:
        t_faithful()
        t_baseline()
        t_random()
    t_save()
    t_ui()

    print("\n" + "-" * 62)
    print(f"通过 {PASS} 项，失败 {FAIL} 项")
    print("-" * 62)
    print("执方自检通过 [OK]" if FAIL == 0 else "执方自检有失败项 [FAIL]")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
