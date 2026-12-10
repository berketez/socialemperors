#!/usr/bin/env bash
# Builds "Social Empires.app" from ~/SocialEmpires/src:
#   1. build venv (venv-build, Python 3.14 + flask[async] + jsonpatch + pyinstaller), only if missing
#   2. PyInstaller one-folder server        -> build/pyi-dist/<server>
#   3. Swift launcher (AppKit + WebKit)      -> build/launcher/SocialEmpires
#   4. app icon (.icns)                      -> build/icon/AppIcon.icns
#   5. assemble + ad-hoc codesign            -> build/stage/Social Empires.app
#   6. smoke test of the bundled server (skip with SE_SKIP_SMOKE=1)
#   7. replace                               -> dist/Social Empires.app
# Idempotent: re-run whenever src/ changes. Does not touch src/ and does not install anything.
set -euo pipefail

# ---- settings (single source; Info.plist and the launcher read them from here) -----------------
APP_NAME="Social Empires"
EXEC_NAME="SocialEmpires"
BUNDLE_ID="com.berke.socialempires"
VERSION="1.4.1"
MIN_MACOS="13.0"
SERVER_NAME="se-server"                 # PyInstaller executable + folder name
SERVER_REL_PATH="server/$SERVER_NAME"   # inside Contents/Resources
PYTHON="${SE_BUILD_PYTHON:-/opt/homebrew/bin/python3.14}"

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Two layouts: this folder inside the socialemperors repo (macos/ next to server.py), or a separate folder next to a
# src/ checkout. SE_SRC_DIR / SE_WORK_DIR override them. Inside the repo the venv, intermediate files and the finished
# app stay in macos/ (git-ignored: macos/.gitignore).
if [ -f "$APP_DIR/../server.py" ]; then
	SRC="${SE_SRC_DIR:-$(cd "$APP_DIR/.." && pwd)}"
	ROOT="${SE_WORK_DIR:-$APP_DIR}"
else
	SRC="${SE_SRC_DIR:-$(cd "$APP_DIR/.." && pwd)/src}"
	ROOT="${SE_WORK_DIR:-$(cd "$APP_DIR/.." && pwd)}"
fi
VENV="$ROOT/venv-build"
BUILD="$ROOT/build"
DIST="$ROOT/dist"
ICON_ART="$SRC/assets/externalized/popup_elements/popup_pvp/red_shield.png"
STAGE_APP="$BUILD/stage/$APP_NAME.app"
FINAL_APP="$DIST/$APP_NAME.app"

step() { printf '\n==> %s\n' "$*"; }
die() { printf 'HATA: %s\n' "$*" >&2; exit 1; }
START_TS=$(date +%s)

# ---- 0. checks -----------------------------------------------------------------------------------
for tool in swiftc sips iconutil codesign xattr; do
	command -v "$tool" >/dev/null || die "'$tool' bulunamadı (Xcode Command Line Tools gerekli)"
done
[ -f "$SRC/server.py" ] || die "sunucu kaynakları bulunamadı: $SRC"
if pgrep -f "$FINAL_APP/Contents/" >/dev/null 2>&1; then
	die "'$FINAL_APP' şu an çalışıyor; önce uygulamadan çıkın"
fi
mkdir -p "$BUILD" "$DIST"

# ---- 1. build venv -------------------------------------------------------------------------------
if [ ! -x "$VENV/bin/pyinstaller" ]; then
	step "Build venv oluşturuluyor ($PYTHON)"
	[ -x "$PYTHON" ] || die "Python bulunamadı: $PYTHON (SE_BUILD_PYTHON ile değiştirilebilir)"
	"$PYTHON" -m venv "$VENV"
	"$VENV/bin/python" -m pip install --quiet --upgrade pip
	"$VENV/bin/python" -m pip install --quiet -r "$SRC/requirements.txt" pyinstaller
fi
"$VENV/bin/python" -c "import sys, flask, jsonpatch, asgiref, PyInstaller; from importlib.metadata import version as v; print('    venv-build: Python', sys.version.split()[0], '| Flask', v('flask'), '| PyInstaller', v('pyinstaller'))" 2>/dev/null \
	|| die "venv-build eksik paket içeriyor; '$VENV' klasörünü çöpe atıp tekrar deneyin"

# ---- 2. PyInstaller server -----------------------------------------------------------------------
step "Sunucu donduruluyor (PyInstaller, one-folder)"
if [ -f "$SRC/cheats.py" ]; then echo "    cheats.py bulundu -> pakete eklenecek"; else echo "    cheats.py yok -> hile paneli modülü olmadan"; fi
SE_SRC_DIR="$SRC" SE_SERVER_NAME="$SERVER_NAME" "$VENV/bin/pyinstaller" \
	--noconfirm --clean --log-level WARN \
	--workpath "$BUILD/pyi-work" \
	--distpath "$BUILD/pyi-dist" \
	"$APP_DIR/server.spec"
SERVER_OUT="$BUILD/pyi-dist/$SERVER_NAME"
[ -x "$SERVER_OUT/$SERVER_NAME" ] || die "PyInstaller çıktısı yok: $SERVER_OUT/$SERVER_NAME"

# ---- 3. Swift launcher ---------------------------------------------------------------------------
step "Swift başlatıcı derleniyor"
mkdir -p "$BUILD/launcher"
swiftc -O -swift-version 5 \
	-target "arm64-apple-macos$MIN_MACOS" \
	-framework AppKit -framework WebKit \
	-o "$BUILD/launcher/$EXEC_NAME" \
	"$APP_DIR"/launcher/*.swift

# ---- 4. icon -------------------------------------------------------------------------------------
step "Uygulama simgesi üretiliyor"
ICON_BUILD="$BUILD/icon"
ICONSET="$ICON_BUILD/AppIcon.iconset"
mkdir -p "$ICON_BUILD"
swiftc -O -swift-version 5 -target "arm64-apple-macos$MIN_MACOS" -o "$ICON_BUILD/make_icon" "$APP_DIR/icon/make_icon.swift"
if [ -f "$ICON_ART" ]; then
	"$ICON_BUILD/make_icon" "$ICON_ART" "$ICON_BUILD/icon_1024.png"
else
	echo "    uyarı: $ICON_ART yok, logo.png kullanılıyor"
	"$ICON_BUILD/make_icon" "$SRC/templates/img/logo.png" "$ICON_BUILD/icon_1024.png"
fi
rm -rf "$ICONSET"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
	sips -s format png -z $size $size "$ICON_BUILD/icon_1024.png" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
	double=$((size * 2))
	sips -s format png -z $double $double "$ICON_BUILD/icon_1024.png" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$ICON_BUILD/AppIcon.icns"

# ---- 5. assemble the .app ------------------------------------------------------------------------
step "Uygulama paketi birleştiriliyor"
rm -rf "$BUILD/stage"
mkdir -p "$STAGE_APP/Contents/MacOS" "$STAGE_APP/Contents/Resources"
cp "$BUILD/launcher/$EXEC_NAME" "$STAGE_APP/Contents/MacOS/$EXEC_NAME"
cp "$ICON_BUILD/AppIcon.icns" "$STAGE_APP/Contents/Resources/AppIcon.icns"
# APFS clone (no extra disk space); plain copy if cloning is not possible
cp -cRp "$SERVER_OUT" "$STAGE_APP/Contents/Resources/server" 2>/dev/null \
	|| { rm -rf "$STAGE_APP/Contents/Resources/server"; ditto "$SERVER_OUT" "$STAGE_APP/Contents/Resources/server"; }
printf 'APPL????' > "$STAGE_APP/Contents/PkgInfo"
cat > "$STAGE_APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleDevelopmentRegion</key>
	<string>tr</string>
	<key>CFBundleExecutable</key>
	<string>$EXEC_NAME</string>
	<key>CFBundleIconFile</key>
	<string>AppIcon</string>
	<key>CFBundleIdentifier</key>
	<string>$BUNDLE_ID</string>
	<key>CFBundleInfoDictionaryVersion</key>
	<string>6.0</string>
	<key>CFBundleName</key>
	<string>$APP_NAME</string>
	<key>CFBundleDisplayName</key>
	<string>$APP_NAME</string>
	<key>CFBundlePackageType</key>
	<string>APPL</string>
	<key>CFBundleShortVersionString</key>
	<string>$VERSION</string>
	<key>CFBundleVersion</key>
	<string>$VERSION</string>
	<key>LSMinimumSystemVersion</key>
	<string>$MIN_MACOS</string>
	<key>LSApplicationCategoryType</key>
	<string>public.app-category.games</string>
	<key>NSHighResolutionCapable</key>
	<true/>
	<key>NSPrincipalClass</key>
	<string>NSApplication</string>
	<key>NSSupportsAutomaticGraphicsSwitching</key>
	<true/>
	<key>NSHumanReadableCopyright</key>
	<string>Yerel koruma sunucusu: AcidCaos/socialemperors. Flash emülatörü: Ruffle.</string>
	<key>NSAppTransportSecurity</key>
	<dict>
		<key>NSAllowsLocalNetworking</key>
		<true/>
		<key>NSAllowsArbitraryLoadsInWebContent</key>
		<true/>
	</dict>
	<key>SEServerExecutable</key>
	<string>$SERVER_REL_PATH</string>
</dict>
</plist>
PLIST
plutil -lint "$STAGE_APP/Contents/Info.plist" >/dev/null

step "Ad-hoc imzalanıyor"
xattr -cr "$STAGE_APP" 2>/dev/null || true
codesign --force --deep -s - "$STAGE_APP"
codesign --verify --deep --strict "$STAGE_APP"
echo "    imza doğrulandı"

# ---- 6. smoke test: start the bundled server, check /healthz and the login page ----------------
if [ "${SE_SKIP_SMOKE:-0}" != "1" ]; then
	step "Duman testi (paketlenmiş sunucu)"
	SMOKE_DIR="$BUILD/smoke"
	rm -rf "$SMOKE_DIR"
	mkdir -p "$SMOKE_DIR/data"
	SMOKE_PORT=$("$VENV/bin/python" -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1])")
	(cd "$SMOKE_DIR/data" && SE_APP_MODE=1 SE_DATA_DIR="$SMOKE_DIR/data" SE_PORT="$SMOKE_PORT" \
		exec "$STAGE_APP/Contents/Resources/$SERVER_REL_PATH") >"$SMOKE_DIR/server.log" 2>&1 &
	SMOKE_PID=$!
	trap 'kill -TERM $SMOKE_PID 2>/dev/null || true' EXIT
	ok=0
	for _ in $(seq 1 300); do
		if [ "$(curl -s -m 1 "http://127.0.0.1:$SMOKE_PORT/healthz" || true)" = "ok" ]; then ok=1; break; fi
		kill -0 $SMOKE_PID 2>/dev/null || break
		sleep 0.2
	done
	if [ $ok != 1 ]; then
		tail -30 "$SMOKE_DIR/server.log" >&2
		die "paketlenmiş sunucu /healthz yanıtı vermedi (günlük: $SMOKE_DIR/server.log)"
	fi
	# the page first, then the search: with pipefail, "curl | grep -q" fails when grep stops reading before curl has
	# written the whole page (it did once the title page grew past one pipe write)
	HOME_PAGE="$(curl -s -m 5 "http://127.0.0.1:$SMOKE_PORT/" || true)"
	grep -q "<title" <<<"$HOME_PAGE" || die "giriş sayfası (GET /) gelmedi"
	if [ -f "$SRC/cheats.py" ]; then
		grep -q "Cheat panel enabled" "$SMOKE_DIR/server.log" || die "cheats.py pakette ama hile paneli yüklenmedi (günlük: $SMOKE_DIR/server.log)"
		echo "    hile paneli modülü yüklendi"
	fi
	kill -TERM $SMOKE_PID 2>/dev/null || true
	wait $SMOKE_PID 2>/dev/null || true
	trap - EXIT
	rm -rf "$SMOKE_DIR"
	echo "    sunucu açıldı, /healthz=ok, giriş sayfası geldi (port $SMOKE_PORT)"
fi

# ---- 7. publish to dist ---------------------------------------------------------------------------
step "dist klasörüne taşınıyor"
codesign --verify --deep --strict "$STAGE_APP" || die "imza duman testinden sonra bozuldu"
rm -rf "$FINAL_APP"
mv "$STAGE_APP" "$FINAL_APP"
rmdir "$BUILD/stage" 2>/dev/null || true
LSREGISTER=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
[ -x "$LSREGISTER" ] && "$LSREGISTER" -f "$FINAL_APP" >/dev/null 2>&1 || true

SIZE=$(du -sh "$FINAL_APP" | cut -f1)
printf '\nHazır: %s (%s, %s sn)\n' "$FINAL_APP" "$SIZE" "$(( $(date +%s) - START_TS ))"
echo "Kurmak için: $APP_DIR/install.sh"
