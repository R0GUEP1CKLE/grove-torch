"""A Windows 98 look for CardputerZero apps, in light and dark.

Shared by every app in this set: copy this file next to an app's main.py.
Colours are named by role, so both modes come from the same drawing code.
The mode is shared across the apps in ~/.config/win98-theme/theme.json:
"auto" follows Gh0st OS's palette (light palettes give light), else light.
"""
import json
import os
import time

from PIL import Image, ImageDraw, ImageFont

W, H = 320, 170
TITLE_H = 18
THEME_FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                          "win98-theme", "theme.json")
GH0ST_CONFIG = os.path.expanduser("~/.config/cardputerzero/config.json")
GH0ST_LIGHT = {"paper", "catppuccin latte", "gruvbox light", "rosé pine dawn", "rose pine dawn", "solarized light"}
GH0ST_PALETTE_DIRS = [os.path.expanduser("~/.config/cardputerzero/palettes"), "/usr/share/gh0st/palettes"]
MODES = ["auto", "light", "dark"]

LIGHT = dict(
    face=(192, 192, 192), light=(223, 223, 223), hilite=(255, 255, 255), shadow=(128, 128, 128),
    dkshadow=(0, 0, 0), window=(255, 255, 255), text=(0, 0, 0), gray=(128, 128, 128),
    sel=(0, 0, 128), sel_text=(255, 255, 255), title_a=(0, 0, 128), title_b=(16, 132, 208),
    title_text=(255, 255, 255), desktop=(0, 128, 128), tip=(255, 255, 225), tip_text=(0, 0, 0),
    ok=(0, 128, 0), warn=(160, 110, 0), error=(192, 0, 0), info=(0, 0, 160), chunk=(0, 0, 128),
)
DARK = dict(
    face=(58, 58, 64), light=(76, 76, 84), hilite=(112, 112, 124), shadow=(30, 30, 34),
    dkshadow=(8, 8, 10), window=(26, 26, 30), text=(228, 228, 228), gray=(128, 128, 136),
    sel=(36, 72, 160), sel_text=(255, 255, 255), title_a=(12, 12, 72), title_b=(44, 96, 176),
    title_text=(240, 240, 255), desktop=(0, 64, 64), tip=(64, 60, 36), tip_text=(245, 240, 210),
    ok=(96, 208, 112), warn=(240, 190, 80), error=(240, 104, 92), info=(120, 170, 255), chunk=(70, 120, 220),
)


def _font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for d in ("/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/dejavu/"):
        if os.path.exists(d + name):
            return ImageFont.truetype(d + name, size)
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


FONT = _font(12)
BOLD = _font(12, True)
MID = _font(16, True)
BIG = _font(22, True)


def font(size, bold=False):
    return _font(size, bold)


# ----------------------------------------------------------------- mode
class _Theme:
    def __init__(self):
        self.mode, self.dark, self.p = "auto", False, LIGHT
        self._stamp, self._checked = None, 0.0
        self.refresh(force=True)

    def _gh0st_dark(self):
        try:
            with open(GH0ST_CONFIG) as f:
                name = (json.load(f).get("gh0st.palette") or "Mint").strip()
        except (OSError, ValueError, AttributeError):
            return None if "GH0ST_SHELL_FD" not in os.environ else True
        if name.lower() in GH0ST_LIGHT:
            return False
        for d in GH0ST_PALETTE_DIRS:                      # a custom scheme: judge its background
            path = os.path.join(d, name + ".palette")
            if os.path.exists(path):
                bg, base = None, None
                for line in open(path, errors="replace"):
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue                           # a comment line (colours start with # too)
                    k, _, v = line.partition("=")
                    k = k.strip().lower()
                    if k == "bg":                          # the colour is the first word; a comment may follow
                        v = (v.split() or [""])[0]
                        if v.startswith("#") and len(v) == 7:
                            bg = tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))
                    elif k == "base":                      # a name of one or more words, up to any comment
                        base = v.split("#", 1)[0].strip().lower()
                if bg:
                    return (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) / 255 < 0.5
                return base not in GH0ST_LIGHT if base else True
        return True                                        # Mint and the other built-ins are dark

    def refresh(self, force=False):
        """Re-read the shared choice (and Gh0st's palette). True if the look changed."""
        now = time.monotonic()
        if not force and now - self._checked < 2:
            return False
        self._checked = now
        stamp = []
        for path in (THEME_FILE, GH0ST_CONFIG):
            try:
                stamp.append(os.stat(path).st_mtime)
            except OSError:
                stamp.append(None)
        if not force and stamp == self._stamp:
            return False
        self._stamp = stamp
        try:
            with open(THEME_FILE) as f:
                mode = json.load(f).get("mode", "auto")
        except (OSError, ValueError, AttributeError):
            mode = "auto"
        self.mode = mode if mode in MODES else "auto"
        if self.mode == "auto":
            dark = self._gh0st_dark()
            dark = bool(dark) if dark is not None else False
        else:
            dark = self.mode == "dark"
        changed = dark != self.dark or force
        self.dark, self.p = dark, (DARK if dark else LIGHT)
        return changed

    def cycle(self):
        """Auto -> Light -> Dark, saved for every app. Returns a message."""
        self.mode = MODES[(MODES.index(self.mode) + 1) % len(MODES)]
        try:
            os.makedirs(os.path.dirname(THEME_FILE), exist_ok=True)
            tmp = THEME_FILE + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"mode": self.mode}, f)
            os.replace(tmp, THEME_FILE)
        except OSError:
            pass
        self.refresh(force=True)
        return {"auto": "Theme: Auto (follows " + ("Gh0st)" if os.path.exists(GH0ST_CONFIG) else "the system)"),
                "light": "Theme: Light", "dark": "Theme: Dark"}[self.mode]

    def __getitem__(self, role):
        if isinstance(role, tuple):
            return role
        return self.p[role]


T = _Theme()


# ------------------------------------------------------------- primitives
# Text is rendered through the font engine once, then stamped: on a small processor,
# rendering the same words every frame is most of the drawing time.
_BBOX, _MASK = {}, {}


def bbox(s, f=FONT):
    k = (s, id(f))
    v = _BBOX.get(k)
    if v is None:
        if len(_BBOX) > 6000:
            _BBOX.clear()
        v = _BBOX[k] = f.getbbox(s)
    return v


def text_w(d, s, f=FONT):
    return bbox(s, f)[2] if s else 0


def _mask(s, f):
    k = (s, id(f))
    m = _MASK.get(k)
    if m is None:
        if len(_MASK) > 1500:
            _MASK.clear()
        l, t, r, b = bbox(s, f)
        im = Image.new("L", (max(1, r - l), max(1, b - t)))
        ImageDraw.Draw(im).text((-l, -t), s, font=f, fill=255)
        m = _MASK[k] = (im, l)
    return m


def stamp(img, x, y, s, colour, f=FONT):
    """Draw text with its top-left at (x, y), from the cache."""
    if not s:
        return
    im, l = _mask(s, f)
    img.paste(colour, (int(x + l), int(y)), im)


def fit(d, s, f, width):
    if text_w(d, s, f) <= width:
        return s
    while s and text_w(d, s + "\u2026", f) > width:
        s = s[:-1]
    return s + "\u2026"


def text(d, x, y, s, role="text", f=FONT):
    """Text with its top at y (not the font's ascent line)."""
    if not s:
        return
    stamp(d._image, x, y, s, T[role], f)


def centered(d, y, s, f=FONT, role="text", x0=0, x1=W):
    s = fit(d, s, f, x1 - x0 - 8)
    if not s:
        return
    l, t, r, b = bbox(s, f)
    stamp(d._image, x0 + (x1 - x0 - (r - l)) // 2 - l, y, s, T[role], f)


def bevel(d, box, kind="raised"):
    """raised (button), sunken (field), thin_raised, thin_sunken (status panel), groove."""
    x0, y0, x1, y1 = box
    if kind == "raised":
        outer, inner = ("hilite", "dkshadow"), ("light", "shadow")
    elif kind == "sunken":
        outer, inner = ("shadow", "hilite"), ("dkshadow", "light")
    elif kind == "thin_raised":
        outer, inner = ("hilite", "shadow"), None
    elif kind == "thin_sunken":
        outer, inner = ("shadow", "hilite"), None
    else:                                                  # groove
        outer, inner = ("shadow", "hilite"), ("hilite", "shadow")
    tl, br = outer
    d.line((x0, y1, x0, y0, x1, y0), fill=T[tl])
    d.line((x1, y0, x1, y1, x0, y1), fill=T[br])
    if inner:
        tl, br = inner
        d.line((x0 + 1, y1 - 1, x0 + 1, y0 + 1, x1 - 1, y0 + 1), fill=T[tl])
        d.line((x1 - 1, y0 + 1, x1 - 1, y1 - 1, x0 + 1, y1 - 1), fill=T[br])


def _caption_button(d, x, y, glyph):
    box = (x, y, x + 15, y + 13)
    d.rectangle(box, fill=T["face"])
    bevel(d, box, "raised")
    c = T["text"]
    if glyph == "min":
        d.rectangle((x + 4, y + 9, x + 9, y + 10), fill=c)
    elif glyph == "max":
        d.rectangle((x + 3, y + 2, x + 11, y + 10), outline=c)
        d.line((x + 3, y + 3, x + 11, y + 3), fill=c)
    else:
        d.line((x + 4, y + 3, x + 10, y + 9), fill=c, width=2)
        d.line((x + 10, y + 3, x + 4, y + 9), fill=c, width=2)


APP_ICON = None


def use_icon(path):
    """The app's 16x16 icon for its title bar. Installed, assets/ sits beside
    main.py; in the source tree it sits one folder up, beside src/."""
    global APP_ICON
    here = os.path.dirname(os.path.dirname(path))
    for cand in (path, os.path.join(os.path.dirname(here), "assets", os.path.basename(path))):
        try:
            APP_ICON = Image.open(cand).convert("RGBA")
            return
        except OSError:
            continue
    APP_ICON = None


def battery_glyph(d, x, y, pct, charging):
    """A small battery for the title bar: outline, level, a bolt when charging."""
    white, low = T["title_text"], (255, 90, 80)
    d.rectangle((x, y, x + 17, y + 8), outline=white)
    d.rectangle((x + 18, y + 2, x + 19, y + 6), fill=white)                    # the terminal
    fill = 0 if pct is None else max(1, round(15 * pct / 100))
    colour = low if (pct is not None and pct < 15 and not charging) else white
    if fill:
        d.rectangle((x + 2, y + 2, x + 1 + fill, y + 6), fill=colour)
    if charging:                                                                # a lightning bolt
        bolt = [(x + 10, y - 1), (x + 6, y + 5), (x + 9, y + 5), (x + 7, y + 10), (x + 12, y + 3), (x + 9, y + 3)]
        d.polygon(bolt, fill=(255, 220, 0), outline=T["title_a"])


def window(title, icon=None, battery=None):
    """A maximised window: face colour, title bar with caption buttons.
    battery: (percent or None, charging) to show a battery in the title bar."""
    img = Image.new("RGB", (W, H), T["face"])
    d = ImageDraw.Draw(img)
    bevel(d, (0, 0, W - 1, H - 1), "raised")
    a, b = T["title_a"], T["title_b"]
    for x in range(3, W - 3):                              # the title gradient
        k = (x - 3) / (W - 7)
        d.line((x, 3, x, 3 + TITLE_H - 2), fill=tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3)))
    tx = 6
    if APP_ICON is not None:
        img.paste(APP_ICON, (5, 3), APP_ICON)
        tx = 25
    elif icon:
        icon(d, 5, 4)
        tx = 24
    room = W - tx - 60
    if battery is not None:
        pct, charging = battery
        label = "--" if pct is None else f"{pct}%"
        lw = text_w(d, label)
        bx0 = W - 4 - 16 * 3 - 8 - lw - 24
        battery_glyph(d, bx0, 3 + (TITLE_H - 2 - 9) // 2, pct, charging)
        stamp(img, bx0 + 23, 3 + (TITLE_H - 2 - 12) // 2, label,
              (255, 90, 80) if (pct is not None and pct < 15 and not charging) else T["title_text"])
        room = bx0 - tx - 6
    d.text((tx, 3 + (TITLE_H - 2 - 12) // 2 - 1), fit(d, title, BOLD, room), font=BOLD, fill=T["title_text"])
    bx = W - 4 - 16 * 3 - 2
    _caption_button(d, bx, 4, "min")
    _caption_button(d, bx + 16, 4, "max")
    _caption_button(d, bx + 34, 4, "close")
    return img, d


CLIENT_TOP = 3 + TITLE_H + 2                               # first free row under the title bar


def client_bottom(lines=1):
    return H - 4 - status_h(lines) - 1


def status_h(lines=1):
    return 4 + 14 * lines


def statusbar(d, lines, right=None, tone=None):
    """Key hints along the bottom; `right` is a status panel with a light."""
    if isinstance(lines, str):
        lines = [lines]
    h = status_h(len(lines))
    y0 = H - 3 - h
    rw = 0
    if right:
        rw = text_w(d, right, FONT) + 22
        box = (W - 4 - rw, y0, W - 4, H - 4)
        bevel(d, box, "thin_sunken")
        cy = y0 + h // 2
        if tone:
            d.ellipse((box[0] + 5, cy - 3, box[0] + 11, cy + 3), fill=T[tone], outline=T["dkshadow"])
        text(d, box[0] + (15 if tone else 6), y0 + (h - 12) // 2, right, "text")
    box = (3, y0, W - 6 - rw - (2 if right else 0), H - 4)
    bevel(d, box, "thin_sunken")
    for i, line in enumerate(lines):
        text(d, 7, y0 + 2 + 14 * i, fit(d, line, FONT, box[2] - box[0] - 8), "text")


def field(d, box, fill="window"):
    d.rectangle(box, fill=T[fill])
    bevel(d, box, "sunken")


def button(d, box, label, default=False, pressed=False, enabled=True):
    x0, y0, x1, y1 = box
    d.rectangle(box, fill=T["face"])
    if default:
        d.rectangle(box, outline=T["dkshadow"])
        x0, y0, x1, y1 = x0 + 1, y0 + 1, x1 - 1, y1 - 1
    bevel(d, (x0, y0, x1, y1), "sunken" if pressed else "raised")
    off = 1 if pressed else 0
    s = fit(d, label, FONT, x1 - x0 - 6)
    tw = text_w(d, s)
    tx, ty = x0 + (x1 - x0 - tw) // 2 + off, y0 + (y1 - y0 - 12) // 2 + off
    if not enabled:
        text(d, tx + 1, ty + 1, s, "hilite")
    text(d, tx, ty, s, "text" if enabled else "gray")


def scrollbar(d, x, y0, y1, first, count, total):
    d.rectangle((x, y0, x + 11, y1), fill=T["light"])
    for yy, up in ((y0, True), (y1 - 11, False)):
        box = (x, yy, x + 11, yy + 11)
        d.rectangle(box, fill=T["face"])
        bevel(d, box, "raised")
        cx, cy = x + 6, yy + 6
        pts = [(cx - 3, cy + 1), (cx + 3, cy + 1), (cx, cy - 2)] if up else [(cx - 3, cy - 1), (cx + 3, cy - 1), (cx, cy + 2)]
        d.polygon(pts, fill=T["text"])
    track0, track1 = y0 + 12, y1 - 12
    span = track1 - track0
    th = max(8, span * count // max(total, 1))
    ty = track0 + (span - th) * first // max(1, total - count)
    box = (x, ty, x + 11, ty + th)
    d.rectangle(box, fill=T["face"])
    bevel(d, box, "raised")


def listview(d, box, rows, sel, empty="", row_h=16, focus=True):
    """rows: [(left, right, enabled)] or [(left, right, enabled, role)]."""
    field(d, box)
    x0, y0, x1, y1 = box[0] + 2, box[1] + 2, box[2] - 2, box[3] - 2
    count = max(1, (y1 - y0) // row_h)
    if not rows:
        centered(d, y0 + (y1 - y0) // 2 - 7, empty, FONT, "gray", box[0], box[2])
        return
    first = min(max(0, sel - count // 2), max(0, len(rows) - count))
    scroll = len(rows) > count
    xr = x1 - (13 if scroll else 0)
    for i in range(first, min(len(rows), first + count)):
        y = y0 + (i - first) * row_h
        left, right, enabled = rows[i][:3]
        role = rows[i][3] if len(rows[i]) > 3 else None
        selected = i == sel and focus
        if selected:
            d.rectangle((x0, y, xr - 1, y + row_h - 1), fill=T["sel"])
        fg = "sel_text" if selected else ("text" if enabled else "gray")
        rw = text_w(d, right) if right else 0
        if right:
            text(d, xr - 4 - rw, y + 2, right, "sel_text" if selected else (role or ("text" if enabled else "gray")))
        text(d, x0 + 4, y + 2, fit(d, left, FONT, xr - x0 - 14 - rw), fg)
    if scroll:
        scrollbar(d, x1 - 11, y0, y1, first, count, len(rows))


def checkbox(d, x, y, checked, enabled=True):
    box = (x, y, x + 12, y + 12)
    field(d, box, "window" if enabled else "face")
    if checked:
        c = T["text"] if enabled else T["gray"]
        d.line((x + 3, y + 6, x + 5, y + 8, x + 9, y + 4), fill=c, width=2)


def progress(d, box, frac, role="chunk", chunk=8):
    field(d, box)
    x0, y0, x1, y1 = box[0] + 3, box[1] + 3, box[2] - 3, box[3] - 3
    end = x0 + int((x1 - x0) * max(0.0, min(1.0, frac)))
    x = x0
    while x + chunk - 2 <= end:
        d.rectangle((x, y0, x + chunk - 3, y1), fill=T[role])
        x += chunk
    if frac >= 0.999 and x < x1:
        d.rectangle((x, y0, x1, y1), fill=T[role])


def groupbox(d, box, label=""):
    x0, y0, x1, y1 = box
    bevel(d, (x0, y0 + 6, x1, y1), "groove")
    if label:
        tw = text_w(d, label)
        d.rectangle((x0 + 6, y0, x0 + 12 + tw, y0 + 12), fill=T["face"])
        text(d, x0 + 9, y0, label, "text")


def tooltip(d, msg, tone=None, lines=1):
    """A Win98 tooltip for passing messages, just above the status bar."""
    if not msg:
        return
    s = fit(d, msg, FONT, W - 30)
    tw = text_w(d, s)
    y1 = H - 3 - status_h(lines) - 3
    box = ((W - tw) // 2 - 8, y1 - 18, (W + tw) // 2 + 8, y1)
    d.rectangle((box[0] + 2, box[1] + 2, box[2] + 2, box[3] + 2), fill=T["shadow"])
    d.rectangle(box, fill=T["tip"], outline=T["dkshadow"])
    text(d, box[0] + 8, box[1] + 3, s, tone if tone and tone != "info" else "tip_text")


# ---------------------------------------------------------------- icons
def icon_info(d, x, y, size=28):
    d.ellipse((x, y, x + size, y + size), fill=T["info"], outline=T["dkshadow"])
    c = (255, 255, 255)
    m = x + size // 2
    d.ellipse((m - 2, y + size * 0.2, m + 2, y + size * 0.2 + 4), fill=c)
    d.rectangle((m - 2, y + size * 0.38, m + 2, y + size * 0.8), fill=c)


def icon_warning(d, x, y, size=28):
    d.polygon([(x + size // 2, y), (x + size, y + size), (x, y + size)], fill=(255, 210, 0), outline=T["dkshadow"])
    m = x + size // 2
    d.rectangle((m - 1, y + size * 0.32, m + 1, y + size * 0.7), fill=(0, 0, 0))
    d.rectangle((m - 1, y + size * 0.78, m + 1, y + size * 0.86), fill=(0, 0, 0))


def icon_error(d, x, y, size=28):
    d.ellipse((x, y, x + size, y + size), fill=(220, 0, 0), outline=T["dkshadow"])
    k = size * 0.3
    d.line((x + k, y + k, x + size - k, y + size - k), fill=(255, 255, 255), width=3)
    d.line((x + size - k, y + k, x + k, y + size - k), fill=(255, 255, 255), width=3)


def icon_question(d, x, y, size=28):
    d.ellipse((x, y, x + size, y + size), fill=T["info"], outline=T["dkshadow"])
    centered(d, y + 4, "?", BIG, (255, 255, 255), x, x + size)


ICONS = {"info": icon_info, "warning": icon_warning, "error": icon_error, "question": icon_question}


def dialog(title, kind, lines, buttons, default=0):
    """A message box over the desktop. buttons: ["D  Delete", "Esc  Cancel"]."""
    img = Image.new("RGB", (W, H), T["desktop"])
    d = ImageDraw.Draw(img)
    box = (14, 14, W - 15, H - 15)
    d.rectangle(box, fill=T["face"])
    bevel(d, box, "raised")
    a, b = T["title_a"], T["title_b"]
    for x in range(box[0] + 3, box[2] - 2):
        k = (x - box[0]) / (box[2] - box[0])
        d.line((x, box[1] + 3, x, box[1] + TITLE_H + 1), fill=tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3)))
    d.text((box[0] + 6, box[1] + 4), fit(d, title, BOLD, box[2] - box[0] - 30), font=BOLD, fill=T["title_text"])
    _caption_button(d, box[2] - 19, box[1] + 4, "close")
    ICONS[kind](d, box[0] + 14, box[1] + 32)
    y = box[1] + 32
    for line in lines:
        text(d, box[0] + 54, y, fit(d, line, FONT, box[2] - box[0] - 64), "text")
        y += 16
    n = len(buttons)
    bw = min(118, (box[2] - box[0] - 20 - 8 * (n - 1)) // max(1, n))
    total = n * bw + 8 * (n - 1)
    bx = box[0] + (box[2] - box[0] - total) // 2
    for i, label in enumerate(buttons):
        button(d, (bx, box[3] - 30, bx + bw, box[3] - 8), label, default=i == default)
        bx += bw + 8
    return img, d


def display(d, box, s, f=BIG, role="text"):
    """A sunken readout for a big number or the time."""
    field(d, box)
    l, t, r, b = bbox(s, f)
    x = box[0] + (box[2] - box[0] - (r - l)) // 2 - l
    y = box[1] + (box[3] - box[1] - (b - t)) // 2
    stamp(d._image, x, y, s, T[role], f)
