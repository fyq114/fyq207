"""
会话层：一场战役的完整流程，以及玩家能做的所有动作。

为什么要有这一层（而不是让界面直接调 core.turn / core.story）：
  界面只该知道"我要做什么"，不该知道"做完之后该轮到谁"。
  回合顺序这种东西只要散落在界面代码里，加一个功能就会乱一次。

本文件定义的是**唯一的时间线**：

    回合开始
      ├─ ① 未决断的剧情节点 -> 作废（玩家不介入，历史不会替他决定）
      ├─ ② 结算：粮草 / 士气 / 疲劳 / 溃散
      ├─ ③ 随机事件：斥候 / 疫病 / 劫粮 / 天气 / 内讧
      ├─ ④ 胜负判定
      └─ ⑤ 进入下一回合，弹出该回合的剧情节点

顺序为什么不能换：
  · 剧情必须在结算之前 —— 你的决策要影响本回合的粮草和士气
  · 事件必须在结算之后 —— 疫病、劫粮是"这一旬里发生的事"，下回合才生效
  · 胜负必须在最后 —— 否则会出现"已经赢了但还在扣粮"的荒诞画面

玩家的动作只有四个，全部从这里走：
    choose()       做一次决断（剧情选项）
    set_state()    改一支部队的状态（发兵/屯田/防守/待命）
    attack()       下令攻打某座城
    next_turn()    推进回合
"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

from core import ai as aimod
from core import battle, events, raid, story
from core import scenario as scenmod
from core.entities import ArmyState, Campaign
from core.turn import check_victory, settle, set_state


class GameSession:
    """一场正在进行的战役。存档 = 存 self.cp，会话本身不用存。"""

    def __init__(self, cp: Campaign, role: str = ""):
        self.cp = cp
        # 开局选执方。role 为空 = 沿用剧本写的那一家（读档走这条路）。
        #
        # 为什么允许改 玩家势力，而不是新加一个"我执谁"的字段：
        #   AI（core/ai.py）、胜负（core/turn.py）、评分（core/score.py）、
        #   存档摘要，全都已经在读 rules.玩家势力 这一个键，而且只有这一个键。
        #   再加一个并行字段，就得把这四处全改成"先读新字段、读不到再读旧的"，
        #   漏改一处，就会出现"你执袁绍，AI 却还当你是曹操、不打你"的怪事。
        #   改一个键，所有下游自动跟着换人 —— 这是这套引擎少有的便宜。
        if role and role in cp.factions:
            cp.rules["玩家势力"] = role
        if cp.turn <= 0:
            cp.turn = 1                     # 开局就算第 1 回合，剧情马上可决断
        self.winner: Optional[str] = None
        self.reason = ""
        self.last: Optional[dict] = None

    # ---------------- 只读状态 ----------------
    @property
    def player(self) -> str:
        return str(self.cp.rules.get("玩家势力", ""))

    def can_command(self, faction_id: str) -> bool:
        """
        你只能指挥自己这一家。

        为什么同盟也不给你指挥：
          盟友一旦听你调度，赤壁就变成"孙刘两家的兵都由你摆"，
          而史书上这两家从头到尾在互相算计（刘备要借荆州、周瑜要软禁他）。
          把盟友交给 AI，你才会遇到"说好合围，他在旁边看"的那种局面 ——
          那不是系统坑你，那是联盟本来的样子。
        """
        return faction_id == self.player

    @property
    def is_over(self) -> bool:
        return self.winner is not None

    @property
    def beat(self) -> Optional[dict]:
        """当前等玩家决断的剧情节点（没有就返回 None）。"""
        return story.pending_beat(self.cp)

    def options(self) -> List[dict]:
        return story.available_options(self.cp)

    def has_intel(self) -> bool:
        """本回合有没有斥候情报加成（上一回合探明的）。"""
        return story.has_flag(self.cp, f"intel@{self.cp.turn}")

    def will_miss(self) -> List[dict]:
        """
        推进回合会作废哪些节点。

        界面在"结束回合"按钮上要拿它弹一句确认：
        "还有 1 件待决断之事，推进即作废"。
        没有这个提示，玩家会以为剧情是自己"过了回合才出现"，
        实际上是他在该决断的时候按了推进。
        """
        return [{"id": b["id"], "title": b.get("title", "")}
                for b in story.pending_beats(self.cp)]

    def review(self) -> List[dict]:
        """史实对照（只在战役结束时给界面看）。"""
        return story.story_review(self.cp)

    # ---------------- 玩家动作 ----------------
    def choose(self, option_id: str, beat_id: Optional[str] = None) -> Tuple[bool, dict]:
        b = self.beat if beat_id is None else next(
            (x for x in story.beats(self.cp) if x["id"] == beat_id), None)
        if b is None:
            return False, {"error": "当前没有待决断之事"}
        return story.choose(self.cp, b["id"], option_id)

    def skip(self, beat_id: Optional[str] = None) -> Tuple[bool, str]:
        """明确放弃一个决断（界面强制弹窗里的"不决"）。

        与"推进回合导致错过"走的是同一套标记，区别只在于：
        这个动作是玩家主动点的，所以原因清楚、结果可预期。
        """
        b = self.beat if beat_id is None else next(
            (x for x in story.beats(self.cp) if x["id"] == beat_id), None)
        if b is None:
            return False, "当前没有待决断之事"
        return story.mark_missed_one(self.cp, b["id"])

    def set_state(self, army_id: str, state: str) -> Tuple[bool, str]:
        """改部队状态。字符串用中文：发兵 / 屯田 / 防守 / 待命。"""
        army = self.cp.armies.get(army_id)
        if army is None:
            return False, f"没有这支部队：{army_id}"
        if not self.can_command(army.faction_id):
            return False, f"{army.name} 非你所部，不能调度"
        try:
            st = ArmyState(state)
        except ValueError:
            return False, f"没有「{state}」这个状态"
        return set_state(self.cp, army_id, st)

    def attack(self, army_id: str, city_id: str,
               seed: Optional[int] = None) -> Tuple[bool, dict]:
        """下令攻城。seed 只在测试里用，正式游戏由事件层的种子决定随机。"""
        ok, why = self.can_attack(army_id, city_id)
        if not ok:
            return False, {"error": why}
        rng = random.Random(seed) if seed is not None else None
        return battle.attack_city(self.cp, army_id, city_id,
                                  rng=rng, intel=self.has_intel())

    # ---------------- 劫粮 ----------------
    def raid_targets(self, army_id: str) -> List[dict]:
        """这支部队眼下能劫谁（界面列目标、算成功率都用这一份）。"""
        army = self.cp.armies.get(army_id)
        if army is None or not self.can_command(army.faction_id):
            return []
        return raid.raid_targets(self.cp, army)

    def raid_hint(self, army_id: str) -> str:
        """劫不了的时候那句人话。界面负责显示，判断只留在 raid.py 一处。"""
        army = self.cp.armies.get(army_id)
        if army is None:
            return "没有这支部队"
        if not self.can_command(army.faction_id):
            return f"{army.name} 非你所部，不能调度"
        return raid.why_not(self.cp, army)

    def raid(self, army_id: str, target_fid: str,
             seed: Optional[int] = None) -> Tuple[bool, dict]:
        """
        派轻骑去劫敌方粮道。

        为什么它和攻城是并列的两个命令、而不是战斗的一种：
          攻城要的是兵，劫粮要的是"他后方有没有人看着粮车"。
          同一支三万人，攻城是硬碰硬，劫粮是绕过去烧 —— 判据完全不同。
        代价写死在 raid.py 里：劫完必须收兵，这回合不能再攻城。
        """
        army = self.cp.armies.get(army_id)
        if army is None:
            return False, {"error": "没有这支部队"}
        if not self.can_command(army.faction_id):
            return False, {"error": f"{army.name} 非你所部，不能调度"}
        rng = random.Random(seed) if seed is not None else None
        return raid.raid(self.cp, army_id, target_fid, rng=rng)

    # ---------------- 出兵的完整条件 ----------------
    def gate_reason(self, city_id: str) -> Optional[str]:
        """
        "隐秘要地"：有些城不是兵力够就能打的，得先知道它的虚实。

        为什么必须有这一条（这是第 6 步自检暴露出来的漏洞）：
          乌巢是袁绍屯粮之所，但《三国志》里曹操本来不知道粮在哪，
          是许攸来降才点明。如果允许第一回合直接发兵去打乌巢，
          玩家凭兵力就能绕过"听许攸"这个决策，六个决策点就白设了，
          所谓"史实约束"也变成了一句空话。
          所以规则写进数据（rules.隐秘要地），而不是写死在代码里。
        """
        gate = (self.cp.rules.get("隐秘要地") or {}).get(city_id)
        if not gate:
            return None
        need = gate.get("flag", "")
        if need and not story.has_flag(self.cp, need):
            c = self.cp.cities.get(city_id)
            return gate.get("why") or f"{c.name if c else city_id} 虚实未明，不可轻进"
        return None

    def can_attack(self, army_id: str, city_id: str) -> Tuple[bool, str]:
        """界面点城、以及 attack() 内部共用的唯一判定，避免两边口径不一。"""
        cp = self.cp
        army = cp.armies.get(army_id)
        city = cp.cities.get(city_id)
        if army is None:
            return False, "没有这支部队"
        if city is None:
            return False, "没有这座城"
        if not self.can_command(army.faction_id):
            return False, f"{army.name} 非你所部，不能调度"

        # 换了个位置，第一旬先安营。
        #
        # 为什么只卡镜像视角、不卡正史视角：
        #   正史视角的第一旬本来就有一个"你接手的这个局面"要决断，
        #   玩家的注意力在剧情上，没人第一旬就去撞城；加这条等于给老玩家
        #   平白添一次"为什么点不动"。而换到对面去执（孙权十万、袁绍十三万），
        #   兵力一眼就看得出能碾过去，玩家会立刻连点三支部队攻城，
        #   一回合结束 —— 这一仗的另一面还没展开，就已经打完了。
        #   卡一旬，是让"换个位置看同一场仗"这件事真的有机会发生。
        base = str(cp.rules.get("剧本势力") or "")
        canon = (not base) or cp.same_bloc(self.player, base)
        if not canon and cp.turn <= int(cp.rules.get("镜像整备", 1)):
            return False, str(cp.rules.get("镜像整备注")
                              or "大军初至，营垒未立，须先安顿一旬再言攻城")

        if city.faction_id == army.faction_id:
            return False, f"{city.name} 本就是我方城池"
        if army.state is not ArmyState.MARCH:
            return False, f"{army.name} 现处于「{army.state.value}」，须先改为「发兵」"
        why = self.gate_reason(city_id)
        if why:
            return False, why
        return battle.can_reach(cp, army, city_id)

    def reach_cities(self, army_id: str) -> List[str]:
        """本回合真能打的敌城（已被"隐秘要地"过滤，界面画箭头用这个）。"""
        army = self.cp.armies.get(army_id)
        if army is None or army.state is not ArmyState.MARCH:
            return []
        out = []
        for cid in battle.reachable_cities(self.cp, army):
            if self.can_attack(army_id, cid)[0]:
                out.append(cid)
        return out

    def begin_turn(self) -> dict:
        """
        结束回合的第一步：**只掷不落地**，把这一旬的天时先报给玩家。

        为什么要拆成两步：
          原先事件是在 next_turn 里头掷完就扣兵扣粮，然后一句红字塞进结算面板。
          玩家看到"营中疫病，病殁 3,000 人"时人已经没了，既不知道什么时候发生的，
          也没有任何插手的余地 —— 那不叫突发事件，叫事后通知。
          现在先弹「突发事件」窗，说清楚"将要有疫病、落在谁头上、大概折多少人"，
          玩家按一下「继续」，才真正结算。同一件事，从"被通知"变成"被预警"。

        这个方法保证只读：不碰兵、不碰粮、不碰天气（见 events.plan 的自检）。
        所以玩家在弹窗上停留、关掉、重开，都不会留下半截状态。
        """
        if self.is_over:
            return {"events": [], "alert": [], "over": True}
        plans = events.plan(self.cp)
        # 斥候情报不算"突发"：它是好消息，还带一个下回合的加成，
        # 既不需要玩家决策、也没有损失要承担。为它弹一次窗，
        # 只是把"你要按两下才能继续"塞进每一旬。它照样会写进战报。
        alert = [p for p in plans if p.get("id") != "scout"]
        return {"events": plans, "alert": alert}

    def next_turn(self, plans: Optional[List[dict]] = None) -> dict:
        """
        推进一个回合，返回这一回合发生了什么。

        plans 是界面从 begin_turn 拿到的预警单。传进来就照单执行；
        不传（自检、批量模拟）就自己掷一次 —— 保证旧调用方式仍然能用。
        """
        cp = self.cp
        if self.is_over:
            return {"error": "战役已结束", "winner": self.winner, "reason": self.reason}

        played = cp.turn

        # ① 未决断的节点作废
        missed = story.mark_missed(cp)

        # ①.5 敌军（与盟友）行动
        # 位置不能挪：这一步改的是"谁去打哪座城""谁收兵谁屯田"，
        # 而这些必须在 settle 之前生效 —— 你做出的决断也是在结算前生效的，
        # 两边用同一条时间线，否则 AI 这一旬的行动要下回合才应验，
        # 玩家会看到"敌军明明发了兵，却站着不动"。
        ai_log = aimod.act(cp)

        # ② 结算
        msgs = settle(cp)

        # ③ 随机事件（照预警单执行；没给就现掷）
        evs = events.apply(cp, plans if plans is not None else events.plan(cp))

        # ④ 胜负
        winner, reason = check_victory(cp)
        if winner:
            self.winner, self.reason = winner, reason
        elif cp.turn < cp.max_turn:
            cp.turn += 1

        # ⑤ 下一回合的剧情
        due = story.pending_beats(cp)

        rep = {
            "turn": played,
            "missed": missed,
            "ai": ai_log,
            "log": msgs,
            "events": evs,
            # 预警单原样带回去：界面要靠它知道"刚才预演的那几条"分别是哪一类事件，
            # 好播对应的音效（疫病、劫粮、风向各不一样）。文字不好反查。 
            "event_plans": list(plans or []),
            "winner": self.winner,
            "reason": self.reason,
            "beats": [b["id"] for b in due],
            "over": self.is_over,
        }
        self.last = rep
        return rep

    # ---------------- 给界面的一份快照 ----------------
    def snapshot(self) -> dict:
        """
        界面要显示的一切，一次取全。

        为什么不让界面自己到处读 cp：
        pygame 每帧都要重画，如果每帧都遍历三张表算派生数据（总兵力、平均士气），
        会明显掉帧。这里集中算一次，界面只管画。
        """
        cp = self.cp
        b = self.beat
        factions = []
        for fid, f in cp.factions.items():
            sup = cp.supply_of(fid)
            arms = cp.armies_of(fid)
            factions.append({
                "id": fid,
                "name": f.name,
                "color": f.color,
                "troops": cp.total_troops(fid),
                "effective": cp.effective_troops(fid),
                "power": round(cp.faction_power(fid), 1),
                "cities": len(cp.cities_of(fid)),
                "route": round(sup.route, 2),
                "stock": sup.stock,
                "morale": round(sum(a.morale for a in arms) / len(arms)) if arms else 0,
                "is_player": fid == self.player,
                # 同盟：与小势力各自成账，但界面要让玩家一眼看出"这是自己人"。
                # 没有这个标记，赤壁的刘备会被当成第三方敌人来看待。
                "is_ally": (fid != self.player
                            and cp.bloc_of(fid) == cp.bloc_of(self.player)),
            })

        return {
            "campaign": cp.name,
            "year": cp.year,
            "turn": cp.turn,
            "max_turn": cp.max_turn,
            "weather": cp.weather,
            "terrain": cp.terrain,
            "player": self.player,
            "player_name": (cp.factions[self.player].name
                            if self.player in cp.factions else ""),
            # 执方难度：顶栏要显示"玩家执袁绍 · 易"。
            # 放在这里算一次，而不是让界面自己读 rules.可扮演 ——
            # 界面已经拿了 snap，不该再知道剧本的字段长什么样。
            "difficulty": scenmod.difficulty_of(cp, self.player),
            "factions": factions,
            "over": self.is_over,
            "winner": self.winner,
            "reason": self.reason,
            "has_intel": self.has_intel(),
            "beat": None if b is None else {
                "id": b["id"],
                "title": b.get("title", ""),
                "text": b.get("text", ""),
                "options": story.option_view(cp, b, with_history=False),
            },
            "armies": [{
                "id": a.id, "name": a.name, "faction": a.faction_id,
                "faction_name": (cp.factions[a.faction_id].name
                                 if a.faction_id in cp.factions else a.faction_id),
                "troops": a.troops, "morale": a.morale, "fatigue": a.fatigue,
                "state": a.state.value,
                "location": cp.cities[a.location].name if a.location in cp.cities else "野地",
                "location_id": a.location,
                "can_move": a.can_move,
                # 能不能指挥 —— 界面据此决定这一行是给按钮还是只给看。
                # 判断只在这里做一次：界面自己再去比 faction_id 和 player，
                # 迟早会出现"这边允许点、那边不许点"的不一致。
                "mine": self.can_command(a.faction_id),
                "ally": (a.faction_id != self.player
                         and cp.same_bloc(a.faction_id, self.player)),
                "garrison": aimod.is_garrison(cp, a),
            } for a in cp.armies.values() if a.troops > 0],
            "cities": [{
                "id": c.id, "name": c.name, "owner": c.faction_id,
                "x": c.x, "y": c.y, "wall": c.wall, "store": c.store,
                # 地形与"是否水城"只给界面用：城池要按关/水/原画成不同的样子，
                # 部队站在水上还是关口，玩家得看得出来。规则仍走 battle.terrain_of。
                "terrain": c.terrain, "water": c.water,
            } for c in cp.cities.values()],
            "log": cp.log[-12:],
        }


# ============================================================
# 自检：三条路线各走一遍，验证"自由度 + 史实约束"成立
# 用法：python -m core.game
# ============================================================
def _run(title: str, policy, seed: int = 0, quiet: bool = False) -> dict:
    """
    按某个策略把官渡打完。policy(session, beat) 返回要选的选项 id 或 None。

    这个函数就是"玩家"的替身：同样的引擎，换一个策略就走出不同的历史。
    """
    from core.scenario import load

    cp = load("guandu.json")
    s = GameSession(cp)
    path: List[str] = []

    if not quiet:
        print(f"\n=== {title} ===")

    guard = 0
    while not s.is_over and guard < 40:
        guard += 1
        b = s.beat
        if b is not None:
            oid = policy(s, b)
            if oid:
                ok, res = s.choose(oid)
                if ok:
                    path.append(f"{b['title']}={res['label']}")
                    if not quiet:
                        print(f"  第{s.cp.turn}回合【{b['title']}】{res['label']}"
                              f"{'' if res['historical'] else '  ← 史书未载'}")
                        for e in res["effects"]:
                            print(f"      · {e}")
                else:
                    if not quiet:
                        print(f"  第{s.cp.turn}回合【{b['title']}】{oid} 不可选：{res['error']}")

        rep = s.next_turn()
        if not quiet:
            for m in rep["log"]:
                if any(k in m for k in ("溃散", "逃散", "散尽")):
                    print(f"      第{rep['turn']}回合 ! {m}")
            for m in rep["events"]:
                print(f"      第{rep['turn']}回合 ~ {m}")

    if not quiet:
        print(f"\n  结局：{s.reason}")
        for fid, f in cp.factions.items():
            sup = cp.supply_of(fid)
            print(f"    {f.name}：有效兵力 {cp.effective_troops(fid):>7,} | "
                  f"粮道 {sup.route:.0%} | 仓储 {sup.stock:>4} | 城池 {len(cp.cities_of(fid))}")
    return {"session": s, "path": path}


def _policy_historical(s: GameSession, b: dict) -> Optional[str]:
    """史实策略：能选史实选项就选史实选项。"""
    opts = s.options()
    hist = next((o for o in opts if o["historical"] and o["available"]), None)
    if hist:
        return hist["id"]
    alt = next((o for o in opts if o["available"]), None)
    return alt["id"] if alt else None


def _policy_deviate(s: GameSession, b: dict) -> Optional[str]:
    """偏离策略：专挑史书没写的那条路。"""
    opts = s.options()
    alt = next((o for o in opts if not o["historical"] and o["available"]), None)
    if alt:
        return alt["id"]
    hist = next((o for o in opts if o["available"]), None)
    return hist["id"] if hist else None


def _policy_passive(s: GameSession, b: dict) -> Optional[str]:
    """无为策略：什么都不决断，让回合自己往前推。"""
    return None


if __name__ == "__main__":
    print("=" * 62)
    print("官渡之战：同一套引擎，三种走法")
    print("一回合 = 10 天，上限 12 回合。玩家执曹操。")
    print("=" * 62)

    a = _run("路线一：全按史书走（★ 选项）", _policy_historical)
    b = _run("路线二：另辟之途（专挑非史实选项）", _policy_deviate)
    c = _run("路线三：不作任何决断（只看粮草自己怎么走）", _policy_passive)

    print("\n" + "=" * 62)
    print("对照结论")
    print("=" * 62)
    for name, r in (("史实路线", a), ("偏离路线", b), ("无为路线", c)):
        s = r["session"]
        w = s.cp.factions[s.winner].name if s.winner else "未分胜负"
        print(f"  {name}：{w} —— {s.reason}")

    print("\n  史实路线是唯一能赢的走法；另外两条都会输，")
    print("  但输法不同（偏离丢城、无为被兵力碾过）——过程必须不同，结局可以相同。")

    # ---- 约束验证：史实选项不是白给的 ----
    print("\n" + "=" * 62)
    print("约束验证：不发兵，就烧不了乌巢")
    print("=" * 62)
    from core.scenario import load

    cp = load("guandu.json")
    s = GameSession(cp)
    cp.turn = 6
    # 注意这里必须指定 beat_id：pending_beat 永远只给"最早的那个"未决断节点，
    # 而我在测试里跳过了前四个节点，所以默认 beat 还停在白马之围。
    s.choose("believe", "xuyou")           # 听许攸之言，中军自动转发兵
    print(f"  听了许攸之后，曹操中军状态：{cp.armies['cao_main'].state.value}")
    cp.turn = 7
    night = next(b for b in story.beats(cp) if b["id"] == "wuchao_night")
    v = {o["id"]: o for o in story.option_view(cp, night)}
    print(f"  此时「纵火焚粮」可选：{v['burn']['available']}")

    # 玩家自己把中军撤回防守（想省粮），结果史实选项就点不了了
    s.set_state("cao_main", "防守")
    v = {o["id"]: o for o in story.option_view(cp, night)}
    print(f"  改成防守之后可选：{v['burn']['available']}")
    if not v["burn"]["available"]:
        print(f"  原因：{v['burn']['why']}")
    ok, res = s.choose("burn", "wuchao_night")
    print(f"  强行点它：{res.get('error') or res.get('label')}")
    print("\n  这就是'不颠倒史实'的落地方式：不是禁止，而是让史实选项需要条件。")
    print("\n会话层可用 [OK]")
