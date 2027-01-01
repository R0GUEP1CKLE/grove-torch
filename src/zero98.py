"""Zero98: the shared base for CardputerZero apps in the Windows 98 look.

An app subclasses App, sets its names, and writes key_<view>() / render_<view>()
for its own screens (the main one is "main"). Everything else comes from here:

  - screen (framebuffer) and keyboard, with the device's own Sym-layer keymap
  - the window chrome, with the battery in the title bar (bolt when charging, red under 15%)
  - W theme (Auto / Light / Dark, shared by every app), T screen off now, O options,
    Ctrl+D the debug overlay (off, system page, app page), Esc back / quit
    (while the app is typing text, W, T and O need Ctrl, so they can be typed)
  - Options: the app's own, then low power mode, performance info, screen off after,
    debug overlay, save a diagnostic report, controls and help, theme
  - performance info (frames a second, draw time, late frames, plus the app's own dropouts)
  - low power mode (fewer frames, screen off sooner, a hook for less background work)
  - screen timeout, backlight off/on, the first key after dark only wakes
  - Gh0st: pause/resume, running behind other apps, one notice with action chips
  - MPRIS for media apps (Fn media keys and the lock screen)
  - a log in ~/.cache/<app>/, a diagnostic report in ~/Documents, crash reports
  - Groovy, the dancing Cardputer, as a cached sprite

Hooks an app may override are in the "hooks" section of App; none are required
except render_main (and key_main to do anything).
"""
import collections
import fcntl
import glob
import json
import os
import platform
import select
import signal
import struct
import sys
import time
import traceback

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dance            # noqa: E402
import keymap           # noqa: E402
import shell as SH      # noqa: E402
import win98 as w       # noqa: E402

W, H = w.W, w.H
HERE = os.path.dirname(os.path.abspath(__file__))
FB_PATHS = [os.environ.get("LV_LINUX_FBDEV_DEVICE"), os.environ.get("APPLAUNCH_LINUX_FBDEV_DEVICE"), "/dev/fb_lcd", "/dev/fb0"]
KBD_PATHS = [os.environ.get("LV_LINUX_KEYBOARD_DEVICE"), os.environ.get("APPLAUNCH_LINUX_KEYBOARD_DEVICE"),
             "/dev/input/cardputer-zero-internal"]
BACKLIGHT = "/sys/class/backlight/backlight/brightness"
POWER_SUPPLY = "/sys/class/power_supply"
THERMAL = "/sys/class/thermal/thermal_zone0/temp"
CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
CACHE_HOME = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
REPORT_DIR = os.path.expanduser("~/Documents")           # where Zero98 USB Files can reach it


def under_gh0st():
    return "GH0ST_SHELL_FD" in os.environ


# ------------------------------------------------------------------- keys
K = dict(ESC=1, BKSP=14, TAB=15, ENTER=28, KPENTER=96, SPACE=57, MINUS=12, EQUAL=13, DELETE=111,
         LCTRL=29, RCTRL=97, LALT=56, RALT=100, LSHIFT=42, RSHIFT=54,
         UP=103, DOWN=108, LEFT=105, RIGHT=106, NEXTSONG=163, PLAYPAUSE=164, PREVSONG=165)
L = dict(zip("abcdefghijklmnopqrstuvwxyz", [30, 48, 46, 32, 18, 33, 34, 35, 23, 36, 37, 38, 50,
                                            49, 24, 25, 16, 19, 31, 20, 22, 47, 17, 45, 21, 44]))
DIGIT = {2 + i: (i + 1) % 10 for i in range(10)}
# CardputerZero arrows are Fn+F/X/Z/C; the letters alone work too where nothing is typed.
UP, DOWN, LEFT, RIGHT = (K["UP"], L["f"]), (K["DOWN"], L["x"]), (K["LEFT"], L["z"]), (K["RIGHT"], L["c"])
ARROWS_ONLY = dict(UP=(K["UP"],), DOWN=(K["DOWN"],), LEFT=(K["LEFT"],), RIGHT=(K["RIGHT"],))   # for typing views
OK = (K["ENTER"], K["KPENTER"])
CTRL = (K["LCTRL"], K["RCTRL"])
SHIFT = (K["LSHIFT"], K["RSHIFT"])

SCREEN_OFF = [0, 15, 30, 60, 120, 300, 600]


def first_existing(paths):
    return next((p for p in paths if p and os.path.exists(p)), None)


def read_text(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return default


def migrate(old_ids, new_id):
    """A renamed app: move its old settings and cache folders to the new name, once.
    Nothing moves if the new folder already exists (it's been done, or the new app has run)."""
    moved = []
    for home in (CONFIG_HOME, CACHE_HOME):
        new = os.path.join(home, new_id)
        for old in old_ids:
            src = os.path.join(home, old)
            if os.path.isdir(src) and not os.path.exists(new):
                try:
                    os.rename(src, new)
                    moved.append(f"{src} -> {new}")
                except OSError:
                    pass
    return moved


def app_version():
    """VERSION beside main.py when installed, one folder up in the source tree."""
    for p in (os.path.join(HERE, "VERSION"), os.path.join(os.path.dirname(HERE), "VERSION")):
        v = read_text(p)
        if v:
            return v
    return "dev"


# ------------------------------------------------------------ the hardware
class Screen:
    """The LCD framebuffer, written as RGB565."""

    def __init__(self):
        self.path = first_existing(FB_PATHS)
        self.fb = open(self.path, "r+b", buffering=0)

    def show(self, img):
        a = np.asarray(img.convert("RGB"), dtype=np.uint16)
        px = ((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)
        self.fb.seek(0)
        self.fb.write(px.astype("<u2").tobytes())

    def close(self):
        try:
            self.show(Image.new("RGB", (W, H)))
        finally:
            self.fb.close()


class Keyboard:
    """Key events from the Cardputer's keyboard. Grabbed on the stock OS; under Gh0st the shell shares it."""
    EVENT = struct.Struct("llHHi")

    def __init__(self):
        self.fd, self.grabbed, self.path = None, False, None
        self.open()

    def open(self):
        if self.fd is not None:
            return
        self.path = first_existing(KBD_PATHS) or sorted(glob.glob("/dev/input/event*"))[0]
        self.fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)
        if not under_gh0st():
            try:
                fcntl.ioctl(self.fd, 0x40044590, 1)          # EVIOCGRAB
                self.grabbed = True
            except OSError:
                pass

    def read(self):
        if self.fd is None:
            return []
        try:
            data = os.read(self.fd, self.EVENT.size * 64)
        except BlockingIOError:
            return []
        out = []
        for i in range(0, len(data) - self.EVENT.size + 1, self.EVENT.size):
            _, _, typ, code, value = self.EVENT.unpack_from(data, i)
            if typ == 1:                                      # EV_KEY: 1 down, 0 up, 2 repeat
                out.append((code, value))
        return out

    def close(self):
        if self.fd is None:
            return
        if self.grabbed:
            try:
                fcntl.ioctl(self.fd, 0x40044590, 0)
            except OSError:
                pass
        os.close(self.fd)
        self.fd, self.grabbed = None, False


class TextEntry:
    """A one-line text field: Shift for one capital (tap Shift alone to latch it), OK done, Esc cancel."""

    def __init__(self, prompt, text="", limit=28, secret=False, suggestions=None, allow_empty=True):
        self.prompt, self.text, self.fresh = prompt, text, bool(text)
        self.shift = self.latch = self.used = False
        self.limit, self.secret, self.allow_empty = limit, secret, allow_empty
        self.suggestions, self.si = list(suggestions or []), 0

    def key(self, code, value):
        if code in SHIFT:
            if value == 1:
                self.shift, self.used = True, False
            elif value == 0:
                self.latch, self.shift = self.shift and not self.used, False
            return None
        if value == 0:
            return None
        if code in OK:
            return "done" if (self.allow_empty or self.text.strip()) else None
        if code == K["ESC"]:
            return "cancel"
        if code == K["TAB"] and self.suggestions:          # Tab: the next suggestion
            self.si = (self.si + 1) % len(self.suggestions)
            self.text, self.fresh = self.suggestions[self.si], True
        elif code == K["BKSP"]:
            self.text = "" if self.fresh else self.text[:-1]
            self.fresh = False
        elif keymap.char(code) is not None and len(self.text) < self.limit:
            ch = keymap.char(code, self.shift or self.latch)
            self.text = ch if self.fresh else self.text + ch
            self.fresh, self.latch, self.used = False, False, True
        return None

    def draw(self, d, title="Enter text"):
        """A small dialog above the status bar."""
        box = (20, 40, W - 21, 112)
        d.rectangle((box[0] + 2, box[1] + 2, box[2] + 2, box[3] + 2), fill=w.T["shadow"])
        d.rectangle(box, fill=w.T["face"])
        w.bevel(d, box, "raised")
        a, b = w.T["title_a"], w.T["title_b"]
        for x in range(box[0] + 3, box[2] - 2):
            k = (x - box[0]) / (box[2] - box[0])
            d.line((x, box[1] + 3, x, box[1] + 17), fill=tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3)))
        w.text(d, box[0] + 6, box[1] + 4, w.fit(d, title, w.BOLD, box[2] - box[0] - 12), "title_text", w.BOLD)
        w.text(d, box[0] + 8, box[1] + 24, w.fit(d, self.prompt, w.FONT, box[2] - box[0] - 16))
        f = (box[0] + 8, box[1] + 42, box[2] - 8, box[1] + 60)
        w.field(d, f)
        shown = ("\u2022" * len(self.text)) if self.secret else self.text
        cap = "\u21e7" if (self.shift or self.latch) else ""
        w.text(d, f[0] + 4, f[1] + 3, w.fit(d, shown + "_", w.FONT, f[2] - f[0] - 20))
        if cap:
            w.text(d, f[2] - 14, f[1] + 3, cap, "info")


class Battery:
    """Charge and charging state from the fuel gauge, read at most every 30 s."""

    def __init__(self, root=None):
        self.root, self._v, self._t = root, None, -1e9

    def _dir(self):
        for d in sorted(glob.glob(os.path.join(self.root or POWER_SUPPLY, "*"))):
            if read_text(os.path.join(d, "type")) == "Battery":
                return d
        return None

    def read(self, now=None):
        now = time.monotonic() if now is None else now
        if now - self._t < 30 and self._v is not None:
            return self._v
        self._t = now
        d, v = self._dir(), None
        if d:
            try:
                pct = max(0, min(100, int(read_text(os.path.join(d, "capacity"), ""))))
                v = (pct, (read_text(os.path.join(d, "status"), "") or "").lower() in ("charging", "full"))
            except ValueError:
                v = None
        self._v = v
        return v

    def raw(self):
        """Every readable value in the battery's folder, for the report and the overlay."""
        d = self._dir()
        if not d:
            return {}
        out = {"_dir": d}
        for p in sorted(glob.glob(os.path.join(d, "*"))):
            if os.path.isfile(p) and not os.path.basename(p).startswith("uevent"):
                v = read_text(p)
                if v is not None and len(v) < 80:
                    out[os.path.basename(p)] = v
        return out


class Perf:
    """Frames a second, draw time (smoothed and worst), late frames, plus the app's own dropouts."""

    def __init__(self):
        self.fps, self.ms, self.worst = 0.0, 0.0, 0.0
        self.late, self.late_at = 0, -1e9
        self._frames, self._t, self._worst_now, self._last = 0, time.monotonic(), 0.0, None

    def frame(self, t0, t1, target_fps, animated):
        ms = (t1 - t0) * 1000
        self.ms = self.ms * 0.8 + ms * 0.2
        self._worst_now = max(self._worst_now, ms)
        if animated and self._last is not None and t1 - self._last > 2.0 / target_fps:
            self.late, self.late_at = self.late + 1, t1
        self._last = t1 if animated else None
        self._frames += 1
        if t1 - self._t >= 1:
            self.fps, self.worst = self._frames / (t1 - self._t), self._worst_now
            self._frames, self._t, self._worst_now = 0, t1, 0.0

    def label(self, drops=None):
        s = f"{self.fps:.0f}fps {self.ms:.0f}ms L{self.late}"
        return s + (f" d{drops}" if drops is not None else "")

    def bad(self, drops_recent=False):
        return drops_recent or time.monotonic() - self.late_at < 5


class Log:
    """~/.cache/<app>/<app>.log (kept under 256 KB, one old copy), and the last lines in memory."""

    def __init__(self, app_id):
        self.path = os.path.join(CACHE_HOME, app_id, app_id + ".log")
        self.recent = collections.deque(maxlen=200)

    def __call__(self, msg):
        line = time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg)
        self.recent.append(line)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            if os.path.exists(self.path) and os.path.getsize(self.path) > 256 * 1024:
                os.replace(self.path, self.path + ".1")
            with open(self.path, "a") as f:
                f.write(line + "\n")
        except OSError:
            pass


class Option:
    """One row in Options. value() is the text on the right; change(step) runs on Z/C (-1/+1) or OK (+1)."""

    def __init__(self, key, label, value, change, tip=""):
        self.key, self.label, self.value, self.change, self.tip = key, label, value, change, tip


def on_off(v):
    return "On" if v else "Off"


SECRET_WORDS = ("token", "password", "passwd", "secret", "auth", "apikey", "api_key", "cookie")


def redact(obj):
    """Settings for a report, with anything that looks like a credential blanked."""
    if isinstance(obj, dict):
        return {k: ("<hidden>" if any(s in str(k).lower() for s in SECRET_WORDS) else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    return obj


def draw_overlay(img, title, lines):
    """The debug overlay: a dark box over the window's client area, green title, readings below."""
    top, bottom = w.CLIENT_TOP, H - 4
    rows = min(len(lines), (bottom - top - 18) // 13)
    box = (4, top, W - 5, top + 18 + rows * 13)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(ov).rectangle(box, fill=(0, 0, 0, 235), outline=(80, 255, 120, 255))
    img.paste(Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB"))
    d = ImageDraw.Draw(img)
    w.text(d, box[0] + 4, box[1] + 2, title + "  (Ctrl+D next)", (80, 255, 120), w.BOLD)
    for i, line in enumerate(lines[:rows]):
        w.text(d, box[0] + 4, box[1] + 17 + i * 13, w.fit(d, str(line), w.FONT, box[2] - box[0] - 8), (230, 230, 230))


def system_report(screen, kb, shell, battery=None):
    """The device half of a diagnostic report, as lines: usable by apps not built on App too."""
    out = []

    def sec(title):
        out.append("")
        out.append(f"== {title} ==")

    sec("system")
    u = platform.uname()
    osr = {}
    for line in (read_text("/etc/os-release") or "").splitlines():
        k, _, v = line.partition("=")
        osr[k] = v.strip('"')
    t = read_text(THERMAL)
    mem = {}
    for line in (read_text("/proc/meminfo") or "").splitlines():
        k, _, v = line.partition(":")
        mem[k] = v.strip()
    out += [f"os: {osr.get('PRETTY_NAME', '?')}", f"kernel: {u.release} {u.machine}",
            f"model: {read_text('/proc/device-tree/model', '?').rstrip(chr(0))}",
            f"python: {sys.version.split()[0]}  numpy {np.__version__}  pillow {Image.__version__}",
            f"shell: {'Gh0st (linked)' if shell.fileno() is not None else ('Gh0st' if under_gh0st() else 'stock OS')}",
            f"uptime: {read_text('/proc/uptime', '? ').split()[0]} s",
            f"cpu temp: {int(t) / 1000 if t and t.lstrip('-').isdigit() else '?'} C",
            f"memory available: {mem.get('MemAvailable', '?')}", f"load: {read_text('/proc/loadavg', '?')}"]
    sec("environment")
    for k in sorted(os.environ):
        if k.startswith(("GH0ST_", "APPLAUNCH_", "LV_", "XDG_", "PULSE_", "PIPEWIRE_", "DBUS_SESSION", "LANG", "LC_")):
            out.append(f"{k}={os.environ[k]}")
    sec("screen and keyboard")
    out.append(f"framebuffer: {getattr(screen, 'path', '?')}")
    for fb in sorted(glob.glob("/sys/class/graphics/fb*")):
        out.append(f"  {os.path.basename(fb)}: {read_text(fb + '/name', '?')} {read_text(fb + '/virtual_size', '?')} "
                   f"{read_text(fb + '/bits_per_pixel', '?')} bpp")
    kp = getattr(kb, "path", None)
    out.append(f"keyboard: {kp}  grabbed={getattr(kb, 'grabbed', '?')}")
    if kp:
        ev = os.path.basename(os.path.realpath(kp))
        out.append(f"  name: {read_text(f'/sys/class/input/{ev}/device/name', '?')}")
    mp = os.environ.get("APPLAUNCH_LINUX_KEYBOARD_MAP") or keymap.MAP_PATH
    out.append(f"keymap: {mp} ({'found' if os.path.exists(mp) else 'missing: stock table'}), "
               f"{len(keymap.SYM)} symbols, {'stock' if keymap.SYM == keymap.SYM_DEFAULT else 'custom'}")
    out.append(f"backlight: {read_text(BACKLIGHT, '?')} of "
               f"{read_text(os.path.join(os.path.dirname(BACKLIGHT), 'max_brightness'), '?')}")
    sec("battery")
    raw = (battery or Battery()).raw()
    out += [f"{k}: {v}" for k, v in raw.items()] or ["no battery found"]
    sec("buses (for add-on hardware)")
    for pat in ("/dev/spidev*", "/dev/i2c-*", "/dev/gpiochip*", "/dev/ttyS*", "/dev/ttyAMA*", "/dev/ttyUSB*", "/dev/ttyACM*"):
        found = sorted(glob.glob(pat))
        out.append(f"{pat}: {' '.join(found) if found else '-'}")
    for name in ("grove_fun", "grove_5v_out"):
        v = read_text(f"/sys/class/leds/{name}/brightness")
        if v is not None:
            out.append(f"{name}: {v}")
    return out


# ----------------------------------------------------------------- the app
class App:
    APP_ID = "zero98-app"          # the package name: zero98-<app>
    OLD_IDS = ()                   # names the app had before: their settings and cache move over once
    NAME = "Zero98 App"            # the title bar and the Store
    DEFAULTS = {}                  # the app's own settings, merged over the base ones
    BACKGROUND = False             # keeps running behind other apps (also set X-Gh0st-Background in app.env)
    CONFIRM_QUIT = False           # ask before Esc quits from the main view
    MPRIS = None                   # media apps: dict(name="zero98radio", mime_types=[...])
    HELP = []                      # the app's rows for Controls and help: (key, what) or (heading, None)
    FPS, FPS_LOW, IDLE_FPS, IDLE_FPS_LOW = 15, 6, 2, 1
    LOW_POWER_SCREEN_OFF = 15
    HEARTBEAT = 0                  # seconds between ticks behind other apps (0: the idle rate)
    ARGV = []                      # command-line arguments, set by main()
    RELEASES = ()                  # views whose key_<view> also gets key releases (value 0), e.g. hold-to-scan

    BASE_DEFAULTS = {"screen_off": 60, "perf": False, "low_power": False, "debug": 0}
    BASE_HELP = [("General", None), ("O", "Options"), ("W", "Theme: Auto, Light, Dark"),
                 ("T", "Screen off now (any key wakes it)"), ("Ctrl+D", "Debug overlay: system, app, off"),
                 ("Esc", "Back, or quit")]

    def __init__(self, screen, kb, shell, now=time.monotonic):
        self.screen, self.kb, self.shell, self.now = screen, kb, shell, now
        SH.APP = self.APP_ID
        moved = migrate(self.OLD_IDS, self.APP_ID) if self.OLD_IDS else []
        self.version = app_version()
        self.config = os.path.join(CONFIG_HOME, self.APP_ID, "settings.json")
        self.log = Log(self.APP_ID)
        self.battery, self.perf = Battery(), Perf()
        self.s = self.load_settings()
        self._saved_json = json.dumps(self.s, sort_keys=True)
        self.view, self.back_view = "main", "main"
        self.opt_sel, self.help_top = 0, 0
        self.entry, self.entry_done, self.entry_title = None, None, ""
        self.ask, self.confirm_quit = None, False
        self.tip, self.tip_tone, self.tip_until = "", "info", 0.0
        self.down, self.last_key = set(), None
        self.last_input = self.now()
        self.dark, self.saved_bright = False, None
        self.behind = False                               # Gh0st has another app in front
        self._notice_up = False
        self._status_lines = 1
        self.chrome_cache = {}
        self._groovy_cache, self._groovy_i, self._groovy_t = {}, 0, 0.0
        self._slow, self._slow_t = {}, -1e9
        self.last_save = self.now()
        self.mpris = None
        self._dirty = False
        for m in moved:
            self.log(f"moved {m}")
        self.log(f"--- {self.NAME} {self.version} started ({'Gh0st' if under_gh0st() else 'stock OS'}), "
                 f"Python {platform.python_version()}")
        self.setup()

    # ==================================================================== hooks
    def setup(self):
        """After the base is ready: load the app's state."""

    def animated(self):
        """True while something on the main screen moves (the frame rate goes up)."""
        return False

    def on_tick(self, now):
        """Every loop, in front or behind (behind: at the idle rate)."""

    def app_options(self):
        """The app's own rows for Options, listed above the standard ones."""
        return []

    def on_power(self, low):
        """Low power mode changed: do less background work."""

    def on_background(self, behind):
        """Another app came to the front (True) or this one came back (False)."""

    def background_notice(self):
        """While behind: None, or (title, body, [(action, label), ...], tone) to post once."""
        return None

    def on_notice_action(self, action, tag="now"):
        """A chip on one of this app's notices was pressed (tag: the notice's tag)."""

    def wait_fds(self):
        """File descriptors of the app's own devices: the loop wakes as soon as one is readable."""
        return []

    def keep_awake(self):
        """True while the screen must not time out (a bedside clock, a running timer on show)."""
        return False

    def perf_drops(self):
        """The app's own dropouts for performance info (audio underruns, lost packets), or None."""
        return None

    def status_right(self):
        """The status bar's right panel: (text or None, tone or None)."""
        return None, None

    def diag_lines(self):
        """Extra lines for the diagnostic report (the app's hardware, state, recent errors)."""
        return []

    def debug_lines(self):
        """Lines for the debug overlay's app page."""
        return ["(this app adds no debug lines)"]

    def mpris_state(self):
        """Media apps: {"status": "Playing"|"Paused"|"Stopped", "title", "artist", "album", "length",
        "position", "track", "has_queue"}."""
        return {"status": "Stopped"}

    def on_mpris(self, cmd):
        """Media apps: ("toggle",) ("play",) ("pause",) ("stop",) ("next",) ("previous",) ("seek", s) ("seek_to", s)."""

    def on_close(self):
        """Before quitting: stop threads, release hardware."""

    def quit_lines(self):
        """What the quit question says (CONFIRM_QUIT)."""
        extra = ["Fn+Tab keeps it running behind."] if (self.BACKGROUND and under_gh0st()) else []
        return [f"Quit {self.NAME}?"] + extra

    @property
    def typing(self):
        """True while the view takes typed text: W, T and O then need Ctrl."""
        return self.entry is not None

    @property
    def grabbing(self):
        """True while the view takes every key as data (capturing a key combo): no shortcuts at all,
        not even Ctrl+D. Only waking the screen still happens first."""
        return False

    def redraw(self):
        """Draw again as soon as the loop comes round (after a change the app noticed itself)."""
        self._dirty = True

    # ================================================================ settings
    def load_settings(self):
        defaults = dict(self.BASE_DEFAULTS, **self.DEFAULTS)
        s = json.loads(json.dumps(defaults))
        try:
            with open(self.config) as f:
                s.update({k: v for k, v in json.load(f).items() if k in defaults or k.startswith("_")})
        except (OSError, ValueError):
            pass
        return s

    def save(self):
        """Write settings if they changed (the flash is spared the rest)."""
        data = json.dumps(self.s, sort_keys=True)
        if data == self._saved_json:
            return
        try:
            os.makedirs(os.path.dirname(self.config), exist_ok=True)
            with open(self.config + ".tmp", "w") as f:
                f.write(data)
            os.replace(self.config + ".tmp", self.config)
            self._saved_json = data
        except OSError as e:
            self.log(f"couldn't save settings: {e}")

    def say(self, msg, tone="info", secs=2.5):
        self.tip, self.tip_tone, self.tip_until = msg, tone, self.now() + secs

    # ================================================================== drawing
    def chrome(self, title=None):
        """A fresh window (from the cache) with the title and battery; returns (img, draw)."""
        batt = self.battery.read()
        key = (title or self.NAME, w.T.dark, batt)
        if key not in self.chrome_cache:
            if len(self.chrome_cache) > 12:
                self.chrome_cache.clear()
            self.chrome_cache[key], _ = w.window(title or self.NAME, battery=batt)
        img = self.chrome_cache[key].copy()
        return img, ImageDraw.Draw(img)

    def status(self, d, hints):
        """The status bar: key hints on the left, performance info or the app's panel on the right."""
        lines = [hints] if isinstance(hints, str) else hints
        self._status_lines = len(lines)
        if self.s["perf"]:
            drops = self.perf_drops()
            w.statusbar(d, lines, self.perf.label(drops), "error" if self.perf.bad(bool(drops)) else "ok")
        else:
            right, tone = self.status_right()
            w.statusbar(d, lines, right, tone)

    def groovy(self, scale=2, dancing=True, sticker=False, step=0.2):
        """Groovy's current frame (RGBA), each pose drawn once per theme and size."""
        now = self.now()
        if dancing and now - self._groovy_t >= step:
            self._groovy_i, self._groovy_t = (self._groovy_i + 1) % len(dance.POSES), now
        pose = dance.POSES[self._groovy_i] if dancing else "pump_a"
        key = (pose, w.T.dark, scale, sticker)
        fr = self._groovy_cache.get(key)
        if fr is None:
            fr = dance.frame(pose, w.T.dark)
            if sticker:
                fr = dance.sticker(fr)
            fr = self._groovy_cache[key] = fr.resize((fr.width * scale, fr.height * scale), Image.NEAREST)
        return fr

    def render(self):
        if self.ask:
            img, _ = w.dialog(self.NAME, "question", self.ask[0], ["OK  Yes", "Any key  No"], 0)
            return img
        if self.confirm_quit:
            img, _ = w.dialog(self.NAME, "warning", self.quit_lines(), ["Esc  Quit", "Any key  Stay"], 1)
            return img
        self._status_lines = 1
        img = getattr(self, "render_" + self.view)()
        d = ImageDraw.Draw(img)
        if self.entry is not None:
            self.entry.draw(d, self.entry_title or self.NAME)
        elif self.tip and self.now() < self.tip_until:
            w.tooltip(d, self.tip, self.tip_tone, self._status_lines)
        if self.s["debug"]:
            self.draw_debug(img)
        return img

    # ----------------------------------------------------------- debug overlay
    def slow_facts(self):
        """Things worth showing that cost a file read: read at most every 2 s."""
        now = time.monotonic()
        if now - self._slow_t >= 2:
            self._slow_t = now
            t = read_text(THERMAL)
            mem = {}
            for line in (read_text("/proc/meminfo") or "").splitlines():
                k, _, v = line.partition(":")
                mem[k] = v.strip()
            self._slow = {"cpu_c": (int(t) / 1000) if t and t.lstrip("-").isdigit() else None,
                          "mem_avail": mem.get("MemAvailable", "?"), "load": read_text("/proc/loadavg", "?").split()[:3],
                          "backlight": read_text(BACKLIGHT, "?"), "batt": self.battery.raw()}
        return self._slow

    def debug_system_lines(self):
        f = self.slow_facts()
        b = f["batt"]
        lk = self.last_key
        lines = [f"{self.perf.fps:.1f}fps  draw {self.perf.ms:.1f}ms  worst {self.perf.worst:.0f}ms  late {self.perf.late}",
                 f"view {self.view}  {'behind' if self.behind else 'front'}  {'low power' if self.s['low_power'] else 'normal'}",
                 f"battery {b.get('capacity', '?')}% {b.get('status', '?')}  " +
                 (f"{int(b['voltage_now']) / 1e6:.2f} V" if b.get("voltage_now", "").isdigit() else ""),
                 f"CPU {f['cpu_c']:.1f}\u00b0C" if f["cpu_c"] is not None else "CPU temp ?",
                 f"free {f['mem_avail']}  load {' '.join(f['load'])}",
                 f"backlight {f['backlight']}  theme {w.T.mode}{' dark' if w.T.dark else ''}",
                 f"last key {lk[0]} = {lk[1]!r}" if lk else "last key: none yet",
                 "down " + (" ".join(str(c) for c in sorted(self.down)) or "-")]
        return lines

    def draw_debug(self, img):
        page = self.s["debug"]
        lines = self.debug_system_lines() if page == 1 else list(self.debug_lines())
        draw_overlay(img, "Debug: system" if page == 1 else "Debug: " + self.NAME, lines)

    # ================================================================ screen
    def screen_off(self):
        if self.dark:
            return
        self.dark = True
        try:
            with open(BACKLIGHT) as f:
                self.saved_bright = int(f.read().strip())
            with open(BACKLIGHT, "w") as f:
                f.write("0")
        except (OSError, ValueError):
            self.saved_bright = None
            self.screen.show(Image.new("RGB", (W, H)))     # can't dim: show black instead
            self.shell.awake(False)

    def wake(self):
        if not self.dark:
            return
        self.dark = False
        if self.saved_bright:
            try:
                with open(BACKLIGHT, "w") as f:
                    f.write(str(self.saved_bright))
            except OSError:
                pass
        self.shell.awake(True)
        self.chrome_cache.clear()

    def apply_power(self, announce=True):
        """Low power mode: fewer frames, the screen off sooner, and the app's on_power hook."""
        low = self.s["low_power"]
        so = self.s["screen_off"]
        if low and (not so or so > self.LOW_POWER_SCREEN_OFF):
            self.s["_screen_off_before"], self.s["screen_off"] = so, self.LOW_POWER_SCREEN_OFF
        elif not low and "_screen_off_before" in self.s:
            self.s["screen_off"] = self.s.pop("_screen_off_before")
        self.on_power(low)
        if announce:
            self.say("Low power mode on" if low else "Low power mode off", "ok")

    def target_fps(self):
        visible = not self.dark and not self.behind
        low = self.s["low_power"]
        if visible and self.animated():
            return self.FPS_LOW if low else self.FPS
        if self.behind and self.HEARTBEAT:
            return 1 / self.HEARTBEAT
        return self.IDLE_FPS_LOW if low else self.IDLE_FPS

    # ================================================================== Gh0st
    def post_notice(self):
        """One notice while behind, never re-posted (every post pops up with a sound)."""
        if not self.behind or self._notice_up:
            return
        n = self.background_notice()
        if n:
            title, body, actions, tone = (tuple(n) + ("info",))[:4]
            self._notice_up = SH.post_notice("now", title, body, actions, tone)

    def remove_notice(self):
        if self._notice_up:
            SH.remove_notice("now")
            self._notice_up = False

    def on_shell(self, msg):
        verb = msg[0]
        if verb == "pause":
            self.behind = True
            self.wake()
            self.kb.close()
            self.down.clear()
            self.shell.send("paused")
            self.on_background(True)
            self.post_notice()
        elif verb == "resume":
            self.behind = False
            self.remove_notice()
            self.kb.open()
            self.last_input = self.now()
            self.shell.awake(True)
            self.chrome_cache.clear()
            self.on_background(False)
        elif verb == "action" and len(msg) >= 3:
            self.on_notice_action(msg[2], msg[1])
            self.redraw()

    def start_mpris(self):
        if not self.MPRIS:
            return
        import mpris98
        m = self.MPRIS
        self.mpris = mpris98.Mpris(self.mpris_state, m.get("name", self.APP_ID), m.get("identity", self.NAME),
                                   m.get("mime_types", ()))
        self.log("MPRIS: " + ("on the session bus" if self.mpris.ok else f"not available ({self.mpris.error})"))

    def mpris_tick(self):
        if not self.mpris or not self.mpris.ok:
            return
        while True:
            try:
                cmd = self.mpris.commands.get_nowait()
            except Exception:                                 # noqa: BLE001 - queue.Empty
                break
            self.on_mpris(cmd)
        self.mpris.changed()

    # =================================================================== keys
    def ctrl(self):
        return any(m in self.down for m in CTRL)

    def handle(self, code, value):
        """One key event. False to quit."""
        if value == 1:
            self.down.add(code)
        elif value == 0:
            self.down.discard(code)
        if value == 1:
            self.last_input = self.now()
            self.last_key = (code, keymap.char(code))
            if self.dark:                                     # the first key only wakes the screen
                self.wake()
                return True
        if self.grabbing and not self.ask and not self.confirm_quit:
            return getattr(self, "key_" + self.view)(code, value)
        if self.ask:
            if value == 1:
                lines, yes = self.ask
                self.ask = None
                if code in OK or code == L["y"]:
                    yes()
            return True
        if self.confirm_quit:
            if value == 1:
                self.confirm_quit = False
                if code == K["ESC"]:
                    return False
            return True
        if value == 1 and code == L["d"] and self.ctrl():
            self.s["debug"] = (self.s["debug"] + 1) % 3
            self.save()
            return True
        if value == 1 and self.typing and self.ctrl() and self.global_key(code):
            return True                                       # Ctrl+W/T/O while typing
        if self.entry is not None:
            r = self.entry.key(code, value)
            if r:
                entry, done = self.entry, self.entry_done
                self.entry = self.entry_done = None
                if done:
                    done(r == "done", entry.text)
            return True
        if value == 0 and self.view not in self.RELEASES:
            return True                                       # presses (1) and repeats (2) only
        if value == 1 and self.global_key(code):
            return True
        return getattr(self, "key_" + self.view)(code, value)

    def global_key(self, code):
        """W, T, O: plain keys, or with Ctrl while the app is typing."""
        if self.typing and not self.ctrl():
            return False
        if code == L["w"]:
            self.say(w.T.cycle()); self.chrome_cache.clear(); self._groovy_cache.clear(); return True
        if code == L["t"]:
            self.screen_off(); return True
        if code == L["o"] and self.view not in ("options", "help"):
            self.back_view, self.view = self.view, "options"
            return True
        return False

    def start_entry(self, prompt, done, text="", title="", limit=28, secret=False, suggestions=None, allow_empty=True):
        """Ask for a line of text; done(ok, text) runs when it's finished or cancelled."""
        self.entry = TextEntry(prompt, text, limit, secret, suggestions, allow_empty)
        self.entry_done, self.entry_title = done, title

    def confirm(self, lines, yes):
        """A yes/no question; yes() runs on OK or Y."""
        self.ask = (lines, yes)

    def key_main(self, code, value):
        if value == 1 and code == K["ESC"]:
            if self.CONFIRM_QUIT:
                self.confirm_quit = True
                return True
            return False
        return True

    # ================================================================ options
    def base_options(self):
        s = self.s

        def toggle(key, then=None):
            def change(step):
                s[key] = not s[key]
                if then:
                    then()
            return change

        def screen_off(step):
            i = SCREEN_OFF.index(s["screen_off"]) if s["screen_off"] in SCREEN_OFF else 3
            s["screen_off"] = SCREEN_OFF[(i + step) % len(SCREEN_OFF)]
            s.pop("_screen_off_before", None)                 # a choice made in low power mode sticks

        def so_text():
            so = s["screen_off"]
            return "Never" if not so else (f"{so} s" if so < 60 else f"{so // 60} min")

        def debug(step):
            s["debug"] = (s["debug"] + step) % 3

        def theme(step):
            self.say(w.T.cycle()); self.chrome_cache.clear(); self._groovy_cache.clear()

        def report(step):
            path = self.write_report()
            self.say("Saved " + path.replace(os.path.expanduser("~"), "~") if path else "Couldn't save the report",
                     "ok" if path else "error", 5)

        def help_(step):
            self.view, self.help_top = "help", 0

        return [
            Option("low_power", "Low power mode", lambda: on_off(s["low_power"]), toggle("low_power", self.apply_power),
                   f"Fewer frames, screen off at {self.LOW_POWER_SCREEN_OFF} s, less work."),
            Option("perf", "Performance info", lambda: on_off(s["perf"]), toggle("perf"),
                   "Frames a second, draw time, late frames."),
            Option("screen_off", "Screen off after", so_text, screen_off, "Any key wakes it. T turns it off now."),
            Option("debug", "Debug overlay", lambda: ["Off", "System", "App"][s["debug"]], debug,
                   "Live readings over the screen. Ctrl+D anywhere."),
            Option("report", "Save diagnostic report (OK)", lambda: "", report,
                   "A text file in Documents to share."),
            Option("help", "Controls and help (OK)", lambda: "", help_, "Every key, screen by screen."),
            Option("theme", "Theme", lambda: w.T.mode.capitalize(), theme, "Shared with your other Win98 apps."),
        ]

    def options(self):
        return list(self.app_options()) + self.base_options()

    def key_options(self, code, value):
        opts = self.options()
        n = len(opts)
        if code in UP:
            self.opt_sel = (self.opt_sel - 1) % n; return True
        if code in DOWN:
            self.opt_sel = (self.opt_sel + 1) % n; return True
        if value != 1:
            return True
        if code in LEFT + RIGHT + OK:
            opts[min(self.opt_sel, n - 1)].change(-1 if code in LEFT else 1)
            self.save()
        elif code in (K["ESC"], K["BKSP"]):
            self.view = self.back_view if self.back_view not in ("options", "help") else "main"
        return True

    def render_options(self):
        img, d = self.chrome(self.NAME + " - Options")
        opts = self.options()
        self.opt_sel = min(self.opt_sel, len(opts) - 1)
        rows = [(o.label, o.value(), True) for o in opts]
        w.listview(d, (6, w.CLIENT_TOP + 1, 313, w.client_bottom(2) - 2), rows, self.opt_sel)
        self.status(d, [opts[self.opt_sel].tip, "F/X pick  Z/C change  Esc back"])
        return img

    # =================================================================== help
    def help_rows(self):
        return list(self.HELP) + self.BASE_HELP

    def key_help(self, code, value):
        rows = len(self.help_rows())
        if code in UP:
            self.help_top = max(0, self.help_top - 1)
        elif code in DOWN:
            self.help_top = min(max(0, rows - 7), self.help_top + 1)
        elif value == 1 and code in (K["ESC"], K["BKSP"]) + OK:
            self.view = "options"
        return True

    def render_help(self):
        img, d = self.chrome(self.NAME + " - Controls")
        top, bottom = w.CLIENT_TOP + 1, w.client_bottom(1) - 2
        w.field(d, (6, top, 313, bottom), "window")
        rows = self.help_rows()
        count = (bottom - top - 4) // 15
        for i, (k, what) in enumerate(rows[self.help_top:self.help_top + count]):
            y = top + 3 + i * 15
            if what is None:
                w.text(d, 12, y, k, "info", w.BOLD)
            else:
                w.text(d, 14, y, k, "text", w.BOLD)
                w.text(d, 86, y, w.fit(d, what, w.FONT, 222), "text")
        more = self.help_top + count < len(rows)
        w.statusbar(d, "F/X scroll  Esc back", "more \u25bc" if more else "end")
        return img

    # ============================================================ diagnostics
    def report_text(self):
        """The diagnostic report: what's needed to understand a problem from afar, no credentials."""
        out = [f"{self.NAME} {self.version} ({self.APP_ID}) diagnostic report",
               time.strftime("written %Y-%m-%d %H:%M:%S %Z")]
        out += system_report(self.screen, self.kb, self.shell, self.battery)

        def sec(title):
            out.append("")
            out.append(f"== {title} ==")

        sec("app")
        out += [f"view: {self.view}  behind: {self.behind}  screen dark: {self.dark}",
                f"theme: {w.T.mode} ({'dark' if w.T.dark else 'light'})",
                f"performance: {self.perf.label(self.perf_drops())}  worst {self.perf.worst:.0f} ms",
                f"mpris: {('on' if self.mpris.ok else 'off: ' + str(self.mpris.error)) if self.mpris else 'not used'}",
                "settings: " + json.dumps(redact(self.s), sort_keys=True)]
        try:
            extra = list(self.diag_lines())
        except Exception as e:                                # noqa: BLE001 - the report must still be written
            extra = [f"diag_lines failed: {type(e).__name__}: {e}"]
        if extra:
            sec(self.NAME)
            out += [str(x) for x in extra]
        sec(f"recent log ({self.log.path})")
        out += list(self.log.recent)[-60:]
        return "\n".join(out) + "\n"

    def write_report(self):
        """Save the report to ~/Documents (or the cache folder). Returns its path, or None."""
        name = f"{self.APP_ID}-report-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        text = self.report_text()
        for d in (REPORT_DIR, os.path.dirname(self.log.path)):
            try:
                os.makedirs(d, exist_ok=True)
                path, n = os.path.join(d, name), 1
                while os.path.exists(path):                   # two in one second: don't overwrite
                    n += 1
                    path = os.path.join(d, name[:-4] + f"-{n}.txt")
                with open(path, "w") as f:
                    f.write(text)
                self.log(f"diagnostic report: {path}")
                return path
            except OSError:
                continue
        return None

    # ================================================================== loop
    def tick(self):
        now = self.now()
        self.mpris_tick()
        self.on_tick(now)
        if self.behind:
            self.post_notice()                                # the app may only now have something to say
        so = self.s["screen_off"]
        if self.keep_awake():
            self.last_input = now
        elif so and not self.dark and not self.behind and now - self.last_input > so:
            self.screen_off()
        if now - self.last_save > 15:
            self.last_save = now
            self.save()

    def run(self):
        self.shell.awake(True)
        self.apply_power(announce=False)
        last_frame = 0.0
        while True:
            fps = self.target_fps()
            fds = [fd for fd in [getattr(self.kb, "fd", None), self.shell.fileno()] + list(self.wait_fds())
                   if fd is not None]
            select.select(fds, [], [], max(0.0, 1 / fps - (time.monotonic() - last_frame)))
            dirty = False
            for msg in self.shell.messages():
                self.on_shell(msg)
                dirty = True
            for code, value in self.kb.read():
                if not self.handle(code, value):
                    return
                dirty = True                                  # show a key's effect now, not on the next tick
            self.tick()
            if self._dirty:
                self._dirty, dirty = False, True
            if w.T.refresh():
                self.chrome_cache.clear()
                self._groovy_cache.clear()
                dirty = True
            visible = not self.dark and not self.behind
            if not visible:
                last_frame = time.monotonic()                 # pace the loop while nothing is drawn
                continue
            if dirty or time.monotonic() - last_frame >= 1 / fps - 0.005:
                t0 = time.monotonic()
                self.screen.show(self.render())
                t1 = time.monotonic()
                self.perf.frame(t0, t1, fps, self.animated())
                last_frame = t1

    def close(self):
        try:
            self.on_close()
        finally:
            self.save()
            self.wake()
            SH.remove_notice("now")                           # whatever state we're in, leave nothing behind


def main(app_class, argv=None):
    """Run an App subclass on the device. Crashes are logged with their traceback."""
    app_class.ARGV = list(argv or [])
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: sys.exit(0))
    shell = SH.Shell()
    screen, kb = Screen(), Keyboard()
    app = None
    try:
        app = app_class(screen, kb, shell)
        app.start_mpris()
        app.run()
    except SystemExit:
        raise
    except BaseException:
        tb = traceback.format_exc()
        log = app.log if app else Log(app_class.APP_ID)
        log("CRASH\n" + tb)
        if app:
            app.write_report()                                # the traceback is in its log section
        raise
    finally:
        try:
            if app:
                app.close()
        finally:
            shell.awake(False)
            kb.close()
            screen.close()
