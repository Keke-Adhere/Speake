# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import PyQt5
from PyInstaller.utils.hooks.qt import pyqt5_library_info
root=Path(SPECPATH)
qt_root=Path(PyQt5.__file__).resolve().parent/'Qt5'
_=pyqt5_library_info.version
reported=pyqt5_library_info.location['PrefixPath']
pyqt5_library_info.location={key:value.replace(reported,str(qt_root)) for key,value in pyqt5_library_info.location.items()}
pyqt5_library_info.qt_inside_package=True
pyqt5_library_info.qt_lib_dir=qt_root/'bin'
a=Analysis([str(root/'src'/'main.py')],pathex=[str(root/'src')],binaries=[],
    datas=[(str(root/'manual'/'使用说明.html'),'.'),(str(root/'manual'/'分析模块详细说明.html'),'.'),(str(root/'src'/'spectra_workbench'/'assets'),'spectra_workbench/assets')],
    hiddenimports=['xlrd','matplotlib.backends.backend_svg','matplotlib.backends.backend_pdf'],hookspath=[],hooksconfig={'matplotlib':{'backends':['QtAgg','svg','pdf']}},runtime_hooks=[],
    excludes=['tkinter','pytest','IPython','PySide6','__main__'],noarchive=False,optimize=0)
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='Speake_1.0.0',debug=False,
    bootloader_ignore_signals=False,strip=False,upx=False,console=False,
    disable_windowed_traceback=False,icon=[str(root/'src'/'spectra_workbench'/'assets'/'speake.ico')])
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,upx_exclude=[],name='Speake_1.0.0')
