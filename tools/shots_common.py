"""Shared by each app's tools/screenshots.py: run steps on a fresh app, save 320x170 PNGs."""
import os, sys


def theme(w, mode):
    while w.T.mode != mode:
        w.T.cycle()


def save(root, images):
    out = os.path.join(root, "store", "screenshots")
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        os.remove(os.path.join(out, f))
    for i, img in enumerate(images[:6]):
        img.convert("RGB").save(os.path.join(out, f"screenshot-{i}.png"))
    print(f"{len(images[:6])} screenshots in store/screenshots/")
