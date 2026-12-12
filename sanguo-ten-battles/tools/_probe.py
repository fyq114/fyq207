"""临时探针：跑一场战役的几种走法，打印回合、胜负、分数。用完即删。"""
from __future__ import annotations

import sys

from core import scenario
from core.game import GameSession
from core.score import evaluate

FILE = sys.argv[1] if len(sys.argv) > 1 else "jieting.json"


def play(pick, cap=40):
    cp = scenario.load(FILE)
    s = GameSession(cp)
    log = []
    while not s.is_over and cp.turn <= cap:
        b = s.beat
        if b is not None:
            opts = [o for o in s.options() if o["available"]]
            o = pick(b, opts)
            if o:
                s.choose(o["id"])
                log.append(o["id"])
            else:
                log.append("-")
        s.next_turn()
    return s, evaluate(s), log


def hist(b, opts):
    return next((x for x in opts if x.get("historical")), None)


def alt(b, opts):
    return next((x for x in opts if not x.get("historical")), None)


def prefer(*oids):
    def f(b, opts):
        for oid in oids:
            o = next((x for x in opts if x["id"] == oid), None)
            if o:
                return o
        return hist(b, opts)
    return f


def seq(*oids):
    """按名字顺序挑；没点到名字就退回史实选项。"""
    def f(b, opts):
        for oid in oids:
            o = next((x for x in opts if x["id"] == oid), None)
            if o:
                return o
        return hist(b, opts)
    return f


def won(s):
    return bool(s.winner) and s.cp.same_bloc(s.winner, s.player)


rows = []
for name, fn in (("循史", hist), ("另途", alt), ("不决", lambda b, o: None)):
    s, ev, log = play(fn)
    rows.append((name, s, ev, log))
    print(f"{name:4s} T{s.cp.turn:<2} {'赢' if won(s) else '输'} {ev['score']:>3} {ev['grade']}  "
          f"{s.reason[:40]}")
    print(f"      {' '.join(log)}")
    for i in ev["items"]:
        print(f"      {i['name']:<4}{i['got']:>3}/{i['max']:<3}{i['note']}")
    print("      兵力：" + " / ".join(f"{a.name}{a.troops:,}" for a in s.cp.armies.values()))
    print()
