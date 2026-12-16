#!/usr/bin/env python3
# CarotOS IceWM temasi - piksel haritasi ureticisi (yalniz python3 stdlib; metin icin ImageMagick 'convert').
# Kullanim: python3 -I uret.py <tema_dizini>   (tema_dizini = .../icewm/themes/CarotOS)
# Cikti PNG'dir; IceWM 3.7.4 "ad.xpm" yerine "ad.png" dosyasini da okur (wpixres.cc).
import math, os, struct, subprocess, sys, tempfile, zlib

S = 4  # ust ornekleme

def hexc(s):
    s = s.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))

# ---- Palet -------------------------------------------------------------
BAR      = hexc('#000c2b')   # gorev cubugu
NAVY     = hexc('#001239')   # marka laciverti: aktif baslik, menu
INACT    = hexc('#0d1b3c')   # pasif baslik
PANEL    = hexc('#0f2a5f')   # aktif gorev dugmesi
PILL     = hexc('#12306b')   # baslat dugmesi
BLUE     = hexc('#5196d6')
BLUE_L   = hexc('#8cc0ef')
ORANGE   = hexc('#f5a35c')
ORANGE_D = hexc('#d9843a')
TEXT     = hexc('#eaf1fb')
GLYPH_A  = hexc('#dbe6f7')
GLYPH_I  = hexc('#5f759f')
HOVER    = hexc('#163a7a')
PRESS    = hexc('#0e2b60')
CLOSE_H  = hexc('#e5484d')
CLOSE_P  = hexc('#b8363b')
LINE_I   = hexc('#1d2f5c')   # pasif cizgi/cerceve
TOPLINE  = hexc('#12306b')   # gorev cubugu ust cizgisi

TITLE_H = 30
BORDER = 3
BTN_W = 36
BAR_H = 44
TASK_H = BAR_H - 1       # 43: gorev dugmesi yuksekligi
START_H = TASK_H - 4     # 39: dugme = gorsel + 4
OFFSET = 6               # TaskbuttonIconOffset

# ---- Kucuk raster kutuphanesi -----------------------------------------
class Img:
    def __init__(self, w, h, bg=None):
        self.w, self.h = w, h
        n = w * S * h * S
        self.px = [(bg[0], bg[1], bg[2], 255) if bg else (0, 0, 0, 0)] * n

    def fill(self, pred, color, bbox=None):
        x0, y0, x1, y1 = bbox if bbox else (0, 0, self.w, self.h)
        x0 = max(0, int(math.floor(x0))); y0 = max(0, int(math.floor(y0)))
        x1 = min(self.w, int(math.ceil(x1))); y1 = min(self.h, int(math.ceil(y1)))
        W = self.w * S
        c = (color[0], color[1], color[2], 255)
        for yy in range(y0 * S, y1 * S):
            py = (yy + 0.5) / S
            row = yy * W
            for xx in range(x0 * S, x1 * S):
                if pred((xx + 0.5) / S, py):
                    self.px[row + xx] = c

    def erase(self, pred, bbox=None):
        x0, y0, x1, y1 = bbox if bbox else (0, 0, self.w, self.h)
        W = self.w * S
        for yy in range(int(y0 * S), int(math.ceil(y1 * S))):
            py = (yy + 0.5) / S
            for xx in range(int(x0 * S), int(math.ceil(x1 * S))):
                if pred((xx + 0.5) / S, py):
                    self.px[yy * W + xx] = (0, 0, 0, 0)

    def rect(self, x, y, w, h, color):
        self.fill(lambda px, py: x <= px < x + w and y <= py < y + h, color, (x, y, x + w, y + h))

    def rrect(self, x, y, w, h, r, color):
        self.fill(rrect_pred(x, y, w, h, r), color, (x, y, x + w, y + h))

    def rrect_outline(self, x, y, w, h, r, t, color):
        outer = rrect_pred(x, y, w, h, r)
        inner = rrect_pred(x + t, y + t, w - 2 * t, h - 2 * t, max(0, r - t))
        self.fill(lambda px, py: outer(px, py) and not inner(px, py), color, (x, y, x + w, y + h))

    def circle(self, cx, cy, r, color):
        self.fill(lambda px, py: (px - cx) ** 2 + (py - cy) ** 2 <= r * r, color, (cx - r, cy - r, cx + r, cy + r))

    def poly(self, pts, color):
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        self.fill(poly_pred(pts), color, (min(xs), min(ys), max(xs), max(ys)))

    def line(self, x0, y0, x1, y1, t, color):
        r = t / 2.0
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        def pred(px, py):
            u = ((px - x0) * dx + (py - y0) * dy) / L2 if L2 else 0
            u = max(0.0, min(1.0, u))
            qx, qy = x0 + u * dx, y0 + u * dy
            return (px - qx) ** 2 + (py - qy) ** 2 <= r * r
        self.fill(pred, color, (min(x0, x1) - r, min(y0, y1) - r, max(x0, x1) + r, max(y0, y1) + r))

    def ellipse(self, cx, cy, a, b, ang, color):
        ca, sa = math.cos(ang), math.sin(ang)
        m = max(a, b)
        def pred(px, py):
            dx, dy = px - cx, py - cy
            u = dx * ca + dy * sa
            v = -dx * sa + dy * ca
            return (u / a) ** 2 + (v / b) ** 2 <= 1.0
        self.fill(pred, color, (cx - m, cy - m, cx + m, cy + m))

    def paste_hi(self, other_hi, ox, oy):
        # other_hi: (w, h, pikseller) - yuksek cozunurluklu, alfali; (ox,oy) kullanici birimi
        w, h, px = other_hi
        W = self.w * S
        ox = int(round(ox * S)); oy = int(round(oy * S))
        for j in range(h):
            for i in range(w):
                r, g, b, a = px[j * w + i]
                if a == 0:
                    continue
                X, Y = ox + i, oy + j
                if 0 <= X < W and 0 <= Y < self.h * S:
                    self.px[Y * W + X] = (r, g, b, 255)

    def result(self, bg=None, binary=False):
        # Kutu suzgeci ile kucult; alfa dogrusal, renk alfa-agirlikli
        out = []
        n = S * S
        W = self.w * S
        for y in range(self.h):
            for x in range(self.w):
                ar = ag = ab = aa = 0
                for j in range(S):
                    base = (y * S + j) * W + x * S
                    for i in range(S):
                        r, g, b, a = self.px[base + i]
                        if a:
                            ar += r; ag += g; ab += b; aa += 1
                if aa == 0:
                    out.append((0, 0, 0, 0))
                    continue
                r, g, b = ar / aa, ag / aa, ab / aa
                cov = aa / n
                if bg is not None:
                    r = r * cov + bg[0] * (1 - cov)
                    g = g * cov + bg[1] * (1 - cov)
                    b = b * cov + bg[2] * (1 - cov)
                    out.append((round(r), round(g), round(b), 255))
                elif binary:
                    out.append((round(r), round(g), round(b), 255 if cov >= 0.5 else 0))
                else:
                    out.append((round(r), round(g), round(b), round(cov * 255)))
        return out

def rrect_pred(x, y, w, h, r):
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    def pred(px, py):
        if px < x or px >= x + w or py < y or py >= y + h:
            return False
        cx = x + r if px < x + r else (x + w - r if px > x + w - r else None)
        cy = y + r if py < y + r else (y + h - r if py > y + h - r else None)
        if cx is None or cy is None:
            return True
        return (px - cx) ** 2 + (py - cy) ** 2 <= r * r
    return pred

def poly_pred(pts):
    n = len(pts)
    def pred(px, py):
        inside = False
        j = n - 1
        for i in range(n):
            xi, yi = pts[i]; xj, yj = pts[j]
            if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
                inside = not inside
            j = i
        return inside
    return pred

# ---- PNG yazici / okuyucu --------------------------------------------
def png_write(path, w, h, pixels):
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            raw.extend(pixels[y * w + x])
    def chunk(t, d):
        c = struct.pack('>I', len(d)) + t + d
        return c + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    data = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)) \
        + chunk(b'IDAT', zlib.compress(bytes(raw), 9)) + chunk(b'IEND', b'')
    with open(path, 'wb') as f:
        f.write(data)

def png_read(path):
    d = open(path, 'rb').read()
    p = 8; idat = b''; w = h = ct = None
    while p < len(d):
        ln, = struct.unpack('>I', d[p:p + 4]); t = d[p + 4:p + 8]; body = d[p + 8:p + 8 + ln]
        if t == b'IHDR':
            w, h, bd, ct, _, _, il = struct.unpack('>IIBBBBB', body)
            assert bd == 8 and ct == 6 and il == 0, 'yalniz RGBA8'
        elif t == b'IDAT':
            idat += body
        p += 12 + ln
    raw = zlib.decompress(idat)
    bpp = 4; stride = w * bpp
    rows = []; prev = bytearray(stride); pos = 0
    for _ in range(h):
        f = raw[pos]; line = bytearray(raw[pos + 1:pos + 1 + stride]); pos += 1 + stride
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1: line[i] = (line[i] + a) & 255
            elif f == 2: line[i] = (line[i] + b) & 255
            elif f == 3: line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        rows.append(line); prev = line
    px = []
    for line in rows:
        for x in range(w):
            px.append(tuple(line[x * 4:x * 4 + 4]))
    return w, h, px

def save(img, path, bg=None, binary=False):
    png_write(path, img.w, img.h, img.result(bg, binary))

# ---- Parcalar ---------------------------------------------------------
def strip(path, h, rows):
    """1 x h dikey serit; rows: [(renk, satir_sayisi)...] ustten alta."""
    px = []
    for color, n in rows:
        px += [(color[0], color[1], color[2], 255)] * n
    assert len(px) == h, (path, len(px), h)
    png_write(path, 1, h, px)

def title_strips(d):
    for tag, bg, acc in (('A', NAVY, ORANGE), ('I', INACT, LINE_I)):
        rows = [(bg, TITLE_H - 2), (acc, 2)]
        for part in ('T', 'S', 'B'):
            strip(os.path.join(d, 'title%s%s.png' % (tag, part)), TITLE_H, rows)

def frame_set(d):
    R = 7  # kose yaricapi
    CS = 10  # kose parcasi boyutu
    for tag, outline, fill in (('A', BLUE, NAVY), ('I', LINE_I, INACT)):
        for pre in ('frame', 'dframe'):
            # kenarlar
            png_write(os.path.join(d, '%s%sT.png' % (pre, tag)), 1, BORDER, [outline + (255,)] + [fill + (255,)] * (BORDER - 1))
            png_write(os.path.join(d, '%s%sB.png' % (pre, tag)), 1, BORDER, [fill + (255,)] * (BORDER - 1) + [outline + (255,)])
            png_write(os.path.join(d, '%s%sL.png' % (pre, tag)), BORDER, 1, [outline + (255,)] + [fill + (255,)] * (BORDER - 1))
            png_write(os.path.join(d, '%s%sR.png' % (pre, tag)), BORDER, 1, [fill + (255,)] * (BORDER - 1) + [outline + (255,)])
            # koseler
            for corner in ('TL', 'TR', 'BL', 'BR'):
                im = Img(CS, CS)
                # kose karesi (yaricap R) disinda her sey dolu; buyuk yaricap yuvarlak
                def shape(px, py, c=corner):
                    # yerel koordinat: kose (0,0) sol-ust olacak sekilde cevir
                    x = px if c[1] == 'L' else CS - px
                    y = py if c[0] == 'T' else CS - py
                    if x < R and y < R:
                        return (x - R) ** 2 + (y - R) ** 2 <= R * R
                    return True
                def ring(px, py, c=corner):
                    x = px if c[1] == 'L' else CS - px
                    y = py if c[0] == 'T' else CS - py
                    if x < R and y < R:
                        dd = math.hypot(x - R, y - R)
                        return dd >= R - 1.0
                    return x < 1.0 or y < 1.0
                im.fill(shape, fill)
                im.fill(lambda px, py: shape(px, py) and ring(px, py), outline)
                save(im, os.path.join(d, '%s%s%s.png' % (pre, tag, corner)), bg=None, binary=True)

# --- Baslik dugmeleri --------------------------------------------------
def glyph(im, kind, ox, oy, color, bg):
    cx, cy = ox + BTN_W / 2.0, oy + 14.0
    if kind == 'minimize':
        im.rect(cx - 5, cy + 3, 10, 1, color)
    elif kind == 'maximize':
        im.rrect_outline(cx - 5, cy - 5, 10, 10, 1.0, 1.0, color)
    elif kind == 'restore':
        im.rrect_outline(cx - 3, cy - 6, 9, 9, 1.0, 1.0, color)          # arkadaki
        im.rect(cx - 5, cy - 4, 9, 9, bg)                                  # onun ustunu ortmek icin
        im.rrect_outline(cx - 5, cy - 3, 9, 9, 1.0, 1.0, color)           # onde
    elif kind == 'close':
        im.line(cx - 4.6, cy - 4.6, cx + 4.6, cy + 4.6, 1.3, color)
        im.line(cx + 4.6, cy - 4.6, cx - 4.6, cy + 4.6, 1.3, color)

def button_set(d):
    kinds = ('close', 'maximize', 'minimize', 'restore')
    for kind in kinds:
        for state in ('I', 'A', 'O'):
            im = Img(BTN_W, TITLE_H * 2)
            active = state in ('A', 'O')
            bg = NAVY if active else INACT
            acc = ORANGE if active else LINE_I
            glyph_c = GLYPH_A if active else GLYPH_I
            for half in (0, 1):  # 0 normal, 1 basili
                oy = half * TITLE_H
                im.rect(0, oy, BTN_W, TITLE_H - 2, bg)
                im.rect(0, oy + TITLE_H - 2, BTN_W, 2, acc)
                pill = None
                gc = glyph_c
                pill_bg = bg
                if state == 'O':
                    pill = (CLOSE_P if half else CLOSE_H) if kind == 'close' else (PRESS if half else HOVER)
                    gc = (255, 255, 255)
                elif half == 1:
                    pill = (CLOSE_P if kind == 'close' else PRESS) if active else hexc('#17285a')
                    gc = (255, 255, 255) if active else GLYPH_A
                if pill:
                    im.rrect(4, oy + 3, BTN_W - 8, TITLE_H - 8, 6, pill)
                    pill_bg = pill
                glyph(im, kind, 0, oy, gc, pill_bg)
            save(im, os.path.join(d, '%s%s.png' % (kind, state)), bg=bg)

# --- Gorev cubugu ------------------------------------------------------
def taskbar_set(d):
    td = os.path.join(d, 'taskbar')
    os.makedirs(td, exist_ok=True)
    strip(os.path.join(td, 'taskbarbg.png'), BAR_H, [(TOPLINE, 1), (BAR, BAR_H - 1)])
    W = 2 * OFFSET + 1
    def tab(path, active):
        im = Img(W, TASK_H, bg=BAR)
        if active:
            im.rect(2, 3, W - 4, TASK_H - 3, PANEL)
            im.rect(2, TASK_H - 3, W - 4, 3, ORANGE)
        save(im, path)
    tab(os.path.join(td, 'taskbuttonbg.png'), False)
    tab(os.path.join(td, 'taskbuttonactive.png'), True)
    tab(os.path.join(td, 'taskbuttonminimized.png'), False)
    start_button(os.path.join(td, 'start.png'))

def carrot(box=28):
    """box x box birimlik havuc isareti; yuksek cozunurlukte (w,h,pikseller) dondurur."""
    im = Img(box, box)
    T = (4.2, box - 4.2)
    C = (box - 10.5, 10.5)
    r1, r2 = 5.6, 1.3
    ux, uy = T[0] - C[0], T[1] - C[1]
    d = math.hypot(ux, uy); ux /= d; uy /= d
    # yapraklar (arkada)
    back = math.atan2(-uy, -ux)
    leaves = [(-0.62, BLUE), (0.0, BLUE_L), (0.62, BLUE)]
    for off, col in leaves:
        a = back + off
        la = 6.6
        ex, ey = C[0] + math.cos(a) * (la * 0.95 + 2.0), C[1] + math.sin(a) * (la * 0.95 + 2.0)
        im.ellipse(ex, ey, la, 2.2, a, col)
    # govde: iki daire + teget dortgen
    beta = math.acos((r1 - r2) / d)
    def rot(vx, vy, ang):
        return vx * math.cos(ang) - vy * math.sin(ang), vx * math.sin(ang) + vy * math.cos(ang)
    pts = []
    for sgn in (1, -1):
        vx, vy = rot(ux, uy, sgn * beta)
        pts.append((C[0] + r1 * vx, C[1] + r1 * vy))
    for sgn in (-1, 1):
        vx, vy = rot(ux, uy, sgn * beta)
        pts.append((T[0] + r2 * vx, T[1] + r2 * vy))
    im.circle(C[0], C[1], r1, ORANGE)
    im.circle(T[0], T[1], r2, ORANGE)
    im.poly(pts, ORANGE)
    # enine seritler
    nx, ny = -uy, ux
    for t, half in ((0.30, 0.55), (0.50, 0.45), (0.68, 0.38)):
        px_, py_ = C[0] + ux * d * t, C[1] + uy * d * t
        w_ = (r1 + (r2 - r1) * t) * half
        im.line(px_ - nx * w_, py_ - ny * w_, px_ + nx * w_, py_ + ny * w_, 0.9, ORANGE_D)
    return im.w * S, im.h * S, im.px

def start_button(path):
    W, H = 104, START_H
    im = Img(W, H)
    im.rrect(2, 3, W - 4, H - 6, 10, PILL)
    im.rrect_outline(2, 3, W - 4, H - 6, 10, 1.0, hexc('#1f4a96'))
    # Marka logosu (Caretta caretta) sonradan logo_bas.py ile yumusak kenarli basilir.
    # "Menu" yazisi: ImageMagick ile ust cozunurlukte
    tmp = tempfile.mkdtemp()
    t = os.path.join(tmp, 't.png')
    font = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
    subprocess.check_call(['convert', '-background', 'none', '-fill', '#eaf1fb', '-font', font,
                           '-pointsize', str(15 * S), 'label:Menü', '-trim', '+repage', 'PNG32:' + t])
    tw, th, tpx = png_read(t)
    tx = 46
    ty = (H - th / float(S)) / 2.0
    im.paste_hi((tw, th, tpx), tx, ty)
    save(im, path)

def main(d):
    os.makedirs(d, exist_ok=True)
    title_strips(d)
    frame_set(d)
    button_set(d)
    taskbar_set(d)

if __name__ == '__main__':
    main(sys.argv[1])
