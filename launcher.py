"""
launcher.py — Desktop entrypoint for Aquinian Schedule.
Starts the FastAPI backend (which also serves the static Next.js frontend),
waits for /health, opens the browser, and shows a minimal status window.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def _app_data_dir() -> Path:
    base = Path(os.getenv("LOCALAPPDATA") or Path.home())
    data_dir = base / "AquinianSchedule"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def _setup_logging(data_dir: Path) -> None:
    if getattr(sys, "frozen", False):
        log_file = open(data_dir / "app.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file


def _find_port(preferred: int = 6767) -> int:
    for port in [preferred, *range(6768, 6788)]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return preferred


def _configure_paths(data_dir: Path) -> None:
    os.environ.setdefault("SCAS_DATA_DIR", str(data_dir))
    if getattr(sys, "frozen", False):
        bundle_root = Path(sys._MEIPASS)
        backend_dir = bundle_root / "saas_backend"
        static_dir = bundle_root / "frontend_out"
    else:
        repo_root = Path(__file__).resolve().parent
        backend_dir = repo_root / "saas_backend"
        static_dir = repo_root / "saas_frontend" / "out"

    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    if static_dir.is_dir():
        os.environ.setdefault("SCAS_STATIC_DIR", str(static_dir))


def _wait_and_open(url: str) -> None:
    health_url = f"{url}/health"
    for _ in range(60):
        try:
            with urllib.request.urlopen(health_url, timeout=1) as resp:
                if resp.status == 200:
                    webbrowser.open(url)
                    return
        except Exception:
            time.sleep(0.25)


def main() -> None:
    data_dir = _app_data_dir()
    _setup_logging(data_dir)
    _configure_paths(data_dir)

    port = _find_port(6767)
    url = f"http://127.0.0.1:{port}"

    import uvicorn
    from app.main import app

    server_thread = threading.Thread(
        target=uvicorn.run,
        args=(app,),
        kwargs={"host": "127.0.0.1", "port": port, "log_level": "warning"},
        daemon=True,
    )
    server_thread.start()

    threading.Thread(target=_wait_and_open, args=(url,), daemon=True).start()

    try:
        import tkinter as tk

        root = tk.Tk()
        root.title("Aquinian Schedule")
        root.geometry("360x150")
        root.resizable(False, False)

        tk.Label(root, text="Aquinian Schedule is running", font=("Segoe UI", 11, "bold")).pack(pady=(16, 4))
        tk.Label(root, text=url, fg="#0038A8", font=("Segoe UI", 10)).pack(pady=(0, 12))

        btn_frame = tk.Frame(root)
        btn_frame.pack()
        tk.Button(btn_frame, text="Open in Browser", width=16, command=lambda: webbrowser.open(url)).pack(side="left", padx=6)
        tk.Button(btn_frame, text="Quit", width=10, command=root.destroy).pack(side="left", padx=6)

        root.mainloop()
    except Exception:
        while server_thread.is_alive():
            time.sleep(1)


if __name__ == "__main__":
    main()
