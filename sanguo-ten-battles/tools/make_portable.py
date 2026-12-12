"""
做一个"双击即玩"的免安装压缩包（Windows）。

为什么不干脆做个 exe：
  单文件 exe 要把 Python 解释器、pygame、SDL 全塞进一个自解压程序里，
  杀毒软件对"未知 exe 自解压"格外敏感，常常直接删掉，转发给朋友反而更麻烦。
  这里改成"绿色文件夹"：官方 embeddable Python + 游戏文件 + 一个 .bat，
  解压后双击就行，不改注册表、不装任何东西，删文件夹就等于卸载。

体积来源（约 30 MB）：
  Python 解释器 15 MB、pygame 10 MB、音频 11 MB（wav 压不动）。
  想再瘦可以把 wav 转成 ogg，但那是另一个坑，先不碰。

用法：python -m tools.make_portable
产物：dist/三国十大战役-免安装版.zip
"""

import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
NAME = "三国十大战役"
OUT = DIST / NAME
ZIP = DIST / f"{NAME}-免安装版.zip"

# 用哪个 Python 的 embeddable 包：跟本机版本保持一致，省得 pygame 的
# cpXXX wheel 对不上。改了这里，下面的 PYGAME 也要跟着看。
PY_VER = "3.13.14"
PY_URL = f"https://www.python.org/ftp/python/{PY_VER}/python-{PY_VER}-embed-amd64.zip"
PYGAME = "pygame==2.6.1"

# 跟网页版共用一份白名单：那边能跑，这边就缺不了文件。
from tools import make_web  # noqa: E402

LAUNCHER = """@echo off
chcp 65001 >nul
cd /d "%~dp0game"
title 三国 · 十大战役
"%~dp0python\\python.exe" main.py
if errorlevel 1 (
    echo.
    echo 游戏异常退出了。把上面这段文字截图发我，我来查。
    pause
)
"""


def fetch_python() -> Path:
    """下载并解开 embeddable Python（已经下过就复用）。"""
    py = OUT / "python"
    if (py / "python.exe").exists():
        print("[python] 已有，跳过下载")
        fix_pth(py)
        return py

    cache = ROOT / ".cache" / Path(PY_URL).name
    if not cache.exists():
        print(f"[python] 下载 {PY_URL}")
        cache.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(PY_URL, cache)

    py.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(cache) as z:
        z.extractall(py)

    # embeddable 版默认把 site-packages 关掉了（`._pth` 里只有 zip 和 "."），
    # 所以 pip 装进去的包它看不见。加两行把它打开 —— 这是绿色版的标准做法。
    #
    # 还要加 `..\\game`：只要存在 `.pth`，Python 就进 isolated 模式，
    # 连"脚本所在目录自动进 sys.path"这条最普通的规矩都不算数了 ——
    # 于是 `python main.py` 会报 ModuleNotFoundError: No module named 'ui'
    # （main.py 明明就躺在那个目录里）。这一行补的就是它。
    fix_pth(py)
    print(f"[python] {PY_VER} 就位")
    return py


def fix_pth(py: Path) -> None:
    """修正 embeddable 版的 `._pth`（下载过也要修，所以单独一个函数）。"""
    pth = next(py.glob("python*._pth"))
    text = pth.read_text(encoding="utf-8")
    if "Lib\\site-packages" not in text:
        text = text.replace("import site", "")
        text += "Lib\\site-packages\n"
        pth.write_text(text, encoding="utf-8")
    text = pth.read_text(encoding="utf-8")
    if "..\\game" not in text:
        text = text.replace("import site", "") + "..\\game\nimport site\n"
        pth.write_text(text, encoding="utf-8")
    print(f"[python] {pth.name} 已修：site-packages + ..\\game 都在 sys.path")


def install_pygame(py: Path) -> None:
    """
    把 pygame 装进绿色版。

    用本机的 pip 下载、指定 --platform/--python-version 装到目标目录：
    绿色版自己没有 pip（也装不上，它连 ensurepip 都裁了）。
    """
    target = py / "Lib" / "site-packages"
    if (target / "pygame" / "__init__.py").exists():
        print("[pygame] 已有，跳过安装")
        trim_pygame(target / "pygame")
        return
    target.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "pip", "install", PYGAME,
           "--target", str(target),
           "--platform", "win_amd64", "--python-version", "3.13",
           "--only-binary=:all:", "--no-cache-dir", "--quiet"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("[pygame] 安装失败：\n" + r.stdout + r.stderr)
    n = sum(1 for _ in (target / "pygame").rglob("*") if _.is_file())
    print(f"[pygame] 装好 {n} 个文件")
    trim_pygame(target / "pygame")


def trim_pygame(pg: Path) -> None:
    """
    砍掉文档、示例、测试三棵树。

    pygame 的 wheel 里 15 MB 是这三样（docs 8.3、examples 1.5、tests 5.3），
    运行时一个字节都用不到。压进压缩包前不删，朋友就得多下 15 MB。
    """
    for name in ("docs", "examples", "tests"):
        d = pg / name
        if d.exists():
            shutil.rmtree(d)
            print(f"[pygame] 删掉 {name}/")
    trim_pygame(target / "pygame")


def trim_pygame(pg: Path) -> None:
    """
    砍掉文档、示例、测试三棵树。

    pygame 的 wheel 里 15 MB 是这三样（docs 8.3、examples 1.5、tests 5.3），
    运行时一个字节都用不到。压进压缩包前不删，朋友就得多下 15 MB。
    """
    for name in ("docs", "examples", "tests"):
        d = pg / name
        if d.exists():
            shutil.rmtree(d)
            print(f"[pygame] 删掉 {name}/")


def stage_game() -> None:
    """铺游戏文件。清单直接复用网页版那份 —— 少一份就少一个坑。"""
    game = OUT / "game"
    if game.exists():
        shutil.rmtree(game)
    game.mkdir(parents=True)

    for name in make_web.COPY_FILES:
        shutil.copy2(ROOT / name, game / name)
    for name in make_web.COPY_DIRS:
        shutil.copytree(ROOT / name, game / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (game / "data" / "campaigns").mkdir(parents=True)
    for name in make_web.DATA_FILES:
        shutil.copy2(ROOT / "data" / "campaigns" / name,
                     game / "data" / "campaigns" / name)

    # 字体：桌面版用完整字体也没多大（10 MB），但裁过的那份已经在跑，
    # 两边用同一份，省得"网页里这个字有、桌面里没有"这种诡异差异。
    (game / "assets" / "fonts").mkdir(parents=True)
    for p in (ROOT / "assets" / "fonts").glob("*.ttf"):
        shutil.copy2(p, game / "assets" / "fonts" / p.name)

    # 音频原样带 wav：桌面版不需要转码，少一道环节少一处失真。
    for sub in ("sfx", "bgm"):
        (game / "assets" / sub).mkdir(parents=True, exist_ok=True)
        for p in (ROOT / "assets" / sub).iterdir():
            if p.is_file() and p.suffix in (".wav", ".ogg"):
                shutil.copy2(p, game / "assets" / sub / p.name)

    (game / "assets" / "saves").mkdir(parents=True, exist_ok=True)
    print(f"[铺文件] {sum(1 for _ in game.rglob('*') if _.is_file())} 个文件")


def write_launcher() -> None:
    bat = OUT / "开始游戏.bat"
    # 用 utf-8 存、配合 bat 里的 chcp 65001：中文路径与中文提示都不会乱码。
    bat.write_text(LAUNCHER, encoding="utf-8", newline="\r\n")
    (OUT / "说明.txt").write_text(
        f"""三国 · 十大战役（免安装版）

怎么玩
  解压到一个不含中文标点的路径下，双击「开始游戏.bat」。
  不需要安装 Python，不需要联网，不会往系统里写东西。
  想删掉，直接把这个文件夹删了就行。

存档
  game\\assets\\saves\\ 里，跟着文件夹走。

窗口
  游戏以 1024x640 打开，可用 Alt+Enter 切换全屏（部分机器会根据缩放自动适配）。

出问题
  「开始游戏.bat」窗口里如果跳出报错，截图发我。
""", encoding="utf-8")

    print("[启动器] 开始游戏.bat / 说明.txt")


def selftest() -> None:
    """
    用绿色版自己的解释器跑一遍无窗口自检。

    这一步比"在我机器上能跑"有意义得多：它验证的是**打包后的那份**
    文件和那个 Python 能不能对上，比如 pygame 的 cp313 DLL 有没有缺。
    """
    py = OUT / "python" / "python.exe"
    game = OUT / "game"
    env = {"PYTHONIOENCODING": "utf-8", "SDL_VIDEODRIVER": "dummy",
           "SDL_AUDIODRIVER": "dummy", "SANGUO_MUTE": "1",
           "PATH": str(OUT / "python") + ";" + str(OUT / "python" / "Lib" / "site-packages" / "pygame")}
    r = subprocess.run([str(py), "main.py", "--selftest"], cwd=game,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env={**__import__("os").environ, **env}, timeout=300)
    tail = (r.stdout or "").strip().splitlines()[-6:]
    # 成功标记是 `SELFTEST OK`（app.py 里打的），别猜"全部通过"这种词。
    ok = r.returncode == 0 and "SELFTEST OK" in (r.stdout or "")
    print(f"[自检] rc={r.returncode} " + ("通过" if ok else "失败"))
    for line in tail:
        print("   " + line)
    if not ok:
        raise SystemExit("[自检] 打包后的版本跑不起来，先别发：\n" + (r.stderr or "")[-2000:])

    # 自检会往 assets/ 里画 15 张验收图（约 1 MB）。那是开发用的，
    # 发给朋友只会让人困惑"这些 png 是干嘛的"。
    for png in game.glob("assets/ui_*.png"):
        png.unlink()

    # 自检会往 assets/ 里画 15 张验收图（约 1 MB）。那是开发用的，
    # 发给朋友只会让人困惑"这些 png 是干嘛的"。
    for png in game.glob("assets/ui_*.png"):
        png.unlink()


def pack() -> None:
    if ZIP.exists():
        ZIP.unlink()
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(OUT.rglob("*")):
            if p.is_file():
                z.write(p, Path(NAME) / p.relative_to(OUT))
    mb = ZIP.stat().st_size / 1048576
    print(f"[压缩] {ZIP.name} {mb:.1f} MB")


if __name__ == "__main__":
    DIST.mkdir(exist_ok=True)
    fetch_python()
    install_pygame(OUT / "python")
    stage_game()
    write_launcher()
    selftest()
    pack()
