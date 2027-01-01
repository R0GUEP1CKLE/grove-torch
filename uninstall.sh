#!/bin/sh
sudo apt remove -y zero98-torch
systemctl --user restart APPLaunch 2>/dev/null || true
