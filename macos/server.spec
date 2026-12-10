# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the Social Empires server (one-folder build, macOS app).
# Normally driven by app/build.sh, which sets:
#   SE_SRC_DIR      -> server sources (default: ../src next to this file)
#   SE_SERVER_NAME  -> name of the server executable/folder (default: se-server)
#
# Bundled read-only data is resolved by src/bundle.py from sys._MEIPASS (= <folder>/_internal).
# Writable data (saves, enemy, friend, cache, logs, mods, download_assets) lives in SE_DATA_DIR.

import glob
import os

from PyInstaller.utils.hooks import collect_submodules

SRC = os.path.abspath(os.environ.get("SE_SRC_DIR") or os.path.join(SPECPATH, "..", "src"))
NAME = os.environ.get("SE_SERVER_NAME") or "se-server"

# --- bundled data ------------------------------------------------------------------------------
DATA_DIRS = ("assets", "templates", "villages", "config", "stub")
datas = []
for d in DATA_DIRS:
	path = os.path.join(SRC, d)
	if not os.path.isdir(path):
		raise SystemExit(f"[spec] missing data directory: {path}")
	datas.append((path, d))
datas.append((os.path.join(SRC, "server_config.json"), "."))

# --- hidden imports ----------------------------------------------------------------------------
# Every top-level module of the server. This also picks up the optional cheats.py
# (server.py loads it via importlib.util.find_spec("cheats")) when it exists at build time.
local_modules = sorted(
	os.path.splitext(os.path.basename(p))[0]
	for p in glob.glob(os.path.join(SRC, "*.py"))
	if os.path.basename(p) != "server.py"
)
print(f"[spec] local modules: {', '.join(local_modules)}")
print(f"[spec] cheats module: {'INCLUDED' if 'cheats' in local_modules else 'not present (skipped)'}")

# Flask runs async views through asgiref (imported lazily inside Flask).
hiddenimports = local_modules + collect_submodules("asgiref")

a = Analysis(
	[os.path.join(SRC, "server.py")],
	pathex=[SRC],
	binaries=[],
	datas=datas,
	hiddenimports=hiddenimports,
	hookspath=[],
	hooksconfig={},
	runtime_hooks=[os.path.join(SPECPATH, "pyi_rth_se_app.py")],
	excludes=["tkinter", "_tkinter"],
	noarchive=False,
	optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
	pyz,
	a.scripts,
	[("u", None, "OPTION")],  # unbuffered stdout/stderr -> log file is written live
	exclude_binaries=True,
	name=NAME,
	debug=False,
	bootloader_ignore_signals=False,
	strip=False,
	upx=False,
	console=True,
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
	name=NAME,
)
