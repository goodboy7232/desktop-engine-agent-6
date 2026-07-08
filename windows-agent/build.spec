# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller Build Spec — Windows Control Agent
===============================================
Build karne ka tarika (Windows Command Prompt mein):
    pyinstaller build.spec

Output:  dist/WindowsControlAgent.exe
"""

import os

block_cipher = None
src_dir = os.path.join(SPECPATH, 'src')

a = Analysis(
    [os.path.join(src_dir, 'main.py')],
    pathex=[src_dir],
    binaries=[],
    datas=[
        # EasyOCR models (agar deep mode ke saath bundle karna ho)
        # (os.path.expanduser('~/.EasyOCR'), 'EasyOCR'),
    ],
    hiddenimports=[
        # pywinauto
        'pywinauto', 'pywinauto.application',
        'pywinauto.controls', 'pywinauto.controls.uia_controls',
        'pywinauto.uia_element_info', 'pywinauto.base_wrapper',
        # comtypes
        'comtypes', 'comtypes.client', 'comtypes.server',
        'comtypes.automation', 'comtypes.gen',
        # pynput
        'pynput', 'pynput.mouse', 'pynput.keyboard',
        'pynput._util.win32',
        # pyautogui
        'pyautogui', 'pygetwindow',
        # PIL / numpy / cv2
        'PIL', 'PIL.Image', 'PIL.ImageGrab',
        'numpy', 'numpy.core', 'numpy.core._multiarray_umath',
        'cv2',
        # easyocr (optional — agar install ho)
        'easyocr',
        # Tkinter
        'tkinter', 'tkinter.ttk', 'tkinter.scrolledtext',
        'tkinter.messagebox', 'tkinter.filedialog',
        # Standard library
        'ctypes', 'ctypes.wintypes', 'threading',
        'json', 'time', 'os', 'sys', 'datetime',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'matplotlib', 'scipy', 'IPython', 'jupyter',
        'PIL.ImageQt', 'tkinter.test',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='WindowsControlAgent',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,                  # GUI app — no black console window
    # console=True,                 # Debug ke liye True karo
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon='assets/icon.ico',
    uac_admin=True,                 # .exe automatically UAC prompt maangegi
    uac_uiaccess=False,             # Code-signing required hota — False rakho
    version='version_info.txt',
)
