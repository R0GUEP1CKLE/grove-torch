"""An original pixel-art CardputerZero mascot that dances: left, middle, right."""
from PIL import Image, ImageDraw

W, H = 46, 36
LIMB = (0, 0, 0)                # thick black stick limbs
EYE = (40, 255, 90)             # terminal-green face
PANEL_GREY = (200, 200, 204)    # the square grey panel he dances in


def body(d, x, y, dark, face):
    """The device: 26 x 17, screen at the top, keyboard below."""
    if dark:                    # translucent black: smoky shell, the board showing through
        shell, hi, lo, keys, keyhi = (44, 44, 52), (92, 92, 106), (14, 14, 18), (70, 70, 80), (110, 110, 124)
    else:                       # light grey
        shell, hi, lo, keys, keyhi = (178, 180, 186), (236, 236, 240), (110, 112, 120), (140, 142, 150), (210, 210, 216)
    d.rectangle((x, y, x + 25, y + 16), fill=shell, outline=(0, 0, 0))
    d.line((x + 1, y + 1, x + 24, y + 1), fill=hi); d.line((x + 1, y + 1, x + 1, y + 15), fill=hi)
    d.line((x + 2, y + 15, x + 24, y + 15), fill=lo); d.line((x + 24, y + 2, x + 24, y + 15), fill=lo)
    if dark:                    # a peek at the circuit board inside
        for px, py, c in ((x + 20, y + 3, (40, 90, 60)), (x + 21, y + 3, (40, 90, 60)), (x + 20, y + 4, (40, 90, 60)),
                          (x + 22, y + 5, (170, 140, 60)), (x + 3, y + 13, (40, 90, 60)), (x + 4, y + 13, (170, 140, 60))):
            d.point((px, py), fill=c)
    # screen: centred and small; a clear row between the eyes and the mouth
    d.rectangle((x + 7, y + 2, x + 18, y + 8), fill=(0, 0, 0))
    d.rectangle((x + 9, y + 3, x + 10, y + 4), fill=EYE)                        # left eye, square
    if face == "wink":
        d.line((x + 15, y + 4, x + 16, y + 4), fill=EYE)                        # winking eye
    else:
        d.rectangle((x + 15, y + 3, x + 16, y + 4), fill=EYE)                   # right eye, square
    if face == "open":
        d.rectangle((x + 11, y + 6, x + 14, y + 7), fill=EYE)                   # singing
    else:
        d.line((x + 11, y + 7, x + 14, y + 7), fill=EYE)                        # flat smile with
        d.point((x + 10, y + 6), fill=EYE); d.point((x + 15, y + 6), fill=EYE)  # corners turned up
    d.rectangle((x + 21, y + 2, x + 22, y + 3), fill=(255, 140, 0))             # orange power key
    # keyboard: three rows of keys
    for row in range(3):
        for col in range(7):
            kx, ky = x + 3 + col * 3 + (row % 2), y + 10 + row * 2
            if kx + 1 < x + 24:
                d.line((kx, ky, kx + 1, ky), fill=keyhi if (row + col) % 3 else keys)


def limb(d, pts):
    d.line(pts, fill=LIMB, width=1)


def _seg(d, x, y, dx, dy, n):
    """A clean 2-pixel-thick run of n steps: straight or 45 degrees."""
    for i in range(n):
        d.rectangle((x + i * dx, y + i * dy, x + i * dx + 1, y + i * dy + 1), fill=LIMB)
    return x + (n - 1) * dx, y + (n - 1) * dy


def _hand(d, x, y):
    d.rectangle((x - 1, y - 1, x + 2, y + 2), fill=LIMB)


POSES = ["hop_left", "pump_a", "hop_right", "pump_b"]     # the loop, in order


def _limbs(kind, bx, by):
    """Arms and legs for one move, drawn facing right; mirroring gives the other side."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    floor = H - 2
    if kind == "hop":                       # in the air, hopping to the right
        x, y = _seg(d, bx + 26, by + 8, 1, -1, 4)        # near arm flung up
        x, y = _seg(d, x, y, 0, -1, 3)
        _hand(d, x, y - 1)
        x, y = _seg(d, bx - 2, by + 8, -1, 0, 2)         # far arm up and out
        x, y = _seg(d, x, y, -1, -1, 3)
        x, y = _seg(d, x, y, 0, -1, 2)
        _hand(d, x, y - 1)
        x, y = _seg(d, bx + 7, by + 17, -1, 1, 3)        # trailing leg, off the ground
        x, y = _seg(d, x, y, 0, 1, floor - 2 - y)
        _seg(d, x - 2, y, 1, 0, 3)
        x, y = _seg(d, bx + 17, by + 17, 1, 1, 5)        # leading leg kicked out
        _seg(d, x, y, 1, 0, 3)
    else:                                   # landed: right arm pumps up, left arm down
        x, y = _seg(d, bx + 26, by + 8, 1, -1, 3)
        x, y = _seg(d, x, y, 0, -1, 4)
        _hand(d, x, y - 1)
        x, y = _seg(d, bx - 2, by + 9, -1, 1, 5)
        _hand(d, x - 1, y + 1)
        x, y = _seg(d, bx + 7, by + 17, 0, 1, floor - by - 16)    # feet planted
        _seg(d, x - 2, floor, 1, 0, 3)
        x, y = _seg(d, bx + 17, by + 17, 0, 1, floor - by - 16)
        _seg(d, x, floor, 1, 0, 3)
    return lay


def frame(pose, dark):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cx = (W - 26) // 2
    if pose in ("hop_right", "hop_left"):
        rbx, by = cx + 2, 4                 # up in the air
        lay = _limbs("hop", rbx, by)
        if pose == "hop_right":
            bx, face = rbx, "open"
        else:                               # the exact mirror of hopping right
            bx, face = W - 26 - rbx, "open"
            lay = lay.transpose(Image.FLIP_LEFT_RIGHT)
    else:
        bx, by = cx, 7                      # landed, centred
        lay = _limbs("pump", bx, by)
        face = "smile" if pose == "pump_a" else "wink"
        if pose == "pump_b":
            lay = lay.transpose(Image.FLIP_LEFT_RIGHT)
    im.alpha_composite(lay)
    body(ImageDraw.Draw(im), bx, by, dark, face)
    return im


def sticker(im, colour=(255, 255, 255, 255)):
    """A one-pixel outline so he stays visible floating over any panel."""
    out = Image.new("RGBA", (im.width + 2, im.height + 2), (0, 0, 0, 0))
    src = im.load(); dst = out.load()
    for y in range(im.height):
        for x in range(im.width):
            if src[x, y][3]:
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        dst[x + 1 + dx, y + 1 + dy] = colour
    out.alpha_composite(im, (1, 1))
    return out


def strip(dark, scale=1):
    seq = POSES
    s = Image.new("RGBA", (W * 4, H), (0, 0, 0, 0))
    for i, p in enumerate(seq):
        s.alpha_composite(frame(p, dark), (i * W, 0))
    return s.resize((W * 4 * scale, H * scale), Image.NEAREST)


if __name__ == "__main__":
    sc, pad = 5, 8
    cell = max(W, H) * sc + pad * 2
    sheet = Image.new("RGB", (cell * 4 + 30, cell * 2 + 20), (0, 128, 128))
    for r, dark in enumerate((False, True)):
        for i, p in enumerate(POSES):
            sq = Image.new("RGBA", (cell, cell), PANEL_GREY + (255,))
            f = frame(p, dark).resize((W * sc, H * sc), Image.NEAREST)
            sq.alpha_composite(f, ((cell - f.width) // 2, (cell - f.height) // 2))
            sheet.paste(sq, (i * (cell + 10), r * (cell + 20)))
    sheet.save("preview.png")
    for p in POSES:
        b = frame(p, False).getbbox(); print(p, b, "fits" if b[0] >= 0 and b[2] <= W and b[3] <= H else "CLIPPED")
