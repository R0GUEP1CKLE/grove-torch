"""The CardputerZero's keys as characters.

Its keyboard driver sends letters and digits with the usual US codes, but its Sym
layer reuses other codes for symbols (Sym then A arrives as code 79, meaning ';').
The table comes from the device's key-map file, as Gh0st reads it, or the stock
table built into the driver. A USB keyboard's own symbol keys still work, through
the US table, wherever the Cardputer's table doesn't claim the code."""
import os

MAP_PATH = "/usr/share/keymaps/tca8418_keypad_m5stack_keymap.map"

# the driver's stock symbol layer (stock cp0_keyboard_keymap.c), as Gh0st keeps it
SYM_DEFAULT = {26: "!", 27: "@", 39: "#", 40: "$", 41: "%", 43: "^", 51: "&", 52: "*", 53: "(", 94: ")",
               55: "~", 69: "`", 70: "_", 71: "-", 72: "+", 73: "=", 74: "[", 75: "]", 76: "{", 77: "}",
               79: ";", 80: ":", 81: "'", 82: '"', 83: "<", 85: ">", 86: "\\", 89: "|", 90: ",", 91: ".",
               92: "/", 93: "?"}
NAMES = {"exclam": "!", "at": "@", "numbersign": "#", "dollar": "$", "percent": "%", "asciicircum": "^",
         "ampersand": "&", "asterisk": "*", "parenleft": "(", "parenright": ")", "asciitilde": "~", "grave": "`",
         "underscore": "_", "minus": "-", "plus": "+", "equal": "=", "bracketleft": "[", "bracketright": "]",
         "braceleft": "{", "braceright": "}", "semicolon": ";", "colon": ":", "apostrophe": "'", "quotedbl": '"',
         "less": "<", "greater": ">", "backslash": "\\", "bar": "|", "comma": ",", "period": ".", "slash": "/",
         "question": "?", "space": " "}

LETTERS = dict(zip([30, 48, 46, 32, 18, 33, 34, 35, 23, 36, 37, 38, 50, 49, 24, 25, 16, 19, 31, 20, 22, 47, 17, 45, 21, 44],
                   "abcdefghijklmnopqrstuvwxyz"))
DIGITS = dict(zip(range(2, 12), "1234567890"))
SHIFT_DIGITS = dict(zip(range(2, 12), "!@#$%^&*()"))
US_PUNCT = {12: ("-", "_"), 13: ("=", "+"), 26: ("[", "{"), 27: ("]", "}"), 39: (";", ":"), 40: ("'", '"'),
            41: ("`", "~"), 43: ("\\", "|"), 51: (",", "<"), 52: (".", ">"), 53: ("/", "?"), 57: (" ", " ")}


def parse(text):
    """'keycode N = keysym' lines, at most 64, as stock reads them."""
    out = {}
    for line in text.splitlines():
        body = line.split("#", 1)[0].strip()
        if not body.startswith("keycode") or "=" not in body:
            continue
        n, sym = body[len("keycode"):].split("=", 1)
        try:
            n = int(n.strip())
        except ValueError:
            continue
        sym = (sym.split() or [""])[0]
        ch = NAMES.get(sym) or (sym if len(sym) == 1 else None)
        if ch:
            out[n] = ch
        if len(out) == 64:
            break
    return out


def load():
    path = os.environ.get("APPLAUNCH_LINUX_KEYBOARD_MAP") or MAP_PATH
    try:
        table = parse(open(path).read())
        if table:
            return table
    except OSError:
        pass
    return dict(SYM_DEFAULT)


SYM = load()


def char(code, shift=False):
    """The character a key types, or None (arrows, Esc, modifiers...)."""
    if code in SYM:                                   # the Cardputer's symbol layer comes first
        return SYM[code]
    if code in LETTERS:
        return LETTERS[code].upper() if shift else LETTERS[code]
    if code in DIGITS:
        return SHIFT_DIGITS[code] if shift else DIGITS[code]
    if code in US_PUNCT:
        return US_PUNCT[code][1 if shift else 0]
    return None
