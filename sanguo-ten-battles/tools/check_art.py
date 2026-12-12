"""
战场形貌自检：地形底图、城池模型、部队牌。

为什么单独一份：
  这一层不参与任何规则 —— 画错了照样能打通关，胜负一分不差。
  所以它坏了不会有人报错，只会慢慢变成"一堆方块压在图上"（这正是改造前的样子）。
  于是把"该看出来的东西"写成断言：
    底图 是不是真的按地貌画了（江 / 山脊 / 田垄），亮不亮、会不会重复生成
    城池 城防高的该比城防低的大、模型不许压住城名、命中框要盖住模型
    牌   名字不许溢出、旗要是势力色、旗会动、溃散要看得出来

用法：
  python -m tools.check_art            跑全部检查 + 生成截图
  python -m tools.check_art --quiet    只跑检查
"""

from __future__ import annotations

import hashlib
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SANGUO_SKIP_SPLASH", "1")

import pygame

PASS = 0
FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  [OK]   {name}" + (f"  —— {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name}  {detail}")
    return ok


CAMPAIGNS = ("guandu.json", "chibi.json", "tongguan.json", "hefei.json",
             "hanzhong.json", "xiangfan.json", "yiling.json", "jieting.json",
             "wuzhangyuan.json", "mieshu.json")

# 每场该是什么地貌。这张表是"读剧本读出来"的，不是抄程序输出 ——
# 拿程序输出当期望值，改坏了照样通过。
EXPECT_BIOME = {
    "guandu.json": "原",        # 中原平原
    "chibi.json": "水",         # 江湖，八城无一写地形，靠战役名兜底
    "tongguan.json": "山",      # 关陇
    "hefei.json": "水",         # 江淮
    "hanzhong.json": "山",      # 汉中，三座关城
    "xiangfan.json": "水",      # 荆襄，汉水
    "yiling.json": "水",        # 荆楚，峡江
    "jieting.json": "山",       # 陇右，五座关城
    "wuzhangyuan.json": "原",   # 渭南，四座原城压过三座关城
    "mieshu.json": "山",        # 阴平，关城与原城各四
}


def _snapshot_cities(cp):
    return [{"id": c.id, "name": c.name, "x": c.x, "y": c.y, "terrain": c.terrain,
             "water": c.water, "wall": c.wall, "store": c.store,
             "owner": c.faction_id} for c in cp.cities.values()]


# ============================================================
# ① 地貌判定
# ============================================================
def part_biome():
    from core import scenario
    from ui import art

    print("\n=== ① 这一局是什么地貌 ===")
    for f in CAMPAIGNS:
        cp = scenario.load(f)
        cities = _snapshot_cities(cp)
        got = art.biome_of(cp.terrain, cities)
        check(f"{cp.name} 判成「{EXPECT_BIOME[f]}」", got == EXPECT_BIOME[f],
              f"战役名 {cp.terrain!r} / 城池地形 "
              f"{ {c['terrain'] or '空': 0 for c in cities}.keys()} → 判成 {got}")

    # 城池投票要能压过战役名：赤壁的战役名写"江湖"，但若八城都标成"关"，
    # 那是剧本改了地形，图就该跟着变山，不能死认战役名。
    fake = [{"terrain": "关"} for _ in range(6)]
    check("城池地形能压过战役名（六座关城 → 山）",
          art.biome_of("江湖", fake) == "山", art.biome_of("江湖", fake))
    fake2 = [{"terrain": "水"}, {"terrain": "水"}, {"terrain": ""}]
    check("只有两座水城时不翻盘（三座里两座水 = 水）",
          art.biome_of("平原", fake2) == "水", art.biome_of("平原", fake2))
    check("旧数据的 water 布尔也算水城",
          art.biome_of("", [{"water": True}, {"water": True}]) == "水")
    check("什么都没有时兜底成平原",
          art.biome_of("", [{}]) == "原", art.biome_of("", [{}]))


# ============================================================
# ② 底图
# ============================================================
def _avg_rgb(surf: pygame.Surface) -> tuple:
    """抽查取平均色。不引 numpy：这点像素，一千次 get_at 也就一两毫秒。"""
    rs = gs = bs = n = 0
    for x in range(6, surf.get_width() - 6, 9):
        for y in range(6, surf.get_height() - 6, 9):
            c = surf.get_at((x, y))
            rs += c[0]
            gs += c[1]
            bs += c[2]
            n += 1
    return (rs // n, gs // n, bs // n)


def _count_color(surf, rgb, box=None, tol=0) -> int:
    """数一数框里有多少个像素接近某个颜色。"""
    box = box or surf.get_rect()
    hit = 0
    for x in range(box.left, box.right, 2):
        for y in range(box.top, box.bottom, 2):
            c = surf.get_at((x, y))
            if all(abs(c[i] - rgb[i]) <= tol for i in range(3)):
                hit += 1
    return hit


def _digest(surf: pygame.Surface) -> str:
    return hashlib.md5(pygame.image.tostring(surf, "RGB")).hexdigest()


def part_ground():
    from core import scenario
    from ui import art, scene

    print("\n=== ② 地形底图 ===")
    cp = scenario.load("chibi.json")
    cities = _snapshot_cities(cp)
    mp = scene._map_scale(cities)
    inner = mp["inner"]

    g1 = art.ground(inner, cp.name, cp.terrain, cities, mp["pos"])
    g2 = art.ground(inner, cp.name, cp.terrain, cities, mp["pos"])
    check("同一场战役的底图只画一次（缓存命中）", g1 is g2)
    check("底图尺寸与地图内框一致", g1.get_size() == inner.size,
          f"{g1.get_size()} / {inner.size}")

    # 确定性：清缓存重画，像素必须一模一样。
    # 这一条不成立的话，读一次档山就换个形状，玩家会以为"读档读坏了"。
    d1 = _digest(g1)
    art.clear_cache()
    g3 = art.ground(inner, cp.name, cp.terrain, cities, mp["pos"])
    check("清掉缓存重画，像素完全一致（山形不随机漂移）",
          _digest(g3) == d1, f"{d1[:8]} → {_digest(g3)[:8]}")
    check("换一场战役就是另一张底图", g3 is not g1)

    # 亮度：太暗等于没画地形，太亮压不住城池与字。
    avg = _avg_rgb(g3)
    lum = sum(avg) / 3
    check("底图亮度落在 20~46 之间（看得见地形，又不抢城与字）",
          20 <= lum <= 46, f"平均色 {avg} 亮度 {lum:.0f}")

    # 河道：赤壁是水战，图上必须有水色的一条带
    river = _count_color(g3, (26, 40, 53), tol=4)
    check("赤壁的底图里真的画了江（河道填色成片出现）", river > 800,
          f"{river} 个采样点")
    # 江不该贴着最上边：那样就成了"天上一条河"
    rows = [y for y in range(0, inner.height, 4)
            if _count_color(g3, (56, 78, 96), box=pygame.Rect(0, y, inner.width, 4),
                            tol=3) > 6]
    check("江岸线出现在下半张图（不是挂在顶上）",
          bool(rows) and min(rows) > inner.height * 0.35,
          f"岸线行 {rows[:3]} / 内框高 {inner.height}")

    # 山脊：街亭是山地，必须有山色与散峰
    cp2 = scenario.load("jieting.json")
    c2 = _snapshot_cities(cp2)
    mp2 = scene._map_scale(c2)
    art.clear_cache()
    gj = art.ground(mp2["inner"], cp2.name, cp2.terrain, c2, mp2["pos"])
    ridge = _count_color(gj, (43, 45, 52)) + _count_color(gj, (52, 54, 61))
    check("街亭的底图里真的有山（脊线与散峰成片出现）", ridge > 300, f"{ridge} 个采样点")
    check("山与水的底图不是同一张", _digest(gj) != d1)

    # 平原：官渡要有田垄那条路的土色
    cp3 = scenario.load("guandu.json")
    c3 = _snapshot_cities(cp3)
    mp3 = scene._map_scale(c3)
    art.clear_cache()
    gp = art.ground(mp3["inner"], cp3.name, cp3.terrain, c3, mp3["pos"])
    field = _count_color(gp, (54, 52, 43), tol=2) + _count_color(gp, (60, 57, 47), tol=2)
    check("官渡的底图里有田垄与官道", field > 60, f"{field} 个采样点")

    avg3 = _avg_rgb(gp)
    check("平原偏暖、江湖偏冷（不是三张一样的灰）",
          avg3[0] >= avg3[2] and avg[2] >= avg[0],
          f"原 {avg3} / 水 {avg}")
    return inner


# ============================================================
# ③ 城池
# ============================================================
def part_city():
    from ui import art, theme
    from ui.widgets import hex_rgb

    print("\n=== ③ 城池模型 ===")
    # TIER_W 是按"档"索引的：tier2 大城在 [2]，所以是倒着递增
    check("城墙随城防加厚（据点 < 城 < 大城）",
          art.TIER_W[0] < art.TIER_W[1] < art.TIER_W[2], f"{art.TIER_W}")
    check("城防 95 判大城、60 判中城、20 判据点",
          (art.tier_of(95), art.tier_of(60), art.tier_of(20)) == (2, 1, 0),
          str((art.tier_of(95), art.tier_of(60), art.tier_of(20))))

    surf = pygame.Surface((140, 120))
    for tier in (2, 1, 0):
        surf.fill((24, 25, 29))
        b = art.city(surf, 70, 60, tier, hex_rgb("#b0554a"), "", False, 0)
        # 模型不许压到城名：城名画在 cy+21，模型底边必须在上边
        check(f"tier{tier} 模型不压城名（底边 {b.bottom} < 城名顶 81）", b.bottom < 81)
        # 模型要在命中框里（命中框是 bbox.inflate(6,6)，这里验方向）
        check(f"tier{tier} 模型高 {b.height}、宽 {b.width}，都在命中框内",
              b.width <= art.CITY_HIT + 16 and b.height <= art.CITY_HIT,
              f"{b.width}×{b.height}")

    # 势力色要真的用上：同一座城换个势力，画出来的像素必须不同
    def shot(col_hex, terrain="", wall_tier=2, reach=False, now=0):
        s = pygame.Surface((120, 110))
        s.fill((24, 25, 29))
        art.city(s, 60, 55, wall_tier, hex_rgb(col_hex), terrain, reach, now)
        return s

    a = shot("#b0554a")
    b = shot("#4a8f7a")
    check("换一个势力，城就不是同一个颜色",
          _digest(a) != _digest(b))

    # 地形要真的画出来：关/水/原 三种，两两都该不一样
    d = {t: _digest(shot("#b0554a", t)) for t in ("关", "水", "原", "")}
    check("关 / 水 / 原 / 无 四种长相互不相同",
          len({d["关"], d["水"], d["原"], d[""]}) == 4,
          "四张图两两不同" if len(set(d.values())) == 4 else str(len(set(d.values()))))

    # 可攻标记：加了金框就得跟不加不一样，而且金框在模型外面
    plain, gold = shot("#b0554a"), shot("#b0554a", reach=True)
    check("可攻的城多画了金框（像素不同）", _digest(plain) != _digest(gold))
    gold_px = sum(1 for x in range(120) for y in range(110)
                  if gold.get_at((x, y))[:3] != plain.get_at((x, y))[:3])
    check("金框只是四角刻线，不会把整座城涂一遍（改动像素 < 900）",
          30 < gold_px < 900, f"{gold_px} 个像素")

    # 旗要摆：不同时刻画出来的像素不同
    check("城池的旗在摆（相隔 200ms 两张不一样）",
          _digest(shot("#b0554a", now=0)) != _digest(shot("#b0554a", now=200)))


# ============================================================
# ④ 部队牌
# ============================================================
def part_tag():
    from core import scenario
    from ui import art, theme
    from ui.widgets import hex_rgb

    print("\n=== ④ 部队牌 ===")

    # 名字不许溢出：牌宽固定 108，营占左边 22，文字从 26 起
    f = theme.font(12)
    worst, worst_name = 0, ""
    for f_ in CAMPAIGNS:
        cp = scenario.load(f_)
        for a in cp.armies.values():
            w = f.size(a.name)[0]
            if w > worst:
                worst, worst_name = w, a.name
    check("最长的部队名也放得下（26 + 字宽 ≤ 104）",
          art.TEXT_X + worst <= art.TAG_W - 4,
          f"{worst_name} {worst}px → {art.TEXT_X + worst} / {art.TAG_W}")

    def shot(col_hex, state="发兵", sel=False, now=0):
        s = pygame.Surface((art.TAG_W + 8, art.TAG_H + 8))
        s.fill((24, 25, 29))
        r = pygame.Rect(4, 4, art.TAG_W, art.TAG_H)
        art.tag_card(s, r, hex_rgb(col_hex), state, sel, now)
        return s

    # 旗要真的是势力色（不是随手一个灰旗）
    col = hex_rgb("#b0554a")
    s = shot("#b0554a")
    hit = _count_color(s, col, box=pygame.Rect(4, 4, art.CAMP_W + 4, art.TAG_H), tol=2)
    check("牌左上的旗用的是势力色", hit >= 10, f"{hit} 个同色像素")

    check("选中与不选中不一样",
          _digest(shot("#b0554a", sel=True)) != _digest(shot("#b0554a", sel=False)))
    check("旗在摆（相隔 200ms 两张不一样）",
          _digest(shot("#b0554a", now=0)) != _digest(shot("#b0554a", now=200)))

    # 五种状态：溃散必须一眼看得出来（旗倒 + 斜杠）
    # 四种未溃状态画法相同是有意的：牌面只负责"这是谁、多少人、什么状态"，
    # 状态的区分交给下面那行字与颜色（侧栏另有色块）。这里只验它们都不崩。
    base = shot("#b0554a", "发兵")
    for st in ("防守", "屯田", "待命"):
        shot("#b0554a", st)
    check("防守 / 屯田 / 待命 三种牌都画得出来（不崩）", True)
    rout = shot("#b0554a", "溃散")
    diff = sum(1 for x in range(rout.get_width()) for y in range(rout.get_height())
               if rout.get_at((x, y))[:3] != base.get_at((x, y))[:3])
    check("溃散的牌与正常的明显不同（倒旗 + 朱红斜杠）", diff > 60,
          f"{diff} 个像素不同")

    # ---- 两行字不许叠 ----
    # 这一条是玩家报的："军队的名字和状态重叠在一起"。原来只验了名字不溢出，
    # 没人验过两行之间有没有空隙 —— 而空隙是"摆位写死 + 换字号"一碰就坏的东西。
    # 用最长的一支部队名 + 最宽的"兵力 · 状态"去量，取最坏情况。
    from ui import scene

    worst_name, worst_sub = "", ""
    for f_ in CAMPAIGNS:
        cp = scenario.load(f_)
        for a in cp.armies.values():
            sub = f"{a.troops:,} · {a.state.value}"
            if theme.font(art.TAG_NAME_SIZE).size(a.name)[0] > \
                    theme.font(art.TAG_NAME_SIZE).size(worst_name)[0]:
                worst_name = a.name
            if theme.font(art.TAG_SUB_SIZE).size(sub)[0] > \
                    theme.font(art.TAG_SUB_SIZE).size(worst_sub)[0]:
                worst_sub = sub

    s2 = pygame.Surface((art.TAG_W + 8, art.TAG_H + 8))
    rr = pygame.Rect(4, 4, art.TAG_W, art.TAG_H)
    top, bot = art.tag_text(s2, rr, worst_name, worst_sub, theme.CINNABAR)
    check("牌上两行字不相交（名字下沿 ≤ 状态上沿）",
          top.bottom <= bot.top,
          f"名字 {top.bottom} / 状态 {bot.top}（{worst_name} + {worst_sub}）")
    check("牌上第二行没有压到底边",
          bot.bottom <= rr.bottom - 1, f"字底 {bot.bottom} / 牌底 {rr.bottom}")
    check("牌上两行都没超出右边界",
          top.right <= rr.right - 2 and bot.right <= rr.right - 2,
          f"名字到 {top.right} / 状态到 {bot.right} / 牌右 {rr.right}")

    # ---- 侧栏一行：名字与状态色块也不许叠 ----
    # 行高有几种（两方 58、三方 52、八支部队压到 44），选中的那一行再加 34
    # 给状态按钮让位。每一种都要成立 —— 街亭八支部队用的正是 44 那一档。
    bad_rows = []
    for base in (44, 52, 58):
        for sel in (False, True):
            h = base + (34 if sel else 0)
            m = scene.army_row_metrics(h, sel)
            name_bottom = m["name_y"] + m["name_h"]
            if name_bottom > m["chip_y"] or m["chip_y"] + m["chip_h"] > h - 1:
                bad_rows.append(f"{h}{'选' if sel else ''}:{name_bottom}>{m['chip_y']}")
    check("侧栏每一档行高里，名字与状态色块都不相交", not bad_rows,
          " ".join(bad_rows) if bad_rows else "44/52/58 及选中 +34 共六档")


# ============================================================
# ⑤ 十场全量：布局不崩、命中框盖住模型、标签不压城名
# ============================================================
def part_all(shots: bool):
    """十场摆一遍：命中框、牌数、牌与牌、牌与城名/城模型。"""
    from core import scenario
    from ui import art, scene, theme

    print("\n=== ⑤ 十场全量出图 ===")
    import ui.app as appmod

    for f in CAMPAIGNS:
        app = appmod.App()
        cid = f.replace(".json", "")
        app.start_campaign(cid)
        app.do("begin")
        if app.modal and app.modal.get("kind") == "tutorial":
            app.finish_tutorial()
        app.modal = None
        app.refresh()

        lay = scene.layout(app)
        scene.draw(app.screen, app, lay)

        hits = lay["city_hits"]
        cities = app.snap["cities"]
        check(f"{cid}：{len(cities)} 座城都排上了地图", len(hits) == len(cities))

        inner = lay["map"]["inner"]
        bad = [h["id"] for h in hits if not inner.contains(h["rect"])]
        check(f"{cid}：命中框都在地图内框里", not bad, ", ".join(bad))

        # 命中框必须盖住画出来的模型 —— 这一条是"看着在那儿、点不到"的守门人
        miss = []
        for c in cities:
            p = lay["map"]["pos"][c["id"]]
            b = art.city_bbox(p[0], p[1], art.tier_of(c["wall"]), c["terrain"] or "")
            hit = next(h["rect"] for h in hits if h["id"] == c["id"])
            # 允许边缘被内框裁掉（极靠边的城），中心与城门那一段必须能点
            core = pygame.Rect(b.x, b.bottom - 14, b.width, 14)
            if not hit.contains(core):
                miss.append(c["name"])
        check(f"{cid}：城的命中框盖住了城墙那一段", not miss, ", ".join(miss))

        tags = lay.get("army_tags") or []
        on_map = [a for a in app.snap["armies"]
                  if a["location_id"] in lay["map"]["pos"]]
        check(f"{cid}：驻在城上的 {len(on_map)} 支部队都画了牌",
              len(tags) == len(on_map),
              f"{len(tags)} 张牌 / {len(on_map)} 支在城上 / "
              f"{len(app.snap['armies']) - len(on_map)} 支位置不明")

        clash = []
        for i in range(len(tags)):
            for j in range(i + 1, len(tags)):
                c2 = tags[i]["rect"].clip(tags[j]["rect"])
                if c2.width > 2 and c2.height > 2:
                    clash.append(f"{tags[i]['id']}×{tags[j]['id']}")
        check(f"{cid}：部队牌互不重叠", not clash, ", ".join(clash))

        fn, fs = theme.font(15, True), theme.font(12)
        covered = []
        for t in tags:
            for c in cities:
                p = lay["map"]["pos"][c["id"]]
                sub = f"粮{c['store']}" if c["store"] > 0 else ""
                bw = max(fn.size(c["name"])[0], fs.size(sub)[0] if sub else 0)
                # 和 scene 里登记的 fixed 用同一套内缩：外侧 4 像素是留白，
                # 拿留白当"压住了字"，会把正常的空隙也算成错。
                r = pygame.Rect(p[0] - bw // 2 + 3, p[1] + 19, bw - 6, 38)
                c2 = t["rect"].clip(r)
                if c2.width > 2 and c2.height > 2:
                    covered.append(f"{t['id']}压{c['name']}")
        check(f"{cid}：部队牌不压城名与「粮 xxx」", not covered, ", ".join(covered))

        if shots:
            pygame.image.save(app.screen, f"assets/ui_{cid}_map.png")


# ============================================================
# ⑥ 遮挡总账：顶栏、城名出框、摆位穷举
# ============================================================
def part_overlap():
    """
    这一节是玩家截图逼出来的，三条都是"画面对、但读不出来"的错：

      ① 顶栏：「有斥候情报」正好落在「退出」按钮底下，只在按钮下沿露一条字头；
         执方那行加了难度后缀之后，又顶到回合数上。
      ② 城名出框：最南那座城的「粮120」骑在地图内框的边线上，
         一半在框里一半在框外，看着像被裁了。
      ③ 牌压城：部队牌的四选一候选里没有干净位时，它会挑"最不坏"的，
         于是一块牌盖住邻城的名字、或者盖住那座城自己的城墙（只露旗尖）。
         城里堆到七八支时更明显。

    "初始局面摆得下"不等于"打得下去" —— 部队一移动，牌的位置全变。
    所以 ③ 用穷举：把部队按各种分法摆到城上，逐块验。
    """
    from core import scenario
    from ui import art, scene, theme
    import random

    print("\n=== ⑥ 顶栏 / 城名 / 摆位穷举 ===")

    # ---- ① 顶栏：三段字与五个按钮互不相交 ----
    # 情报出现与否、天气地形、执方名字长短、难度后缀，都会改变这一行的长度。
    bad = []
    for f in CAMPAIGNS:
        cp = scenario.load(f)
        for r in scenario.roles(cp):
            for intel in (False, True):
                snap = {"year": cp.year, "campaign": cp.name,
                        "player_name": r["name"], "difficulty": {"level": r["difficulty"]},
                        "turn": 12, "max_turn": 12, "weather": cp.weather,
                        "terrain": cp.terrain, "has_intel": intel}
                texts = scene.top_text_rects(snap)
                for t in texts:
                    for q in texts:
                        if t is q:
                            continue
                        c = t.clip(q)
                        if c.width > 0 and c.height > 0:
                            bad.append(f"{cp.name}/{r['name']} 顶栏文字互压")
                quit_x = scene.top_bar_metrics(snap)["quit_x"]
                quit_r = pygame.Rect(quit_x, 13, scene.QUIT_W, 42)
                for t in texts:
                    c = t.clip(quit_r)
                    if c.width > 0 and c.height > 0:
                        bad.append(f"{cp.name}/{r['name']}/情报{intel} 退出压字 {c.width}×{c.height}")
                # 退出右沿要给「待决断」留位置（那一枚在 812 起）
                if quit_r.right > 804:
                    bad.append(f"{cp.name}/{r['name']} 退出撞到待决断 {quit_r.right}")
    check("顶栏：执方/难度/回合/天时/情报与五个按钮互不相交", not bad,
          f"{len(bad)} 处：" + "；".join(bad[:4]))

    # ---- ② 城名与「粮 xxx」不许探出地图内框 ----
    bad = []
    for f in CAMPAIGNS:
        cp = scenario.load(f)
        cities = _snapshot_cities(cp)
        mp = scene._map_scale(cities)
        inner = mp["inner"]
        fn, fs = theme.font(15, True), theme.font(12)
        for c in cities:
            p = mp["pos"][c["id"]]
            b = art.city_bbox(p[0], p[1], art.tier_of(c["wall"]), c.get("terrain") or "")
            rn = pygame.Rect((0, 0), fn.size(c["name"]))
            rn.midtop = (p[0], p[1] + 21)
            boxes = [("城", b), ("名", rn)]
            if c["store"] > 0:
                rs = pygame.Rect((0, 0), fs.size(f"粮{c['store']}"))
                rs.midtop = (p[0], p[1] + 39)
                boxes.append(("粮", rs))
            for tag, r in boxes:
                if not inner.contains(r):
                    bad.append(f"{cp.name} {c['name']}{tag}")
    check("十场：城池模型与城名、「粮 xxx」都在地图内框里（不吃边线）", not bad,
          "；".join(bad[:6]))

    # ---- ③ 摆位穷举：牌不压城名、不盖城、牌与牌不叠 ----
    bad = []
    cases = 0
    for f in CAMPAIGNS:
        cp = scenario.load(f)
        cities = _snapshot_cities(cp)
        mp = scene._map_scale(cities)
        inner = mp["inner"]
        fn, fs = theme.font(15, True), theme.font(12)
        fixed, blocked = [], []
        for c in cities:
            p = mp["pos"][c["id"]]
            bw = max(fn.size(c["name"])[0],
                     fs.size(f"粮{c['store']}")[0] if c["store"] > 0 else 0) + 8
            fixed.append(pygame.Rect(p[0] - bw // 2 + 3, p[1] + 19, bw - 6, 38))
            blocked.append(art.city_bbox(p[0], p[1], art.tier_of(c["wall"]),
                                         c.get("terrain") or ""))
        ids = [c["id"] for c in cities]
        n_army = max(1, len(cp.armies))
        rng = random.Random(f)
        plans = []
        # 均匀铺开
        plans.append([[i] for i in range(min(n_army, len(ids)))])
        # 全挤在一座城（最坏情况：地图上只剩一条缝）——
        # 注意是"一次只在那一座城"，不是"每座城都塞满"：
        # 后者等于把本场部队凭空乘了八倍，摆不下是必然的，测它没有意义。
        for i in range(len(ids)):
            plans.append([[i] * n_army])
        # 随机分布：本场全部部队分给若干城，每城最多三支
        for _ in range(25):
            left, g = n_army, {}
            while left > 0:
                ci = rng.randrange(len(ids))
                take = min(left, rng.randint(1, 3))
                g.setdefault(ci, []).extend([ci] * take)
                left -= take
            plans.append(list(g.values()))

        for plan in plans:
            cases += 1
            groups, k = [], 0
            for grp in plan:
                ci = grp[0]
                members = [{"id": f"a{k + t}", "state": "待命"} for t in range(len(grp))]
                k += len(grp)
                groups.append((ids[ci], mp["pos"][ids[ci]][0],
                               mp["pos"][ids[ci]][1], members))
            boxes = scene.place_tags(groups, fixed, blocked, inner)
            allr = []
            for cid, _px, _py, members in groups:
                for one in boxes[cid]:
                    allr.append((cid, one))
                    if scene._hard_hit(one, fixed, blocked, inner):
                        bad.append(f"{cp.name}/{cid}×{len(members)} 压城或出界")
            for i in range(len(allr)):
                for j in range(i + 1, len(allr)):
                    c2 = allr[i][1].clip(allr[j][1])
                    if c2.width > 2 and c2.height > 2:
                        bad.append(f"{cp.name} {allr[i][0]}×{allr[j][0]} 叠 {c2.width}×{c2.height}")
    check("摆位穷举：任何分法下牌都不压城名、不盖城、不互相叠",
          not bad, f"{cases} 种分法，{len(bad)} 处：" + "；".join(bad[:4]))



def main():
    shots = "--quiet" not in os.sys.argv
    pygame.init()
    pygame.display.set_mode((1280, 800))

    part_biome()
    part_ground()
    part_city()
    part_tag()
    part_all(shots)
    part_overlap()

    print("\n" + "-" * 62)
    print(f"通过 {PASS} 项，失败 {FAIL} 项")
    if FAIL:
        print("战场形貌自检未通过 [FAIL]")
    else:
        print("战场形貌自检通过 [OK]")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
