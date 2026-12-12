"""
网页版打包 —— 把游戏做成一个链接。

────────────────────────────────────────────
为什么要单独一个"打包"脚本，而不是让 pygbag 直接打包整个仓库
────────────────────────────────────────────
仓库里躺着 130 多个 ui_*.png（自检产物）、tools/ 下的二十几个检查脚本、
PROGRESS.md。它们跟"打一局官渡"一点关系都没有，却会一分不少地
变成玩家在浏览器里等的那些字节。所以这里用**白名单**复制：
只挑网页版真用得到的 python、剧本、音频、字体，装进 web/ 再编译。

────────────────────────────────────────────
为什么每打包一次都要重裁字体（这一步最容易漏）
────────────────────────────────────────────
浏览器里没有"系统字体"这回事，中文会整片变成方块，而且**不报错**。
所以 assets/fonts 下那两个子集是必需的：从微软雅黑裁出项目里
出现过的每一个字（含注释里的，宁可多留），theme.font 在 emscripten 下优先用它。
裁一次很快，但**必须跟着源码重裁** —— 改了台词不加字，
新加的那个字在网页上就是一块豆腐，而桌面版一切正常，最难查。
机器上没装微软雅黑时跳过，沿用上一次裁好的那份。

────────────────────────────────────────────
跑法
────────────────────────────────────────────
    python -m tools.make_web           # 只出站
    python -m tools.make_web --serve   # 出站后本地起 8000 端口
产物：web/build/web/index.html（纯静态，整个文件夹丢给任何静态托管都能跑）
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGE = ROOT / "web"
OUT = STAGE / "build" / "web"

# 网页版要带上的东西。写死成白名单是有意的：
# 漏一个文件，报错会直接指出哪个 import 找不到；多带十个截图，没人会发现，
# 只是每个玩家都多等几秒。宁可漏了报错，也不要静悄悄地变胖。
COPY_FILES = ("main.py",)
COPY_DIRS = ("core", "ui")
DATA_FILES = ("index.json", "chibi.json", "guandu.json", "hanzhong.json",
              "hefei.json", "jieting.json", "mieshu.json", "tongguan.json",
              "wuzhangyuan.json", "xiangfan.json", "yiling.json")

# 字体：项目里出现过的字符集合，外加 ASCII 与中文标点。
EXTRA_CHARS = "".join(chr(i) for i in range(32, 127)) + \
    "·—…“”‘’《》〈〉「」『』【】〔〕％＋－×÷＝　、。，；：？！（）～"


def _charset() -> str:
    """扫源码与剧本，收集"这个游戏会显示出来的字"。"""
    chars = set(EXTRA_CHARS)
    for pat in ("*.py", "*.json"):
        for p in list((ROOT / "ui").rglob(pat)) + list((ROOT / "core").rglob(pat)) \
                + list((ROOT / "data").rglob(pat)):
            chars |= set(p.read_text(encoding="utf-8", errors="ignore"))
    return "".join(sorted(chars))


def subset_fonts() -> None:
    """
    裁字体。找不到源字体就跳过 —— 上一次裁好的那份继续用。

    裁的是"字符 → 字形"的映射：2294 个字 1.5 MB，整个字符平面是 10 MB。
    用的是 fontTools，跟 pygbag 一样是纯 python 工具，不碰机器上的编译环境。
    """
    try:
        from fontTools import subset
    except Exception:
        print("[字体] 没有 fontTools，沿用现有子集")
        return

    src_dir = Path("C:/Windows/Fonts")
    pairs = (("msyh.ttc", "zh.ttf"), ("msyhbd.ttc", "zh_bold.ttf"))
    text = _charset()
    dst_dir = ROOT / "assets" / "fonts"
    dst_dir.mkdir(parents=True, exist_ok=True)
    for src, dst in pairs:
        src_p = src_dir / src
        dst_p = dst_dir / dst
        if not src_p.exists():
            print(f"[字体] 没有 {src}，沿用 {dst_p.name}")
            continue
        opts = subset.Options()
        opts.font_number = 0
        opts.desubroutinize = True
        opts.drop_tables += ["DSIG"]
        font = subset.load_font(str(src_p), opts)
        sub = subset.Subsetter(options=opts)
        sub.populate(text=text)
        sub.subset(font)
        subset.save_font(font, str(dst_p), opts)
        print(f"[字体] {dst}  {dst_p.stat().st_size / 1048576:.2f} MB / {len(text)} 字")


def _to_ogg(src: Path, dst: Path) -> None:
    """
    一段 wav 转 ogg。**必须按小块流式写**。

    踩过的坑：一开始用 sf.write(整段) 一次性写，短音效（2 秒）没问题，
    配乐（23 秒、100 万帧）直接把进程写死 —— 没有异常、没有 traceback、
    退出码 127，像是被外面砍了一刀。libsndfile 的 vorbis 编码器在这个版本上
    吃不下那么大的单次缓冲。改成每 2 秒写一块就正常了：
    4.1 MB 的 wav → 158 KB，0.2 秒转完，读回来帧数一个不差。
    """
    import soundfile as sf

    with sf.SoundFile(str(src)) as fi:
        sr, ch = fi.samplerate, fi.channels
        with sf.SoundFile(str(dst), "w", samplerate=sr, channels=ch,
                          format="OGG", subtype="VORBIS") as fo:
            step = 2 * sr
            while True:
                block = fi.read(step, dtype="float32")
                if len(block) == 0:
                    break
                fo.write(block)


def transcode() -> None:
    """
    音频转 ogg 再进包。

    为什么不直接把 .wav 打进去：
      · 体积：11.2 MB 的 wav 换成 ogg 之后不到 1.5 MB —— 对一个"发个链接就能玩"
        的东西来说，这是玩家实际要等的秒数，不是理论值；
      · pygbag 自己也拦：它认为 wav 在浏览器里"格式太普通、兼容性存疑"，
        干脆直接报错拒绝打包。
    合成逻辑一行不动，转码只发生在打包这一步 —— 桌面版听到的还是原始 wav。
    """
    try:
        import soundfile as sf
    except Exception:
        print("[音频] 没有 soundfile，直接带上 wav（包会大 10 MB）")
        for sub in ("sfx", "bgm"):
            for p in (ROOT / "assets" / sub).glob("*.wav"):
                shutil.copy2(p, STAGE / "assets" / sub / p.name)
        return

    total_in = total_out = 0
    for sub in ("sfx", "bgm"):
        src = ROOT / "assets" / sub
        for p in sorted(src.glob("*.wav")):
            dst = STAGE / "assets" / sub / f"{p.stem}.ogg"
            _to_ogg(p, dst)
            total_in += p.stat().st_size
            total_out += dst.stat().st_size
        # 版本戳要跟着走：缺了它，audio.build() 会以为"一个音都没有"，
        # 打开页面先把 16 个音效重合成一遍 —— 白等几秒，还写不进只读目录。
        stamp = src / "_ver.txt"
        if stamp.exists():
            shutil.copy2(stamp, STAGE / "assets" / sub / "_ver.txt")
    print(f"[音频] wav {total_in / 1048576:.1f} MB -> ogg {total_out / 1048576:.1f} MB")


def stage() -> None:
    """把白名单文件铺进 web/。每次重建，不增量 —— 半新半旧的包最难查。"""
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)

    for name in COPY_FILES:
        shutil.copy2(ROOT / name, STAGE / name)
    for name in COPY_DIRS:
        shutil.copytree(ROOT / name, STAGE / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (STAGE / "data" / "campaigns").mkdir(parents=True)
    for name in DATA_FILES:
        shutil.copy2(ROOT / "data" / "campaigns" / name, STAGE / "data" / "campaigns" / name)
    (STAGE / "assets" / "sfx").mkdir(parents=True)
    (STAGE / "assets" / "bgm").mkdir(parents=True)
    (STAGE / "assets" / "fonts").mkdir(parents=True)
    transcode()
    for p in (ROOT / "assets" / "fonts").glob("*.ttf"):
        shutil.copy2(p, STAGE / "assets" / "fonts" / p.name)

    # 网页版不需要存档目录：第一次打开就是干净的一局。
    # 空目录 pygbag 也不会打进去，所以这里只是别让它继承桌面版的旧档。
    bundle_pygame()
    print(f"[铺文件] {sum(1 for _ in STAGE.rglob('*') if _.is_file())} 个文件")


# pygame 的 wasm wheel：`base.so` 这类二进制是 emscripten 的 side module，
# 只能是这个 ABI/API 组合，换一个都对不上。
PYGAME_WHEEL = "cp312/pygame_ce-2.5.7-cp312-cp312-wasm32_bi_emscripten.whl"


def bundle_pygame() -> None:
    """
    把 pygame 的 wheel 直接铺进游戏包，不走运行时的 pip 安装。

    为什么非这样不可（这一条最难查）：
      pygbag 的 site-packages 里自带一个 `pygame` 骨架（给 display/pad 用），
      于是 PEP 723 的依赖检查会打印 `found in path : pygame` 并**跳过安装**。
      跳过的结果是 `pygame.Rect` 根本不存在 —— 游戏在浏览器里跑三行就炸，
      报 `module 'pygame' has no attribute 'Rect'`，而这句话跟"没装包"毫无关系。
      把 wheel 直接摊到 assets 根上（sys.path[0]），真 pygame 就优先于那个骨架。
    """
    whl = ROOT / ".cache" / "cdn" / PYGAME_WHEEL
    if not whl.exists():
        raise SystemExit(f"缺 {whl}，先跑 python -m tools.mirror_runtime")
    with zipfile.ZipFile(whl) as z:
        z.extractall(STAGE)
    n = sum(1 for _ in (STAGE / "pygame").rglob("*") if _.is_file())
    print(f"[pygame] 解开 wheel：{n} 个文件（含 base.so），直接进包")


def build() -> None:
    """
    交给 pygbag。它做三件事：把 .py 编成字节码、下载/复用 CPython 的 wasm 运行时、
    把整个目录打成一个 .apk（其实是个 zip，浏览器里解到内存盘）。
    """
    cmd = [sys.executable, "-m", "pygbag", "--build",
           "--width", "1280", "--height", "800",
           "--app_name", "sanguo", str(STAGE)]
    print("[pygbag]", " ".join(cmd))
    r = subprocess.run(cmd, cwd=str(ROOT))
    if r.returncode != 0:
        raise SystemExit(f"pygbag 失败，返回码 {r.returncode}")
    index = OUT / "index.html"
    if not index.exists():
        raise SystemExit(f"没找到产物 {index}")
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"[产物] {index}  共 {size / 1048576:.1f} MB")

    # pygbag 同时产出 web.apk（itch.io 用）和 web.tar.gz（普通网站用），
    # 页面只有在 itch.zone 域名下才读 apk。两个都留着等于让每个玩家多下一份 2.9 MB。
    apk = OUT / "web.apk"
    if apk.exists():
        apk.unlink()
        print("[产物] 去掉 itch 专用的 web.apk")


ANALYTICS = ('<script async src="https://cdn.jsdelivr.net/npm/'
             '@tencent-ai/workbuddy-analytics@latest/lib/analytics.global.js"></script>')


def ensure_analytics(index: Path) -> None:
    """
    埋一行访问统计。放在 <title> 之前 —— 那一段是真正的 <head>，
    别塞到 pygbag 那个 `<!-- ... -->` 注释块里，塞进去等于没写。
    重复调用不会插第二次。
    """
    html = index.read_text(encoding="utf-8")
    if "workbuddy-analytics" in html:
        return
    anchor = "    <title>"
    if anchor not in html:
        raise SystemExit("index.html 里找不到 <title>，埋点插不进去")
    html = html.replace(anchor, f"    {ANALYTICS}\n{anchor}", 1)
    index.write_text(html, encoding="utf-8")


def rename_archive(out_dir: Path) -> None:
    """
    把 web.tar.gz 改名成 sanguo.pak，并同步改掉页面里的引用。

    **为什么非改不可**：分享用的静态托管前面挂着腾讯云 WAF，
    它对 `.tar.gz` 这类归档后缀一律拦 —— 返回一个 403 的"您的请求已中断"页面，
    而不是 404。表现就是：链接能打开、标题正常、加载条一直转，
    但游戏包永远取不到。同目录的 favicon.png 是 200，说明不是权限、不是路径，
    就是后缀被拦。

    内容和打包方式一个字节都没变（还是 tar+gzip），只是名字不再是归档后缀。
    """
    src = out_dir / "web.tar.gz"
    dst = out_dir / "sanguo.pak"
    index = out_dir / "index.html"
    html = index.read_text(encoding="utf-8")
    if src.exists():
        if dst.exists():
            dst.unlink()
        src.rename(dst)
    if dst.exists() and '"web.tar.gz"' in html:
        html = html.replace('"web.tar.gz"', '"sanguo.pak"', 1)
        index.write_text(html, encoding="utf-8")
        print(f"[改名] web.tar.gz -> {dst.name}（WAF 拦归档后缀）")


# 站前的 WAF 只认"URL 上带 sharecode"这一种放行方式（实测：同一个文件，
# 不带 = 403、带上 = 200），而 Cookie 那条路走不通 —— Emscripten 的 XHR
# 默认 `withCredentials=false`，Python 侧 fopen 取 pak / 索引 / wheel 时
# **一个 Cookie 都不带**（抓包确认：只有 Referer，没有 Cookie）。
# 所以：在页面最前面装一个垫片，给同源请求统一补上 sharecode。
# 位置很关键 —— 必须在 pythons.js 之前执行，它是 async 的，解析到就会去跑。
SHIM = """<script>
// 同源请求统一补 sharecode：站前 WAF 只认这个，而 wasm 里的 XHR 不带 Cookie。
(function () {
  var sc = null;
  try { sc = new URLSearchParams(location.search).get("sharecode"); } catch (e) {}
  if (!sc) {
    // 在 iframe 里跑的时候（pygbag 把解释器放进了 iframe），search 是空的，
    // 口令在父窗口的地址栏上 —— 同源，读得到。
    try { sc = new URLSearchParams(window.top.location.search).get("sharecode"); } catch (e) {}
  }
  if (!sc) return;
  var origin = location.origin;
  function add(u) {
    // Request 对象也要处理：运行时有些取文件的调用传的是 Request 而不是字符串，
    // 只判断字符串的话这些请求会原样发出去（就是它一直 403 的原因）。
    if (typeof Request !== "undefined" && u instanceof Request) {
      return u.url.indexOf("sharecode=") >= 0 ? u : new Request(add(u.url), u);
    }
    if (typeof u !== "string") return u;
    if (u.indexOf("sharecode=") >= 0) return u;
    var abs = u.indexOf("http") === 0;
    if (abs && u.indexOf(origin) !== 0) return u;   // 外站（统计脚本）不动
    return u + (u.indexOf("?") >= 0 ? "&" : "?") + "sharecode=" + sc;
  }
  var open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (m, u) {
    arguments[1] = add(u);
    return open.apply(this, arguments);
  };
  if (window.fetch) {
    var f = window.fetch;
    window.fetch = function (u, o) { return f.call(this, add(u), o); };
  }
})();
</script>"""


def patch_sharecode() -> None:
    """把垫片塞进 index.html 最前面（幂等：已塞过就不再动）。"""
    p = OUT / "index.html"
    html = p.read_text(encoding="utf-8")
    if "补 sharecode" in html:
        print("[口令] 垫片已在，跳过")
        return
    anchor = '<html lang="en-us">'
    if anchor not in html:
        raise SystemExit("[口令] 找不到 <html> 开头，模板变了")
    p.write_text(html.replace(anchor, anchor + SHIM, 1), encoding="utf-8")
    print("[口令] 已给同源请求补 sharecode")


def polish() -> None:
    """
    给 pygbag 生成的 index.html 换一层"皮"。

    为什么要动这一步：这个页面是要发给别人点开的，而 pygbag 的模板是
    开发工具用的 —— 标题写着 "web"、加载提示是英文的 "Loading, please wait"、
    背景是粉蓝色、默认还挂着一个 Python 调试终端。别人点开第一眼看到的是
    "一堆看不懂的绿框"，不是"三国"。

    每条替换都断言命中了：模板换了版本、这些字符串不再存在时要立刻报错，
    而不是静悄悄地把一个粉蓝色的英文页面发出去。
    """
    p = OUT / "index.html"
    html = p.read_text(encoding="utf-8")
    swaps = (
        ("<title>web</title>", "<title>三国 · 十大战役</title>"),
        ('<div id="infobox">Loading, please wait ...</div>',
         '<div id="infobox">正在点兵，请稍候…</div>'),
        ('msg  = "Ready to start ! Please click/touch page"',
         'msg  = "点击画面，击鼓进兵"'),
        ("platform.document.body.style.background = \"#7f7f7f\"",
         "platform.document.body.style.background = \"#121418\""),
        ("background-color:powderblue;", "background-color:#121418;"),
        # 调试终端默认是露出来的（gui_debug 2），分享出去的页面不该有它。
        ("gui_debug : 2", "gui_debug : 0"),
        # 连终端的壳一起摘掉。`data-os` 里有 `vtx` 就会去拉 vtx.js + xterm，
        # 而它拼的路径是 `cdn/0.9.3/../vt/` —— 这个前缀又被当成相对 iframe
        # 的路径拼一次，最后落到一个不存在的地方，import 挂在那儿不动：
        # 表现就是"永远停在正在点兵"。gui_debug 已经 0，本来也不需要终端。
        ('data-os="vtx,snd,gui"', 'data-os="snd,gui"'),
        ('xtermjs : "1"', 'xtermjs : "0"'),
        (
            "        #infobox {\n            position: fixed; /* center relative to viewport */\n            background: green;\n            color: blue;",
            "        #infobox {\n            position: fixed; /* center relative to viewport */\n            background: #1c1f26;\n            color: #e8e2d6;\n            border: 1px solid #c8a860;\n            border-radius: 6px;\n            font-family: system-ui, sans-serif;",
        ),
    )
    for old, new in swaps:
        if old not in html:
            raise SystemExit(f"index.html 里找不到要替换的片段：{old[:40]!r}")
        html = html.replace(old, new, 1)

    # pygbag 0.9.3 的模板还挂着一行 `.../cdn/0.9.3//browserfs.min.js`，可 CDN 上
    # 这个文件早就没了（pythons.js 里明写着 "browserfs removed"）。请求回来
    # 是一张 404 的 HTML，浏览器拿 HTML 当 JS 解析 → SyntaxError。
    # 按"整行过滤"而不是按精确字符串删：模板里写的还是外站地址，
    # 而 CDN 本地化是在这一步之后才做的，精确匹配会漏。
    html = "\n".join(l for l in html.splitlines()
                     if "browserfs.min.js" not in l)

    p.write_text(html, encoding="utf-8")
    ensure_analytics(p)
    print("[页面] 标题 / 中文提示 / 深色底 / 关调试终端 / 埋点")


PHONE_HEAD = """
    <meta name="viewport" content="width=device-width, initial-scale=1.0,
          maximum-scale=1.0, minimum-scale=1.0, user-scalable=no, viewport-fit=cover">
    <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
    <!-- 强制横屏。这四行是给微信/QQ 里的 X5 内核看的：
         微信打开链接是它自己的 webview，**手机转过来它也不转** ——
         只有页面声明了要横屏，它才把 webview 掰过来。
         `screen-orientation` 是老 UC/QQ 的写法，`x5-orientation` 是微信的；
         两个都写上，谁能认出来谁生效。full-screen 顺手把地址栏收掉。 -->
    <meta name="screen-orientation" content="landscape">
    <meta name="x5-orientation" content="landscape">
    <meta name="full-screen" content="yes">
    <meta name="x5-fullscreen" content="true">
    <meta name="browsermode" content="application">
    <style>
        /* 手机版只做三件事，其余跟电脑版一模一样：
           ① 锁死缩放 —— 双指一捏，1280x800 的画布就歪了，而命中区是
              按画布坐标算的，歪了之后"点哪都不对"，玩家只会觉得游戏坏了；
           ② 关掉长按选中/高亮 —— 长按 800 毫秒弹出一个复制菜单，最毁手感；
           ③ 竖屏时盖一张"请横屏"，因为这张图是横的，竖着看等于看一条缝。 */
        html, body {
            margin: 0; padding: 0; overflow: hidden;
            background: #121418;
            touch-action: none;
            -webkit-user-select: none; user-select: none;
            -webkit-tap-highlight-color: transparent;
            overscroll-behavior: none;
        }
        #rotate {
            position: fixed; inset: 0; z-index: 9999999;
            display: none; align-items: center; justify-content: center;
            flex-direction: column; gap: 16px;
            background: #121418; color: #e8e2d6;
            font-family: system-ui, -apple-system, "PingFang SC", sans-serif;
        }
        #rotate b { font-size: 22px; letter-spacing: 2px; color: #c8a860; }
        #rotate span { font-size: 14px; color: #8a867d; text-align: center; line-height: 1.7; }
        #rotate .ico {
            width: 54px; height: 88px; border: 3px solid #c8a860; border-radius: 10px;
            animation: turn 1.8s ease-in-out infinite;
        }
        #rotate button {
            margin-top: 6px; padding: 12px 30px; font-size: 17px; letter-spacing: 3px;
            color: #121418; background: #c8a860; border: 0; border-radius: 6px;
            font-family: inherit;
        }
        #rotate a {
            color: #6f6a62; font-size: 13px; text-decoration: underline;
            padding: 10px;   /* 手指比鼠标粗，点击区要够大 */
        }
        @keyframes turn {
            0%, 40% { transform: rotate(0deg); }
            60%, 100% { transform: rotate(-90deg); }
        }
        @media (orientation: portrait) {
            /* body.norot：玩家选了"就在竖屏玩"，之后转来转去都别再挡住他 */
            body:not(.norot) #rotate { display: flex; }
        }
    </style>
"""

PHONE_BODY = """
<div id="rotate">
    <div class="ico"></div>
    <b>请把手机横过来</b>
    <span>这一仗的形势图是横的，竖着看只剩一条缝<br>转不动的话，点下面的按钮</span>
    <button id="goLand">横 屏 开 始</button>
    <a id="skipRot">就在竖屏玩</a>
</div>
<script>
/* 为什么不能只靠"把手机转过来"：
   微信 / QQ 打开链接用的是各自的 webview，系统转了它不转 —— 页面上
   连 media query 都还是 portrait，玩家就会觉得"这游戏卡在竖屏了"。
   能做的事有两件，这里两件都做：
     ① <head> 里那几个 x5-orientation 之类的 meta（X5 内核认）；
     ② 一个按钮：全屏 + Screen Orientation API 锁横屏。
        这两个 API 都要求"用户手势"触发，所以必须玩家点一下，
        不能在页面加载时偷偷调用 —— 偷偷调用会被浏览器直接拒掉。
   两件都失败（老安卓、或者系统开了竖屏锁定）时，还剩"就在竖屏玩"：
   至少让人进得去，而不是撞在一张没有出口的提示墙上。 */
(function () {
    var box = document.getElementById('rotate');
    var doc = document.documentElement;

    function goLandscape() {
        var req = doc.requestFullscreen || doc.webkitRequestFullscreen
            || doc.mozRequestFullScreen || doc.msRequestFullscreen;
        try { if (req) req.call(doc); } catch (e) {}
        try {
            if (screen.orientation && screen.orientation.lock) {
                screen.orientation.lock('landscape').catch(function () {});
            } else if (screen.lockOrientation) {
                screen.lockOrientation('landscape');
            } else if (screen.mozLockOrientation) {
                screen.mozLockOrientation('landscape');
            }
        } catch (e) {}
        /* 锁失败时多半是"系统还锁着竖屏"，给一句人话，别让人干等 */
        setTimeout(function () {
            if (window.innerHeight > window.innerWidth) {
                var tip = box.querySelector('span');
                if (tip && tip.dataset.done !== '1') {
                    tip.dataset.done = '1';
                    tip.innerHTML = '这台手机没让我们自动横屏<br>请关掉系统的「竖屏锁定」再转一下';
                }
            }
        }, 900);
    }

    document.getElementById('goLand').addEventListener('click', goLandscape);
    document.getElementById('skipRot').addEventListener('click', function () {
        document.body.classList.add('norot');
    });
})();
</script>
"""


def phone_shell() -> None:
    """
    出一个手机版外壳：同一份游戏，只改"页面怎么摆"。

    为什么不另编一份 wasm：游戏逻辑一个字节都没变，变的是
    视口、缩放、横屏提示这类浏览器层的东西。复制一份 index.html 就够了，
    两份产物各占 5.7 MB，但它们指的是同一套玩法 —— 改一处不会两边不一致。
    """
    dst = OUT.parent / "phone"
    if dst.exists():
        shutil.rmtree(dst)
    # cdn/ 是 34 MB 的运行时。真复制一份，两个产物就变 68 MB，上传时间翻倍；
    # 所以这里先跳过它，建完目录再用**硬链接**补进去 ——
    # 同一块磁盘字节，两个目录都当普通文件读得到，上传工具也照常工作。
    shutil.copytree(OUT, dst, ignore=shutil.ignore_patterns("cdn"))
    src_cdn = OUT / "cdn"
    if src_cdn.exists():
        for f in src_cdn.rglob("*"):
            if not f.is_file():
                continue
            tgt = dst / "cdn" / f.relative_to(src_cdn)
            tgt.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(f, tgt)
            except OSError:            # 跨盘/文件系统不支持硬链接时退回真拷贝
                shutil.copy2(f, tgt)

    p = dst / "index.html"
    html = p.read_text(encoding="utf-8")
    old_vp = ('    <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
              '    <meta name="viewport" content="height=device-height, initial-scale=1.0">')
    if old_vp not in html:
        raise SystemExit("找不到 viewport 那两行，模板可能变了")
    html = html.replace(old_vp, PHONE_HEAD.strip(), 1)
    html = html.replace("<body>", "<body>" + PHONE_BODY, 1)
    p.write_text(html, encoding="utf-8")
    print(f"[手机] {dst}")


def serve(port: int = 8000) -> None:
    """
    本地起个静态服务看效果。

    必须用 http 起，不能双击 index.html（file:// 下浏览器不让取 .wasm）。
    """
    import functools
    import http.server
    import socketserver
    import threading
    import webbrowser

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
    with socketserver.TCPServer(("127.0.0.1", port), handler) as httpd:
        print(f"[服务] http://127.0.0.1:{port}/   （Ctrl+C 结束）")
        try:
            webbrowser.open(f"http://127.0.0.1:{port}/")
        except Exception:
            pass
        httpd.serve_forever()


if __name__ == "__main__":
    subset_fonts()
    stage()
    build()
    polish()
    rename_archive(OUT)
    phone_shell()
    # 把运行时（CPython 的 wasm）同步进产物，并把页面里的 CDN 指到站内。
    # 少了这一步，页面还是去 `pygame-web.github.io` 取 Python —— 国内取不动，
    # 表现就是所有人（不分手机电脑）一起卡在"正在点兵"。运行时本身从
    # `.cache/cdn` 来，不联网也能重建（见 tools/mirror_runtime.py）。
    from tools import mirror_runtime

    mirror_runtime.sync()
    mirror_runtime.localize_page()
    if "--serve" in sys.argv:
        serve()
