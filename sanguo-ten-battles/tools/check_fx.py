"""
音效 / 动画 / 突发事件预警 三件事的自检。

用法：python -m tools.check_fx   或双击 check_fx.bat

为什么这三件事要合在一起测：
  它们共用一条时间线 —— 「先预警、再演、后结算」。
  分开测很容易各自通过，合起来却是"弹窗一盖动画没了"或者
  "预警说病殁三千、实际扣了五千"。这里测的正是接缝。
"""

from __future__ import annotations

import os
import sys

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SANGUO_MUTE"] = "1"
os.environ.setdefault("SANGUO_SKIP_SPLASH", "1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import wave
from pathlib import Path

import numpy as np
import pygame

from core import events, fxbus, settings as pref
from core.game import GameSession
from core.scenario import load
from ui import audio, fx, scene, splash
from ui import history, prepare, prologue, slots
from ui.app import App

OK = 0
BAD = 0


def check(name: str, cond, detail: str = "") -> None:
    global OK, BAD
    if cond:
        OK += 1
        print(f"[OK]  {name}" + (f"  {detail}" if detail else ""))
    else:
        BAD += 1
        print(f"[FAIL] {name}  {detail}")


# ============================================================
print("=" * 66)
print("① 音效：文件在不在、能不能被混音器读出来")
print("=" * 66)
audio.build(False)
missing = [n for n in audio._BANK if not (audio.BANK / f"{n}.wav").exists()]
check(f"{len(audio._BANK)} 个音效文件齐全", not missing, f"缺 {missing}")

bad_hdr = []
for n in audio._BANK:
    p = audio.BANK / f"{n}.wav"
    try:
        w = wave.open(str(p))
        if w.getnchannels() != 2 or w.getframerate() != audio.SR:
            bad_hdr.append(n)
        w.close()
    except Exception as e:
        bad_hdr.append(f"{n}:{e}")
check("都是 44.1k 立体声", not bad_hdr, f"{bad_hdr}")

# 静音状态下也能把 wav 读进内存（不初始化混音器），确认文件没坏
sfx_ok = True
try:
    for n in audio._BANK:
        with wave.open(str(audio.BANK / f"{n}.wav")) as w:
            if w.getnframes() < 1000:
                sfx_ok = False
except Exception:
    sfx_ok = False
check("文件可解析且不是空音", sfx_ok)

check("静音时 play 不抛异常", audio.play("march") is None)

# ============================================================
print()
print("=" * 66)
print("② 动画：所有效果在 0 / 30% / 60% / 99% 都要画得出来")
print("=" * 66)
pygame.init()
surf = pygame.Surface((1280, 800))
app = App()
app.start_campaign("guandu", with_prologue=False)
app.refresh()
app.modal = None
lay = scene.layout(app)
mp = lay["map"]
check("拿到地图坐标表", bool(mp["pos"]), f"{len(mp['pos'])} 座城")

fx.FX.clear()
fx.FX.march("wuchao", "guandu", (176, 58, 46), label="张辽")
fx.FX.clash("guandu", (176, 58, 46))
fx.FX.take("wuchao", (200, 168, 96))
fx.FX.fire("wuchao")
fx.FX.wave("guandu")
fx.FX.rout("wuchao")
fx.FX.banner("guandu", (98, 156, 122))
fx.FX.rally("guandu", (98, 156, 122))
n_items = len(fx.FX.items)
check("八种效果都排上了", n_items == 8, f"{n_items} 条")

err = None
try:
    for frac in (0.0, 0.3, 0.6, 0.99):
        for it in fx.FX.items:
            it["t0"] = pygame.time.get_ticks() - int(it["dur"] * 1000 * frac)
        fx.FX.draw(surf, mp, pygame.time.get_ticks())
except Exception as e:
    err = e
check("四个时刻都能画", err is None, str(err))

# 画完之后不能真把东西留在屏幕上（这里只看不崩，颜色无法量化）
for _it in fx.FX.items:
    _it["t0"] = pygame.time.get_ticks() - 99999
fx.FX.update(pygame.time.get_ticks())
check("过期效果会被回收", len(fx.FX.items) == 0, f"剩 {len(fx.FX.items)} 条")

err = None
try:
    for w in ("晴", "雨", "雾", "大风", "北风", "东南风"):
        fx.WEATHER.draw(surf, mp, w, pygame.time.get_ticks())
except Exception as e:
    err = e
check("六种天气都能画", err is None, str(err))

# 缺城 / 空 id 不能崩 —— AI 攻的城如果这一帧不在地图上，动画要安静地跳过
err = None
try:
    fx.FX.march("nope", "guandu", (200, 200, 200))
    fx.FX.clash("nope", (200, 200, 200))
    fx.FX.fire("")
    fx.FX.draw(surf, mp, pygame.time.get_ticks())
except Exception as e:
    err = e
check("不存在的城不会让动画崩", err is None, str(err))
fx.FX.clear()

# ============================================================
print()
print("=" * 66)
print("③ 突发事件：先报后打 —— 弹窗时没扣，按继续才扣")
print("=" * 66)
cp = load("guandu.json")
s = GameSession(cp)
# 找一个确实有事件的回合
found = None
for t in range(1, 13):
    cp.turn = t
    ps = events.plan(cp)
    if any(p["id"] in ("plague", "raid") for p in ps):
        found = (t, ps)
        break
check("找得到带疫病/劫粮的回合", found is not None,
      f"第 {found[0] if found else '?'} 回合")

if found:
    t, ps = found
    cp.turn = t
    before = {a.id: (a.troops, a.morale) for a in cp.armies.values()}
    stock_before = {f: (cp.supply_of(f).stock, cp.supply_of(f).route) for f in cp.factions}
    # 模拟"弹窗已经弹出来了"这一刻
    plans = events.plan(cp)
    after_plan = {a.id: (a.troops, a.morale) for a in cp.armies.values()}
    check("弹窗弹出时兵力士气未变", before == after_plan)
    check("弹窗弹出时仓储粮道未变",
          stock_before == {f: (cp.supply_of(f).stock, cp.supply_of(f).route)
                           for f in cp.factions})

    got = events.apply(cp, plans)
    after_apply = {a.id: (a.troops, a.morale) for a in cp.armies.values()}
    changed = any(after_apply.get(k) != v for k, v in before.items()) or \
        stock_before != {f: (cp.supply_of(f).stock, cp.supply_of(f).route)
                         for f in cp.factions}
    check("按继续之后状态才变", changed, f"{len(got)} 条落地")

    # 预告里的数字必须等于实际扣掉的数字
    plague_p = next((p for p in plans if p["id"] == "plague"), None)
    if plague_p:
        aid = plague_p["data"]["army"]
        claimed = plague_p["data"]["lost"]
        actual = before.get(aid, (0, 0))[0] - cp.armies[aid].troops
        check("预告的病殁数与实际一致", claimed == actual,
              f"预告 {claimed} / 实际 {actual}")

# ============================================================
print()
print("=" * 66)
print("④ 界面链路：结束回合 → 预警弹窗 → 继续 → 结算")
print("=" * 66)
app.start_campaign("guandu", with_prologue=False)
app.refresh()
if app.snap["beat"]:
    opts = app.session.options()
    h = next((o for o in opts if o.get("historical") and o["available"]), None)
    app.do("choose", h["id"]) if h else app.do("skip")
app.refresh()
app.modal = None

# 找一个会弹预警的回合：逐回合推进，直到出现 omen
guarded = 0
saw_omen = False
while guarded < 8 and not app.session.is_over:
    guarded += 1
    turn_before = app.session.cp.turn
    app.modal = None
    app.end_turn()
    if app.modal and app.modal.get("kind") == "omen":
        saw_omen = True
        check("预警弹窗出现在结算之前", app.session.cp.turn == turn_before,
              f"仍在第 {turn_before} 回合")
        lay = scene.layout(app)
        m = lay["modal"]
        last_y = m["rect"].y + 100 + sum(
            40 + len(b["lines"]) * 24 for b in m["body"])
        btn_y = next(b.rect.y for b in lay["buttons"] if b.action == "omen_go")
        check("弹窗高度够，正文没被按钮压住", last_y <= btn_y,
              f"正文底 {last_y} / 按钮顶 {btn_y}")
        # 渲染一次，确认画得出来
        err = None
        try:
            scene.draw(app.screen, app, lay)
        except Exception as e:
            err = e
        check("预警弹窗能渲染", err is None, str(err))
        app.do("omen_go")
        check("按「继续」后回合推进了", app.session.cp.turn > turn_before,
              f"第 {app.session.cp.turn} 回合")
        check("结算弹窗不再重复列突发事件",
              not any("突发事件" in x for x in (app.modal or {}).get("lines", [])))
        break
    # 没触发预警就继续走
    if app.modal and app.modal.get("kind") == "report":
        app.do("close_modal")
    b = app.snap.get("beat")
    if b:
        opts = app.session.options()
        h = next((o for o in opts if o.get("historical") and o["available"]), None)
        app.do("choose", h["id"]) if h else app.do("skip")

check("八回合内至少遇到一次预警", saw_omen, "赤壁每回合必掷风向，官渡概率低一些")

# ============================================================
print()
print("=" * 66)
print("⑤ 音效开关：关掉之后 play 变空操作，再打开能恢复")
print("=" * 66)
app.sound_on = False
check("关掉后 enabled 为假", audio.enabled() is False)
check("关掉后 play 不抛异常", audio.play("clash") is None)

# ============================================================
print()
print("=" * 66)
print("⑥ 按钮回音：点击要够短，且每个场景的按钮都点得响")
print("=" * 66)
with wave.open(str(audio.BANK / "click.wav")) as w:
    ms = w.getnframes() / w.getframerate() * 1000
check("点击音不超过 60 毫秒", ms <= 60, f"实际 {ms:.0f}ms")

# 开战鼓要够长、够低、不能削波：它是唯一一个"只有一次机会听对"的音，
# 一局只在开局响，坏了也没人报警。
with wave.open(str(audio.BANK / "open.wav")) as w:
    _sr, _n = w.getframerate(), w.getnframes()
    _a = np.frombuffer(w.readframes(_n), dtype="<i2").reshape(-1, 2)[:, 0] / 32768.0
check("开战鼓时长 1 秒以上", _n / _sr >= 1.0, f"{_n / _sr:.1f}s")
check("开战鼓不削波", float(np.abs(_a).max()) < 0.999,
      f"峰值 {np.abs(_a).max():.2f}")
check("开战鼓在音库里", "open" in audio._BANK)

# 决断与调兵：玩家要求"和其他按钮一个声"，也就是那声 45 毫秒的轻响。
# 这两处曾经各自带一记"叮"（1318Hz 的金属铃），想显得重 —— 结果和整个界面断了语气。
# 现在音库里连这个音都不留了：留着它就总会有人再把它接回某个按钮上。
check("音库里没有单独的提示音", "ding" not in audio._BANK, f"{sorted(audio._BANK)}")

_heard = []
_real_play = audio.play
audio.play = lambda n, v=0.75: (_heard.append(n), _real_play(n, v))[1]
try:
    app.sound_on = True
    audio.enable()
    app.scene = "scene"
    app.modal = None
    app.snap = app.session.snapshot()
    app.selected = "cao_main"
    _lay = scene.layout(app)
    _b = next((x for x in _lay["buttons"]
               if x.action == "set_state" and x.payload[1] == "发兵"), None)
    if _b is None:
        check("找到调兵按钮", False, "官渡第 1 回合没有可发兵的部队")
    else:
        _heard.clear()
        app.tap(_lay, _b.rect.center)
        check("点调兵按钮 = 普通点击", _heard == ["click"], f"实际 {_heard}")

        # 按钮响过之后，动作本身不该再补一声 —— 两声差 0 毫秒，听感像双击
        _heard.clear()
        app.do("set_state", _b.payload)
        check("调兵动作本身不出声", not _heard, f"实际 {_heard}")

    # 决断选项同理：同一个弹窗里的三行按钮只能是同一种声音
    app.modal = {"kind": "beat"}
    _blay = scene.layout(app)
    _cb = next((x for x in _blay["buttons"] if x.action == "choose" and x.enabled), None)
    if _cb is None:
        check("找到决断选项按钮", False, "当前没有待决断之事")
    else:
        _heard.clear()
        app.tap(_blay, _cb.rect.center)
        check("点决断选项 = 普通点击", _heard == ["click"], f"实际 {_heard}")
    app.modal = None
finally:
    audio.play = _real_play

# 六个场景各挑一个按钮点一下：tap() 必须认出来（返回 True）。
# 认不出的表现是"点了没声"，肉眼看不出来，只能靠这里。
app.sound_on = True
audio.enable()
tries = []
app.scene = "prepare"
app.lay = prepare.layout(app)
tries.append(("选战", app.lay))
app.scene = "prologue"
app.lay = prologue.layout(app)
tries.append(("前情", app.lay))
app.scene = "slots"
app.lay = slots.layout(app)
tries.append(("存档", app.lay))
app.scene = "history"
app.lay = history.layout(app)
tries.append(("战史", app.lay))
app.scene = "scene"
app.modal = None          # 弹窗开着时只认弹窗按钮，这里要测的是主界面
app.snap = app.session.snapshot()
app.lay = scene.layout(app)
tries.append(("战场", app.lay))

hit_ok, miss_ok = True, True
for name, lay in tries:
    btns = [b for b in lay.get("buttons", []) if b.enabled and b.action != "quit"]
    if not btns:
        continue
    b = btns[0]
    if not app.tap(lay, b.rect.center):
        hit_ok = False
        print(f"   × {name} 的按钮「{b.label}」点不出回音")
    if app.tap(lay, (2, 2)):
        # 左上角空白处不该响，否则满地都是"点准了"的假回音
        miss_ok = False
check("各场景按钮点得响", hit_ok)
check("点空白不响", miss_ok)

# ============================================================
print()
print("=" * 66)
print("⑦ 入场动画：时长合理、能画、能跳、音效只响一次")
print("=" * 66)
check("入场动画时长 3~6 秒", 3.0 <= splash.DUR <= 6.0, f"{splash.DUR}s")

# 战印的时间轴必须自己站得住：显形 < 下落 < 落定 < 淡出开始
check("战印三时刻有序且早于淡出",
      splash.SEAL_IN < splash.SEAL_FALL < splash.SEAL_LAND < splash.DUR - splash.FADE,
      f"显形 {splash.SEAL_IN} / 起落 {splash.SEAL_FALL} / "
      f"落定 {splash.SEAL_LAND} / 淡出起 {splash.DUR - splash.FADE:.2f}")
# "慢一点再出来"是玩家提的：显形到落定不到半秒就只是"图变小了"，看不出下落
check("战印下落够慢（≥0.5 秒）", splash.SEAL_LAND - splash.SEAL_IN >= 0.5,
      f"{splash.SEAL_LAND - splash.SEAL_IN:.2f}s")

# 砸印那一声必须踩在落定帧上。差过 50 毫秒，人耳会把它们听成两个动作：
# 先"响"后"落"，画面上那一砸就废了。
_stamp_at = [at for at, name, _v in splash.CUES if name == "stamp"]
check("落定帧上有砸印音",
      bool(_stamp_at) and abs(_stamp_at[0] - splash.SEAL_LAND) <= 0.005,
      f"{_stamp_at} vs {splash.SEAL_LAND}")
check("砸印音在音库里", "stamp" in audio._BANK)

# 砸印是低频为主的音，最容易犯的错是"在作者的好音箱上很沉、在笔记本上没声"。
# 所以量一条硬线：300Hz 以上要占到三成。第一版只占 10%（94% 的能量堆在 60Hz），
# 在笔记本上听起来像"远处有人关了车门"，等于没做。
with wave.open(str(audio.BANK / "stamp.wav")) as _w:
    _x = np.frombuffer(_w.readframes(_w.getnframes()), dtype="<i2").reshape(-1, 2)[:, 0] / 32768.0
_N = 16384
_X = np.abs(np.fft.rfft(_x[:_N])) ** 2
_f = np.fft.rfftfreq(_N, 1 / audio.SR)
_above = float(_X[_f >= 300].sum() / _X.sum())
check("砸印在小喇叭上听得见（300Hz 以上 ≥30%）", _above >= 0.30, f"{_above:.0%}")
check("砸印不削波", float(np.abs(_x).max()) <= 0.99, f"峰值 {np.abs(_x).max():.2f}")

# 三个时刻各画一帧：起手黑场、标题落定、末尾淡出；再加落定那一帧。
# 画不出来通常是某处 alpha 或缩放参数越界，而这一幕一旦抛异常，
# 玩家连界面都进不去 —— 所以它必须自己扛住。
crash = ""
_moments = (0.0, 1.75, splash.SEAL_IN - 0.05, splash.SEAL_FALL + 0.2,
            splash.SEAL_LAND, splash.SEAL_LAND + 0.2, splash.DUR - 0.05)
for _t in _moments:
    try:
        splash.draw(surf, _t)
    except Exception as _e:
        crash = f"{_t}s: {_e}"
        break
check(f"{len(_moments)} 个时刻都画得出来", not crash, crash)

# 亮度对比：0 秒该是近乎全黑，1.75 秒该有字。用平均亮度判，不认像素。
def _lum(t):
    s2 = pygame.Surface((320, 200))
    splash.draw(s2, t)
    a = pygame.surfarray.array3d(s2).astype(float).mean()
    return a

_l0, _l1 = _lum(0.0), _lum(1.75)
check("起手是黑场", _l0 < 22, f"平均亮度 {_l0:.0f}")
check("标题确实出现了", _l1 > _l0 + 6, f"{_l1:.0f} vs {_l0:.0f}")

# 战印是不是真的"到点才出来"：数战印那一块的朱红像素。
# 只测时间常数不够 —— 万一显形那一行被写在循环外面，常数照样是对的。
# 取比值而不是绝对值：上朱线本身就是朱红，会一直躺在画面里，
# 拿绝对数当门槛等于在测"这条线画了没有"，测不到印章。
def _red(t):
    s2 = pygame.Surface((1280, 800))
    splash.draw(s2, t)
    a = pygame.surfarray.array3d(s2).astype(int)
    m = (a[:, :, 0] > 110) & (a[:, :, 1] < 105) & (a[:, :, 2] < 105) & \
        (a[:, :, 0] > a[:, :, 1] * 1.8)
    cx = 1280 // 2 + int(1280 * 0.19)
    return int(m[cx - 130:cx + 130, 270 - 130:270 + 130].sum())

_red_before, _red_after = _red(splash.SEAL_IN - 0.06), _red(splash.SEAL_LAND)
check("战印到点才出现（朱红面积涨 5 倍以上）", _red_after > _red_before * 5,
      f"显形前 {_red_before} → 落定后 {_red_after}")

check("音效时间点递增", all(splash.CUES[i][0] < splash.CUES[i + 1][0]
                     for i in range(len(splash.CUES) - 1)), f"{[c[0] for c in splash.CUES]}")

# 跳过 = 快进到淡出段起点，而不是立刻切场景（否则会闪黑一下）
app.scene = "splash"
app.splash_seen.clear()
app.splash_t0 = pygame.time.get_ticks()
app.skip_splash()
_when = app.splash_time()
check("跳过是快进到淡出段", splash.DUR - splash.FADE - 0.05 <= _when < splash.DUR,
      f"跳后 {_when:.2f}s / 全长 {splash.DUR}s")
# 快进把时间推过了所有音效点。若不清账，下一帧会把钟、鼓、砸印一起补发 ——
# 跳过的人该是安静地进游戏，不是听一声迟到的砸印。
check("跳过不补发音效", len(app.splash_seen) == len(splash.CUES),
      f"已记 {len(app.splash_seen)} / 共 {len(splash.CUES)}")
app.scene = "prepare"

# ============================================================
print()
print("=" * 66)
print("⑧ 十场战役：同一套声音时刻，每场都得有")
print("=" * 66)
# 玩家报的是"每个战役中的音效不统一"。查下来不是音量，是"有的时刻只有部分战役有声音"：
#   · 溃散音（rout）从做出来起一次都没被调用过；
#   · 结算的得胜/败阵鼓（victory/defeat）也没有；
#   · 城破与野战共用同一声 clash。
# 这三处补齐之后，用这一节把"每场都有"钉住 —— 以后加新战役、改剧本，
# 漏掉哪一声都会在这里断，而不是等玩家听出来。
from core import story as storymod

CAMPAIGNS = ("guandu", "chibi", "tongguan", "hefei", "hanzhong",
             "yiling", "jieting", "wuzhangyuan", "xiangfan", "mieshu")

_log = []
_real_play = audio.play


def _rec_play(n, v=0.75):
    _log.append(n)
    return _real_play(n, v)


missing, no_rout, rows = [], [], []
for cid in CAMPAIGNS:
    _log.clear()
    audio.play = _rec_play
    try:
        a2 = App()
        a2.start_campaign(cid)
        a2.do("begin")
        if a2.modal and a2.modal.get("kind") == "tutorial":
            a2.finish_tutorial()
        a2.modal = None
        guard = 0
        while not a2.session.is_over and guard < 20:
            guard += 1
            b = a2.session.beat
            if b:
                raw = next((x for x in storymod.beats(a2.session.cp)
                            if x["id"] == b["id"]), None)
                want = next((o["id"] for o in raw["options"]
                             if o.get("historical")), None) if raw else None
                opts = {o["id"] for o in a2.session.options() if o["available"]}
                if want and want in opts:
                    a2.do("choose", want)
                else:
                    a2.do("skip")
                a2.modal = None
            a2.advance_turn()
            a2.modal = None
        heard = set(_log)
    finally:
        audio.play = _real_play

    need = {"open", "clash", "drum"}          # 开战鼓 / 交战 / 城破或进场
    outcome = heard & {"victory", "defeat"}
    miss = need - heard
    if miss:
        missing.append(f"{cid} 缺 {sorted(miss)}")
    if len(outcome) != 1:
        missing.append(f"{cid} 结局音 {sorted(outcome) or '没有'}")
    if "rout" not in heard:
        no_rout.append(cid)
    rows.append(f"{cid}:{len(heard)}")

check("十场都有开战鼓 / 交战 / 重击", not missing,
      " ".join(missing) if missing else " ".join(rows))
check("十场都听得见溃散（历史线上每一场都有人散）", not no_rout,
      " ".join(no_rout) if no_rout else "十场都响过")

# ============================================================
print()
print("=" * 66)
print("⑨ 混音：环境声压在背景乐之下")
print("=" * 66)
# "风声雨声太大，盖住背景乐" —— 这一条不能靠耳朵验收，得量。
# 量的是 A 计权 RMS（人耳实际听到的响度），不是峰值、也不是裸能量：
# 环境声是宽带噪声，裸 RMS 一高就"响"，但人耳对 1kHz 附近更敏感，
# 所以配乐里的低频鼓明明能量很大，听起来却不吵。A 计权才对得上感受。
from ui import bgm as bgmmod


def _a_rms(path) -> float:
    with wave.open(str(path)) as w:
        n, sr, ch = w.getnframes(), w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(n), dtype="<i2").astype(float) / 32768.0
    if ch == 2:
        x = x.reshape(-1, 2).mean(axis=1)
    X = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    f2 = f ** 2
    ra = (12194 ** 2 * f2 ** 2) / (
        (f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2))
        * (f2 + 12194 ** 2))
    y = np.fft.irfft(np.sqrt(X * np.maximum(ra, 1e-12) ** 2))
    return float(np.sqrt((y ** 2).mean()))


lv = audio.mix_levels()
music = _a_rms(bgmmod.BANK / "calm.wav") * lv["bgm"]
worst = None
for nm in ("wind", "water", "rain", "fire"):
    eff = _a_rms(audio.BANK / f"{nm}.wav") * lv["env"] * lv["trim"].get(nm, 1.0)
    db = 20 * np.log10(max(eff, 1e-9) / max(music, 1e-9))
    if worst is None or db > worst[1]:
        worst = (nm, db)
    check(f"{nm} 至少比背景乐低 4 分贝", db <= -4.0, f"{db:+.1f} dB")
check("最响的一条环境声也没压过音乐", worst is not None and worst[1] <= -4.0,
      f"最响 {worst[0]} {worst[1]:+.1f} dB" if worst else "")

# 环境声压下去之后，音乐不该跟着一起小声 —— 否则只是把整体音量调低了。
check("背景乐推子仍在 0.5 以上", lv["bgm"] >= 0.5, f"{lv['bgm']}")

# ============================================================
print()
print("=" * 66)
print("⑩ 混音器上量一次：环境声真的是按推子响，不是 1.0")
print("=" * 66)
# 上面那一节算的是"应该多响"。这一节验的是"实际多响"。
# 差别不是形式主义：环境声原来用 Sound.play(fade_ms=...) 淡入，
# 淡入的终点是"声道当前音量"（新声道是 1.0），播完再 set_volume 会被曲线盖回去 ——
# 于是配平算得再精细，实际一直在满音量上响。耳朵听到的是"风雨盖住音乐"，
# 而代码里每个常量看起来都是对的。这种错只能从混音器里读回来。
_saved_mute = os.environ.pop("SANGUO_MUTE", None)
try:
    got = audio.init(mute=False)
    check("（dummy 驱动）混音器能起来", got, "起不来就跳过下面那一条不算失败")
    if got:
        audio.stop_all()
        audio.ambient(["wind"])
        pygame.time.wait(700)                     # 让 600ms 的淡入走完
        vols = [pygame.mixer.Channel(i).get_volume()
                for i in range(2, pygame.mixer.get_num_channels())
                if pygame.mixer.Channel(i).get_busy()]
        check("环境声的声道音量 = 推子，不是 1.0",
              bool(vols) and max(vols) <= lv["env"] * 1.3,
              f"读到 {[round(v, 3) for v in vols]} / 应为 {lv['env']}")
        audio.stop_all()
finally:
    if _saved_mute is not None:
        os.environ["SANGUO_MUTE"] = _saved_mute

# ============================================================
print()
print(f"通过 {OK} 项，失败 {BAD} 项")
if BAD:
    print("音效/动画/预警自检未通过 [FAIL]")
    sys.exit(1)
print("音效/动画/预警自检通过 [OK]")
