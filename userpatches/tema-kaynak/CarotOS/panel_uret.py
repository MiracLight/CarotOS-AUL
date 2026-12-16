# CarotOS AUL panel gorselleri (IceWM "CarotOS" temasi, 44 px gorev cubugu).
# Uretir: taskbarbg.png, taskbuttonbg.png, taskbuttonactive.png, taskbuttonminimized.png,
#         toolbuttonbg.png, workspacebuttonbg.png, start.png, desktop.png, windows.png
# Kullanim: python3 panel_uret.py <logo.png> <InterDisplay-Bold.otf> <cikti_dizini>
#
# IceWM 3.7.4 yerlesimi (onizlemede satir kodlu test gorselleriyle olculdu, 2026-12-16):
#  - Cubuk yuksekligi = start.png yuksekligi + 5  ->  39 px start.png = 44 px cubuk.
#  - Cubuk zemini (taskbarbg) cubugun 0. satirindan baslayarak dosenir.
#  - Baslat, arac cubugu, gorev ve calisma alani dugmeleri cubugun 1. satirindan baslar (43 px) ve
#    zeminlerini (taskbutton*/toolbuttonbg/workspacebuttonbg) KENDI 0. satirlarindan doser.
#    Bu yuzden dugme gorselleri cubuk zemininin 1..43. satirlarinin aynisidir; aksi halde ust cizgi
#    dugmelerde 1 px asagida (cift cizgi) gorunur.
#  - Dugme gorseli (start/desktop/windows) dugmenin icinde 2 px bosluklu ortalanir: cubuk satiri 3..41.
# On plan (hap, logo, yazi) 4x cizilip saydam katmanda kucultulur ve 1x zeminin uzerine bindirilir:
# zemin satirlari boylece birebir ayni kalir (LANCZOS kenar halkalanmasi zemine tasmaz).
import os, sys
from PIL import Image, ImageDraw, ImageFont
logo_yol, font_yol, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
H = 44                          # cubuk
DUGME_UST = 1                   # dugmelerin cubuktaki ilk satiri
GORSEL_UST, GORSEL_H = 3, 39    # start/desktop/windows: cubuk satiri 3..41
HAP_UST, HAP_ALT = 6, 38        # hap ve aktif gorev blogu (cubuk satiri, dahil): merkez 22
UST_CIZGI = (33, 58, 110)       # cubugun ust kenari
BAR_UST, BAR_ALT = (11, 25, 56), (6, 16, 40)
AKTIF_UST, AKTIF_ALT = (27, 56, 112), (18, 40, 86)
VURGU = (255, 140, 43)          # Carot turuncusu
YAZI = (240, 245, 255)
K = 4                           # on plan ust ornekleme


def karis(a, b, t): return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def bar_satiri(y):
    return UST_CIZGI if y == 0 else karis(BAR_UST, BAR_ALT, (y - 1) / (H - 2))


def serit(ad, satir, ust=0, yuk=H):
    """8 px genis dikey serit; satir(y) cubuk koordinatinda, gorselin 0. satiri = cubuk satiri 'ust'."""
    im = Image.new("RGB", (8, yuk)); d = im.load()
    for y in range(yuk):
        for x in range(8): d[x, y] = satir(y + ust)
    im.save(os.path.join(out, ad))


serit("taskbarbg.png", bar_satiri)
for ad in ("taskbuttonbg.png", "taskbuttonminimized.png", "toolbuttonbg.png", "workspacebuttonbg.png"):
    serit(ad, bar_satiri, DUGME_UST, H - DUGME_UST)


def aktif(y):
    if y < HAP_UST or y > HAP_ALT: return bar_satiri(y)
    if y == HAP_UST: return (52, 92, 168)                  # ust ince isik
    if y >= HAP_ALT - 1: return VURGU                      # alt vurgu cizgisi (2 px)
    return karis(AKTIF_UST, AKTIF_ALT, (y - HAP_UST) / (HAP_ALT - HAP_UST))


serit("taskbuttonactive.png", aktif, DUGME_UST, H - DUGME_UST)


def zemin(w):
    """Dugme gorseli zemini (1x): cubuk satiri GORSEL_UST.. ile birebir ayni."""
    im = Image.new("RGBA", (w, GORSEL_H)); d = im.load()
    for y in range(GORSEL_H):
        c = bar_satiri(y + GORSEL_UST) + (255,)
        for x in range(w): d[x, y] = c
    return im


def bindir(alt, ust4x):
    """4x saydam on plani kucultup 1x zeminin uzerine bindirir."""
    kucuk = ust4x.resize(alt.size, Image.LANCZOS)
    return Image.alpha_composite(alt, kucuk).convert("RGB")


def hap(on, x0, x1):
    """on: 4x RGBA katman; hap cubuk satiri HAP_UST..HAP_ALT, yatayda x0..x1 (1x, x1 dahil degil)."""
    y0, y1 = (HAP_UST - GORSEL_UST) * K, (HAP_ALT + 1 - GORSEL_UST) * K
    w, h = (x1 - x0) * K, y1 - y0
    dolgu = Image.new("RGBA", (w, h)); dd = dolgu.load()
    for y in range(h):
        c = karis((30, 66, 132), (17, 41, 90), y / h) + (255,)
        for x in range(w): dd[x, y] = c
    maske = Image.new("L", (w, h), 0)
    ImageDraw.Draw(maske).rounded_rectangle([0, 0, w - 1, h - 1], radius=9 * K, fill=255)
    on.paste(dolgu, (x0 * K, y0), maske)
    ImageDraw.Draw(on).rounded_rectangle([x0 * K, y0, x1 * K - 1, y1 - 1], radius=9 * K,
                                         outline=(70, 118, 205, 255), width=K)
    return (y0 + y1) // 2          # hap merkezi (4x)


# --- baslat dugmesi: hap + kaplumbaga + "MENU" (Inter Display Bold, harf araligi)
W = 108
on = Image.new("RGBA", (W * K, GORSEL_H * K), (0, 0, 0, 0))
orta = hap(on, 6, W - 6)
lg = Image.open(logo_yol).convert("RGBA"); lp = lg.load(); w, h = lg.size
ref = lp[w // 2, 4][:3]
for y in range(h):
    for x in range(w):
        r, g, b, a = lp[x, y]
        if a == 0: continue
        dd = abs(r - ref[0]) + abs(g - ref[1]) + abs(b - ref[2])
        if dd < 40: lp[x, y] = (0, 0, 0, 0); continue
        if dd < 90: a = int(a * (dd - 40) / 50)
        if r + g + b < 360: r, g, b = (min(255, int(c * 1.5) + 34) for c in (r, g, b))
        lp[x, y] = (r, g, b, a)
lg = lg.crop(lg.getbbox())
T = 24 * K
olc = T / max(lg.size); lg = lg.resize((round(lg.size[0] * olc), round(lg.size[1] * olc)), Image.LANCZOS)
on.alpha_composite(lg, (15 * K, orta - lg.size[1] // 2))
dr = ImageDraw.Draw(on)
font = ImageFont.truetype(font_yol, 13 * K)
metin, aralik = "MENÜ", 1.6 * K
x = 46 * K
bb = font.getbbox("MENU")                 # nokta (umlaut) haric buyuk harf yuksekligiyle ortala
ty = orta - (bb[3] - bb[1]) // 2 - bb[1]
for ch in metin:
    dr.text((x, ty), ch, font=font, fill=YAZI + (255,))
    x += font.getlength(ch) + aralik
son_x = x / K
bindir(zemin(W), on).save(os.path.join(out, "start.png"))
print("start.png", W, "x", GORSEL_H, "yazi sonu", round(son_x))


# --- "Masaustunu goster" ve "Pencere listesi" dugmeleri (TaskBarShowShowDesktopButton /
#     TaskBarShowWindowListMenu acilirsa gorunur): 36 px genis, cizgi simge, hapsiz.
def simge_dugme(ad, ciz, W=36):
    on = Image.new("RGBA", (W * K, GORSEL_H * K), (0, 0, 0, 0))
    d = ImageDraw.Draw(on)
    ciz(d, W * K // 2, (H // 2 - GORSEL_UST) * K)
    bindir(zemin(W), on).save(os.path.join(out, ad))


ACIK = (169, 187, 222, 255)               # ColorNormalTaskBarAppText ile ayni ton


def masaustu(d, cx, cy):                  # ekran + ayak
    w, h = 18 * K, 12 * K
    d.rounded_rectangle([cx - w // 2, cy - h // 2 - 2 * K, cx + w // 2, cy + h // 2 - 2 * K],
                        radius=2 * K, outline=ACIK, width=2 * K)
    d.rectangle([cx - 1 * K, cy + h // 2 - 2 * K, cx + 1 * K, cy + h // 2 + 2 * K], fill=ACIK)
    d.rounded_rectangle([cx - 5 * K, cy + h // 2 + 2 * K, cx + 5 * K, cy + h // 2 + 4 * K],
                        radius=K, fill=ACIK)


def pencereler(d, cx, cy):                # ust uste iki pencere
    w, h = 13 * K, 10 * K
    d.rounded_rectangle([cx - w // 2 + 3 * K, cy - h // 2 - 3 * K, cx + w // 2 + 3 * K, cy + h // 2 - 3 * K],
                        radius=2 * K, outline=ACIK, width=2 * K)
    d.rounded_rectangle([cx - w // 2 - 3 * K, cy - h // 2 + 3 * K, cx + w // 2 - 3 * K, cy + h // 2 + 3 * K],
                        radius=2 * K, fill=(8, 20, 48, 255), outline=ACIK, width=2 * K)
    d.rectangle([cx - w // 2 - 3 * K, cy - h // 2 + 3 * K, cx + w // 2 - 3 * K, cy - h // 2 + 6 * K], fill=ACIK)


simge_dugme("desktop.png", masaustu)
simge_dugme("windows.png", pencereler)
