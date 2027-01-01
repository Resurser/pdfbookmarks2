# PyInstaller: один файл dist/PdfBookmarks.exe. Запускати на Windows: pyinstaller windows.spec
from kivy_deps import angle, glew, sdl2
from PyInstaller.utils.hooks import collect_data_files

a = Analysis(
    ["main.py"],
    datas=[("icon.png", ".")] + collect_data_files("pdfminer"),
    excludes=["tkinter", "chardet", "requests", "numpy", "cv2"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas,
    *[Tree(path) for path in sdl2.dep_bins + glew.dep_bins + angle.dep_bins],
    name="PdfBookmarks",
    icon="icon.png",  # PyInstaller перетворює на .ico через Pillow
    console=False,
    upx=False,
)
