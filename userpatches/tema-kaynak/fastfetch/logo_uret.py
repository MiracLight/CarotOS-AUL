# CarotOS AUL fastfetch logosu: markadaki Caretta caretta (logo.png) -> yarim blok (▀▄█), 16 renk ANSI.
# 16 renk: tty konsolunda ve tum terminallerde ayni gorunur. Cikti: fastfetch "file-raw" logosu.
# Kabuk bolmeleri arasindaki ince acik cizgiler kucultmede kaybolmasin diye "bosluk" sinifi
# blok icinde %18'i gecerse o piksel bos birakilir.
# Kullanim: python3 logo_uret.py logo.png cikti.txt [genislik]
import sys
from PIL import Image
src, out = sys.argv[1], sys.argv[2]
W = int(sys.argv[3]) if len(sys.argv) > 3 else 36
im = Image.open(src).convert("RGBA"); px = im.load(); w, h = im.size
ref = px[w // 2, 4][:3]
def sinif(c):
    r, g, b, a = c
    if a < 128: return 0
    if abs(r-ref[0]) + abs(g-ref[1]) + abs(b-ref[2]) < 60 or (r > 150 and g > 170): return 0   # bosluk
    return 1 if (r + g + b) < 300 else 2          # 1 koyu mavi (bas, yuzgec, orta altigen), 2 kabuk
# icerik sinirlari
xs = [x for x in range(w) for y in range(0, h, 4) if sinif(px[x, y])]; ys = [y for y in range(h) for x in range(0, w, 4) if sinif(px[x, y])]
x0, x1, y0, y1 = min(xs), max(xs) + 1, min(ys), max(ys) + 1
H = round(W * (y1 - y0) / (x1 - x0) / 2) * 2
def blok(tx, ty):
    ax, bx = x0 + (x1-x0)*tx/W, x0 + (x1-x0)*(tx+1)/W
    ay, by = y0 + (y1-y0)*ty/H, y0 + (y1-y0)*(ty+1)/H
    say = [0, 0, 0]
    for y in range(int(ay), max(int(ay)+1, int(by))):
        for x in range(int(ax), max(int(ax)+1, int(bx))):
            say[sinif(px[x, y])] += 1
    t = sum(say)
    if say[0] > 0.45 * t: return None
    if say[0] > 0.18 * t and say[1] + say[2] < 0.9 * t and max(say[1], say[2]) < 0.75 * t: return None
    return 34 if say[1] >= say[2] else 94
G = [[blok(x, y) for x in range(W)] for y in range(H)]
satirlar = []
for y in range(0, H, 2):
    s, son = "", None
    for x in range(W):
        u, a = G[y][x], G[y+1][x]
        if u is None and a is None:
            if son: s += "\033[0m"; son = None
            s += " "; continue
        if u == a: kod, ch = "\033[%dm" % u, "█"
        elif a is None: kod, ch = "\033[%dm" % u, "▀"
        elif u is None: kod, ch = "\033[%dm" % a, "▄"
        else: kod, ch = "\033[%d;%dm" % (u, a + 10), "▀"
        if son != kod: s += ("\033[0m" if son else "") + kod; son = kod
        s += ch
    satirlar.append(s.rstrip() + ("\033[0m" if son else ""))
open(out, "w", encoding="utf-8", newline="\n").write("\n".join(satirlar) + "\n")
print("boyut", W, "x", len(satirlar))
