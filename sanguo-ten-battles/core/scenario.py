"""
剧本加载：JSON 文件 -> Campaign 对象

为什么不把战役数据写在 Python 里：
  1. 改数值不该动代码（否则每次调平衡都要改 py 文件、还可能改错缩进）
  2. 剧本要能被非程序员编辑
  3. 存档只存"状态"，剧本存"规则"，两者分离才不会互相污染

加载器最重要的部分其实是 validate()：
  数据驱动游戏 90% 的崩溃不是代码写错，是数据指向了不存在的东西
  （军队驻在一个没定义的城、剧情节点排到回合上限之外）。
  这些错误不会在加载时报警，而是跑到第 7 回合才炸，极难查。
  所以宁可加载时多花 1ms 校验。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

from core.entities import Army, ArmyState, Campaign, City, Faction, Supply

# 项目根目录：core/scenario.py 的上两级就是 D:\sanguo
ROOT = Path(__file__).resolve().parent.parent
CAMPAIGN_DIR = ROOT / "data" / "campaigns"
INDEX = CAMPAIGN_DIR / "index.json"

# 执方难度：三档，从易到难。
#
# 为什么需要它：可选执方之后，同一场仗从不同位置看，赢面的量级完全不同 ——
# 官渡执曹操是三万五对十三万，执袁绍是十三万对三万五。两者拿同一个满分、
# 同一条评级，等于告诉玩家"这两件事一样难"，那是假的多角度。
#
# 为什么只分三档而不是给个百分数：难度是人对形势的判断，不是引擎算得出的量。
# 写"胜率 37%"会让玩家以为那是模拟出来的数，而它其实只是设计者的一句话。
# 三档足够让玩家在开局前做出"今天想硬一点还是松一点"的选择，也不假精确。
DIFFICULTIES = ("易", "中", "难")
# 由易到难的序，界面拿它排色、自检拿它比大小。
DIFFICULTY_RANK = {"易": 0, "中": 1, "难": 2}
DIFFICULTY_COLOR = {"易": "#5f9e7a", "中": "#c8a049", "难": "#b4534a"}


def load_index() -> List[dict]:
    """
    读十大战役目录（准备界面左栏那份清单）。

    为什么目录和剧本分开：
      index 只说"有哪些战役、叫什么、能不能玩"，剧本 JSON 说"这一仗怎么打"。
      加一场新战役 = 多一个 JSON + 在 index 里加一行，界面和代码都不用改。

    available 在这里会被"复核"一次：写了 true 但文件不存在，一律按 false 处理。
    否则准备界面会给玩家一个"可玩"的按钮，点下去才报找不到文件 ——
    这种错在发布时才暴露，最难受。
    """
    if not INDEX.exists():
        return []

    data = json.loads(INDEX.read_text(encoding="utf-8"))
    out: List[dict] = []
    for item in data.get("campaigns", []):
        meta = dict(item)
        f = (meta.get("file") or "").strip()
        meta["available"] = bool(meta.get("available")) and bool(f) and (CAMPAIGN_DIR / f).exists()
        out.append(meta)
    return out


def load(path) -> Campaign:
    """读一个剧本 JSON，返回 Campaign。"""
    p = Path(path)
    if not p.is_absolute():
        p = CAMPAIGN_DIR / p
    if not p.exists():
        raise FileNotFoundError(f"找不到剧本文件：{p}")

    data = json.loads(p.read_text(encoding="utf-8"))
    cp = Campaign.from_dict(data)

    # 记住"剧本原本写的是谁的视角"。
    # 为什么不能只留 玩家势力 一个键：这一作允许开局改执另一方，
    # 玩家势力会被覆盖成袁绍、马超、孙权，而剧本节点、评分文案、镜像剧本
    # 都得知道"原稿是从谁的眼睛写的"。少了这一条，执袁绍时 story.beats()
    # 会以为自己看的就是袁绍那一份，结果把曹操的决断摆到袁绍面前。
    cp.rules.setdefault("剧本势力", str(cp.rules.get("玩家势力", "")))

    # 回填两个索引：谁有哪些军队、谁有哪些城池。
    # 放在这里而不是要求 JSON 手写，是因为手写一定会漏（改了军队忘了改势力）。
    for f in cp.factions.values():
        f.army_ids = [a.id for a in cp.armies.values() if a.faction_id == f.id]
        f.city_ids = [c.id for c in cp.cities.values() if c.faction_id == f.id]

    errs = validate(cp)
    if errs:
        raise ValueError("剧本数据有问题：\n  - " + "\n  - ".join(errs))
    # 开局基准必须在载入时抓一次（评分的分母）。放在 load 里而不是 GameSession 里，
    # 是因为"开局"这件事由剧本决定，与谁在玩、存不存档无关。
    cp.capture_baseline()
    return cp


def roles(cp: Campaign) -> List[dict]:
    """
    这一战能执哪几方，以及每一方站在什么位置。

    为什么不让界面自己遍历 cp.factions 列一遍：
      三方战役（潼关、襄樊、灭蜀）里，韩遂、孙权、钟会都是配角 ——
      让它们可选是"多角度"的一部分，但界面上必须说清"你执的是配角"，
      否则玩家选了钟会十二万，会以为自己是主角，打完却发现功劳簿上写的是邓艾。
      而"攻/守"这种定位更不能让界面按兵力去猜：合肥的张辽七千人守十万，
      按人数猜会把他判成守方（对），官渡的袁绍十三万却被史书按住不攻（错）。

    数据写在 rules.可扮演 里；没写就退回"每一家都能选"，
    这样新剧本不加这一段也能开局，只是说明文字少一些。
    """
    base = str(cp.rules.get("剧本势力") or cp.rules.get("玩家势力") or "")
    declared = cp.rules.get("可扮演")
    out: List[dict] = []

    if isinstance(declared, list) and declared:
        for item in declared:
            if not isinstance(item, dict):
                continue
            f = cp.factions.get(str(item.get("faction") or ""))
            if f is not None:
                out.append(_role(cp, f, base, item))

    if not out:
        for f in cp.factions.values():
            out.append(_role(cp, f, base, {}))

    # 正史视角排第一 —— 界面默认停在它上面，玩家想换才去点别人。
    # 排序键先看 base 再看 canonical：灭蜀里钟会（canonical）兵力是邓艾的五倍，
    # 只按 canonical + 兵力排，第一格会变成钟会。
    out.sort(key=lambda r: (not r["base"], not r["canonical"], -r["troops"]))
    return out


def _role(cp: Campaign, f: Faction, base: str, item: dict) -> dict:
    allies = [cp.factions[m].name for m in cp.bloc_members(f.id)
              if m != f.id and m in cp.factions]
    stance = str(item.get("stance") or "")
    level, why = _difficulty(cp, f, stance, item)
    return {
        "faction": f.id,
        "name": str(item.get("name") or f.name),
        "color": f.color,
        "ruler": f.ruler,
        # 攻 / 守 / 援。剧情上的位置，不是兵力多寡。
        "stance": stance,
        # 胜负：这一方在史书里最后是赢是输。
        # 为什么评分要用它：执袁绍（史书输）照抄史书是重蹈覆辙，
        # 执赤壁的曹操（史书输）也一样；可执襄樊的曹操、街亭的张郃（史书赢），
        # 照史书走恰恰是正解 —— 不能一刀切地说"镜像视角循史就扣分"。
        "fate": str(item.get("fate") or "败"),
        # 一句话：这一方眼里这仗是什么样子。开局前给玩家换个视角看同一件事。
        "brief": str(item.get("brief") or ""),
        # 通关难度：易 / 中 / 难，以及一句"难在哪"。
        # 这一项不参与算分（见 core/score.py 的说明），它是给玩家选题用的：
        # 同一个官渡，执曹操是硬仗，执袁绍是顺风局，先选难度再选立场。
        "difficulty": level,
        "difficulty_note": why,
        "troops": cp.effective_troops(f.id),
        "cities": len(cp.cities_of(f.id)),
        "allies": allies,
        # 阵营 id：界面靠它判"这个可选方跟我是不是一边的"。
        # 用名字比会踩坑（"孙刘联军"是阵营名，孙权是势力名，两者永远不等）。
        "bloc": cp.bloc_of(f.id),
        "canonical": bool(base) and cp.same_bloc(f.id, base),
        # 是不是剧本原稿那一方（"正史视角"）。
        # canonical 说的是"同一个阵营"—— 灭蜀的钟会和邓艾都是 canonical，
        # 而剧本原稿认的是邓艾。界面默认停在哪一方要用这个，不能用 canonical：
        # 按兵力排下来的第一个 canonical 是钟会的十二万，
        # 于是玩家什么都没点，开的就是钟会 —— 那不是"默认"，那是偷偷换人。
        "base": f.id == base,
    }


def _difficulty(cp: Campaign, f: Faction, stance: str, item: dict) -> tuple:
    """
    这一方的通关难度：写在 rules.可扮演.<fid>.难度 里的那个，外加一句"难在哪"。

    有写就用写的，没写按兵力粗估 —— 新剧本只写 faction/brief 也能开局，
    界面上不会出现一个空白的难度角标。
    """
    lv = str(item.get("难度") or "").strip()
    why = str(item.get("难由") or "").strip()
    if lv in DIFFICULTIES:
        return lv, why
    return _guess_difficulty(cp, f.id, stance), why


def _guess_difficulty(cp: Campaign, fid: str, stance: str) -> str:
    """
    没写难度时的兜底：只看兵力占比，并按攻守各设一条线。

    **这只是兜底，不是判断标准。** 真正的难度写在剧本里 —— 它要回答的是
    "当时谁更可能赢"，而这件事兵力推不出来：赤壁曹操二十二万是最多的一方，
    却是"中"（疫病、水战、新降之军）；襄樊孙权一万六是最少的一方，
    却是"易"（他要的江陵是空的）。所以这里的估算只用来防止界面出现空白角标，
    十场都有手写值（tools/check_roles.py 钉着"没有一方靠兜底"）。

    为什么攻守要分开：十则围之，五则攻之。兵力占比相同，攻城的一方要难得多 ——
    合肥的张辽七千对十万是守城，孙权的十万对七千是攻城，两边的难度不可能一样。
    同一个 0.5 的占比，落在"守"上是"中"，落在"攻"上已经偏"难"。
    """
    mine = cp.effective_troops(fid)
    foe = sum(cp.effective_troops(g) for g in cp.factions
              if not cp.same_bloc(g, fid))
    share = mine / (mine + foe) if (mine + foe) else 0.5
    easy_line, hard_line = (0.55, 0.35) if stance in ("守", "援") else (0.45, 0.25)
    if share >= easy_line:
        return "易"
    if share >= hard_line:
        return "中"
    return "难"


def difficulty_of(cp: Campaign, fid: str) -> dict:
    """
    某一方的难度与依据。

    为什么单独做一个入口：界面（准备界面角标、战场顶栏）、结算、自检
    都要读它。三处各算一遍，迟早有两处不一样 —— 而"难度"这种标注一旦
    界面说易、结算说难，玩家就再也不会信它了。
    """
    for it in (cp.rules.get("可扮演") or []):
        if str(it.get("faction")) == fid:
            f = cp.factions.get(fid)
            if f is None:
                break
            lv, why = _difficulty(cp, f, str(it.get("stance") or ""), it)
            return {"level": lv, "note": why,
                    "declared": str(it.get("难度") or "").strip() in DIFFICULTIES}
    f = cp.factions.get(fid)
    if f is None:
        return {"level": "", "note": "", "declared": False}
    return {"level": _guess_difficulty(cp, fid, ""), "note": "", "declared": False}


def validate(cp: Campaign) -> List[str]:
    """返回错误清单；空列表表示没问题。"""
    errs: List[str] = []

    if not cp.factions:
        errs.append("没有定义任何势力")
    if not cp.cities:
        errs.append("没有定义任何城池")
    if not cp.armies:
        errs.append("没有定义任何军队")
    if cp.max_turn <= 0:
        errs.append("max_turn 必须大于 0")

    # 前情提要：写在剧本里的开场白。
    # 这里的校验不是为了"防 hacker"，而是防止某天加战役时抄漏一条，
    # 玩家看到一屏空白标题就进游戏了——那种错不会崩，只是很难看。
    if cp.prologue:
        if not cp.prologue.get("lead"):
            errs.append("prologue 缺 lead（前情提要正文）")
        tl = cp.prologue.get("timeline", [])
        if not isinstance(tl, list):
            errs.append("prologue.timeline 必须是数组")
        else:
            for i, it in enumerate(tl, 1):
                if not (it or {}).get("when"):
                    errs.append(f"prologue.timeline 第 {i} 条缺 when（年份标签）")
                if not (it or {}).get("what"):
                    errs.append(f"prologue.timeline 第 {i} 条缺 what（正文）")

    # 战后史：通关后要念给玩家听的完整故事。
    # 校验它，是因为"忘了写章节"不会崩，只会在通关那一刻弹出一屏空白 ——
    # 而通关是玩家最不该被泼冷水的时候。
    if cp.history:
        chs = cp.history.get("chapters")
        if not isinstance(chs, list) or not chs:
            errs.append("history 缺 chapters（战史章节），通关后会是一屏空白")
        else:
            for i, ch in enumerate(chs, 1):
                if not (ch or {}).get("title"):
                    errs.append(f"history.chapters 第 {i} 章缺 title")
                if not (ch or {}).get("text"):
                    errs.append(f"history.chapters 第 {i} 章缺 text")

    # 城池归属
    for c in cp.cities.values():
        if c.faction_id not in cp.factions:
            errs.append(f"城池 {c.name}({c.id}) 归属不存在的势力 {c.faction_id}")
        # 地形打错字不会报错，只会让系数默默失效 —— 玩家会觉得"这关怎么这么难/易"，
        # 而不是"数据写错了"。所以在这里拦住。
        if c.terrain and c.terrain not in ("水", "原", "关"):
            errs.append(f"城池 {c.name}({c.id}) 的地形 {c.terrain!r} 不认（只认 水/原/关）")
        if c.farmland < 0 or c.farmland > 5:
            errs.append(f"城池 {c.name} 农田等级 {c.farmland} 超出 0~5")

    # 军队归属与驻地
    for a in cp.armies.values():
        if a.faction_id not in cp.factions:
            errs.append(f"军队 {a.name}({a.id}) 属于不存在的势力 {a.faction_id}")
        if a.location and a.location not in cp.cities:
            errs.append(f"军队 {a.name} 驻在不存在的城池 {a.location}")
        if a.troops < 0:
            errs.append(f"军队 {a.name} 兵力为负")
        if not (0 <= a.morale <= 100):
            errs.append(f"军队 {a.name} 士气 {a.morale} 超出 0~100")

    # 后勤与势力的对应
    for fid in cp.factions:
        if fid not in cp.supplies:
            errs.append(f"势力 {cp.factions[fid].name} 没有配 supply")
    for fid, sup in cp.supplies.items():
        if fid not in cp.factions:
            errs.append(f"supply 里出现了不存在的势力 {fid}")
        if sup.route < 0 or sup.route > 1:
            errs.append(f"势力 {fid} 的粮道通畅度 {sup.route} 超出 0~1")
        if sup.hub and sup.hub not in cp.cities:
            errs.append(f"势力 {fid} 的粮仓指向不存在的城池 {sup.hub}")

    # 剧本节点：主视角一份、各镜像视角各一份，逐份校验。
    # 为什么镜像也要校验：镜像剧本是另一条叙事线，同样引用军队、城池、势力。
    # 写错一个 id 不会崩，只会让那一方永远点不亮某个决断 —— 而玩家正是在
    # 这条线上第一次玩，他会以为"这一方本来就没什么可选"，不会想到是数据打错了。
    mirror = cp.script.get("mirror")
    if mirror is not None and not isinstance(mirror, dict):
        errs.append("script.mirror 必须是对象（执方 id -> 节点数组）")
    else:
        for where, beats in _beat_sources(cp):
            _check_beats(cp, beats, errs, where)

    # 选项前置条件：只认这几种键。
    # 为什么要在校验器里卡：写错一个键（all_flags / all_flag / allFlags）不会崩，
    # 只会被静默忽略 —— 玩家看到的是"条件明明没满足，这一项却亮着"，
    # 而写数据的人以为已经锁上了。五丈原的"决战"就是这么漏开的。
    KNOWN_REQ = {"flag", "not_flag", "all_flags", "any_flags",
                 "march", "troops_min", "weather", "reach", "why"}
    for _where, _beats in _beat_sources(cp):
        if not isinstance(_beats, list):
            continue
        for b in _beats:
            for o in b.get("options", []):
                for k in (o.get("requires") or {}):
                    if k not in KNOWN_REQ:
                        errs.append(f"节点 {b['id']}/{o.get('id')} 的 requires 出现未知条件 {k}"
                                    f"（只认 {'/'.join(sorted(KNOWN_REQ))}）")

    # 亡国：那座城得存在，那个势力也得存在。
    # 写错一个字不会崩，只会让这一仗永远判不出胜负（玩家赢了却显示「局面未定」）。
    caps = cp.rules.get("亡国") or {}
    for cid, fid in caps.items():
        if cid not in cp.cities:
            errs.append(f"rules.亡国 指向不存在的城池 {cid}")
        if fid not in cp.factions:
            errs.append(f"rules.亡国 指向不存在的势力 {fid}")

    # 评分权重：写了就必须配平到 100，且只认那五个键。
    # 配错不会崩，只会让满分变成 89 或者 103 —— 玩家永远拿不到 S，却看不出原因。
    w = cp.rules.get("评分")
    if w:
        from core.score import WEIGHTS
        for k in w:
            if k not in WEIGHTS:
                errs.append(f"rules.评分 出现未知分项 {k}（只认 {'/'.join(WEIGHTS)}）")
        tot = sum(int(v) for k, v in w.items() if k in WEIGHTS)
        missing = sum(WEIGHTS[k] for k in WEIGHTS if k not in w)
        if tot + missing != 100:
            errs.append(f"rules.评分 合计 {tot + missing}，必须正好 100")

    # 隐秘要地：城池必须存在，且必须写清楚"要哪个旗标才开门"。
    # 漏写 flag 的话，这城就变成永远打不了 —— 不报错，只是玩家点了没反应。
    for cid, gate in (cp.rules.get("隐秘要地") or {}).items():
        if cid not in cp.cities:
            errs.append(f"rules.隐秘要地 指向不存在的城池 {cid}")
        if not (gate or {}).get("flag"):
            errs.append(f"rules.隐秘要地.{cid} 缺少 flag（否则这城永远打不了）")
        if not (gate or {}).get("why"):
            errs.append(f"rules.隐秘要地.{cid} 缺少 why（被拦下时玩家不知道该做什么）")

    # 可扮演：写在剧本里的可选阵营。
    # 校验它，是因为"选了一方结果没有剧本、也没有兵"这种错不会崩 ——
    # 玩家会在准备界面点进去，然后发现自己执着一支不存在的军队。
    picks = cp.rules.get("可扮演")
    if picks is not None:
        if not isinstance(picks, list) or not picks:
            errs.append("rules.可扮演 必须是非空数组（不写就默认每一家都能选）")
        else:
            seen = set()
            base = str(cp.rules.get("剧本势力") or cp.rules.get("玩家势力") or "")
            for it in picks:
                fid = str((it or {}).get("faction") or "")
                if fid not in cp.factions:
                    errs.append(f"rules.可扮演 指向不存在的势力 {fid or '（空）'}")
                    continue
                if fid in seen:
                    errs.append(f"rules.可扮演 里 {fid} 出现了两次")
                seen.add(fid)
                st = str((it or {}).get("stance") or "")
                if st and st not in ("攻", "守", "援"):
                    errs.append(f"rules.可扮演.{fid} 的 stance 只认 攻/守/援，不认 {st!r}")
                ft = str((it or {}).get("fate") or "")
                if ft and ft not in ("胜", "败"):
                    errs.append(f"rules.可扮演.{fid} 的 fate 只认 胜/败，不认 {ft!r}")
                # 难度写错一个字（"困难"、"normal"）不会崩，只会让界面显示一个
                # 谁都不认识的角标，或者悄悄退回兵力粗估 —— 那时玩家看到的难度
                # 就不是设计者标的那一个了，而且没人会发现。
                dv = str((it or {}).get("难度") or "").strip()
                if dv and dv not in DIFFICULTIES:
                    errs.append(f"rules.可扮演.{fid} 的难度只认 {'/'.join(DIFFICULTIES)}，"
                                f"不认 {dv!r}")
                if dv and not str((it or {}).get("难由") or "").strip():
                    errs.append(f"rules.可扮演.{fid} 标了难度 {dv} 却没写 难由"
                                "（玩家会问'凭什么'）")
            if base and base not in seen:
                errs.append(f"rules.可扮演 漏了剧本原势力 {base}（否则玩家回不到正史视角）")

    return errs


def _beat_sources(cp: Campaign) -> List[tuple]:
    """
    这一战有几份剧本，各自叫什么。

    主视角永远有一份；rules 里选了别的势力，就在 script.mirror 下多一份。
    返回 [(名字, 节点数组)]，校验器和 story 都按这个名字报错 / 取用。
    """
    out = [("script.beats", cp.script.get("beats", []))]
    mirror = cp.script.get("mirror")
    if isinstance(mirror, dict):
        for key, arr in mirror.items():
            out.append((f"script.mirror.{key}", arr))
    return out


def _check_beats(cp: Campaign, beats, errs: List[str], where: str) -> None:
    """校验一份节点数组。主视角与镜像视角共用，免得两边各写一遍、慢慢长歪。"""
    if not isinstance(beats, list):
        errs.append(f"{where} 必须是数组")
        return

    seen_ids = set()
    for b in beats:
        bid = b.get("id", "?")
        if bid in seen_ids:
            errs.append(f"{where} 里剧情节点 id 重复：{bid}")
        seen_ids.add(bid)

        t = b.get("turn", 0)
        if not (1 <= t <= cp.max_turn + 1):
            errs.append(f"剧情节点 {bid} 的回合 {t} 超出 1~{cp.max_turn + 1}")
        if not b.get("options"):
            errs.append(f"剧情节点 {bid} 没有任何选项")

        for opt in b.get("options", []):
            if not opt.get("label"):
                errs.append(f"节点 {bid} 的选项 {opt.get('id')} 缺 label")
            for ef in opt.get("effects", []):
                et = ef.get("type")
                if et == "army" or et == "troops":
                    aid = ef.get("army")
                    if aid and aid not in cp.armies:
                        errs.append(f"节点 {bid}/{opt.get('id')} 效果指向不存在的军队 {aid}")
                elif et == "city":
                    cid = ef.get("city")
                    if cid and cid not in cp.cities:
                        errs.append(f"节点 {bid}/{opt.get('id')} 效果指向不存在的城池 {cid}")
                    fid2 = ef.get("faction")
                    if fid2 and fid2 not in cp.factions:
                        errs.append(f"节点 {bid}/{opt.get('id')} 效果指向不存在的势力 {fid2}")
                elif et == "store":
                    cid = ef.get("city")
                    if cid and cid not in cp.cities:
                        errs.append(f"节点 {bid}/{opt.get('id')} 城内粮效果指向不存在的城池 {cid}")
                elif et in ("morale", "supply", "route"):
                    fid2 = ef.get("faction")
                    if fid2 and fid2 not in cp.factions:
                        errs.append(f"节点 {bid}/{opt.get('id')} 效果指向不存在的势力 {fid2}")
                    aid = ef.get("army")
                    if aid and aid not in cp.armies:
                        errs.append(f"节点 {bid}/{opt.get('id')} 效果指向不存在的军队 {aid}")
                elif et == "move":
                    aid = ef.get("army")
                    cid = ef.get("city")
                    if aid and aid not in cp.armies:
                        errs.append(f"节点 {bid}/{opt.get('id')} 移驻效果指向不存在的军队 {aid}")
                    if cid and cid not in cp.cities:
                        errs.append(f"节点 {bid}/{opt.get('id')} 移驻效果指向不存在的城池 {cid}")
                elif et == "state":
                    st = ef.get("state")
                    if st and st not in {s.value for s in ArmyState}:
                        errs.append(f"节点 {bid}/{opt.get('id')} 状态值 {st} 不合法")
                    aid = ef.get("army")
                    if aid and aid not in cp.armies:
                        errs.append(f"节点 {bid}/{opt.get('id')} 状态效果指向不存在的军队 {aid}")
                elif et not in ("flag", None):
                    errs.append(f"节点 {bid}/{opt.get('id')} 出现未知效果类型 {et}")

            # 前置条件：引用的军队/城池必须存在。
            # 这类错特别隐蔽——写错一个 id，选项会永远点不亮，
            # 玩家以为是设计如此，其实是数据打错了字。
            req = opt.get("requires") or {}
            for key in ("march", "troops_min"):
                spec = req.get(key)
                aid = spec if isinstance(spec, str) else (spec or {}).get("army")
                if aid and aid not in cp.armies:
                    errs.append(f"节点 {bid}/{opt.get('id')} 的前置条件指向不存在的军队 {aid}")
            spec = req.get("reach") or {}
            if spec.get("army") and spec["army"] not in cp.armies:
                errs.append(f"节点 {bid}/{opt.get('id')} 的前置条件指向不存在的军队 {spec['army']}")
            if spec.get("city") and spec["city"] not in cp.cities:
                errs.append(f"节点 {bid}/{opt.get('id')} 的前置条件指向不存在的城池 {spec['city']}")


# ============================================================
# 自检：加载官渡，看数据是否成立，再空跑 12 回合看会不会崩
# 用法：python -m core.scenario
# ============================================================
if __name__ == "__main__":
    from core.turn import army_need, check_victory, farm_output, resolve_turn

    cp = load("guandu.json")
    print(f"=== 载入《{cp.name}》 公元 {cp.year} 年 ===")
    print(cp.intro)
    print(f"回合上限 {cp.max_turn}  地形 {cp.terrain}  天气 {cp.weather}")
    print()

    print("--- 城池 ---")
    for c in cp.cities.values():
        print(f"  {c.name:<4}({c.x:>2},{c.y:>2}) 归属 {cp.factions[c.faction_id].name:<3} "
              f"城防{c.wall:>3} 农田{c.farmland} 人口{c.population:>7,} 存粮{c.store:>5}")

    print("\n--- 军队 ---")
    for fid in cp.factions:
        f = cp.factions[fid]
        print(f"  [{f.name}] 有效兵力 {cp.effective_troops(fid):>7,}")
        for a in cp.armies_of(fid):
            where = cp.cities[a.location].name if a.location in cp.cities else "野地"
            print(f"    {a.name:<8} {a.troops:>7,} 人  士气{a.morale:>3}  "
                  f"{a.state.value}  在{where}  随军粮{a.food_days:>2}天")

    print("\n--- 后勤 ---")
    for fid in cp.factions:
        sup = cp.supply_of(fid)
        need = sum(army_need(a) for a in cp.armies_of(fid))
        prod = sum(farm_output(c, sup.route) for c in cp.cities_of(fid))
        net = prod - need
        span = f"约 {sup.stock / -net:.0f} 回合后见底" if net < 0 else "收支有余"
        print(f"  {cp.factions[fid].name}：粮道{sup.route:.0%} 仓储{sup.stock:>5} "
              f"需求{need:>5.0f} 产出{prod:>3} 净{net:>+6.0f}  {span}")

    print("\n--- 剧情节点 ---")
    for b in cp.script.get("beats", []):
        marks = " ".join("★" if o.get("historical") else "·" for o in b["options"])
        print(f"  第{b['turn']:>2}回合  {b['title']:<8} {len(b['options'])}个选项  {marks}")

    print("\n--- 空跑 12 回合（不触发剧情，只看粮草与士气）---")
    for _ in range(cp.max_turn):
        resolve_turn(cp)
        winner, reason = check_victory(cp)
        if winner:
            print(f"  第 {cp.turn} 回合：{reason}")
            break
    else:
        print(f"  跑满 {cp.max_turn} 回合：{check_victory(cp)[1]}")

    for fid in cp.factions:
        print(f"  {cp.factions[fid].name}：有效兵力 {cp.effective_troops(fid):>7,} "
              f"仓储 {cp.supply_of(fid).stock}")
    print("\n剧本数据结构可用 [OK]")
