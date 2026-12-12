"""
网页版打包自检。

为什么"打包"这件事也需要自检：
  桌面版跑的是源码，改错了立刻报错；网页版跑的是一个 zip 包里的一份拷贝。
  拷贝少了文件、字体漏了字、音频忘了转格式 —— 这些在电脑上一点症状都没有，
  只有别人点开链接才知道。而"别人"通常不会告诉你，他只会关掉。

所以这里全查"产物"，不查源码：
  ① zip 里该有的文件一个不少，不该有的一张不多（截图/原图/wav）
  ② 字体子集盖住了源码与剧本里出现的每一个字（漏一个字 = 网页上一块豆腐）
  ③ 页面换皮真的换上了（标题、中文提示、埋点、手机构思）
  ④ 运行时在自己站上（页面不许再去 `pygame-web.github.io` 取）
  ⑤ 体积没偷偷变胖

用法：python -m tools.check_web
"""

from __future__ import annotations

import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITES = {"电脑版": ROOT / "share-web", "手机版": ROOT / "share-phone"}

# 包的后缀是 `pak` 而不是 `tar.gz`：分享用的静态托管前面挂着腾讯云 WAF，
# `.tar.gz` / `.zip` 这类归档后缀一律 403（页面能开、标题正常、加载条一直转，
# 但包永远取不到）。内容还是 tar+gzip，只是不许叫那个名字。
# 这条写进自检，是因为"重新打包一次"就会把 pygbag 产出的 web.tar.gz 带回来，
# 而那时候的表现是链接失效，不是报错。
PAK = "sanguo.pak"

# 运行时（CPython + pygame 的 wasm）也搬到自己站上，放在站根 `cdn/` 下。
# 为什么：pygbag 默认写死去 GitHub Pages 取，国内经常取不动 —— 表现就是
# 页面能开、标题正常、提示停在"正在点兵"，而所有人（手机电脑）都一样。
# 这几个是"缺一个就启动不了"的，逐个点名，并给最小体积（下了一半的文件骗不过去）。
RUNTIME = {
    "cdn/0.9.3/pythons.js": 0.05,
    "cdn/0.9.3/cpythonrc.py": 0.03,
    "cdn/0.9.3/cpython312/main.js": 0.5,
    "cdn/0.9.3/cpython312/main.wasm": 10.0,
    "cdn/0.9.3/cpython312/main.data": 5.0,
    # 这个索引天生很小（一千多字节，就是一张包清单）。设 10 KB 会把它判成
    # "残缺"，而它其实一个字节都没少 —— 阈值按真实体量设。
    "cdn/index-0.9.3-cp312.json": 0.0005,
}

n_ok = n_bad = 0


def ok(name: str, cond: bool, detail: str = "") -> None:
    global n_ok, n_bad
    if cond:
        n_ok += 1
        print(f"  [OK]   {name}" + (f"  —— {detail}" if detail else ""))
    else:
        n_bad += 1
        print(f"  [!!]   {name}" + (f"  —— {detail}" if detail else ""))


def charset() -> set:
    """
    这个游戏会"画出来"的字。

    只收 .py 里的字符串常量（用 ast 取，注释和变量名都不算）和剧本 JSON 全文 ——
    注释里那些 ⓪ 之类永远不会出现在屏幕上，把它们算进"必须有的字"，
    只会让自检报一堆假问题，然后被当成噪音关掉。
    """
    import ast

    chars = set(chr(i) for i in range(32, 127))
    for base in ("ui", "core"):
        for p in (ROOT / base).rglob("*.py"):
            try:
                tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    chars |= set(node.value)
    for p in (ROOT / "data").rglob("*.json"):
        chars |= set(p.read_text(encoding="utf-8", errors="ignore"))
    return chars


def part_files() -> None:
    print("=== ① 包里的文件 ===")
    for label, site in SITES.items():
        tgz = site / PAK
        ok(f"{label}：有 {PAK}", tgz.exists(),
           f"{tgz.stat().st_size / 1048576:.2f} MB" if tgz.exists() else "")
        ok(f"{label}：没有叫 web.tar.gz 的包（WAF 拦归档后缀）",
           not (site / "web.tar.gz").exists())
        if not tgz.exists():
            continue
        names = set()
        with tarfile.open(tgz, "r:gz") as tar:
            names = {m.name for m in tar.getmembers() if m.isfile()}
        pre = "assets/"
        ok(f"{label}：有 main.py / core / ui", 
           {f"{pre}main.py"} <= names and any(n.startswith(f"{pre}core/") for n in names)
           and any(n.startswith(f"{pre}ui/") for n in names),
           f"{len(names)} 个文件")
        camps = {n for n in names if n.startswith(f"{pre}data/campaigns/") and n.endswith(".json")}
        ok(f"{label}：十场剧本都在", len(camps) == 11, f"{len(camps)} 个 json")
        fonts = {n for n in names if "/fonts/" in n}
        ok(f"{label}：两个字体子集都在", len(fonts) == 2, ", ".join(sorted(fonts)))
        ogg = {n for n in names if n.endswith(".ogg")}
        wav = {n for n in names if n.endswith(".wav")}
        ok(f"{label}：音频是 ogg（不是 wav）", len(ogg) == 18 and not wav, f"ogg {len(ogg)} / wav {len(wav)}")
        stamps = {n for n in names if n.endswith("_ver.txt")}
        ok(f"{label}：带音频版本戳（缺了会在网页上重合成一遍）", len(stamps) == 2, f"{len(stamps)} 个")
        junk = [n for n in names if n.endswith(".png")]
        ok(f"{label}：没有把截图打进包里", not junk, f"{len(junk)} 张")


def part_font() -> None:
    print("=== ② 字体子集够不够用 ===")
    try:
        from fontTools.ttLib import TTFont
    except Exception:
        print("  [跳过] 没有 fontTools")
        return
    need = charset()
    for name in ("zh.ttf", "zh_bold.ttf"):
        p = ROOT / "assets" / "fonts" / name
        if not p.exists():
            ok(f"{name} 存在", False)
            continue
        cmap = set()
        f = TTFont(str(p))
        for table in f["cmap"].tables:
            cmap |= set(table.cmap.keys())
        missing = {c for c in need if ord(c) not in cmap and c not in " \t\n\r"}
        ok(f"{name} 盖住全部 {len(need)} 个字符", not missing,
           "缺：" + "".join(sorted(missing))[:40] if missing else f"收录 {len(cmap)} 字")


def part_page() -> None:
    print("=== ③ 页面本身 ===")
    for label, site in SITES.items():
        p = site / "index.html"
        if not p.exists():
            ok(f"{label}：有 index.html", False)
            continue
        html = p.read_text(encoding="utf-8")
        ok(f"{label}：标题是三国", "<title>三国 · 十大战役</title>" in html)
        ok(f"{label}：没有暴露调试终端", "gui_debug : 0" in html)
        ok(f"{label}：加载提示是中文", "正在点兵" in html)
        ok(f"{label}：有访问统计", "workbuddy-analytics" in html)
        ok(f"{label}：不再带 itch 专用的 apk", not (site / "web.apk").exists())
        ok(f"{label}：页面取的是 {PAK}", f'"{PAK}"' in html and '"web.tar.gz"' not in html)
        size = (site / PAK).stat().st_size if (site / PAK).exists() else 0
        # 阈值从 4 MB 放到 6 MB：pygame 的完整 wheel 现在直接躺在包里（这换掉了
        # "运行时还得去外站装 pygame"那一环，见 make_web.bundle_pygame）。4.27 MB
        # 是正常的，真超标（比如有人不小心把 assets 整目录塞进来）会到几十 MB。
        ok(f"{label}：包体 < 6 MB", size < 6 * 1048576, f"{size / 1048576:.2f} MB")
    ph = (SITES["手机版"] / "index.html").read_text(encoding="utf-8")
    ok("手机版：禁止缩放（否则命中区全歪）", "user-scalable=no" in ph)
    ok("手机版：touch-action 关掉（否则拖动会滚页面）", "touch-action: none" in ph)
    ok("手机版：竖屏有横屏提示", "请把手机横过来" in ph)
    ok("手机版：声明了强制横屏（微信 webview 只认 meta）",
       'name="x5-orientation" content="landscape"' in ph
       and 'name="screen-orientation" content="landscape"' in ph)
    ok("手机版：横屏按钮走「全屏 + 锁方向」（两个 API 都要用户手势）",
       "横 屏 开 始" in ph and "orientation.lock" in ph and "requestFullscreen" in ph)
    ok("手机版：锁不住时留了「就在竖屏玩」的出口", "就在竖屏玩" in ph and "norot" in ph)
    ok("手机版：关掉长按选中/高亮", "-webkit-tap-highlight-color" in ph)
    pc = (SITES["电脑版"] / "index.html").read_text(encoding="utf-8")
    ok("电脑版：没有混进手机的横屏遮罩", "请把手机横过来" not in pc)


def part_cdn() -> None:
    """④ 运行时自备：站点自己带 Python，不靠境外 CDN。"""
    print("=== ④ 运行时在自己站上 ===")
    for label, site in SITES.items():
        p = site / "index.html"
        if not p.exists():
            continue
        html = p.read_text(encoding="utf-8")
        # 这一条是"正在点兵"卡死的唯一根因，钉死它。
        ok(f"{label}：页面不再提 pygame-web.github.io",
           "pygame-web.github.io" not in html)
        ok(f"{label}：引导脚本走站内 cdn/",
           'src="cdn/0.9.3/pythons.js"' in html, "")
        # pygbag 0.9.3 的模板会挂一行 `browserfs.min.js`，而 CDN 上早就没这个
        # 文件了 —— 请求回来是一张 404 的 HTML，浏览器拿 HTML 当 JS 解析。
        ok(f"{label}：没有 browserfs 的死链（CDN 上已删除）",
           "browserfs" not in html)
        # 终端（vtx/xterm）会去拼一个不存在的相对路径然后挂住，而 gui_debug
        # 已经是 0，本来也不需要它。
        ok(f"{label}：没挂虚拟终端（data-os 里没有 vtx）",
           'data-os="vtx' not in html)
        # 运行时取资源时必须带 Cookie：站前 WAF 要求如此，而 pythons.js 默认
        # 是 credentials:'omit'（那是给"资源在别人站上"的 itch 准备的）。
        # 不带 = 页面能开、wasm 能下，但 pak / 索引 / wheel 全 403。
        js = site / "cdn" / "0.9.3" / "pythons.js"
        js_txt = js.read_text(encoding="utf-8", errors="ignore") if js.exists() else ""
        ok(f"{label}：运行时 fetch 带 Cookie（否则线上 403）",
           "credentials: 'include'" in js_txt)

        # 索引不光要在，还要"能用"：能解析、且包地址不是外站。只看大小
        # 挡不住"文件在、但 -CDN- 还写着 github"这种半修好的状态。
        import json as _json
        idx_p = site / "cdn" / "index-0.9.3-cp312.json"
        try:
            idx = _json.loads(idx_p.read_text(encoding="utf-8")) if idx_p.exists() else {}
        except Exception:
            idx = {}
        ok(f"{label}：包索引能解析、且不指向外站",
           bool(idx) and "github" not in str(idx.get("-CDN-", "")), str(idx.get("-CDN-", "缺")))

        miss = [k for k, mb in RUNTIME.items()
                if not (site / k).exists() or (site / k).stat().st_size < mb * 1048576]
        ok(f"{label}：运行时 {len(RUNTIME)} 个关键文件齐全且体量对得上", not miss,
           "缺/残缺：" + ", ".join(miss) if miss else "wasm+data 共约 20 MB")
        # wheel 会被放两份（两种相对路径解析都兜一遍），所以按包名去重再数。
        wheels = {q.name.split("-")[0] for q in (site / "cdn").rglob("*.whl")
                  if q.stat().st_size > 1048576}
        ok(f"{label}：pygame_ce 的 wheel 在", "pygame_ce" in wheels,
           ", ".join(sorted(wheels)) or "一个都没有")
        # numpy 是 12.4 MB，只给"合成音效"用，而网页版的 ogg 是打包时转好的。
        # 带上它只会让人多等几分钟。
        ok(f"{label}：没搬 numpy 的 wheel（12 MB，网页版走不到）",
           "numpy" not in wheels)


if __name__ == "__main__":
    part_files()
    part_font()
    part_page()
    part_cdn()
    print()
    print(f"共 {n_ok + n_bad} 项：通过 {n_ok}，不通过 {n_bad}")
    sys.exit(1 if n_bad else 0)
