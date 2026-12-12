"""
把 pygbag 的运行时（CPython wasm + pygame + numpy 的 wheel）搬到自己的站上。

────────────────────────────────────────────
为什么必须自己托管
────────────────────────────────────────────
pygbag 生成的页面把"在哪取 Python"写死在 CDN 上（`pygame-web.github.io`，
也就是 GitHub Pages）。在国内这个域名**经常取不动**：页面能打开、标题正常、
加载提示停在"正在点兵"—— 因为它在等一个永远下不完的 wasm。
这不是代码问题，是"链接指向了别人家一台连不上的机器"。

搬过来之后，第一名要下的字节全在自己站上，而且和游戏包同源，少一次跨域。

────────────────────────────────────────────
缓存在哪（这条踩过）
────────────────────────────────────────────
运行时先落在 `<项目>/.cache/cdn/`，再同步进产物 `web/build/web/cdn/`。
**不能直接下到产物里**：`tools/make_web.py` 的 `stage()` 会 `rmtree(web/)`，
一重建就全没了 —— 而重下要八分钟。放 `.cache` 下，重建多少次都还在。

搬哪些：
  · pythons.js / empty.html / empty.ogg / cpythonrc.py —— 引导
  · cpython312/main.{js,wasm,data} —— CPython 本体
  · vtx.js + vt/xterm*.js|css —— 虚拟终端（页面已关掉，但留着不占多少）
  · index-0.9.3-cp312.json + pygame_ce / numpy 两个 wheel
其余（pillow、panda3d、lvgl……）一个字节不搬：`index json` 里留着条目，
但运行时只会去取"真 import 到的"模块。

用法：
    python -m tools.mirror_runtime            # 只补缺的
    python -m tools.mirror_runtime --force    # 全部重下
"""

from __future__ import annotations

import json
import shutil
import sys
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "build" / "web"
CACHE = ROOT / ".cache" / "cdn"
SRC = "https://pygame-web.github.io/cdn/"

# 路径就是站上的相对路径，一个不改 —— 运行时是**按自己的 url 相对推算**
# 别的东西在哪的（`../vt/`、`../index-*.json`），换层级要改一堆字符串。
FILES = (
    "0.9.3/pythons.js",
    "0.9.3/empty.html",
    "0.9.3/empty.ogg",
    "0.9.3/cpythonrc.py",
    "0.9.3/cpython312/main.js",
    "0.9.3/cpython312/main.wasm",
    "0.9.3/cpython312/main.data",
    "vtx.js",
    "vt/xterm.css",
    "vt/xterm.js",
    "vt/xterm-addon-image.js",
    "index-0.9.3-cp312.json",
)

WHEELS = (
    "cp312/pygame_ce-2.5.7-cp312-cp312-wasm32_bi_emscripten.whl",
)

# 不带 numpy 的 wheel：12.4 MB，而游戏只在「合成音效/配乐」时用它，
# 网页版的 ogg 是打包时转好的，`audio.build()` 一看文件齐了就直接返回 ——
# 那条路一次都走不到。为了不让它被"顺手"加载，index 里的 numpy 条目也删掉：
# 真有人再 import numpy，会得到 "does not provide numpy" 这种一眼能看懂的错，
# 而不是一个悄悄去境外 CDN 取 12 MB 的等待。
DROP_PKGS = ("numpy",)

# 每个文件的已知大小（字节）。下载完拿它对一遍 —— 中途断流在 HTTP 上
# 是"正常结束"，不看长度就会拿到一个半截 wasm，然后在浏览器里报一个
# 跟大小完全无关的错误。
EXPECT = {
    "0.9.3/cpython312/main.js": 849985,
    "0.9.3/cpython312/main.wasm": 13447111,
    "0.9.3/cpython312/main.data": 6668609,
    "vt/xterm.js": 283404,
    "vt/xterm.css": 5383,
    "vt/xterm-addon-image.js": 54544,
    "index-0.9.3-cp312.json": 1451,
    "cp312/pygame_ce-2.5.7-cp312-cp312-wasm32_bi_emscripten.whl": 1527290,
    "cp312/numpy-2.0.2-cp312-cp312-pyodide_2024_0_wasm32.whl": 12461368,
}

_lock = threading.Lock()


def _good(rel: str) -> bool:
    p = CACHE / rel
    if not p.exists() or p.stat().st_size == 0:
        return False
    want = EXPECT.get(rel)
    return want is None or p.stat().st_size == want


def fetch(rel: str, force: bool = False) -> int:
    if not force and _good(rel):
        return (CACHE / rel).stat().st_size
    dst = CACHE / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    for u in (SRC + rel, SRC + "0.9.3/" + rel):
        try:
            with urllib.request.urlopen(u, timeout=60) as r:
                buf = bytearray()
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    buf += chunk
            if not buf:
                continue
            dst.write_bytes(bytes(buf))
            want = EXPECT.get(rel)
            bad = want is not None and len(buf) != want
            with _lock:
                print(f"  {rel}  {len(buf) / 1048576:.2f} MB"
                      f"{'  [!!] 大小对不上，期望 %d' % want if bad else ''}", flush=True)
            return len(buf)
        except Exception as e:            # noqa: BLE001 - 网络错都归这一类
            last = e
    with _lock:
        print(f"  [!!] {rel} 失败：{last}", flush=True)
    return 0


def rewrite_index() -> None:
    """
    把包索引里的 `-CDN-` 改成"从我这儿取"。

    运行时用 `-CDN-` + 条目路径 拼 wheel 地址。设成 `../`，从
    `cdn/0.9.3/empty.html` 那一层算正好落回 `cdn/`，也就是 wheel 在
    `cdn/cp312/xxx.whl`。
    """
    p = CACHE / "index-0.9.3-cp312.json"
    if not p.exists():
        print("[索引] 没有索引文件，跳过")
        return
    data = json.loads(p.read_text(encoding="utf-8"))
    data["-CDN-"] = "../"
    for pkg in DROP_PKGS:
        data.pop(pkg, None)
    p.write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(f"[索引] -CDN- -> ../（wheel 从本站取），去掉 {'/'.join(DROP_PKGS)}")
    for rel in WHEELS:
        if not (CACHE / rel).exists():
            print(f"[索引] 缺 {rel}（运行时 import 到会 404）")


def sync() -> None:
    """缓存 -> 产物。重建打包后调一次就够，不用碰网络。"""
    if not CACHE.exists():
        print("[同步] 还没有缓存，先跑一次 python -m tools.mirror_runtime")
        return
    dst = OUT / "cdn"
    # 上一版会在产物里留下 numpy 的 wheel，这里顺手清掉（缓存里留着，不搬）。
    for old in dst.rglob("numpy-*.whl") if dst.exists() else []:
        old.unlink()
    shutil.copytree(CACHE, dst, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("numpy-*.whl"))
    size = sum(p.stat().st_size for p in dst.rglob("*") if p.is_file())
    print(f"[同步] {dst}  {size / 1048576:.1f} MB")


def localize_page() -> None:
    """
    把页面里的 CDN 地址换成站内相对路径。

    要换三处，少一处就还是去 GitHub 取：`pythons.js` 的 script src、
    iframe 的 src（`empty.html`）、页面里那份 config 的 `cdn:` 字段。
    """
    p = OUT / "index.html"
    if not p.exists():
        print("[页面] 没有 index.html，跳过")
        return
    html = p.read_text(encoding="utf-8")
    n = html.count("https://pygame-web.github.io/cdn/")
    html = html.replace("https://pygame-web.github.io/cdn/0.9.3/", "cdn/0.9.3/")
    html = html.replace("https://pygame-web.github.io/cdn/", "cdn/")
    # 指向一个已经不存在的 browserfs.min.js，取回来是 HTML，当 JS 解析会报
    # SyntaxError。真凶不致命，但会把排查方向全带偏。
    html = "\n".join(l for l in html.splitlines() if "browserfs.min.js" not in l)
    p.write_text(html, encoding="utf-8")
    print(f"[页面] 换掉 {n} 处 CDN 地址 -> 站内 cdn/")


def patch_credentials() -> None:
    """
    让运行时的 fetch 带上 Cookie。

    为什么非改不可（这一条只有部署到真站上才会暴露）：
      pythons.js 里 `FETCH_FLAGS` 写着 `credentials: 'omit'` ——
      这是给 itch.io / GitHub Pages 那种"资源在别人站上"的场景准备的：
      不带凭据，免得触发 CORS。可我们的资源在**自己站上**，而站前的 WAF
      要求"先带 sharecode 换会话 Cookie，之后所有请求都要带 Cookie"。
      于是页面本体、wasm 都 200（那是浏览器自己发的，带了 Cookie），
      而 Python 侧 fopen 取 pak / 索引 / wheel 全是 403 —— 表面症状是
      "加载到一半停住"，报的是 `Failed to fetch`，跟 Cookie 毫无关系。

    改 `omit` → `include`：同源请求，带 Cookie 没有安全副作用。
    """
    p = OUT / "cdn" / "0.9.3" / "pythons.js"
    if not p.exists():
        print("[凭据] 没有 pythons.js，跳过")
        return
    s = p.read_text(encoding="utf-8", errors="ignore")
    if "credentials: 'include'" in s:
        print("[凭据] 已经带上了，跳过")
        return
    n = s.count("credentials: 'omit'")
    if not n:
        print("[凭据] 没找到 credentials: 'omit'，模板可能变了")
        return
    p.write_text(s.replace("credentials: 'omit'", "credentials: 'include'"), encoding="utf-8")
    print(f"[凭据] fetch 改带 Cookie（{n} 处）")


def patch_iframe_shim() -> None:
    """
    给 iframe 里的空白页也装上"补 sharecode"的垫片。

    为什么：pygbag 把 Python 解释器放进 `cdn/0.9.3/empty.html` 这个 iframe 里跑，
    `fopen` 取 pak / 索引的请求是从**那个文档**发出的 —— 挂在主页面的垫片管不到它。
    于是线上表现为：页面 200、wasm 200，唯独 Python 自己取的东西全 403。
    empty.html 原本只有 14 个字节（`<html></html>`），加成带垫片的版本即可。
    """
    p = OUT / "cdn" / "0.9.3" / "empty.html"
    if not p.exists():
        print("[iframe] 没有 empty.html，跳过")
        return
    html = p.read_text(encoding="utf-8", errors="ignore")
    if "补 sharecode" in html:
        print("[iframe] 垫片已在，跳过")
        return
    shim = """<html><head><script>
// 站前 WAF 只认 URL 上的 sharecode；iframe 里同样要补，否则 Python 取包全 403。
(function () {
  var sc = null;
  try { sc = new URLSearchParams(location.search).get("sharecode"); } catch (e) {}
  if (!sc) { try { sc = new URLSearchParams(window.top.location.search).get("sharecode"); } catch (e) {} }
  if (!sc) return;
  function add(u) {
    if (typeof Request !== "undefined" && u instanceof Request) {
      return u.url.indexOf("sharecode=") >= 0 ? u : new Request(add(u.url), u);
    }
    if (typeof u !== "string" || u.indexOf("sharecode=") >= 0) return u;
    return u + (u.indexOf("?") >= 0 ? "&" : "?") + "sharecode=" + sc;
  }
  var open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (m, u) { arguments[1] = add(u); return open.apply(this, arguments); };
  if (window.fetch) { var f = window.fetch; window.fetch = function (u, o) { return f.call(this, add(u), o); }; }
})();
</script></head><body></body></html>"""
    p.write_text(shim, encoding="utf-8")
    print("[iframe] empty.html 装上垫片")


def main() -> None:
    force = "--force" in sys.argv
    print(f"[镜像] 缓存 {CACHE}")
    todo = [rel for rel in FILES + WHEELS if force or not _good(rel)]
    skip = len(FILES) + len(WHEELS) - len(todo)
    if skip:
        print(f"[镜像] {skip} 个已就位，跳过")
    if todo:
        # 四个并发：CDN 单连接只有 50 KB/s，串行下 34 MB 要八分钟。
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda r: fetch(r, force), todo))
    rewrite_index()
    sync()
    localize_page()
    patch_credentials()
    patch_iframe_shim()
    size = sum(p.stat().st_size for p in CACHE.rglob("*") if p.is_file())
    print(f"[镜像] 共 {size / 1048576:.1f} MB")


if __name__ == "__main__":
    main()
