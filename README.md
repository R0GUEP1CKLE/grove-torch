# Grove Torch

Control the M5Stack Unit FlashLight (U152) from a CardputerZero: on/off and brightness from the keyboard.

![screenshot](store/screenshots/screenshot-0.png)

An app for the [M5Stack CardputerZero](https://docs.m5stack.com/en/CardputerZero). Works on the stock OS and on Gh0st OS.

## Install
Download `grove-torch_1.3.0-1_arm64.deb` from [Releases](https://github.com/R0GUEP1CKLE/grove-torch/releases), then on the CardputerZero:

```
sudo apt install ~/Downloads/grove-torch_1.3.0-1_arm64.deb
```

## Using it
Plug the FlashLight unit into the CardputerZero's own Grove port (not a Cap's) with the DIP switch inside the unit set to **TORCH**.

| Key | Action |
|---|---|
| OK / Enter / Space | On / off |
| F or ; | Brightness +10% |
| X or . | Brightness -10% |
| C or / | Brightness +1% |
| Z or , | Brightness -1% |
| 1-9, 0 | Jump to 10%-90%, 100% (and switch on) |
| ESC | Turn off and quit |

The app switches the Grove port to UART mode and turns its 5V output on (both are off by default), and restores both on exit. It drives the torch with PWM on G14: `lgpio` at 1 kHz on the stock OS, or `gpiod` at 200 Hz on Gh0st OS. No root needed.

`--sim` runs it without GPIO; `--preview out.png` saves a screenshot (works on a PC).

## Build
`sh build_deb.sh` writes the package to `dist/`. Store listing details are in `app-builder.json`.

## Licence
MIT. See [LICENSE](LICENSE).
