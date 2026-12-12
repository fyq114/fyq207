"""
随机事件层：每回合掷一次骰子，决定场上发生什么意外。

四种事件（你要的"斥候情报、疫情、粮草劫袭"，外加天气和敌方内讧）：
    斥候情报   探明敌军粮道与仓储，下回合作战 +8% 战力
    疫病       某支部队病殁 3~8%，士气 -5
    粮草劫袭   敌军运粮被劫：仓储 -80~200 千石，或粮道 -5~15%
    天气变化   晴 / 雨 / 雾 / 大风，直接影响战斗系数
    袁绍内讧   审配郭图各执一词，全军士气 -4~-7

────────────────────────────────────────────
为什么掷骰和生效要分成两步（plan / apply）
────────────────────────────────────────────
原先 roll() 是一步到位的：掷完立刻扣粮、扣兵、改天气，然后攒成一段文字
塞进回合结算弹窗。问题是玩家看到"营中疫病，病殁 3,000 人"的时候，
这 3,000 人已经没了 —— 他没有任何插手的余地，也不知道这是什么时候发生的，
只看见结算面板上一堆红字，像是系统在事后通知他"你亏了"。

所以拆开：
    plan(cp)   只掷不动：算出"这一旬会有什么""落在谁头上""伤多少"，
               一个字都不改状态。界面拿它做「突发事件」弹窗，先报后打。
    apply(cp, plans)  照单执行。数值在 plan 时就已经定死（存进 data），
               这里不再掷骰，所以"预告"和"实际"永远一致 ——
               不能出现"弹窗说病殁三千，扣的却是五千"。

────────────────────────────────────────────
为什么种子要用"战役id + 回合数"算，而不是 random.seed()
────────────────────────────────────────────
如果直接用全局 random，会出两个问题：
  1. 存档读档后重掷，同一回合能刷出不同事件 —— 玩家可以反复读档刷好事件
  2. 同一份代码跑两次结果不同，出了 bug 无法复现

用 md5(战役id|回合|events) 做种子之后：
  · 同一回合的事件在数学上唯一确定，读档刷不出来
  · 想复现某个 bug，只要知道是第几回合
  · 不同回合之间仍然互不相关，看起来还是随机的

注意这里必须用 hashlib 而不是 Python 的 hash()：
hash() 对字符串每个进程都会加随机盐，同一个字符串两次运行结果不同，
用它做种子等于没做。
"""

from __future__ import annotations

import hashlib
import random
from typing import Dict, List, Optional

from core import fxbus
from core.entities import ArmyState, Campaign
from core.turn import force_rout
from core.story import add_flag, has_flag

# 各事件的触发概率。全部放在这里，调平衡只改这五个数。
SCOUT_P = 0.35        # 斥候情报
PLAGUE_P = 0.12       # 疫病
RAID_P = 0.15         # 粮草劫袭
WEATHER_P = 0.25      # 天气变化

WEATHERS = ("晴", "雨", "雾", "大风", "北风", "东南风")


def _rng(cp: Campaign) -> random.Random:
    key = f"{cp.id}|{cp.turn}|events".encode("utf-8")
    seed = int(hashlib.md5(key).hexdigest()[:12], 16)
    return random.Random(seed)


def _player(cp: Campaign) -> str:
    """
    玩家操控的势力。从剧本 rules 里读，不写死 "wei"——
    将来做赤壁时玩家是孙刘，同一份代码不用改。
    """
    return str(cp.rules.get("玩家势力", ""))


# ============================================================
# 各事件：先"拟"（plan，只读），再"行"（apply，落地）
# ============================================================
def _plan_scout(cp: Campaign, rng: random.Random) -> Optional[Dict]:
    foes = [f for f in cp.factions if f != _player(cp) and cp.armies_of(f)]
    if not foes:
        return None
    fid = rng.choice(foes)
    sup = cp.supply_of(fid)
    name = cp.factions[fid].name
    return {
        "id": "scout", "title": "斥候回报", "tone": "good",
        "lines": [f"细作自{name}营中返：粮道 {sup.route:.0%}，仓储约 {sup.stock} 千石，"
                  f"{sum(a.troops for a in cp.armies_of(fid)):,} 人。",
                  "虚实已明 —— 下回合作战可占先机（战力 +8%）。"],
        "data": {"fid": fid},
    }


def _apply_scout(cp: Campaign, plan: Dict) -> List[str]:
    # 情报的价值必须落地，否则只是一句废话：下回合战斗 +8%（见 battle.army_power）
    add_flag(cp, f"intel@{cp.turn + 1}")
    return [f"已探明{cp.factions[plan['data']['fid']].name}虚实，下回合作战 +8%"]


def _plan_plague(cp: Campaign, rng: random.Random) -> Optional[Dict]:
    pool = [a for a in cp.armies.values()
            if a.troops > 500 and a.state is not ArmyState.ROUT]
    if not pool:
        return None
    a = rng.choice(pool)
    lost = max(1, int(a.troops * rng.uniform(0.03, 0.08)))
    return {
        "id": "plague", "title": "营中疫病", "tone": "bad",
        "lines": [f"{a.name} 营中疫病流行，预计病殁 {lost:,} 人，士气受挫。"],
        "data": {"army": a.id, "lost": lost, "morale": 5},
    }


def _apply_plague(cp: Campaign, plan: Dict) -> List[str]:
    a = cp.armies.get(plan["data"]["army"])
    if a is None:
        return []
    lost = min(a.troops, int(plan["data"]["lost"]))
    a.troops -= lost
    a.morale = max(0, a.morale - int(plan["data"]["morale"]))
    if a.morale == 0:
        force_rout(cp, a, "疫病耗尽军心")
    return [f"营中疫病流行：{a.name} 病殁 {lost:,} 人，士气 -5"]


def _plan_raid(cp: Campaign, rng: random.Random) -> Optional[Dict]:
    """
    粮草劫袭。默认只打"非玩家"的一方 —— 史实上曹操劫袁绍的粮车。
    玩家自己的粮也可能被劫，但那是 AI 主动派兵的事，不该由随机事件代劳，
    否则玩家会觉得"我什么都不做粮就没了"，无法防守、纯惩罚。
    """
    others = [f for f in cp.factions if f != _player(cp) and cp.armies_of(f)]
    if not others:
        return None
    fid = rng.choice(others)
    sup = cp.supply_of(fid)
    name = cp.factions[fid].name
    if rng.random() < 0.5:
        lost = rng.randint(80, 200)
        lost = min(lost, sup.stock)
        if lost <= 0:
            return None
        return {
            "id": "raid", "title": "粮道被劫", "tone": "bad",
            "lines": [f"{name} 运往前方的一队粮车遭袭，约 {lost} 千石将尽失。"],
            "data": {"fid": fid, "mode": "stock", "amount": int(lost)},
        }
    d = round(rng.uniform(0.05, 0.15), 2)
    return {
        "id": "raid", "title": "粮道被劫", "tone": "bad",
        "lines": [f"{name} 的粮道遭轻骑袭扰，通畅度预计由 {sup.route:.0%} "
                  f"降至 {max(0.0, sup.route - d):.0%}。"],
        "data": {"fid": fid, "mode": "route", "amount": float(d)},
    }


def _apply_raid(cp: Campaign, plan: Dict) -> List[str]:
    sup = cp.supply_of(plan["data"]["fid"])
    name = cp.factions[plan["data"]["fid"]].name
    if plan["data"]["mode"] == "stock":
        before = sup.stock
        sup.stock = max(0, sup.stock - int(plan["data"]["amount"]))
        return [f"粮道被劫：{name} 运往前方 {before - sup.stock} 千石尽失"]
    before = sup.route
    sup.route = max(0.0, round(sup.route - float(plan["data"]["amount"]), 4))
    return [f"粮道遭袭：{name} 通畅度 {before:.0%} -> {sup.route:.0%}"]


def _plan_weather(cp: Campaign, rng: random.Random) -> Optional[Dict]:
    # 剧本可以钉死天气（襄樊：建安二十四年八月大霖雨十余日，汉水暴溢）。
    # 钉死不是偷懒：于禁七军之所以"皆没"，靠的就是这场雨一直不停；
    # 随机一掷变成晴天，后面那几个决断就全成了没根的话。
    if (cp.rules.get("天时") or {}).get("固定"):
        return None
    old = cp.weather
    new = rng.choice(WEATHERS)
    if new == old:
        return None
    return {
        "id": "weather", "title": "天时变化", "tone": "weather",
        "lines": [f"天色转{new}（{old} -> {new}）。"],
        "data": {"weather": new, "prev": old},
    }


def _apply_weather(cp: Campaign, plan: Dict) -> List[str]:
    old = cp.weather
    cp.weather = plan["data"]["weather"]
    fxbus.emit("weather", weather=cp.weather, prev=old)
    return [f"天气转{cp.weather}（{old} -> {cp.weather}）"]


def _plan_wind(cp: Campaign, rng: random.Random) -> Optional[Dict]:
    """
    江上风向（赤壁专有）。规则写在剧本 rules.季风 里，代码不认具体战役。

    为什么风向不能并进上面那个"天气变化"：
      晴天雨天是随机的花边，风向是赤壁的胜负手。黄盖的火船要顺风才能撞进
      曹军水寨；风不对，烧的是自己。所以风向必须**每回合都掷**（不是 25% 概率），
      而且要能被玩家的决策改变 —— "候冬至的东南风"是一个决断，不是运气。
      这就是史书里那句话的分量：万事俱备，只欠东风。

    为什么用 cp.turn + 1 而不是 cp.turn：
      roll() 在"本回合结算之后、下回合开始之前"执行，掷出来的是下一回合的风。
      用 cp.turn 算窗口，玩家会在第 7 回合看到第 6 回合该有的风，永远差一旬。
    """
    rule = cp.rules.get("季风") or {}
    t = cp.turn + 1
    old = cp.weather
    normal = str(rule.get("常态", "北风"))
    east = str(rule.get("风向", "东南风"))
    flag = str(rule.get("旗标", ""))

    p = 0.0
    for w in rule.get("窗口") or []:
        if int(w.get("from", 0)) <= t <= int(w.get("to", 0)):
            p = float(w.get("p", 0.0))
    # 候过风的人，撞上东南风的概率更高：不是玄学，是"他盯着天看"。
    if flag and has_flag(cp, flag):
        p = min(1.0, p + float(rule.get("等风加成", 0.0)))
    # 保底：等到史书上的那个日子（十一月冬至），风一定来。
    # 没有这条，玩家严格照史书走却因为掷骰子没中而输，那是设计的错，不是他的错。
    must = bool(flag) and has_flag(cp, flag) and t >= int(rule.get("最迟回合", 10 ** 6))
    if t > int(rule.get("止风回合", 10 ** 6)):
        p = 0.0
        must = False

    new = east if (must or rng.random() < p) else normal
    if new == old:
        return None
    tone = "fire" if new == east else "weather"
    lines = ([f"江上风向：{old} -> {east} —— 风自东南来，火攻可乘。"]
             if new == east else [f"江上风向：{old} -> {new}。"])
    return {
        "id": "wind", "title": "江上风向", "tone": tone,
        "lines": lines,
        "data": {"weather": new, "prev": old},
    }


def _plan_infight(cp: Campaign, rng: random.Random) -> Optional[Dict]:
    fid = str(cp.rules.get("内讧势力", ""))
    if fid not in cp.factions:
        return None
    d = rng.randint(4, 7)
    hit = [a for a in cp.armies_of(fid) if a.state is not ArmyState.ROUT]
    if not hit:
        return None
    return {
        "id": "infight", "title": "军中内讧", "tone": "bad",
        "lines": [f"{cp.factions[fid].name} 军中谋士各执一词，{len(hit)} 支部队士气 -{d}。"],
        "data": {"fid": fid, "d": d},
    }


def _apply_infight(cp: Campaign, plan: Dict) -> List[str]:
    fid = plan["data"]["fid"]
    if fid not in cp.factions:
        return []
    d = int(plan["data"]["d"])
    hit = 0
    for a in cp.armies_of(fid):
        if a.state is ArmyState.ROUT:
            continue
        a.morale = max(0, a.morale - d)
        hit += 1
    if not hit:
        return []
    return [f"{cp.factions[fid].name} 军中内讧：谋士各执一词，{hit} 支部队士气 -{d}"]


# ============================================================
# 掷骰（只拟）与落地（照单执行）
# ============================================================
def plan(cp: Campaign) -> List[Dict]:
    """
    掷本回合的随机事件，**只算不改**。

    返回的每一项都是可以直接画到弹窗上的：
        title  小标题（斥候回报 / 营中疫病 / 天时变化…）
        tone   颜色用（good / bad / weather / fire）
        lines  要说给玩家听的话
        data   落地时要用的数值（界面不该读它）
    顺序固定：斥候 -> 疫病 -> 劫粮 -> 天气（或风向）-> 内讧。
    rng 的消耗顺序也必须固定，否则改个顺序就换了历史。
    """
    rng = _rng(cp)
    out: List[Dict] = []

    if rng.random() < SCOUT_P:
        p = _plan_scout(cp, rng)
        if p:
            out.append(p)
    if rng.random() < PLAGUE_P:
        p = _plan_plague(cp, rng)
        if p:
            out.append(p)
    if rng.random() < RAID_P:
        p = _plan_raid(cp, rng)
        if p:
            out.append(p)

    # 有季风规则的战役（赤壁）每回合必掷风向；其余战役维持原来的天气随机。
    if isinstance(cp.rules.get("季风"), dict):
        p = _plan_wind(cp, rng)
        if p:
            out.append(p)
    elif rng.random() < WEATHER_P:
        p = _plan_weather(cp, rng)
        if p:
            out.append(p)

    # 内讧概率从剧本里读（官渡 0.15），不同战役可以不一样
    q = float(cp.rules.get("内讧概率", 0.0))
    if q > 0 and rng.random() < q:
        p = _plan_infight(cp, rng)
        if p:
            out.append(p)

    return out


_APPLY = {
    "scout": _apply_scout,
    "plague": _apply_plague,
    "raid": _apply_raid,
    "weather": _apply_weather,
    "wind": _apply_weather,
    "infight": _apply_infight,
}


def apply(cp: Campaign, plans: List[Dict]) -> List[str]:
    """把 plan 掷出来的事照单执行。不掷骰 —— 数值在 plan 里就定死了。"""
    out: List[str] = []
    for p in plans:
        fn = _APPLY.get(p.get("id"))
        if fn is None:
            continue
        out += fn(cp, p)
    for m in out:
        cp.log_line(m)
    return out


def roll(cp: Campaign) -> List[str]:
    """掷一次并立刻落地。给自检和工具用；正式游戏走 plan + apply 两步。"""
    return apply(cp, plan(cp))


# ============================================================
# 自检：跑 12 回合，看事件有没有都出现过、种子是否可复现
# 用法：python -m core.events
# ============================================================
if __name__ == "__main__":
    from core.scenario import load

    print("=== 随机事件：12 回合的掷骰结果 ===")
    cp = load("guandu.json")
    for t in range(1, 13):
        cp.turn = t
        msgs = roll(cp)
        if not msgs:
            print(f"  第{t:>2}回合：无事")
        for m in msgs:
            print(f"  第{t:>2}回合：{m}")

    print("\n=== 可复现性：同回合掷两次，结果必须一模一样 ===")
    a = load("guandu.json")
    a.turn = 7
    r1 = roll(a)
    b = load("guandu.json")
    b.turn = 7
    r2 = roll(b)
    print(f"  第一次：{r1}")
    print(f"  第二次：{r2}")
    print(f"  一致：{r1 == r2}  ← 存档读档刷不出不同事件")

    print("\n=== 预告与实际必须一致：plan 出来的数字 = apply 扣掉的数字 ===")
    c = load("guandu.json")
    c.turn = 2
    ps = plan(c)
    for p in ps:
        print(f"  预告：{p['title']} — {p['lines'][0]}")
    got = apply(c, ps)
    print(f"  实际：{got}")

    print("\n=== 只拟不改：plan 前后状态必须完全相同 ===")
    d = load("guandu.json")
    d.turn = 6
    before = [(k, v.troops, v.morale) for k, v in d.armies.items()]
    before_w = d.weather
    before_s = {k: (v.stock, v.route) for k, v in d.supplies.items()}
    plan(d)
    after = [(k, v.troops, v.morale) for k, v in d.armies.items()]
    after_s = {k: (v.stock, v.route) for k, v in d.supplies.items()}
    print(f"  兵力士气未变：{before == after}")
    print(f"  天气未变    ：{before_w == d.weather}")
    print(f"  仓储粮道未变：{before_s == after_s}")

    print("\n=== 分布检查：1000 次里各事件出现频率 ===")
    counts = {"斥候": 0, "疫病": 0, "劫粮": 0, "天气": 0, "内讧": 0, "无事": 0}
    for i in range(1000):
        cp = load("guandu.json")
        cp.turn = 100 + i          # 换回合 = 换种子
        cp.rules["内讧概率"] = 0.15
        msgs = roll(cp)
        if not msgs:
            counts["无事"] += 1
        for m in msgs:
            if "探明" in m or "斥候" in m:
                counts["斥候"] += 1
            elif "疫病" in m:
                counts["疫病"] += 1
            elif "粮道被劫" in m or "粮道遭袭" in m:
                counts["劫粮"] += 1
            elif "天气" in m:
                counts["天气"] += 1
            elif "内讧" in m:
                counts["内讧"] += 1
    for k, v in counts.items():
        print(f"  {k:<4} {v:>4} 次  {v / 10:.1f}%")

    print("\n随机事件层可用 [OK]")
