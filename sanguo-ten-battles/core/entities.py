"""
五个核心数据类：势力 / 城池 / 军队 / 粮草 / 战役

设计原则（三条，后面所有代码都遵守）：

1. 只存数据 + 最朴素的查询，绝不 import pygame。
   界面、存档、自动测试都从这里读，换界面时这个文件一行不用改。

2. 对象之间用 id 字符串互相引用，不直接持有对象引用。
   理由：势力持有军队、军队又属于势力，直接互指会循环引用，
   json 序列化时直接爆栈。用 id 之后，存档就是 dict 套 dict。

3. 每个类都提供 to_dict / from_dict。
   第 6 步的存档功能直接调用它们，不用再改这些类。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Dict, List, Optional, Tuple


# ============================================================
# 枚举：军队状态
# ============================================================
class ArmyState(Enum):
    """
    军队五种状态。前三个就是你要的「发兵 / 屯田 / 防守」，
    另外两个是它们的两端：待命和溃散。

        IDLE  ──发兵──>  MARCH  ──到达──>  DEFEND
          │                                  │
          └──屯田──>  FARM                  └──败──>  ROUT

    状态决定三件事：能不能移动、每回合吃多少粮、战力打几折。
    具体规则在 core/rules.py（第 3、5 步写）。
    """

    IDLE = "待命"
    MARCH = "发兵"
    DEFEND = "防守"
    FARM = "屯田"
    ROUT = "溃散"


# ============================================================
# 势力
# ============================================================
@dataclass
class Faction:
    """一方诸侯。只记「我是谁、我有什么」，兵力和粮草都不放在这里。"""

    id: str
    name: str                     # 曹操 / 袁绍
    ruler: str                    # 君主名（可以和势力名不同，比如"孙刘联军"的君主是孙权）
    color: str = "#cccccc"        # 十六进制色，渲染时转 tuple
    morale_base: int = 60         # 基础民心 0~100，影响征兵和屯田效率

    # 下面两个是"索引"，不是数据本体。
    # 真正的军队对象在 Campaign.armies 里，这里只记 id。
    army_ids: List[str] = field(default_factory=list)
    city_ids: List[str] = field(default_factory=list)

    # 史实特性，比如袁绍 {"兵多": 1.15, "令不一": 0.9}
    traits: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Faction":
        return cls(**d)


# ============================================================
# 城池
# ============================================================
@dataclass
class City:
    """
    城池。守军不单独存数字，而是由一支 state=DEFEND 的军队驻守，
    这样「守城部队被歼灭」和「城破了」用的是同一套军队逻辑，不用写两遍。
    """

    id: str
    name: str
    faction_id: str               # 当前归属
    x: int = 0                    # 地图坐标（后面画地图用）
    y: int = 0

    wall: int = 100               # 城防 0~100，影响进攻方战损
    farmland: int = 3             # 农田等级 0~5，屯田产出 = population * 等级系数
    population: int = 50000       # 人口，决定征兵上限和粮产
    store: int = 0                # 城内粮仓（千石）

    besieged: bool = False        # 是否被围（被围则粮草只出不进）

    # 水城：城下是江面，仗要在船上打。
    # 为什么用城池上的一个标记，而不是给战役写一个全局"水战"开关：
    # 赤壁之战也不是处处都在水里 —— 江陵、许都、合肥都是陆城。
    # 全局开关会让曹操在陆上也无故变弱，那就不叫"不习水战"，叫"削弱"。
    water: bool = False

    # 地形：""（无）/ "水" / "原" / "关"。
    # 为什么要在 water 之外再加一个：水战只是"地形改变战力算法"的一个特例。
    # 潼关比的是骑与险 —— 关西铁骑在平原上冲阵，在关城下撞墙；
    # 若只有 water 一个布尔，就只能写成"不是水就是陆"，骑兵的优势无从表达。
    # terrain 是更一般的说法，water 保留是为了旧存档与旧剧本不必改写。
    terrain: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "City":
        return cls(**d)

    @property
    def defense(self) -> int:
        """守方战力加成，城防越高越难打。放在类里是因为它只跟城自己有关。"""
        return self.wall


# ============================================================
# 军队  ← 兵力挂在这里
# ============================================================
@dataclass
class Army:
    """
    一支军队。兵力、士气、随军粮草都在这个对象上。

    为什么兵力不挂势力：官渡的袁绍是分批投入的（颜良、文丑先上，主力在后）。
    挂在势力上就只能记"共 11 万"，无法表现"先头部队已被斩、主力尚未动"。
    """

    id: str
    name: str                     # 张辽部 / 袁绍主力
    faction_id: str

    troops: int                   # 兵力（人）
    morale: int = 70              # 士气 0~100，低于 30 会自行溃散
    food: int = 0                 # 随军粮草（千石），行军每天吃
    fatigue: int = 0              # 疲劳 0~100，连续行军累加

    commander: str = ""           # 主将名
    command: int = 60             # 统率 0~100，影响战损和溃散阈值

    state: ArmyState = ArmyState.IDLE
    location: str = ""            # 所在城池 id；野战时为空

    def to_dict(self) -> dict:
        d = asdict(self)
        d["state"] = self.state.value      # Enum 不能直接 json，转成中文值
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Army":
        d = dict(d)
        d["state"] = ArmyState(d.get("state", ArmyState.IDLE.value))
        return cls(**d)

    # ---- 契约层查询（不含随机、不含地形，纯看自身状态）----
    @property
    def alive(self) -> bool:
        return self.troops > 0 and self.state is not ArmyState.ROUT

    @property
    def can_move(self) -> bool:
        """溃散的军队不能再被指挥。"""
        return self.alive and self.state is not ArmyState.ROUT

    @property
    def food_days(self) -> int:
        """按当前兵力还能吃几天。0 表示断粮。"""
        if self.troops <= 0:
            return 0
        return int(self.food / (self.troops / 10000.0))   # 每万人每天 1 千石


# ============================================================
# 粮草（全局后勤）
# ============================================================
@dataclass
class Supply:
    """
    战役级后勤：后方仓储 + 粮道通畅度。

    这一层和 Army.food 是两回事：
      - 后方仓（stock）烧了，是"以后没饭吃"
      - 随军粮（Army.food）没了，是"明天就饿"
    火烧乌巢打的是 stock 和 route，所以才能逼降袁绍主力。
    """

    stock: int = 0                # 后方仓储（千石）
    capacity: int = 0             # 仓储上限
    route: float = 1.0            # 粮道通畅度 0~1，被劫/被断会掉，1.0 = 畅通
    hub: str = ""                 # 粮仓所在城池 id（官渡 = 乌巢）

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Supply":
        return cls(**d)

    def daily_need(self, armies: List[Army]) -> int:
        """全部军队一天的粮食消耗（千石）。"""
        need = 0.0
        for a in armies:
            if a.troops > 0:
                need += a.troops / 10000.0
                if a.state is ArmyState.MARCH:
                    need += a.troops / 10000.0 * 0.2    # 行军多耗 20%
        return int(round(need))

    def intake(self, city_farmland_output: int) -> int:
        """本回合实收 = 产出 × 粮道通畅度。粮道断了，产出白搭。"""
        return int(round(city_farmland_output * self.route))


# ============================================================
# 战役
# ============================================================
@dataclass
class Campaign:
    """
    一场战役的完整快照。除它自己以外，所有东西都挂在这上面。

    这个对象就是存档的内容：to_dict() 交给 json 存盘，from_dict() 读回来。
    """

    id: str
    name: str                     # 官渡之战
    year: int                     # 公元 200
    intro: str = ""               # 一句话背景

    turn: int = 0                 # 当前回合
    max_turn: int = 24            # 回合上限，到点按局面判胜负
    weather: str = "晴"           # 天气（赤壁需要"东南风"）
    terrain: str = "平原"         # 主战场地形

    # 史实规则：从 data/campaigns.json 读进来，不写死在代码里
    # 例：{"粮草权重": 1.6, "火攻条件": {"风向": "东南", "最小风力": 3}}
    rules: Dict = field(default_factory=dict)

    # 开局前的"前情提要"：此前发生了什么、双方什么形势、你接手的是个什么局面。
    # 为什么它属于剧本数据而不是界面文案：
    #   换一场战役就是换一份前情（赤壁的前情是曹操下荆州，不是官渡这些事），
    #   界面只负责排版，讲什么由史实数据决定。
    # 结构：{kicker, lead, timeline:[{when, what}], stake, order}
    prologue: Dict = field(default_factory=dict)

    # 战后史（通关后给的"完整历史故事"）：{title, lead, chapters:[{when,title,text}], aftermath}
    # 和前情提要分开，是因为两者出现的时机不同：
    #   prologue 在开局前给，只讲"你接手时是什么局面"，讲到开战为止；
    #   history  在打完之后给，讲整场战役的始末与影响。
    # 如果合成一份，开局前就会把结局剧透了 —— 那这一仗也不用打了。
    history: Dict = field(default_factory=dict)

    # 开局基准（评分要用的分母）：开局那一刻各势力的兵力/仓储/粮道/城池。
    # 为什么不评分时现从剧本重算：读档回来的是**中途**的战役，
    # 重算剧本会得到开局值，但玩家要看的是"这一局我自己损失了多少"。
    # 所以基准必须跟着战役一起走，进存档。
    baseline: Dict = field(default_factory=dict)

    # 剧情节点的原始数据（决策点列表）。这里只是"存着"，
    # 真正的触发/执行逻辑在 core/story.py，第 5 步写。
    # 为什么不直接塞进 story：story 记录"已经发生的剧情"（是流水账），
    # script 是"可以发生的剧情"（是剧本），两者不能混。
    script: Dict = field(default_factory=dict)

    # 三个 id 索引表（真正的对象都在这里，别处只存 id）
    factions: Dict[str, Faction] = field(default_factory=dict)
    cities: Dict[str, City] = field(default_factory=dict)
    armies: Dict[str, Army] = field(default_factory=dict)

    # 每个势力一份后勤。曹操的粮道和袁绍的粮道是两条线，
    # 做成一份总仓会导致"烧乌巢把曹操也饿死"，所以必须分开。
    supplies: Dict[str, Supply] = field(default_factory=dict)

    story: List[str] = field(default_factory=list)   # 已触发的剧情节点
    log: List[str] = field(default_factory=list)     # 战报，一条一句

    # ---------------- 查询 ----------------
    def armies_of(self, faction_id: str) -> List[Army]:
        return [a for a in self.armies.values() if a.faction_id == faction_id and a.troops > 0]

    def cities_of(self, faction_id: str) -> List[City]:
        return [c for c in self.cities.values() if c.faction_id == faction_id]

    def total_troops(self, faction_id: str) -> int:
        """名义总兵力（含溃兵）。只用于展示。"""
        return sum(a.troops for a in self.armies_of(faction_id))

    def effective_troops(self, faction_id: str) -> int:
        """
        有效兵力：溃散的军队不算。
        胜负判定和实力值必须用这个，否则"主力全溃但人数还在"
        会被判成优势方 —— 这是回合制最常见的判定 bug。
        """
        return sum(a.troops for a in self.armies_of(faction_id)
                   if a.state is not ArmyState.ROUT)

    def faction_power(self, faction_id: str) -> float:
        """
        综合实力：有效兵力 + 城池权重。
        胜负判定和 AI 决策都用这一个数，保证"谁强谁弱"只有一种算法。
        注意用 effective_troops：溃兵不该被算成实力。
        """
        troops = self.effective_troops(faction_id)
        cities = len(self.cities_of(faction_id))
        return troops / 10000.0 + cities * 2.0

    # ---------------- 阵营（同盟） ----------------
    # 官渡只有两方，写不写这套方法都一样；赤壁不行：孙权与刘备是两家，
    # 兵、粮、城各自独立（正因为各自独立，联盟内部的算计才有得演），
    # 但胜负必须合成一账算 —— 否则曹操一崩，程序看到"敌方不止一路"，
    # 会判成"局面未定"，玩家辛辛苦苦烧完乌林却没人赢。
    #
    # 规则写在剧本里（rules.同盟），代码不认"孙"或"刘"这种具体名字：
    #   "同盟": [{"id": "sunliu", "name": "孙刘联军", "members": ["sun", "liu"]}]
    def bloc_of(self, faction_id: str) -> str:
        """这个势力属于哪个阵营。没入盟的势力自成一营，返回自己的 id。"""
        for b in self.rules.get("同盟") or []:
            if faction_id in (b.get("members") or []):
                return str(b.get("id") or faction_id)
        return faction_id

    def bloc_members(self, faction_id: str) -> List[str]:
        """同阵营的全部势力（含自己）。"""
        for b in self.rules.get("同盟") or []:
            ms = [str(x) for x in (b.get("members") or [])]
            if faction_id in ms:
                return ms
        return [faction_id]

    def bloc_name(self, faction_id: str) -> str:
        """阵营名。同盟有名字就用名字（"孙刘联军"），否则用势力名。"""
        bid = self.bloc_of(faction_id)
        for b in self.rules.get("同盟") or []:
            if str(b.get("id")) == bid and b.get("name"):
                return str(b["name"])
        f = self.factions.get(faction_id)
        return f.name if f else faction_id

    def same_bloc(self, a: str, b: str) -> bool:
        """两个势力是不是一边的。胜负、评分都该走这一句。"""
        return self.bloc_of(a) == self.bloc_of(b)

    def bloc_troops(self, faction_id: str) -> int:
        """阵营有效兵力（同盟各家的兵加在一起）。"""
        return sum(self.effective_troops(m) for m in self.bloc_members(faction_id))

    def bloc_power(self, faction_id: str) -> float:
        """阵营综合实力。回合期满比的就是这个数。"""
        return sum(self.faction_power(m) for m in self.bloc_members(faction_id))

    def army_at(self, city_id: str) -> List[Army]:
        """某城里的所有军队。"""
        return [a for a in self.armies.values() if a.location == city_id and a.troops > 0]

    def supply_of(self, faction_id: str) -> Supply:
        """取某势力的后勤；没有就现建一个空的，避免调用处到处判空。"""
        if faction_id not in self.supplies:
            self.supplies[faction_id] = Supply()
        return self.supplies[faction_id]

    def set_city_owner(self, city_id: str, faction_id: str) -> Optional[str]:
        """
        城池易主，返回旧主 id（没变化返回 None）。

        为什么必须走这一个方法、而不是到处 c.faction_id = "wei"：
        归属改了两处，Faction.city_ids 这个索引就必须跟着重建。
        漏掉重建不会报错，但界面会显示"曹操 3 座城"、地图上却是 2 座，
        这种不一致要翻半天才找得到。所以把"改归属 + 修索引"绑死在一处。
        """
        c = self.cities.get(city_id)
        if c is None or faction_id not in self.factions or c.faction_id == faction_id:
            return None
        old = c.faction_id
        c.faction_id = faction_id
        for f in self.factions.values():
            f.city_ids = [cid for cid, cc in self.cities.items() if cc.faction_id == f.id]
        return old

    def log_line(self, text: str) -> None:
        self.log.append(f"[第{self.turn}回合] {text}")
        if len(self.log) > 200:            # 别让战报无限长
            del self.log[:-200]

    # ---------------- 开局基准 ----------------
    def capture_baseline(self) -> dict:
        """
        记下"开局那一刻"的兵力/仓储/粮道/城池。

        为什么要在 load 之后立刻抓一次（而不是等到评分时算）：
          评分要回答的是"这一局里你损耗了多少"，分母必须是开局值。
          等到评分时战役已经打完，城池易主、兵力折损，这时候算出来的
          只是"现在还剩多少"，没法给分。

        为什么可以重复调用：写在剧本里的初始值不会变，
        但读档回来的 cp 已经有 baseline 了，不该被再次覆盖成中途值 ——
        所以已有 baseline 时直接返回，不做任何事。
        """
        if self.baseline:
            return self.baseline
        self.baseline = {
            "turn": self.turn,
            "troops": {fid: self.effective_troops(fid) for fid in self.factions},
            "stock": {fid: self.supply_of(fid).stock for fid in self.factions},
            "route": {fid: round(self.supply_of(fid).route, 3) for fid in self.factions},
            "cities": {fid: len(self.cities_of(fid)) for fid in self.factions},
        }
        return self.baseline

    def plunder_city(self, city_id: str, winner_id: str,
                     keep_ratio: float = 0.6) -> Tuple[int, int]:
        """
        城破之后清点城中粮仓：一部分归攻方，一部分焚于战火。

        为什么必须走这一个方法（第 7 步补的闭环）：
        在此之前 City.store 只是一行装饰数字 —— 剧情能改它，
        但它既不给驻军供粮，攻下城也拿不到，于是"打乌巢"和"烧乌巢"
        对袁绍的伤害完全不等价。资源没有回路，战术就没有意义。

        三个约定：
          · 六成入攻方后勤，四成焚于战火（乱军之中不可能颗粒归仓）
          · 入后勤受 capacity 限制，装不下的部分算散失
          · 城内粮仓清零 —— 不能既拿走又留在城里
        返回 (实际入库, 损耗)。
        """
        c = self.cities.get(city_id)
        if c is None or c.store <= 0:
            return 0, 0

        total = c.store
        c.store = 0
        want = int(total * keep_ratio)

        sup = self.supply_of(winner_id)
        cap = sup.capacity if sup.capacity > 0 else 10 ** 9
        before = sup.stock
        sup.stock = min(cap, sup.stock + want)
        got = sup.stock - before
        return got, total - got

    # ---------------- 存档 ----------------
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "year": self.year,
            "intro": self.intro,
            "turn": self.turn,
            "max_turn": self.max_turn,
            "weather": self.weather,
            "terrain": self.terrain,
            "rules": self.rules,
            "script": self.script,
            "prologue": self.prologue,
            "history": self.history,
            "baseline": self.baseline,
            "factions": {k: v.to_dict() for k, v in self.factions.items()},
            "cities": {k: v.to_dict() for k, v in self.cities.items()},
            "armies": {k: v.to_dict() for k, v in self.armies.items()},
            "supply": {k: v.to_dict() for k, v in self.supplies.items()},
            "story": self.story,
            "log": self.log,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Campaign":
        d = dict(d)
        d["factions"] = {k: Faction.from_dict(v) for k, v in d.get("factions", {}).items()}
        d["cities"] = {k: City.from_dict(v) for k, v in d.get("cities", {}).items()}
        d["armies"] = {k: Army.from_dict(v) for k, v in d.get("armies", {}).items()}
        # 用 pop：把旧的 "supply" 键取走并删掉，否则 cls(**d) 会报不认识的参数
        d["supplies"] = {k: Supply.from_dict(v) for k, v in d.pop("supply", {}).items()}
        return cls(**d)


# ============================================================
# 自检：造一场迷你官渡，验证结构能跑通
# 用法：在 D:\sanguo 目录下执行  python -m core.entities
# ============================================================
def _demo() -> Campaign:
    cao = Faction(id="wei", name="曹操", ruler="曹操", color="#4a7ba7",
                  traits={"挟天子": 1.1, "兵精": 1.15})
    yuan = Faction(id="yuan", name="袁绍", ruler="袁绍", color="#b03a2e",
                   traits={"兵多": 1.2, "令不一": 0.88})

    c_guandu = City(id="guandu", name="官渡", faction_id="wei", x=6, y=4,
                    wall=80, farmland=2, population=30000, store=400)
    c_wuchao = City(id="wuchao", name="乌巢", faction_id="yuan", x=3, y=2,
                    wall=20, farmland=4, population=12000, store=3000)
    c_ye = City(id="ye", name="邺城", faction_id="yuan", x=1, y=1,
                wall=95, farmland=5, population=90000, store=5200)

    a_cao = Army(id="cao_main", name="曹操中军", faction_id="wei", troops=20000,
                 morale=78, food=120, commander="曹操", command=88,
                 state=ArmyState.DEFEND, location="guandu")
    # 袁绍远道而来，随军粮刻意给得少（颜良只剩 2 天、主力 6 天）：
    # 官渡的袁绍不是没粮，是随军带的不多、后方又运不上去。
    a_yan = Army(id="yan_head", name="颜良前军", faction_id="yuan", troops=15000,
                 morale=65, food=30, commander="颜良", command=62,
                 state=ArmyState.MARCH, location="")
    a_main = Army(id="yuan_main", name="袁绍主力", faction_id="yuan", troops=100000,
                  morale=60, food=60, commander="袁绍", command=55,
                  state=ArmyState.IDLE, location="ye")

    for f, ids in ((cao, ["cao_main"]), (yuan, ["yan_head", "yuan_main"])):
        f.army_ids = ids
    cao.city_ids = ["guandu"]
    yuan.city_ids = ["wuchao", "ye"]

    return Campaign(
        id="guandu", name="官渡之战", year=200, max_turn=12,
        intro="曹操以少击多，烧乌巢断袁绍粮道，一战定北方。",
        weather="晴", terrain="平原",
        rules={"粮草权重": 1.8, "关键点": "乌巢", "袁绍内讧": 0.15},
        factions={"wei": cao, "yuan": yuan},
        cities={"guandu": c_guandu, "wuchao": c_wuchao, "ye": c_ye},
        armies={"cao_main": a_cao, "yan_head": a_yan, "yuan_main": a_main},
        # 两条独立粮道：曹操短途、畅通；袁绍长途、运力只有 85%
        # 袁绍后方仓刻意只给 800：他真正的粮在乌巢（store 3000），
        # 所以乌巢一烧，袁绍在 12 回合内必崩——这就是官渡的胜负手。
        supplies={
            "wei": Supply(stock=1200, capacity=2000, route=1.00, hub="guandu"),
            "yuan": Supply(stock=800, capacity=2000, route=0.85, hub="wuchao"),
        },
    )


if __name__ == "__main__":
    import json

    cp = _demo()
    print(f"=== {cp.name}（公元 {cp.year} 年）===")
    print(cp.intro)
    print()
    for fid in ("wei", "yuan"):
        f = cp.factions[fid]
        print(f"[{f.name}] 兵力 {cp.total_troops(fid):>7,} 人 | "
              f"城池 {len(cp.cities_of(fid))} 座 | 实力值 {cp.faction_power(fid):.1f}")
        for a in cp.armies_of(fid):
            print(f"    - {a.name:<8} {a.troops:>7,} 人  士气{a.morale:>3}  "
                  f"{a.state.value}  随军粮 {a.food_days} 天")
    print()
    for fid, f in cp.factions.items():
        sup = cp.supply_of(fid)
        need = sup.daily_need(cp.armies_of(fid))
        print(f"[{f.name}] 粮道 {sup.route:.0%} | 仓储 {sup.stock:>5} 千石 | "
              f"日耗 {need:>3} 千石 | 可撑 {sup.stock // max(need, 1):>3} 天")
    print("乌巢城内粮仓：", cp.cities["wuchao"].store, "千石（袁绍中转粮）")

    # 存档往返测试：序列化再反序列化，看数据是否一模一样
    raw = json.dumps(cp.to_dict(), ensure_ascii=False)
    back = Campaign.from_dict(json.loads(raw))
    print()
    print(f"存档往返测试：{len(raw)} 字符，还原后回合 {back.turn}、"
          f"袁绍兵力 {back.total_troops('yuan'):,}、"
          f"颜良状态 {back.armies['yan_head'].state.value}")
    print("结论：结构可用 [OK]" if back.to_dict() == cp.to_dict() else "结论：往返不一致 [FAIL]")
