"""Stand-ins for the CardputerZero, so a Zero98 app runs headless on any computer.

Import this first: it points HOME at a temporary folder and builds a fake sysfs
(battery, backlight, CPU temperature) there, then imports the app's modules.

    import harness as hz
    app = hz.make(main.MyApp)
    hz.key(app, hz.L["o"]); img = hz.frame(app)
"""
import os
import sys
import tempfile
import time

HOME = tempfile.mkdtemp(prefix="zero98-test-")
os.environ["HOME"] = HOME
for v in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "GH0ST_SHELL_FD"):
    os.environ.pop(v, None)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import textcheck                      # noqa: E402,F401 - flags text under 12px or off-screen
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import shell as SH                    # noqa: E402
import win98 as w                     # noqa: E402
import zero98 as Z                    # noqa: E402
from zero98 import K, L               # noqa: E402,F401

SYS = os.path.join(HOME, "sys")
BATT = os.path.join(SYS, "power_supply", "battery")


def put(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(str(value) + "\n")


def battery(pct=76, status="Discharging", voltage=3900000):
    put(os.path.join(BATT, "type"), "Battery")
    put(os.path.join(BATT, "capacity"), pct)
    put(os.path.join(BATT, "status"), status)
    put(os.path.join(BATT, "voltage_now"), voltage)


battery()
put(os.path.join(SYS, "power_supply", "usb", "type"), "USB")
Z.POWER_SUPPLY = os.path.join(SYS, "power_supply")
Z.BACKLIGHT = os.path.join(SYS, "backlight", "brightness")
put(Z.BACKLIGHT, 80)
Z.THERMAL = os.path.join(SYS, "thermal")
put(Z.THERMAL, 48250)
Z.REPORT_DIR = os.path.join(HOME, "Documents")
SH.NOTIFY_DIR = os.path.join(HOME, "notify")


class Clock:
    """The app's clock: real time plus whatever a test skips forward."""
    def __init__(self):
        self.offset = 0.0

    def __call__(self):
        return time.monotonic() + self.offset

    def skip(self, secs):
        self.offset += secs


class Shot:
    path = "(test screen)"

    def __init__(self):
        self.last, self.count = None, 0

    def show(self, img):
        self.last, self.count = img, self.count + 1

    def close(self):
        pass


class Kb:
    """Keys queued with feed() come out of read() in the app's loop."""
    fd, path, grabbed = None, "(test keyboard)", False

    def __init__(self):
        self.opened, self.queue = True, []

    def open(self):
        self.opened = True

    def close(self):
        self.opened = False

    def feed(self, *events):
        self.queue += events

    def read(self):
        """One press and release per call, so the app's loop draws between keys."""
        out, self.queue = self.queue[:2], self.queue[2:]
        return out


class Sh:
    """The Gh0st shell link: records what the app sends; messages queued with feed()."""
    def __init__(self):
        self.sent, self.inbox = [], []

    def send(self, *f):
        self.sent.append(f)

    def awake(self, on):
        self.sent.append(("awake", on))

    def toast(self, t):
        self.sent.append(("toast", t))

    def fileno(self):
        return None

    def feed(self, *fields):
        self.inbox.append(list(fields))

    def messages(self):
        out, self.inbox = self.inbox, []
        return out


def make(app_class):
    clock = Clock()
    app = app_class(Shot(), Kb(), Sh(), now=clock)
    app.clock = clock
    return app


def key(app, *codes, mods=()):
    """Press and release each key (held modifiers around them). Returns the last handle() result."""
    r = True
    for m in mods:
        app.handle(m, 1)
    for c in codes:
        r = app.handle(c, 1)
        if r is False:
            break
        app.handle(c, 0)
    for m in mods:
        app.handle(m, 0)
    return r


def frame(app):
    app.tick()
    img = app.render()
    assert img.size == (Z.W, Z.H), img.size
    return img


def problems():
    return list(textcheck.problems)
