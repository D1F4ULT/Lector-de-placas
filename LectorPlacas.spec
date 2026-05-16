# -*- mode: python ; coding: utf-8 -*-

import site
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files


project_dir = Path(SPECPATH)
user_site = Path(site.getusersitepackages())
pathex = [str(project_dir)]
if user_site.exists():
    pathex.append(str(user_site))

datas = []
for package_name in ("easyocr", "openpyxl", "skimage", "torchvision"):
    try:
        datas += collect_data_files(package_name)
    except Exception:
        pass

easyocr_model_dir = Path.home() / ".EasyOCR" / "model"
if easyocr_model_dir.exists():
    for model_file in easyocr_model_dir.iterdir():
        if model_file.is_file():
            datas.append((str(model_file), "easyocr_models"))

hiddenimports = [
    "cv2",
    "numpy",
    "easyocr",
    "openpyxl",
    "pytesseract",
    "PIL._tkinter_finder",
    "torch",
    "torchvision",
]


a = Analysis(
    ["main.py"],
    pathex=pathex,
    binaries=[],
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
    name="LectorPlacasColombia",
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
    name="LectorPlacasColombia",
)
