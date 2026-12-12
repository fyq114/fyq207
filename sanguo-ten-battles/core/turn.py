"""
回合推进：状态机 + 结算顺序 + 胜负判定

一回合 = 10 天（一旬）。官渡 12 回合 ≈ 120 天，对应史实从八月到十一月。

────────────────────────────────────────────
为什么结算要按固定顺序
────────────────────────────────────────────
回合制游戏的所有争议都来自"顺序"。比如"先扣粮还是先打士气"，
差一步，断粮的军队就会在死前多打一回合。

本文件的顺序（也是唯一的真相）：
  ① 屯田产出      —— 先种地，粮才到手
  ② 算全军需求    —— 有多少张嘴要吃
  ③ 查粮道运力    —— 路能运多少（Supply.route 的唯一作用）
  ④ 实送 = min(库存, 运力) —— 有粮运不到 = 没粮
  ⑤ 分粮 + 缺口率 -> 士气
  ⑥ 疲劳、士气的自然变化
  ⑦ 断粮 -> 逃兵 -> 溃散
  ⑧ 回合 +1 -> 胜负判定

这个顺序的意义：袁绍「有粮但运不到」，所以他的军粮永远差一截，
士气每回合往下掉，拖到 8 回合左右自己就散了 —— 不用曹操打。

────────────────────────────────────────────
状态机（你要求的发兵 / 屯田 / 防守）
────────────────────────────────────────────
        待命 IDLE
        ├─ 发兵 ──> 行军 MARCH ──> 防守 DEFEND
        ├─ 屯田 ──> 屯田 FARM
        └─ 防守 ──> 防守 DEFEND
  任意状态 ──士气归零──> 溃散 ROUT（不可指挥，每回合逃散）

每种状态对三件事有影响，全部集中在下面两张表里，改数值只改这两处。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from core.entities import Army, ArmyState, Campaign, City

# ============================================================
# 全局常量
# ============================================================
TURN_DAYS = 10          # 一回合 = 10 天（一旬）

# 每万人每天的粮食消耗（千石）。所有粮草数值都用这个单位换算。
FOOD_PER_WAN = 1.0

# 农田产出系数：每回合产出 = 人口 × 农田等级 × 系数（千石）
FARM_COEF = 0.0001

# 屯田状态对所在城池产出的加成。
# 1.35 时屯田和防守的差距只有 5%，玩家没有理由去屯田；
# 提到 2.0 后屯田能明显缓解缺粮，代价是战力只剩 0.55 倍（守不住城）。
FARM_BONUS = 2.0

# 一旬之内，一座城最多能搬出存粮的几成。
# 这个系数是"仓廪吞吐量"的抽象：城里有 3000 石，也不可能十天全搬空。
# 定得太高，城内粮仓就变成无限后勤，粮道失去意义。
LOCAL_GRAIN_RATE = 0.25

# ---- 状态 -> 粮食消耗倍率 ----
STATE_FOOD: Dict[ArmyState, float] = {
    ArmyState.IDLE: 1.00,
    ArmyState.MARCH: 1.20,     # 行军多耗 20%
    ArmyState.DEFEND: 1.00,
    ArmyState.FARM: 0.85,      # 屯田自给，吃得少
    ArmyState.ROUT: 0.30,      # 溃兵四散，剩下的人吃得少
}

# ---- 状态 -> 战力倍率（第 5 步计算战损时用）----
STATE_POWER: Dict[ArmyState, float] = {
    ArmyState.IDLE: 1.00,
    ArmyState.MARCH: 0.95,     # 行军途中队形散，战力打折
    ArmyState.DEFEND: 1.25,    # 结营/守城加成
    ArmyState.FARM: 0.55,      # 拿着锄头打不了仗
    ArmyState.ROUT: 0.00,      # 溃散不参战
}

# ---- 状态转换白名单：不在表里的转换一律拒绝 ----
# 注意：任何状态都不允许"转成 ROUT"。
# 溃散只能由士气归零在 resolve_turn 内部直接赋值触发，
# 玩家没有"主动溃散"这个按钮 —— 那是弃军，不是战术。
ALLOWED: Dict[ArmyState, set] = {
    ArmyState.IDLE: {ArmyState.MARCH, ArmyState.DEFEND, ArmyState.FARM},
    ArmyState.MARCH: {ArmyState.DEFEND, ArmyState.IDLE},
    ArmyState.DEFEND: {ArmyState.MARCH, ArmyState.FARM, ArmyState.IDLE},
    ArmyState.FARM: {ArmyState.MARCH, ArmyState.DEFEND, ArmyState.IDLE},
    ArmyState.ROUT: set(),     # 溃散之后不能再被指挥，只能等它自己散完
}


# ============================================================
# 状态机
# ============================================================
def set_state(cp: Campaign, army_id: str, new_state: ArmyState) -> Tuple[bool, str]:
    """
    改变一支军队的状态。返回 (是否成功, 说明)。

    为什么要走这个函数、而不是直接 a.state = xxx：
    直接赋值等于没有规则——屯田的军队可以瞬间转成行军，
    中间不付任何代价，"屯田"就成了免费的补粮按钮。
    """
    army = cp.armies.get(army_id)
    if army is None:
        return False, f"没有这支部队：{army_id}"

    old = army.state
    if new_state is old:
        return False, f"{army.name} 已经是{old.value}状态"

    if new_state not in ALLOWED[old]:
        return False, f"{army.name} 不能从{old.value}变成{new_state.value}"

    # 屯田必须有城可种
    if new_state is ArmyState.FARM:
        if not army.location or army.location not in cp.cities:
            return False, f"{army.name} 不在任何城池，无法屯田"
        # 而且得是自家的城。原来只判"在城里"，于是会出现曹操在刚被孙权夺回的
        # 乌林城里"就地屯田"——那不是屯田，是抢粮，还得按农田产出算，荒唐。
        c = cp.cities[army.location]
        if not cp.same_bloc(c.faction_id, army.faction_id):
            return False, f"{army.name} 驻在{c.name}（非我方城池），无从屯田"

    army.state = new_state
    cp.log_line(f"{army.name} 由{old.value}转为{new_state.value}")
    return True, f"{army.name}：{old.value} -> {new_state.value}"


def force_rout(cp: Campaign, army: Army, reason: str = "士气崩溃") -> None:
    """
    规则驱动的溃散 —— 唯一合法的"变成溃散"入口。

    为什么要有两个入口（set_state 和 force_rout）：
    set_state 是给玩家用的，白名单里刻意不含 -> ROUT，
    否则"主动溃散"会变成一个逃惩罚的按钮（溃兵不吃粮、不参战）。
    force_rout 是给规则用的：士气归零、主将阵亡、大败，这些轮不到玩家决定。
    """
    if army is None or army.state is ArmyState.ROUT:
        return
    army.state = ArmyState.ROUT
    cp.log_line(f"{army.name} {reason}，全军溃散")


# ============================================================
# 粮食：产出与消耗
# ============================================================
def farm_output(city: City, route: float, farming: bool = False) -> int:
    """
    一座城一回合的粮食产出（千石）。
    route 是粮道通畅度：路断了，地里长出来的粮也运不出去，等于白种。
    """
    base = city.population * city.farmland * FARM_COEF
    if farming:
        base *= FARM_BONUS
    return int(base * route)


def army_need(army: Army) -> float:
    """一支军队一回合要吃多少粮（千石）。"""
    if army.troops <= 0:
        return 0.0
    return army.troops / 10000.0 * STATE_FOOD[army.state] * TURN_DAYS


# ============================================================
# 回合结算
# ============================================================
def resolve_turn(cp: Campaign) -> List[str]:
    """
    「过一回合」：先把回合数 +1，再结算。
    保留这个包装是因为第 3 步的自检、第 4 步的空跑都按"调一次算过一回合"写的。
    """
    cp.turn += 1
    return settle(cp)


def settle(cp: Campaign) -> List[str]:
    """
    结算「当前这一回合」的粮草、士气、疲劳、溃散，**不动回合数**。

    为什么第 5 步要把它从 resolve_turn 里拆出来：
    剧情节点必须发生在"回合开始"——玩家的决策要赶在本回合结算之前生效。
    如果 settle 偷偷 cp.turn += 1，剧情就会永远晚一回合触发，
    而且这种偏移不会报错，只会让"第 7 回合烧乌巢"变成"第 8 回合才见效"，
    极难看出来。所以把"推进"和"结算"拆成两个明确的动作。
    """
    msgs: List[str] = []

    for fid in cp.factions:
        fac = cp.factions[fid]
        sup = cp.supply_of(fid)
        armies = cp.armies_of(fid)
        if not armies:
            continue

        # ---------- ① 屯田产出 ----------
        farming_cities = {a.location for a in armies if a.state is ArmyState.FARM}
        production = 0
        for c in cp.cities_of(fid):
            is_farm = c.id in farming_cities
            out = farm_output(c, sup.route, farming=is_farm)
            production += out
            if is_farm and out:
                msgs.append(f"{fac.name}：{c.name} 屯田，产粮 {out} 千石")
        sup.stock = min(sup.capacity, sup.stock + production)

        # ---------- ② 全军需求 ----------
        needs = {a.id: army_need(a) for a in armies}
        demand = sum(needs.values())
        if demand <= 0:
            continue

        # ---------- ③ 粮道运力 ----------
        # 这是 Supply.route 唯一的用途：它限制的是"运到前线的粮"，不是产粮能力。
        transport = demand * sup.route

        # ---------- ④ 实送 = min(库存, 运力) ----------
        delivered = min(float(sup.stock), transport)
        sup.stock = int(sup.stock - delivered)

        # ---------- ④.5 城内粮仓：就地取粮 ----------
        # 粮道不继时，驻军还能从脚下的城里搬粮。这是第 7 步补上的闭环：
        # 在此之前 City.store 只是一行装饰，攻下城也拿不到粮，
        # "打乌巢"和"烧乌巢"对袁绍的伤害因此完全不等价。
        #
        # 三条限制，少任何一条都会破坏平衡：
        #   ① 只有驻扎在这座城里的军队能取（粮在城里，不在前线，隔条路就运不出来）
        #   ② 只有自己阵营的城能取（敌城得先打下来；同盟共粮，故按阵营判而非按势力判）
        #   ③ 一旬最多搬走存粮的四分之一（仓廪和人手都有限，不是点一下就能全拿）
        # 第 ① 条最要紧：否则烧了乌巢，袁绍还能从邺城调粮，那一炬就白烧了。
        # 第 ② 条原先写的是"自己势力的城"，潼关时出了岔子：韩遂的营在渭南、
        # 渭南却记在马超名下，于是三万人马守着满仓的粮，一旬一旬地饿死，
        # 而玩家什么都没做就赢了。联军同营，粮本来就是混着吃的。
        share = delivered / demand if demand > 0 else 1.0
        local_total = 0.0
        by_city: Dict[str, int] = {}
        if share < 1.0:
            for a in armies:
                c = cp.cities.get(a.location)
                if c is None or not cp.same_bloc(c.faction_id, fid) or c.store <= 0:
                    continue
                miss = needs[a.id] * (1.0 - share)
                take = int(min(miss, c.store * LOCAL_GRAIN_RATE))
                if take < 1:
                    continue
                c.store -= take
                by_city[c.id] = by_city.get(c.id, 0) + take
                local_total += take
            for cid, amount in by_city.items():
                if amount >= 10:
                    msgs.append(f"{fac.name}：粮道不继，就食于{cp.cities[cid].name}城内，"
                                f"取粮 {amount} 千石")

        # ---------- ⑤ 分粮 + 缺口 ----------
        share = min(1.0, (delivered + local_total) / demand)
        gap_rate = 1.0 - share

        for a in armies:
            got = needs[a.id] * share
            a.food = int(a.food + got - needs[a.id])

            if a.food >= 0:
                # 随军粮还够：缺口由老本补上，士气不受影响，只是储备在变薄。
                # 这一步是必要的 —— 否则"粮道 85%"会从第一天起就扣士气，
                # Army.food 这个字段等于白设。
                continue

            # 随军粮见底，缺口开始直接啃士气
            a.food = 0
            a.morale = max(0, a.morale - int(gap_rate * 60))
            deserter = int(a.troops * 0.06)
            a.troops -= deserter
            if deserter > 100:
                msgs.append(f"{fac.name}：{a.name} 断粮，逃散 {deserter:,} 人")

        # 提示降噪：运力不足是常态（袁绍路远），每 3 回合提一次就够，
        # 否则战报会被同一句话刷满
        if gap_rate > 0.15 and cp.turn % 3 == 1:
            msgs.append(f"{fac.name}：粮道运力不足，全军只吃到 {share:.0%}")

        # ---------- ⑥ 疲劳与士气自然变化 ----------
        for a in armies:
            if a.state is ArmyState.MARCH:
                a.fatigue = min(100, a.fatigue + 8)
            else:
                a.fatigue = max(0, a.fatigue - 6)

            if a.state in (ArmyState.IDLE, ArmyState.DEFEND) and gap_rate <= 0.01:
                a.morale = min(100, a.morale + 2)      # 吃饱歇着，恢复士气
            elif a.state is ArmyState.FARM and gap_rate <= 0.01:
                a.morale = min(100, a.morale + 1)

            if a.fatigue > 80:
                a.morale = max(0, a.morale - 3)        # 过度疲劳也会掉士气

            # ---------- ⑦ 溃散 ----------
            if a.morale <= 0 and a.state is not ArmyState.ROUT:
                force_rout(cp, a, "士气归零")
                msgs.append(f"{fac.name}：{a.name} 士气归零，溃散！")

    # 已经溃散的军队每回合继续逃散（放在势力循环外面！
    # 否则有几方势力就被扣几遍 —— 这是刚才实测抓到的重复扣兵力 bug）
    for a in cp.armies.values():
        if a.state is ArmyState.ROUT and a.troops > 0:
            a.troops = int(a.troops * 0.92)
            if a.troops <= 0:
                a.troops = 0
                name = cp.factions[a.faction_id].name if a.faction_id in cp.factions else a.faction_id
                cp.log_line(f"{a.name} 散尽")
                msgs.append(f"{name}：{a.name} 已散尽")

    # ---------- ⑧ 胜负判定 ----------
    winner, reason = check_victory(cp)
    if winner:
        cp.story.append(f"胜负已定：{reason}")

    return msgs


# ============================================================
# 胜负判定
# ============================================================
def _blocs(cp: Campaign) -> Dict[str, List[str]]:
    """把势力按同盟归并成阵营。官渡每方自成一营，赤壁是孙刘一营、曹操一营。"""
    out: Dict[str, List[str]] = {}
    for fid in cp.factions:
        out.setdefault(cp.bloc_of(fid), []).append(fid)
    return out


def standing_blocs(cp: Campaign):
    """
    还在战场上的阵营。返回 ([(阵营 id, 成员, 可战成员), ...], {势力 id: 溃散的那支主力名})。

    「可战」要同时满足三件：有兵、有城、且兵力最多的那支没有溃散。
    第三件不能省：一支军队士气归零之后只是"还没散完"，它已经不在战场上了。

    为什么抽成函数：判胜负要用这份口径，评分也要用（见 score.evaluate 的胜局一项）。
    两处各写一遍，早晚会在某一处加一条规则而另一处没加 —— 于是出现
    "结算说你赢了、评分说你没赢"这种最难解释的 bug。
    """
    blocs: List[Tuple[str, List[str]]] = []
    fallen_main: Dict[str, str] = {}
    for bid, members in _blocs(cp).items():
        standing = []
        for fid in members:
            armies = cp.armies_of(fid)
            cities = cp.cities_of(fid)
            if not armies or not cities:
                continue
            main = max(armies, key=lambda a: a.troops)   # 兵力最多的那支就是主力
            if main.state is ArmyState.ROUT:
                fallen_main[fid] = main.name
                continue
            standing.append(fid)
        if standing:
            blocs.append((bid, members, standing))
    return blocs, fallen_main


def check_victory(cp: Campaign) -> Tuple[Optional[str], str]:
    """
    返回 (胜利方的势力 id 或 None, 原因)。

    三条判定，按优先级：
      1. 某一阵营再无一员可战 -> 其他阵营胜
      1.5 国都失守（剧本写 rules.亡国 时才判）
      2. 回合数用尽 -> 比阵营综合实力值
      3. 否则 None（继续打）

    「阵营」是第 9 步（赤壁）补的。官渡两方各成一营，行为与从前完全一致；
    赤壁若还按"某一方主力溃散就判另一方胜"，曹操一崩时程序会看到
    "敌方不止孙、还有刘"，判成「局面未定」—— 火烧完了，没人赢。
    """
    # ---- 规则 0.2：国都失守 ----
    # 灭蜀这一战，成都不在剑阁后面，成都是这个国家的全部。
    # 蜀汉的九万兵有一半跟着姜维堵在剑阁，可国都一开城，那五万人就成了一支
    # 没有国家的军队 —— 史书就是这么写的：刘禅降，姜维降。
    # 所以剧本可以写「亡国」：那座城易主，这个势力就算完了，不看它还剩多少兵。
    # 不写这条规则，程序会看到姜维五万还在、剑阁还在，判成「局面未定」，
    # 于是玩家赢了一场灭国之战，结算却说他没赢。
    caps = cp.rules.get("亡国") or {}
    for cid, fid in caps.items():
        c = cp.cities.get(cid)
        if c is None or fid not in cp.factions:
            continue
        if cp.same_bloc(c.faction_id, fid):
            continue
        player = str(cp.rules.get("玩家势力", ""))
        if player and not cp.same_bloc(player, fid):
            w = player
        else:
            others = [f for f in cp.factions if not cp.same_bloc(f, fid)]
            w = max(others, key=lambda f: cp.effective_troops(f)) if others else None
        if w:
            return w, f"{c.name} 失守，{cp.factions[fid].name}亡"

    # ---- 规则 0：一个阵营里再无一员可战 = 大局已定 ----
    # 为什么放在最前面：史实上主力一散，主帅就退回老巢了，不会靠后方城池翻盘。
    # 少了这条，会出现"十万主力全溃、靠一万残兵和两座后方城池判赢"的荒唐结果。
    #
    # 「可战」要同时满足三件：有兵、有城、且兵力最多的那支没有溃散。
    # 第三件不能省：一支军队士气归零之后只是"还没散完"，它已经不在战场上了。
    blocks, fallen_main = standing_blocs(cp)

    if len(blocks) == 1:
        bid, members, standing = blocks[0]
        # 代表选玩家所在势力：界面显示"孙刘联军 胜"，但内部记的是玩家这一家，
        # 免得"联军赢了、评分却算你输"。
        player = str(cp.rules.get("玩家势力", ""))
        if player in members:
            w = player
        else:
            w = max(standing, key=lambda f: cp.effective_troops(f))
        losers = [fid for fid in cp.factions if cp.bloc_of(fid) != bid]
        who = cp.bloc_name(losers[0]) if losers else "敌军"
        why = next((fallen_main[f] for f in losers if f in fallen_main), "")
        if why:
            return w, f"{why} 溃散，{who}大势已去"
        return w, f"{cp.bloc_name(w)} 击溃 {who} 全部主力，{who} 军中无可用之兵"
    if not blocks:
        return None, "两败俱伤"

    # ---- 规则 0.5：玩家那一营已经出局 ----
    # 三方混战（襄樊）里，玩家那一营垮了，另外两营还站着 —— 规则 0 判不出胜负，
    # 于是会一路打到回合上限，玩家只能看着空转。可战局对他已经结束了。
    #
    # 两方战役走不到这里：玩家一垮就只剩一营，规则 0 已经返回。
    # 所以这条只在"三方及以上、且出局的是玩家"时才生效，前几场一分不变。
    player_fid = str(cp.rules.get("玩家势力", "") or "")
    if player_fid:
        pbid = cp.bloc_of(player_fid)
        if blocks and not any(b[0] == pbid for b in blocks):
            best = max(blocks, key=lambda b: cp.bloc_power(b[1][0]))
            w = max(best[1], key=lambda f: cp.effective_troops(f))
            return w, f"{cp.bloc_name(player_fid)}已无可用之兵，{cp.bloc_name(w)}坐收其利"

    if cp.turn >= cp.max_turn:
        ranked = sorted(blocks, key=lambda b: cp.bloc_power(b[1][0]), reverse=True)
        (bid_b, mem_b, _), (bid_w, mem_w, _) = ranked[0], ranked[-1]
        pb, pw = cp.bloc_power(mem_b[0]), cp.bloc_power(mem_w[0])
        if abs(pb - pw) < 0.5:
            return None, f"{cp.turn} 回合力尽，双方实力相当，未分胜负"
        player = str(cp.rules.get("玩家势力", ""))
        w = player if player in mem_b else max(
            [m for m in mem_b if m in cp.factions], key=lambda f: cp.effective_troops(f))
        return w, (f"{cp.turn} 回合期满，{cp.bloc_name(mem_b[0])} "
                   f"实力值 {pb:.1f} 高于 {cp.bloc_name(mem_w[0])} 的 {pw:.1f}")

    return None, "战事继续"


# ============================================================
# 自检：空转 12 回合，看粮草与士气怎么塌
# 用法：python -m core.turn
# ============================================================
def _compare_states() -> None:
    """
    三状态对比：同一支 2 万人的曹操军，分别用防守 / 屯田 / 发兵跑满 12 回合。
    变量只有状态，其余全部固定，这样差异只能来自状态本身。
    """
    from core.entities import _demo

    print("\n=== 三状态对比（曹操 2 万人，无战事，跑满 12 回合）===")
    print(f"{'状态':<5}{'兵力':>9}{'士气':>6}{'疲劳':>6}{'仓储':>7}{'粮耗倍率':>9}")
    print("-" * 42)
    for st in (ArmyState.DEFEND, ArmyState.FARM, ArmyState.MARCH):
        cp = _demo()
        # 移除袁绍全军，隔离变量：只看曹操自己状态带来的差别
        for aid in [k for k, v in cp.armies.items() if v.faction_id == "yuan"]:
            del cp.armies[aid]
        cp.factions["yuan"].army_ids = []
        cp.armies["cao_main"].state = st

        for _ in range(12):
            resolve_turn(cp)

        a = cp.armies["cao_main"]
        sup = cp.supply_of("wei")
        print(f"{st.value:<5}{a.troops:>9,}{a.morale:>6}{a.fatigue:>6}"
              f"{sup.stock:>7}{STATE_FOOD[st]:>9.2f}")

    print("说明：防守士气回升最快；屯田省粮且产出高，但战力只有 0.55 倍；")
    print("      发兵耗粮 +20%、疲劳累积，战力 0.95 倍 —— 三者是明确的取舍。")


if __name__ == "__main__":
    from core.entities import _demo

    cp = _demo()
    print(f"=== 模拟 {cp.name}：曹操死守，袁绍远道运粮 ===")
    print(f"一回合 = {TURN_DAYS} 天，上限 {cp.max_turn} 回合 = {cp.max_turn * TURN_DAYS} 天\n")

    header = (f"{'回合':>4} {'袁库存':>7} {'袁运力':>7} {'袁需求':>7} "
              f"{'袁士气':>7} {'曹士气':>7}")
    print(header)
    print("-" * 44)

    for _ in range(cp.max_turn):
        ysup = cp.supply_of("yuan")
        yarmies = [a for a in cp.armies_of("yuan") if a.state is not ArmyState.ROUT]
        yneed = sum(army_need(a) for a in yarmies)
        ytrans = int(yneed * ysup.route)
        ymorale = sum(a.morale for a in yarmies) / max(len(yarmies), 1) if yarmies else 0
        wei = cp.armies_of("wei")
        cmorale = sum(a.morale for a in wei) / max(len(wei), 1)
        # 显示 cp.turn + 1：这是"即将结算的回合"。
        # resolve_turn 内部会先 turn += 1，所以打印用旧值、日志用新值会差一位。
        print(f"{cp.turn + 1:>4} {ysup.stock:>7} {ytrans:>7} {int(yneed):>7} "
              f"{ymorale:>7.0f} {cmorale:>7.0f}")

        for m in resolve_turn(cp):
            if any(k in m for k in ("溃散", "逃散", "散尽", "运力不足")):
                print(f"       ! {m}")

        winner, reason = check_victory(cp)
        if winner is not None:
            print(f"\n判定：{reason}")
            break
    else:
        print(f"\n判定：{check_victory(cp)[1]}")

    print("\n--- 最终态势 ---")
    for fid in cp.factions:
        f = cp.factions[fid]
        armies = cp.armies_of(fid)
        avg = sum(a.morale for a in armies) / max(len(armies), 1)
        print(f"{f.name}：有效兵力 {cp.effective_troops(fid):>7,} / "
              f"名义兵力 {cp.total_troops(fid):>7,} | 士气均值 {avg:>3.0f} | "
              f"城池 {len(cp.cities_of(fid))}")

    print("\n--- 战报（最后 6 条）---")
    for line in cp.log[-6:]:
        print(" ", line)

    _compare_states()
