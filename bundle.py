import sys
import os

# Bundled data (extracted to a temp dir)

TMP_BUNDLED_DIR = sys._MEIPASS if getattr(sys, 'frozen', None) else "."

ASSETS_DIR = os.path.join(TMP_BUNDLED_DIR, "assets")
STUB_DIR = os.path.join(TMP_BUNDLED_DIR, "stub")
TEMPLATES_DIR = os.path.join(TMP_BUNDLED_DIR, "templates")
VILLAGES_DIR = os.path.join(TMP_BUNDLED_DIR, "villages")
QUESTS_DIR = os.path.join(VILLAGES_DIR, "quests")
CONFIG_DIR = os.path.join(TMP_BUNDLED_DIR, "config")
CONFIG_PATCH_DIR = os.path.join(CONFIG_DIR, "patch")

# Not bundled data (next to server EXE)
# SE_DATA_DIR lets the macOS app keep saves outside the (read-only) app bundle,
# e.g. ~/Library/Application Support/SocialEmpires. Default: current directory (old behaviour).

BASE_DIR = os.environ.get("SE_DATA_DIR", ".")
if BASE_DIR != "." and not os.path.isdir(BASE_DIR):
	os.makedirs(BASE_DIR, exist_ok=True)

# SE_APP_MODE=1: running inside the macOS app window (Ruffle only, app page with cheat panel)
APP_MODE = os.environ.get("SE_APP_MODE", "0") == "1"

MODS_DIR = os.path.join(BASE_DIR, "mods")
SAVES_DIR = os.path.join(BASE_DIR, "saves")
ENEMIES_DIR = os.path.join(BASE_DIR, "enemy")
FRIENDS_DIR = os.path.join(BASE_DIR, "friend")
CACHE_DIR = os.path.join(BASE_DIR, "cache")
LOGS_DIR = os.path.join(BASE_DIR, "logs")
DOWNLOAD_ASSETS_DIR = os.path.join(BASE_DIR, "download_assets", "assets")
