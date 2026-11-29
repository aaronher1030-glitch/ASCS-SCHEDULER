"""
build_release.py — Clean PyInstaller --onedir build for Aquinian Schedule.
Requires saas_frontend/out/ (run `cd saas_frontend && npm run build` first).
"""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path
import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent
FRONTEND_OUT = ROOT / "saas_frontend" / "out"
BACKEND_DIR = ROOT / "saas_backend"
DIST_DIR = ROOT / "dist"
APP_NAME = "Aquinian_Schedule"


def main() -> None:
    if not FRONTEND_OUT.is_dir():
        raise SystemExit("Missing saas_frontend/out/. Run `cd saas_frontend && npm run build` first.")

    args = [
        str(ROOT / "launcher.py"),
        f"--name={APP_NAME}",
        "--onedir",
        "--windowed",
        "--noupx",
        "--noconfirm",
        f"--paths={BACKEND_DIR}",
        f"--add-data={FRONTEND_OUT}{os.pathsep}frontend_out",
        f"--add-data={BACKEND_DIR / 'app'}{os.pathsep}saas_backend/app",
        "--hidden-import=uvicorn.logging",
        "--hidden-import=uvicorn.loops.auto",
        "--hidden-import=uvicorn.protocols.http.auto",
        "--hidden-import=uvicorn.lifespan.on",
        "--hidden-import=sqlalchemy.dialects.sqlite",
        "--hidden-import=passlib.handlers.bcrypt",
        "--collect-all=ortools",
    ]

    print("Building Aquinian_Schedule (--onedir, UPX disabled)...")
    PyInstaller.__main__.run(args)

    bundle_dir = DIST_DIR / APP_NAME
    zip_path = DIST_DIR / f"{APP_NAME}-win64.zip"
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in bundle_dir.rglob("*"):
            if file.is_file():
                zf.write(file, file.relative_to(DIST_DIR))

    print(f"Release ready: {bundle_dir}")
    print(f"Portable archive: {zip_path}")


if __name__ == "__main__":
    main()
