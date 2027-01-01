"""Zero98 Torch: python3 tests/test_app.py (runs anywhere: a stand-in gpiod plays the GPIO)."""
import os
import sys
import time
import types

import harness as hz
from harness import K, L, SH

# -- a stand-in for python3-libgpiod (v2 API), recording what the pins do -------------------------
writes, requested, released = [], [], []
busy = set()


class Req:
    def __init__(self, pins):
        self.pins = pins
        requested.append(pins)

    def set_value(self, pin, v):
        writes.append((pin, v))

    def release(self):
        released.append(self.pins)


class Chip:
    def __init__(self, path):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_info(self):
        return types.SimpleNamespace(label="pinctrl-bcm2835")


def request_lines(chip, consumer, config):
    pins = list(config)
    if set(pins) & busy:
        raise OSError(16, "Device or resource busy")
    return Req(pins)


gpiod = types.ModuleType("gpiod")
gpiod.request_lines, gpiod.Chip = request_lines, Chip
gpiod.LineSettings = lambda **k: k
line = types.ModuleType("gpiod.line")
line.Direction = types.SimpleNamespace(OUTPUT="out")
line.Value = types.SimpleNamespace(ACTIVE=1, INACTIVE=0)
gpiod.line = line
sys.modules["gpiod"], sys.modules["gpiod.line"] = gpiod, line
os.makedirs(os.path.join(hz.HOME, "dev"), exist_ok=True)
import glob as _glob                                           # the stand-in chip
_real_glob = _glob.glob
_glob.glob = lambda p: ["/dev/gpiochip0"] if p == "/dev/gpiochip*" else _real_glob(p)

import main as M                # noqa: E402
import torch_hw as HW           # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))


app = hz.make(M.APP)
check("gpiod backend chosen", app.torch.name.startswith("gpiod 200"), app.torch.name)
check("both G4 and the torch pin claimed (older OS: no sysfs switches)", [4] in requested and [14] in requested)
hz.key(app, K["SPACE"]); time.sleep(0.05)
check("Space turns it on at the saved level", app.on and abs(app.torch.duty - 0.30) < 1e-9)
check("the pin is being pulsed", any(v == 1 for p, v in writes) and any(v == 0 for p, v in writes))
hz.key(app, L["f"]); hz.key(app, L["c"]); hz.key(app, L["z"], L["z"]); hz.key(app, L["x"])
check("F/X +-10, Z/C +-1", app.s["level"] == 29, app.s["level"])
app.handle(L["f"], 1); app.handle(L["f"], 2); app.handle(L["f"], 2); app.handle(L["f"], 0)
check("holding F repeats", app.s["level"] == 59, app.s["level"])
hz.key(app, 2 + 8)                                             # the 9 key
check("9 = 90%", app.s["level"] == 90 and app.on)
hz.key(app, 11)
check("0 = 100%, steady high", app.s["level"] == 100 and app.torch.duty == 1.0)
for _ in range(15):
    hz.key(app, L["x"])
check("never below 1%", app.s["level"] == 1)
hz.frame(app)

# low power halves the PWM rate
app.s["low_power"] = True; app.apply_power()
check("low power: PWM at 100 Hz", app.torch.name == "gpiod 100 Hz", app.torch.name)
app.s["low_power"] = False; app.apply_power()

# behind other apps: a notice while on, with Turn off
app.on_shell(["pause"]); app.tick()
notice = os.path.join(SH.NOTIFY_DIR, "zero98-torch.now")
check("behind and on: notice with Turn off", os.path.exists(notice) and "action.off=Turn off" in open(notice).read())
check("the light stays on behind", app.on)
app.on_shell(["action", "now", "off"])
check("Turn off works from the notice", not app.on and app.torch.duty == 0 and not os.path.exists(notice))
app.on_shell(["resume"])
app.on_shell(["pause"]); app.tick()
check("no notice when it's off", not os.path.exists(notice))
app.on_shell(["resume"])

check("debug lines show the pin", any("pin G14" in s for s in app.debug_lines()))
hz.key(app, K["SPACE"])
app.close()
check("quitting: light off, pins let go", writes[-1] == (14, 0) and [14] in released and [4] in released)
check("the level is remembered", hz.make(M.APP).s["level"] == 1)

# a busy torch pin must not leave G4 claimed
released.clear(); busy.add(14)
t = HW.open_torch(claim_g4=True)
check("busy torch pin: demo mode, G4 released", t.name.startswith("DEMO") and [4] in released, t.name)
check("and the report says why", any("busy" in y for y in t.why), t.why)
busy.clear()

sim = M.APP; sim.ARGV = ["--sim"]
sapp = hz.make(sim)
check("--sim runs without GPIO", sapp.torch.name.startswith("DEMO"))
check("text fits the house rules", not hz.problems(), hz.problems()[:3])
print(f"\nPython {sys.version.split()[0]}: {sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
