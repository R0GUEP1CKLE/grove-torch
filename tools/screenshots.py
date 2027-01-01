"""Store screenshots: python3 tools/screenshots.py"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests")); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as hz
from harness import K, w
from shots_common import theme, save
import main as M
M.APP.ARGV = ["--sim"]
imgs = []
for mode, on, level in (("light", True, 60), ("dark", True, 85), ("light", False, 30)):
    theme(w, mode); app = hz.make(M.APP); app.set(on=on, level=level); app.warning = None
    app.chrome_cache.clear(); imgs.append(hz.frame(app))
theme(w, "auto"); save(ROOT, imgs)
