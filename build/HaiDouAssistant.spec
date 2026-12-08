# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['C:/Users/86130/WorkBuddy/spaces/2026_12_01_14-29-25/HaiDouAssistant/run.py'],
    pathex=[],
    binaries=[],
    datas=[('C:/Users/86130/WorkBuddy/spaces/2026_12_01_14-29-25/HaiDouAssistant/app/data', 'app/data')],
    hiddenimports=['winrt.windows.media.ocr', 'winrt.windows.graphics.imaging', 'winrt.windows.storage.streams', 'winrt.windows.globalization', 'winrt.windows.foundation', 'winrt.windows.foundation.collections', 'mss', 'requests'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'pandas', 'scipy', 'IPython', 'notebook', 'rapidocr_onnxruntime', 'onnxruntime', 'cv2', 'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.Qt3DCore', 'PySide6.QtMultimedia', 'PySide6.QtNetworkAuth', 'PySide6.QtPdf', 'PySide6.QtCharts', 'PySide6.QtDataVisualization'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='HaiDouAssistant',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['C:/Users/86130/WorkBuddy/spaces/2026_12_01_14-29-25/HaiDouAssistant/build/app.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='HaiDouAssistant',
)
