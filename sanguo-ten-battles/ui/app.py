"""
应用层：把 core 的引擎接到 pygame 上。

三件事必须分清，否则这个文件会很快写成一团：
    scene     当前在哪一屏（prepare 准备界面 / game 战役界面）
    session   战役会话（core/game.py）—— 唯一的事实来源
    snap      每帧取一次的快照 —— 界面只读它，不直接读 cp
    modal     当前弹窗 —— 界面的"临时状态"，不存档

为什么每帧取一次快照，而不是让绘制函数自己读 cp：
  pygame 每帧重画。如果每个部件都自己遍历一遍军队、算一遍总兵力，
  6 支部队 × 每帧 60 次，很快就会掉帧。快照只算一次，谁来都读它。

两段式界面（第 7 步加的准备界面）：
  prepare 屏不进游戏引擎，也不读 snap —— 它只读目录（data/campaigns/index.json）。
  这样"还没开局"和"正在打"两种状态不会互相污染：
  session 为 None 时就是准备阶段，任何界面代码都不该去碰它。

第 8 步把两屏变成四屏，中间的 prologue / slots 故意做成**独立场景**而不是弹窗：
  prepare  选战役
  prologue 读前情（开局前必须经过，但按一次键就能跳过——玩家想快点开打也行）
  slots    存档位（存档和读档共用，只有 mode 不同）
  game     战役本身
  为什么不做成弹窗：弹窗要么压住底下的战况，要么得算"哪一层能点"。
  独立场景只有"当前这一屏"一个命中区，不会出现"点了没反应，其实点在底下那层"。

强制弹窗（方案 A）的完整规则在这里：
  ① 有未决断的节点 → 自动弹窗，且"结束回合"被拦下
  ② 弹窗里除了选项，必须有"不决（此事遂废）"这个出口
     —— 否则玩家永远不可能错过节点，"不介入 → 被兵力碾过"这条路就走不到了
  ③ 关窗（ESC）只关窗、不拦结束回合的再次尝试；下次点结束回合会重新弹。
     弹窗里不再放"稍后再议"按钮——它和"不决（此事遂废）"并排时，玩家分不清
     哪个是"这次不做"、哪个是"过会再说"，犹豫被问了两遍。留 ESC 一条路就够。
"""

from __future__ import annotations

import os
import sys

import pygame

from core import fxbus
from core import scenario
from core.entities import ArmyState
from core import progress as progressmod
from core import score as scoremod
from core import settings as pref
from core.game import GameSession
from core import save as savemod
from ui import audio, fx
from ui import theme
from ui import history, prepare, prologue, scene, slots, splash, tutorial

W, H = scene.W, scene.H

MODAL_ACTIONS = {"choose", "skip", "close_modal", "attack_go", "restart", "menu",
                 "quit", "quit_save", "quit_now", "tut_next", "tut_prev", "tut_never",
                 "open_history", "raid_go", "omen_go"}


class App:
    def __init__(self, slot: str = "slot1"):
        # 混音器的采样率必须在 pygame.init() 之前定死，否则拿到的是默认值，
        # 合成好的 wav 会被重采样一遍，蹄声会发闷。
        audio.pre_init()
        pygame.init()
        self.screen = pygame.display.set_mode((W, H))
        pygame.display.set_caption("三国 · 十大战役")
        self.clock = pygame.time.Clock()
        self.slot = slot

        # ---- 入场动画 ----
        # 每次启动都放一遍（玩家要求），但给了两种跳过：
        #   · 玩家自己按任意键 / 点鼠标 —— 不是硬切，是把时间轴快进到淡出段
        #   · 环境变量 SANGUO_SKIP_SPLASH —— 给测试和批处理用，别让 20 个用例各等 3 秒
        self.splash_t0 = pygame.time.get_ticks()
        self.splash_seen = set()
        skip = bool(os.environ.get("SANGUO_SKIP_SPLASH"))

        # ---- 准备界面 ----
        self.scene = "prepare" if skip else "splash"   # splash | prepare | prologue | slots | game
        self.catalog = scenario.load_index()
        self.pick = next((c["id"] for c in self.catalog if c["available"]),
                         self.catalog[0]["id"] if self.catalog else "")
        self._brief_cache = {}
        # 每一战各记一个"你要执谁"。不选就用剧本原势力。
        # 为什么按战役分开记、而不是一个全局 self.role：
        #   玩家在官渡试了袁绍，退回去看赤壁，不该把赤壁也变成袁绍 ——
        #   每场战役的可选方不一样，串味了会点出一个不存在的势力。
        self.roles = {}
        self.save_exists = savemod.any_exists()
        self.save_count = sum(1 for s in savemod.list_slots() if s["exists"])

        # ---- 存档位 ----
        self.slot = slot                # 最近用过的槽（F5 快存走这里）
        self.slotmode = "load"          # save | load
        self.slot_return = "prepare"    # 从哪一屏进来的，关掉就回哪一屏
        self.slot_list = savemod.list_slots()
        self.slot_confirm = None        # ("save"|"del", slot)：等待第二次确认的那个槽

        # ---- 前情提要 ----
        self.prologue = None

        # ---- 战役 ----
        self.session = None
        self.campaign_id = ""
        self.snap = {"armies": [], "cities": [], "factions": [], "log": []}
        fxbus.clear()
        fx.FX.clear()
        audio.stop_all()
        self.selected = None
        self.modal = None
        self.toast = ("", 0)
        self.running = True
        # 只在网页版上重试混音器：桌面的失败通常是真没声卡，重试也没用；
        # 浏览器则是"玩家还没动手"，动手之后就成了 —— 两者要分开对待。
        self._audio_retry = sys.platform == "emscripten"

        # 第一帧之前的点击可能先到（事件循环在布局之前），所以先给一个空布局，
        # 否则 on_click 会撞上 "AttributeError: lay"。
        self.lay = {"buttons": [], "army_rows": [], "city_hits": [], "modal": None}
        self._pending_attack = None
        self._pending_raid = None
        # 这一旬已经掷出、还没落地的天时预警单（见 end_turn / commit_turn）。
        # 不存档：它是"这一次点击"的中间状态，读档时不该存在。
        self._pending_plans = []
        # 被玩家用 ESC 关掉、暂时不想再看的那条决断（只记 id，不记"永远不看"）。
        self._beat_muted = None

        # ---- 背景乐 ----
        # 打起来的这段时间放"总攻"，其余按局势在"整备 / 劣势"之间选。
        # 用"到什么时候"而不是"现在是不是"，因为一次攻城的动画能演十几秒，
        # 而战报弹窗是之后才出现的 —— 音乐得跟着画面走，不是跟着回合走。
        self._clash_until = 0
        self._city0 = None              # 开局有几座城：丢城是"劣势"最硬的一条信号

        # 弹窗压到什么时候才允许出现。
        # 攻城、劫粮、回合结算都会立刻产生一个弹窗，而攻击动画刚放了个头 ——
        # 弹窗一盖，玩家根本没看见"我的兵打上去了"。所以先把弹窗按住一秒多，
        # 让动画演完。按住的是"画"，不是"状态"：modal 仍然在，逻辑不受影响。
        self._modal_hold = 0

        # 本回合是否还要自动弹决断（ESC 关掉之后不再自动弹，避免烦人）
        self.auto_beat = True

        # ---- 操作指引 ----
        # 偏好从 data/settings.json 读，**不进存档**（见 core/settings.py）。
        # tut_page 是界面临时状态：翻到第几页，不存盘，也不该存。
        self.settings = pref.load()
        self.sound_on = bool(self.settings.get("sound", True))
        audio.init(mute=not self.sound_on)
        self.tut_page = 0
        # 这回合已经打过仗了（提示条据此从"点城"切到"结束回合"）。
        # 不存盘：它只影响一句提示，存了反而要在读档时对一次表。
        self.acted_turn = 0

        # ---- 战绩 / 战史 ----
        # progress 是"这个人的履历"（跨局累积，不跟着存档走）；
        # review_rows / score_ev 是"这一局的复盘"，通关时算一次，进战史屏要用。
        self.progress = progressmod.load()
        self.running_games = {}
        self.review_rows = []
        self.score_ev = {}
        self.history_view = None
        self.history_page = 0
        self.refresh_progress()

    # ---------------- 小工具 ----------------
    def say(self, msg: str, ms: int = 2400):
        self.toast = (msg, pygame.time.get_ticks() + ms)

    def refresh(self):
        if self.session is None:
            return
        self.snap = self.session.snapshot()
        self._sync_ambient()

    # ---------------- 声音 / 动画 ----------------
    def _color_of(self, fid: str):
        for f in self.snap.get("factions", []):
            if f["id"] == fid:
                return scene.hex_rgb(f["color"])
        return theme.GOLD

    def _city_has(self, city_id: str, attr: str) -> bool:
        """这座城有没有某个属性（水 / 关 / 大仓）。动画据此决定要不要加水波。"""
        if self.session is None:
            return False
        c = self.session.cp.cities.get(city_id)
        return bool(c is not None and getattr(c, attr, False))

    def _sync_ambient(self):
        """
        按当前天气决定"一直响的那一层"。

        为什么要每帧同步、而不是在事件里切换：
          天气会被很多地方改写（剧情、季风、随机事件、读档），
          在每一处都记得"顺手换一下环境音"必漏。这里只认最终状态，
          谁改的、改了几次，都不影响 —— 对了就是对了。
        """
        if not audio.enabled():
            return
        names = []
        w = str(self.snap.get("weather", ""))
        if w == "雨":
            names.append("rain")
        elif w in ("大风", "北风", "东南风"):
            names.append("wind")
        # 水城：赤壁这种沿江战场，底噪里得有水，否则"水战"只是个标签
        if self.session is not None and any(
                getattr(c, "water", False) for c in self.session.cp.cities.values()):
            names.append("water")
        audio.ambient(names)

    def _map_state(self) -> dict:
        """取一份"谁占哪座城、各有多少兵"的索引，用来比较一次选择前后的变化。"""
        if self.session is None:
            return {}
        cp = self.session.cp
        return {
            "owner": {c.id: c.faction_id for c in cp.cities.values()},
            "troops": {a.id: a.troops for a in cp.armies.values()},
            "loc": {a.id: a.location for a in cp.armies.values()},
            "state": {a.id: a.state.value for a in cp.armies.values()},
        }

    def _routed_since(self, before: dict, after: dict) -> list:
        """
        这一段时间里"刚刚散掉"的部队 id。

        为什么要单独一份、而不是搭在"掉了多少兵"上面：
          溃散不一定是打没的。主将阵亡、士气归零、弃城而走，兵可以一个没少，
          旗先倒了。原来那段代码把"溃散"塞在"掉兵超过 6%"的循环里，
          于是这几类溃散一辈子不会响一声，也不会演倒旗 —— 街亭就是这样：
          马谡是"上山断水"散的，不是被打光的。
        """
        old = before.get("state") or {}
        out = []
        for aid, st in (after.get("state") or {}).items():
            if st == "溃散" and old.get(aid) not in (None, "溃散"):
                out.append(aid)
        return out

    def diff_fx(self, before: dict) -> None:
        """
        比较"做这次选择之前"和"之后"，把变化演出来。

        为什么要用比较、而不是让每个剧情选项自己声明要播什么动画：
          剧情的效果字段有七八种（改城、改兵、改粮、改士气、加旗标…），
          每加一种就要记得回来补动画，迟早会漏。而"城换了主人""这支部队少了三成人"
          是最终事实 —— 从事实反推动画，不管效果是怎么写出来的，都不会漏。
          这也是为什么它同样适用于读档、剧情、AI 行动，而不只是决断。
        """
        after = self._map_state()
        if not before or not after:
            return
        heard = False
        routed = False
        # 先看"谁散了"。这一段必须独立于下面的掉兵：不流血的溃散也要演、也要响。
        for aid in self._routed_since(before, after):
            loc = after["loc"].get(aid) or ""
            fx.FX.rout(loc)
            routed = True
        for cid, owner in after["owner"].items():
            old = before["owner"].get(cid)
            if old is not None and old != owner:
                col = self._color_of(owner)
                fx.FX.take(cid, col)
                fx.FX.banner(cid, col)
                heard = True
        for aid, troops in after["troops"].items():
            old = before["troops"].get(aid, troops)
            if old <= 0 or troops >= old:
                continue
            lost = old - troops
            if lost / old < 0.06:          # 伤几百人不值得演一场戏
                continue
            loc = after["loc"].get(aid) or ""
            fid = None
            for a in self.snap.get("armies", []):
                if a["id"] == aid:
                    fid = a["faction"]
            col = self._color_of(fid) if fid else theme.CINNABAR
            if loc:
                fx.FX.clash(loc, col, win=False)
            heard = True
        # "散"也算"有事发生"：原来这里的门槛是 heard（换城或掉兵），
        # 断水断粮散的部队一个兵没少，于是既不演也不响 —— 街亭就是这么静掉的。
        if heard or routed:
            # 溃散不播刀兵声，播人声噪：一支部队散掉的声音和两支在打是两回事。
            # 原先这里一律播 clash，于是"整军崩溃"听起来跟"又打了一仗"没差别，
            # 而音库里的 rout 一直没人用过。
            audio.play("rout" if routed else "clash", 0.75 if routed else 0.6)

    def hold_modal(self, ms: int = 1200):
        """把弹窗压后 ms 毫秒出现，先让动画演完。"""
        self._modal_hold = pygame.time.get_ticks() + max(0, ms)

    def consume_fx(self):
        """
        把引擎广播的战事变成画面上的动作 + 声音。

        为什么统一在这里消费，而不是每个调用点自己播：
          玩家攻城、AI 攻城、剧情触发的攻城走的是同一个 battle，
          分开写就会漏掉 AI 那一路 —— 而"敌军动了"恰恰是玩家最该看见的。
        """
        events = fxbus.drain()
        if not events:
            return
        # 有交战或劫粮，就把"总攻"这一段压上来，压到战事演完为止。
        # 时长 14 秒：行军线 + 交战 + 可能还有一次城破，够演完一波。
        if any(e.get("kind") in ("battle", "raid") for e in events):
            self._clash_until = pygame.time.get_ticks() + 14000
        played = set()
        for e in events:
            kind = e.get("kind")
            if kind == "battle":
                city = e.get("city") or ""
                if not city or city not in self.session.cp.cities:
                    continue
                col = self._color_of(e.get("faction"))
                src = e.get("from_city") or ""
                if src and src != city:
                    fx.FX.march(src, city, col, label=e.get("army_name", ""))
                fx.FX.clash(city, col, win=bool(e.get("won", True)))
                if self._city_has(city, "water"):
                    fx.FX.wave(city)
                if e.get("taken"):
                    fx.FX.take(city, col)
                    fx.FX.banner(city, col)
                    # 城破和野战要能听出分别：野战是一阵刀兵，城破是刀兵之后再塌一声。
                    # 原先两者都只有 clash，攻下一座有守军的城，听起来"只是又打了一仗"。
                    # 用战鼓而不新做一个"城门"音：鼓本来就在音库里，低频那一记
                    # 压在刀兵声下面正好是"门被撞开"的分量，不必为它再多一个 wav。
                    if e.get("defender") and "break" not in played:
                        audio.play("drum", 0.62)
                        played.add("break")
                if "clash" not in played:
                    audio.play("clash", 0.85)
                    played.add("clash")
                if e.get("taken") and not e.get("defender") and "march" not in played:
                    # 空城：不播刀兵声，播马蹄 —— 这是"进驻"，不是"攻下"
                    audio.play("march", 0.55)
                    played.add("march")

            elif kind == "raid":
                col = self._color_of(e.get("faction"))
                src, dst = e.get("from_city") or "", e.get("city") or ""
                if src and dst:
                    fx.FX.raid(src, dst, col)
                if e.get("hit"):
                    audio.play("fire", 0.5)
                if "raid" not in played:
                    audio.play("raid", 0.8)
                    played.add("raid")

            elif kind == "weather":
                new = str(e.get("weather", ""))
                # 天时变了要"说一声"，但只该是一声提示，不是又起了一层底噪。
                # 0.28 是量出来的：风声的 A 计权 RMS 是 0.0684，配平后再乘 0.28
                # 约 0.019，大约是背景乐的两倍 —— 听得见"起风了"，不盖住音乐。
                if new in ("大风", "北风", "东南风"):
                    audio.play("wind", 0.28)
                elif new == "雨":
                    audio.play("rain", 0.28)

    def selected_army(self):
        return next((a for a in self.snap.get("armies", []) if a["id"] == self.selected), None)

    def reach_set(self):
        """选中部队本回合能打到的敌城（画朱红虚线用）。"""
        a = self.selected_army()
        if not a:
            return set()
        return set(self.session.reach_cities(a["id"]))

    # ---------------- 战绩 / 进度 ----------------
    def refresh_progress(self):
        """
        从存档里整理出"哪几场战役正打到一半"，再叠上成绩记录。

        为什么不把"打到第几回合"也写进 progress.json：
          那是存档的属性（读档就回到那一刻），不是履历。
          写两份必然不一致 —— 玩家删了存档，进度还留着"第 7 回合"，
          点进去却没有档，这比不显示更让人困惑。
        """
        self.progress = progressmod.load()
        self.running_games = {}
        for s in savemod.list_slots():
            if not s.get("exists") or s.get("broken"):
                continue
            m = s.get("meta") or {}
            cid = m.get("campaign_id") or ""
            if not cid or m.get("winner"):
                continue                       # 已分出胜负的存档不算"进行中"
            turn = int(m.get("turn") or 0)
            if turn > self.running_games.get(cid, 0):
                self.running_games[cid] = turn

    def campaign_badge(self, cid: str) -> dict:
        """准备界面每行右上角那一段。四种状态，按优先级：

        先看"有没有打到一半的档"，再看"通关过没有" ——
        玩家正打到第 7 回合，最想看到的是"接着打"，而不是上次的旧成绩。
        """
        rec = self.progress.get(cid) or {}
        turn = self.running_games.get(cid, 0)
        if turn:
            return {"text": f"进行中 · 第 {turn} 回合", "col": theme.JADE}
        if rec.get("cleared"):
            return {"text": f"最高 {rec.get('best_grade') or '-'} · {rec.get('best_score', 0)}",
                    "col": theme.GOLD}
        if rec.get("runs"):
            return {"text": f"未通关 · 已试 {rec['runs']} 局", "col": (196, 150, 130)}
        return {"text": "未 开 局", "col": theme.INK_DIM}


    # ---------------- 准备界面：开局 / 读档 ----------------
    def role_of(self, cid: str, roles=None) -> str:
        """
        这一战你打算执谁。没选过就回剧本原势力（正史视角）。

        为什么要把"没选过"和"选了原势力"分开：
          玩家可能先点袁绍看一眼，再点回曹操 —— 那时 roles 里存的是 wei，
          和"从没选过"其实是一回事。所以判断标准只有一个：
          存的那个 id 是否还在这份可选清单里；在就用，不在就回默认。
        """
        if roles is None:
            meta = next((c for c in self.catalog if c["id"] == cid), None)
            if meta is None or not meta["available"]:
                return ""
            try:
                roles = scenario.roles(scenario.load(meta["file"]))
            except Exception:
                return ""
        fid = self.roles.get(cid, "")
        if fid and any(r["faction"] == fid for r in roles):
            return fid
        # 默认回剧本原稿那一方（"base"），不是"兵力最多的那一方"。
        # 灭蜀里钟会十二万、邓艾三万，按兵力挑会默认成钟会 ——
        # 玩家没点任何东西，开的却是另一场戏。
        return next((r["faction"] for r in roles if r.get("base")),
                    roles[0]["faction"] if roles else "")

    def set_role(self, cid: str, fid: str) -> None:
        """准备界面点了一方。只记下选择，真正的换人发生在 start_campaign。"""
        self.roles[cid] = fid

    def start_campaign(self, cid: str = "", with_prologue: bool = True,
                       role: str = "") -> bool:
        """
        从准备界面进入一场战役。

        这里刻意把"能不能开"的三种情况分开报，而不是统一一句"无法开始"：
        目录里没有 / 尚未编成 / 剧本文件坏了 —— 玩家需要知道到底卡在哪一步。

        with_prologue：正常开局先看前情提要；「再战一场」则直接进战场
        （同一场战役的前情已经读过一遍了，再念一次只是挡路）。

        role：你要执哪一方。空 = 剧本原势力（正史视角）。
        """
        cid = cid or self.pick
        meta = next((c for c in self.catalog if c["id"] == cid), None)
        if meta is None:
            self.say("目录里没有这一战")
            return False
        if not meta["available"]:
            self.say(f"《{meta['name']}》尚未编成 —— 目前可玩的是官渡之战")
            return False
        try:
            cp = scenario.load(meta["file"])
        except Exception as e:
            self.say(f"剧本载入失败：{e}")
            return False

        # 选了谁就在开局前定下来。GameSession 会把 rules.玩家势力 换成这一方，
        # 于是 AI、胜负、评分、存档摘要四处自动跟着换人 —— 不需要各处再加判断。
        role = role or self.role_of(cid, scenario.roles(cp))
        if role and role not in cp.factions:
            role = ""

        self.session = GameSession(cp, role)
        self.campaign_id = cid
        # 换一局就把上一局的余音和一地火星清掉。
        # 不清的后果很具体：上一局乌巢在烧，新一局开局就看见自己城头冒烟。
        fxbus.clear()
        fx.FX.clear()
        self._pending_plans = []
        self._beat_muted = None
        self._city0 = len(self.session.cp.cities_of(self.session.player))
        self.prologue = prologue.view(cp)
        # 按下"开始战役"这一刻就该有分量。原来这里只有一声 45 毫秒的轻响，
        # 和点开一个下拉框没什么两样 —— 一场仗不该这么开场。
        audio.play("open", 0.85)
        if with_prologue and self.prologue is not None:
            self.scene = "prologue"
            self.selected = None
            self.modal = None
            self.refresh()
            pygame.display.set_caption(f"三国 · {cp.name}")
            return True
        self.enter_game(entry=False)
        return True

    def enter_game(self, entry: bool = True):
        """
        真正进战场。前情提要按「入局」之后走这里，读档也走这里（读档不念前情）。

        entry：要不要补一记进场的鼓。从「开始战役」直接进来的那一趟不补 ——
        三通鼓刚响完（间隔不到半秒），再叠一记只会糊成一团；
        而读前情后按「入局」，中间隔了几十秒，这一记正好把注意力收回来。
        """
        if self.session is None:
            return
        self.scene = "game"
        self.prologue = None        # 前情已经读过了，留着只会在别的场景里被误读
        self.history_view = None    # 上一局的战史不能留到下一局
        self.selected = None
        self.modal = None
        self.auto_beat = True
        self.acted_turn = 0
        self.refresh()
        pygame.display.set_caption(f"三国 · {self.session.cp.name}")
        if entry:
            audio.play("drum", 0.5)

        # 第一次进战场：先讲怎么点，再放决断。
        # 反过来（先弹决断）是最糟的顺序 —— 玩家一边读剧情一边找不到按钮，
        # 读完还不敢点，因为不知道点了会发生什么。
        if not self.settings.get("tutorial_seen", False):
            self.tut_page = 0
            self.modal = {"kind": "tutorial"}
            return
        self._open_pending_beat()

    def finish_tutorial(self):
        """
        关掉引导，并把"看过了"记到 data/settings.json。

        为什么记在这里而不是记进存档：
          写进存档的话，下一局开新档又会弹一遍（新档没有这个字段）；
          读旧档回来又会再弹一遍（旧档里也没有）。偏好不属于任何一局。
        """
        self.tut_page = 0
        self.settings["tutorial_seen"] = True
        pref.put("tutorial_seen", True)
        self._close_modal()

    def resume(self) -> bool:
        """
        「继续存档」：不是直接读 slot1，而是打开存档位让玩家自己挑。

        原来写死 slot1 是个坑——玩家在槽 3 存了进度，点「继续存档」读到的是槽 1，
        进去发现不是自己那局，还以为存档坏了。
        """
        self.slot_list = savemod.list_slots()
        if not any(s["exists"] for s in self.slot_list):
            self.say("还没有任何存档 —— 开局后按 F5 可存")
            return False
        self.open_slots("load")
        return True

    def back_to_menu(self):
        """回准备界面。会话直接丢掉 —— 想留着就先存档，这条提示要明确。"""
        self.scene = "prepare"
        self.session = None
        self.prologue = None
        self.history_view = None
        self.selected = None
        self.modal = None
        self.snap = {"armies": [], "cities": [], "factions": [], "log": []}
        fxbus.clear()
        fx.FX.clear()
        audio.stop_all()
        self.refresh_progress()
        self.save_exists = savemod.any_exists()
        self.save_count = sum(1 for s in savemod.list_slots() if s["exists"])
        pygame.display.set_caption("三国 · 十大战役")

    # ---------------- 存档位 ----------------
    def open_slots(self, mode: str = "load"):
        if mode == "save" and (self.session is None or self.session.is_over):
            self.say("此刻没有可以保存的进度")
            return
        self.slotmode = mode
        self.slot_return = self.scene if self.scene in ("prepare", "game") else "prepare"
        self.slot_list = savemod.list_slots()
        self.slot_confirm = None
        self.scene = "slots"

    def close_slots(self):
        self.slot_confirm = None
        self.slot_list = savemod.list_slots()
        # 只有"当前就在存档屏"时才换屏。F5 快存也会调到这里，
        # 那时候人在战场上，不该被一脚踢回菜单。
        if self.scene != "slots":
            return
        back = self.slot_return or "prepare"
        if back == "game" and self.session is None:
            back = "prepare"
        self.scene = back

    def slot_save(self, slot: str) -> bool:
        if self.session is None:
            self.say("没有正在进行的战役")
            return False
        savemod.save_session(self.session, slot)
        self.slot = slot
        self.refresh_progress()
        self.save_exists = True
        self.save_count = sum(1 for s in savemod.list_slots() if s["exists"])
        turn = self.session.cp.turn
        self.close_slots()
        self.say(f"已存入 {savemod.slot_label(slot)} · 第 {turn} 回合")
        return True

    def slot_load(self, slot: str) -> bool:
        s = savemod.load_session(slot)
        if s is None:
            # 两种情况都落到这里：文件被外面删了、或者内容坏了。
            # 不能说"读档成功"再崩，也不能默默什么都不做。
            self.say(f"{savemod.slot_label(slot)} 读不出来（文件损坏或已被删除）")
            self.slot_list = savemod.list_slots()
            return False
        self.session = s
        self.campaign_id = s.cp.id
        fxbus.clear()
        fx.FX.clear()
        self._pending_plans = []
        self._beat_muted = None
        self._city0 = len(self.session.cp.cities_of(self.session.player))
        self.slot = slot
        self.prologue = None
        self.close_slots()
        # 读档不算开战：给一段收着的三通鼓，听得见"战场回来了"，
        # 又不至于每读一次档都像重新宣战。
        audio.play("open", 0.5)
        self.enter_game(entry=False)
        self.say(f"已读 {savemod.slot_label(slot)} · 第 {s.cp.turn} 回合")
        return True

    def slot_delete(self, slot: str) -> bool:
        savemod.delete_session(slot)
        self.refresh_progress()
        self.slot_list = savemod.list_slots()
        self.save_exists = savemod.any_exists()
        self.save_count = sum(1 for s in savemod.list_slots() if s["exists"])
        self.say(f"{savemod.slot_label(slot)} 已清空")
        return True

    # ---------------- 弹窗 ----------------
    def open_beat(self):
        b = self.snap["beat"]
        if b is None:
            self.say("此刻没有待决断之事")
            return
        self.modal = {"kind": "beat"}

    def _open_pending_beat(self):
        b = self.snap.get("beat")
        # 玩家自己按下 ESC 关掉的那一条，别再立刻弹回来 ——
        # 见 _close_modal 里的说明。
        if b is not None and b.get("id") != self._beat_muted and not self.session.is_over:
            self.modal = {"kind": "beat"}
            return True
        return False

    def _close_modal(self):
        m = self.modal
        self.modal = None
        self.refresh()
        if m and m.get("kind") == "quit":
            # 从「退出」里退回来，就回到按 ESC 之前的样子。
            # 不能走下面那条"关一个再弹下一个"的路：玩家刚说了"再打一会"，
            # 转头就被一张决断弹窗糊在脸上，等于没让他回来。
            return
        if m and m.get("kind") == "beat":
            # 关掉决断之后**不要**马上又弹出来。原来这里无条件重开，
            # 于是 ESC 看上去像坏了：按一下关、同一帧又开，玩家会以为程序卡住，
            # 只好老老实实做完决断 —— 这也是"想过回合才能退出"的由来之一。
            # 现在记下这一条的 id，等新的一回合、或者他自己点右上「待决断」再看。
            if self.snap.get("beat"):
                self._beat_muted = self.snap["beat"]["id"]
                self.say("决断可以稍后再做：右上「待决断」随时能打开，推进回合会作废它")
            return
        self._open_pending_beat()      # 一回合有两件事时，关一个再弹下一个

    # ---------------- 动作 ----------------
    def do(self, action: str, payload=None):
        if action == "start":
            cid = payload or self.pick
            self.start_campaign(cid, role=self.role_of(cid))
        elif action == "begin":
            self.enter_game()
        elif action == "resume":
            self.resume()
        elif action == "slots_save":
            self.open_slots("save")
        elif action == "slots_load":
            self.open_slots("load")
        elif action == "menu":
            self.back_to_menu()
        elif action == "end_turn":
            self.end_turn()
        elif action == "save":
            self.slot_save(self.slot)          # 快捷键 F5：存最近用过的槽
        elif action == "load":
            self.slot_load(self.slot)          # 快捷键 F9：读最近用过的槽
        elif action == "open_beat":
            self.open_beat()
        elif action == "open_history":
            self.open_history()
        elif action == "hist_back":
            self.close_history()
        elif action == "hist_prev":
            self.history_page = max(0, self.history_page - 1)
        elif action == "hist_next":
            n = len(history.build_pages(self.history_view or {}))
            self.history_page = min(max(0, n - 1), self.history_page + 1)
        elif action == "sound_toggle":
            want = not self.sound_on
            got = audio.enable() if want else audio.toggle()
            self.sound_on = bool(got)
            if want and not got:
                self.say("这台机器放不出声（没有可用的声卡），先当静音玩")
                return
            self.settings["sound"] = self.sound_on
            pref.save(self.settings)
            self.say("音效已开" if self.sound_on else "音效已关")
        elif action == "help":
            self.modal = {"kind": "help"}
        elif action == "tut_next":
            if self.tut_page >= tutorial.PAGES_N - 1:
                self.finish_tutorial()
            else:
                self.tut_page += 1
        elif action == "tut_prev":
            self.tut_page = max(0, self.tut_page - 1)
        elif action == "tut_never":
            self.finish_tutorial()
        elif action == "set_state":
            aid, st = payload
            ok, msg = self.session.set_state(aid, st)
            self.refresh()
            # 这里曾经单独播一记"叮"，用来强调"令下出去了"。
            # 玩过几局就发现它反而露怯：整局有几十次点部队，每次都比别的按钮响一档，
            # 听感上像每道令都要"郑重宣布"一次 —— 而真实的手感是"按下去了"。
            # 所以现在交给 tap() 里那声统一的轻响，按钮就是按钮。
            if ok:
                before = self.session.cp.armies.get(aid)
                if st == "发兵" and before is not None:
                    # 声音交给那声轻响，画面给城上一圈集结的涟漪 ——
                    # "按下了"和"兵动了"分开说，比一声更响的提示清楚。
                    if before.location:
                        fx.FX.rally(before.location, self._color_of(before.faction_id))

            self.say(msg if not ok else f"{msg}")
        elif action == "raid":
            self.open_raid(payload)
        elif action == "raid_go":
            self.do_raid(payload)
        elif action == "choose":
            before = self._map_state()
            ok, res = self.session.choose(payload)
            self.refresh()
            # 决断原先用最高一档的"叮"（0.8），想压出"一锤定音"。
            # 实际听下来，这一声和整个界面的语气断了：别处都是木头"嗒"，
            # 这里突然一记金属铃，像换了个游戏。分量该由后面的结果文告去给。
            if ok:
                self.diff_fx(before)
            if ok:
                self.say(f"【{res['title']}】{res['label']}")
                self.modal = None
                self._open_pending_beat()
            else:
                self.say(res.get("error", "这个选项现在不能选"))
        elif action == "skip":
            ok, msg = self.session.skip()
            self.refresh()
            # 同一个弹窗里的"不决"，当然和上面两个选项同一声 —— 三行按钮两种声音，
            # 玩家会以为"不决"是个特殊开关。
            if ok:
                self.say(msg + "（史书不会替你决定）")
                self.modal = None
                self._open_pending_beat()
            else:
                self.say(msg)
        elif action == "close_modal":
            self._close_modal()
        elif action == "omen_go":
            # 看完预警：落地 + 结算。这一步之后才真正扣兵扣粮。
            self.modal = None
            self.commit_turn()
        elif action == "attack_go":
            aid, cid = payload if payload else self._pending_attack
            ok, res = self.session.attack(aid, cid)
            if ok:
                self._clash_until = pygame.time.get_ticks() + 12000
            self.refresh()
            self.consume_fx()
            if fx.FX.busy():
                self.hold_modal(1300)
            if ok:
                # 记下"这回合已经用兵过"。提示条据此把第三步换成第四步，
                # 否则玩家出完兵还会看到"点敌城出战"，以为没打成。
                self.acted_turn = self.snap.get("turn", 0)
            self.selected = None
            if ok:
                self.modal = {"kind": "battle", "title": "战 报", "lines": res["msgs"]}
            else:
                self.modal = None
                self.say(res.get("error", "无法出战"))
        elif action == "restart":
            # 重开当前这一场（不是写死官渡）：十大战役接进来之后这条才不会错。
            # 不再放前情提要 —— 这一场的前情刚读过，重开时再念一遍只是挡路。
            self.start_campaign(self.campaign_id or "guandu", with_prologue=False)
            if self.session is not None:
                self.say("重开一局")
        elif action == "quit":
            # 结算面板上的「退出」是"看完了，走了"，直接退；
            # 战场上的「退出」得先问一句 —— 这游戏不自动存档，
            # 按错一次就是几回合白打，而这个错没法撤销。
            if self.scene == "game" and self.session is not None and not self.session.is_over:
                self.modal = {"kind": "quit",
                              "slot": self.slot,
                              "text": f"回首页前存一份？存到「{savemod.slot_label(self.slot)}」，"
                                      f"下次从这里接着打。",
                              "note": "这一局不会自动存档 —— 直接回去，场上这些兵就散了。"
                                      "（回到战役列表。要关掉程序，在首页按「退出」。）"}
            else:
                self.running = False
        elif action == "quit_save":
            # 「退出」退出的是**战场**，不是程序：回到首页，那里才有真正关掉游戏的按钮。
            # 这样一颗按钮只有一个意思，不会出现"点错了就整个程序没了"。
            self.slot_save(self.slot)
            self.back_to_menu()
            self.say(f"已存入 {savemod.slot_label(self.slot)}，下次从这里接着打")
        elif action == "quit_now":
            self.back_to_menu()
            self.say("已回首页（未存档）")

    def end_turn(self):
        if self.session.is_over:
            return
        if self.snap["beat"] is not None:
            self.modal = {"kind": "beat"}
            self.say("还有 1 件待决断之事：先做个决断，或明确「不决」")
            return

        # 第一步：只掷不落地，先把这一旬的天时报出来。
        # 有意外就停在这里等玩家按「继续」；没有就直接结算。
        # 这个顺序不能反 —— 先结算再弹窗，就成了"已经亏完了才通知你"。
        pre = self.session.begin_turn()
        self._pending_plans = list(pre.get("events") or [])
        alert = list(pre.get("alert") or [])
        if alert:
            self.modal = {"kind": "omen", "plans": alert,
                          "turn": self.snap["turn"]}
            return
        self.commit_turn()

    def advance_turn(self):
        """
        走完一整个回合，遇到预警自动确认。

        给自检和批量模拟用：它们不点界面，但流程必须和真人一致 ——
        先看预警、再结算。若在脚本里绕过 begin_turn 直接 next_turn，
        测的就不是玩家真正走的那条路了。
        """
        self.end_turn()
        if self.modal and self.modal.get("kind") == "omen":
            self.do("omen_go")
        return self.session.last if self.session else {}

    def commit_turn(self):
        """第二步：照预警单落地，结算，判定胜负。"""
        plans, self._pending_plans = self._pending_plans, []
        self._beat_muted = None          # 新的一回合，之前按 ESC 压下去的那条不再压
        before = self._map_state()       # 结算前的一瞬，用来认"这一旬谁散了"
        rep = self.session.next_turn(plans)
        self.selected = None
        self.refresh()
        self.consume_fx()
        # 溃散不一定有 battle 事件：饿散的、士气归零的、弃城走的都不打一仗。
        # 这里按前后状态差补一次（只响一声，不按人数叠）——否则"全军溃散"
        # 在遭遇战里听得见、在断粮里听不见，同一件事两种声音。
        routed = self._routed_since(before, self._map_state())
        if routed:
            first = self.session.cp.armies.get(routed[0])
            if first is not None and first.location:
                fx.FX.rout(first.location)
            audio.play("rout", 0.75)
        if fx.FX.busy():
            self.hold_modal(1600)

        if rep.get("error"):
            self.say(rep["error"])
            return

        if rep["over"]:
            self.modal = self._over_modal()
            self._play_outcome()
            # 成绩只在这里记一次 —— 打完的这一局才算履历。
            # 不放在 _over_modal 里：从战史返回结算时也会调到它，
            # 那会让同一局被记两次，runs 永远偏大。
            wname = (self.session.cp.bloc_name(self.session.winner)
                     if self.session.winner else "")
            progressmod.record(self.campaign_id or self.session.cp.id,
                               self.score_ev, wname)
            self.refresh_progress()
            return

        # 三段分开写，各带一个小标题。
        # 不分段的时候，玩家看到的是"粮道 75%""某人溃散""天气转大风"混在一起，
        # 分不清这一旬到底是谁先动的手 —— 而这正是他想知道的：
        # 敌人做了什么、我的粮怎么算、天时又添了什么乱。
        #
        # 「突发事件」不再列在这里：它已经在本回合开始前单独弹过窗了。
        # 再列一遍等于同一件事报两次，而且会占掉结算面板最显眼的位置。
        lines = []
        if rep.get("ai"):
            lines.append("── 敌方动向 ──")
            lines += list(rep["ai"])
        if rep["log"]:
            lines.append("── 本回合结算 ──")
            lines += list(rep["log"])
        if not lines:
            lines = ["此回合无大事发生。"]
        self.modal = {"kind": "report", "title": f"第 {rep['turn']} 回合 · 结算",
                      "lines": lines}
        self.auto_beat = True

    def _play_outcome(self) -> None:
        """
        结算那一声：得胜鼓或败阵鼓。

        原先这里什么都没有 —— 打完一场，画面翻到结算，声音上没有任何交代，
        而音库里的 victory / defeat 从做出来那天起就没被调用过一次。
        十场战役"听起来不一样"，有一半是这类"某个时刻只有一部分战役有声音"造成的。

        赢没赢用评分里的「胜局」那一项判，不用 winner == 玩家：
        襄樊那种三方局，总胜者可能是孙权，可你执曹操守住了樊城 ——
        该听见得胜，不该听见败阵。判断只写在一处（core/score.py），这里只读结果。
        """
        items = (self.score_ev or {}).get("items") or []
        won = bool(items) and items[0].get("got", 0) > 0
        audio.play("victory" if won else "defeat", 0.9)

    def _over_modal(self) -> dict:
        s = self.session
        cp = s.cp
        wname = cp.bloc_name(s.winner) if s.winner else "未分胜负"
        stats = []
        for fid, f in cp.factions.items():
            stats.append(f"{f.name}：有效兵力 {cp.effective_troops(fid):,} · "
                         f"粮道 {cp.supply_of(fid).route:.0%} · 城池 {len(cp.cities_of(fid))} 座")

        # 评分在这里算一次，结果留着给「战史与复盘」那一屏用。
        # 重算也不重复记成绩：记成绩只发生在 end_turn 里那一刻。
        ev = scoremod.evaluate(s)
        self.score_ev = ev
        self.review_rows = s.review()
        return {"kind": "over", "winner": f"{wname} 胜" if s.winner else "未分胜负",
                "reason": s.reason, "stats": stats, "score": ev}

    # ---------------- 背景乐 ----------------
    # 两条硬门槛。为什么只有两条：
    #   音乐不该比规则更敏感。加一堆加权指标之后，会出现"我只丢了半成粮道，
    #   音乐就哭了"这种夸张的反应 —— 那是配音在替玩家判断局势。
    #   这里只认两件确实撑不住的事：粮道断了、士气塌了；再加一条"丢过城"。
    LOSING_ROUTE = 0.45
    LOSING_MORALE = 48

    def losing(self) -> bool:
        """我方是不是已经在往下走。"""
        me = next((f for f in (self.snap or {}).get("factions", [])
                   if f.get("is_player")), None)
        if me is None:
            return False
        if me.get("route", 1.0) < self.LOSING_ROUTE:
            return True
        if me.get("morale", 100) < self.LOSING_MORALE:
            return True
        if self._city0 is not None and me.get("cities", 0) < self._city0:
            return True
        return False

    def mood(self):
        """现在该放哪一段。None = 不放。"""
        if self.scene == "splash":
            return None                 # 入场动画自己有钟、鼓、砸印，别叠
        if self.scene != "game" or self.session is None:
            return "calm"               # 选战 / 前情 / 存档 / 战史：整备的鼓
        if self.session.is_over:
            return None                 # 结算有得胜/败阵的鼓，再垫一层只会糊
        if pygame.time.get_ticks() < self._clash_until:
            return "clash"
        return "lose" if self.losing() else "calm"

    def sync_bgm(self) -> None:
        """
        每帧喊一次。名字没变就什么都不做，所以这条调用不需要省。

        音量不在这里传：它和"环境声压到多低"是一套配比，写在 audio 里
        （见 ui/audio.py 的 _music_vol / _vol_env）。界面只负责说"现在该放哪一段"，
        它说不了"音乐该多响"—— 那是混音的事，散在调用点上就再也调不平。
        """
        audio.bgm(self.mood())

    # ---------------- 战史 ----------------
    def open_history(self):
        """从结算弹窗进「战史与复盘」。没有战史数据的战役给一句明确的话，不要开空屏。"""
        if self.session is None:
            self.say("没有正在进行的战役")
            return
        h = self.session.cp.history or {}
        if not h.get("chapters"):
            self.say("这一战还没有编写战史 —— 只有复盘可看")
            h = {"title": "战史未编", "lead": "", "chapters": []}
        if not self.score_ev:
            self.score_ev = scoremod.evaluate(self.session)
        if not self.review_rows:
            self.review_rows = self.session.review()
        self.history_view = h
        self.history_page = 0
        self.scene = "history"
        self.modal = None

    def close_history(self):
        self.scene = "game"
        # 从结算过来的，返回时把结算原样还回去（不重新记成绩，只是重算一遍展示用的数）
        self.modal = self._over_modal() if self.session and self.session.is_over else None

    # ---------------- 输入 ----------------
    def tap(self, lay, pos) -> bool:
        """
        点中可点的东西，先响一声轻响。

        为什么放在 on_click 最前面统一处理，而不是在每个按钮的 do() 分支里播：
          六个场景（选战 / 前情 / 存档 / 战史 / 战场 / 弹窗）各有一套按钮，
          逐个去播，加一个新按钮就会忘一次，而"忘了"的表现是静悄悄的 ——
          玩家不会报 bug，只会觉得这个界面有点钝。

        为什么弹窗打开时只认弹窗按钮：底下的世界按钮照样在 lay 里，
        点它们其实什么都没发生，不该给出"点准了"的回音。

        为什么全用同一个声音、连决断和调兵也不例外：
          这两处曾经各自带一声"叮"，想让"下决断""下军令"听起来更重。
          但一局要点几十次，每次都比别处高半档，整体就从"操作"变成了"报幕"。
          一个界面的按键音只有一种音色，玩家才听不出"这个按钮更重要"——
          而按钮重不重要，本该是看它写的什么，不是听它响得多高。
        """
        buttons = lay.get("buttons") or []
        if lay.get("modal"):
            buttons = [b for b in buttons if b.action in MODAL_ACTIONS]
        for b in buttons:
            if b.enabled and b.rect.collidepoint(pos):
                audio.play("click", 0.40)
                return True
        for row in lay.get("army_rows") or []:
            if row["rect"].collidepoint(pos):
                audio.play("click", 0.30)
                return True
        for hit in lay.get("city_hits") or []:
            if hit["rect"].collidepoint(pos):
                audio.play("click", 0.30)
                return True
        # 选战的战役行、存档界面的格子，也是"点一下就有反应"的东西，同样给回音。
        # 但读档模式下的空槽位点了没结果，那一格不该响 —— 否则等于骗玩家"点准了"。
        for slot in lay.get("roles") or []:
            if slot["rect"].collidepoint(pos):
                audio.play("click", 0.30)
                return True
        for row in lay.get("rows") or []:
            if row["rect"].collidepoint(pos):
                audio.play("click", 0.30)
                return True
        for c in lay.get("cards") or []:
            info = c.get("info") or {}
            if not info.get("exists") and getattr(self, "slotmode", "") == "load":
                continue
            if c["rect"].collidepoint(pos):
                audio.play("click", 0.30)
                return True
        return False

    def on_click(self, pos, lay):
        self.tap(lay, pos)

        if self.scene == "prepare":
            prepare.click(self, pos, lay)
            return
        if self.scene == "prologue":
            prologue.click(self, pos, lay)
            return
        if self.scene == "slots":
            slots.click(self, pos, lay)
            return
        if self.scene == "history":
            history.click(self, pos, lay)
            return

        if lay.get("modal"):
            for b in lay["buttons"]:
                if b.action in MODAL_ACTIONS and b.enabled and b.rect.collidepoint(pos):
                    self.do(b.action, b.payload)
                    return
            return

        for b in lay["buttons"]:
            if b.enabled and b.rect.collidepoint(pos):
                self.do(b.action, b.payload)
                return

        for row in lay["army_rows"]:
            if row["rect"].collidepoint(pos):
                self.selected = None if self.selected == row["id"] else row["id"]
                return

        for hit in lay["city_hits"]:
            if hit["rect"].collidepoint(pos):
                self.city_clicked(hit["id"])
                return

        self.selected = None

    # ---------------- 劫粮 ----------------
    def open_raid(self, army_id: str = ""):
        """
        点「劫粮」：列出能劫的敌手，让玩家自己挑。

        为什么不做成"点了就自动挑一个最划算的"：
          挑哪一家是要付代价的（结仇、分兵、这回合不能再攻城），
          自动挑等于替玩家做决定。
        为什么也不把胜算算给你看：
          一显示概率，这一步就从"你敢不敢赌"变成"按数字点最划算的那个"，
          和「决断」不标注哪条是史实是同一条原则 —— 给局势，不给答案。
          所以这一屏只摆事实：他的粮道还剩几成、仓里有多少、有没有加派护粮。
          看不准，就少劫一次；这本来就是打仗的一部分。
        """
        aid = army_id or self.selected
        a = next((x for x in self.snap.get("armies", []) if x["id"] == aid), None)
        if a is None:
            self.say("先选中一支部队，再点「劫粮」")
            return
        ts = self.session.raid_targets(aid)
        if not ts:
            self.say(self.session.raid_hint(aid))
            return
        self._pending_raid = aid
        self.modal = {"kind": "raid", "army": a, "targets": ts}

    def do_raid(self, fid: str):
        aid = self._pending_raid or self.selected
        if not aid:
            self._close_modal()
            return
        ok, res = self.session.raid(aid, fid)
        self.selected = None
        self._pending_raid = None
        self.refresh()
        self.consume_fx()
        if fx.FX.busy():
            self.hold_modal(1400)
        if ok:
            # 与攻城同一个道理：这回合的兵已经用出去了，提示条要跳到第四步
            self.acted_turn = self.snap.get("turn", 0)
            self.modal = {"kind": "battle", "title": "劫 粮", "lines": res["msgs"]}
        else:
            self.modal = None
            self.say(res.get("error", "劫粮不成"))

    def city_clicked(self, city_id: str):
        a = self.selected_army()
        if a is None:
            self.say("先在右侧「军队」里点一行，选中一支部队")
            return
        cp = self.session.cp
        city = cp.cities.get(city_id)
        army = cp.armies.get(a["id"])
        if city is None or army is None:
            return
        ok, why = self.session.can_attack(army.id, city_id)
        if not ok:
            self.say(why)
            return

        guards = [x for x in cp.army_at(city_id)
                  if x.faction_id != army.faction_id and x.troops > 0
                  and x.state is not ArmyState.ROUT]
        gtxt = (f"守军 {guards[0].name} {guards[0].troops:,} 人"
                if guards else "守军已溃，此城空虚")
        self.modal = {
            "kind": "confirm_attack",
            "text": f"{army.name}（{army.troops:,} 人）出兵攻打 {city.name}？",
            "detail": f"{why} · {gtxt} · 城防 {city.wall} · 天气 {cp.weather}",
            "target": (army.id, city_id),
        }
        # 确认框的按钮要携带目标
        self._pending_attack = (army.id, city_id)

    def on_key(self, e):
        if self.scene == "prepare":
            prepare.key(self, e)
            return
        if self.scene == "prologue":
            prologue.key(self, e)
            return
        if self.scene == "slots":
            slots.key(self, e)
            return
        if self.scene == "history":
            history.key(self, e)
            return

        if e.key == pygame.K_ESCAPE:
            if self.modal:
                # 引导卡按 ESC = "知道了，跳过"。这里不能只关窗不记 —— 否则下次开新局
                # 又弹一遍，玩家会以为那个键坏了。
                if self.modal["kind"] == "tutorial":
                    self.finish_tutorial()
                else:
                    self._close_modal()
            else:
                # 不再一点就走：这游戏不自动存档，误按一次就是几回合白打。
                # 先问一句，把「存了再走」摆在手边。
                self.do("quit")
            return
        if e.key == pygame.K_F5:
            self.do("slots_save")
            return
        if e.key == pygame.K_F9:
            self.do("slots_load")
            return
        if e.key == pygame.K_F1:
            self.modal = {"kind": "help"}
            return
        if self.modal and self.modal["kind"] == "beat":
            if e.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                idx = e.key - pygame.K_1
                opts = self.snap["beat"]["options"] if self.snap["beat"] else []
                if idx < len(opts):
                    o = opts[idx]
                    if o["available"]:
                        self.do("choose", o["id"])
                    else:
                        self.say(o["why"] or "此选项条件不足")
                return
        if e.key == pygame.K_SPACE and not self.modal:
            self.end_turn()

    # ---------------- 入场动画 ----------------
    def splash_time(self) -> float:
        return (pygame.time.get_ticks() - self.splash_t0) / 1000.0

    def skip_splash(self) -> None:
        """
        跳过：不是硬切，而是把时间轴快进到淡出段的第一帧。

        为什么这么做而不是直接 self.scene = "prepare"：
          硬切会在按下的那一瞬间闪一下全黑（上一帧还在亮，下一帧就是准备界面），
          看起来像程序卡了一下。快进之后，淡出照常演完那半秒，
          跳过是"提前结束"，不是"掐断"。

        快进会把时间一下推到 4.1 秒，途中的音效点全落在身后 —— 若不处理，
        下一帧 splash_cues 会以为"这些都该响了"，一口气把钟、鼓、砸印全补上。
        所以这里直接把它们记成已播：跳过的人要的是安静地进游戏，
        不是听一声补发的砸印。
        """
        if self.scene != "splash":
            return
        now = pygame.time.get_ticks()
        target = int((splash.DUR - splash.FADE) * 1000)
        if now - self.splash_t0 < target:
            self.splash_t0 = now - target
            for i, (at, _name, _vol) in enumerate(splash.CUES):
                if at <= splash.DUR - splash.FADE:
                    self.splash_seen.add(i)

    def splash_cues(self, t: float) -> None:
        """按时间点补音效。用集合记已播过的，重绘多少帧都只响一次。"""
        for i, (at, name, vol) in enumerate(splash.CUES):
            if i in self.splash_seen or t < at:
                continue
            self.splash_seen.add(i)
            audio.play(name, vol)

    # ---------------- 主循环 ----------------
    #
    # 为什么拆成 step() + 两个壳，而不是一个 while：
    #   网页版（WebAssembly）里不能有"不交还控制权"的循环。浏览器只在
    #   Python 让出执行权的那一瞬才刷新画面、才把键盘事件递进来 ——
    #   桌面版按 60 fps 睡在 clock.tick 里是休息，网页版那是死循环，
    #   表现就是白屏 + 标签页"无响应"。所以"跑一帧"单独抽出来，
    #   桌面壳负责睡眠，网页壳负责 await。
    #   两边跑同一份代码，才不会出现"电脑上好好的、手机网页点不动"。
    def step(self) -> bool:
        """跑一帧。返回 False = 该退出了（关窗口 / 点了退出）。"""
        touched = False
        for e in pygame.event.get():
            touched = True
            if e.type == pygame.QUIT:
                self.running = False
            elif self.scene == "splash":
                # 任意键、任意点击都能跳过。第一次看是仪式，第三次看就是路障。
                if e.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                    self.skip_splash()
            elif e.type == pygame.KEYDOWN:
                self.on_key(e)
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                self.on_click(e.pos, self.lay)

        # 浏览器的自动播放策略：玩家动过手之前，音频是被锁着的。
        # App 初始化时混音器八成起不来，于是整局一声不响 —— 而玩家不会
        # 觉得"浏览器不让响"，只会觉得"这游戏没声音"。收到第一次点击/按键时
        # 再试一次，起得来就把开关关掉，不再每帧骚扰混音器。
        if self._audio_retry and touched:
            if audio.init():
                self._audio_retry = False

        self.sync_bgm()

        if self.scene == "splash":
            t = self.splash_time()
            self.splash_cues(t)
            splash.draw(self.screen, t)
            if t >= splash.DUR:
                self.scene = "prepare"
                self.splash_seen.clear()

        elif self.scene == "prepare":
            self.lay = prepare.layout(self)
            prepare.draw(self.screen, self, self.lay)
        elif self.scene == "prologue":
            self.lay = prologue.layout(self)
            prologue.draw(self.screen, self, self.lay)
        elif self.scene == "slots":
            self.lay = slots.layout(self)
            slots.draw(self.screen, self, self.lay)
        elif self.scene == "history":
            self.lay = history.layout(self)
            history.draw(self.screen, self, self.lay)
        else:
            self.refresh()
            if self.auto_beat and self.modal is None and self.snap["beat"] is not None \
                    and not self.session.is_over:
                self.auto_beat = False
                self.modal = {"kind": "beat"}

            # 弹窗"按而不发"：状态里它在，画面上先不画。
            # 这样攻城动画能完整演一遍，玩家才看得见"我的兵上去了"。
            holding = self.modal is not None and \
                pygame.time.get_ticks() < self._modal_hold
            if holding:
                real, self.modal = self.modal, None
            self.lay = scene.layout(self)
            scene.draw(self.screen, self, self.lay)
            if holding:
                self.modal = real

        pygame.display.flip()
        return self.running

    def run(self):
        while self.step():
            self.clock.tick(60)
        pygame.quit()

    async def run_async(self):
        """
        网页版的壳：每帧 await 一次，把控制权交回浏览器。

        不 tick 是为了不浪费时间预算 —— 浏览器的刷新本来就锁在 60 Hz，
        再按帧睡够 16 毫秒，累加起来就是"画面比手慢半拍"。
        """
        import asyncio
        while self.step():
            await asyncio.sleep(0)
        pygame.quit()


def main():
    App().run()


# ============================================================
# 无窗口自检：把两帧画面临存成图片，用来确认中文、布局、命中区都对
# 用法：python main.py --selftest
# ============================================================
def selftest():
    import os
    import shutil
    from pathlib import Path

    # 自检不发声：一是没必要，二是在没有声卡的机器上会白等一次初始化超时。
    os.environ["SANGUO_MUTE"] = "1"

    from core import settings as pref

    # 自检不碰玩家真正的偏好文件：跑一次就把"已看过指引"写成 True，
    # 玩家下次开局就再也看不到引导了。
    real_pref = pref.PATH
    pref.PATH = Path("assets") / "_selftest_pref.json"

    # 战绩也要重定向：自检会真的打完一局，不能把"最高 S"写进玩家的履历表
    from core import progress as prog
    real_prog = prog.PATH
    prog.PATH = Path("assets") / "_selftest_progress.json"

    app = App()

    # ⓪ 入场动画：截 3.30 秒那一帧（标题、战印都已落定，朱红刚散开），再把场景拨回准备界面。
    #    不跑 run()，所以这里不需要真的等四秒半。注意别用 1.75 秒 —— 那时候战印还没出来。
    assert app.scene == "splash", "启动没有先进入场动画"
    splash.draw(app.screen, splash.SEAL_LAND + 0.28)
    pygame.image.save(app.screen, "assets/ui_splash.png")
    app.scene = "prepare"

    # ① 准备界面：先截图，再从目录里真正开局（不是直接 new 一个 session）
    lay = prepare.layout(app)
    prepare.draw(app.screen, app, lay)
    pygame.image.save(app.screen, "assets/ui_prepare.png")

    assert app.start_campaign("guandu"), "准备界面无法开局"
    assert app.scene == "prologue", "开局没有先经过前情提要"

    # ② 前情提要
    lay = prologue.layout(app)
    prologue.draw(app.screen, app, lay)
    pygame.image.save(app.screen, "assets/ui_prologue.png")
    n_tl = len(app.prologue["timeline"])

    app.do("begin")
    assert app.scene == "game", "看完前情进不了战场"

    # ①.5 操作指引三页
    assert app.modal and app.modal["kind"] == "tutorial", "首次入局没有先给操作指引"
    for i in range(tutorial.PAGES_N):
        app.tut_page = i
        app.modal = {"kind": "tutorial"}
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        pygame.image.save(app.screen, f"assets/ui_tutorial{i + 1}.png")
    app.finish_tutorial()

    # ②.5 一回合结算：敌方动向 / 本回合结算 / 突发事件 三段
    _b = app.session.beat
    if _b:
        _opts = app.session.options()
        _h = next((o for o in _opts if o["historical"] and o["available"]), None)
        if _h:
            app.session.choose(_h["id"])
    app.refresh()
    app.end_turn()
    # 有预警就先截预警，再按「继续」截结算 —— 这两张图是同一件事的两个时刻
    if app.modal and app.modal["kind"] == "omen":
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        pygame.image.save(app.screen, "assets/ui_omen.png")
        app.do("omen_go")
    if app.modal and app.modal["kind"] == "report":
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        pygame.image.save(app.screen, "assets/ui_report_sections.png")
        app.do("close_modal")

    # 跑 5 个回合（每回合选史实选项），制造一个"中盘"局面
    for _ in range(5):
        b = app.session.beat
        if b:
            opts = app.session.options()
            h = next((o for o in opts if o["historical"] and o["available"]), None)
            if h:
                app.session.choose(h["id"])
        app.session.next_turn()

    app.refresh()
    app.modal = None
    app.selected = "cao_main"

    # ③ 主界面
    # 先清掉前一拍的战事动画：自检跑得比 1.2 秒的动画快，
    # 不清就会把上一回合的火星和行军线一起截进"平时"的界面图里。
    fx.FX.clear()
    app.snap = app.session.snapshot()
    app.snap["beat"] = None                     # 这一帧不画弹窗
    lay = scene.layout(app)
    scene.draw(app.screen, app, lay)
    pygame.image.save(app.screen, "assets/ui_map.png")

    # ③.5 动画：行军 / 交战 / 火 —— 静态图看不出"动"，但能看出层次对不对
    fx.FX.clear()
    fx.FX.march("wuchao", "guandu", (176, 58, 46), label="张辽")
    fx.FX.clash("guandu", (176, 58, 46))
    fx.FX.fire("wuchao")
    for it in fx.FX.items:
        it["t0"] -= 420                 # 把时间拨到中段，才看得见火星和流光
    lay = scene.layout(app)
    scene.draw(app.screen, app, lay)
    pygame.image.save(app.screen, "assets/ui_fx.png")
    fx.FX.clear()

    # ④ 劫粮：选目标（这张图是"把不可见的规则摊在桌面上"的样子 ——
    #    对方粮道多少、仓储多少、这一去有几成把握，全写在上面）
    app.do("set_state", ("cao_main", "发兵"))
    app.snap = app.session.snapshot()
    app.selected = "cao_main"
    app.open_raid()
    if app.modal and app.modal["kind"] == "raid":
        app.snap = app.session.snapshot()
        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)
        pygame.image.save(app.screen, "assets/ui_raid.png")
    app.modal = None

    # ④ 决断弹窗
    app.refresh()
    if app.session.beat is not None:
        app.modal = {"kind": "beat"}
    else:
        app.modal = {"kind": "help"}
    app.snap = app.session.snapshot()
    lay = scene.layout(app)
    scene.draw(app.screen, app, lay)
    pygame.image.save(app.screen, "assets/ui_beat.png")

    # ⑤ 存档位：**临时目录**，绝不碰玩家真正的 data/saves
    #    自检往真存档里写东西，是最讨人厌的一种 bug（玩家的进度被测试覆盖掉）。
    real_dir = savemod.SAVE_DIR
    savemod.SAVE_DIR = real_dir / "_selftest"
    try:
        savemod.save_session(app.session, "slot1", stamp="2026-12-10 20:44")
        savemod.save_session(app.session, "slot3", stamp="2026-12-10 19:02")
        app.slotmode, app.slot_return = "save", "game"
        app.slot_list, app.slot_confirm = savemod.list_slots(), None
        app.scene = "slots"
        lay = slots.layout(app)
        slots.draw(app.screen, app, lay)
        pygame.image.save(app.screen, "assets/ui_slots.png")
    finally:
        shutil.rmtree(savemod.SAVE_DIR, ignore_errors=True)
        savemod.SAVE_DIR = real_dir

    app.scene = "game"
    app.slot_list = savemod.list_slots()

    # ⑥ 打完一局 → 结算（含评分）→ 战史
    app.start_campaign("guandu", with_prologue=False)
    guard = 0
    while not app.session.is_over and guard < 40:
        guard += 1
        app.refresh()
        if app.snap["beat"]:
            opts = app.session.options()
            hb = next((o for o in opts if o.get("historical") and o["available"]), None)
            if hb:
                app.session.choose(hb["id"])
        app.advance_turn()
        if app.modal and app.modal["kind"] == "report":
            app.do("close_modal")
    assert app.session.is_over, "自检没能打到结束"
    assert app.modal and app.modal["kind"] == "over", "结束时没有结算弹窗"

    lay = scene.layout(app)
    scene.draw(app.screen, app, lay)
    pygame.image.save(app.screen, "assets/ui_result.png")
    result_note = f"{app.modal['score']['score']} 分 {app.modal['score']['grade']} 级"

    # ⑦ 战史三屏（章节 / 战后之论）
    app.do("open_history")
    for i in range(3):
        lay = history.layout(app)
        history.draw(app.screen, app, lay)
        pygame.image.save(app.screen, f"assets/ui_history{i + 1}.png")
        app.do("hist_next")
    app.do("hist_back")

    s = app.session

    # ⑧ 带进度与成绩的战役列表
    app.do("menu")
    lay = prepare.layout(app)
    prepare.draw(app.screen, app, lay)
    pygame.image.save(app.screen, "assets/ui_prepare_progress.png")

    prog.PATH.unlink(missing_ok=True)
    prog.PATH = real_prog
    pref.PATH.unlink(missing_ok=True)
    pref.PATH = real_pref

    print(f"SELFTEST OK | 终局 {result_note} | 前情 {n_tl} 节 | "
          f"战史 {len(s.cp.history.get('chapters', []))} 章")
    print("已生成 assets/ui_splash.png、ui_prepare.png、ui_prologue.png、ui_slots.png、"
          "ui_map.png、ui_beat.png、ui_tutorial1~3.png、"
          "ui_result.png、ui_history1~3.png、ui_prepare_progress.png")
    pygame.quit()
