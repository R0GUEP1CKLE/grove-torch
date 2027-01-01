"""The Zero98 base, run through this repo's app (main.APP): python3 tests/test_base.py

Only what every Zero98 app shares is checked here, so it keeps passing as the app
changes. The app's own behaviour goes in tests/test_app.py."""
import glob
import json
import os
import sys
import threading
import time

import harness as hz
from harness import K, L, Z, w, SH

bg_errors = []
threading.excepthook = lambda a: bg_errors.append(f"{a.exc_type.__name__}: {a.exc_value}")
import main as M                                  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))


def title_pixels(img):
    return {img.getpixel((x, y)) for x in range(200, 300) for y in range(4, 19)}


APP = M.APP
app = hz.make(APP)
img = hz.frame(app)
check("renders 320x170", img.size == (320, 170))
check("title bar shows the 16px icon", w.APP_ICON is not None)

# -- battery -------------------------------------------------------------------
check("battery read from the fuel gauge", app.battery.read() == (76, False), app.battery.read())
app.view = "options"                              # always a window, whatever the app's main screen is
hz.battery(10, "Discharging"); app.battery._t = -1e9; app.chrome_cache.clear(); app._base_key = None
check("battery red under 15%", (255, 90, 80) in title_pixels(hz.frame(app)))
hz.battery(10, "Charging"); app.battery._t = -1e9
img = hz.frame(app)
check("bolt while charging", (255, 220, 0) in title_pixels(img))
check("not red while charging", (255, 90, 80) not in title_pixels(img))
hz.battery(76, "Discharging"); app.battery._t = -1e9
app.view = "main"
check("battery cached for 30 s", app.battery.read(time.monotonic()) == (76, False))
check("raw battery values for the report", app.battery.raw().get("voltage_now") == "3900000")

# -- theme ---------------------------------------------------------------------
modes = []
for _ in range(3):
    hz.key(app, L["w"]); modes.append(w.T.mode)
check("W cycles Auto, Light, Dark", modes == ["light", "dark", "auto"], modes)
check("the theme is shared in ~/.config/win98-theme", json.load(open(w.THEME_FILE))["mode"] == "auto")
hz.key(app, L["w"], L["w"]); dark = hz.frame(app); hz.key(app, L["w"]); light = hz.frame(app)
check("dark and light differ", dark.getpixel((100, 100)) != light.getpixel((100, 100)))

# -- Auto follows a custom Gh0st palette (its colours start with #, like comments)
pal = os.path.join(hz.HOME, ".config", "cardputerzero", "palettes"); os.makedirs(pal, exist_ok=True)
open(os.path.join(pal, "Lightish.palette"), "w").write("# mine\nbg = #c0c0c0   # grey\nfg = #000000\n")
open(os.path.join(pal, "Darkish.palette"), "w").write("bg = #1a1a1e\n")
got = []
for name in ("Lightish", "Darkish"):
    json.dump({"gh0st.palette": name}, open(w.GH0ST_CONFIG, "w")) if os.path.isdir(os.path.dirname(w.GH0ST_CONFIG)) else None
    w.GH0ST_PALETTE_DIRS[0] = pal
    got.append(w.T._gh0st_dark())
check("Auto reads a custom palette's background", got == [False, True], got)

# -- screen off ----------------------------------------------------------------
hz.key(app, L["t"])
check("T turns the backlight off", open(Z.BACKLIGHT).read().strip() == "0" and app.dark)
view = app.view
hz.key(app, L["o"])
check("the first key only wakes", not app.dark and app.view == view)
check("brightness restored", open(Z.BACKLIGHT).read().strip() == "80")
app.clock.skip(app.s["screen_off"] + 1); app.tick()
check("screen off after the timeout", app.dark)
hz.key(app, K["LSHIFT"])

# -- options -------------------------------------------------------------------
hz.key(app, L["o"])
check("O opens Options", app.view == "options")
labels = [o.label for o in app.options()]
n_app = len(app.app_options())
check("app options first, then the standard ones", [o.label for o in app.base_options()] == labels[n_app:]
      and "Save diagnostic report (OK)" in labels and labels[-1] == "Theme", labels)
for i in range(len(labels)):                      # every row's tip renders
    app.opt_sel = i; hz.frame(app)


def pick(label):
    app.opt_sel = [o.label for o in app.options()].index(label)


app.opt_sel = 0
hz.key(app, L["x"])
check("X moves down one row per press", app.opt_sel == 1, app.opt_sel)
hz.key(app, K["DOWN"])
check("Fn+X (Down) moves one row too", app.opt_sel == 2, app.opt_sel)
app.handle(L["x"], 1); app.handle(L["x"], 2); app.handle(L["x"], 2); app.handle(L["x"], 0)
check("holding X repeats, one row per repeat", app.opt_sel == 5, app.opt_sel)
hz.key(app, L["f"], L["f"])
check("F moves up one row per press", app.opt_sel == 3, app.opt_sel)
hz.key(app, L["f"], L["f"], L["f"], L["f"])
check("F wraps from the top", app.opt_sel == len(labels) - 1, app.opt_sel)


class Scanner(APP):
    RELEASES = ("main",)

    def setup(self):
        super().setup(); self.seen = []

    def key_main(self, code, value):
        self.seen.append(value)
        return True


rapp = hz.make(Scanner); hz.key(rapp, L["z"])
check("RELEASES views get releases too", rapp.seen == [1, 0], rapp.seen)
pick("Low power mode"); hz.key(app, K["ENTER"])
check("low power: screen off at 15 s", app.s["low_power"] and app.s["screen_off"] == 15)
check("low power: fewer frames", app.target_fps() <= app.FPS_LOW)
hz.key(app, K["ENTER"])
check("low power off restores the timeout", app.s["screen_off"] == 60 and "_screen_off_before" not in app.s)
pick("Screen off after"); hz.key(app, L["c"])
check("Z/C changes the timeout", app.s["screen_off"] == 120)
hz.key(app, L["z"])

pick("Performance info"); hz.key(app, K["ENTER"]); hz.key(app, K["ESC"])
check("Esc leaves Options", app.view == "main")
for _ in range(3):
    hz.frame(app); time.sleep(0.02)
app.perf.fps = 14.6
img = hz.frame(app)
check("perf info in the status bar", app.perf.label().startswith("15fps"))
t = time.monotonic()
app.perf.frame(t, t + 0.01, 15, True); app.perf.frame(t + 0.5, t + 0.51, 15, True)
check("late frames counted", app.perf.late >= 1)
app.s["perf"] = False

pick_help = [o.label for o in app.options()].index("Controls and help (OK)")
hz.key(app, L["o"]); app.opt_sel = pick_help; hz.key(app, K["ENTER"])
check("help opens", app.view == "help")
hz.key(app, L["x"])
check("help scrolls one line per press", app.help_top == 1, app.help_top)
for _ in range(20):
    hz.key(app, L["x"]); hz.frame(app)
rows = app.help_rows()
check("help lists the app's keys and the base's", all(r in rows for r in APP.HELP) and ("T", "Screen off now (any key wakes it)") in rows)
hz.key(app, K["ESC"]); hz.key(app, K["ESC"])
check("back to main", app.view == "main")

# -- debug overlay -----------------------------------------------------------------
pages = []
for _ in range(3):
    hz.key(app, L["d"], mods=(K["LCTRL"],)); pages.append(app.s["debug"])
    img = hz.frame(app)
    if app.s["debug"]:
        check(f"overlay page {app.s['debug']} drawn", (80, 255, 120) in {img.getpixel((x, 24)) for x in range(4, 316)})
check("Ctrl+D cycles system, app, off", pages == [1, 2, 0], pages)
sys_lines = app.debug_system_lines()
check("system page: battery, CPU, last key", any("battery 76%" in s for s in sys_lines) and any("48.2" in s for s in sys_lines)
      and any("last key" in s for s in sys_lines), sys_lines)

# -- diagnostic report ---------------------------------------------------------------


class Secretive(APP):
    DEFAULTS = dict(APP.DEFAULTS, api_token="hunter2", server="http://10.0.0.2")

    def diag_lines(self):
        raise RuntimeError("boom")


sapp = hz.make(Secretive)
path = sapp.write_report()
text = open(path).read() if path else ""
check("report saved in Documents", path and path.startswith(Z.REPORT_DIR))
check("report has every section", all(f"== {s}" in text for s in ("system", "environment", "screen and keyboard",
                                                                    "battery", "buses", "app", "recent log")))
check("credentials hidden", "hunter2" not in text and "<hidden>" in text and "10.0.0.2" in text)
check("a failing diag_lines still gives a report", "diag_lines failed: RuntimeError: boom" in text)
hz.key(app, L["o"]); app.opt_sel = [o.label for o in app.options()].index("Save diagnostic report (OK)")
before = len(glob.glob(os.path.join(Z.REPORT_DIR, "*.txt")))
hz.key(app, K["ENTER"]); hz.frame(app)
check("report from Options", len(glob.glob(os.path.join(Z.REPORT_DIR, "*.txt"))) == before + 1 and "Saved" in app.tip)
hz.key(app, K["ESC"])

# -- Gh0st: background and notices -------------------------------------------------------
app.shell.feed("pause")
for msg in app.shell.messages():
    app.on_shell(msg)
app.tick()
notice = os.path.join(SH.NOTIFY_DIR, APP.APP_ID + ".now")
check("behind: keyboard let go", app.behind and not app.kb.opened)
if app.background_notice():
    check("behind: notice posted", os.path.exists(notice))
    m1 = os.path.getmtime(notice); time.sleep(0.02); app.tick()
    check("posted once, not rewritten", os.path.getmtime(notice) == m1)
else:
    check("no notice when the app has none", not os.path.exists(notice))
app.on_shell(["resume"])
check("back in front: notice gone, keyboard back", not os.path.exists(notice) and app.kb.opened and not app.behind)

# -- typing ----------------------------------------------------------------------------
got = []
mode = w.T.mode
app.start_entry("Name?", lambda ok, t: got.append((ok, t)))
hz.key(app, L["w"], L["t"], L["o"])
check("while typing, W T O are letters", app.entry.text == "wto" and w.T.mode == mode and not app.dark)
hz.key(app, L["w"], mods=(K["LCTRL"],))
check("Ctrl+W still changes the theme", w.T.mode != mode)
hz.key(app, L["a"], mods=(K["LSHIFT"],)); hz.frame(app)
hz.key(app, K["ENTER"])
check("entry returns its text", got == [(True, "wtoA")], got)

# -- base hooks: grabbing keys, keeping awake, redraw, suggestions -----------------------------


class Grabber(APP):
    def setup(self):
        super().setup(); self.got = []

    @property
    def grabbing(self):
        return True

    def key_main(self, code, value):
        self.got.append((code, value))
        return True


gapp = hz.make(Grabber)
mode = w.T.mode
hz.key(gapp, L["w"], mods=(K["LCTRL"],)); hz.key(gapp, L["d"], mods=(K["LCTRL"],)); hz.key(gapp, K["ESC"])
check("grabbing: every key reaches the view, Ctrl too", (K["LCTRL"], 1) in gapp.got and (L["w"], 1) in gapp.got
      and (K["ESC"], 1) in gapp.got and w.T.mode == mode and gapp.s["debug"] == 0)


class Bedside(APP):
    def keep_awake(self):
        return True


bapp = hz.make(Bedside)
bapp.clock.skip(10000); bapp.tick()
check("keep_awake stops the screen timing out", not bapp.dark)
app.redraw(); app.kb.feed()
check("redraw() asks for a frame", app._dirty)
app._dirty = False
got = []
app.start_entry("Name?", lambda ok, t: got.append(t), text="TV", suggestions=["TV", "Radio"], allow_empty=False)
hz.key(app, K["TAB"]); hz.key(app, K["BKSP"]); hz.key(app, K["ENTER"])
check("entry: Tab suggests, empty isn't accepted", app.entry is not None and app.entry.text == "", app.entry and app.entry.text)
hz.key(app, L["b"], K["ENTER"])
check("entry: then accepted", got == ["b"], got)
heard = []
app.on_notice_action = lambda action, tag="now": heard.append((tag, action))
app.on_shell(["action", "ring", "stop"])
del app.on_notice_action
check("notice actions of any tag reach the app", heard == [("ring", "stop")], heard)

# -- a renamed app's settings move over once --------------------------------------------------
old_dir = os.path.join(Z.CONFIG_HOME, "old-name-test"); os.makedirs(old_dir, exist_ok=True)
open(os.path.join(old_dir, "keep.txt"), "w").write("mine")
moved = Z.migrate(("old-name-test",), "new-name-test")
check("old settings folder moves to the new name", os.path.exists(os.path.join(Z.CONFIG_HOME, "new-name-test", "keep.txt"))
      and not os.path.exists(old_dir) and moved)
os.makedirs(old_dir)
check("and only once: an existing new folder is left alone", not Z.migrate(("old-name-test",), "new-name-test")
      and os.path.isdir(old_dir))

# -- confirm, settings, quit ---------------------------------------------------------------
said = []
app.confirm(["Sure?"], lambda: said.append("yes")); hz.frame(app); hz.key(app, L["y"])
app.confirm(["Sure?"], lambda: said.append("again")); hz.key(app, L["n"])
check("confirm: Y runs it, anything else doesn't", said == ["yes"] and app.ask is None)
app.s["screen_off"] = 300; app.save()
cfg = json.load(open(app.config)); cfg["nonsense"] = 1; json.dump(cfg, open(app.config, "w"))
again = hz.make(APP)
check("settings persist", again.s["screen_off"] == 300)
check("unknown keys dropped from old settings", "nonsense" not in again.s)
app.s["screen_off"] = 60
app.view = "main"


class Quick(APP):
    CONFIRM_QUIT = False


class Careful(APP):
    CONFIRM_QUIT = True


check("Esc quits from main", hz.key(hz.make(Quick), K["ESC"]) is False)
capp = hz.make(Careful)
hz.key(capp, K["ESC"]); hz.frame(capp)
check("CONFIRM_QUIT asks first", capp.confirm_quit)
check("any key stays", hz.key(capp, K["LSHIFT"]) is True and not capp.confirm_quit)
hz.key(capp, K["ESC"])
check("Esc again quits", hz.key(capp, K["ESC"]) is False)

# -- the real loop, with keys fed in ----------------------------------------------------------
lapp = hz.make(Quick)
lapp.kb.feed((L["o"], 1), (L["o"], 0), (K["ESC"], 1), (K["ESC"], 0), (K["ESC"], 1), (K["ESC"], 0))
t0 = time.monotonic(); lapp.run()
check("run(): keys handled and drawn, Esc ends it", lapp.screen.count >= 2 and time.monotonic() - t0 < 2)
lapp.s["screen_off"] = 120
lapp.close()
check("close(): settings saved", json.load(open(lapp.config))["screen_off"] == 120)

# -- crashes are logged with a report ------------------------------------------------------------


class Crashy(APP):
    def render_main(self):
        raise ValueError("drawing went wrong")


Z.Screen, Z.Keyboard = hz.Shot, hz.Kb
try:
    Z.main(Crashy)
    crashed = False
except ValueError:
    crashed = True
log = open(os.path.join(hz.HOME, ".cache", APP.APP_ID, APP.APP_ID + ".log")).read()
check("a crash is logged with its traceback", crashed and "CRASH" in log and "drawing went wrong" in log)

# -- a renamed app finds its old settings --------------------------------------------------------
if APP.OLD_IDS:
    import shutil
    shutil.rmtree(os.path.join(Z.CONFIG_HOME, APP.APP_ID), ignore_errors=True)
    old = os.path.join(Z.CONFIG_HOME, APP.OLD_IDS[0]); os.makedirs(old, exist_ok=True)
    json.dump({"screen_off": 600}, open(os.path.join(old, "settings.json"), "w"))
    renamed = hz.make(APP)
    check(f"settings from {APP.OLD_IDS[0]} carried over", renamed.s["screen_off"] == 600 and not os.path.exists(old))
    renamed.close()

# -- house rules -------------------------------------------------------------------------------
check("no text under 12px or off-screen", not hz.problems(), hz.problems()[:3])
check("no errors in background threads", not bg_errors, bg_errors)

failed = [n for n, ok in results if not ok]
print(f"\nPython {sys.version.split()[0]}: {len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
