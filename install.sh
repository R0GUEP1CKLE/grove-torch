#!/bin/sh
# Run on the CardputerZero from this folder:  sh install.sh
# Works on the stock OS and on Gh0st OS.
set -e
cd "$(dirname "$0")"
sh build_deb.sh
sudo apt install -y --reinstall ./dist/zero98-torch_*_arm64.deb
# Stock launcher needs a restart to see new apps; Gh0st OS has no such service.
systemctl --user restart APPLaunch 2>/dev/null || true
echo "Installed. Zero98 Torch is in the launcher (reboot if the icon doesn't show yet)."
