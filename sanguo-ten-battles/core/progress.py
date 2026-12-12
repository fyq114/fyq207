"""
战役进度：记下每场战役打到哪儿了、最好成绩是多少。

为什么单独一个文件、而不是从存档里现算：
  存档是"这一局"的状态，而且会被覆盖（槽位只有 5 个）。
  成绩是"这个人的履历"—— 三个月前打出过一个 S，不该因为今天覆盖了槽 3 就消失。
  两件事存的地方必须分开，否则"删档"会连成绩一起删掉。

为什么只记最好成绩、不记每一次：
  界面上那一行只能放一个数字。放"最近一次"会让玩家以为自己的最好成绩退步了；
  放"最好"才是他想要的答案 —— 进步是积累的，不是覆盖的。
  每一次的明细（回合、胜负）另外留一份在 last 里，够用。

结构和 core/settings.py 一样：读不到就按"没打过"处理，写不进去也不崩。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "data" / "progress.json"

EMPTY = {
    "cleared": False,       # 通关过没有（打赢过至少一次）
    "runs": 0,              # 打完过几局
    "wins": 0,              # 其中赢了几局
    "best_score": 0,
    "best_grade": "",
    "last": {},             # 最近一局：score/grade/winner/turn/at
}


def load() -> dict:
    try:
        raw = json.loads(PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def save(d: dict) -> bool:
    try:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        return True
    except Exception:
        return False


def of(cid: str) -> dict:
    """某场战役的履历。没打过返回一份空的（而不是 None），界面少一层判空。"""
    rec = dict(EMPTY)
    rec.update(load().get(cid) or {})
    return rec


def all_of() -> dict:
    return load()


def record(cid: str, ev: dict, winner: str = "", stamp: Optional[str] = None) -> dict:
    """
    记一局成绩。只有**打完**的局才该调这里（没打完的不能算履历）。

    最好成绩的更新规则：
      · 分数更高 → 换掉（这是"最好成绩"的定义）
      · 分数相同但这次赢了 → 也换（赢的 S 比平的 S 更值得记）
    """
    d = load()
    rec = dict(EMPTY)
    rec.update(d.get(cid) or {})

    rec["runs"] = int(rec.get("runs", 0)) + 1
    if ev.get("detail", {}).get("won"):
        rec["wins"] = int(rec.get("wins", 0)) + 1
        rec["cleared"] = True

    best = int(rec.get("best_score", 0))
    if ev["score"] > best or (ev["score"] == best and ev["detail"].get("won")
                              and not rec.get("cleared")):
        rec["best_score"] = ev["score"]
        rec["best_grade"] = ev["grade"]

    rec["last"] = {
        "score": ev["score"],
        "grade": ev["grade"],
        "winner": winner,
        "turn": ev["detail"].get("turn", 0),
        "at": stamp or datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    d[cid] = rec
    save(d)
    return rec


def label(rec: dict) -> str:
    """列表行右上角那一小段字。界面只管画，判定放在这里，免得两处口径不一。"""
    if not rec.get("runs"):
        return ""
    if rec.get("cleared"):
        return f"最高 {rec.get('best_grade') or '-'} · {rec.get('best_score', 0)}"
    return f"已试 {rec['runs']} 局 · 未通关"


if __name__ == "__main__":
    import shutil

    real = PATH
    PATH = ROOT / "data" / "_progress_test.json"
    PATH.unlink(missing_ok=True)
    try:
        from core.game import _policy_historical, _policy_passive, _run
        from core.score import evaluate

        s = _run("史实", _policy_historical, quiet=True)["session"]
        ev = evaluate(s)
        r1 = record("guandu", ev, "曹操", stamp="2026-12-10 21:30")
        print(f"第一局：{ev['score']} 分 {ev['grade']} → 履历 {label(r1)}")

        s2 = _run("无为", _policy_passive, quiet=True)["session"]
        ev2 = evaluate(s2)
        r2 = record("guandu", ev2, "", stamp="2026-12-10 21:40")
        print(f"第二局：{ev2['score']} 分 {ev2['grade']} → 履历 {label(r2)}")
        print(f"  runs={r2['runs']} wins={r2['wins']} best={r2['best_score']}")
        ok = r2["runs"] == 2 and r2["best_score"] >= r1["best_score"]
        print("进度记录可用 [OK]" if ok else "进度记录异常 [FAIL]")
    finally:
        PATH.unlink(missing_ok=True)
        PATH = real
