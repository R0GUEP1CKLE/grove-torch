#!/bin/sh
# Builds dist/<APP_ID>_<VERSION>_all.deb for the CardputerZero launcher (APPLaunch).
# Layout follows JulienBidouille/cz-python-template.
set -e
cd "$(dirname "$0")"
eval "$(tr -d '\r' < app.env)"
V=$(tr -d ' \r\n' < VERSION)
ROOT=build/$APP_ID
SHARE=/usr/share/APPLaunch/share/$APP_ID

rm -rf build && mkdir -p "$ROOT/DEBIAN" dist

# App code + resources
mkdir -p "$ROOT$SHARE"
cp -r src/. "$ROOT$SHARE/"
cp -r assets "$ROOT$SHARE/assets"
find "$ROOT$SHARE" -name '__pycache__' -prune -exec rm -rf {} +

# Launch script (the .desktop Exec)
mkdir -p "$ROOT/usr/share/APPLaunch/bin"
cat > "$ROOT/usr/share/APPLaunch/bin/$APP_ID" <<LAUNCH
#!/bin/sh
cd $SHARE
exec /usr/bin/python3 $SHARE/main.py "\$@"
LAUNCH
chmod 755 "$ROOT/usr/share/APPLaunch/bin/$APP_ID"

# Icon + launcher entry. Sysplause=true pauses the launcher while the app runs.
install -D -m 644 assets/icon.png "$ROOT/usr/share/APPLaunch/share/images/$APP_ID.png"
mkdir -p "$ROOT/usr/share/APPLaunch/applications"
cat > "$ROOT/usr/share/APPLaunch/applications/$APP_ID.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=$APP_NAME
Comment=$APP_DESC
Exec=/usr/share/APPLaunch/bin/$APP_ID
Terminal=false
Sysplause=true
Icon=share/images/$APP_ID.png
Categories=Utility;
StartupNotify=false
DESK

# Debian metadata (gpiod on Gh0st OS and Debian, or lgpio on stock)
cat > "$ROOT/DEBIAN/control" <<CTRL
Package: $APP_ID
Version: $V
Architecture: arm64
Conflicts: torch
Replaces: torch
Maintainer: $MAINTAINER
Depends: python3, python3-numpy, python3-pil, python3-libgpiod | python3-lgpio
Section: misc
Priority: optional
Description: $APP_DESC
 Turns the torch on and off and sets its brightness from the keyboard.
 Needs the unit's DIP switch on TORCH and the CardputerZero's own Grove port.
CTRL

dpkg-deb --root-owner-group --build "$ROOT" "dist/${APP_ID}_${V}_arm64.deb" >/dev/null
rm -rf build
echo "OK: dist/${APP_ID}_${V}_arm64.deb"
