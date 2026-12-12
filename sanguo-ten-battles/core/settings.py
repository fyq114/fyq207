"""
玩家偏好。目前只有一项：操作指引看过没有。

为什么单独一个文件、而不是塞进存档：
  存档是"这一局"的状态，偏好是"这个人"的状态。
  把「已看过指引」写进存档，会有一个很典型的 bug ——
  打完存个档，第二天读回来，系统以为你没看过，又念一遍指引。
  更糟的是"开新局就该看"，那就变成每局都念。

为什么不存进剧本 JSON：
  剧本是**规则**（这一仗有多少兵、几条粮道），改剧本要给所有人用；
  偏好是**这个人**的选择，两者混在一起，改剧本就会把玩家偏好冲掉。

写坏了怎么办：
  一律返回默认值、静默失败。指引多看一遍只是烦，
  但如果因为读不了一个偏好文件就白屏崩掉，那就是"游戏打不开"。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "data" / "settings.json"

DEFAULTS = {
    "tutorial_seen": False,     # 操作指引看过没有（看过就不再自动弹）
    "sound": True,              # 音效开关（放在偏好里，不跟着存档走）
}


def load() -> dict:
    d = dict(DEFAULTS)
    try:
        raw = json.loads(PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            d.update(raw)
    except Exception:
        pass                    # 没有文件 / 内容坏了 / 没权限 —— 都按"第一次玩"处理
    return d


def save(d: dict) -> bool:
    try:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        return True
    except Exception:
        return False


def get(key: str, default=None):
    return load().get(key, DEFAULTS.get(key, default))


def put(key: str, value) -> bool:
    d = load()
    d[key] = value
    return save(d)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT))
    print(f"偏好文件：{PATH}（{'存在' if PATH.exists() else '尚无'}）")
    print(f"当前内容：{load()}")
    print(f"默认值  ：{DEFAULTS}")
