#!/usr/bin/env python3
"""
"Nine seconds before the deadline" - a 1080x1920 / 30fps vertical short for the
make.fun bounty post-x-nine-seconds-before-the-20261129-0600.

Every frame is drawn with PIL and piped as raw RGB into ffmpeg; the official
make.fun 9:16 referral end card (VP9/alpha webm) is then laid over the last 2.5 s
with the drawbox/drawtext recipe from https://make.fun/press/llms.txt, and the
referral code is typed into the card's field.

Usage:
  python3 make_video.py --preview 0.8,3.4,8.0,10.4,12.2,14.0
  python3 make_video.py --render
"""

import argparse
import math
import os
import subprocess
import sys
import urllib.request
from collections import OrderedDict
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ------------------------------------------------------------------ constants

W, H = 1080, 1920
FPS = 30
DUR = 18.0
NFRAMES = int(round(DUR * FPS))          # 540

START_C = 1.6                            # countdown starts here
C0 = 10.0                                # ... at 10.0 s
LOCK_T = START_C + C0                    # 11.6 s -> 0.0
CARD_LEN = 2.5
CARD_T = DUR - CARD_LEN                  # 15.5 s
CODE = "akgb107m"

X0, X1 = 120, 960
CX = 540

INK = (8, 4, 13)
BG_TOP = (19, 6, 27)
BG_BOT = (5, 2, 9)
MAG = (196, 28, 131)
HOT = (255, 58, 168)
PUR = (124, 58, 237)
WHITE = (250, 246, 252)
DIM = (152, 134, 170)
DIM2 = (108, 92, 126)
PANEL = (25, 11, 35, 232)
LINE = (196, 28, 131, 90)

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")

# The card and the two fonts are fetched from make.fun's press kit when missing,
# so the clip can be rebuilt from this repository alone.
PRESS = {
    "card9x16.webm": "https://make.fun/press/referral-card/9x16/makefun-card-9x16-transparent.webm",
    "JetBrainsMono-Bold.ttf": "https://raw.githubusercontent.com/JetBrains/JetBrainsMono/master/fonts/ttf/JetBrainsMono-Bold.ttf",
    "Inter.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/inter/Inter%5Bopsz,wght%5D.ttf",
}


def ensure_assets():
    os.makedirs(ASSETS, exist_ok=True)
    for name, url in PRESS.items():
        path = os.path.join(ASSETS, name)
        if not os.path.exists(path) or os.path.getsize(path) < 1024:
            print("fetching", url, flush=True)
            urllib.request.urlretrieve(url, path)


ensure_assets()
BASE = os.path.join(HERE, "build", "base.mp4")
OUT = os.path.join(HERE, "video.mp4")

# -------------------------------------------------------------------- fonts


@lru_cache(maxsize=None)
def inter(size, weight=800, opsz=32):
    f = ImageFont.truetype(os.path.join(ASSETS, "Inter.ttf"), size)
    f.set_variation_by_axes([opsz, weight])
    return f


@lru_cache(maxsize=None)
def mono(size):
    return ImageFont.truetype(os.path.join(ASSETS, "JetBrainsMono-Bold.ttf"), size)


@lru_cache(maxsize=None)
def cjk(size):
    return ImageFont.truetype(
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", size, index=2
    )


def tracked(d, xy, s, font, fill, tracking=0.0, anchor="ls"):
    """Draw text with letter-spacing; y is the baseline for anchor 'ls'."""
    x, y = xy
    if anchor[0] == "m":
        total = sum(font.getlength(c) for c in s) + tracking * max(0, len(s) - 1)
        x -= total / 2
    elif anchor[0] == "r":
        total = sum(font.getlength(c) for c in s) + tracking * max(0, len(s) - 1)
        x -= total
    for ch in s:
        d.text((x, y), ch, font=font, fill=fill, anchor="ls")
        x += font.getlength(ch) + tracking


def label(d, xy, s, color=DIM, size=20, track=2.4, anchor="ls"):
    """Uppercase mono label; Chinese characters fall through to Noto Sans CJK."""
    s = s.upper()
    total = sum((cjk(size) if ord(ch) > 0x2E7F else mono(size)).getlength(ch) + track
                for ch in s) - track
    x, y = xy
    if anchor[0] == "m":
        x -= total / 2
    elif anchor[0] == "r":
        x -= total
    for ch in s:
        f = cjk(size) if ord(ch) > 0x2E7F else mono(size)
        d.text((x, y), ch, font=f, fill=color, anchor="ls")
        x += f.getlength(ch) + track


# --------------------------------------------------------------- glow text

_glow_cache = OrderedDict()
_glow_cache_max = 8


def glow_layer(s, font, color, anchor, glow, radius, strength, opacity=1.0):
    key = (s, font.size, font.getname(), color, anchor, glow, radius, strength, opacity)
    hit = _glow_cache.get(key)
    if hit is not None:
        _glow_cache.move_to_end(key)
        return hit

    pad = radius * 2 + 12
    bbox = font.getbbox(s, anchor=anchor)
    w = int(bbox[2] - bbox[0]) + int(pad) * 2
    h = int(bbox[3] - bbox[1]) + int(pad) * 2
    glyph = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glyph)
    gd.text((pad - bbox[0], pad - bbox[1]), s, font=font, fill=color + (255,), anchor=anchor)

    alpha = glyph.getchannel("A").filter(ImageFilter.GaussianBlur(radius))
    glow_img = Image.new("RGBA", (w, h), glow + (0,))
    glow_img.putalpha(alpha.point(lambda v: int(v * strength)))
    layer = Image.alpha_composite(glow_img, glyph)
    if opacity < 1.0:
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * opacity)))
    val = (layer, bbox, pad)
    _glow_cache[key] = val
    if len(_glow_cache) > _glow_cache_max:
        _glow_cache.popitem(last=False)
    return val


def glow_text(img, xy, s, font, color=WHITE, anchor="mm", glow=HOT,
              radius=16, strength=0.85, opacity=1.0):
    layer, bbox, pad = glow_layer(s, font, color, anchor, glow, radius, strength, opacity)
    x = int(xy[0] + bbox[0] - pad)
    y = int(xy[1] + bbox[1] - pad)
    img.paste(layer, (x, y), layer)


# ---------------------------------------------------------------- backdrop

def build_background():
    top, bot = BG_TOP, BG_BOT
    col = Image.new("RGB", (1, H))
    px = col.load()
    for y in range(H):
        f = y / (H - 1)
        px[0, y] = tuple(int(top[i] + (bot[i] - top[i]) * f) for i in range(3))
    bg = col.resize((W, H), Image.BILINEAR)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for cx, cy, r, c, a in (
        (540, 720, 720, MAG, 85),
        (900, 300, 460, PUR, 55),
        (140, 1450, 520, MAG, 30),
        (540, 1780, 480, PUR, 26),
    ):
        gd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=c + (a,))
    glow = glow.filter(ImageFilter.GaussianBlur(110))
    bg = Image.alpha_composite(bg.convert("RGBA"), glow).convert("RGB")

    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for y in range(0, H, 64):
        gd.line((0, y, W, y), fill=(255, 90, 190, 9))
    for x in range(0, W, 64):
        gd.line((x, 0, x, H), fill=(255, 90, 190, 7))
    # a few brighter measured ticks along the left edge
    for y in range(240, 1760, 160):
        gd.line((28, y, 40, y), fill=(255, 90, 190, 70))
    bg = Image.alpha_composite(bg.convert("RGBA"), grid).convert("RGB")

    # scanlines
    scan = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scan)
    for y in range(0, H, 3):
        sd.line((0, y, W, y), fill=(0, 0, 0, 16))
    # vignette
    vig = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse((-330, -260, W + 330, H + 260), fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(120))
    dark = Image.new("RGBA", (W, H), (4, 1, 7, 255))
    dark.putalpha(vig.point(lambda v: int((255 - v) * 0.72)))
    scan = Image.alpha_composite(scan, dark)
    return bg, scan


def build_frame_base():
    """Static HUD furniture: corner brackets + section rules."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for x, y, sx, sy in ((96, 84, 1, 1), (984, 84, -1, 1), (96, 1836, 1, -1), (984, 1836, -1, -1)):
        d.line((x, y, x + 34 * sx, y), fill=(255, 58, 168, 90), width=2)
        d.line((x, y, x, y + 34 * sy), fill=(255, 58, 168, 90), width=2)
    d.line((X0, 210, X1, 210), fill=(196, 28, 131, 60), width=2)
    d.line((X0, 1858, X1, 1858), fill=(196, 28, 131, 50), width=2)
    return lay


# ------------------------------------------------------------- animation utils

def clamp(v, a=0.0, b=1.0):
    return a if v < a else b if v > b else v


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def lerp(a, b, p):
    return a + (b - a) * p


def fmt_int(n):
    return f"{int(round(n)):,}"


def hexs(c):
    return "#%02x%02x%02x" % c


# --------------------------------------------------------------- story data

GHOST = dict(key="ghost", title="GHOST PROTOCOL", handle="@0xghost", dur=28, start=97.4, drift=0.2)
DEADLINE = dict(key="deadline", title="DEADLINE DROP", handle="@cutclvb", dur=19, start=96.1, drift=0.3)
DOOR = dict(key="door", title="THE DOOR AT 23:59", handle="@nightshift", dur=31, start=92.2, drift=0.2)
LASTFRAME = dict(key="lastframe", title="LAST FRAME", handle="@framebyframe", dur=24, start=94.7, drift=0.2)
CUT7 = dict(key="cut7", title="CUT #7", handle="@one_take", dur=17, start=90.8, drift=0.15)

GHOST["curve"] = [(0.0, 97.4), (DUR, 97.6)]
DEADLINE["curve"] = [(0.0, 96.1), (DUR, 96.4)]
LASTFRAME["curve"] = [(0.0, 94.7), (DUR, 94.9)]
CUT7["curve"] = [(0.0, 90.8), (DUR, 90.95)]
DOOR["curve"] = [(0.0, 92.2), (8.1, 92.2), (8.9, 95.3), (DUR, 95.5)]

NINE = dict(key="nine", title="NINE SECONDS", handle="@moonic486", dur=22, start=61.2)
NINE["curve"] = [
    (9.0, 61.2), (7.0, 70.5), (5.0, 80.0), (3.5, 88.5), (3.0, 91.0),
    (2.6, 92.8), (2.2, 94.4), (1.7, 96.0), (1.2, 97.4), (0.5, 99.2), (0.0, 99.8),
]

ROSTER = [GHOST, DEADLINE, DOOR, LASTFRAME, CUT7, NINE]

ARRIVALS = [
    ("DUST MOTES", 26), ("SIXTEEN FRAMES", 18), ("PAPER GHOST", 24),
    ("NIGHT SHIFT", 29), ("THE CUT", 21), ("HALF A SECOND", 16),
    ("REDLINE", 27), ("STILL HERE", 19), ("TAPE 09", 30),
    ("CLOSING CREDITS", 23), ("RUN IT BACK", 20), ("BEFORE MIDNIGHT", 25),
    ("ONE TAKE", 15), ("FINAL FRAME", 28),
]
ARRIVAL_C = [9.90, 9.84, 9.78, 9.72, 9.66, 9.60, 9.54, 9.48, 9.42, 9.36, 9.30, 9.22, 9.14, 9.06]
NINE_ARRIVAL_C = 9.0
N_START = 1847
N_FINAL = N_START + len(ARRIVALS) + 1  # 1862


def curve_at(curve, t):
    """piecewise smoothstep interpolation of (time, value) points."""
    if t <= curve[0][0]:
        return curve[0][1]
    for (t0, v0), (t1, v1) in zip(curve, curve[1:]):
        if t <= t1:
            p = smooth((t - t0) / max(1e-6, t1 - t0))
            return lerp(v0, v1, p)
    return curve[-1][1]


def nine_score(c):
    # curve keyed by seconds left, walked from 9.0 down to 0.0
    curve = NINE["curve"]
    c = clamp(c, 0.0, 9.0)
    if c >= curve[0][0]:
        return curve[0][1]
    for (c0, v0), (c1, v1) in zip(curve, curve[1:]):
        if c >= c1:
            p = smooth((c0 - c) / max(1e-6, c0 - c1))
            return lerp(v0, v1, p)
    return curve[-1][1]


def score_of(e, t):
    if e is NINE:
        c = max(0.0, C0 - (t - START_C))
        return nine_score(c)
    return curve_at(e["curve"], t)


def countdown(t):
    return max(0.0, C0 - (t - START_C))


def entry_count(t):
    n = N_START
    for c in ARRIVAL_C:
        if t >= START_C + (C0 - c):
            n += 1
    if t >= START_C + (C0 - NINE_ARRIVAL_C):
        n += 1
    return min(n, N_FINAL)


# --------------------------------------------------------------- draw helpers

def panel(d, box, r=16, fill=PANEL, border=LINE, wid=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=border, width=wid)


def chip(d, xy, text, fg=HOT, bg=(196, 28, 131, 40), size=18, pad=8):
    f = mono(size)
    w = f.getlength(text)
    x, y = xy
    d.rounded_rectangle((x, y, x + w + pad * 2, y + size + pad * 1.5), radius=6,
                        fill=bg, outline=(255, 58, 168, 120), width=1)
    d.text((x + pad, y + size * 0.95), text, font=f, fill=fg, anchor="ls")
    return w + pad * 2


# -------------------------------------------------------------------- scenes

def draw_open(img, d, t, base):
    """0.0 - 1.6: the hook, on the same broadcast furniture as the board."""
    img.paste(base, (0, 0), base)
    for i in range(5):
        p = smooth((t - i * 0.04) / 0.34)
        if p <= 0:
            continue
        yy = 470 + i * 168
        x1 = max(0, int(lerp(-200, W + 60, p)))
        d.rectangle((0, yy, x1, yy + 3), fill=(255, 58, 168, 30))

    a1 = 0.92 + 0.08 * smooth(t / 0.10)
    if a1 > 0:
        f = inter(268, 900, 20)
        yy = 648 + int((1 - a1) * 26)
        d.text((X0, yy), "NINE", font=f, fill=WHITE + (int(255 * a1),), anchor="ls")

    a2 = 0.92 + 0.08 * smooth((t - 0.02) / 0.10)
    if a2 > 0:
        f = inter(186, 900, 20)
        tw = f.getlength("SECONDS")
        if tw > X1 - X0:
            f = inter(int(186 * (X1 - X0) / tw), 900, 20)
        yy = 892 + int((1 - a2) * 26)
        d.text((X0, yy), "SECONDS", font=f, fill=HOT + (int(255 * a2),), anchor="ls")

    a3 = 0.92 + 0.08 * smooth((t - 0.03) / 0.10)
    if a3 > 0:
        label(d, (X0, 980), "BEFORE THE DEADLINE", (222, 206, 234, int(255 * a3)), 27, 6.5)
        d.text((X0, 1034), "截榜前最后 10 秒", font=cjk(34), fill=(210, 188, 226, int(255 * a3)), anchor="ls")

    a4 = 0.92 + 0.08 * smooth((t - 0.04) / 0.10)
    if a4 > 0:
        yy = 1126
        d.rounded_rectangle((X0, yy, X0 + 500, yy + 76), radius=38,
                            fill=(196, 28, 131, int(52 * a4)),
                            outline=(255, 58, 168, int(170 * a4)), width=2)
        d.text((X0 + 34, yy + 50), "$100", font=inter(42, 900, 32), fill=WHITE + (int(255 * a4),), anchor="ls")
        d.text((X0 + 158, yy + 48), "POOL", font=mono(20), fill=(255, 180, 220, int(255 * a4)), anchor="ls")
        d.text((X0 + 268, yy + 48), "·  50 WINNERS", font=mono(20), fill=(255, 180, 220, int(255 * a4)), anchor="ls")

    a5 = 0.92 + 0.08 * smooth((t - 0.05) / 0.10)
    if a5 > 0:
        label(d, (X0, 1290), "THE FINAL TEN SECONDS", (196, 168, 214, int(230 * a5)), 18, 3.2)
        if a5 > 0.55:
            glow_text(img, (540, 1550), "10.0", mono(264), HOT,
                      "mm", MAG, 24, 0.6, opacity=0.42)
        label(d, (X0, 1748), "10.0 → 00.0  ·  1,862 ENTRIES  ·  ONE LOCK", (196, 152, 210, int(220 * a5)), 17, 2.2)
        d.line((X0, 1782, X1, 1782), fill=(196, 28, 131, int(70 * a5)), width=2)

    # exit wipe
    if t > 1.34:
        p = smooth((t - 1.34) / 0.26)
        for i in range(16):
            h = 1920 / 16
            x = max(1, int(lerp(-W, W, p)))
            d.rectangle((0, i * h, x, i * h + h / 2 + 1), fill=(8, 4, 13, 255))
            d.rectangle((max(0, x - 40), i * h, x, i * h + h / 2 + 1), fill=(255, 58, 168, 140))


def draw_header(img, d, t, count):
    # wordmark
    d.text((X0, 150), "make", font=inter(46, 800, 32), fill=WHITE, anchor="ls")
    xw = X0 + inter(46, 800, 32).getlength("make")
    fw = inter(46, 800, 32)
    wd = fw.getlength(".")
    d.text((xw, 150), ".", font=fw, fill=HOT, anchor="ls")
    d.text((xw + wd, 150), "fun", font=fw, fill=WHITE, anchor="ls")
    label(d, (X0, 190), "BOUNTY / NINE SECONDS BEFORE THE DEADLINE", DIM2, 17, 2.4)

    # live pill
    on = (t * 1.6) % 1.0 < 0.62
    d.rounded_rectangle((808, 108, 960, 152), radius=22, fill=(48, 8, 32, 230),
                        outline=(255, 58, 168, 190), width=2)
    d.ellipse((830, 122, 844, 136), fill=(255, 58, 168, 255 if on else 60))
    d.text((858, 139), "LIVE", font=mono(24), fill=(255, 120, 195), anchor="ls")


def draw_stake(img, d, t):
    panel(d, (X0, 236, X1, 420), 18)
    label(d, (X0 + 32, 272), "PRIZE POOL / 奖池", (196, 168, 214), 19, 2.2)
    f100 = inter(104, 900, 40)
    d.text((X0 + 32, 380), "$100", font=f100, fill=WHITE, anchor="ls")
    w100 = f100.getlength("$100")
    label(d, (X0 + 32 + w100 + 18, 356), "USDC", (196, 152, 210), 15, 1.4)
    label(d, (X0 + 32 + w100 + 18, 380), "SOLANA", DIM2, 13, 1.2)

    d.line((604, 266, 604, 390), fill=(196, 28, 131, 70), width=2)
    label(d, (636, 272), "PAID PLACES / 名额", (196, 168, 214), 19, 2.2)
    f50 = inter(104, 900, 40)
    d.text((630, 380), "50", font=f50, fill=HOT, anchor="ls")
    w50 = f50.getlength("50")
    label(d, (630 + w50 + 16, 356), "WINNERS", (255, 140, 200), 16, 1.6)
    label(d, (630 + w50 + 16, 380), "TOP 50 PAID", DIM2, 13, 1.2)


def draw_countdown(img, d, t):
    c = countdown(t)
    locked = t >= LOCK_T
    label(d, (X0, 468), "TIME TO LOCK / 距截榜", (196, 168, 214), 20, 2.6)
    if not locked:
        label(d, (X1, 468), "T−" + f"{c:04.1f}", HOT, 20, 1.6, "rs")
    else:
        label(d, (X1, 468), "T−00.0", HOT, 20, 1.6, "rs")

    # tick marks and rail
    for i in range(11):
        x = X0 + (X1 - X0) * i / 10
        hh = 10 if i % 5 else 16
        d.line((x, 500, x, 500 - hh), fill=(255, 58, 168, 90), width=2)

    text = f"{c:.1f}"
    f = mono(318)
    if locked:
        color, glow, rad = (146, 34, 100), MAG, 18
    elif c <= 3.0:
        pulse = 0.5 + 0.5 * math.sin((t - LOCK_T) * 12)
        color, glow, rad = (255, 235, 250), HOT, 22 + 10 * pulse
    else:
        color, glow, rad = WHITE, HOT, 20

    # per-second thump
    frac = c - math.floor(c)
    thump = math.exp(-frac * 9.0) if not locked else 0.0
    # glitch split in the last second
    if (not locked) and c <= 1.0 and int(t * 30) % 5 == 0:
        for dx, col in ((-7, MAG), (7, PUR)):
            glow_text(img, (CX + dx, 700), text, f, col, "mm", col, 10, 0.55)

    glow_text(img, (CX, 700), text, f, color, "mm", glow, rad, 0.95 if c <= 3 else 0.75)

    # progress rail
    y = 872
    d.rounded_rectangle((X0, y, X1, y + 10), radius=5, fill=(255, 255, 255, 26))
    p = c / C0
    if p > 0.003:
        xr = X0 + int((X1 - X0) * p)
        d.rounded_rectangle((X0, y, xr, y + 10), radius=5,
                            fill=(255, 58, 168, 255) if c > 3 else (255, 120, 200, 255))
        d.rectangle((max(X0, xr - 5), y - 6, xr, y + 16), fill=(255, 235, 250, 230))
    # scale labels
    label(d, (X0, 906), "10.0", DIM2, 15, 0)
    label(d, (X1, 906), "0.0 = LOCK", DIM2, 15, 0, "rs")


def draw_banner(img, d, t):
    top, bot = 940, 1072
    if t < START_C + (C0 - NINE_ARRIVAL_C):
        d.rounded_rectangle((X0, top, X1, bot), radius=14, fill=(18, 8, 26, 210),
                            outline=(196, 28, 131, 55), width=2)
        blink = int(t * 2.4) % 2 == 0
        label(d, (X0 + 28, top + 50), "AWAITING THE FINAL ENTRY", DIM, 21, 3.0)
        d.text((X0 + 28, top + 92), "等待最后一条…", font=cjk(30), fill=(170, 148, 190), anchor="ls")
        if blink:
            d.rectangle((X0 + 300, top + 66, X0 + 314, top + 96), fill=(255, 58, 168, 230))
        label(d, (X1 - 28, top + 50), "FINAL COUNT 1,862", DIM2, 15, 1.8, "rs")
        return

    locked = t >= LOCK_T
    arrival_t = START_C + (C0 - NINE_ARRIVAL_C)
    flash = 1.0 if (locked and t < LOCK_T + 0.18) or (arrival_t <= t < arrival_t + 0.14) else 0.0
    fill = (60, 6, 40, 244) if locked else (36, 8, 38, 238)
    border = (255, 120, 200, 220) if locked else (255, 58, 168, 150)
    d.rounded_rectangle((X0, top, X1, bot), radius=14, fill=fill, outline=border,
                        width=3 if locked else 2)
    if flash:
        d.rounded_rectangle((X0, top, X1, bot), radius=14, fill=(255, 255, 255, 90))

    # vertical-short thumbnail
    th = (X0 + 22, top + 18, X0 + 22 + 78, bot - 18)
    d.rounded_rectangle(th, radius=7, fill=(196, 28, 131, 255))
    for i in range(9):
        yy = th[1] + (th[3] - th[1]) * i / 8
        d.line((th[0], yy, th[2], yy + 22), fill=(255, 255, 255, 12))
    d.polygon([(th[0] + 30, th[1] + 40), (th[0] + 30, th[1] + 70), (th[0] + 54, th[1] + 55)],
              fill=(255, 255, 255, 235))
    d.text((th[2] - 6, th[3] - 8), "22s", font=mono(15), fill=(255, 255, 255, 235), anchor="rs")

    tx = th[2] + 22
    if locked:
        label(d, (tx, top + 34), "FINAL #1  ·  LOCKED AT 0.0", (255, 190, 225), 17, 1.8)
        d.text((tx, top + 76), "NINE SECONDS", font=inter(36, 800, 32), fill=WHITE, anchor="ls")
        d.text((tx, top + 110), "22s vertical short · in with 9.0s left",
               font=mono(17), fill=(228, 200, 240), anchor="ls")
        d.text((X1 - 26, top + 50), "$20", font=inter(46, 900, 32), fill=WHITE, anchor="rs")
        label(d, (X1 - 26, top + 96), "1st PLACE", (255, 190, 225), 15, 1.8, "rs")
    else:
        label(d, (tx, top + 34), "LAST ENTRY IN · 关门前 9.0 秒", (255, 190, 225), 17, 1.6)
        d.text((tx, top + 76), "NINE SECONDS", font=inter(36, 800, 32), fill=WHITE, anchor="ls")
        d.text((tx, top + 110), "22s vertical short · @moonic486",
               font=mono(17), fill=(228, 200, 240), anchor="ls")
        # live rank
        c = countdown(t)
        ents = {e["key"]: score_of(e, t) for e in ROSTER}
        rank = 1 + sum(1 for k, v in ents.items() if k != "nine" and v > ents["nine"])
        scripted = int(round(lerp(50, 6, smooth((9.0 - c) / 6.4))))
        shown = rank if rank <= 5 else max(rank, scripted)
        d.text((X1 - 26, top + 52), f"#{shown:02d}", font=mono(46), fill=(255, 235, 250), anchor="rs")
        label(d, (X1 - 26, top + 96), f"SCORE {ents['nine']:.1f}", (255, 170, 215), 15, 1.2, "rs")



def draw_board(img, d, t, count):
    if t >= LOCK_T:
        label(d, (X0, 1110), "FINAL LEADERBOARD / 最终排名", (255, 170, 215), 20, 2.6)
    else:
        label(d, (X0, 1110), "LIVE LEADERBOARD / 实时排名", (196, 168, 214), 20, 2.6)
    # count
    d.text((X1, 1110), fmt_int(count), font=mono(26), fill=WHITE, anchor="rs")
    label(d, (X1 - 96, 1110), "ENTRIES", DIM2, 15, 1.8, "rs")

    rows_top = 1130
    row_h, gap = 80, 10

    ents = [(score_of(e, t), e) for e in ROSTER]
    ents.sort(key=lambda p: (-p[0], p[1]["title"]))
    order = {e["key"]: i for i, (_, e) in enumerate(ents)}

    # smooth slot assignment
    if not hasattr(draw_board, "slots"):
        draw_board.slots = {e["key"]: float(order[e["key"]]) for e in ROSTER}
        draw_board.alpha = {e["key"]: (1.0 if order[e["key"]] < 5 else 0.0) for e in ROSTER}
    dt = 1.0 / FPS
    for e in ROSTER:
        target = float(order[e["key"]])
        draw_board.slots[e["key"]] += (target - draw_board.slots[e["key"]]) * min(1.0, dt * 9.0)
        ta = 1.0 if target < 4.6 else 0.0
        draw_board.alpha[e["key"]] += (ta - draw_board.alpha[e["key"]]) * min(1.0, dt * 7.0)

    for e in ROSTER:
        slot = draw_board.slots[e["key"]]
        a = clamp(draw_board.alpha[e["key"]])
        if a < 0.02 or slot > 5.6:
            continue
        y = rows_top + slot * (row_h + gap)
        x0 = X0
        x1 = X1
        sc = score_of(e, t)
        is_nine = e is NINE
        locked = t >= LOCK_T
        if is_nine:
            fill_rgb, fill_a = (196, 28, 131), (78 if locked else 54)
            border_rgb, border_a = (255, 90, 190), 210
        else:
            fill_rgb, fill_a = (255, 255, 255), 9
            border_rgb, border_a = (255, 255, 255), 22
        d.rounded_rectangle((x0, y, x1, y + row_h), radius=12,
                            fill=fill_rgb + (int(fill_a * a),),
                            outline=border_rgb + (int(border_a * a),),
                            width=2 if is_nine else 1)
        ai = int(255 * a)
        rank = order[e["key"]] + 1
        rc = HOT if rank == 1 else (210, 190, 225, ai)
        d.text((x0 + 20, y + 38), f"{rank:02d}", font=mono(26), fill=rc, anchor="ls")
        d.text((x0 + 78, y + 36), e["title"], font=inter(30, 750, 32),
               fill=WHITE + (ai,), anchor="ls")
        d.text((x0 + 78, y + 64), f"{e['handle']} · {e['dur']}s", font=mono(15),
               fill=(170, 150, 190, int(ai * 0.95)), anchor="ls")
        d.text((x1 - 22, y + 38), f"{sc:.1f}", font=mono(29),
               fill=(WHITE if rank == 1 else (228, 210, 240)) + (ai,), anchor="rs")
        # score bar
        bw = int((x1 - x0 - 130) * clamp((sc - 55) / 45))
        d.rectangle((x0 + 22, y + row_h - 9, x0 + 22 + int(bw * 0.94), y + row_h - 7),
                    fill=(HOT if is_nine else (196, 28, 131)) + (int(95 * a),))
        if is_nine and locked:
            label(d, (x1 - 22, y + 64), "FINAL #1", (255, 210, 235, ai), 12, 1.4, "rs")


def draw_feed(img, d, t):
    """The last few submissions, as a wire feed."""
    lines = []
    for i, c in enumerate(ARRIVAL_C):
        tt = START_C + (C0 - c)
        if t >= tt:
            title, dur = ARRIVALS[i]
            lines.append((tt, f"T−{c:04.1f}", f"#{N_START + 1 + i}", title, f"{dur}s"))
    if t >= START_C + (C0 - NINE_ARRIVAL_C):
        (title, dur) = ("NINE SECONDS", 22)
        lines.append((START_C + 1.0, f"T−{NINE_ARRIVAL_C:04.1f}", f"#{N_FINAL}", title, f"{dur}s"))
    if t >= LOCK_T:
        lines.append((LOCK_T, "T−00.0", "LOCKED", f"{N_FINAL} ENTRIES · 50 PAID", ""))

    lines = lines[-4:]
    y = 1600
    label(d, (X0, y), "SUBMISSION WIRE / 提交流水", DIM2, 14, 2.2)
    for i, (tt, ts, num, title, dur) in enumerate(lines):
        yy = y + 30 + i * 27
        newest = i == len(lines) - 1
        col = (255, 190, 225) if newest else (150, 130, 168)
        d.text((X0, yy), ts, font=mono(17), fill=col, anchor="ls")
        d.text((X0 + 96, yy), num, font=mono(17), fill=(255, 120, 195) if newest else (190, 160, 210), anchor="ls")
        d.text((X0 + 220, yy), title, font=mono(17), fill=col, anchor="ls")
        d.text((X1, yy), dur, font=mono(17), fill=col, anchor="rs")


def draw_footer(img, d, t):
    d.text((X0, 1832), "make.fun", font=inter(34, 800, 32), fill=(240, 232, 246), anchor="ls")
    xw = X0 + inter(34, 800, 32).getlength("make.fun")
    label(d, (xw + 14, 1830), "/BOUNTY/NINE-SECONDS", DIM2, 16, 1.4)
    label(d, (X1, 1830), "TOP 50 PAID  · $100 POOL  ·  ONE LOCK", (196, 168, 214), 15, 1.8, "rs")


def draw_lock_stamp(img, d, t):
    if t < LOCK_T:
        return
    p = smooth((t - LOCK_T) / 0.22)
    if p <= 0:
        return
    if t < LOCK_T + 0.10:
        a = int(210 * (1 - (t - LOCK_T) / 0.10))
        d.rectangle((0, 0, W, H), fill=(255, 255, 255, a))

    cx, cy = 540, 700
    sc = lerp(1.38, 1.0, smooth(p))
    stamp = Image.new("RGBA", (960, 480), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    box = (100, 105, 860, 375)
    sd.rectangle(box, fill=(23, 5, 20, 238), outline=(255, 240, 250, 240), width=5)
    sd.rectangle((box[0] + 12, box[1] + 12, box[2] - 12, box[3] - 12),
                 outline=(255, 58, 168, 210), width=2)
    sd.text((480, 212), "LOCKED", font=inter(112, 900, 40),
            fill=(255, 255, 255, int(255 * p)), anchor="ms")
    sd.text((480, 268), "榜已锁定", font=cjk(40), fill=(255, 190, 228, int(255 * p)), anchor="ms")
    sd.text((480, 318), "0.0  ·  1,862 ENTRIES  ·  50 PAID", font=mono(19),
            fill=(255, 200, 235, int(240 * p)), anchor="ms")
    stamp = stamp.rotate(-6, resample=Image.BICUBIC, expand=True)
    sw, sh = int(stamp.width * sc), int(stamp.height * sc)
    stamp = stamp.resize((sw, sh), Image.LANCZOS)
    if p < 1:
        stamp.putalpha(stamp.getchannel("A").point(lambda v: int(v * p)))
    img.paste(stamp, (int(cx - sw / 2), int(cy - sh / 2)), stamp)


def draw_late_pulse(img, d, t):
    """Edge heat as the clock runs out."""
    if not (8.6 <= t < LOCK_T):
        return
    p = clamp((t - 8.6) / (LOCK_T - 8.6))
    a = int(70 * p * (0.6 + 0.4 * math.sin(t * 9)))
    for i in range(5):
        d.rectangle((i, 0, i + 1, H), fill=(255, 58, 168, a))
        d.rectangle((W - 1 - i, 0, W - i, H), fill=(255, 58, 168, a))


# ------------------------------------------------------------------ compose

def render_frame(t):
    img = BG.copy()
    d = ImageDraw.Draw(img, "RGBA")
    img.paste(FRAME_BASE, (0, 0), FRAME_BASE)
    count = entry_count(t)

    if t < START_C:
        draw_open(img, d, t, FRAME_BASE)
        draw_header(img, d, t, count)
    else:
        draw_header(img, d, t, count)
        draw_stake(img, d, t)
        draw_countdown(img, d, t)
        draw_banner(img, d, t)
        draw_board(img, d, t, count)
        draw_feed(img, d, t)
        draw_footer(img, d, t)
        draw_late_pulse(img, d, t)
        draw_lock_stamp(img, d, t)

    # scanlines + vignette
    img.paste(SCAN, (0, 0), SCAN)
    if LOCK_T <= t < CARD_T:
        p = smooth((t - LOCK_T) / (CARD_T - LOCK_T))
        z = 1.0 + 0.035 * p
        nw, nh = int(W * z), int(H * z)
        img = img.resize((nw, nh), Image.BILINEAR).crop(
            ((nw - W) // 2, int((nh - H) * 0.42), (nw - W) // 2 + W, int((nh - H) * 0.42) + H))
    return img


def render_preview(times):
    os.makedirs(os.path.join(HERE, "build", "preview"), exist_ok=True)
    targets = sorted({int(round(t * FPS)) for t in times})
    reset_board()
    want = set(targets)
    for i in range(targets[-1] + 1):
        img = render_frame(i / FPS)
        if i in want:
            path = os.path.join(HERE, "build", "preview", f"t{i / FPS:05.2f}.png")
            img.save(path)
            print("wrote", path, flush=True)


def reset_board():
    for attr in ("slots", "alpha"):
        if hasattr(draw_board, attr):
            delattr(draw_board, attr)


def render_video():
    os.makedirs(os.path.dirname(BASE), exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "-", "-an",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-threads", "2", "-movflags", "+faststart",
        BASE,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    reset_board()
    for i in range(NFRAMES):
        img = render_frame(i / FPS)
        proc.stdin.write(img.tobytes())
        if i % 60 == 0:
            print(f"frame {i}/{NFRAMES}", flush=True)
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        sys.exit(f"base encode failed: {rc}")

    card = os.path.join(ASSETS, "card9x16.webm")
    font = os.path.join(ASSETS, "JetBrainsMono-Bold.ttf")
    T = DUR - CARD_LEN
    fc = (
        f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
        f"fps={FPS},format=yuva420p,split[clip][soft];"
        f"[soft]gblur=sigma=28,eq=saturation=0.35,fade=t=in:st={T}:d=0.8:alpha=1[soft];"
        f"[clip][soft]overlay[bg];"
        f"[1:v]format=yuva420p,setpts=PTS-STARTPTS+{T}/TB[card];"
        f"[bg][card]overlay=eof_action=pass,"
        f"drawbox=x=208:y=1230:w=9:h=82:color=white:t=fill:enable='gte(t,{T + 1.433})',"
        f"drawtext=fontfile={font}:text={CODE}:fontsize=62:fontcolor=0x191419:x=210:"
        f"y=1271-(ascent-descent)/2:enable='gte(t,{T + 1.433})'[v]"
    )
    cmd2 = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", BASE, "-c:v", "libvpx-vp9", "-i", card,
        "-filter_complex", fc, "-map", "[v]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", str(FPS), "-threads", "2",
        "-movflags", "+faststart", OUT,
    ]
    print("end card pass...", flush=True)
    subprocess.run(cmd2, check=True)
    print("wrote", OUT)


BG, SCAN = build_background()
FRAME_BASE = build_frame_base()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", default=None)
    ap.add_argument("--render", action="store_true")
    args = ap.parse_args()
    if args.render:
        render_video()
    elif args.preview:
        render_preview([float(x) for x in args.preview.split(",")])
    else:
        ap.print_help()
