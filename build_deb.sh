#!/bin/sh
# Builds dist/<APP_ID>_<VERSION>_arm64.deb for the CardputerZero launcher (stock or Gh0st OS).
# Everything app-specific is in app.env and VERSION. A renamed app lists its old package in
# CONFLICTS (which also makes it Replaces) and PROVIDES, so installing it takes the old one's place.
# Optional extras:
#   extra_build.sh   sourced after the app is staged: install more files under "$ROOT"
#   debian/          maintainer scripts (preinst, postinst, prerm, postrm), copied into DEBIAN/
set -e
cd "$(dirname "$0")"
eval "$(tr -d '\r' < app.env)"
V=$(tr -d ' \r\n' < VERSION)
ROOT=build/$APP_ID
SHARE=/usr/share/APPLaunch/share/$APP_ID
rm -rf build && mkdir -p "$ROOT/DEBIAN" dist

mkdir -p "$ROOT$SHARE"
cp src/*.py VERSION "$ROOT$SHARE/"; cp -r assets "$ROOT$SHARE/assets"
mkdir -p "$ROOT/usr/share/APPLaunch/bin"
printf '#!/bin/sh\ncd %s\nexec /usr/bin/python3 %s/main.py "$@"\n' "$SHARE" "$SHARE" \
    > "$ROOT/usr/share/APPLaunch/bin/$APP_ID"
chmod 755 "$ROOT/usr/share/APPLaunch/bin/$APP_ID"
install -D -m 644 assets/icon.png "$ROOT/usr/share/APPLaunch/share/images/$APP_ID.png"
install -D -m 644 LICENSE "$ROOT/usr/share/doc/$APP_ID/LICENSE"
[ -n "$ARCH" ] || ARCH=arm64
mkdir -p "$ROOT/usr/share/APPLaunch/applications"
{
    echo "[Desktop Entry]"
    echo "Type=Application"
    echo "Name=${MENU_NAME:-$APP_NAME}"           # the launcher cuts long names: app name first
    echo "Comment=$APP_DESC"
    echo "Exec=/usr/share/APPLaunch/bin/$APP_ID"
    echo "Terminal=false"
    echo "Sysplause=true"
    echo "Icon=share/images/$APP_ID.png"
    echo "Categories=$CATEGORIES"
    [ "$BACKGROUND" = true ] && echo "X-Gh0st-Background=true"
    echo "StartupNotify=false"
} > "$ROOT/usr/share/APPLaunch/applications/$APP_ID.desktop"

{
    echo "Package: $APP_ID"
    echo "Version: $V"
    echo "Architecture: $ARCH"
    echo "Maintainer: $MAINTAINER"
    echo "Depends: $DEPENDS"
    [ -n "$RECOMMENDS" ] && echo "Recommends: $RECOMMENDS"
    [ -n "$CONFLICTS" ] && echo "Conflicts: $CONFLICTS" && echo "Replaces: $CONFLICTS"
    [ -n "$PROVIDES" ] && echo "Provides: $PROVIDES"
    echo "Section: misc"
    echo "Priority: optional"
    echo "Description: $APP_DESC"
    if [ -f DESCRIPTION ]; then sed 's/^/ /; s/^ $/ ./' DESCRIPTION; fi
} > "$ROOT/DEBIAN/control"

[ -f extra_build.sh ] && . ./extra_build.sh
if [ -d debian ]; then
    for f in debian/*; do install -m 755 "$f" "$ROOT/DEBIAN/$(basename "$f")"; done
fi

find "$ROOT" -name __pycache__ -prune -exec rm -rf {} +
dpkg-deb --root-owner-group --build "$ROOT" "dist/${APP_ID}_${V}_${ARCH}.deb" >/dev/null
rm -rf build
echo "OK: dist/${APP_ID}_${V}_${ARCH}.deb"
