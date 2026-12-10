#!/usr/bin/env bash
# Installs the built app into /Applications.
# If an older copy exists it is moved to the Trash (~/.Trash), never deleted.
# Saves are not touched: they live in ~/Library/Application Support/SocialEmpires.
set -euo pipefail

APP_NAME="Social Empires"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# same work folder as build.sh: macos/ inside the repo, the parent folder otherwise (SE_WORK_DIR overrides)
if [ -f "$APP_DIR/../server.py" ]; then ROOT="${SE_WORK_DIR:-$APP_DIR}"; else ROOT="${SE_WORK_DIR:-$(cd "$APP_DIR/.." && pwd)}"; fi
SRC_APP="$ROOT/dist/$APP_NAME.app"
DEST="/Applications/$APP_NAME.app"

[ -d "$SRC_APP" ] || { echo "HATA: '$SRC_APP' yok. Önce $APP_DIR/build.sh çalıştırın." >&2; exit 1; }
codesign --verify --deep --strict "$SRC_APP" || { echo "HATA: '$SRC_APP' imzası bozuk; build.sh ile yeniden derleyin." >&2; exit 1; }

if pgrep -f "$APP_NAME.app/Contents/MacOS/" >/dev/null 2>&1; then
	echo "HATA: $APP_NAME şu an açık. Önce uygulamadan çıkın (⌘Q), sonra tekrar deneyin." >&2
	exit 1
fi

if [ -e "$DEST" ]; then
	TRASHED="$HOME/.Trash/$APP_NAME $(date +%Y%m%d-%H%M%S).app"
	echo "Eski sürüm çöp kutusuna taşınıyor: $TRASHED"
	mv "$DEST" "$TRASHED"
fi

echo "Kopyalanıyor: $SRC_APP -> $DEST"
# APFS clone when possible (instant, no extra disk space), normal copy otherwise
if ! cp -cRp "$SRC_APP" "$DEST" 2>/dev/null; then
	# partial clone goes to the Trash as well (no rm -rf in /Applications)
	[ -e "$DEST" ] && mv "$DEST" "$HOME/.Trash/$APP_NAME partial $(date +%Y%m%d-%H%M%S).app"
	ditto "$SRC_APP" "$DEST"
fi
codesign --verify --deep --strict "$DEST"

LSREGISTER=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
[ -x "$LSREGISTER" ] && "$LSREGISTER" -f "$DEST" >/dev/null 2>&1 || true

echo "Kuruldu: $DEST"
echo "Kayıtlar: $HOME/Library/Application Support/SocialEmpires"
