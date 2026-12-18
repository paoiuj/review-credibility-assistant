# -*- coding: utf-8 -*-
"""一键启动：本地 API（8000）+ Web 分析台（7860），并打开浏览器。

用法：python 产品/run.py
"""
import atexit
import os
import subprocess
import sys
import time
import webbrowser

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
PY = sys.executable
procs = []


def cleanup():
    for p in procs:
        if p.poll() is None:
            p.terminate()


def main():
    api_script = os.path.join(BASE, "服务", "api.py")
    app_script = os.path.join(BASE, "app.py")
    print("启动本地 API（127.0.0.1:8000）…")
    api = subprocess.Popen([PY, api_script], cwd=ROOT)
    procs.append(api)
    atexit.register(cleanup)

    print("启动 Web 分析台（127.0.0.1:7860）…")
    web = subprocess.Popen([PY, app_script], cwd=ROOT)
    procs.append(web)

    time.sleep(5)
    try:
        webbrowser.open("http://127.0.0.1:7860")
    except Exception:
        pass

    print("\n已启动：")
    print("  Web 分析台  http://127.0.0.1:7860")
    print("  API 文档    http://127.0.0.1:8000/docs")
    print("  演示页      http://127.0.0.1:8000/demo")
    print("\n按 Ctrl+C 停止。")
    try:
        while True:
            if api.poll() is not None:
                print("API 进程已退出。")
                break
            if web.poll() is not None:
                print("Web 分析台进程已退出。")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n正在停止…")
        cleanup()


if __name__ == "__main__":
    main()
