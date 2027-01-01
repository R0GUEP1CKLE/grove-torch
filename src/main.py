#!/usr/bin/env python3
"""
Zero98 Torch: control an M5Stack Unit FlashLight (U152) from a CardputerZero.
Works on the stock OS and on Gh0st OS.

Plug the unit into the CardputerZero's own Grove port (not a Cap's), with the
DIP switch inside the unit set to TORCH mode (not FLASH). The app sets the port
to UART mode and turns its 5V on, and restores both on exit.

  OK / Space   torch on / off        F / X   brightness +10 / -10 %
  Z / C        brightness -1 / +1 %  1-9, 0  10-90 %, 100 % (and switch on)
  O options  W theme  T screen off  Ctrl+D debug  Esc turn off and quit

  --sim   demo mode: no GPIO, the on-screen glow stands in for the light
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import torch_hw as HW           # noqa: E402
import win98 as w               # noqa: E402
import zero98 as Z              # noqa: E402
from zero98 import K, UP, DOWN, LEFT, RIGHT, OK, DIGIT   # noqa: E402

w.use_icon(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "icon16.png"))


def lamp(d, cx, cy, on, level):
    """A bulb that glows with the brightness."""
    if on:
        k = 0.35 + 0.65 * level / 100
        glow = tuple(int(c * k + (w.T["face"][i]) * (1 - k)) for i, c in enumerate((255, 214, 60)))
        for i in range(8):                                   # rays
            a = i * math.pi / 4
            d.line((cx + 20 * math.cos(a), cy + 20 * math.sin(a) - 4, cx + 25 * math.cos(a), cy + 25 * math.sin(a) - 4),
                   fill=glow, width=2)
    else:
        glow = w.T["light"] if w.T.dark else w.T["window"]
    d.ellipse((cx - 13, cy - 17, cx + 13, cy + 9), fill=glow, outline=w.T["dkshadow"])
    d.rectangle((cx - 6, cy + 9, cx + 6, cy + 17), fill=w.T["shadow"], outline=w.T["dkshadow"])
    d.line((cx - 6, cy + 13, cx + 6, cy + 13), fill=w.T["dkshadow"])


class Torch(Z.App):
    APP_ID = "zero98-torch"
    OLD_IDS = ("grove-torch",)         # its name before Zero98: settings move over once
    NAME = "Zero98 Torch"
    DEFAULTS = {"level": 30}
    BACKGROUND = True                  # the light stays as it is while you use other apps
    HELP = [("Torch", None), ("OK / Space", "Torch on / off"), ("F / X", "Brightness +10 / -10 %"),
            ("Z / C", "Brightness -1 / +1 %"), ("1-9, 0", "10-90 %, 100 % (and on)")]

    def setup(self):
        demo = "--sim" in self.ARGV
        self.port = None if demo else HW.GrovePort()
        self.torch = HW.open_torch(demo, claim_g4=not (self.port and self.port.managed))
        self.warning = self.torch.warning or (self.port.warnings[0] if self.port and self.port.warnings else None)
        self.on = False
        self.s["level"] = max(1, min(100, int(self.s.get("level") or 30)))
        self.torch.set_level(False, self.s["level"])
        self.log(f"torch: {self.torch.name}" + (f" ({self.warning})" if self.warning else ""))

    def set(self, on=None, level=None):
        if on is not None:
            self.on = on
        if level is not None:
            self.s["level"] = max(1, min(100, level))
        self.torch.set_level(self.on, self.s["level"])

    # -- hooks ------------------------------------------------------------------
    def on_power(self, low):
        self.torch.set_low_power(low)

    def background_notice(self):
        if self.on:
            return ("Zero98 Torch is on", f"{self.s['level']}% brightness", [("off", "Turn off")], "info")
        return None

    def on_notice_action(self, action, tag="now"):
        if action == "off":
            self.set(on=False)
            self.remove_notice()

    def status_right(self):
        name = self.torch.name
        return name, ("warn" if "DEMO" in name else "ok")

    def hw_lines(self):
        read = HW.read_switch
        return [f"backend {self.torch.name}", f"pin G{HW.TORCH_PIN}  duty {self.torch.duty * 100:.0f}%",
                f"torch {'on' if self.on else 'off'}  level {self.s['level']}%",
                f"grove_fun {read('grove_fun')} (0 = UART)  grove_5v_out {read('grove_5v_out')}",
                f"port managed: {bool(self.port and self.port.managed)}",
                f"restore on exit: {self.port.restore if self.port else '-'}",
                "warning: " + (self.warning or "none")]

    def debug_lines(self):
        return self.hw_lines()

    def diag_lines(self):
        return self.hw_lines() + [f"backend failed: {why}" for why in getattr(self.torch, "why", [])]

    def on_close(self):
        try:
            self.torch.close()
        finally:
            if self.port:
                self.port.close()

    # -- keys and screen -------------------------------------------------------------
    def key_main(self, code, value):
        lvl = self.s["level"]
        if value == 1 and code in OK + (K["SPACE"],):
            self.set(on=not self.on)
        elif code in UP:                                   # these four repeat while held
            self.set(level=lvl + 10)
        elif code in DOWN:
            self.set(level=lvl - 10)
        elif code in RIGHT:
            self.set(level=lvl + 1)
        elif code in LEFT:
            self.set(level=lvl - 1)
        elif value == 1 and code in DIGIT:
            self.set(on=True, level=(DIGIT[code] or 10) * 10)
        else:
            return super().key_main(code, value)           # Esc quits (the light goes off)
        return True

    def render_main(self):
        img, d = self.chrome()
        top = w.CLIENT_TOP
        on, level = self.on, self.s["level"]
        lamp(d, 36, top + 30, on, level)
        w.display(d, (72, top + 4, 312, top + 58), f"{level}%", w.font(36, True), "text" if on else "gray")
        w.progress(d, (8, top + 66, 312, top + 84), level / 100)
        if self.warning:                                   # a problem takes the whole row
            w.icon_warning(d, 9, top + 91, 14)
            w.text(d, 28, top + 92, w.fit(d, self.warning, w.FONT, 284), "error")
        else:
            w.checkbox(d, 10, top + 92, on)
            w.text(d, 28, top + 92, "Torch on" if on else "Torch off")
        self.status(d, ["OK on/off  F/X \u00b110  Z/C \u00b11", "0-9 set  O options  Esc quit"])
        return img


APP = Torch

if __name__ == "__main__":
    Z.main(APP, sys.argv[1:])
