#!/usr/bin/env python3
"""
Torch: control an M5Stack Unit FlashLight (U152) from a CardputerZero.
Works on the stock OS and on Gh0st OS.

Plug the unit into the CardputerZero's own Grove port (not a Cap's), with
the DIP switch inside the unit set to TORCH mode (not FLASH). The app sets
the port to UART mode and turns its 5V on, and restores both on exit.

Keys
  OK / ENTER / SPACE   torch on / off
  F, Up, ;             brightness +10 %
  X, Down, .           brightness -10 %
  C, Right, /          brightness +1 %
  Z, Left, ,           brightness -1 %
  1 … 9, 0             jump to 10 % … 90 %, 100 % (and switch on)
  ESC                  turn off and quit

Options
  --sim                demo mode: no GPIO, the on-screen glow stands in for the light
  --preview FILE.png   save what the screen would show and exit (works on a PC)
"""
import fcntl
import glob
import os
import select
import signal
import struct
import sys
import threading
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------- hardware
TORCH_PIN = 14       # Grove yellow wire when the port is in UART mode
GROVE_SW_PIN = 4     # LOW = Grove is UART (yellow -> G14), HIGH = I2C (yellow -> internal SDA)
LGPIO_HZ = 1000      # lgpio's PWM runs in C, so it can match M5Stack's 1 kHz
GPIOD_HZ = 200       # Python-timed PWM: slower, so short pulses stay accurate
START_LEVEL = 30

W, H = 320, 170
# Gh0st OS (and the stock launcher) tell apps which devices to use.
FB_PATHS = [os.environ.get("LV_LINUX_FBDEV_DEVICE"),
            os.environ.get("APPLAUNCH_LINUX_FBDEV_DEVICE"),
            "/dev/fb_lcd", "/dev/fb0"]
KBD_PATHS = [os.environ.get("LV_LINUX_KEYBOARD_DEVICE"),
             os.environ.get("APPLAUNCH_LINUX_KEYBOARD_DEVICE"),
             "/dev/input/cardputer-zero-internal"]
UNDER_GH0ST = "GH0ST_SHELL_FD" in os.environ

# Linux key codes (input-event-codes.h)
KEY_ESC, KEY_ENTER, KEY_SPACE, KEY_KPENTER = 1, 28, 57, 96
KEY_1, KEY_9, KEY_0 = 2, 10, 11
KEY_F, KEY_X, KEY_Z, KEY_C = 33, 45, 44, 46
KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT = 103, 108, 105, 106
KEY_SEMICOLON, KEY_DOT, KEY_COMMA, KEY_SLASH = 39, 52, 51, 53   # arrow legends

EV_KEY = 1
EVIOCGRAB = 0x40044590
EVENT = struct.Struct("llHHi")   # struct input_event on 64-bit Linux

# ------------------------------------------------------------------ colours
BG = (17, 17, 20)
PANEL = (40, 40, 46)
MUTED = (140, 140, 150)
TEXT = (235, 235, 240)
AMBER = (255, 190, 60)
RED = (240, 90, 80)


def first_existing(paths):
    return next((p for p in paths if p and os.path.exists(p)), None)


# ------------------------------------------------------------- Grove port
# The OS exposes the port's two switches as sysfs "LEDs":
#   grove_fun     0 = UART mode (yellow -> G14), 1 = I2C mode (yellow -> SDA). This is G4.
#   grove_5v_out  1 = 5V on the red wire. Off by default, and the torch runs on it.
LED = "/sys/class/leds/{}/brightness"


def read_switch(name):
    try:
        with open(LED.format(name)) as f:
            return 1 if int(f.read().strip()) else 0
    except (OSError, ValueError):
        return None


def write_switch(name, value):
    try:
        with open(LED.format(name), "w") as f:
            f.write(str(value))
        return True
    except OSError:
        return False


class GrovePort:
    """Puts the port in UART mode with 5V on, and puts it back on close."""

    def __init__(self):
        self.restore, self.warnings = [], []
        mode, power = read_switch("grove_fun"), read_switch("grove_5v_out")
        self.managed = mode is not None or power is not None
        if not self.managed:
            return  # older OS image: the backend drives G4 as a plain GPIO instead
        if mode == 1:
            if write_switch("grove_fun", 0):
                self.restore.append(("grove_fun", 1))
            else:
                self.warnings.append("Grove in I2C mode - set UART in Settings > ExtPort")
        if power == 0:
            if write_switch("grove_5v_out", 1):
                self.restore.append(("grove_5v_out", 0))
                time.sleep(0.05)  # let the rail settle
            else:
                self.warnings.append("Grove 5V off - turn on in Settings > ExtPort")

    def close(self):
        for name, value in reversed(self.restore):   # power off first, then mode
            write_switch(name, value)
            time.sleep(0.03)


# ----------------------------------------------------------------- display
class Screen:
    def __init__(self):
        path = first_existing(FB_PATHS)
        if not path:
            raise RuntimeError("no framebuffer found")
        self.fb = open(path, "r+b", buffering=0)

    def show(self, img):
        a = np.asarray(img.convert("RGB"), dtype=np.uint16)
        rgb565 = ((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)
        self.fb.seek(0)
        self.fb.write(rgb565.astype("<u2").tobytes())

    def close(self):
        try:
            self.show(Image.new("RGB", (W, H)))
        finally:
            self.fb.close()


# ---------------------------------------------------------------- keyboard
class Keyboard:
    def __init__(self):
        path = first_existing(KBD_PATHS) or sorted(glob.glob("/dev/input/event*"))[0]
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        # On stock, grab so the launcher doesn't see our keys. Under Gh0st the
        # shell already owns the real keyboard and must keep it, so don't.
        self.grabbed = False
        if not UNDER_GH0ST:
            try:
                fcntl.ioctl(self.fd, EVIOCGRAB, 1)
                self.grabbed = True
            except OSError:
                pass

    def read(self, timeout):
        ready, _, _ = select.select([self.fd], [], [], timeout)
        if not ready:
            return []
        try:
            data = os.read(self.fd, EVENT.size * 64)
        except BlockingIOError:
            return []
        keys = []
        for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
            _, _, typ, code, value = EVENT.unpack_from(data, i)
            if typ == EV_KEY and value in (1, 2):   # press or auto-repeat
                keys.append(code)
        return keys

    def close(self):
        if self.grabbed:
            try:
                fcntl.ioctl(self.fd, EVIOCGRAB, 0)
            except OSError:
                pass
        os.close(self.fd)


# ------------------------------------------------------------ GPIO backends
# Each backend has: name, warning, set_level(on, percent), close().
# Tried in order: lgpio (stock Raspberry Pi OS), gpiod (Gh0st OS / any Debian), demo.

def _bcm_chip_paths(label_of):
    """GPIO chip paths with the SoC's own chip first (the IO expander is another chip)."""
    paths = sorted(glob.glob("/dev/gpiochip*"), key=lambda p: int(p[13:] or 0))
    def is_soc(p):
        try:
            lab = label_of(p)
        except Exception:
            return False
        return "bcm2835" in lab or "bcm2711" in lab
    return sorted(paths, key=lambda p: not is_soc(p))


class LgpioTorch:
    name = f"lgpio {LGPIO_HZ // 1000} kHz"

    def __init__(self, claim_g4=True):
        import lgpio
        self.lg, self.warning = lgpio, None
        self.h = self._open_soc_chip()
        if claim_g4:
            try:
                lgpio.gpio_claim_output(self.h, GROVE_SW_PIN, 0)
            except lgpio.error:
                self.warning = "G4 busy - Grove port may not be in UART mode"
        lgpio.gpio_claim_output(self.h, TORCH_PIN, 0)

    def _open_soc_chip(self):
        lg = self.lg
        for path in sorted(glob.glob("/dev/gpiochip*")):
            try:
                h = lg.gpiochip_open(int(path[13:]))
            except (lg.error, ValueError):
                continue
            label = lg.gpio_get_chip_info(h)[3]
            if "bcm2835" in label or "bcm2711" in label:
                return h
            lg.gpiochip_close(h)
        return lg.gpiochip_open(0)

    def set_level(self, on, level):
        lg = self.lg
        if on and 0 < level < 100:
            lg.tx_pwm(self.h, TORCH_PIN, LGPIO_HZ, float(level))
        else:
            lg.tx_pwm(self.h, TORCH_PIN, 0, 0)
            lg.gpio_write(self.h, TORCH_PIN, 1 if on and level >= 100 else 0)

    def close(self):
        try:
            self.set_level(False, 0)
            self.lg.gpio_free(self.h, TORCH_PIN)
        finally:
            self.lg.gpiochip_close(self.h)


class SoftPWM(threading.Thread):
    """Toggles a pin from a Python thread. Fine for a light; not for servos."""

    def __init__(self, write, hz):
        super().__init__(daemon=True)
        self.write, self.period = write, 1.0 / hz
        self.duty, self.running = 0.0, True
        self.wake = threading.Event()

    def set(self, duty):
        self.duty = max(0.0, min(1.0, duty))
        self.wake.set()

    def stop(self):
        self.running = False
        self.wake.set()
        self.join(timeout=1)

    def run(self):
        while self.running:
            d = self.duty
            if d <= 0.0 or d >= 1.0:          # steady level: sleep until told otherwise
                self.write(1 if d >= 1.0 else 0)
                self.wake.wait()
                self.wake.clear()
                continue
            start = time.perf_counter()
            self.write(1)
            self._sleep_until(start + self.period * d)
            self.write(0)
            self._sleep_until(start + self.period)

    @staticmethod
    def _sleep_until(t):
        left = t - time.perf_counter()
        if left > 0:
            time.sleep(left)


class GpiodTorch:
    name = f"gpiod {GPIOD_HZ} Hz"

    def __init__(self, claim_g4=True):
        import gpiod
        self.gpiod, self.warning = gpiod, None
        self.v2 = hasattr(gpiod, "request_lines")
        chips = _bcm_chip_paths(self._label)
        if not chips:
            raise RuntimeError("no /dev/gpiochip found")
        chip = chips[0]
        self.sw = None
        if claim_g4:
            try:
                self.sw = self._request(chip, GROVE_SW_PIN)
            except OSError:
                self.warning = "G4 busy - Grove port may not be in UART mode"
        self.torch = self._request(chip, TORCH_PIN)
        self.pwm = SoftPWM(self._write, GPIOD_HZ)
        self.pwm.start()

    def _label(self, path):
        if self.v2:
            with self.gpiod.Chip(path) as c:
                return c.get_info().label
        return self.gpiod.Chip(path).label()

    def _request(self, chip, pin):
        g = self.gpiod
        if self.v2:
            from gpiod.line import Direction, Value
            return g.request_lines(chip, consumer="torch", config={
                pin: g.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE)})
        line = g.Chip(chip).get_line(pin)
        line.request(consumer="torch", type=g.LINE_REQ_DIR_OUT, default_vals=[0])
        return line

    def _write(self, v):
        if self.v2:
            from gpiod.line import Value
            self.torch.set_value(TORCH_PIN, Value.ACTIVE if v else Value.INACTIVE)
        else:
            self.torch.set_value(v)

    def set_level(self, on, level):
        self.pwm.set(level / 100.0 if on else 0.0)

    def close(self):
        self.pwm.stop()
        self._write(0)
        for req in (self.torch, self.sw):
            if req is not None:
                req.release()


class DemoTorch:
    name = "DEMO - no GPIO"

    def __init__(self, reason=None):
        self.warning = reason

    def set_level(self, on, level):
        pass

    def close(self):
        pass


def open_torch(force_demo=False, claim_g4=True):
    if force_demo:
        return DemoTorch()
    for cls in (LgpioTorch, GpiodTorch):
        try:
            return cls(claim_g4)
        except Exception:  # module missing, no permission, pin busy...
            pass
    return DemoTorch("GPIO unavailable - demo mode")


# ---------------------------------------------------------------------- UI
def load_font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for d in ("/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/dejavu/"):
        if os.path.exists(d + name):
            return ImageFont.truetype(d + name, size)
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


F_TINY = load_font(12)
F_SMALL = load_font(12)
F_LABEL = load_font(14, bold=True)
F_BIG = load_font(60, bold=True)

# A soft glow behind the number that brightens with the torch: it shows what
# the light is doing even with no unit plugged in.
_glow = Image.new("L", (W, H), 0)
ImageDraw.Draw(_glow).ellipse((60, 10, 260, 130), fill=255)
GLOW = _glow.filter(ImageFilter.GaussianBlur(28))


def centered(draw, y, text, font, fill):
    l, t, r, b = draw.textbbox((0, 0), text, font=font)
    draw.text(((W - (r - l)) // 2 - l, y - t), text, font=font, fill=fill)


def render(on, level, backend_name="", warning=None):
    img = Image.new("RGB", (W, H), BG)
    if on:
        strength = 0.15 + 0.45 * level / 100
        img.paste(Image.new("RGB", (W, H), AMBER), mask=GLOW.point(lambda v: int(v * strength)))
    d = ImageDraw.Draw(img)
    accent = AMBER if on else MUTED

    # header: title, backend, state pill
    d.text((12, 9), "TORCH", font=F_LABEL, fill=TEXT)
    d.text((76, 11), backend_name, font=F_TINY, fill=MUTED)
    state = "ON" if on else "OFF"
    pw = d.textbbox((0, 0), state, font=F_LABEL)[2] + 20
    d.rounded_rectangle((W - 12 - pw, 6, W - 12, 28), radius=11, fill=AMBER if on else PANEL)
    d.text((W - 12 - pw + 10, 9), state, font=F_LABEL, fill=BG if on else MUTED)

    centered(d, 40, f"{level}%", F_BIG, TEXT if on else MUTED)

    x0, x1, y0, y1 = 16, W - 16, 112, 124
    d.rounded_rectangle((x0, y0, x1, y1), radius=6, fill=PANEL)
    fill_x = x0 + int((x1 - x0) * level / 100)
    if fill_x > x0 + 6:
        d.rounded_rectangle((x0, y0, fill_x, y1), radius=6, fill=accent)

    if warning:
        centered(d, 132, warning, F_SMALL, RED)
    centered(d, 152, "OK on/off  F/X ±10  Z/C ±1  0-9  ESC quit", F_SMALL, MUTED)
    return img


# -------------------------------------------------------------------- main
def main(argv):
    if "--preview" in argv:
        out = argv[argv.index("--preview") + 1]
        render(True, 60, "DEMO - no GPIO").save(out)
        print("saved", out)
        return

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: sys.exit(0))

    demo = "--sim" in argv
    screen = Screen()
    kb = Keyboard()
    port = None if demo else GrovePort()
    torch = open_torch(demo, claim_g4=not (port and port.managed))
    warning = torch.warning or (port.warnings[0] if port and port.warnings else None)
    try:
        on, level = False, START_LEVEL
        torch.set_level(on, level)
        screen.show(render(on, level, torch.name, warning))

        while True:
            changed = False
            for k in kb.read(1.0):
                if k == KEY_ESC:
                    return
                elif k in (KEY_ENTER, KEY_KPENTER, KEY_SPACE):
                    on = not on
                elif k in (KEY_F, KEY_UP, KEY_SEMICOLON):
                    level = min(100, level + 10)
                elif k in (KEY_X, KEY_DOWN, KEY_DOT):
                    level = max(1, level - 10)
                elif k in (KEY_C, KEY_RIGHT, KEY_SLASH):
                    level = min(100, level + 1)
                elif k in (KEY_Z, KEY_LEFT, KEY_COMMA):
                    level = max(1, level - 1)
                elif KEY_1 <= k <= KEY_9:
                    level, on = (k - KEY_1 + 1) * 10, True
                elif k == KEY_0:
                    level, on = 100, True
                else:
                    continue
                changed = True
            if changed:
                torch.set_level(on, level)
                screen.show(render(on, level, torch.name, warning))
    finally:
        torch.close()
        if port:
            port.close()
        kb.close()
        screen.close()


if __name__ == "__main__":
    main(sys.argv[1:])
