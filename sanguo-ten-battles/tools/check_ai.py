"""
AI 对手与盟友自检：权限、可复现、史实闸门、后勤闸门、劫粮、循史不倒退。

为什么这一份不能并进 check_chibi / check_tongguan：
  那两份验的是"这一场战役讲得对不对"，这一份验的是"另一群人在场时会怎样"。
  它们会在同一处互相干扰 —— 比如 AI 一动，赤壁的结束回合就往后挪一位，
  到时候分不清是剧本错了还是 AI 错了。所以分开，各自有一杆秤。

六件事，每一件都对应一个"会悄悄坏掉"的地方：
  ① 权限       —— 玩家能不能替袁绍下命令（能，则整层 AI 白做）
  ② 可复现     —— 读档会不会刷出不同的 AI 行为（会，则玩家多一个重掷按钮）
  ③ 史实闸门   —— 袁绍会不会第一回合就强攻官渡（会，则官渡两回合结束）
  ④ 不取空城   —— 张郃之谏不听，这一条是否真的落在了代码里
  ⑤ 后勤闸门   —— 粮道断了还会不会硬着头皮出击
  ⑥ 劫粮       —— 成功率会不会随戒严下降；劫完能不能再攻城；守粮的能不能走
  最后再跑十场战役的循史路线：AI 再会动，也不能把史实那条路堵死。
  合肥那一场尤其要留在这一份里：它的史实闸门写了「城坚不退」这个开关，
  是唯一一处"守军寡少也不许当空城"的例外 —— 它坏掉的时候，孙权第一回合
  就会并力急攻，"八百破十万"整段戏就没有立足之地了。

用法：
  python -m tools.check_ai
"""

from __future__ import annotations

import sys

from core import ai, raid, score, scenario
from core.entities import ArmyState
from core.game import GameSession
from core.story import add_flag
from core.turn import army_need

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


def _hist_pick(s: GameSession):
    opts = s.options()
    h = next((o for o in opts if o.get("historical") and o["available"]), None)
    if h:
        return h["id"]
    alt = next((o for o in opts if o["available"]), None)
    return alt["id"] if alt else None


def _play_hist(file: str, cap: int = 40):
    cp = scenario.load(file)
    s = GameSession(cp)
    guard = 0
    while not s.is_over and guard < cap:
        guard += 1
        b = s.beat
        if b is not None:
            oid = _hist_pick(s)
            if oid:
                s.choose(oid)
        s.next_turn()
    return s, score.evaluate(s)


# ============================================================
# ① 权限
# ============================================================
def t_permission() -> None:
    s = GameSession(scenario.load("guandu.json"))
    ok, msg = s.set_state("yan_main", "发兵")
    check("玩家不能替袁绍下命令", not ok, msg)
    ok2, _ = s.set_state("cao_main", "发兵")
    check("玩家能指挥自己的部队", ok2)

    ok3, res = s.attack("yan_yanliang", "baima")
    check("非玩家部队不能代其出战", not ok3, res.get("error", ""))

    check("非玩家部队的劫粮目标为空", s.raid_targets("yan_main") == [])


# ============================================================
# ② 可复现
# ============================================================
def t_reproducible() -> None:
    def run() -> tuple:
        cp = scenario.load("guandu.json")
        cp.turn = 4
        lines = ai.act(cp)
        state = tuple((fid, cp.effective_troops(fid),
                       round(cp.supply_of(fid).route, 3),
                       cp.supply_of(fid).stock) for fid in cp.factions)
        return lines, state

    a_lines, a_state = run()
    b_lines, b_state = run()
    check("同一回合重跑，AI 的战报一字不差", a_lines == b_lines,
          f"{len(a_lines)} 条")
    check("同一回合重跑，局面一模一样", a_state == b_state, str(a_state[:2]))


# ============================================================
# ③ 史实闸门
# ============================================================
def t_history_gate() -> None:
    cp = scenario.load("guandu.json")
    cp.turn = 1
    attacked = []
    for t in range(1, 8):
        cp.turn = t
        lines = ai.act(cp)
        attacked += [x for x in lines if "攻官渡" in x]
        if cp.cities["guandu"].faction_id != "wei":
            break
    check("第 1~7 回合，袁绍不曾强攻官渡", not attacked,
          "、".join(attacked) if attacked else "张郃之谏未被采纳")
    check("官渡仍在曹操手里", cp.cities["guandu"].faction_id == "wei")

    # 闸门只是"不许浪战"，不是"永远不打"：把回合推过时限、粮道也通畅，
    # 守军又薄，这一仗就应该打得起来。
    cp2 = scenario.load("guandu.json")
    cp2.turn = 8
    cp2.armies["cao_main"].troops = 12000
    cp2.armies["yan_main"].troops = 100000
    lines2 = ai.act(cp2)
    check("过了时限、守军又薄，袁绍就会动手",
          cp2.cities["guandu"].faction_id != "wei" or any("攻官渡" in x for x in lines2),
          "；".join(lines2[:2]))


# ============================================================
# ④ 不取空城
# ============================================================
def t_no_empty() -> None:
    cp = scenario.load("guandu.json")
    cp.turn = 9                       # 闸门的时限已过
    cp.armies["cao_main"].troops = 0   # 官渡空虚
    cp.turn = 9
    lines = ai.act(cp)
    check("袁绍不取空城（张郃之谏不听）",
          cp.cities["guandu"].faction_id == "wei",
          "；".join(lines[:2]) or "按兵不动")

    # 别的势力没有这条秉性，空城照取 —— 证明这不是"全都不打空城"的硬编码
    cp2 = scenario.load("tongguan.json")
    cp2.turn = 6
    cp2.factions["cao"].army_ids = [a for a in cp2.factions["cao"].army_ids]
    cp2.armies["cao_main"].troops = 0
    ai.act(cp2)
    check("马超会趁虚取弘农（他不是袁绍）",
          cp2.cities["hongnong"].faction_id == "ma",
          f"弘农归 {cp2.cities['hongnong'].faction_id}")


# ============================================================
# ④′ 城坚不退
# ============================================================
def t_walled() -> None:
    """
    ESCAPE_RATIO 那条"空城出口"的例外。

    闸门原本写的是"守军不到攻方一成五，就不算浪战"。合肥七千守十万只有 7%，
    这条出口一让开，孙权第一回合就并力急攻 —— 史书上他顿于城下十余日，
    始终没去填城壕。挡他的不是"城里有没有人"，是"这城攻不下来"。

    所以剧本多了个「城坚不退」键。这里验两件事：有它时十回合不动手，
    拆了它立刻动手。只验前者不够 —— 万一是别的原因（粮不够、路太远）
    恰巧没打，这条断言会替一个坏掉的开关背书。
    """
    cp = scenario.load("hefei.json")
    lines_all = []
    for t in range(1, 11):
        cp.turn = t
        lines_all += ai.act(cp)
    check("合肥：孙权十回合不曾强攻（城坚，不是城空）",
          not any("攻合肥" in x for x in lines_all),
          "、".join(x for x in lines_all if "攻合肥" in x) or "各军按兵于逍遥津北")
    check("合肥仍在张辽手里", cp.cities["hefei"].faction_id == "wei")

    cp2 = scenario.load("hefei.json")
    cp2.rules["AI"]["守拙"][0].pop("城坚不退")
    cp2.turn = 1
    lines2 = ai.act(cp2)
    check("拆掉「城坚不退」，同一回合孙权就会强攻（开关真的在起作用）",
          any("攻合肥" in x for x in lines2),
          "；".join(x for x in lines2 if "攻合肥" in x) or "仍然不动 —— 开关没接上")


# ============================================================
# ⑤ 后勤闸门
# ============================================================
def t_supply_gate() -> None:
    cp = scenario.load("guandu.json")
    cp.turn = 9
    cp.armies["cao_main"].troops = 12000     # 守军薄，正常会打
    cp.supply_of("yuan").route = 0.45        # 但粮道断了
    ok, why = ai.fed(cp, "yuan")
    check("粮道 45% 判为「不敢出击」", not ok, why)
    lines = ai.act(cp)
    check("粮道断了就不打（哪怕守军很薄）",
          cp.cities["guandu"].faction_id == "wei", "；".join(lines[:2]))

    need = sum(army_need(a) for a in cp.armies_of("yuan"))
    cp.supply_of("yuan").route = 1.0
    cp.supply_of("yuan").stock = int(need * 0.5)
    ok2, why2 = ai.fed(cp, "yuan")
    check("仓储不足两旬也判为「不敢出击」", not ok2, why2)


# ============================================================
# ⑥ 劫粮
# ============================================================
def t_raid() -> None:
    cp = scenario.load("guandu.json")
    cp.turn = 3
    army = cp.armies["cao_main"]
    targets = raid.raid_targets(cp, army)
    check("曹操中军能劫袁绍", any(t["faction"] == "yuan" for t in targets),
          f"{len(targets)} 个目标")

    p0 = raid.chance_of(cp, army, "yuan")
    add_flag(cp, "raid_alert@yuan@3")          # 对方戒严
    p1 = raid.chance_of(cp, army, "yuan")
    check("对方戒严后成功率下降", p1 < p0, f"{p0:.0%} -> {p1:.0%}")

    # 守粮部队不能出去劫粮（它一走，自家粮仓就空了）
    chunyu = cp.armies["yan_chunyu"]
    check("守粮部队不能去劫粮", raid.raid_targets(cp, chunyu) == [],
          raid.why_not(cp, chunyu))

    # 兵太少分不出轻骑
    weak = cp.armies["yan_wenchou"]
    weak.troops = 2000
    check("不足三千人不能劫粮", raid.raid_targets(cp, weak) == [],
          raid.why_not(cp, weak))

    # ---- 真打一次：用固定种子，验"劫完即收兵、不能再攻城" ----
    cp2 = scenario.load("guandu.json")
    cp2.turn = 3
    s = GameSession(cp2)
    s.set_state("cao_main", "发兵")
    ok, res = s.raid("cao_main", "yuan", seed=7)
    check("能下令劫粮", ok, "；".join(res.get("msgs", [])[:2]))
    check("劫完自动收兵", cp2.armies["cao_main"].state is ArmyState.DEFEND,
          cp2.armies["cao_main"].state.value)
    ok2, why2 = s.can_attack("cao_main", "wuchao")
    check("劫完这回合不能再攻城", not ok2, why2)

    # ---- 抢回来的粮进自家仓；烧的是转运大仓 ----
    cp3 = scenario.load("guandu.json")
    cp3.turn = 3
    before = cp3.supply_of("wei").stock
    up = 0
    hit = 0
    for seed in range(40):
        cp3 = scenario.load("guandu.json")
        cp3.turn = 3
        b = cp3.supply_of("wei").stock
        ok3, r3 = raid.raid(cp3, "cao_main", "yuan", rng=__import__("random").Random(seed))
        if ok3 and r3["success"]:
            hit += 1
            if cp3.supply_of("wei").stock > b:
                up += 1
    check("劫成的回合，我方仓储确有增加", up == hit and hit > 0,
          f"{hit}/40 次得手")

    # ---- 失败要折兵 ----
    cp4 = scenario.load("guandu.json")
    cp4.turn = 3
    t0 = cp4.armies["cao_main"].troops
    lost = 0
    for seed in range(60):
        cp4 = scenario.load("guandu.json")
        cp4.turn = 3
        a0 = cp4.armies["cao_main"].troops
        ok4, r4 = raid.raid(cp4, "cao_main", "yuan", rng=__import__("random").Random(seed))
        if ok4 and not r4["success"]:
            lost += 1
            assert cp4.armies["cao_main"].troops < a0
    check("劫不成就折兵（并且不是零概率）", lost > 0, f"{lost}/60 次失手")


# ============================================================
# ⑦ 循史不倒退
# ============================================================
def t_history_ok() -> None:
    for f, nm in (("guandu.json", "官渡"), ("chibi.json", "赤壁"),
                  ("tongguan.json", "潼关"), ("hefei.json", "合肥"),
                  ("hanzhong.json", "汉中"), ("yiling.json", "夷陵")):
        s, ev = _play_hist(f)
        player = s.player
        win = s.winner == player
        check(f"{nm}：循史路线仍然能赢", win,
              f"T{s.cp.turn} {s.reason[:22]}")
        check(f"{nm}：循史仍拿 S 级", ev.get("grade") == "S",
              f"{ev.get('score')} 分 {ev.get('grade')}")

    # 襄樊是唯一的例外：它的循史路线本来就通向败亡。
    # 所以这里验的不是"能赢"，是"AI 在场，史书那个结局没有被冲掉" ——
    # 关羽仍然在第十回合溃散，荆州仍然落到孙权手里。若哪天有人把守拙调松，
    # 让吕蒙提前动手、或者让曹操不围自退，这一条会先红。
    s, ev = _play_hist("xiangfan.json")
    check("襄樊：循史仍走到史书那个结局（败走麦城）",
          s.winner != s.player and s.cp.turn == 10,
          f"T{s.cp.turn} {s.reason[:24]}")
    check("襄樊：AI 没有替关羽把荆州守住",
          s.cp.cities["jiangling"].faction_id != "liu",
          s.cp.cities["jiangling"].faction_id)
    check("襄樊：循史评级是 D（照史书走，就照史书的结局收场）",
          ev.get("grade") == "D", f"{ev.get('score')} 分 {ev.get('grade')}")

    # 街亭是第二个例外，理由比襄樊更硬：史书那个决定（上山、不听王平）本身就是败着。
    # 这里要验三件事 —— 输得掉、评级是 D、而且王平那一千人没有跟着一起溃。
    # 最后一条是引擎的：断水只砸马谡中军的士气，山下道口有水喝。
    s, ev = _play_hist("jieting.json")
    check("街亭：循史仍是输（山上的水不是兵书能背出来的）",
          s.winner != s.player, f"T{s.cp.turn} {s.reason[:24]}")
    check("街亭：循史评级是 D", ev.get("grade") == "D",
          f"{ev.get('score')} 分 {ev.get('grade')}")
    wp = s.cp.armies["wang_ping"]
    ms = s.cp.armies["ma_su"]
    check("街亭：溃的是马谡中军，王平那千人还在（史书：鸣鼓自守，收散兵而还）",
          ms.state.value == "溃散" and wp.state.value != "溃散" and wp.troops > 500,
          f"马谡 {ms.state.value} / 王平 {wp.troops:,} 人 {wp.state.value}")

    # 五丈原是第三个例外，而且它连"败"都算不上：一百多天里他没输一场，
    # 只是秋天到了。这里要验的是 —— AI 在五个多月里一次也没有替司马懿出战。
    # 若哪天有人把守拙调松、或者把 wei 的进取抬起来，这一条会先红。
    s, ev = _play_hist("wuzhangyuan.json")
    check("五丈原：循史走不到胜利（他的垒一百天没被攻破，你的粮先薄了）",
          s.winner != s.player, f"T{s.cp.turn} {s.reason[:24]}")
    check("五丈原：循史评级是 D", ev.get("grade") == "D",
          f"{ev.get('score')} 分 {ev.get('grade')}")
    check("五丈原：司马懿的垒始终没被攻下（渭南还在魏手里）",
          s.cp.cities["weinan"].faction_id == "wei",
          s.cp.cities["weinan"].faction_id)
    check("五丈原：魏军二十万基本没折（他没打，所以没输）",
          s.cp.effective_troops("wei") > 150000,
          f"{s.cp.effective_troops('wei'):,}")

    # 灭蜀是唯一一场"循史就是最优解"的后期战役：史书那条路（阴平—江油—绵竹—成都）
    # 四十天走完，本来就是满分。这里要验的不是"能不能赢"，是 AI 别把这条路弄坏 ——
    # 钟会的十二万不能越过守拙去打成都（它一打下，奇袭就白走了），
    # 姜维的五万也不能自己散掉（他史实上是听到消息才降的）。
    s, ev = _play_hist("mieshu.json")
    check("灭蜀：循史仍然能赢（四十天灭蜀）", s.winner == s.player,
          f"T{s.cp.turn} {s.reason[:22]}")
    check("灭蜀：循史仍拿 S", ev.get("grade") == "S",
          f"{ev.get('score')} 分 {ev.get('grade')}")
    check("灭蜀：AI 没有替邓艾把成都打下来（钟会一路都被堵在剑阁）",
          s.cp.cities["chengdu"].faction_id == "wei"
          and s.cp.armies["deng_ai"].troops > 8000,
          f"成都归{s.cp.cities['chengdu'].faction_id} / 邓艾余{s.cp.armies['deng_ai'].troops:,}")
    check("灭蜀：姜维那五万还在剑阁（他是听到消息才降的，不是被打散）",
          s.cp.armies["jiang_wei"].state.value != "溃散"
          and s.cp.armies["jiang_wei"].troops > 30000,
          f"{s.cp.armies['jiang_wei'].troops:,} / {s.cp.armies['jiang_wei'].state.value}")


# ============================================================
# ⑧ AI 的战报要说人话
# ============================================================
def t_report() -> None:
    cp = scenario.load("guandu.json")
    cp.turn = 3
    lines = ai.act(cp)
    check("AI 行动都带〔势力〕前缀", all(x.startswith("〔") for x in lines),
          f"{len(lines)} 条")
    check("AI 行动写进了战报", all(any(x in e for e in cp.log) for x in lines),
          f"战报末条 {cp.log[-1][:24] if cp.log else ''}")
    # 战报不能只有"谁攻谁"，得有代价或结果
    check("战报里能看出结果（下城/不克/折损/粮道）",
          any(k in "".join(lines) for k in ("已下", "不克", "折损", "粮道", "屯田", "收兵")),
          "；".join(lines[-2:]))


def main() -> int:
    print("=" * 62)
    print("AI 对 手 与 盟 友 · 自 检")
    print("=" * 62)

    t_permission()
    t_reproducible()
    t_history_gate()
    t_no_empty()
    t_walled()
    t_supply_gate()
    t_raid()
    t_report()
    t_history_ok()

    print("\n" + "-" * 62)
    print(f"通过 {PASS} 项，失败 {FAIL} 项")
    print("-" * 62)
    print("AI 层自检通过 [OK]" if FAIL == 0 else "AI 层自检有失败项 [FAIL]")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
