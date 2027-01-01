# Zero98 Torch

*Formerly Grove Torch. Installing it replaces Grove Torch, and your settings come with it.*

Control the M5Stack Unit FlashLight (U152) from a CardputerZero: on/off and brightness from the keyboard.

![screenshot](store/screenshots/screenshot-0.png)

An app for the [M5Stack CardputerZero](https://docs.m5stack.com/en/CardputerZero). Works on the stock OS and on Gh0st OS.

## Install
Download `zero98-torch_1.5.1-1_arm64.deb` from [Releases](https://github.com/Gr00vyZero/zero98-torch/releases), then on the CardputerZero:

```
sudo apt install ~/Downloads/zero98-torch_1.5.1-1_arm64.deb
```

## Using it
Plug the FlashLight unit into the CardputerZero's own Grove port (not a Cap's) with the DIP switch inside the unit set to **TORCH**.

| Key | Action |
|---|---|
| OK / Enter / Space | On / off |
| F / X (or Fn arrows) | Brightness +10% / -10% (hold to keep going) |
| C / Z (or Fn arrows) | Brightness +1% / -1% |
| 1-9, 0 | Jump to 10%-90%, 100% (and switch on) |
| Esc | Turn off and quit |

The app switches the Grove port to UART mode and turns its 5V output on (both are off by default), and restores both on exit. It drives the torch with PWM on G14: `lgpio` at 1 kHz on the stock OS, or `gpiod` at 200 Hz on Gh0st OS (100 Hz in low power mode). No root needed. It remembers the brightness.

Switching to another app leaves the light as it is, with a **Turn off** notice while it's on.

`--sim` runs it without GPIO.

## Look and the standard keys
A Windows 98 look, in light and dark, with the battery in the title bar (a bolt while charging, red under 15%). These keys work the same in every app in this set (Zero98 Groove, LoRa Scope, Torch, USB Files, Clicker, IR and Alarm):

| Key | Does |
|---|---|
| W | Theme: **Auto** (follows your Gh0st OS palette, light on the stock OS), **Light** or **Dark**, shared by every app |
| T | Turn the screen off now (any key wakes it) |
| O | Options: the app's own settings, then low power mode, performance info, screen off after, debug overlay, diagnostic report, controls and help, theme |
| Ctrl+D | Debug overlay: a system page (frame rate, battery, CPU temperature, the last key's code), then the app's own page, then off |
| Esc | Back, or quit |

While the app takes typed text, W, T and O need Ctrl, so those letters can be typed.

**Diagnostic report** (Options): a text file in `Documents` describing the device, the keyboard map, the battery, add-on buses and the app's own state, with passwords and tokens left out. Send it along when something goes wrong. A crash writes one too. The app's log is in `~/.cache/<app>/`.

**Low power mode** (Options): fewer frames a second, the screen off after 15 s, and less background work.

## Tests
Run on the device's Python (3.13), or any computer: `python3 tests/test_app.py` (the app, with stand-in hardware), `python3 tests/test_base.py` (the standard features every app shares) and `python3 tests/test_thread_names.py src/*.py`. `python3 tools/screenshots.py` remakes the Store screenshots.

## Build
`sh build_deb.sh` writes the package to `dist/`. Store listing details are in `app-builder.json`.

## Licence
MIT. See [LICENSE](LICENSE).
