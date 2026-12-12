"""
一次性补丁：让 pygbag 的运行时从**自己的站**取 Python 包索引。

────────────────────────────────────────────
问题长什么样
────────────────────────────────────────────
页面能开、wasm 也下来了（运行时已自托管），但 Python 里 `async_repos()`
还是会去 `https://pygame-web.github.io/cdn/index-0.9.3-cp312.json` 取包索引。
那是 GitHub Pages，国内取不动。取不到不是"少个文件"那么客气：它抛
`Failed to fetch`，再串成 `OSError: [Errno 8] Bad file descriptor`，
整个游戏停在加载阶段，报错跟网络毫无关系。

────────────────────────────────────────────
为什么改一行就够
────────────────────────────────────────────
`pygbag/support/cross/aio/pep0723.py` 里两处都认同一个环境变量：

    if os.environ.get("PYGPI", ""):
        Config.PKG_INDEXES = [os.environ.get("PYGPI")]     # 索引地址

    if os.environ.get("PYGPI", ""):
        rewritecdn = os.environ.get("PYGPI")               # wheel 地址
    ...
    repo["-CDN-"] = rewritecdn

所以只要在 `async_repos()` 跑起来**之前**把 PYGPI 设成"自己站的 cdn/"，
索引和 wheel 会一起变成站内，不用碰 pygbag 二进制，也不用改包索引文件。

────────────────────────────────────────────
为什么要塞在文件最外层
────────────────────────────────────────────
第一版把这段塞在 `if run:` 分支里（那是交互式 REPL 的路径），普通运行根本
走不到，日志里从头到尾没有 `LOCAL-CDN`，于是照样去外站取。现在写在
`import builtins` 之后的第一层，解释器起纸张后立即执行，必定先于 async_repos。

用法：python -m tools._patch_rc
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / ".cache" / "cdn" / "0.9.3" / "cpythonrc.py"

MARK = "# ---- 自托管 CDN：包索引钉在自己的站上"

# 每行都是完整的一行，join 时补换行。不写 \n 转义 —— 经过 shell heredoc 之后
# 会变成字面量 `/n`，语法错误长得完全看不懂（踩过一次，`try:/n    import`）。
PATCH_LINES = [
    "",
    MARK + " -----------------------",
    "# pygbag 的 async_repos() 只认 os.environ['PYGPI']，且索引与 wheel",
    "# 两处都认 —— 设一处，两边都变成站内。不设就回落到 GitHub Pages，",
    "# 国内取不动，表面症状是 'Failed to fetch' -> 'Bad file descriptor'。",
    "# 必须在第一层执行：放在 if run:（交互式 REPL 分支）里，普通运行走不到。",
    "try:",
    "    import platform as _plat",
    "",
    "    _loc = _plat.window.location",
    "    os.environ['PYGPI'] = _loc.origin + _loc.pathname.rsplit('/', 1)[0] + '/cdn/'",
    "    print('LOCAL-CDN', os.environ['PYGPI'])",
    "except Exception as _e:",
    "    # 拿不到 location 就退回相对路径：索引会按页面地址解析，多半也能通。",
    "    os.environ['PYGPI'] = 'cdn/'",
    "    print('LOCAL-CDN-REL', repr(_e))",
    "",
    "# 连索引文件都不去取了：改成直接给运行时一张现成的包清单。",
    "# 为什么非做到这一步：站前 WAF 只放行 URL 上带 sharecode 的请求，",
    "# 而 Python 侧 fopen 走的 HTTP 层不带 Cookie、也不经过页面的 fetch",
    "# （抓包确认：只有 Referer，没有 Cookie），索引这个 .json 每次都 403。",
    "# 包索引的唯一用途是告诉运行时 pygame 从哪装 —— 可 pygame 我们早就",
    "# 摊进游戏包里了（make_web.bundle_pygame），这张清单完全可以自己写。",
    "try:",
    "    import aio.pep0723 as _pep",
    "",
    "    async def _local_repos():",
    "        _pep.Config.pkg_repolist[:] = [{",
    "            '-CDN-': (os.environ.get('PYGPI') or 'cdn/'),",
    "            'pygame': 'cp312/pygame_ce-2.5.7-cp312-cp312-wasm32_bi_emscripten.whl',",
    "        }]",
    "        print('LOCAL-REPOS-OK', _pep.Config.pkg_repolist[-1]['-CDN-'])",
    "",
    "    _pep.async_repos = _local_repos",
    "    print('LOCAL-REPOS-PATCHED')",
    "except Exception as _e:",
    "    print('LOCAL-REPOS-FAILED', repr(_e))",
    "",
]


def main() -> None:
    s = P.read_text(encoding="utf-8")
    # 旧版塞在函数里的补丁留着不碍事（那段永不执行），但先摘掉，免得误导。
    if MARK in s and "if run:" in s:
        i = s.index(MARK)
        head = s.rindex("\n", 0, i)
        head = s.rindex("\n", 0, head) + 1          # 连同上一行空行一起
        tail = s.index("if run:", i)
        tail = s.rindex("\n", 0, tail) + 1
        s = s[:head] + s[tail:]
        print("[补丁] 摘掉旧位置（分支里，永不执行）")

    if "os.environ['PYGPI']" in s:
        print("[补丁] 已有最外层版本，跳过注入")
    else:
        # 用**第一处** "import builtins"：那是文件头，其余几处在函数体内。
        anchor = "import builtins\n"
        i = s.index(anchor) + len(anchor)
        s = s[:i] + "\n".join(PATCH_LINES) + s[i:]

    # 立刻编译：语法错在这里炸，比在浏览器里炸便宜一百倍。
    compile(s, str(P), "exec")
    P.write_text(s, encoding="utf-8")
    print(f"[补丁] 完成，文件 {len(s)} 字符，首层 PYGPI 就位")


if __name__ == "__main__":
    main()
