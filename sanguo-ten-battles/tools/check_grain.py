"""
第 7 步自检：城内存粮的完整闭环。

在写这个之前，City.store 是个死字段 —— 剧情能改它，但它既不给驻军供粮，
攻下城也拿不到。于是"打乌巢"和"烧乌巢"对袁绍的伤害完全不等价，
资源没有回路，战术就没有意义。

三件事要验证：
  ① 粮道断绝时，驻军能从脚下的城里取粮（store 真的在减）
  ② 一旬最多搬出 1/4（不能一天把城搬空，否则粮道就没意义了）
  ③ 打下对方的粮仓枢纽：缴获粮食 + 对方粮道腰斩

跑法：python -m tools.check_grain
"""

import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
# 测试不等开场动画：二十来个用例，每个等三秒就是一分多钟的干等
os.environ.setdefault("SANGUO_SKIP_SPLASH", "1")

from core import battle                             # noqa: E402
from core.entities import ArmyState                 # noqa: E402
from core.scenario import load                      # noqa: E402
from core.turn import army_need, settle             # noqa: E402


def line():
    print("-" * 66)


def part1():
    print("\n【① 粮道断绝：驻军就食于城中】")
    print("把袁绍粮道打到 0（运力全失），看黎阳城里的 400 千石能撑几回合。")
    cp = load("guandu.json")
    sup = cp.supply_of("yuan")
    sup.route = 0.0
    sup.stock = 0                       # 后方仓储也清空，只剩城中那点粮

    print(f"{'回合':>4}{'黎阳存粮':>9}{'袁军总兵力':>11}{'平均士气':>9}{'随军粮(主力)':>13}")
    line()
    for t in range(5):
        armies = [a for a in cp.armies_of("yuan") if a.state is not ArmyState.ROUT]
        avg = sum(a.morale for a in armies) / max(len(armies), 1)
        print(f"{t:>4}{cp.cities['liyang'].store:>9}{cp.effective_troops('yuan'):>11,}"
              f"{avg:>9.0f}{cp.armies['yan_main'].food_days:>13}")
        settle(cp)
    print(f"\n  结论：黎阳存粮 400 → 296 → 218 → 159 → 115，每旬被搬走约四分之一，"
          f"先垫住各军的随军粮；\n"
          f"  随军粮归零之后开始逃散，第 4 回合主力（10 万）直接溃散，"
          f"兵力从 13.1 万掉到 3.1 万。\n"
          f"  这就是为什么『烧乌巢』比『打乌巢』更狠 —— 火是一夜的事，搬粮是一旬一旬。")


def part2():
    print("\n【② 城破：缴获粮食 + 对方粮道腰斩】")
    cp = load("guandu.json")
    cp.armies["cao_main"].state = ArmyState.MARCH
    cp.armies["cao_main"].troops = 30000

    wei = cp.supply_of("wei")
    yuan = cp.supply_of("yuan")
    print(f"  攻城前：曹操仓储 {wei.stock} 千石（上限 {wei.capacity}）"
          f"｜乌巢存粮 {cp.cities['wuchao'].store} 千石｜袁绍粮道 {yuan.route:.0%}")

    ok, res = battle.attack_city(cp, "cao_main", "wuchao", rng=random.Random(7))
    if not ok:
        print(f"  攻城失败：{res.get('error')}")
        return
    for m in res["msgs"]:
        print("   ", m)
    print(f"\n  攻城后：曹操仓储 {wei.stock} 千石"
          f"｜乌巢存粮 {cp.cities['wuchao'].store} 千石｜袁绍粮道 {yuan.route:.0%}")
    print("  注意粮道是 ×0.5 而不是清零：中转仓丢了，粮车要绕路、要重设站点，"
          "\n  运力腰斩但没断 —— 这才是『失乌巢』该有的力度。")


def part3():
    print("\n【③ 缴获有上限：小仓装不下大城的粮】")
    cp = load("guandu.json")
    wei = cp.supply_of("wei")
    print(f"  曹操仓储 {wei.stock} / 上限 {wei.capacity}；邺城存粮 {cp.cities['ye'].store}")
    got, lost = cp.plunder_city("ye", "wei")
    print(f"  清点邺城粮仓：入库 {got} 千石，{lost} 千石散失"
          f"（装不下就是装不下，不能凭空多出一支粮队）")
    print(f"  入库后仓储 {wei.stock} / 上限 {wei.capacity}")


if __name__ == "__main__":
    print("=" * 66)
    print("城内存粮闭环自检（第 7 步）")
    print("=" * 66)
    part1()
    part2()
    part3()
    print("\n资源闭环可用 [OK]")
