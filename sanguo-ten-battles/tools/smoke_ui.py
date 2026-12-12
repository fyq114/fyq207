"""
界面逻辑自检（不开窗口）：模拟"选战役 -> 读前情 -> 入局 -> 点击 -> 出兵 -> 存档 -> 推进 -> 打完"。

为什么需要这个：
  画面里看着全是好的，不代表点得通。按钮命中区、弹窗遮罩、状态切换
  这些错都不会报错，只会"点了没反应"或者"点了别的"——只有真的点一遍才发现。

第 7 步加的两条硬检查：
  · 准备界面能不能真的开局（而不是只有一张画）
  · 决断选项里有没有漏出任何"史实"痕迹（这是玩法公平的前提）

第 8 步加的四条：
  · 五个存档位各自独立（存一个不影响另一个，删一个不影响另一个）
  · 覆盖已有存档必须点两次（否则误触一次就丢几十回合）
  · 前情提要在开局前出现、入局后不再出现
  · 「继续存档」是打开槽位列表，不是闷头读 slot1

跑法：python -m tools.smoke_ui
"""

import os
import shutil

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
# 测试不等开场动画：二十来个用例，每个等三秒就是一分多钟的干等
os.environ.setdefault("SANGUO_SKIP_SPLASH", "1")

from core import save as savemod               # noqa: E402
from core import progress as prog              # noqa: E402
from core import settings as pref              # noqa: E402
from ui import history, prepare, prologue, scene, slots  # noqa: E402
from ui.app import App                        # noqa: E402

TRACE_WORDS = ("史实", "★", "史书所载", "正确答案")


def check(name, cond, detail=""):
    print(("[OK]  " if cond else "[FAIL] ") + name + (f"  {detail}" if detail else ""))
    if not cond:
        raise SystemExit(1)


def pick_hist(app):
    """按 core 的标记挑"与史书一致"的那个选项（只有测试能这么干，界面拿不到）。"""
    opts = app.session.options()
    return next((o for o in opts if o.get("historical") and o["available"]), None)


def main():
    # 自检用**临时存档目录**：测试绝不该覆盖玩家真正的进度。
    # 这行是整个自检里最要紧的一行——前面几版都在往 data/saves 里写。
    real_dir = savemod.SAVE_DIR
    savemod.SAVE_DIR = real_dir / "_smoketest"
    shutil.rmtree(savemod.SAVE_DIR, ignore_errors=True)

    # 偏好文件也要重定向，理由和存档一样：测试会把「已看过指引」写成 True，
    # 那玩家下次真开局就再也看不到引导了 —— 看起来像"这个功能没做"。
    real_pref = pref.PATH
    pref.PATH = savemod.SAVE_DIR / "_pref.json"
    # 战绩同理：测试打的那几局不该写进玩家真正的履历，
    # 否则准备界面上会凭空出现"最高 S · 98"。
    real_prog = prog.PATH
    prog.PATH = savemod.SAVE_DIR / "_progress.json"
    try:
        run()
    finally:
        shutil.rmtree(savemod.SAVE_DIR, ignore_errors=True)
        savemod.SAVE_DIR = real_dir
        pref.PATH = real_pref
        prog.PATH = real_prog


def run():
    app = App()

    # ---------- ① 准备界面 ----------
    lay = prepare.layout(app)
    check("准备界面读到十大战役目录", len(lay["rows"]) == 10, f"{len(lay['rows'])} 行")
    check("官渡标记为可玩", any(r["id"] == "guandu" and r["meta"]["available"]
                               for r in lay["rows"]))
    check("存档位固定 5 个", len(savemod.SLOTS) == 5 and len(app.slot_list) == 5,
          str(savemod.SLOTS))
    check("没有存档时「继续存档」不可点",
          not next(b for b in lay["buttons"] if b.action == "resume").enabled)

    # ---------- ② 未编成的战役不能开局 ----------
    # 这里踩过两次：先拿赤壁当"未编成"的样本，赤壁做完就假失败；换成潼关，
    # 潼关做完又假失败。症结不是换哪个 id，而是"拿还没做的东西当固定样本"。
    # 改成从目录里现找一个未编成的 —— 十战全部编成那天，这条会自动跳过。
    todo = next((c["id"] for c in app.catalog if not c.get("available")), None)
    if todo:
        app.pick = todo
        ok = app.start_campaign(todo)
        check("未编成的战役开不了局", (not ok) and app.scene == "prepare"
              and app.session is None, app.toast[0])
    else:
        check("未编成的战役开不了局（十战已全部编成，跳过）", True)

    # ---------- ③ 开局先到前情提要，而不是直接进战场 ----------
    app.pick = "guandu"
    check("点开始先进入前情提要", app.start_campaign("guandu")
          and app.scene == "prologue" and app.session is not None)
    lay = prologue.layout(app)
    p = app.prologue or {}
    check("前情有正文与时间线", bool(p.get("lead")) and len(p.get("timeline", [])) == 6,
          f"{len(p.get('timeline', []))} 节 / {len(p.get('lead', ''))} 字")
    check("前情页读到双方形势（真去算兵力，不是抄文案）",
          len(p.get("factions", [])) == 2
          and sum(f["troops"] for f in p["factions"]) > 100000,
          " / ".join(f"{f['name']} {f['troops']:,}" for f in p["factions"]))
    check("前情页有「入局」和「返回」两个出口",
          {b.action for b in lay["buttons"]} == {"begin", "menu"})

    # 返回列表不该留下半场战役
    prologue.click(app, (lay["buttons"][1].rect.center), lay)
    check("前情页可退回列表（且不残留会话）",
          app.scene == "prepare" and app.session is None)

    app.start_campaign("guandu")
    app.do("begin")
    check("入局后进入战场", app.scene == "game" and app.session is not None)
    check("入局后清掉前情数据（不再重复弹）", app.prologue is None)

    # ---------- ③.5 首次入局先给操作指引 ----------
    # 顺序是有讲究的：先讲怎么点，再给决断。反过来的话，玩家一边读剧情一边找按钮。
    check("首次入局先弹操作指引，而不是决断",
          app.modal is not None and app.modal["kind"] == "tutorial",
          str(app.modal and app.modal["kind"]))
    lay = scene.layout(app)
    acts = {b.action for b in lay["buttons"]}
    check("引导卡有翻页与跳过三个出口",
          {"tut_prev", "tut_next", "tut_never"} <= acts, str(sorted(acts)))
    check("引导卡第 1 页没有「上一步」可点",
          not next(b for b in lay["buttons"] if b.action == "tut_prev").enabled)
    check("引导卡一共 3 页", lay["modal"]["page"] == 0)

    app.do("tut_next")
    app.do("tut_next")
    check("能翻到最后一页", app.tut_page == 2, f"第 {app.tut_page + 1} 页")
    app.do("tut_next")                       # 最后一页的「入局开战」
    check("翻完引导自动接上本回合决断",
          app.modal is not None and app.modal["kind"] == "beat",
          str(app.modal and app.modal["kind"]))
    check("「看过了」写进偏好、不写存档", pref.get("tutorial_seen") is True)

    # 再看一遍不该重弹：偏好生效了，否则每次开新局都念一遍
    app.do("menu")
    app.start_campaign("guandu", with_prologue=False)
    check("看过之后开新局不再弹引导",
          app.modal is not None and app.modal["kind"] == "beat",
          str(app.modal and app.modal["kind"]))

    app.refresh()
    check("开局第 1 回合有待决断节点", app.snap["beat"] is not None,
          str(app.snap["beat"]["title"] if app.snap["beat"] else None))

    # ---------- ④ 决断界面不得泄漏"哪个是史实选项" ----------
    opts = app.snap["beat"]["options"]
    keys = set().union(*(set(o) for o in opts))
    leaked = [o["label"] for o in opts if any(w in o["label"] for w in TRACE_WORDS)]
    check("选项数据里没有 historical 字段", "historical" not in keys, str(sorted(keys)))
    check("选项文字里没有史实暗示", not leaked, str(leaked))

    # ---------- ⑤ 有决断时不能结束回合 ----------
    app.auto_beat = False
    app.advance_turn()
    check("未决断时不能结束回合", app.snap["turn"] == 1 and app.modal["kind"] == "beat",
          f"回合仍是 {app.snap['turn']}")

    # ---------- ⑥ 选一个选项能生效 ----------
    hist = pick_hist(app)
    app.do("choose", hist["id"])
    check("点选项生效", app.session.beat is None, hist["label"])
    check("决断后战报不写'史书未载'",
          not any("史书未载" in s for s in app.session.cp.log),
          str(app.session.cp.log[-1:] if app.session.cp.log else ""))

    # ---------- ⑦ 点部队行能选中 ----------
    app.refresh()
    app.selected = None
    check("未选部队时，提示条指向第 1 步",
          scene.next_hint(app)["step"] == "1", scene.next_hint(app)["text"])

    lay = scene.layout(app)
    check("地图上有看得见的「? 操作指引」入口",
          any(b.action == "help" for b in lay["buttons"]))
    row = next(r for r in lay["army_rows"] if r["id"] == "cao_main")
    app.on_click(row["rect"].center, lay)
    check("点军队行能选中部队", app.selected == "cao_main")
    check("防守状态打不到任何城", app.reach_set() == set(), str(app.reach_set()))
    check("选中待命部队时，提示条让人先去改状态",
          "发兵" in scene.next_hint(app)["text"], scene.next_hint(app)["text"])

    # ---------- ⑧ 改发兵后，普通敌城可达；乌巢仍不可达 ----------
    app.do("set_state", ("cao_main", "发兵"))
    app.refresh()
    check("发兵后黎阳可达", "liyang" in app.reach_set(), str(sorted(app.reach_set())))
    check("乌巢仍不可达（须许攸）", "wuchao" not in app.reach_set())
    check("发兵且有可达敌城时，提示条指向第 3 步",
          scene.next_hint(app)["step"] == "3", scene.next_hint(app)["text"])

    # ---------- ⑨ 点乌巢被"隐秘要地"拦下 ----------
    lay = scene.layout(app)
    hit = next(h for h in lay["city_hits"] if h["id"] == "wuchao")
    app.on_click(hit["rect"].center, lay)
    check("点乌巢被拦下且给出原因", app.modal is None and "许攸" in app.toast[0],
          app.toast[0])

    # ---------- ⑩ 不决能作废节点 ----------
    app.do("end_turn")
    if app.modal and app.modal["kind"] == "report":
        app.do("close_modal")
    app.refresh()
    if app.session.beat:
        before = len(app.session.cp.story)
        app.do("skip")
        check("不决能把节点作废", len(app.session.cp.story) > before,
              app.session.cp.story[-1] if app.session.cp.story else "")

    # ---------- ⑪ 存档位：存 / 覆盖确认 / 读 / 清空 ----------
    turn_before = app.session.cp.turn
    troops_before = app.session.cp.armies["cao_main"].troops

    app.do("slots_save")
    check("按存档打开存档位（不是直接写盘）", app.scene == "slots")
    lay = slots.layout(app)
    check("存档位画出 5 张卡", len(lay["cards"]) == 5)
    slots.click(app, lay["cards"][2]["rect"].center, lay)     # 槽 3
    check("点空槽即存入，并回到战场", app.scene == "game"
          and app.slot_list[2]["exists"], savemod.slot_label("slot3"))
    info = app.slot_list[2]["info"] if "info" in app.slot_list[2] else app.slot_list[2]
    check("存档摘要带着回合与兵力", info["meta"]["turn"] == turn_before
          and info["meta"]["troops"] > 0,
          f"第 {info['meta']['turn']} 回合 / {info['meta']['troops']:,} 人")

    # 覆盖必须先确认：第一次点只挂起确认，不写盘
    app.do("slots_save")
    lay = slots.layout(app)
    app.slot_confirm = None
    slots.click(app, lay["cards"][2]["rect"].center, lay)
    check("覆盖已有存档只挂起确认，不立即写盘",
          app.slot_confirm == ("save", "slot3") and app.scene == "slots",
          str(app.slot_confirm))
    slots.click(app, lay["cards"][2]["rect"].center, lay)      # 再点一次才真写
    check("再点一次才真覆盖", app.scene == "game" and app.slot_confirm is None)

    # 读档：先把局势推进一步，再读回槽 3，回合与兵力必须回到当初
    app.do("end_turn")
    if app.modal and app.modal["kind"] != "over":
        app.do("close_modal")
    moved = app.session.cp.turn
    app.do("slots_load")
    lay = slots.layout(app)
    slots.click(app, lay["cards"][2]["rect"].center, lay)
    check("读档回到存档时的回合与兵力", app.session.cp.turn == turn_before
          and app.session.cp.armies["cao_main"].troops == troops_before,
          f"推进后第 {moved} 回合 → 读档回第 {app.session.cp.turn} 回合 / "
          f"{app.session.cp.armies['cao_main'].troops:,} 人")

    # 清空也要两步
    app.do("slots_load")
    lay = slots.layout(app)
    del_btn = next(b for b in lay["buttons"] if b.action == "slot_del")
    slots.click(app, del_btn.rect.center, lay)
    check("清空只挂起确认，不立即删", app.slot_confirm == ("del", "slot3")
          and app.slot_list[2]["exists"])
    lay = slots.layout(app)
    del_btn = next(b for b in lay["buttons"] if b.action == "slot_del")
    slots.click(app, del_btn.rect.center, lay)
    check("再点一次才真删", not app.slot_list[2]["exists"])
    app.close_slots()

    # 「继续存档」应该打开槽位列表，而不是闷头读 slot1
    app.do("save")                       # 先快存一份（F5 走的是最近用过的槽）
    turn_now = app.session.cp.turn
    app.back_to_menu()
    check("返回列表后能看出有几档存档", app.save_count >= 1, f"{app.save_count} / 5 档")
    app.do("resume")
    check("「继续存档」打开槽位列表", app.scene == "slots" and app.slotmode == "load")
    lay = slots.layout(app)
    # 注意：F5 存的是**最近用过的槽**（前面存过槽 3，所以这次落在槽 3）。
    # 测试不该假设是槽 1，否则测的是"编号"而不是"存档能不能读回来"。
    card = next(c for c in lay["cards"] if c["info"]["exists"])
    slots.click(app, card["rect"].center, lay)
    check("从列表里选中存档能回到那一局",
          app.scene == "game" and app.session is not None
          and app.session.cp.turn == turn_now,
          f"{card['info']['label']} · 第 {app.session.cp.turn if app.session else '?'} 回合")

    # ---------- ⑫ 走到第 7 回合（听许攸），此时乌巢才可打 ----------
    app.start_campaign("guandu", with_prologue=False)
    guard = 0
    while app.session.cp.turn < 7 and not app.session.is_over and guard < 30:
        guard += 1
        app.refresh()
        if app.snap["beat"]:
            p = pick_hist(app)
            app.do("choose", p["id"]) if p else app.do("skip")
        if app.modal and app.modal["kind"] != "over":
            app.do("close_modal")
        app.advance_turn()
        if app.modal and app.modal["kind"] == "report":
            app.do("close_modal")

    app.refresh()
    app.selected = "cao_main"          # 读档会把选中清空，这里要重新点一次部队
    check("听完许攸后乌巢变为可攻", "wuchao" in app.reach_set(),
          str(sorted(app.reach_set())))

    while app.modal is not None and app.modal["kind"] != "over":
        app.do("skip" if app.modal["kind"] == "beat" else "close_modal")

    app.selected = "cao_main"
    app.refresh()
    lay = scene.layout(app)
    hit = next(h for h in lay["city_hits"] if h["id"] == "wuchao")
    app.on_click(hit["rect"].center, lay)
    check("此时点乌巢弹出出战确认", app.modal is not None
          and app.modal["kind"] == "confirm_attack",
          app.modal.get("text", "")[:28] if app.modal else "")
    if app.modal and app.modal["kind"] == "confirm_attack":
        app.do("attack_go", None)
        check("出战后有战报", app.modal is not None and app.modal["kind"] == "battle",
              f"{len(app.modal.get('lines', [])) if app.modal else 0} 条")
        app.do("close_modal")

    # ---------- ⑬ 一路打完 ----------
    guard = 0
    while not app.session.is_over and guard < 40:
        guard += 1
        app.refresh()
        if app.snap["beat"]:
            p = pick_hist(app)
            app.do("choose", p["id"]) if p else app.do("skip")
        if app.modal and app.modal["kind"] != "over":
            app.do("close_modal")
        if app.session.is_over:
            break
        app.advance_turn()
        if app.modal and app.modal["kind"] == "report":
            app.do("close_modal")

    check("能一路点到战役结束", app.session.is_over,
          f"第 {app.session.cp.turn} 回合 / {app.session.reason}")
    if app.modal and app.modal["kind"] == "over":
        check("结束时有结算弹窗", True, app.modal["winner"])
        ev = app.modal.get("score") or {}
        check("结算里带本局评分", ev.get("score", 0) > 0,
              f"{ev.get('score')} 分 · {ev.get('grade')} 级")
        check("评分含五项明细", len(ev.get("items") or []) == 5,
              " ".join(f"{i['name']}{i['got']}/{i['max']}" for i in ev.get("items", [])))
        check("评分明细每项都有依据（可溯源）",
              all(i.get("note") for i in ev.get("items", [])))
        check("史实对照仍是 6 条（挪到战史屏，数据没丢）",
              len(app.review_rows) == 6, f"{len(app.review_rows)} 条")

        rec = prog.of("guandu")
        check("通关成绩写进履历", rec.get("cleared") is True
              and rec.get("best_score") == ev.get("score"),
              f"最高 {rec.get('best_grade')} · {rec.get('best_score')} / "
              f"打了 {rec.get('runs')} 局 赢 {rec.get('wins')} 局")

        # ---------- 战史屏：完整历史故事 ----------
        h = app.session.cp.history or {}
        check("剧本里有完整战史", len(h.get("chapters") or []) >= 6,
              f"{len(h.get('chapters') or [])} 章 / {len(h.get('aftermath') or '')} 字战后论")

        app.do("open_history")
        check("从结算能进战史屏",
              app.scene == "history" and app.history_view is not None)
        lay = history.layout(app)
        check("战史分页（章节 + 战后之论）", len(lay["pages"]) >= 3,
              f"{len(lay['pages'])} 页")
        check("首页「上一页」不可点",
              not next(b for b in lay["buttons"] if b.action == "hist_prev").enabled)

        app.do("hist_next")
        check("能翻到下一页", app.history_page == 1)
        app.do("hist_prev")
        check("能翻回上一页", app.history_page == 0)

        app.do("hist_back")
        check("从战史返回结算弹窗",
              app.scene == "game" and app.modal is not None
              and app.modal["kind"] == "over")
        check("返回结算不会重复记成绩", prog.of("guandu").get("runs") == 1,
              f"runs={prog.of('guandu').get('runs')}")

    # ---------- ⑭ 回准备界面再开一局 ----------
    app.do("menu")
    check("能返回战役列表", app.scene == "prepare" and app.session is None)

    # ---------- ⑮ 列表上的"游戏进度" ----------
    # 先清空存档：这时没有任何"打到一半"的局，列表应该回落到"最好成绩"。
    # （上面刚打过一局，所以成绩是有的。）
    for s in savemod.SLOTS:
        savemod.delete_session(s)
    app.do("menu")
    txt = app.campaign_badge("guandu")["text"]
    check("没有存档时，列表显示通关的最好成绩（不再是「可玩」）",
          "最高" in txt and "可玩" not in txt, txt)
    check("没开过的战役显示未开局",
          app.campaign_badge("chibi")["text"] == "未 开 局",
          app.campaign_badge("chibi")["text"])

    app.start_campaign("guandu")
    check("返回后能再开官渡", app.session is not None and app.session.cp.turn == 1)
    check("再开时又先给前情（新的一局从头讲）", app.scene == "prologue")

    app.do("begin")
    app.do("restart")
    check("重开后回到第 1 回合且跳过前情",
          app.session.cp.turn == 1 and not app.session.is_over and app.scene == "game")

    # 存一个"打到一半"的档，列表现应改口说"进行中 · 第 N 回合"
    app.do("end_turn")
    if app.modal and app.modal["kind"] == "report":
        app.do("close_modal")
    app.slot_save("slot1")
    app.do("menu")
    txt = app.campaign_badge("guandu")["text"]
    check("有未打完的存档时，列表显示进行到第几回合",
          "进行中" in txt, txt)
    check("进行中显示的是存档里的回合数",
          app.running_games.get("guandu", 0) >= 1,
          f"第 {app.running_games.get('guandu')} 回合")

    print("\n界面交互链自检通过 [OK]")


if __name__ == "__main__":
    main()
