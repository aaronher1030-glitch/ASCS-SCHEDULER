# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [('C:\\Users\\Ma Christine\\OneDrive\\Desktop\\SCAS SYSTEM SCHEDULE\\saas_frontend\\out', 'frontend_out'), ('C:\\Users\\Ma Christine\\OneDrive\\Desktop\\SCAS SYSTEM SCHEDULE\\saas_backend\\app', 'saas_backend/app')]
binaries = []
hiddenimports = ['uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto', 'uvicorn.lifespan.on', 'sqlalchemy.dialects.sqlite', 'passlib.handlers.bcrypt']
tmp_ret = collect_all('ortools')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['C:\\Users\\Ma Christine\\OneDrive\\Desktop\\SCAS SYSTEM SCHEDULE\\launcher.py'],
    pathex=['C:\\Users\\Ma Christine\\OneDrive\\Desktop\\SCAS SYSTEM SCHEDULE\\saas_backend'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Aquinian_Schedule',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Aquinian_Schedule',
)
