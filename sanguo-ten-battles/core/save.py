"""
存档：把一场战役原样存到磁盘、再原样读回来。

为什么存档这么短（不到 100 行）：
  因为第 2 步定类的时候，就把"类的形状"定成了"存档的形状"——
  Campaign.to_dict() 直接就是一个完整存档，from_dict 直接还原。
  存档功能真正的工作量不在读写在"字段设计"上，那部分早就做完了。

存档里存什么、不存什么（这条界线很重要）：
  存：回合、兵力、粮草、士气、城池归属、剧情流水账（cp.story）、战报
  不存：GameSession 本身（它只是"操作 cp 的一层壳"）、剧本 JSON（那是规则不是状态）

为什么不把剧本也塞进存档：
  剧本改了（调整数值、加一个决策点），存档应该跟着新剧本走，
  而不是被冻在旧版本里。状态和规则分离，才能改一个数值不用删档。

五个槽位（第 8 步）：
  为什么是"槽位"而不是"继续/新游戏"：
    · 官渡一场要打 12 回合、几十次决断，中途会想试不同的走法
    · 只有一个档，试新走法就得覆盖旧进度，等于逼玩家不敢试
  为什么每个档要单独存一份 meta（而不是读档时现算）：
    存档列表要在**不还原整场战役**的前提下显示"第几回合、多少兵、什么时候存的"。
    还原一场战役要建几十个对象，列 5 个档就是建 5 次。存一份摘要在文件开头，
    列表页只读它——这是"列表"和"进入游戏"必须分开的地方。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from core.entities import Campaign
from core.game import GameSession

ROOT = Path(__file__).resolve().parent.parent
SAVE_DIR = ROOT / "data" / "saves"

# 槽位固定 5 个，名字写死而不是让玩家命名：
# 命名会带来重名、空名、特殊字符（文件名非法）三类麻烦，
# 而玩家真正在意的只是"我上次是第几回合"。
SLOT_COUNT = 5
SLOTS = tuple(f"slot{i}" for i in range(1, SLOT_COUNT + 1))


def slot_label(slot: str) -> str:
    return f"槽 {SLOTS.index(slot) + 1}" if slot in SLOTS else slot


def _path(slot: str) -> Path:
    # 建目录失败也要往下走：网页版（WebAssembly）里整个包是只读挂载，
    # 这里一抛异常，列表页连"有哪些槽"都问不出来，开局直接崩。
    # 让 mkdir 静默失败，后面"文件在不在"自然会回答 False。
    try:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return SAVE_DIR / f"{slot}.json"


def _summary(sess: GameSession, stamp: Optional[str] = None) -> dict:
    """
    存档摘要。列表页只读这一段，不还原整场战役。

    兵力用 effective_troops（溃兵不算），跟游戏里看到的数字保持一致——
    存档列表写 11 万、点进去只有 1 万，玩家会以为是读档出错。
    """
    cp = sess.cp
    pid = str(cp.rules.get("玩家势力", ""))
    owner = cp.factions.get(pid)
    return {
        "campaign": cp.name,
        "campaign_id": cp.id,
        "turn": cp.turn,
        "max_turn": cp.max_turn,
        "player": owner.name if owner else "",
        "troops": cp.effective_troops(pid) if owner else 0,
        "winner": (cp.factions[sess.winner].name
                   if sess.winner and sess.winner in cp.factions else ""),
        "saved_at": stamp or datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def exists(slot: str = "slot1") -> bool:
    return _path(slot).exists()


def any_exists() -> bool:
    return any(exists(s) for s in SLOTS)


def slot_info(slot: str) -> dict:
    """
    单个槽位的状态。空槽返回 exists=False（而不是 None）：
    界面要的是"这一格画什么"，不是"这个槽在不在"，少一层判空就少一处崩。
    """
    p = _path(slot)
    info = {"slot": slot, "label": slot_label(slot), "exists": False, "broken": False}
    if not p.exists():
        return info

    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        info["exists"] = True
        info["broken"] = True
        return info

    meta = data.get("meta")
    if not isinstance(meta, dict):
        # 旧档（第 7 步之前存的）没有 meta，只能从战役本体里抠出几个字段。
        # 兼容旧档不是为了省事，是因为"升级后旧档打不开"是最伤玩家的一种 bug。
        cp = data.get("campaign") or {}
        meta = {
            "campaign": cp.get("name", ""),
            "campaign_id": cp.get("id", ""),
            "turn": cp.get("turn", 0),
            "max_turn": cp.get("max_turn", 0),
            "saved_at": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
            "troops": 0,
            "player": "",
            "winner": "",
        }

    info["exists"] = True
    info["meta"] = meta
    return info


def list_slots() -> List[dict]:
    return [slot_info(s) for s in SLOTS]


def save_session(sess: GameSession, slot: str = "slot1",
                 stamp: Optional[str] = None) -> Path:
    """存整场战役。胜负也一起存，否则读回来会变成"赢了但还能继续打"。"""
    data = {
        "version": 2,
        "meta": _summary(sess, stamp),
        "campaign": sess.cp.to_dict(),
        "winner": sess.winner,
        "reason": sess.reason,
    }
    p = _path(slot)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def load_session(slot: str = "slot1") -> Optional[GameSession]:
    """读存档。文件不存在或损坏返回 None（界面据此提示，不该直接崩）。"""
    p = _path(slot)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        cp = Campaign.from_dict(data["campaign"])
    except Exception:
        return None

    _patch_ai_rules(cp)
    sess = GameSession(cp)
    sess.winner = data.get("winner")
    sess.reason = data.get("reason", "")
    return sess


def _patch_ai_rules(cp: Campaign) -> None:
    """
    旧存档补 AI 配置。

    为什么需要补：AI 的"史实闸门"写在剧本的 rules.AI 里，而存档把 rules 整个存了一份。
    加 AI 之前建的档里没有这一段，读回来就等于"这个势力没有任何束缚"——
    于是读旧档继续打，袁绍会在第一回合就强攻官渡。这不是玩家做了什么，
    是我们升级了规则却忘了给旧档补上。

    只补、不覆盖：存档里已经有 AI 配置的（新档），一切以存档为准，
    否则玩家改过剧本再读档，会发现自己的改动被悄悄还原了。
    """
    if isinstance(cp.rules.get("AI"), dict):
        return
    try:
        from core import scenario
        src = scenario.load(f"{cp.id}.json")
    except Exception:
        return
    if isinstance(src.rules.get("AI"), dict):
        cp.rules["AI"] = src.rules["AI"]


def delete_session(slot: str) -> bool:
    """删档。文件不存在也算删成功——玩家的意图是"这格空着"，不是"报个错给我看"。"""
    p = _path(slot)
    if p.exists():
        p.unlink()
        return True
    return False


if __name__ == "__main__":
    from core.scenario import load

    print(f"=== 存档槽位自检（共 {SLOT_COUNT} 个）===")
    for s in SLOTS:
        delete_session(s)

    cp = load("guandu.json")
    a = GameSession(cp)
    a.cp.turn = 4
    a.cp.armies["cao_main"].troops = 12345
    p = save_session(a, "slot2", stamp="2026-12-10 20:44")

    b = GameSession(load("guandu.json"))
    b.cp.turn = 9
    save_session(b, "slot5", stamp="2026-12-10 21:02")

    print(f"{'槽位':<8}{'战役':<10}{'回合':>6}{'兵力':>9}{'时间':>18}{'结局':>8}")
    for info in list_slots():
        if not info["exists"]:
            print(f"{info['label']:<8}（空）")
            continue
        m = info["meta"]
        print(f"{info['label']:<8}{m.get('campaign', ''):<10}"
              f"{m.get('turn', 0):>3}/{m.get('max_turn', 0):<2}"
              f"{m.get('troops', 0):>9,}{m.get('saved_at', ''):>18}"
              f"{(m.get('winner') or '－'):>8}")

    s2 = load_session("slot2")
    ok = (s2 is not None and s2.cp.turn == 4
          and s2.cp.armies["cao_main"].troops == 12345
          and s2.cp.story == a.cp.story)
    print(f"\n槽 2 往返：第 {s2.cp.turn} 回合 / {s2.cp.armies['cao_main'].troops:,} 人 / "
          f"剧情 {len(s2.cp.story)} 条  {'[OK]' if ok else '[FAIL]'}")

    # 关键回归：删掉槽 2 不能影响槽 5（五个槽是五份独立文件）
    delete_session("slot2")
    print(f"删槽 2 后：槽 2 {'空' if not exists('slot2') else '仍在'}，"
          f"槽 5 {'仍在' if exists('slot5') else '没了'}")

    for s in SLOTS:
        delete_session(s)
    print("已清理测试存档")
    print("五槽存档可用 [OK]" if ok and not exists("slot2") and not exists("slot5")
          else "存档自检未通过 [FAIL]")
