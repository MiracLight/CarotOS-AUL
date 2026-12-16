#!/usr/bin/env python3
# Baslat dugmesine marka logosunu (Caretta caretta) basar. uret.py'den SONRA calistir.
# Kullanim: python3 -I logo_bas.py <logo.png> <start.png>
# logo.png'deki gri daire saydamlastirilir, kaplumbaga 30 px'e yumusak kenarla kucultulur.
import sys
import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib

logo_yol, start_yol = sys.argv[1], sys.argv[2]
lg = GdkPixbuf.Pixbuf.new_from_file(logo_yol).add_alpha(False, 0, 0, 0)
w, h, rs, n = lg.get_width(), lg.get_height(), lg.get_rowstride(), lg.get_n_channels()
px = bytearray(lg.get_pixels())
# daire rengi: kose ile merkez arasindaki ilk opak piksel (sol-ust ceyrekte, kenardan iceride)
ref = px[(h // 2) * rs + 12 * n:(h // 2) * rs + 12 * n + 3]
for y in range(h):
    for x in range(w):
        i = y * rs + x * n
        r, g, b, a = px[i:i + 4]
        if a == 0:
            continue
        d = abs(r - ref[0]) + abs(g - ref[1]) + abs(b - ref[2])
        if d < 40:
            px[i + 3] = 0
        elif d < 90:
            px[i + 3] = int(a * (d - 40) / 50)
# Lacivert dugmede kaybolmasin: koyu maviler (yuzgec, bas, ic altigen) acilir.
for i in range(0, len(px), n):
    if px[i + 3] and (px[i] + px[i + 1] + px[i + 2]) < 360:
        for k in range(3):
            px[i + k] = min(255, int(px[i + k] * 1.35) + 18)
lg = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(px)), 0, True, 8, w, h, rs)
# saydam kenarlari kirp (yalniz kaplumbaga kalsin)
xs = [x for y in range(h) for x in range(w) if px[y * rs + x * n + 3] > 20]
ys = [y for y in range(h) for x in range(w) if px[y * rs + x * n + 3] > 20]
x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
lg = lg.new_subpixbuf(x0, y0, x1 - x0 + 1, y1 - y0 + 1)
K = 30
olc = K / max(lg.get_width(), lg.get_height())
lw, lh = max(1, round(lg.get_width() * olc)), max(1, round(lg.get_height() * olc))
kucuk = lg.scale_simple(lw, lh, GdkPixbuf.InterpType.HYPER)
st = GdkPixbuf.Pixbuf.new_from_file(start_yol)
ox, oy = 9 + (K - lw) // 2, (st.get_height() - lh) // 2
kucuk.composite(st, ox, oy, lw, lh, ox, oy, 1, 1, GdkPixbuf.InterpType.NEAREST, 255)
st.savev(start_yol, "png", [], [])
print("logo basildi", lw, lh, "ref", tuple(ref))
