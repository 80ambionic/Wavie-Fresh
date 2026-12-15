"""Draws the Wavie Fresh app icon: a putty sampler body with a backlit LCD showing an amber
waveform, a red power LED and a row of rubber keys with category-coloured LEDs.

    python3 build/icon/make_icon.py          # writes build/icon/icon.png and icon-ios.png
    npx tauri icon build/icon/icon.png       # makes every size the apps need

icon.png has the transparent margin and shadow macOS expects; icon-ios.png fills the square
(iOS rounds the corners itself and wants no transparency).
Needs: pip install cairocffi pillow
"""
import io
import math
import pathlib
import random

import cairocffi as cairo
from PIL import Image, ImageFilter

HERE = pathlib.Path(__file__).resolve().parent
S = 1024
WAVE = '#f3b23e'  # amber, the same as the LCD readouts


def rounded(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    ctx.close_path()


def hexrgb(h, a=1.0):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (a,)


def surface_to_image(surface):
    buf = io.BytesIO()
    surface.write_to_png(buf)
    buf.seek(0)
    return Image.open(buf).convert('RGBA')


def waveform_heights(n=31):
    # A kick-like burst: tall in the middle, falling off to both sides, with a little texture.
    rnd = random.Random(7)
    mid = (n - 1) / 2
    out = []
    for i in range(n):
        d = abs(i - mid) / mid
        env = math.exp(-3.2 * d * d) * 0.92 + 0.08
        out.append(max(0.07, min(1.0, env * (0.78 + 0.22 * rnd.random()))))
    return out


def draw(full_bleed):
    if full_bleed:
        bx, by, bw, bh, br = 0, 0, S, S, 0
        scale = 1.0
    else:
        bx, by, bw, bh, br = 100, 100, 824, 824, 186
        scale = 1.0

    def sx(v):  # positions are designed on the 824 body; full bleed zooms in a little
        return bx + (v - 100) * (bw / 824) * scale + (bw - bw * scale) / 2

    def sy(v):
        return by + (v - 100) * (bh / 824) * scale + (bh - bh * scale) / 2

    def sl(v):
        return v * (bw / 824) * scale

    layers = []

    # 1. Shadow under the body (macOS only)
    if not full_bleed:
        sh = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S)
        c = cairo.Context(sh)
        rounded(c, bx, by + 18, bw, bh, br)
        c.set_source_rgba(0, 0, 0, 0.45)
        c.fill()
        layers.append(surface_to_image(sh).filter(ImageFilter.GaussianBlur(22)))

    # 2. Body: putty powder coat, lit from above
    body = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S)
    c = cairo.Context(body)
    rounded(c, bx, by, bw, bh, br) if br else c.rectangle(bx, by, bw, bh)
    g = cairo.LinearGradient(0, by, 0, by + bh)
    g.add_color_stop_rgba(0, *hexrgb('#e2ddd2'))
    g.add_color_stop_rgba(0.45, *hexrgb('#cbc5b8'))
    g.add_color_stop_rgba(1, *hexrgb('#a9a395'))
    c.set_source(g)
    c.fill_preserve()
    c.save()
    c.clip()
    # bevel: light top edge, dark bottom edge
    if br:
        rounded(c, bx + 3, by + 3, bw - 6, bh - 6, br - 3)
        c.set_line_width(6)
        lg = cairo.LinearGradient(0, by, 0, by + bh)
        lg.add_color_stop_rgba(0, 1, 1, 1, 0.75)
        lg.add_color_stop_rgba(0.5, 1, 1, 1, 0.0)
        lg.add_color_stop_rgba(1, 0, 0, 0, 0.25)
        c.set_source(lg)
        c.stroke()
    c.restore()
    body_img = surface_to_image(body)
    # powder-coat grain
    rnd = random.Random(3)
    noise = Image.effect_noise((S, S), 22).convert('L')
    grain = Image.new('RGBA', (S, S), (60, 56, 48, 0))
    grain.putalpha(noise.point(lambda v: int(max(0, v - 118) * 0.35)))
    alpha = body_img.getchannel('A')
    grain_masked = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    grain_masked.paste(grain, (0, 0), Image.composite(grain.getchannel('A'), Image.new('L', (S, S), 0), alpha))
    body_img = Image.alpha_composite(body_img, grain_masked)
    layers.append(body_img)

    # 3. Bezel and LCD window
    lcd = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S)
    c = cairo.Context(lcd)
    fx, fy, fw, fh = sx(178), sy(250), sl(668), sl(420)
    # recess lip
    rounded(c, fx - sl(4), fy - sl(2), fw + sl(8), fh + sl(10), sl(54))
    c.set_source_rgba(1, 1, 1, 0.55)
    c.fill()
    rounded(c, fx, fy, fw, fh, sl(50))
    fg = cairo.LinearGradient(0, fy, 0, fy + fh)
    fg.add_color_stop_rgba(0, *hexrgb('#4b4842'))
    fg.add_color_stop_rgba(0.3, *hexrgb('#34322e'))
    fg.add_color_stop_rgba(1, *hexrgb('#272522'))
    c.set_source(fg)
    c.fill()
    gx, gy, gw, gh = fx + sl(30), fy + sl(30), fw - sl(60), fh - sl(60)
    rounded(c, gx, gy, gw, gh, sl(24))
    rg = cairo.RadialGradient(gx + gw / 2, gy + gh * 0.45, sl(20), gx + gw / 2, gy + gh / 2, gw * 0.62)
    rg.add_color_stop_rgba(0, *hexrgb('#1a2c25'))
    rg.add_color_stop_rgba(1, *hexrgb('#0a1210'))
    c.set_source(rg)
    c.fill()
    # faint LCD grid
    c.save()
    rounded(c, gx, gy, gw, gh, sl(24))
    c.clip()
    c.set_source_rgba(*hexrgb(WAVE, 0.08))
    c.set_line_width(max(1.0, sl(2)))
    for i in range(1, 8):
        x = gx + gw * i / 8
        c.move_to(x, gy)
        c.line_to(x, gy + gh)
    for i in range(1, 5):
        y = gy + gh * i / 5
        c.move_to(gx, y)
        c.line_to(gx + gw, y)
    c.stroke()
    c.restore()
    layers.append(surface_to_image(lcd))

    # 4. Amber waveform with its glow
    wave = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S)
    c = cairo.Context(wave)
    heights = waveform_heights()
    n = len(heights)
    pad = sl(40)
    span = gw - pad * 2
    step = span / n
    bar = step * 0.56
    cy = gy + gh / 2
    for i, h in enumerate(heights):
        x = gx + pad + i * step + (step - bar) / 2
        hh = h * (gh - sl(70))
        rounded(c, x, cy - hh / 2, bar, hh, bar / 2)
        c.set_source_rgba(*hexrgb(WAVE))
        c.fill()
    wave_img = surface_to_image(wave)
    glow = wave_img.filter(ImageFilter.GaussianBlur(sl(14)))
    layers.append(glow)
    layers.append(wave_img)

    # glass sheen over the LCD
    sheen = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S)
    c = cairo.Context(sheen)
    rounded(c, gx, gy, gw, gh, sl(24))
    c.clip()
    c.move_to(gx, gy)
    c.line_to(gx + gw * 0.62, gy)
    c.line_to(gx + gw * 0.36, gy + gh)
    c.line_to(gx, gy + gh)
    c.close_path()
    sg = cairo.LinearGradient(gx, gy, gx + gw * 0.5, gy + gh)
    sg.add_color_stop_rgba(0, 1, 1, 1, 0.10)
    sg.add_color_stop_rgba(1, 1, 1, 1, 0.0)
    c.set_source(sg)
    c.fill()
    layers.append(surface_to_image(sheen))

    # 5. Rubber keys with LEDs, and the power LED
    keys = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S)
    c = cairo.Context(keys)
    led_colors = ['#22d3ee', '#fbbf24', '#f472b6', '#a78bfa']
    kw, kh, gap = sl(128), sl(88), sl(36)
    total = kw * 4 + gap * 3
    kx0 = sx(512) - total / 2
    ky = sy(742)
    glows = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S)
    gc = cairo.Context(glows)
    for i, col in enumerate(led_colors):
        kx = kx0 + i * (kw + gap)
        rounded(c, kx, ky + sl(8), kw, kh, sl(20))
        c.set_source_rgba(0.23, 0.22, 0.2, 1)
        c.fill()
        rounded(c, kx, ky, kw, kh, sl(20))
        kg = cairo.LinearGradient(0, ky, 0, ky + kh)
        kg.add_color_stop_rgba(0, *hexrgb('#75726b'))
        kg.add_color_stop_rgba(1, *hexrgb('#4f4c47'))
        c.set_source(kg)
        c.fill()
        lx, ly, lr = kx + sl(26), ky + sl(26), sl(11)
        on = i in (0, 2)
        c.arc(lx, ly, lr, 0, 2 * math.pi)
        r, gg, b, _ = hexrgb(col)
        if on:
            c.set_source_rgba(min(1, r * 0.4 + 0.6), min(1, gg * 0.4 + 0.6), min(1, b * 0.4 + 0.6), 1)
            gc.arc(lx, ly, lr * 2.2, 0, 2 * math.pi)
            gc.set_source_rgba(r, gg, b, 0.9)
            gc.fill()
        else:
            c.set_source_rgba(r * 0.3, gg * 0.3, b * 0.3, 1)
        c.fill()
    # power LED, top right
    px, py, pr = sx(784), sy(178), sl(17)
    c.arc(px, py, pr + sl(5), 0, 2 * math.pi)
    c.set_source_rgba(0.2, 0.19, 0.17, 0.9)
    c.fill()
    c.arc(px, py, pr, 0, 2 * math.pi)
    c.set_source_rgba(*hexrgb('#ff6a5c'))
    c.fill()
    gc.arc(px, py, pr * 2.2, 0, 2 * math.pi)
    gc.set_source_rgba(*hexrgb('#d7372b', 0.95))
    gc.fill()
    layers.append(surface_to_image(glows).filter(ImageFilter.GaussianBlur(sl(12))))
    layers.append(surface_to_image(keys))

    out = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    for layer in layers:
        out = Image.alpha_composite(out, layer)
    if full_bleed:
        out = out.convert('RGB')
    return out


if __name__ == '__main__':
    draw(False).save(HERE / 'icon.png')
    draw(True).save(HERE / 'icon-ios.png')
    print('wrote', HERE / 'icon.png', 'and', HERE / 'icon-ios.png')
