"""
战斗结算：两军对撞之后，谁死多少、谁退谁溃、城归谁。

────────────────────────────────────────────
为什么先算"战力比"再算战损，而不是直接随机胜败
────────────────────────────────────────────
新手写战斗最常犯的错是：
    if random.random() < 0.6: 我赢 else: 我输

这种写法的问题是**玩家所有的经营都没有意义**——练级、屯田、选将、挑地形，
最后都归到一个 0.6 的骰子上。

正确的结构分两层：
    ① 战力（确定性）：兵力 × 状态 × 统率 × 士气 × 疲劳 × 兵种特性 × 城防 × 天气
       —— 这一层玩家可以算、可以优化，是他的"策略空间"
    ② 损耗（随机）：在战力比的基础上乘以 0.75~1.25 的波动
       —— 这一层负责制造意外，但不改变量级

所以 random 只出现在第 ② 层的一个系数上。这也是为什么"随机"要可复现
（见 events.py 的种子设计）：波动可以有，但不能让存档读档刷结果。
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple

from core import fxbus
from core.entities import Army, ArmyState, Campaign, City
from core.turn import STATE_POWER, force_rout, set_state

# 一回合（10 天）的最大行军距离，用城池坐标的直线距离近似。
# 第 6 步做地图时再换成真实路网；现在这个数只要保证
# "官渡到乌巢（5.8）打得到、官渡到邺城（11.4）打不到"就够了。
MARCH_RANGE = 8.0

# 强度比超过这个阈值，弱势一方直接溃散，不再逐回合磨。
# 理由是冷兵器时代一边倒的仗是"崩"而不是"消耗"：
# 阵形一散，人就跑光了，不存在"还剩 70% 兵力继续顶"。
ROUT_RATIO = 0.70

# 战场偶然性：胜败不按 0.5 硬切，而是在强度比上叠一个 ±10% 的抖动。
# 为什么需要这个：不加抖动时"攻方占比 49.9% 必输、50.1% 必胜"，
# 胜率图是一条 0/100 的悬崖，玩家会觉得"兵力差一个人就输"，
# 而且以少胜多在数学上永远不可能发生 —— 那 random 就只是装饰。
NOISE = 0.10

# 守军剩这么点（不足攻方 30%）就会弃城而走，不会守到最后一人。
# 没有这条会出现"攻方 60 战 60 胜、却一次都没打进城里"的怪现象。
ABANDON_RATIO = 0.30

# 势力特性里真正影响战斗的三个。
# 挟天子、屯田这类是政治/经济特性，不该出现在战损公式里。
COMBAT_TRAITS = ("兵精", "兵多", "令不一")

# 天气 -> (攻方系数, 守方系数)
# 雾：攻方奇袭加成（乌巢之夜就是靠这个）
# 雨：弓弩失效、道路泥泞，攻方更吃亏
WEATHER: Dict[str, Tuple[float, float]] = {
    "晴": (1.00, 1.00),
    "雨": (0.92, 1.00),
    "雾": (1.12, 0.94),
    "大风": (1.05, 0.98),
    # 风向（赤壁）：只决定"火能不能烧过去"，不直接改普通攻守。
    # 这里给中性值是有意的 —— 东南风对攻城略地没有加成，
    # 它的全部价值都在那个需要"东南风"才能点的决断上。
    "北风": (1.00, 1.00),
    "东南风": (1.00, 1.00),
}


# ============================================================
# 位置
# ============================================================
def distance(cp: Campaign, a: Army, city_id: str) -> Optional[float]:
    """部队到目标城的直线距离；部队在野地（location 为空）时返回 None。"""
    if not a.location or a.location not in cp.cities:
        return None
    city = cp.cities.get(city_id)
    if city is None:
        return None
    here = cp.cities[a.location]
    return math.hypot(here.x - city.x, here.y - city.y)


def can_reach(cp: Campaign, army: Optional[Army], city_id: str) -> Tuple[bool, str]:
    """能不能在本回合内开到这座城。"""
    if army is None:
        return False, "部队不存在"
    if city_id not in cp.cities:
        return False, "目标城池不存在"
    d = distance(cp, army, city_id)
    if d is None:
        return False, f"{army.name} 在野地，位置不明，无法行军"
    if d > MARCH_RANGE:
        return False, f"{army.name} 距{cp.cities[city_id].name} {d:.1f} 里，超出本回合行军能力"
    return True, f"相距 {d:.1f}"


def reachable_cities(cp: Campaign, army: Army, enemy_only: bool = True) -> List[str]:
    """这支部队本回合能打到的城。界面画箭头就用这个。"""
    out = []
    for cid, c in cp.cities.items():
        if enemy_only and c.faction_id == army.faction_id:
            continue
        if can_reach(cp, army, cid)[0]:
            out.append(cid)
    return out


# ============================================================
# 战力
# ============================================================
def army_power(cp: Campaign, a: Army, city: Optional[City] = None,
               intel: bool = False) -> float:
    """
    一支军队的战力（不是兵力）。

    五个乘数各有明确来源，任何一个都能在界面上单独展示给玩家看：
        兵力        —— 基础
        状态        —— 发兵 0.95 / 防守 1.25 / 屯田 0.55
        统率        —— 90 名将 vs 45 庸才，差 24%
        士气        —— 0 士气只剩 60% 战力，100 士气 131%
        疲劳        —— 累到 100 只剩一半
    再加上势力特性、城防、斥候情报。
    """
    if a.troops <= 0 or a.state is ArmyState.ROUT:
        return 0.0

    p = float(a.troops) * STATE_POWER[a.state]
    p *= 0.70 + a.command / 250.0            # 统率 90 -> 1.06，统率 50 -> 0.90
    p *= 1.0 - a.fatigue / 200.0             # 疲劳 100 -> ×0.5
    p *= 0.60 + a.morale / 140.0             # 士气 100 -> 1.31，士气 0 -> 0.60

    fac = cp.factions.get(a.faction_id)
    if fac:
        for k in COMBAT_TRAITS:
            p *= float(fac.traits.get(k, 1.0))

    # 守城加成：只有"驻扎在城里"才算，野战没有城墙可用
    if city is not None and a.location == city.id:
        p *= 1.0 + city.wall / 400.0         # 城防 80 -> 1.20

    if intel:
        p *= 1.08                            # 斥候探明虚实

    return p


def power_breakdown(cp: Campaign, a: Army, city: Optional[City] = None,
                    intel: bool = False) -> Dict[str, float]:
    """战力拆解，界面要解释"为什么我打不过他"就用这个。"""
    if a.troops <= 0 or a.state is ArmyState.ROUT:
        return {"兵力": float(a.troops), "合计": 0.0}
    base = float(a.troops)
    state = STATE_POWER[a.state]
    cmd = 0.70 + a.command / 250.0
    fat = 1.0 - a.fatigue / 200.0
    mor = 0.60 + a.morale / 140.0
    return {
        "兵力": base,
        "状态系数": state,
        "统率系数": round(cmd, 3),
        "士气系数": round(mor, 3),
        "疲劳系数": round(fat, 3),
        "合计": round(army_power(cp, a, city, intel), 1),
    }


# ============================================================
# 战斗
# ============================================================
def water_coef(cp: Campaign, faction_id: str, city: Optional[City]) -> float:
    """
    水战系数：城临大江时，势力"习不习水战"的修正。

    单独成函数，是为了让"为什么我在水上打不过"这件事可解释、可测试 ——
    藏在 resolve_battle 里的话，界面说不出来，自检也测不到。
    陆城一律返回 1.0：赤壁也不是处处在水里，江陵、许都仍是陆战。
    """
    if city is None or not city.water:
        return 1.0
    return terrain_coef(cp, faction_id, city)


# 地形 -> 势力特性键。城是什么地形，就比什么本事。
TERRAIN_TRAITS = {
    "水": "水战",     # 江面：习水战者胜
    "原": "骑战",     # 平原：关西铁骑冲阵，中原步骑难当
    "关": "据险",     # 关隘：守关者据高临下，攻关者仰攻
}


def terrain_of(city: Optional[City]) -> str:
    """这座城算什么地形。terrain 优先，其次才是旧的 water 布尔。"""
    if city is None:
        return ""
    if city.terrain:
        return city.terrain
    return "水" if city.water else ""


def terrain_coef(cp: Campaign, faction_id: str, city: Optional[City]) -> float:
    """
    地形系数：按城池地形取势力的对应特性。

    为什么把它从 water_coef 泛化出来，而不是再写一个 horse_coef：
    三个地形、一套算法、一个乘数位 —— 分开写迟早会出现"两个系数同时生效、
    谁先谁后说不清"的问题。水战只是"原"与"关"之外的第三种地形而已，
    赤壁的数值完全不动（水城的 terrain 空着、water=True，走的还是"水战"）。
    """
    key = TERRAIN_TRAITS.get(terrain_of(city))
    if not key:
        return 1.0
    f = cp.factions.get(faction_id)
    if f is None:
        return 1.0
    return float(f.traits.get(key, 1.0))


def resolve_battle(cp: Campaign, atk_id: str, def_id: str,
                   rng: Optional[random.Random] = None,
                   intel: bool = False) -> dict:
    """
    两支军队打一场，直接改 cp 里的数据，返回战果描述。

    注意它**只管一场遭遇战**，不管"谁先动""能不能打到"——
    那些是 attack_city 的职责。分开的好处：将来做"伏击""夹击"时，
    可以直接调 resolve_battle，不用重写位置和命令校验。
    """
    rng = rng or random.Random()

    atk = cp.armies.get(atk_id)
    dfn = cp.armies.get(def_id)
    if atk is None or dfn is None:
        raise KeyError("战斗双方必须都存在于 cp.armies")
    if atk.state is ArmyState.ROUT or dfn.state is ArmyState.ROUT:
        raise ValueError("溃散的军队不能参战")

    city = cp.cities.get(dfn.location) if dfn.location else None
    pa = army_power(cp, atk, intel=intel)
    pd = army_power(cp, dfn, city=city)

    # 地形：城是什么地形，双方再按"熟不熟这种仗"各乘一次。
    # 赤壁是水城比水战；潼关是平原比骑战、关城比据险。
    # 官渡全是无地形标记的陆城，这里一律返回 1.0，一分不动。
    pa *= terrain_coef(cp, atk.faction_id, city)
    pd *= terrain_coef(cp, dfn.faction_id, city)

    am, dm = WEATHER.get(cp.weather, (1.0, 1.0))
    pa *= am
    pd *= dm

    total = pa + pd
    ratio = pa / total if total > 0 else 0.5        # 攻方强度占比 0~1

    # 胜负看"强度比 + 抖动"，战损看"纯强度比"。
    # 分开的意义：实力决定你该死多少人，偶然只决定这一仗谁占上风。
    roll = ratio + rng.uniform(-NOISE, NOISE)
    atk_won = roll >= 0.5

    # ---- 战损：比值越低（越打不过）死得越多，再乘 ±25% 的随机波动 ----
    a_rate = min(0.40, 0.02 + 0.35 * (1.0 - ratio) ** 1.6 * rng.uniform(0.75, 1.25))
    d_rate = min(0.65, 0.04 + 0.55 * ratio ** 1.3 * rng.uniform(0.75, 1.25))
    a_loss = int(atk.troops * a_rate)
    d_loss = int(dfn.troops * d_rate)

    atk.troops = max(0, atk.troops - a_loss)
    dfn.troops = max(0, dfn.troops - d_loss)
    atk.fatigue = min(100, atk.fatigue + 15)
    dfn.fatigue = min(100, dfn.fatigue + 10)

    if atk_won:
        atk.morale = min(100, atk.morale + 5)
        dfn.morale = max(0, dfn.morale - 14)
    else:
        atk.morale = max(0, atk.morale - 12)
        dfn.morale = min(100, dfn.morale + 4)

    msgs: List[str] = [
        f"{atk.name} 攻 {dfn.name}：强度 {ratio:.0%} 对 {1 - ratio:.0%}",
        f"{atk.name} 折损 {a_loss:,} 人（余 {atk.troops:,}）",
        f"{dfn.name} 折损 {d_loss:,} 人（余 {dfn.troops:,}）",
    ]

    # ---- 溃散：一边倒 / 全歼 / 士气归零 ----
    loser = dfn if atk_won else atk
    if (atk_won and roll >= ROUT_RATIO) or (not atk_won and roll <= 1 - ROUT_RATIO):
        force_rout(cp, loser, "大败")
        msgs.append(f"{loser.name} 阵形崩溃，全军溃散")
    elif loser.morale <= 0 or loser.troops <= 0:
        force_rout(cp, loser, "全军覆没" if loser.troops <= 0 else "士气归零")
        msgs.append(f"{loser.name} 溃散")

    # ---- 城破：攻方赢，且城里再没有能打的守军 ----
    taken = None
    if atk_won and city is not None:
        guards = [x for x in cp.army_at(city.id)
                  if x.faction_id != atk.faction_id
                  and x.state is not ArmyState.ROUT and x.troops > 0]
        left = sum(x.troops for x in guards)
        old = None
        if not guards:
            old = cp.set_city_owner(city.id, atk.faction_id)
            if old:
                taken = city.id
                msgs.append(f"{city.name} 城破，{cp.factions[atk.faction_id].name} 据之")
                got, lost = cp.plunder_city(city.id, atk.faction_id)
                if got or lost:
                    msgs.append(f"{city.name} 城中粮仓：缴获 {got} 千石入后勤，"
                                f"{lost} 千石焚于战火")
                line = sever_hub(cp, old, city.id)
                if line:
                    msgs.append(line)
        elif left < atk.troops * ABANDON_RATIO:
            # 守军已无心死守，弃城而走（撤退有损失，且算溃退：不能再被指挥）
            for g in guards:
                g.troops = max(0, int(g.troops * 0.90))
                force_rout(cp, g, "弃城而走")
            old = cp.set_city_owner(city.id, atk.faction_id)
            if old:
                taken = city.id
                msgs.append(f"{city.name} 守军无力支撑，弃城而走 —— 城归"
                            f"{cp.factions[atk.faction_id].name}")
                got, lost = cp.plunder_city(city.id, atk.faction_id)
                if got or lost:
                    msgs.append(f"{city.name} 城中粮仓：缴获 {got} 千石入后勤，"
                                f"{lost} 千石焚于战火")
                line = sever_hub(cp, old, city.id)
                if line:
                    msgs.append(line)
        else:
            # 赢了野战但没破城：守军还有本钱，退入城中继续守。
            # 这不是 bug，是"围城"的前半段，所以必须给玩家一句明确提示，
            # 否则他会以为"我明明赢了怎么城不是我的"。
            msgs.append(f"{city.name} 守军退入城中，未能破城 —— 守军尚余 {left:,} 人，"
                        f"需再攻、或断其粮道")

    for m in msgs:
        cp.log_line(m)

    # 战事广播：界面据此放音效、演动画。
    # 在 resolve_battle 里发（而不是 attack_city），是因为"一场遭遇战"才是
    # 最小的可演出单位 —— 将来做伏击、夹击也会走这里，动画自动就有了。
    fxbus.emit("battle", army=atk.id, army_name=atk.name,
               city=(city.id if city else ""),
               city_name=(city.name if city else ""),
               from_city=atk.location,
               faction=atk.faction_id, defender=dfn.name,
               won=bool(atk_won), taken=bool(taken))

    return {
        "ratio": round(ratio, 3),
        "atk_loss": a_loss,
        "def_loss": d_loss,
        "attacker_won": atk_won,
        "winner": atk.faction_id if atk_won else dfn.faction_id,
        "city_taken": taken,
        "msgs": msgs,
    }


def sever_hub(cp: Campaign, loser_id: str, city_id: str) -> str:
    """
    攻方拿下对方的"粮仓枢纽"（Supply.hub）时，对方的粮道立刻塌一半。

    为什么这条规则必须存在（第 7 步补的）：
      乌巢是袁绍的中转粮仓，可他真正的库存在邺城。如果只是"城归了曹操"，
      袁绍的 supply.stock 和 route 都不动 —— 他照样从邺城运粮上前线，
      打下乌巢等于白打。玩家会发现"我明明断了他的粮，他怎么还有饭吃"。

      现实中的因果是：中转仓丢了，粮车要绕远路、要重新设站，
      运力不是归零而是腰斩。所以这里用 ×0.5，而不是清零。

    注意只在"以兵取城"时触发，剧本里的『焚粮』有自己的数值（-0.40），
    两边都扣就成了重复惩罚 —— 史实路线会比设计的更一边倒。
    """
    sup = cp.supply_of(loser_id)
    if not sup.hub or sup.hub != city_id:
        return ""
    before = sup.route
    sup.route = round(max(0.0, sup.route * 0.5), 4)
    if before == sup.route:
        return ""
    name = cp.factions[loser_id].name if loser_id in cp.factions else loser_id
    cname = cp.cities[city_id].name if city_id in cp.cities else city_id
    return f"{name} 失{cname}粮仓，粮道 {before:.0%} -> {sup.route:.0%}"


def attack_city(cp: Campaign, atk_id: str, city_id: str,
                rng: Optional[random.Random] = None, intel: bool = False) -> Tuple[bool, dict]:
    """
    玩家下令攻打某座城。校验 -> 找守军 -> 打 -> 赢了入城。

    这里是玩家自由度的落点：任何一支处于"发兵"的部队，
    只要够得着，可以打任何敌城——不限于剧本里写的那几条路。
    剧情的六个节点是"史实走法"，这里是"你自己走"。
    """
    atk = cp.armies.get(atk_id)
    city = cp.cities.get(city_id)
    if atk is None:
        return False, {"error": "没有这支部队"}
    if city is None:
        return False, {"error": "没有这座城"}
    if atk.state is not ArmyState.MARCH:
        return False, {"error": f"{atk.name} 现在处于「{atk.state.value}」，发兵状态才能出战"}
    if atk.troops <= 0:
        return False, {"error": f"{atk.name} 已无兵可战"}
    ok, why = can_reach(cp, atk, city_id)
    if not ok:
        return False, {"error": why}
    if city.faction_id == atk.faction_id:
        return False, {"error": f"{city.name} 本就是我方城池"}

    guards = [x for x in cp.army_at(city_id)
              if x.faction_id != atk.faction_id
              and x.state is not ArmyState.ROUT and x.troops > 0]

    # ---- 空城：不战而下 ----
    if not guards:
        old = cp.set_city_owner(city_id, atk.faction_id)
        # 先广播再改位置：事件里要带走"从哪来"，动画才能画出进城那一段
        fxbus.emit("battle", army=atk.id, army_name=atk.name,
                   city=city_id, city_name=city.name, from_city=atk.location,
                   faction=atk.faction_id, defender="",
                   won=True, taken=True)
        atk.location = city_id
        cp.log_line(f"{atk.name} 兵不血刃入{city.name}（原属 {cp.factions[old].name if old else '?'}）")
        msgs = [f"{city.name} 无兵把守，{atk.name} 入城"]
        got, lost = cp.plunder_city(city_id, atk.faction_id)
        if got or lost:
            msgs.append(f"{city.name} 城中粮仓：缴获 {got} 千石入后勤（{lost} 千石散失）")
        if old:
            line = sever_hub(cp, old, city_id)
            if line:
                msgs.append(line)
        return True, {
            "city_taken": city_id,
            "ratio": 1.0, "atk_loss": 0, "def_loss": 0,
            "attacker_won": True, "winner": atk.faction_id,
            "msgs": msgs,
        }

    # ---- 有守军：打最强的那支 ----
    main = max(guards, key=lambda x: x.troops)
    res = resolve_battle(cp, atk_id, main.id, rng=rng, intel=intel)

    if res["city_taken"]:
        atk.location = city_id
        if atk.state is ArmyState.MARCH:
            ok2, m = set_state(cp, atk_id, ArmyState.DEFEND)
            if ok2:
                res["msgs"].append(m)
    return True, res


# ============================================================
# 自检：同一场乌巢夜袭，跑 200 次看结果分布
# 用法：python -m core.battle
# ============================================================
if __name__ == "__main__":
    from core.scenario import load

    print("=== 战力拆解：曹操中军 vs 淳于琼守粮 ===")
    cp0 = load("guandu.json")
    for aid in ("cao_main", "yan_chunyu"):
        a = cp0.armies[aid]
        city = cp0.cities.get(a.location)
        b = power_breakdown(cp0, a, city if a.location else None)
        print(f"  {a.name}（{a.state.value}，士气{a.morale}，统率{a.command}）")
        print("    " + "  ".join(f"{k} {v}" for k, v in b.items()))

    # ---- 统计 200 次的战果分布：证明随机只是波动，不改变量级 ----
    print("\n=== 乌巢夜袭模拟 200 次（曹操中军 3 万 发兵 → 淳于琼 1 万 守城）===")
    wins = 0
    took = 0
    a_losses: List[int] = []
    d_losses: List[int] = []
    for i in range(200):
        cp = load("guandu.json")
        atk = cp.armies["cao_main"]
        atk.state = ArmyState.MARCH
        cp.weather = "雾"                       # 夜袭，雾中行军
        rng = random.Random(i)
        ok, res = attack_city(cp, "cao_main", "wuchao", rng=rng, intel=True)
        if not ok:
            print("  打不了：", res["error"])
            break
        wins += 1 if res["attacker_won"] else 0
        took += 1 if res["city_taken"] else 0
        a_losses.append(res["atk_loss"])
        d_losses.append(res["def_loss"])

    print(f"  攻方胜率 {wins / 200:.0%}   攻下乌巢 {took / 200:.0%}")
    print(f"  攻方折损 {min(a_losses):,} ~ {max(a_losses):,} 人"
          f"（均值 {sum(a_losses) // 200:,}）")
    print(f"  守方折损 {min(d_losses):,} ~ {max(d_losses):,} 人"
          f"（均值 {sum(d_losses) // 200:,}）")

    # ---- 坡度实验：守军固定 1 万，攻方从 6 千加到 3 万，看胜率怎么过渡 ----
    # 这一组才是关键验收。如果每个兵力档位都是 0% 或 100%，
    # 说明 random 只是装饰，"以少胜多"就永远不可能发生，游戏也不用玩了。
    print("\n=== 坡度实验：攻方兵力变化，胜率怎么走（每档 60 次）===")
    print(f"  {'攻方兵力':>8} {'胜率':>6} {'攻下乌巢':>8} {'攻方均损':>8}")
    for n in (6000, 9000, 12000, 16000, 20000, 30000):
        w = t = 0
        loss = 0
        for i in range(60):
            cp = load("guandu.json")
            cp.armies["cao_main"].troops = n
            cp.armies["cao_main"].state = ArmyState.MARCH
            ok, res = attack_city(cp, "cao_main", "wuchao",
                                  rng=random.Random(1000 + i))
            w += 1 if res.get("attacker_won") else 0
            t += 1 if res.get("city_taken") else 0
            loss += res.get("atk_loss", 0)
        print(f"  {n:>8,} {w / 60:>5.0%} {t / 60:>7.0%} {loss // 60:>8,}")

    print("\n=== 反向验证：不发兵、不近敌，能不能打？===")
    cp = load("guandu.json")
    cp.armies["cao_main"].state = ArmyState.DEFEND
    print("  中军处于防守时攻乌巢：",
          attack_city(cp, "cao_main", "wuchao")[1].get("error"))
    cp.armies["cao_main"].state = ArmyState.MARCH
    print("  中军发兵后攻邺城：",
          attack_city(cp, "cao_main", "ye")[1].get("error"))
    print("  中军发兵后攻乌巢：",
          "可以打" if can_reach(cp, cp.armies["cao_main"], "wuchao")[0] else "打不到")

    print("\n战斗结算可用 [OK]")
