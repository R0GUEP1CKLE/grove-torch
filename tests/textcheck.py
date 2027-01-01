"""Import before rendering: records any text drawn smaller than 12px or off-screen."""
from PIL import ImageDraw
problems = []
_orig = ImageDraw.ImageDraw.text
def text(self, xy, txt, fill=None, font=None, *a, **k):
    if getattr(self, "mode", None) == "L" or getattr(getattr(self, "_image", None), "mode", None) == "L":
        return _orig(self, xy, txt, fill, font, *a, **k)     # the text cache's own tight masks
    if font is not None and getattr(font, "size", 12) < 12:
        problems.append(f"font {font.size}px: {txt!r}")
    if font is not None:
        l, t, r, b = self.textbbox(xy, txt, font=font)
        w = self.im.size[0]
        if l < 2 or r > w - 2:
            problems.append(f"off-screen ({l}..{r} of {w}): {txt!r}")
    return _orig(self, xy, txt, fill, font, *a, **k)
ImageDraw.ImageDraw.text = text
