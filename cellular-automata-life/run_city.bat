@echo off
title city_growth - City Growth Simulation
cd /d "%~dp0"
echo ==========================================================
echo   城市生长模拟  City Growth Simulation
echo ==========================================================
echo.
echo [1/2] 正在检查 Python 环境 ...
if not exist "D:/code/cellpylib/.venv/Scripts/python.exe" (
    echo.
    echo [错误] 找不到 Python 环境：
    echo        D:/code/cellpylib/.venv/Scripts/python.exe
    echo.
    echo 这个环境可能被删掉或移动了。请把这句话截图发给 AI。
    echo.
    pause
    exit /b 1
)
echo       环境正常。
echo.
echo [2/2] 正在打开窗口，请稍等 3 秒 ...
echo       （窗口出现后，先用鼠标在窗口里点一下，键盘才有效）
echo.
"D:/code/cellpylib/.venv/Scripts/python.exe" city_growth.py
echo.
echo ==========================================================
echo   程序已结束（窗口被关闭或出错退出）
echo.
echo   如果上面出现了英文报错信息，请把它截图发给 AI。
echo   正常退出的话，可以直接关闭这个黑窗口。
echo ==========================================================
echo.
pause
