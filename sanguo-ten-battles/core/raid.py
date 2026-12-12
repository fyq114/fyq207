"""
劫粮：不夺城，只烧对方运往前线的粮车。

────────────────────────────────────────────
为什么它必须是一支军队的动作，而不是又一个随机事件
────────────────────────────────────────────
events.py 里那条"粮草劫袭"是天上掉下来的：玩家既没法防，也没法做。
这样一来，粮道就只是一个会自己变小的数字，而不是一个"你派轻骑去截、
他派兵去护"的战场 —— 可争夺的东西才算玩法，随机扣血只算惩罚。

所以劫粮做成指令，双方都能下（AI 也会派轻骑来烧你的粮道）：
    · 有代价：劫完要收兵，这回合它不能再攻城，也不能再守粮
    · 有风险：守备森严就劫不成，反被掩杀
    · 有回报：抢回来的粮，一部分进自己的仓

────────────────────────────────────────────
三条限制，少一条就会变成"每个回合按一下的固定收益"
────────────────────────────────────────────
① 只带一万五千轻骑（RAID_PARTY）
   不去限制，十万大军去劫几百辆粮车，成功率永远顶格，而且毫无道理 ——
   截粮靠的是快，不是人多。人数封顶之后，"大军"在劫粮上并不比"偏师"强，
   强弱改由统率与士气决定，这就把"派谁去"变成一个真的选择。

② 护粮的是三成兵力，不是全军，也不是零（REAR_GUARD_RATIO）
   按全军算，兵多的一方永远劫不动，劫粮就成了弱者专属技能；
   按零算，只要对方粮仓城没驻军就等于不设防。
   三成是个折中：粮道是命，你不可能把人都拉去前线，后方总得留人看车。

③ 被劫过的一方，下一回合戒严（护粮力量翻倍）
   没有这一条，最省事的打法就是"同一支部队每回合都去劫同一家"，
   三四个回合把对方的 route 打到底。加了戒严之后，连劫的效率骤降，
   想靠断粮取胜就必须换目标、或者等对方松懈 —— 这才是拉锯，不是提款。

────────────────────────────────────────────
为什么成功率只掷一次骰子
────────────────────────────────────────────
战斗里"胜败"和"战损"分两层，是因为一仗打半天，胜负可以反复。
劫粮是一次性的偷袭：撞上护粮队就交上手，没撞上就烧完走人。
所以这里只有一次判定，概率由战力比直接算出 —— 玩家看得到、算得清，
不会出现"我兵力是他的三倍还劫了五次没成"这种解释不了的挫败感。
"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

from core import fxbus
from core.battle import MARCH_RANGE, army_power, distance
from core.entities import Army, ArmyState, Campaign
from core.story import add_flag, has_flag
from core.turn import set_state

# 少于三千人不够分兵：劫粮要分出一支能独立行动的轻骑。
RAID_MIN_TROOPS = 3000

# 一次最多带出去的轻骑。见文件头 ①。
RAID_PARTY = 15000

# 累到 85 以上跑不动了，只能看着粮车过去。
RAID_FATIGUE_MAX = 85

# 成功率上下限。上限不给到 1.0：再稳的偷袭也有变数 ——
# 若能到 100%，"劫粮"就会变成每回合的固定收益，玩家不必再算。
RAID_P_MIN, RAID_P_MAX = 0.08, 0.85

# 没有粮仓驻军时，把势力全部有效兵力的这一部分算作后方护送人手。见文件头 ②。
REAR_GUARD_RATIO = 0.33

# 被劫过之后戒严一回合，护粮力量翻倍。见文件头 ③。
ALERT_MULT = 2.0
ALERT_FLAG = "raid_alert@{fid}@{turn}"


# ============================================================
# 判断素材
# ============================================================
def _reachable_enemy_city(cp: Campaign, army: Army, fid: str) -> Optional[str]:
    """这支部队能开到的、属于 fid 的最近一座城。够不着返回 None。"""
    best: Optional[Tuple[float, str]] = None
    for c in cp.cities_of(fid):
        d = distance(cp, army, c.id)
        if d is None or d > MARCH_RANGE:
            continue
        if best is None or d < best[0]:
            best = (d, c.id)
    return best[1] if best else None


def is_garrison(cp: Campaign, army: Army) -> bool:
    """
    守粮部队：驻在自己粮仓枢纽城里、又不是全军主力的那一支。

    为什么要有这个概念：淳于琼那一万人是去看粮的，不是去冲锋的。
    若 AI 把他也派出去攻城，乌巢就空了 —— 玩家会在第 2 回合白捡一个乌巢，
    "许攸夜奔"整条线就废了。
    为什么主力除外：潼关的马超就驻在潼关（他的粮仓），可他就是全军主力，
    不能因为"守着粮"就永远不出关。
    """
    sup = cp.supply_of(army.faction_id)
    if not sup.hub or army.location != sup.hub:
        return False
    tot = sum(a.troops for a in cp.armies_of(army.faction_id))
    return tot > 0 and army.troops / tot < 0.5


def _alerted(cp: Campaign, fid: str) -> bool:
    return has_flag(cp, ALERT_FLAG.format(fid=fid, turn=cp.turn))


def guard_power(cp: Campaign, fid: str) -> float:
    """
    护粮的力量。

    先看粮仓城驻军（正主），没有再按后方转运人手估。
    为什么粮仓城优先：乌巢若有一万人守着，你不可能大摇大摆进去放火 ——
    这正是"打乌巢"必须先打赢淳于琼的原因，劫粮也不该绕过它。
    """
    sup = cp.supply_of(fid)
    hub = sup.hub
    p = 0.0
    if hub:
        guards = [a for a in cp.army_at(hub)
                  if a.faction_id == fid and a.state is not ArmyState.ROUT]
        if guards:
            city = cp.cities.get(hub)
            p = sum(army_power(cp, a, city) for a in guards)
    # 护粮的永远只是全军的一部分：谁也不会把十万人马拉去看粮车。
    # 少了这道封顶，官渡就出不来 —— 曹操中军恰驻在官渡（他的粮仓城），
    # 全军都算成护粮的，袁绍就永远劫不动他，而史书上韩猛确实劫过。
    rear = cp.effective_troops(fid) * REAR_GUARD_RATIO * 1.1
    p = min(p, rear) if p > 0 else rear
    if p <= 0:
        return 0.0
    if _alerted(cp, fid):
        p *= ALERT_MULT
    return p


def party_power(cp: Campaign, army: Army) -> float:
    """
    出去劫粮的那支轻骑的战力。按 RAID_PARTY 封顶 —— 见文件头 ①。

    只把兵力换成封顶值，其余乘数（统率、士气、疲劳、势力特性）照旧：
    名将带五千轻骑，还是比庸才带五千强。
    """
    if army.troops <= RAID_PARTY:
        return army_power(cp, army)
    ratio = RAID_PARTY / float(army.troops)
    # army_power 是兵力的一次函数（其余都是乘数），按比例缩回去即可
    return army_power(cp, army) * ratio


def chance_of(cp: Campaign, army: Army, fid: str) -> float:
    """劫成的概率。只跟两件事有关：我这支轻骑够不够硬，他护粮的够不够多。"""
    g = guard_power(cp, fid)
    if g <= 0:
        return RAID_P_MAX
    r = party_power(cp, army) / g
    # 兵力相当 = 五五开；三倍 = 八成四；只有人家一半 = 两成二
    p = 1.0 / (1.0 + (1.0 / r) ** 1.5) if r > 0 else 0.0
    return max(RAID_P_MIN, min(RAID_P_MAX, p))


def raid_targets(cp: Campaign, army: Army) -> List[dict]:
    """
    这支军队眼下能劫的势力（界面拿它画按钮，AI 拿它算期望）。

    几个"不能劫"，每一条都对应一个玩家会问的问题：
      · 兵太少/太累    -> 「三千人都不到，分不出轻骑」
      · 守粮部队       -> 「它一走，自家粮仓就空了」
      · 同盟           -> 「自己人劫自己人？」
      · 够不着         -> 「隔着八百里，粮车又不是停在那儿等你」
    """
    out: List[dict] = []
    if army.state is ArmyState.ROUT or army.troops < RAID_MIN_TROOPS:
        return out
    if army.fatigue >= RAID_FATIGUE_MAX or is_garrison(cp, army):
        return out

    for fid in cp.factions:
        if fid == army.faction_id or cp.same_bloc(fid, army.faction_id):
            continue
        cid = _reachable_enemy_city(cp, army, fid)
        if cid is None:
            continue
        sup = cp.supply_of(fid)
        if sup.route <= 0.2 and sup.stock <= 50:
            continue          # 他已经没粮可运了，抢不到东西
        out.append({
            "faction": fid,
            "name": cp.factions[fid].name,
            "city": cid,
            "city_name": cp.cities[cid].name,
            "route": round(sup.route, 2),
            "stock": sup.stock,
            "chance": round(chance_of(cp, army, fid), 2),
            "alert": _alerted(cp, fid),
        })
    out.sort(key=lambda t: (-t["chance"], -t["stock"]))
    return out


def why_not(cp: Campaign, army: Army) -> str:
    """劫不了的时候，给一句人话。界面弹提示用，避免"点了没反应"。"""
    if army.state is ArmyState.ROUT:
        return f"{army.name} 已溃散，不能再出战"
    if army.troops < RAID_MIN_TROOPS:
        return f"{army.name} 只有 {army.troops:,} 人，不足 {RAID_MIN_TROOPS:,}，分不出轻骑"
    if army.fatigue >= RAID_FATIGUE_MAX:
        return f"{army.name} 疲劳 {army.fatigue}，已跑不动了"
    if is_garrison(cp, army):
        return f"{army.name} 守着粮仓，不可轻出 —— 它一走，自家粮道就空了"
    return f"{army.name} 周围没有够得着的敌方粮道"


# ============================================================
# 劫
# ============================================================
def raid(cp: Campaign, army_id: str, target_fid: str,
         rng: Optional[random.Random] = None) -> Tuple[bool, dict]:
    """派一支部队去劫某个势力的粮。成功改对方的 route/stock，失败折自己的兵。"""
    rng = rng or random.Random()
    army = cp.armies.get(army_id)
    if army is None:
        return False, {"error": "没有这支部队"}
    if target_fid not in cp.factions:
        return False, {"error": "没有这个势力"}

    legal = {t["faction"] for t in raid_targets(cp, army)}
    if target_fid not in legal:
        return False, {"error": why_not(cp, army)}

    name = cp.factions[target_fid].name
    sup = cp.supply_of(target_fid)
    cid = _reachable_enemy_city(cp, army, target_fid)
    p = chance_of(cp, army, target_fid)
    hit = rng.random() < p

    msgs: List[str] = []
    res: Dict = {"target": target_fid, "chance": round(p, 2), "success": hit,
                 "msgs": msgs, "army": army.name}

    if hit:
        # ---- 劫成了：优先断粮道，粮道已经残了就抢现粮 ----
        if sup.route > 0.35:
            d = round(rng.uniform(0.05, 0.09), 2)
            before = sup.route
            sup.route = round(max(0.0, sup.route - d), 4)
            msgs.append(f"{army.name} 轻骑截住{name}粮车，粮道 {before:.0%} -> {sup.route:.0%}")
            spoils = int(rng.uniform(60, 110))
        else:
            lost = min(sup.stock, int(rng.uniform(150, 260)))
            sup.stock -= lost
            msgs.append(f"{army.name} 袭{name}后营，焚其囤粮 {lost} 千石")
            spoils = int(lost * 0.35)

        # ---- 若劫的正是对方的粮仓枢纽城，连囤粮一起烧 ----
        # 这一条是"不烧乌巢也能拖垮袁绍"的那条路的支点：
        # 只断粮道，他还能从城内粮仓就地取食（turn.settle 的 ④.5 步）；
        # 只有把乌巢仓里的粮也一点点搬空，断粮才真的落到他士兵嘴里。
        # 只烧"转运大仓"，不动城里那点口粮。
        # 五百石以下的城，守军自己吃都不够，分兵去烧它不合算 —— 抢粮车就够了。
        # 这条门槛还挡掉一个荒唐局面：曹操的官渡仓只有三百石，
        # 若也能被袁绍一把火烧掉，曹操连就地取食的余地都没有，
        # 而他本来正是靠这座小仓撑到乌巢那一夜的。
        hub_city = cp.cities.get(sup.hub) if sup.hub else None
        if (hub_city is not None and cid == hub_city.id
                and hub_city.store >= 500):
            burn = min(hub_city.store, int(hub_city.store * rng.uniform(0.12, 0.22)))
            hub_city.store -= burn
            msgs.append(f"{hub_city.name} 囤粮被焚 {burn} 千石")
            res["burn"] = burn

        # 抢回来的粮进自己的仓（受仓储上限限制，装不下就散失）
        own = cp.supply_of(army.faction_id)
        cap = own.capacity if own.capacity > 0 else 10 ** 9
        own.stock = min(cap, own.stock + spoils)
        if spoils >= 20:
            msgs.append(f"{army.name} 夺粮 {spoils} 千石归营（我方仓储 {own.stock}）")

        # 被劫的一方下一回合戒严：护粮力量翻倍（见文件头 ③）
        add_flag(cp, ALERT_FLAG.format(fid=target_fid, turn=cp.turn + 1))
        msgs.append(f"{name} 惊觉粮道被截，自此加派护粮之兵")
        res.update({"route": sup.route, "spoils": spoils})
    else:
        # ---- 劫不成：被护粮队咬住，折兵、掉士气 ----
        loss = int(army.troops * rng.uniform(0.04, 0.09))
        army.troops = max(0, army.troops - loss)
        army.morale = max(0, army.morale - 8)
        for a in cp.armies_of(target_fid):
            a.morale = min(100, a.morale + 3)
        msgs.append(f"{army.name} 劫{name}粮道不成，反被护粮兵掩杀，折 {loss:,} 人")
        res.update({"loss": loss})

    # ---- 共同的代价：劫完要收兵 ----
    # 不这么做，"劫粮"就能和"攻城"在同一回合叠加，一支兵当两支用。
    # 收兵也符合常识：轻骑出击回来，人马要歇，扎营才算数。
    army.fatigue = min(100, army.fatigue + 12)
    ok, _m = set_state(cp, army_id, ArmyState.DEFEND)
    if ok:
        msgs.append(f"{army.name} 收兵回营")

    for m in msgs:
        cp.log_line(m)

    # 广播给界面：轻骑从哪来、往哪去、成没成。
    # 目标是"对方粮仓所在的那座城"，不是势力名 —— 动画要有坐标。
    fxbus.emit("raid", army=army.id, army_name=army.name,
               faction=army.faction_id, target=target_fid, target_name=name,
               from_city=army.location, city=cid or (sup.hub or ""), hit=bool(hit))
    return True, res
