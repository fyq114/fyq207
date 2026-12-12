# /// script
# dependencies = ["pygame"]
# ///
"""
三国 · 十大战役  —— 程序入口

职责只有三件事：
  1. 初始化 pygame（在 ui/app.py 里）
  2. 跑主循环（每帧：收事件 -> 更新 -> 绘制）
  3. 干净退出

业务逻辑一律不在这里。这个文件现在只有 30 行，是好事：
游戏越做越大，入口文件不该跟着变胖。

为什么要分桌面 / 网页两条路（第 11 步加分享链接时才出现）：
  桌面版的循环是 while + clock.tick(60) —— 它"睡"在进程里，没人管。
  网页版（WebAssembly）跑在浏览器的主线程上，一个不交还控制权的 while
  就是死循环：画面不刷新、键盘递不进来、标签页显示"无响应"。
  所以网页这边必须走 async 循环，每帧 await 一下。
  判据只有 sys.platform —— 编译成 wasm 之后它恰好是 "emscripten"，
  不需要额外的开关，也不会在桌面上误入这一支。
"""

import sys

from ui.app import main as run_game
from ui.app import selftest


def run_web() -> None:
    import asyncio

    from ui.app import App

    asyncio.run(App().run_async())


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    elif sys.platform == "emscripten":
        run_web()
    else:
        run_game()
