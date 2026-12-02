#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown - make.fun entry.

Renders a warm, endearing portrait of a ginger kitten with big glossy
eyes, using only the Python standard library. Shapes are drawn with
signed-distance functions and smooth-stepped coverage so every edge is
anti-aliased. The PNG is encoded by hand (zlib + struct), no PIL needed.

Run:  python3 main.py
Out:  /output/entry.png  (falls back to ./output/entry.png)
"""

import math
import os
import struct
import zlib

W = H = 1024


# ---------------------------------------------------------------- helpers
def clamp(v, a, b):
    return a if v < a else (b if v > b else v)


def sstep(a, b, x):
    """Smoothstep; a > b gives a falling edge (coverage from a signed dist)."""
    t = (x - a) / (b - a)
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


def mix(a, b, t):
    return a + (b - a) * t


def sd_circle(px, py, cx, cy, r):
    return math.hypot(px - cx, py - cy) - r


def sd_ellipse(px, py, cx, cy, rx, ry):
    # Approximate ellipse SDF (good enough for coverage).
    kx = (px - cx) / rx
    ky = (py - cy) / ry
    k = math.sqrt(kx * kx + ky * ky)
    if k == 0.0:
        return -min(rx, ry)
    return (k - 1.0) * min(rx, ry)


def sd_seg(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    c1 = wx * vx + wy * vy
    if c1 <= 0.0:
        return math.hypot(px - ax, py - ay)
    c2 = vx * vx + vy * vy
    if c2 <= c1:
        return math.hypot(px - bx, py - by)
    t = c1 / c2
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def sd_tri(px, py, ax, ay, bx, by, cx, cy):
    # iq's triangle SDF.
    e0x, e0y = bx - ax, by - ay
    e1x, e1y = cx - bx, cy - by
    e2x, e2y = ax - cx, ay - cy
    v0x, v0y = px - ax, py - ay
    v1x, v1y = px - bx, py - by
    v2x, v2y = px - cx, py - cy
    d0 = e0x * e0x + e0y * e0y
    d1 = e1x * e1x + e1y * e1y
    d2 = e2x * e2x + e2y * e2y
    t0 = clamp((v0x * e0x + v0y * e0y) / d0, 0.0, 1.0) if d0 else 0.0
    t1 = clamp((v1x * e1x + v1y * e1y) / d1, 0.0, 1.0) if d1 else 0.0
    t2 = clamp((v2x * e2x + v2y * e2y) / d2, 0.0, 1.0) if d2 else 0.0
    q0x, q0y = v0x - e0x * t0, v0y - e0y * t0
    q1x, q1y = v1x - e1x * t1, v1y - e1y * t1
    q2x, q2y = v2x - e2x * t2, v2y - e2y * t2
    dmin = min(q0x * q0x + q0y * q0y, q1x * q1x + q1y * q1y,
               q2x * q2x + q2y * q2y)
    # Per-edge signed cross products decide inside vs outside (iq's form):
    # inside the triangle all three share one sign, outside at least one
    # flips. A constant winding sign would paint the whole plane.
    s = 1.0 if (e0x * e2y - e0y * e2x) >= 0.0 else -1.0
    cmin = min(s * (v0x * e0y - v0y * e0x),
               s * (v1x * e1y - v1y * e1x),
               s * (v2x * e2y - v2y * e2x))
    return -math.sqrt(dmin) * (1.0 if cmin >= 0.0 else -1.0)


def hash2(x, y):
    """Cheap deterministic pseudo-noise in [0, 1)."""
    h = (x * 374761393 + y * 668265263) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * 1274126177) & 0xFFFFFFFF
    h ^= h >> 16
    return h / 4294967296.0


# ---------------------------------------------------------------- palette
BG_TOP = (255, 232, 196)
BG_BOT = (255, 205, 150)
GLOW = (255, 247, 224)
FUR = (238, 160, 74)        # ginger
FUR_DK = (205, 128, 40)     # stripe / shadow ginger
FUR_LT = (248, 186, 104)    # light ginger
CREAM = (253, 235, 210)     # muzzle / chest / paws
INNER_EAR = (242, 160, 160)
NOSE = (232, 106, 122)
BLUSH = (245, 163, 163)
IRIS = (198, 130, 34)       # warm amber
IRIS_DK = (146, 90, 20)
PUPIL = (26, 18, 11)
WHITE = (255, 255, 255)
DARK = (74, 48, 32)         # outlines / mouth
WHISKER = (255, 248, 236)
YARN = (226, 92, 110)
YARN_DK = (186, 58, 78)


# ---------------------------------------------------------------- scene
# Head geometry
HCX, HCY, HRX, HRY = 512.0, 545.0, 332.0, 302.0
EYE_L = (402.0, 522.0)
EYE_R = (622.0, 522.0)
EYE_RX, EYE_RY = 66.0, 82.0


def render():
    img = bytearray(W * H * 3)
    sqrt = math.sqrt
    for y in range(H):
        fy = float(y)
        row = y * W * 3
        # background vertical gradient, precomputed per row
        tbg = fy / (H - 1)
        bg_r = mix(BG_TOP[0], BG_BOT[0], tbg)
        bg_g = mix(BG_TOP[1], BG_BOT[1], tbg)
        bg_b = mix(BG_TOP[2], BG_BOT[2], tbg)
        for x in range(W):
            fx = float(x)
            r, g, b = bg_r, bg_g, bg_b

            # ---- soft warm glow behind the head
            dx = fx - 512.0
            dy = fy - 520.0
            gd = sqrt(dx * dx + dy * dy)
            glow = sstep(560.0, 180.0, gd) * 0.85
            if glow > 0.0:
                r = mix(r, GLOW[0], glow)
                g = mix(g, GLOW[1], glow)
                b = mix(b, GLOW[2], glow)

            # ---- faint bokeh dots in the background
            for (bx, by, br, ba) in ((150.0, 170.0, 46.0, 0.20),
                                     (880.0, 150.0, 60.0, 0.16),
                                     (120.0, 830.0, 54.0, 0.14),
                                     (905.0, 800.0, 40.0, 0.18),
                                     (820.0, 330.0, 26.0, 0.12)):
                ddx, ddy = fx - bx, fy - by
                if -br - 30.0 < ddx < br + 30.0 and -br - 30.0 < ddy < br + 30.0:
                    bd = sqrt(ddx * ddx + ddy * ddy)
                    cov = sstep(br + 26.0, br - 14.0, bd) * ba
                    if cov > 0.0:
                        r = mix(r, 255.0, cov)
                        g = mix(g, 244.0, cov)
                        b = mix(b, 214.0, cov)

            # ---- ears (behind head)
            for (ax, ay, bx2, by2, cx, cy, ix, iy) in (
                    (268.0, 168.0, 178.0, 356.0, 392.0, 330.0, 0.0, 0.0),
                    (756.0, 168.0, 632.0, 330.0, 846.0, 356.0, 0.0, 0.0)):
                d = sd_tri(fx, fy, ax, ay, bx2, by2, cx, cy) - 26.0
                cov = sstep(1.6, -1.6, d)
                if cov > 0.0:
                    r = mix(r, FUR[0], cov)
                    g = mix(g, FUR[1], cov)
                    b = mix(b, FUR[2], cov)
                    # inner ear: smaller triangle, inset toward base
                    if ax < 512.0:
                        di = sd_tri(fx, fy, 272.0, 218.0, 222.0, 330.0,
                                    348.0, 318.0) - 16.0
                    else:
                        di = sd_tri(fx, fy, 752.0, 218.0, 676.0, 318.0,
                                    802.0, 330.0) - 16.0
                    ci = sstep(1.4, -1.4, di) * cov
                    if ci > 0.0:
                        r = mix(r, INNER_EAR[0], ci)
                        g = mix(g, INNER_EAR[1], ci)
                        b = mix(b, INNER_EAR[2], ci)

            # ---- head
            dh = sd_ellipse(fx, fy, HCX, HCY, HRX, HRY)
            head_cov = sstep(1.8, -1.8, dh)
            if head_cov > 0.0:
                # fur: base ginger, lighter toward the top-centre,
                # slightly darker toward the rim
                lx = (fx - HCX) / HRX
                ly = (fy - HCY) / HRY
                rr = sqrt(lx * lx + ly * ly)
                shade = clamp(1.0 - 0.18 * rr * rr, 0.0, 1.0)
                fr = FUR[0] * shade + FUR_LT[0] * (1.0 - shade) * 0.45
                fg = FUR[1] * shade + FUR_LT[1] * (1.0 - shade) * 0.45
                fb = FUR[2] * shade + FUR_LT[2] * (1.0 - shade) * 0.45
                # subtle fur speckle
                n = hash2(x, y)
                sp = 1.0 + (n - 0.5) * 0.07
                fr *= sp
                fg *= sp
                fb *= sp
                r = mix(r, fr, head_cov)
                g = mix(g, fg, head_cov)
                b = mix(b, fb, head_cov)

                # forehead stripes (clipped to head)
                for (sx, sw, sy0, sy1) in ((452.0, 15.0, 268.0, 356.0),
                                           (512.0, 19.0, 258.0, 348.0),
                                           (572.0, 15.0, 268.0, 356.0)):
                    if sx - sw - 4.0 < fx < sx + sw + 4.0 and sy0 < fy < sy1:
                        ds = abs(fx - sx) - sw
                        ds = max(ds, sy0 - fy, fy - sy1)
                        cov = sstep(1.4, -1.4, ds) * 0.55
                        if cov > 0.0:
                            r = mix(r, FUR_DK[0], cov)
                            g = mix(g, FUR_DK[1], cov)
                            b = mix(b, FUR_DK[2], cov)
                # cheek stripes
                for (sx, sy, ang) in ((232.0, 560.0, 0.5),
                                      (792.0, 560.0, -0.5)):
                    ddx = fx - sx
                    ddy = fy - sy
                    along = ddx * math.cos(ang) + ddy * math.sin(ang)
                    perp = -ddx * math.sin(ang) + ddy * math.cos(ang)
                    if -46.0 < along < 46.0 and -8.0 < perp < 8.0:
                        cov = sstep(1.4, -1.4, abs(perp) - 5.0) * 0.4
                        if cov > 0.0:
                            r = mix(r, FUR_DK[0], cov)
                            g = mix(g, FUR_DK[1], cov)
                            b = mix(b, FUR_DK[2], cov)

                # ---- cream muzzle / chest patch
                dm = sd_ellipse(fx, fy, 512.0, 668.0, 128.0, 92.0)
                cov = sstep(1.6, -1.6, dm) * 0.95
                if cov > 0.0:
                    r = mix(r, CREAM[0], cov)
                    g = mix(g, CREAM[1], cov)
                    b = mix(b, CREAM[2], cov)

                # ---- blush
                for (bx, by) in ((330.0, 640.0), (694.0, 640.0)):
                    db = sd_ellipse(fx, fy, bx, by, 46.0, 28.0)
                    cov = sstep(1.5, -1.5, db) * 0.5
                    if cov > 0.0:
                        r = mix(r, BLUSH[0], cov)
                        g = mix(g, BLUSH[1], cov)
                        b = mix(b, BLUSH[2], cov)

                # ---- eyes
                for (ecx, ecy) in (EYE_L, EYE_R):
                    de = sd_ellipse(fx, fy, ecx, ecy, EYE_RX, EYE_RY)
                    cov = sstep(1.6, -1.6, de)
                    if cov > 0.0:
                        ex = (fx - ecx) / EYE_RX
                        ey = (fy - ecy) / EYE_RY
                        er = sqrt(ex * ex + ey * ey)
                        # iris: amber, darker rim, bright toward top
                        ir = IRIS[0] * (1.0 - 0.25 * er) + IRIS_DK[0] * 0.25 * er
                        ig = IRIS[1] * (1.0 - 0.25 * er) + IRIS_DK[1] * 0.25 * er
                        ib = IRIS[2] * (1.0 - 0.25 * er) + IRIS_DK[2] * 0.25 * er
                        ir = ir + (255 - ir) * 0.18 * max(0.0, -ey)
                        ig = ig + (255 - ig) * 0.18 * max(0.0, -ey)
                        ib = ib + (240 - ib) * 0.18 * max(0.0, -ey)
                        r = mix(r, ir, cov)
                        g = mix(g, ig, cov)
                        b = mix(b, ib, cov)
                        # pupil (tall oval)
                        dp = sd_ellipse(fx, fy, ecx, ecy + 4.0, 21.0, 40.0)
                        cp = sstep(1.4, -1.4, dp)
                        if cp > 0.0:
                            r = mix(r, PUPIL[0], cp)
                            g = mix(g, PUPIL[1], cp)
                            b = mix(b, PUPIL[2], cp)
                        # big glossy highlight, upper-left
                        dh1 = sd_circle(fx, fy, ecx - 24.0, ecy - 30.0, 18.0)
                        ch = sstep(1.2, -1.2, dh1) * 0.95
                        if ch > 0.0:
                            r = mix(r, 255.0, ch)
                            g = mix(g, 255.0, ch)
                            b = mix(b, 255.0, ch)
                        # small secondary sparkle, lower-right
                        dh2 = sd_circle(fx, fy, ecx + 26.0, ecy + 34.0, 7.0)
                        ch2 = sstep(1.0, -1.0, dh2) * 0.9
                        if ch2 > 0.0:
                            r = mix(r, 255.0, ch2)
                            g = mix(g, 255.0, ch2)
                            b = mix(b, 255.0, ch2)

                # ---- nose (small rounded pink triangle)
                dn = sd_tri(fx, fy, 488.0, 636.0, 536.0, 636.0,
                            512.0, 668.0) - 9.0
                cov = sstep(1.5, -1.5, dn)
                if cov > 0.0:
                    r = mix(r, NOSE[0], cov)
                    g = mix(g, NOSE[1], cov)
                    b = mix(b, NOSE[2], cov)
                    # nose shine
                    dn2 = sd_circle(fx, fy, 503.0, 643.0, 5.0)
                    cn = sstep(1.0, -1.0, dn2) * 0.7
                    if cn > 0.0:
                        r = mix(r, 255.0, cn)
                        g = mix(g, 255.0, cn)
                        b = mix(b, 255.0, cn)

                # ---- mouth: two small curves under the nose
                for (mx0, my0, mx1, my1, mx2, my2) in (
                        (512.0, 672.0, 496.0, 690.0, 476.0, 688.0),
                        (512.0, 672.0, 528.0, 690.0, 548.0, 688.0)):
                    d1 = sd_seg(fx, fy, mx0, my0, mx1, my1)
                    d2 = sd_seg(fx, fy, mx1, my1, mx2, my2)
                    dmth = min(d1, d2) - 2.6
                    cov = sstep(1.3, -1.3, dmth) * 0.85
                    if cov > 0.0:
                        r = mix(r, DARK[0], cov)
                        g = mix(g, DARK[1], cov)
                        b = mix(b, DARK[2], cov)

                # ---- whiskers
                for (ax, ay, bx2, by2) in (
                        (428.0, 648.0, 300.0, 622.0),
                        (430.0, 664.0, 306.0, 668.0),
                        (428.0, 680.0, 312.0, 712.0),
                        (596.0, 648.0, 724.0, 622.0),
                        (594.0, 664.0, 718.0, 668.0),
                        (596.0, 680.0, 712.0, 712.0)):
                    dw = sd_seg(fx, fy, ax, ay, bx2, by2) - 1.6
                    cov = sstep(1.2, -1.2, dw) * 0.85
                    if cov > 0.0:
                        r = mix(r, WHISKER[0], cov)
                        g = mix(g, WHISKER[1], cov)
                        b = mix(b, WHISKER[2], cov)

            # ---- paws at the bottom edge
            for (pcx, pcy) in ((392.0, 986.0), (632.0, 986.0)):
                dp = sd_ellipse(fx, fy, pcx, pcy, 108.0, 62.0)
                cov = sstep(1.6, -1.6, dp)
                if cov > 0.0:
                    r = mix(r, CREAM[0], cov)
                    g = mix(g, CREAM[1], cov)
                    b = mix(b, CREAM[2], cov)
                    # toe lines
                    for tx in (pcx - 34.0, pcx + 2.0, pcx + 38.0):
                        dt = sd_seg(fx, fy, tx, pcy - 34.0, tx, pcy - 6.0) - 2.0
                        ct = sstep(1.2, -1.2, dt) * 0.7
                        if ct > 0.0:
                            r = mix(r, FUR_DK[0], ct)
                            g = mix(g, FUR_DK[1], ct)
                            b = mix(b, FUR_DK[2], ct)

            # ---- yarn ball, bottom-right, peeking in
            dyb = sd_circle(fx, fy, 868.0, 930.0, 78.0)
            cov = sstep(1.6, -1.6, dyb)
            if cov > 0.0:
                r = mix(r, YARN[0], cov)
                g = mix(g, YARN[1], cov)
                b = mix(b, YARN[2], cov)
                # yarn windings: concentric arcs
                for k in range(1, 4):
                    ring = abs(sd_circle(fx, fy, 868.0, 930.0, 78.0 - k * 20.0))
                    cr = sstep(2.4, 0.4, ring) * 0.55
                    if cr > 0.0:
                        r = mix(r, YARN_DK[0], cr)
                        g = mix(g, YARN_DK[1], cr)
                        b = mix(b, YARN_DK[2], cr)
                # loose yarn strand curling toward the kitten
                dloose = sd_seg(fx, fy, 800.0, 906.0, 742.0, 872.0) - 2.4
                cl = sstep(1.3, -1.3, dloose) * 0.9
                if cl > 0.0:
                    r = mix(r, YARN_DK[0], cl)
                    g = mix(g, YARN_DK[1], cl)
                    b = mix(b, YARN_DK[2], cl)

            # ---- gentle vignette
            vx = (fx - 512.0) / 512.0
            vy = (fy - 512.0) / 512.0
            vr = sqrt(vx * vx + vy * vy)
            vig = 1.0 - 0.10 * sstep(0.75, 1.35, vr)
            r *= vig
            g *= vig
            b *= vig

            i = row + x * 3
            img[i] = int(clamp(r, 0.0, 255.0))
            img[i + 1] = int(clamp(g, 0.0, 255.0))
            img[i + 2] = int(clamp(b, 0.0, 255.0))
    return img


# ---------------------------------------------------------------- PNG out
def write_png(path, img):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)  # filter: none
        raw += img[y * stride:(y + 1) * stride]
    comp = zlib.compress(bytes(raw), 6)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        c += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return c

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    img = render()
    try:
        os.makedirs("/output", exist_ok=True)
        out = "/output/entry.png"
        size = write_png(out, img)
    except OSError:
        os.makedirs("output", exist_ok=True)
        out = "output/entry.png"
        size = write_png(out, img)
    print(f"wrote {out} ({W}x{H}, {size} bytes)")


if __name__ == "__main__":
    main()
