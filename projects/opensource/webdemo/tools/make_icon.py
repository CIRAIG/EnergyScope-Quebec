"""Draws assets/icon.png (page) and assets/icon.ico (window, shortcut) (blue rounded square with "ES" over "QC"). Run once; the result is versioned."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "assets"
OUT.mkdir(exist_ok=True)
S = 1024  # drawn large, then reduced with LANCZOS: smooth edges at every size
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
# colours sampled from the Swiss EnergyScope logo: grey, blue, orange, lime green
GREY, BLUE, ORANGE, GREEN = "#57565c", "#00a7e1", "#f36b21", "#cddb28"
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=220, fill=255)
d.rounded_rectangle((0, 0, S - 1, S - 1), radius=220, fill=GREY)
band = Image.new("RGBA", (S, S), (0, 0, 0, 0))
bd = ImageDraw.Draw(band)
import math

ANG = [0, 22, 44, 66]  # fan of three wedges leaving the bottom-left corner, widening to the right
FONT_PTS = 320
_f = None
for _n in ("arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "Helvetica.ttc"):
    try:
        _f = ImageFont.truetype(_n, FONT_PTS)
        break
    except OSError:
        pass
_f = _f or ImageFont.load_default(FONT_PTS)
_probe = Image.new("L", (S, S), 0)
ImageDraw.Draw(_probe).text((S / 2, 385), "ES", font=_f, fill=255, anchor="mm")
_l, _t, _r, _b = _probe.crop(
    (0, 0, S // 2, S)
).getbbox()  # the E alone (the S overshoots the top by a few pixels)                                         # real ink box (textbbox would include the font's empty margins)      # ink box of "ES": its top-left corner is where the grey / blue line must pass
ANG[3] = math.degrees(math.atan2(S - _t, _l))


def ray(deg, far=3 * S):
    return (far * math.cos(math.radians(deg)), S - far * math.sin(math.radians(deg)))


for c, (a0, a1) in zip((GREEN, ORANGE, BLUE), zip(ANG, ANG[1:])):  # lowest wedge first
    bd.polygon([(0, S), ray(a0), ray(a1)], fill=c)
im.paste(band, (0, 0), Image.composite(band.getchannel("A"), Image.new("L", (S, S), 0), mask))
font = None
for f in ("arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "Helvetica.ttc"):
    try:
        font = ImageFont.truetype(f, 320)
        break
    except OSError:
        pass
font = font or ImageFont.load_default(320)
for txt, cy in (("ES", 385), ("QC", 640)):
    d.text((S / 2, cy), txt, font=font, fill="white", anchor="mm")
LAN = Image.Resampling.LANCZOS
im.resize((256, 256), LAN).save(OUT / "icon.png")  # page favicon
sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]  # window / shortcut icon: Windows picks the size it needs
imgs = [im.resize((n, n), LAN) for n in sizes]
imgs[-1].save(OUT / "icon.ico", sizes=[(n, n) for n in sizes], append_images=imgs[:-1])
