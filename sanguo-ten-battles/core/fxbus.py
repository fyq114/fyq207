"""
战斗事件的"广播站"：引擎只管喊一声"这里打起来了"，界面自己决定怎么演。

为什么要有这一层，而不让界面去读文本猜：
  战报是一句话，"张辽攻合肥不克"——界面若去解析这句话找城名，
  改一次文案就全崩，而且"不克"和"克"只差一个字，正则很容易看错。
  更要紧的是：玩家打的和 AI 打的是同一个 attack_city，
  在函数里 emit 一次，两边就都有动画，不必各自实现一遍。

为什么不是一个全局单例类：
  单进程单会话，一个模块级 list 就够。真正的约束是 **drain 语义**——
  next_turn 结束时必须取空，否则上一旬的战事会在下一旬重演一遍。
  所以只提供 drain()，不提供 peek()，逼调用方取走。

事件字段（kind 决定其余字段）：
  march   部队开拔      army, city, faction
  battle  攻城交战      army, city, faction, defender, won, taken
  raid    轻骑劫粮      army, target, faction, hit
  weather 天时变化      weather, prev
  fall    城破          city, faction, prev_faction
  rout    溃散          army, faction
"""

from __future__ import annotations

from typing import Any, Dict, List

_events: List[Dict[str, Any]] = []


def emit(kind: str, **kw) -> None:
    e = {"kind": kind}
    e.update(kw)
    _events.append(e)


def drain() -> List[Dict[str, Any]]:
    """取走全部事件并清空。调用一次就必须用掉，不要再存着等下一帧。"""
    global _events
    out = _events
    _events = []
    return out


def clear() -> None:
    """读档 / 重开时清空，免得上一局的余音飘到新局里。"""
    _events.clear()
