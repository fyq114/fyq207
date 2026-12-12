"""
通关评分：把"这一局打得怎么样"折成一个分数。

为什么不是"赢了 100、输了 0"：
  官渡的史实结局是曹操赢，如果只看胜负，那这一局就只有两个结果，
  玩家试不同走法、不同取舍全都没有意义 —— 那还做什么自由度。
  真正该被量的是**过程**：你有没有按史书的判断走、兵马粮草还剩多少、
  该决断的时候有没有躲开。

五项，加起来 100，每一项都能单独说出来"为什么扣你分"：

    胜局  40   赢没赢
    循史  25   决断与史书一致的比例
    决断  10   该决断的时候有没有逃（"不决"每次扣 4）
    兵员  15   结束时有效兵力 / 开局兵力
    后勤  10   粮道通畅度 60% + 后方仓储 40%

为什么"循史"只占 25 而不是 60：
  这是一款让玩家自己判断的游戏，不是背课文的游戏。
  循史给分，是因为它通常也是这一仗的最优解；但它不该压过"打赢"本身。
  另辟蹊径打赢了，会拿 40+一部分循史分，落在 B~A —— 这是对的。

为什么分母是"已经到过的决断"，不是剧本里全部决断：
  第 9 回合就结束的战役，没走到第 12 回合的节点，
  那些节点根本不存在的错，不该算成"你没做对"。
"""

from __future__ import annotations

GRADES = ((90, "S"), (80, "A"), (70, "B"), (60, "C"), (0, "D"))

# 五项默认权重，加起来 100。
# 有些战役的史书结局本身就是败亡（街亭、五丈原），照史书走必然拿不到"胜局"那 40 分，
# 于是 90 分的 S 永远够不着 —— 玩家会以为满分不存在。这样的战役在 rules 里写
# "评分": {"胜局": 52, "循史": 8, ...} 覆盖即可，默认值一分不动。
WEIGHTS = {"胜局": 40, "循史": 25, "决断": 10, "兵员": 15, "后勤": 10}

COMMENTS = {
    "S": "史书怎么写，你就怎么打，兵马粮草也没多损耗一分。",
    "A": "大体循史，结局与史书一致；个别决断走了自己的路。",
    "B": "赢下来了，但过程与史书出入不小，代价也更重。",
    "C": "勉强收场：多处决断与史书相左，或者干脆避开不决。",
    "D": "这一局没能撑住 —— 胜负往往不在阵前，在粮道与时机。",
}

# 执的是史书里输了的那一方时，上面五句全部作废。
# 为什么必须分开写：对袁绍、马超、孙权（合肥）、刘备（夷陵）来说，
# "史书怎么写你就怎么打"正是败亡的原因。这时候还夸他"循史"，等于
# 把一场重蹈覆辙说成了满分操作 —— 玩家会觉得评分坏了，而不是自己输了。
MIRROR_COMMENTS = {
    "S": "你替这一方走出了史书没有的那条路，而且走成了。",
    "A": "大体翻出了新局，只在个别处仍照着旧路。",
    "B": "赢了，但代价与史书相差不大 —— 你只是把同一场仗又打了一遍。",
    "C": "多处仍在重蹈覆辙：史书在这一处怎么输，你也怎么输。",
    "D": "这一局几乎是把史书抄了一遍 —— 而史书对这一方并不客气。",
}


def grade_of(score: int) -> str:
    for line, g in GRADES:
        if score >= line:
            return g
    return "D"


def _goal_of(cp, pid: str):
    """
    这一方在这一仗里要的是哪几座城。剧本没写就返回 None（按引擎的总胜者判）。

    为什么需要它：襄樊是个三方局 —— 关羽围樊城、曹操守樊城、孙权盯着江陵。
    史书上三家各有所得：曹操解了围，孙权拿走荆州，关羽亡。可引擎只有一个
    "总胜者"，期满按实力值比出来的多半是孙权。于是执曹操照史书走完，
    "胜局"被判 0：玩家明明守住了樊城，结算说他输了。这比扣分更伤人。
    所以这种战役在 rules.胜局目标 里把三家的目标分别写下来，各判各的。
    """
    for item in (cp.rules.get("胜局目标") or []):
        if str(item.get("faction")) == pid:
            cities = [c for c in (item.get("cities") or []) if c in cp.cities]
            return (cities, str(item.get("note") or "")) if cities else None
    return None


def _goal_met(cp, pid: str, cities) -> bool:
    return all(cp.cities[c].faction_id and cp.same_bloc(cp.cities[c].faction_id, pid)
               for c in cities)


def evaluate(sess) -> dict:
    """算一场已结束战役的成绩。sess 是 GameSession。"""
    cp = sess.cp
    pid = sess.player
    base = cp.baseline or {}
    W = dict(WEIGHTS)
    for k, v in (cp.rules.get("评分") or {}).items():
        if k in W:
            W[k] = int(v)
    rv = sess.review()
    # 你执的是不是剧本原稿的那一方。
    # 是 —— "循史"是加分项（史书那条路通常也是这一仗的最优解）。
    # 不是 —— 史书对这一方多半不客气（袁绍、马超、孙权、刘备、马谡），
    #        照抄史书就是重蹈覆辙，这一项要反过来算。
    base_pid = str(cp.rules.get("剧本势力") or pid)
    canonical = cp.same_bloc(pid, base_pid)
    # 不是每一方在史书里都输：襄樊的曹操守住了，街亭的张郃赢了，
    # 灭蜀的钟会也赢了。对他们来说，"照史书走"仍是正解。
    # 只有执"史书里输了的那一方"，循史才要反过来算。
    fate = ""
    for r in (cp.rules.get("可扮演") or []):
        if str(r.get("faction")) == pid:
            fate = str(r.get("fate") or "")
            break
    reversal = (not canonical) and (fate == "败")

    known = [r for r in rv if not r.get("future")]
    faithful = sum(1 for r in known if r.get("faithful") and not r.get("missed"))
    missed = sum(1 for r in known if r.get("missed"))
    deviated = len(known) - faithful - missed

    items = []

    # ① 胜局
    # 按阵营判，不按"胜利方 id 是不是你"。赤壁赢了是"孙刘联军胜"，
    # 内部记的可能是刘备那一家；写死 == pid 会让玩家赢了却拿 0 分。
    won = bool(sess.winner) and cp.same_bloc(sess.winner, pid)
    note1 = "你赢了" if won else (sess.reason or "未分胜负")
    goal = _goal_of(cp, pid)
    if goal is not None:
        cities, goal_note = goal
        won = _goal_met(cp, pid, cities)
        names = "、".join(cp.cities[c].name for c in cities)
        note1 = (f"{goal_note or names + '在手'}（{names}）" if won
                 else f"目标未达成：{names}不在手")
    items.append({
        "name": "胜局", "max": W["胜局"], "got": W["胜局"] if won else 0,
        "note": note1,
    })

    # ② 循史 / 避覆辙
    if known:
        if reversal:
            # 反过来算：越像史书，越接近史书给这一方的结局。
            got2 = int(round(W["循史"] * (1 - faithful / len(known))))
            note2 = f"照史书走了 {faithful}/{len(known)} 处"
        else:
            got2 = int(round(W["循史"] * faithful / len(known)))
            note2 = f"{faithful}/{len(known)} 处与史书同"
    else:
        got2, note2 = W["循史"], "无决断可比"
    items.append({"name": "避覆辙" if reversal else "循史",
                  "max": W["循史"], "got": got2, "note": note2})

    # ③ 决断（逃了几次）
    got3 = max(0, W["决断"] - missed * 4)
    items.append({
        "name": "决断", "max": W["决断"], "got": got3,
        "note": "每处都作了决断" if not missed else f"有 {missed} 处未决（避而不答）",
    })

    # ④ 兵员保存
    bt = (base.get("troops") or {}).get(pid)
    now = cp.effective_troops(pid)
    if bt:
        keep = min(1.0, now / bt)
        if now > bt:
            # 战后征兵、缴获都会让兵力超过开局。这时候还写"100%"很怪，
            # 直接说清楚：比开局还多。分数照样封顶，不然打一场仗能刷分。
            note4 = f"余 {now:,} · 较开局有增"
        elif now == bt:
            # 一兵未损也是可能的（赤壁）——写成"有增"就成了错话
            note4 = f"余 {now:,} · 与开局相当"
        else:
            note4 = f"余 {now:,} / 开局 {bt:,}（{keep:.0%}）"
    else:
        keep, note4 = 1.0, f"余 {now:,}（无开局基准，按满分计）"
    items.append({"name": "兵员", "max": W["兵员"],
                  "got": int(round(W["兵员"] * keep)), "note": note4})

    # ⑤ 后勤
    #
    # 仓储这里**不跟开局比**。开局一千二百石，打十二回合必然只剩几十石，
    # 跟开局比等于每个玩家固定扣 4 分，这一项就没有区分度了。
    # 改成"余粮够不够再撑两个回合" —— 玩家的直觉也是这样：
    # 手里还有粮就是过关，断粮才是出事。
    sup = cp.supply_of(pid)
    br = (base.get("route") or {}).get(pid)
    rk = min(1.0, sup.route / br) if br else 1.0

    from core.turn import army_need
    need = sum(army_need(a) for a in cp.armies_of(pid))
    if sup.stock <= 0:
        sk = 0.0
    elif need <= 0:
        sk = 1.0
    else:
        sk = min(1.0, sup.stock / (need * 2.0))
    items.append({
        "name": "后勤", "max": W["后勤"],
        "got": int(round(W["后勤"] * (0.6 * rk + 0.4 * sk))),
        "note": f"粮道 {sup.route:.0%} · 存粮 {sup.stock} 千石"
                + ("（已断粮）" if sup.stock <= 0 else ""),
    })

    score = sum(i["got"] for i in items)
    grade = grade_of(score)

    # 评级文案可以按战役覆盖。默认那五句是给"循史即最优"的战役写的，
    # 襄樊正好相反：史书的选择就是败亡的选择，照抄史书只能拿 D。
    # 这时还跟玩家说"这一局没能撑住"，等于把设计意图说成了操作失误。
    comment = ((cp.rules.get("评级注") or {}).get(grade)
               or (MIRROR_COMMENTS if reversal else COMMENTS).get(grade, ""))

    # 最短板给一句具体的话。只报数字的话，玩家知道分数但不知道下次该改哪儿。
    worst = min(items, key=lambda i: (i["got"] / i["max"]) if i["max"] else 0)
    tip = ""
    if worst["got"] < worst["max"] * 0.6:
        tip = f"最吃亏的是「{worst['name']}」：{worst['note']}"

    # 睁着的难度：只报不算。
    #
    # 为什么不乘进总分：那五个权重是全套自检的锚（官渡 99 S、街亭 36 D 这一整排），
    # 一旦按难度加权，所有历史成绩都不再可比，"这个改动有没有弄坏别的战役"
    # 就再也答不上来。而且难度本身是人对形势的判断 —— 拿一个判断去乘分数，
    # 等于把判断当成了事实。
    # 它在界面上的用处是**选题**：开局前告诉你这局有多硬，结算时告诉你
    # 这个分数是在什么难度下拿的。
    from core.scenario import difficulty_of

    diff = difficulty_of(cp, pid)

    return {
        "score": score,
        "grade": grade,
        "comment": comment,
        "tip": tip,
        "items": items,
        # 执方难度（易/中/难）与"难在哪"。同 core/scenario.difficulty_of，
        # 界面三处（准备界面、顶栏、结算）读的是同一份。
        "difficulty": diff["level"],
        "difficulty_note": diff["note"],
        "detail": {
            "won": won,
            "canonical": canonical,
            "reversal": reversal,
            "difficulty": diff["level"],
            "faithful": faithful,
            "deviated": deviated,
            "missed": missed,
            "known": len(known),
            "troops_keep": round(keep, 3),
            "route": round(sup.route, 3),
            "stock": sup.stock,
            "turn": cp.turn,
        },
    }


if __name__ == "__main__":
    from core.game import _policy_historical, _run, _policy_passive, _policy_deviate
    from core.game import GameSession
    from core.scenario import load

    print("=" * 66)
    print("同一场官渡，三种走法，三个分数")
    print("=" * 66)
    rows = []
    for name, pol in (("全循史书", _policy_historical),
                      ("专挑另途", _policy_deviate),
                      ("不作决断", _policy_passive)):
        s = _run(name, pol, quiet=True)["session"]
        ev = evaluate(s)
        rows.append((name, s, ev))
        print(f"\n【{name}】{ev['score']} 分 · {ev['grade']} 级 —— {ev['comment']}")
        for i in ev["items"]:
            print(f"    {i['name']:<4} {i['got']:>3}/{i['max']:<3} {i['note']}")
        if ev["tip"]:
            print(f"    {ev['tip']}")

    print("\n" + "-" * 66)
    ok = (rows[0][2]["score"] > rows[1][2]["score"] >= rows[2][2]["score"])
    print("满分级距：" + " > ".join(f"{n} {e['score']}" for n, _, e in rows)
          + ("   [OK]" if ok else "   [FAIL]"))
    print("评分可用 [OK]" if ok else "评分需要调整 [FAIL]")
