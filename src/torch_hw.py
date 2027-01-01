"""Zero98 Torch hardware: the Grove port's mode and 5V switches, and the torch pin (PWM).

Backends, tried in order: lgpio (hardware-timed PWM, stock Raspberry Pi OS),
gpiod (Python-timed PWM, Gh0st OS / any Debian), demo (no GPIO).
"""
import glob
import threading
import time

TORCH_PIN = 14       # Grove yellow wire when the port is in UART mode
GROVE_SW_PIN = 4     # LOW = Grove is UART (yellow -> G14), HIGH = I2C (yellow -> internal SDA)
LGPIO_HZ = 1000      # lgpio's PWM runs in C, so it can match M5Stack's 1 kHz
GPIOD_HZ = 200       # Python-timed PWM: slower, so short pulses stay accurate
GPIOD_HZ_LOW = 100   # low power mode: half the wake-ups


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
        try:
            lgpio.gpio_claim_output(self.h, TORCH_PIN, 0)
        except Exception:
            lgpio.gpiochip_close(self.h)               # don't keep the chip (and G4) if the pin is busy
            raise
        self.duty = 0.0

    def set_low_power(self, low):
        pass                                           # hardware PWM: nothing to save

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
        self.duty = (level / 100.0) if on else 0.0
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

    def set_hz(self, hz):
        self.period = 1.0 / hz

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
    @property
    def name(self):
        return f"gpiod {round(1 / self.pwm.period)} Hz"

    @property
    def duty(self):
        return self.pwm.duty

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
        try:
            self.torch = self._request(chip, TORCH_PIN)
        except Exception:
            if self.sw is not None:                    # don't keep G4 if the torch pin is busy
                self.sw.release()
            raise
        self.chip = chip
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
            return g.request_lines(chip, consumer="zero98-torch", config={
                pin: g.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE)})
        line = g.Chip(chip).get_line(pin)
        line.request(consumer="zero98-torch", type=g.LINE_REQ_DIR_OUT, default_vals=[0])
        return line

    def _write(self, v):
        if self.v2:
            from gpiod.line import Value
            self.torch.set_value(TORCH_PIN, Value.ACTIVE if v else Value.INACTIVE)
        else:
            self.torch.set_value(v)

    def set_level(self, on, level):
        self.pwm.set(level / 100.0 if on else 0.0)

    def set_low_power(self, low):
        self.pwm.set_hz(GPIOD_HZ_LOW if low else GPIOD_HZ)

    def close(self):
        self.pwm.stop()
        self._write(0)
        for req in (self.torch, self.sw):
            if req is not None:
                req.release()


class DemoTorch:
    name = "DEMO - no GPIO"

    def __init__(self, reason=None):
        self.warning, self.duty = reason, 0.0

    def set_low_power(self, low):
        pass

    def set_level(self, on, level):
        self.duty = (level / 100.0) if on else 0.0

    def close(self):
        pass


def open_torch(force_demo=False, claim_g4=True):
    if force_demo:
        return DemoTorch()
    why = []
    for cls in (LgpioTorch, GpiodTorch):
        try:
            return cls(claim_g4)
        except Exception as e:  # module missing, no permission, pin busy...
            why.append(f"{cls.__name__}: {type(e).__name__}: {e}")
    t = DemoTorch("GPIO unavailable - demo mode")
    t.why = why                                        # for the diagnostic report
    return t


