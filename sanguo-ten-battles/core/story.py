"""
剧本执行：把玩家的"选择"真正作用到数据上。

第 4 步只解决了"剧本长什么样"（JSON 数据），这一步解决"选下去会发生什么"。

三个概念必须分清，混在一起这个模块就写不清：
    script.beats   剧本     —— 所有"可能发生"的剧情，常量，从 JSON 来
    cp.story       流水账   —— "已经发生过什么"，存档必须存，否则读档会重演
    effects        效果     —— 选中某个选项时要改哪些数据，纯数据描述

为什么选项不写成 Python 函数：
    函数存不进存档。而"效果列表"是纯数据，于是存档、回放、校验三件事
    同时成立 —— 这也是为什么校验器能提前发现"效果指向了不存在的军队"。

────────────────────────────────────────────
自由度与史实的边界（这是本作的核心设计）
────────────────────────────────────────────
每个节点给你史书上的那个选项 + 1~2 个"另辟之途"。
    · 史实选项标 historical=true —— 但**只给引擎和复盘用，不给决断界面**
      （option_view(with_history=False) 直接不返回这个字段，
       玩家选择时看不到任何标记，打完由 story_review() 一次性揭晓）
    · 偏离选项照常执行，后果一样真实
    · 但**选项可以有前置条件**（requires）：条件不满足，史实选项也点不了
      例：没听许攸的、中军没发兵，就烧不了乌巢。
    这就是"不颠倒史实"的技术实现 —— 不是禁止你走别的路，
    而是让史实那条路本身需要你付出对应的条件。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from core.entities import Army, ArmyState, Campaign
from core.turn import force_rout, set_state

# 流水账里的三种前缀。为什么用前缀而不是加个 dict 字段：
# cp.story 是 List[str]，存档格式已经定了，加字段要改存档结构；
# 用 "beat:baima" 这种带前缀的字符串，老存档照样能读。
BEAT_DONE = "beat:"        # 已决断
BEAT_MISS = "miss:"        # 已错过（玩家没作决断）
CHOICE = "choice:"         # 选了哪个
FLAG = "flag:"             # 旗标（后续节点的前置条件）


# ============================================================
# 流水账读写
# ============================================================
def beats(cp: Campaign) -> List[dict]:
    """
    当前执方要面对的那一份剧本。

    三种情形，按顺序判：
      1. 执方在 script.mirror 里有自己的一份 —— 用那一份。
         这是"多角度"的主体：执袁绍，看到的是袁绍该做的决断，
         不是把曹操的决断摆到袁绍面前。
      2. 执方与剧本原势力同属一营（赤壁执刘备、灭蜀执钟会）——
         用主视角。盟军看到的是同一场仗，只是说话的人不同。
      3. 都给不出 —— 空。这一方没有任何"可以发生的剧情"，
         只剩调度与攻城。宁可空着，也不能把别人的决断硬塞给他。

    为什么判断要放在这里、而不是在界面里：
      pending_beats / choose / story_review / 评分，全都从 beats() 取节点。
      只要这里判对，上面四层的代码一行都不用改，也不可能出现
      "界面给你看袁绍的节点、评分却按曹操的节点算"这种两头不一致。
    """
    view = str(cp.rules.get("玩家势力") or "")
    base = str(cp.rules.get("剧本势力") or view)
    mirror = cp.script.get("mirror") or {}

    if view in mirror:
        return mirror[view]
    if base and view and cp.same_bloc(view, base):
        return cp.script.get("beats", [])
    bid = cp.bloc_of(view) if view else ""
    if bid in mirror:
        return mirror[bid]
    return []


def resolved_ids(cp: Campaign) -> set:
    return {s[len(BEAT_DONE):] for s in cp.story if s.startswith(BEAT_DONE)}


def missed_ids(cp: Campaign) -> set:
    return {s[len(BEAT_MISS):] for s in cp.story if s.startswith(BEAT_MISS)}


def choices(cp: Campaign) -> Dict[str, str]:
    """{节点id: 选项id}，已决断的才有。"""
    out: Dict[str, str] = {}
    for s in cp.story:
        if s.startswith(CHOICE):
            bid, _, oid = s[len(CHOICE):].partition("=")
            out[bid] = oid
    return out


def flags(cp: Campaign) -> set:
    return {s[len(FLAG):] for s in cp.story if s.startswith(FLAG)}


def has_flag(cp: Campaign, name: str) -> bool:
    return name in flags(cp)


def add_flag(cp: Campaign, name: str) -> None:
    if not has_flag(cp, name):
        cp.story.append(FLAG + name)


def _fname(cp: Campaign, fid: str) -> str:
    f = cp.factions.get(fid)
    return f.name if f else str(fid)


# ============================================================
# 触发规则
# ============================================================
def pending_beats(cp: Campaign) -> List[dict]:
    """
    当前可以决断的节点，按回合排序。

    条件是 turn <= cp.turn 而不是 == cp.turn：玩家上回合没决断的节点
    会一直挂着，不会因为过了回合数就凭空消失（消失比挂着更让人困惑）。
    真正"错过"发生在玩家选择推进回合的时候 —— 见 mark_missed()。
    """
    done = resolved_ids(cp) | missed_ids(cp)
    out = [b for b in beats(cp) if b["id"] not in done and b.get("turn", 1) <= cp.turn]
    return sorted(out, key=lambda b: (b.get("turn", 1), b.get("order", 0)))


def pending_beat(cp: Campaign) -> Optional[dict]:
    got = pending_beats(cp)
    return got[0] if got else None


def mark_missed(cp: Campaign) -> List[dict]:
    """
    玩家推进回合时，把还挂着的节点标记为"错过"，**不执行任何效果**。

    这里有一个反直觉但关键的设定：错过 ≠ 按史书自走。
    如果自动替玩家选史实选项，那玩家什么都不做也能赢（官渡的史实结局就是曹操胜），
    整个"操控战役"的玩法就作废了。
    正确的模型是：剧情是"你介入历史的机会"，你不介入，这件事就没有发生
    —— 袁绍不会自己烧掉自己的粮仓。代价就是 12 回合后你被兵力碾过去。

    这就是第 4 步发现"不干预就赢"之后定的规则，现在落实成代码。
    """
    out: List[dict] = []
    for b in pending_beats(cp):
        ok, _ = mark_missed_one(cp, b["id"])
        if ok:
            out.append({"beat": b["id"], "title": b["title"], "missed": True})
    return out


def mark_missed_one(cp: Campaign, beat_id: str) -> Tuple[bool, str]:
    """
    只作废一个节点（界面的"不决"按钮走这里）。

    为什么界面强制弹窗之后，还必须留这个出口：
      强制弹窗 = 不作决断就不能结束回合。如果只许"选一个选项"、
      不许"明确放弃"，那玩家永远不可能错过任何一个节点，
      "不介入 → 12 回合后被兵力碾过"这条路在游戏里根本走不到，
      上一步辛苦定下的规则就白定了。
      所以"不决"必须是玩家主动做出来的一个决定，而不是被动漏掉。
    """
    b = next((x for x in beats(cp) if x["id"] == beat_id), None)
    if b is None:
        return False, f"剧本里没有节点 {beat_id}"
    if beat_id in resolved_ids(cp) or beat_id in missed_ids(cp):
        return False, f"「{b.get('title', beat_id)}」已经了结"
    cp.story.append(BEAT_MISS + beat_id)
    cp.log_line(f"【{b.get('title', beat_id)}】你未作决断，此事遂废")
    return True, f"「{b.get('title', beat_id)}」遂废"


# ============================================================
# 前置条件：史实选项不是白给的
# ============================================================
def check_requires(cp: Campaign, opt: dict) -> Tuple[bool, str]:
    """
    判断一个选项当前是否可选。返回 (可选?, 不可选的原因)。

    支持的 conditions（都在 JSON 的 requires 里写，不写死）：
        flag       需要某个旗标
        not_flag   有这个旗标反而不可选（"守北原"只在没占北原时才有意义）
        all_flags  一串旗标齐了才可点（三步锁）
        any_flags  至少有一个
        march      某支部队必须处于"发兵"状态
        troops_min 某支部队兵力不少于 N
        weather    当前天气/风向必须是其中之一（赤壁的"只欠东风"就靠这一条）
        reach      某支部队能在一回合内抵达某城
        why        不可选时给玩家看的一句话（不给就用默认文案）
    """
    req = opt.get("requires") or {}
    if not req:
        return True, ""

    why = req.get("why") or "条件未具备"

    f = req.get("flag")
    if f and not has_flag(cp, f):
        return False, why

    # 反过来的一档：有这个旗标反而不能点。
    # 五丈原的北原：占了道口才谈得上"守道口"，没占的时候那个选项必须灰着，
    # 否则玩家会看到"守住一个不在自己手里的地方"这种句子。
    f = req.get("not_flag")
    if f and has_flag(cp, f):
        return False, why

    # 一串旗标齐了才可点。三步锁（屯田 / 断陇道 / 东线）缺一环就不该亮 ——
    # 这是整场战役的轴，少一环还能点，轴就白设了。
    fs = req.get("all_flags")
    if fs:
        miss = [x for x in fs if not has_flag(cp, x)]
        if miss:
            return False, why

    # 至少一个。给"几条路走通一条"的场合用。
    fs = req.get("any_flags")
    if fs:
        if not any(has_flag(cp, x) for x in fs):
            return False, why

    # 风向：写成字符串就是一个，写成数组就是几个里任意一个。
    # 为什么要在数据层判、而不是在选项文案上写"须东南风"就算了：
    # 文案拦不住点击。风没起也点得下去，那就不是"借东风"，是"东风免费"。
    w = req.get("weather")
    if w:
        want = [str(w)] if isinstance(w, str) else [str(x) for x in w]
        if cp.weather not in want:
            return False, why

    aid = req.get("march")
    if aid:
        a = cp.armies.get(aid)
        if a is None or a.state is not ArmyState.MARCH:
            return False, why

    spec = req.get("troops_min")
    if spec:
        a = cp.armies.get(spec.get("army", ""))
        if a is None or a.troops < int(spec.get("value", 0)):
            return False, why

    spec = req.get("reach")
    if spec:
        from core.battle import can_reach        # 延迟导入，避免模块互相 import 时打结
        ok, _ = can_reach(cp, cp.armies.get(spec.get("army", "")), spec.get("city", ""))
        if not ok:
            return False, why

    return True, ""


def option_view(cp: Campaign, beat: dict, with_history: bool = True) -> List[dict]:
    """
    给界面用的选项列表：带上"能不能点"和原因。

    with_history=False 时**根本不返回 historical 字段**（第 7 步改的）。
    为什么要在数据层拿掉，而不是让界面"不去画"：
      只要字段还在快照里，任何一次改界面（加个图标、加个颜色、加个提示）
      都可能把它显示出来。玩家一旦看到星号，就不再判断局势，只会照着点，
      "了解这场战役"就退化成"抄一遍答案"。
      所以这一层就断掉：决断时界面拿不到任何史实标记，打完才由
      story_review() 一次性揭晓。
    """
    out = []
    for o in beat.get("options", []):
        ok, why = check_requires(cp, o)
        item = {
            "id": o["id"],
            "label": o["label"],
            "available": ok,
            "why": "" if ok else why,
        }
        if with_history:
            item["historical"] = bool(o.get("historical"))
        out.append(item)
    return out


# ============================================================
# 效果执行：唯一一批会改数据的地方
# ============================================================
def apply_effects(cp: Campaign, effects: List[dict]) -> List[str]:
    """
    执行一串效果，返回给人看的说明。**不写战报**，由调用方决定记不记。

    八种类型：
        morale   士气增减（写 faction 是全军，写 army 是单支）
        troops   单支军队兵力增减
        supply   势力后方仓储增减（千石）
        route    势力粮道通畅度增减（0~1）
        city     城池易主
        state    军队转状态（只有"溃散"是规则驱动，其余走 set_state 的白名单）
        move     部队移驻某城（剧情把人搬到谷口，之后怎么打交给引擎）
        store    城内粮仓增减（千石）
        flag     记一个旗标，供后续节点做前置条件
    """
    msgs: List[str] = []

    for ef in effects or []:
        t = ef.get("type")

        # ---------- 士气 ----------
        if t == "morale":
            # 两种写法：写 faction 就是全军，写 army 就只打这一支。
            # 为什么要有 army 这一档：街亭断的是山上的水，山下道口的王平有水喝。
            # 全村一起扣，王平那千人就会跟着 0 士气溃散 —— 而史书上他正是一千
            # 人鸣鼓自守、收散兵而还的那个。士气是"这一营人的胆"，不是势力的血条。
            d = int(ef.get("delta", 0))
            aid = ef.get("army")
            if aid:
                one = cp.armies.get(aid)
                if one is None:
                    continue
                targets, label = [one], one.name
            else:
                fid = ef.get("faction", "")
                fac = cp.factions.get(fid)
                if fac is None:
                    continue
                targets, label = list(cp.armies_of(fid)), f"{fac.name} 全军"
            hit = 0
            for a in targets:
                if a.state is ArmyState.ROUT:
                    continue
                a.morale = max(0, min(100, a.morale + d))
                hit += 1
                if a.morale == 0:
                    # 士气被压到 0 就该当场溃散，不能等下一回合结算。
                    # 否则玩家会看到"士气 0 但部队还能打"这种自相矛盾的画面。
                    force_rout(cp, a, "士气被压垮")
            msgs.append(f"{label} 士气 {d:+d}（{hit} 支部队）")

        # ---------- 兵力 ----------
        elif t == "troops":
            a = cp.armies.get(ef.get("army", ""))
            if a is None:
                continue
            d = int(ef.get("delta", 0))
            before = a.troops
            a.troops = max(0, a.troops + d)
            if d < 0:
                msgs.append(f"{a.name} 折损 {before - a.troops:,} 人（余 {a.troops:,}）")
            else:
                msgs.append(f"{a.name} 增兵 {a.troops - before:,} 人（共 {a.troops:,}）")
            if a.troops == 0:
                force_rout(cp, a, "全军覆没")

        # ---------- 仓储 ----------
        elif t == "supply":
            fid = ef.get("faction", "")
            if fid not in cp.factions:
                continue
            sup = cp.supply_of(fid)
            d = int(ef.get("delta", 0))
            before = sup.stock
            cap = sup.capacity if sup.capacity > 0 else 10 ** 9
            sup.stock = max(0, min(cap, sup.stock + d))
            msgs.append(f"{_fname(cp, fid)} 仓储 {before} -> {sup.stock} 千石")

        # ---------- 粮道 ----------
        elif t == "route":
            fid = ef.get("faction", "")
            if fid not in cp.factions:
                continue
            sup = cp.supply_of(fid)
            d = float(ef.get("delta", 0))
            before = sup.route
            sup.route = max(0.0, min(1.0, round(sup.route + d, 4)))
            msgs.append(f"{_fname(cp, fid)} 粮道 {before:.0%} -> {sup.route:.0%}")

        # ---------- 城池易主 ----------
        elif t == "city":
            cid = ef.get("city", "")
            new = ef.get("faction", "")
            c = cp.cities.get(cid)
            if c is None or new not in cp.factions:
                continue
            old = cp.set_city_owner(cid, new)
            if old:
                msgs.append(f"{c.name} 易主：{_fname(cp, old)} -> {_fname(cp, new)}")

        # ---------- 部队移驻 ----------
        # 为什么需要这一条：AI 只会打"本回合走得到"的城，不会千里行军。
        # 张郃从陈仓到街亭两百多里，引擎里他永远到不了谷口，于是地图上
        # 三十万人蹲在陈仓不动，战报里却说"张郃到了"——两张脸。
        # 剧情负责把他搬过去，到了以后怎么打，仍旧交给引擎。
        elif t == "move":
            a = cp.armies.get(ef.get("army", ""))
            cid = ef.get("city", "")
            if a is None or cid not in cp.cities:
                continue
            old_loc = a.location
            a.location = cid
            msgs.append(f"{a.name} 移驻{cp.cities[cid].name}"
                        + (f"（自{cp.cities[old_loc].name}）" if old_loc in cp.cities else ""))

        # ---------- 军队转状态 ----------
        elif t == "state":
            a = cp.armies.get(ef.get("army", ""))
            want = ef.get("state")
            if a is None or not want:
                continue
            try:
                st = ArmyState(want)
            except ValueError:
                continue
            if st is ArmyState.ROUT:
                # 主将阵亡这类"被规则打散"，绕过白名单
                force_rout(cp, a, ef.get("why", "主将阵亡"))
                msgs.append(f"{a.name} 溃散")
            else:
                ok, m = set_state(cp, a.id, st)
                if ok:
                    msgs.append(m)

        # ---------- 部队移驻 ----------
        # 第 8 步（街亭）补的：高翔在列柳城被破，残兵退回街亭。
        # 没有这一条，被攻破的部队只能"留在敌城里"——它既取不到粮，
        # 又会每回合被城里的敌人再打一遍，直到士气归零。
        # 剧情明明写着"退回街亭"，数据里人却还在列柳城，这种错不会崩，只会让人看不懂。
        elif t == "move":
            a = cp.armies.get(ef.get("army", ""))
            cid = ef.get("city", "")
            if a is None or cid not in cp.cities:
                continue
            a.location = cid
            msgs.append(f"{a.name} 移驻{cp.cities[cid].name}")

        # ---------- 城内粮仓 ----------
        elif t == "store":
            c = cp.cities.get(ef.get("city", ""))
            if c is None:
                continue
            d = int(ef.get("delta", 0))
            before = c.store
            c.store = max(0, c.store + d)
            msgs.append(f"{c.name} 城中粮 {before} -> {c.store} 千石")

        # ---------- 旗标 ----------
        elif t == "flag":
            name = ef.get("name")
            if name:
                add_flag(cp, name)

    return msgs


# ============================================================
# 决断
# ============================================================
def choose(cp: Campaign, beat_id: str, option_id: str) -> Tuple[bool, dict]:
    """
    执行一次决断。返回 (成功?, 结果说明)。

    校验顺序刻意这样排：节点存在 -> 没决断过 -> 回合已到 -> 选项存在 -> 前置条件。
    每一条都要拦，少拦一条就会出现"重复领奖励"或"提前跳剧情"这类问题。
    """
    beat = next((b for b in beats(cp) if b["id"] == beat_id), None)
    if beat is None:
        return False, {"error": f"剧本里没有节点 {beat_id}"}
    if beat_id in resolved_ids(cp):
        return False, {"error": f"「{beat['title']}」已经决断过了"}
    if beat_id in missed_ids(cp):
        return False, {"error": f"「{beat['title']}」已经错过，无法回头"}
    if beat.get("turn", 1) > cp.turn:
        return False, {"error": f"「{beat['title']}」要到第 {beat['turn']} 回合才会发生"}

    opt = next((o for o in beat.get("options", []) if o["id"] == option_id), None)
    if opt is None:
        return False, {"error": f"「{beat['title']}」没有选项 {option_id}"}

    ok, why = check_requires(cp, opt)
    if not ok:
        return False, {"error": why}

    msgs = apply_effects(cp, opt.get("effects", []))

    cp.story.append(BEAT_DONE + beat_id)
    cp.story.append(f"{CHOICE}{beat_id}={option_id}")
    cp.log_line(f"【{beat['title']}】{opt['label']}")
    for m in msgs:
        cp.log_line("  " + m)
    # 这里原来会记一句"史书未载此路，此为你另辟之途"。
    # 第 7 步去掉了：那句话等于当场告诉玩家"你选错了"，而这一作要的是
    # 玩家凭自己的判断走，打完再回头看史书怎么走。揭晓改到 story_review()。

    return True, {
        "beat": beat_id,
        "title": beat.get("title", ""),
        "option": option_id,
        "label": opt["label"],
        "reply": opt.get("reply", ""),
        "historical": bool(opt.get("historical")),
        "effects": msgs,
    }


def available_options(cp: Campaign, beat_id: Optional[str] = None) -> List[dict]:
    """给界面：当前节点有哪些选项、哪些能点。"""
    b = None
    if beat_id:
        b = next((x for x in beats(cp) if x["id"] == beat_id), None)
    if b is None:
        b = pending_beat(cp)
    return option_view(cp, b) if b else []


# ============================================================
# 史实对照：战役结束后才揭晓
# ============================================================
def story_review(cp: Campaign) -> List[dict]:
    """
    逐条对照"你怎么走的"和"史书怎么走的"。

    这是第 7 步的收尾设计：决断时不给任何提示，打完一次性摆出来。
    好处是两面的 ——
      · 玩的时候不看答案，靠局势判断（缺粮就守、兵多就打）
      · 打完能知道自己的判断和史实差在哪，这才是"了解这场战役"

    三种状态都算"未循史"，但含义不同，界面要分开说：
      faithful  与史书一致
      missed    没作决断，这件事没有发生
      future    还没到那个回合（提前结局，比如第 9 回合主力就溃了）
    """
    picked = choices(cp)
    done = resolved_ids(cp)
    miss = missed_ids(cp)
    out: List[dict] = []

    for b in beats(cp):
        hist = next((o for o in b.get("options", []) if o.get("historical")), None)
        b_id = b["id"]

        if b_id in miss:
            out.append({"title": b.get("title", b_id), "yours": "未作决断",
                        "history": hist["label"] if hist else "", "faithful": False,
                        "missed": True})
        elif b_id in done and b_id in picked:
            opt = next((o for o in b.get("options", []) if o["id"] == picked[b_id]), None)
            out.append({"title": b.get("title", b_id),
                        "yours": opt["label"] if opt else picked[b_id],
                        "history": hist["label"] if hist else "",
                        "faithful": bool(opt and opt.get("historical")),
                        "missed": False})
        else:
            out.append({"title": b.get("title", b_id), "yours": "未到时机",
                        "history": hist["label"] if hist else "", "faithful": False,
                        "missed": False, "future": True})
    return out


# ============================================================
# 自检：把官渡的六个节点全按史实走一遍，看数据往哪动
# 用法：python -m core.story
# ============================================================
if __name__ == "__main__":
    from core.scenario import load

    cp = load("guandu.json")
    print(f"=== 剧本执行自检：{cp.name} ===")
    print(f"节点 {len(beats(cp))} 个，回合上限 {cp.max_turn}\n")

    for b in beats(cp):
        cp.turn = b["turn"]               # 直接把时间拨到该节点，跳过粮食结算
        print(f"[第{b['turn']}回合] {b['title']}")
        print(f"  {b['text']}")
        for v in option_view(cp, b):
            mark = "★" if v["historical"] else "·"
            state = "可选" if v["available"] else f"不可选（{v['why']}）"
            print(f"    {mark} {v['label']}  [{state}]")

        hist = next((o for o in b["options"] if o.get("historical")), b["options"][0])
        ok, res = choose(cp, b["id"], hist["id"])
        if not ok:
            print(f"    -> 史实选项点不了：{res['error']}")
            other = next((o for o in b["options"] if o["id"] != hist["id"]), None)
            if other:
                ok, res = choose(cp, b["id"], other["id"])
                print(f"    -> 改选：{other['label']}")
        if ok:
            print(f"    -> {res['reply']}")
            for e in res["effects"]:
                print(f"       · {e}")
        print()

    print("--- 走完剧本后的局面 ---")
    for fid in cp.factions:
        sup = cp.supply_of(fid)
        print(f"{cp.factions[fid].name}：有效兵力 {cp.effective_troops(fid):>7,} | "
              f"粮道 {sup.route:.0%} | 仓储 {sup.stock} | 城池 {len(cp.cities_of(fid))}")
    print(f"\n旗标：{sorted(flags(cp))}")
    print(f"决断记录：{choices(cp)}")
    print("\n剧本执行链路可用 [OK]")
