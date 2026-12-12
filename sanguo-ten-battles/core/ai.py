"""
AI 对手与盟友：除玩家所执势力之外，每一家自己开。

────────────────────────────────────────────
为什么要这一层（而现在才做）
────────────────────────────────────────────
此前所有势力都听玩家调遣，实质是"沙盘推演器"：你知道袁绍有十万，
可那十万永远站在黎阳不动，除非你亲手点它。于是"突发"只能靠随机事件给，
而随机事件给不了"另一个人在算计你"的那种压力。

有了这一层，战场上多出一个会看局势、会抓你破绽、也会犯史书上那种错的人。

────────────────────────────────────────────
三层，顺序不能反
────────────────────────────────────────────
  ① 史实闸门（硬）：这个势力在这几回合里，按史书**不许**做什么。
  ② 后勤闸门（硬）：粮道断了、仓储见底的军队不许出击 —— 饿着肚子打不了仗。
  ③ 期望值（软）：闸门之内，算"这一仗值不值"，再由性情微调。

为什么①必须在③之前：
  如果先算期望值，袁绍的十万打官渡三万，胜率是 100%，AI 第一回合就会把他
  派出去，官渡第二回合就结束了 —— 而史书上袁绍从来没有强攻下官渡。
  引擎算得没错，是引擎缺了"他为什么没这么做"这一块。所以史实闸门不是平衡补丁，
  它是史料的另一种写法，写在剧本里（data/campaigns/*.json 的 rules.AI.守拙），
  代码不认识"袁绍"这三个字。

  闸门只挡"浪战"，不挡"捡便宜"：目标城若守备空虚（守军不足攻方 15%），
  闸门自动让开。史书上袁绍不会拿十万人去碰曹操的坚城，但官渡若是一座空城，
  他一定进去 —— 这一条让"你把兵调空"变成一个真的会被惩罚的决定。

────────────────────────────────────────────
为什么"七分理性三分性情"要落成两个数
────────────────────────────────────────────
  进取  决定"要多大胜算才肯打"：进取 0.25 -> 需八成四；进取 0.8 -> 六成即可。
  性情  在每个回合给这条线加一点抖动：袁绍偶尔也会赌一把，马超偶尔也会等一等。

  理性那七分在期望值里：p×所得 − (1−p)×所失 ≤ 0 就不打，任凭多勇也不打。
  性情那三分只在门槛上抖，不动"值不值"的判断 —— 否则就不是性格，是掷骰子。
  这样玩家复盘时能说清"他为什么这么动"，而不是"系统又随机坑我"。

────────────────────────────────────────────
可复现
────────────────────────────────────────────
种子 = md5(战役 id|回合|ai|势力 id)，与 events.py 同一套。
读档不能刷 AI 的行为，否则玩家等于多了一个"重掷"按钮。
"""

from __future__ import annotations

import hashlib
import random
from typing import Dict, List, Optional, Tuple

from core import raid
from core.battle import WEATHER, army_power, reachable_cities, terrain_coef
from core.entities import Army, ArmyState, Campaign
from core.story import has_flag
from core.turn import army_need, set_state

# ---- 默认性格。剧本 rules.AI.factions 里可以逐家覆盖 ----
DEFAULT_CFG: Dict[str, float] = {
    "进取": 0.55,      # 要多大胜算才肯出战
    "性情": 0.35,      # 门槛的抖动幅度
    "劫粮": 0.40,      # 有多爱去断人粮道
}

# ---- 后勤闸门 ----
LOW_ROUTE = 0.65          # 粮道低于此，运不上来，不敢出击
MIN_STOCK_TURNS = 1.5     # 仓储不足这么多回合之用，也不敢

# ---- 史实闸门的"捡便宜"出口 ----
ESCAPE_RATIO = 0.15       # 守军不足攻方这个比例 = 空城，闸门让开

# 期望值为负就不打。乘 1.5 是"输的痛感重于赢的快感"：
# 折损是确定会发生的，得城还要看守不守得住，所以对损失的估值要压重一点。
LOSS_WEIGHT = 1.5


def _player(cp: Campaign) -> str:
    return str(cp.rules.get("玩家势力", ""))


def _ai_rules(cp: Campaign) -> dict:
    r = cp.rules.get("AI")
    return r if isinstance(r, dict) else {}


def _cfg(cp: Campaign, fid: str) -> dict:
    out = dict(DEFAULT_CFG)
    out.update((_ai_rules(cp).get("factions") or {}).get(fid) or {})
    return out


def _gates(cp: Campaign) -> List[dict]:
    g = _ai_rules(cp).get("守拙")
    return g if isinstance(g, list) else []


def _no_empty(cp: Campaign, fid: str) -> bool:
    """
    这家势力肯不肯"兵不血刃"取空城。

    为什么这要单列一条、而不是并进史实闸门：
    闸门管的是"哪几回合不许打哪座城"，是时间性的；这一条是秉性，整场有效。
    官渡要用它 —— 张郃请以轻骑急袭许都，曹操必还，袁绍不听。
    他一生不肯分兵袭人之后，所以你把中军调去打乌巢，官渡真的会空着等你回来。
    这不是给玩家的免费保险：兵力、粮道、士气仍旧一分不少地算，
    只是"趁虚而入"这件他最不擅长的事，不替他做。
    """
    return str(fid) in [str(x) for x in (_ai_rules(cp).get("不取空城") or [])]


def _rng(cp: Campaign, fid: str) -> random.Random:
    key = f"{cp.id}|{cp.turn}|ai|{fid}".encode("utf-8")
    return random.Random(int(hashlib.md5(key).hexdigest()[:12], 16))


# ============================================================
# 判断素材
# ============================================================
# 守粮部队的判定放在 raid.py：它是"粮"的规则，玩家和 AI 都要用同一份，
# 两边各写一遍迟早会出现"AI 认为它守着粮、界面认为它可以出击"。
is_garrison = raid.is_garrison


def fed(cp: Campaign, fid: str) -> Tuple[bool, str]:
    """粮够不够支撑一次出击。返回 (能出击?, 不能的理由)。"""
    sup = cp.supply_of(fid)
    need = sum(army_need(a) for a in cp.armies_of(fid))
    if need <= 0:
        return True, ""
    if sup.route < LOW_ROUTE:
        return False, f"粮道仅 {sup.route:.0%}，运不上来，不敢出击"
    if sup.stock < need * MIN_STOCK_TURNS:
        return False, f"仓储仅 {sup.stock} 千石，不足两旬之用，不敢出击"
    return True, ""


def city_value(cp: Campaign, city) -> float:
    """
    一座城值多少（实力值量纲：1.0 ≈ 一万人）。

    权重是照着这个游戏的胜负手定的，不是照史书的经济数据定的：
      · 有粮（store ≥ 300）值 1.0 —— 打下来就能就地吃
      · 是对方的粮仓枢纽值 1.5 —— 拿下来对方粮道腰斩（battle.sever_hub）
      · 是剧本标注的「关键点」再值 2.0 —— 乌巢、乌林、潼关，胜负在此
    """
    v = 2.0 + city.population / 60000.0 + city.wall / 200.0
    if city.store >= 300:
        v += 1.0
    if cp.supply_of(city.faction_id).hub == city.id:
        v += 1.5
    if str(cp.rules.get("关键点", "")) == city.id:
        v += 2.0
    return round(v, 2)


def forecast(cp: Campaign, army: Army, city) -> dict:
    """
    估这一仗：胜算多少、会折多少兵。

    胜算不是拍脑袋，是把 battle.resolve_battle 的抖动区间反解出来：
    它用 ratio + U(-0.10, 0.10) 与 0.5 比，所以
        p = (ratio - 0.4) / 0.2
    ratio 0.4 以下必输、0.6 以上必胜，中间线性过渡。
    这样 AI 的估计和真实结算**同源**，不会出现"它以为能赢、结果必输"的怪事。
    """
    guards = [x for x in cp.army_at(city.id)
              if x.faction_id != army.faction_id
              and x.state is not ArmyState.ROUT and x.troops > 0]
    if not guards:
        return {"p": 0.95, "ratio": 1.0, "loss": 0, "def_troops": 0,
                "defender": "", "empty": True}

    dfn = max(guards, key=lambda x: x.troops)
    am, dm = WEATHER.get(cp.weather, (1.0, 1.0))
    pa = army_power(cp, army) * terrain_coef(cp, army.faction_id, city) * am
    pd = army_power(cp, dfn, city) * terrain_coef(cp, dfn.faction_id, city) * dm
    ratio = pa / (pa + pd) if (pa + pd) > 0 else 0.5
    p = max(0.02, min(0.95, (ratio - 0.5 + 0.10) / 0.20))

    # 与 battle.resolve_battle 里 a_rate 同一公式，只是取中值（不抖 ±25%）
    a_rate = min(0.40, 0.02 + 0.35 * (1.0 - ratio) ** 1.6)
    return {"p": round(p, 3), "ratio": round(ratio, 3),
            "loss": int(army.troops * a_rate), "def_troops": dfn.troops,
            "defender": dfn.name, "empty": False}


def gate_reason(cp: Campaign, fid: str, city, atk_troops: int,
                def_troops: int) -> Optional[str]:
    """
    史实闸门：返回"不许打"的理由；允许打则返回 None。

    两件不同的事，别混：
      · 至回合  —— 只在这几回合内禁（相持阶段的克制，过后照打）
      · 限攻    —— 永远只许打这几座城（袁绍一生没打过许都，不是那几个月没打）
    """
    for g in _gates(cp):
        if g.get("faction") != fid:
            continue
        if g.get("forbid") != "攻城":
            continue

        lim = g.get("限攻") or []
        if lim and city.id not in lim:
            return g.get("why") or "史实所限，不攻此城"

        # 开闸旗标只解"至回合"这条时限，不放宽"限攻"那份名单。
        # 这两件事必须分开：袁绍一生没打过许都（限攻），
        # 而马超在曹操渡河之后就肯出关了（至回合）—— 若旗标连名单一起解，
        # 马超会去攻洛阳、许都，曹操赢了渭南却丢了后方，那是颠倒史实。
        op = g.get("开闸旗标")
        if op and has_flag(cp, str(op)):
            continue

        if cp.turn > int(g.get("至回合", 0)):
            continue
        # 空城不算浪战：史书挡的是"以大军碰坚城"，不是"送上门的不取"。
        #
        # 但"守军少"不等于"城是空的"。合肥七千守十万，按兵力算只有 7%，
        # 这条出口一让开，孙权第一回合就会并力急攻 —— 而史书上他顿于城下
        # 十余日，始终没有填城壕。挡他的不是"城里有没有人"，是"这城攻不下来"。
        # 所以剧本可以写「城坚不退」：闸门不因守军寡少而让开。
        if not g.get("城坚不退") and def_troops < atk_troops * ESCAPE_RATIO:
            continue
        return g.get("why") or "史实所限，此刻不战"
    return None


# ============================================================
# 决策
# ============================================================
def _need_p(cfg: dict, rng: random.Random) -> float:
    """要多大胜算才肯打。进取 0.25 -> 0.84；0.8 -> 0.59；再由性情抖一点。"""
    need = 0.50 + (1.0 - float(cfg["进取"])) * 0.45
    need += rng.uniform(-1.0, 1.0) * float(cfg["性情"]) * 0.12
    return max(0.35, min(0.95, need))


def _best_attack(cp: Campaign, fid: str, armies: List[Army],
                 cfg: dict, rng: random.Random) -> Optional[dict]:
    """在闸门之内挑一仗最值得打的。每方每回合最多打一次（可读性优先）。"""
    need = _need_p(cfg, rng)
    ok_fed, fed_why = fed(cp, fid)
    best: Optional[dict] = None
    picky = _no_empty(cp, fid)

    for army in armies:
        if is_garrison(cp, army) or army.troops <= 0:
            continue
        for cid in reachable_cities(cp, army):
            city = cp.cities[cid]
            if cp.same_bloc(city.faction_id, fid):
                continue
            fc = forecast(cp, army, city)
            if picky and fc["empty"]:
                continue                       # 不肯趁虚而入（袁绍一生如此）
            why = gate_reason(cp, fid, city, army.troops, fc["def_troops"])
            if why:
                continue                       # 史实闸门：不许打，连考虑都不考虑
            if not ok_fed and not fc["empty"]:
                continue                       # 粮不继，不去碰硬城（空城仍可取）
            if fc["p"] < need:
                continue                       # 胜算不够，性子再急也不送死

            gain = city_value(cp, city)
            cost = fc["loss"] / 10000.0 * LOSS_WEIGHT
            ev = fc["p"] * gain - (1.0 - fc["p"]) * cost
            if ev <= 0:
                continue                       # 理性那七分：不划算就不打

            cand = {"army": army, "city": city, "fc": fc, "ev": round(ev, 2),
                    "need": round(need, 2), "fed": fed_why}
            if best is None or cand["ev"] > best["ev"]:
                best = cand
    return best


def _best_raid(cp: Campaign, fid: str, armies: List[Army],
               cfg: dict, rng: random.Random) -> Optional[dict]:
    """挑一次最值得的劫粮。同样是每方每回合最多一次。"""
    best: Optional[dict] = None
    for army in armies:
        if is_garrison(cp, army):
            continue
        for t in raid.raid_targets(cp, army):
            # 值得抢多少：粮道还通就断道（按道算），已经残了就抢现粮
            worth = 60.0 if t["route"] > 0.35 else min(120.0, t["stock"] * 0.4)
            score = t["chance"] * worth * float(cfg["劫粮"])
            if score < 15.0:
                continue
            cand = {"army": army, "target": t, "score": round(score, 1),
                    "chance": t["chance"]}
            if best is None or cand["score"] > best["score"]:
                best = cand
    return best


def _logistics(cp: Campaign, fid: str, armies: List[Army],
               acted: set, rng: random.Random) -> List[str]:
    """
    没有仗打的部队做什么。只有三种下场，都有明确理由：
      ① 守粮的不动      —— 粮仓要人看着，这是底线
      ② 正在行军的收兵  —— 没仗可打还挂着"发兵"，白耗 20% 粮
      ③ 粮紧的屯田      —— 拿锄头换粮，代价是战力只剩 0.55
    """
    msgs: List[str] = []
    name = cp.factions[fid].name
    ok_fed, fed_why = fed(cp, fid)
    touched = 0

    for army in armies:
        if army.id in acted or touched >= 2:
            continue
        if is_garrison(cp, army):
            continue
        if army.state is ArmyState.MARCH:
            ok, _m = set_state(cp, army.id, ArmyState.DEFEND)
            if ok:
                msgs.append(f"〔{name}〕{army.name} 收兵回营")
                acted.add(army.id)
                touched += 1

    # 屯田只治"仓里没粮"，不治"路上运不上来"。
    # 谷子要一季才熟，断粮是这十天就要命的事 —— 路断了大半还去种地，
    # 等于把兵按在田里等死（战力只剩 0.55）。所以只在这种时候才屯田：
    # 仓储见底、但粮道还通，种下去能运得出来。
    if not ok_fed and "仓储" in fed_why:
        idle = [a for a in armies
                if a.id not in acted and not is_garrison(cp, a)
                and a.location and a.state is not ArmyState.FARM]
        if idle:
            a = min(idle, key=lambda x: x.troops)
            ok, _m = set_state(cp, a.id, ArmyState.FARM)
            if ok:
                msgs.append(f"〔{name}〕{a.name} 就地屯田，以充军食")
                acted.add(a.id)
    return msgs


# ============================================================
# 执行
# ============================================================
def act(cp: Campaign) -> List[str]:
    """
    让所有非玩家势力各走一步。返回要写进战报的句子（已带〔势力〕前缀）。

    时机：GameSession.next_turn 在"未决断的节点作废"之后、settle 之前调用。
    必须在结算之前 —— AI 改的是状态和城池，这些要影响本回合的粮耗与士气；
    放到结算之后，它的行动就要下回合才见效，玩家会看到"敌军发了兵却不动"。
    """
    from core import battle as battle_mod

    out: List[str] = []
    player = _player(cp)

    for fid in cp.factions:
        if fid == player:
            continue
        armies = [a for a in cp.armies_of(fid) if a.state is not ArmyState.ROUT]
        if not armies:
            continue
        cfg = _cfg(cp, fid)
        rng = _rng(cp, fid)
        fname = cp.factions[fid].name
        acted: set = set()

        # ---------- ① 攻城 ----------
        pick = _best_attack(cp, fid, armies, cfg, rng)
        if pick is not None:
            army, city, fc = pick["army"], pick["city"], pick["fc"]
            if army.state is not ArmyState.MARCH:
                set_state(cp, army.id, ArmyState.MARCH)
            target = f"{fc['defender']} {fc['def_troops']:,} 人" if fc["defender"] else "空城"
            # 战报不报胜算。给兵力对比就够了 —— 玩家自己会掂量，
            # 报了概率反而等于把对手的算盘抄给他看。
            out.append(f"〔{fname}〕令{army.name}攻{city.name}（守军 {target}）")
            ok, res = battle_mod.attack_city(cp, army.id, city.id, rng=rng)
            if ok:
                acted.add(army.id)
                # 攻下来的城，人就驻进去。
                #
                # 为什么必须补这一句：攻城结算只改城籍，不改部队位置。
                # 玩家看得见地图，下一回合自己会点着部队往前走；
                # AI 没有这个动作，于是它打下第一座城后就永远站在出发地，
                # 射程之外的第二座城一辈子打不到 —— 灭蜀里邓艾拿下江油、
                # 涪城之后就卡在阴平，成都在九格之外，蜀汉因此"躺赢"。
                # 移驻只发生在 AI 这一侧：玩家的位置由玩家自己决定。
                if res.get("city_taken"):
                    army.location = res["city_taken"]
                # 战报里补一句"代价"，否则玩家只看到"某某攻某城"和一串数字，
                # 说不清这一仗到底谁亏了
                if res.get("city_taken"):
                    out.append(f"〔{fname}〕{city.name} 已下")
                elif not res.get("attacker_won"):
                    out.append(f"〔{fname}〕攻{city.name}不克，退兵")
                if len(res["msgs"]) > 1:
                    out.append(f"〔{fname}〕{res['msgs'][1]}")
            else:
                out.append(f"〔{fname}〕{res.get('error', '出师不利')}")
        else:
            # ---------- ② 劫粮 ----------
            pick = _best_raid(cp, fid, armies, cfg, rng)
            if pick is not None:
                army, t = pick["army"], pick["target"]
                if army.state is not ArmyState.MARCH:
                    set_state(cp, army.id, ArmyState.MARCH)
                out.append(f"〔{fname}〕{army.name}出轻骑，欲劫{t['name']}粮道"
                           f"（粮道 {t['route']:.0%}，仓储 {t['stock']}）")
                ok, res = raid.raid(cp, army.id, t["faction"], rng=rng)
                if ok:
                    acted.add(army.id)
                    for m in res["msgs"][:2]:
                        out.append(f"〔{fname}〕{m}")

        # ---------- ③ 其余部队的后勤 ----------
        out += _logistics(cp, fid, armies, acted, rng)

    for line in out:
        cp.log_line(line)
    return out


# ============================================================
# 自检：把三场战役的 AI 回合逐条打印出来，看它到底在想什么
# 用法：python -m core.ai
# ============================================================
def _dump(cp: Campaign, turns: int = 12) -> None:
    from core.turn import resolve_turn

    if cp.turn <= 0:
        cp.turn = 1          # 与 GameSession 一致：开局就算第 1 回合
    print(f"\n{'=' * 66}\n{cp.name}：AI 每一回合在做什么\n{'=' * 66}")
    for t in range(1, turns + 1):
        if cp.turn >= cp.max_turn:
            break
        print(f"\n第 {cp.turn} 回合")
        for line in act(cp):
            print("   ", line)
        resolve_turn(cp)
        for fid in cp.factions:
            f = cp.factions[fid]
            print(f"    · {f.name} 兵 {cp.effective_troops(fid):>7,} "
                  f"仓 {cp.supply_of(fid).stock:>5} 道 {cp.supply_of(fid).route:.0%} "
                  f"城 {len(cp.cities_of(fid))}")


if __name__ == "__main__":
    from core.scenario import load

    for name in ("guandu.json", "chibi.json", "tongguan.json"):
        _dump(load(name), turns=6)
    print("\nAI 层可用 [OK]")
