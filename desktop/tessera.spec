# PyInstaller recipe for the Tessera desktop app.  Build from the repo root:
#     pyinstaller --noconfirm --clean desktop/tessera.spec
# macOS: dist/Tessera.app   Windows: dist/Tessera/Tessera.exe
# The native order book (tessera/native/libpbook.*) should be compiled first; see .github/workflows/desktop.yml.
import glob
import os
import platform
import sys

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)
from tessera import __version__  # noqa: E402

datas = [(os.path.join(ROOT, "tessera", "server", "static"), os.path.join("tessera", "server", "static")),
         (os.path.join(ROOT, "tessera", "native", "book.cpp"), os.path.join("tessera", "native"))]
binaries = [(p, os.path.join("tessera", "native")) for p in glob.glob(os.path.join(ROOT, "tessera", "native", "libpbook.*"))]

hidden = (collect_submodules("tessera") + collect_submodules("uvicorn") + collect_submodules("webview")
          + ["sklearn.utils._typedefs", "sklearn.utils._heap", "sklearn.utils._sorting", "sklearn.utils._vector_sentinel",
             "sklearn.neighbors._partition_nodes", "websockets.legacy", "websockets.legacy.server"])

a = Analysis([os.path.join(ROOT, "desktop", "launch.py")], pathex=[ROOT], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "matplotlib", "IPython", "pytest", "PyQt5", "PyQt6", "PySide2",
                                             "PySide6", "notebook", "jupyter", "tornado", "sphinx"],
             noarchive=False)
pyz = PYZ(a.pure)
mac = platform.system() == "Darwin"
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Tessera", console=False, debug=False, strip=False, upx=False,
          icon=os.path.join(ROOT, "desktop", "tessera.icns" if mac else "tessera.ico"),
          argv_emulation=False, target_arch=None, codesign_identity=None, entitlements_file=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Tessera")
if mac:
    app = BUNDLE(coll, name="Tessera.app", icon=os.path.join(ROOT, "desktop", "tessera.icns"),
                 bundle_identifier="io.github.alijaipuri.tessera", version=__version__,
                 info_plist={"CFBundleName": "Tessera", "CFBundleDisplayName": "Tessera",
                             "CFBundleShortVersionString": __version__, "CFBundleVersion": __version__,
                             "LSMinimumSystemVersion": "11.0", "NSHighResolutionCapable": True,
                             "LSApplicationCategoryType": "public.app-category.finance",
                             "NSHumanReadableCopyright": "MIT licence. Research software, not investment advice."})
