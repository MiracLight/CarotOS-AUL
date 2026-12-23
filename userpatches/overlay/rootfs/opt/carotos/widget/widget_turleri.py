# -*- coding: utf-8 -*-
"""CarotOS AUL masaustu widget'lari: veri toplama + cairo ile cizim.

Bu modul hem masaustu sureci (carotos-widget.py) hem de Magaza'nin "Widget'lar" sekmesi
(onizleme) tarafindan kullanilir. GTK penceresi acmaz; yalniz cairo + Pango ile cizer.

Veri kaynaklari cogunlukla /proc ve /sys'ten okunur. Alt surec ya da ag gerektirenler
(ip neigh, nmcli, ping, bluetoothctl, systemctl, journalctl, nmap, DNS) ANA DONGUDE CALISMAZ:
ArkaIs ile zaman asimli olarak bir is parcaciginda yurur, sonuc gelince ekran tazelenir.
Boylece sistem yuk altindayken bile widget sureci Expose olaylarina hemen cevap verir.
Hicbiri root gerektirmez. Bir kaynak yalnizca o kaynagi kullanan bir widget varken calisir.

Yerlesim izgarasi (Izgara): calisma alani sabit hucrelere bolunur; widget boyutlari ve
konumlari hucre cinsindendir (ornek: 3x2). Cakisma denetimi hucre dolulugu uzerinden yapilir.
"""
from __future__ import annotations

import collections
import datetime
import json
import math
import os
import socket
import struct
import subprocess
import sys
import threading
import time

import gi
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

SURUM = 1
GECMIS = 60                         # grafiklerde tutulan ornek sayisi


_ORTAK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ortak")
if os.path.isdir(_ORTAK) and _ORTAK not in sys.path:
    sys.path.insert(1, _ORTAK)
try:
    import dil as _dil
except Exception:          # ortak modul yoksa yalniz tr/en
    _dil = None


def dil():
    """Karsilama Sihirbazi'nda secilen dil; yoksa sistem dili (tepsi ile ayni kural)."""
    kod = None
    cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    try:
        with open(os.path.join(cfg, "carotos-welcome", "settings.json"), encoding="utf-8") as f:
            kod = json.load(f).get("lang")
    except (OSError, ValueError, AttributeError):
        pass
    if _dil is not None:
        try:
            return _dil.gecerli(kod) if isinstance(kod, str) and kod else _dil.varsayilan_dil()
        except Exception:
            pass
    if kod in ("tr", "en"):
        return kod
    return "tr" if (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower().startswith("tr") else "en"


DIL = dil()


def T(s):
    """{'tr':..,'en':..} ya da duz metin -> etkin dil (diger diller ortak/diller/*.json'dan)."""
    if isinstance(s, dict):
        if DIL not in s and _dil is not None:
            try:
                return _dil.metin(s, DIL)
            except Exception:
                pass
        return s.get(DIL) or s.get("en") or next(iter(s.values()))
    return s


# ---------------------------------------------------------------------------
# Bicimleme
# ---------------------------------------------------------------------------

def buyuk(m):
    """Buyuk harf; Turkcede i -> İ (str.upper noktasiz I yapar)."""
    return (m.replace("i", "İ") if DIL == "tr" else m).upper()


VIRGULLU = ("tr", "de", "ru", "es", "pt", "fr")      # ondalik ayraci virgul olan diller
# gun, saat, dakika (kisa birimler; sayi ile birim arasinda bosluk var/yok)
SURE_BIRIM = {"tr": (" g", " sa", " dk"), "en": ("d", "h", "m"), "de": (" T", " Std", " Min"),
              "ru": (" д", " ч", " мин"), "es": (" d", " h", " min"), "pt": (" d", " h", " min"),
              "fr": (" j", " h", " min"), "ar": (" ي", " س", " د"), "ja": ("日", "時間", "分"),
              "zh": ("天", "小时", "分"), "hi": (" दिन", " घं", " मि")}


def sayi(x, basamak=1):
    s = ("%." + str(basamak) + "f") % x
    return s.replace(".", ",") if DIL in VIRGULLU else s


def bayt(n, hiz=False):
    birimler = ("B", "KB", "MB", "GB", "TB")
    i = 0
    n = float(n)
    while n >= 1024 and i < len(birimler) - 1:
        n /= 1024.0
        i += 1
    b = 0 if (i == 0 or n >= 100) else 1
    return sayi(n, b) + " " + birimler[i] + ("/s" if hiz else "")


def sure(sn):
    sn = int(sn)
    g, sn = divmod(sn, 86400)
    s, sn = divmod(sn, 3600)
    d = sn // 60
    bg, bs, bd = SURE_BIRIM.get(DIL, SURE_BIRIM["en"])
    return ("%d%s " % (g, bg) if g else "") + ("%d%s " % (s, bs) if s or g else "") + "%d%s" % (d, bd)


# ---------------------------------------------------------------------------
# Renkler ve cizim yardimcilari
# ---------------------------------------------------------------------------

VURGULAR = {
    "mavi": (0.318, 0.588, 0.839), "turuncu": (1.0, 0.549, 0.169), "yesil": (0.239, 0.863, 0.592),
    "camgobegi": (0.204, 0.808, 0.898), "mor": (0.639, 0.494, 0.988), "pembe": (1.0, 0.420, 0.616),
}
VURGU_ADLARI = {"mavi": {"tr": "Mavi", "en": "Blue"}, "turuncu": {"tr": "Turuncu", "en": "Orange"},
                "yesil": {"tr": "Yeşil", "en": "Green"}, "camgobegi": {"tr": "Camgöbeği", "en": "Cyan"},
                "mor": {"tr": "Mor", "en": "Purple"}, "pembe": {"tr": "Pembe", "en": "Pink"}}
YAZI = (0.91, 0.94, 0.99)
SOLUK = (0.56, 0.65, 0.83)
SILIK = (0.36, 0.45, 0.63)
YESIL = (0.239, 0.863, 0.592)
SARI = (1.0, 0.784, 0.341)
KIRMIZI = (1.0, 0.36, 0.42)
ZEMIN = (0.031, 0.071, 0.172)
YAZI_AILESI = "Inter"
MONO_AILESI = "DejaVu Sans Mono"


def vurgu(ayar):
    return VURGULAR.get((ayar or {}).get("vurgu", "mavi"), VURGULAR["mavi"])


def yuvarlak(cr, x, y, w, h, r):
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def yaz(cr, metin, x, y, boyut=11, renk=YAZI, kalin=False, hiza="sol", genislik=None,
        mono=False, alfa=1.0, harf_araligi=0):
    """Pango ile yazi. y = metnin ust kenari. Cizilen genisligi dondurur."""
    lay = PangoCairo.create_layout(cr)
    fd = Pango.FontDescription()
    fd.set_family(MONO_AILESI if mono else YAZI_AILESI)
    fd.set_absolute_size(boyut * Pango.SCALE)
    if kalin is True:
        fd.set_weight(Pango.Weight.BOLD)
    elif kalin:
        fd.set_weight(kalin)
    lay.set_font_description(fd)
    if harf_araligi:
        al = Pango.AttrList()
        al.insert(Pango.attr_letter_spacing_new(int(harf_araligi * Pango.SCALE)))
        lay.set_attributes(al)
    lay.set_text(str(metin), -1)
    if genislik is not None:
        lay.set_width(int(genislik * Pango.SCALE))
        lay.set_ellipsize(Pango.EllipsizeMode.END)
    gw, _gh = lay.get_pixel_size()
    if hiza == "sag":
        x -= gw if genislik is None else 0
        if genislik is not None:
            lay.set_alignment(Pango.Alignment.RIGHT)
            x -= genislik
    elif hiza == "orta":
        x -= (gw if genislik is None else genislik) / 2.0
        if genislik is not None:
            lay.set_alignment(Pango.Alignment.CENTER)
    cr.set_source_rgba(renk[0], renk[1], renk[2], alfa)
    cr.move_to(x, y)
    PangoCairo.show_layout(cr, lay)
    return gw


def cubuk(cr, x, y, w, h, oran, renk, zemin_alfa=0.14):
    oran = max(0.0, min(1.0, oran))
    yuvarlak(cr, x, y, w, h, h / 2.0)
    cr.set_source_rgba(1, 1, 1, zemin_alfa)
    cr.fill()
    if oran > 0:
        yuvarlak(cr, x, y, max(h, w * oran), h, h / 2.0)
        cr.set_source_rgb(*renk)
        cr.fill()


def cizgi_grafik(cr, x, y, w, h, degerler, renk, maks=None, dolgu=True, kalinlik=1.6):
    d = list(degerler)
    if len(d) < 2:
        return
    m = maks if maks else max(max(d), 1e-9)
    adim = w / float(GECMIS - 1)
    bas = x + w - adim * (len(d) - 1)
    cr.save()
    cr.rectangle(x, y - 1, w, h + 2)
    cr.clip()
    cr.new_path()
    for i, v in enumerate(d):
        px = bas + i * adim
        py = y + h - (min(v, m) / m) * h
        (cr.move_to if i == 0 else cr.line_to)(px, py)
    if dolgu:
        yol = cr.copy_path()
        cr.line_to(bas + (len(d) - 1) * adim, y + h)
        cr.line_to(bas, y + h)
        cr.close_path()
        cr.set_source_rgba(renk[0], renk[1], renk[2], 0.16)
        cr.fill()
        cr.append_path(yol)
    cr.set_source_rgb(*renk)
    cr.set_line_width(kalinlik)
    cr.set_line_join(1)
    cr.stroke()
    cr.restore()


def halka(cr, cx, cy, r, oran, renk, kalinlik=9):
    oran = max(0.0, min(1.0, oran))
    cr.set_line_width(kalinlik)
    cr.set_line_cap(1)
    cr.new_path()
    cr.arc(cx, cy, r, 0, 2 * math.pi)
    cr.set_source_rgba(1, 1, 1, 0.10)
    cr.stroke()
    if oran > 0.002:
        cr.new_path()
        cr.arc(cx, cy, r, -math.pi / 2, -math.pi / 2 + 2 * math.pi * oran)
        cr.set_source_rgb(*renk)
        cr.stroke()


# ---------------------------------------------------------------------------
# Yerlesim izgarasi
# ---------------------------------------------------------------------------

HUCRE_HEDEF = (96, 100)     # hedef hucre boyutu (px); gercek boyut alani tam dolduracak sekilde ayarlanir
HUCRE_ARALIK = 12           # hucreler (ve widget'lar) arasi bosluk
IZGARA_KENAR = 16           # calisma alani kenarindan bosluk
REF_HUCRE = (100, 102)      # Magaza onizlemesi icin temsili hucre (1920x1080'deki degere yakin)


def hucre_piksel(cw, ch, hucre=REF_HUCRE, aralik=HUCRE_ARALIK):
    """Hucre sayisindan piksel boyutu (onizleme icin)."""
    return (int(round(cw * hucre[0] + (cw - 1) * aralik)), int(round(ch * hucre[1] + (ch - 1) * aralik)))


def hucre_kesisir(p, q):
    """(sutun, satir, gen, yuk) dikdortgenleri ortak hucre paylasiyor mu?"""
    return not (p[0] + p[2] <= q[0] or q[0] + q[2] <= p[0] or p[1] + p[3] <= q[1] or q[1] + q[3] <= p[1])


class Izgara:
    """Calisma alanini (panel haric) sabit hucrelere boler. Tum konumlar hucre cinsindendir."""

    def __init__(self, x, y, w, h):
        k, a = IZGARA_KENAR, HUCRE_ARALIK
        self.alan = (int(x), int(y), int(w), int(h))
        iw, ih = max(1, w - 2 * k), max(1, h - 2 * k)
        self.sutun = max(1, int((iw + a) // (HUCRE_HEDEF[0] + a)))
        self.satir = max(1, int((ih + a) // (HUCRE_HEDEF[1] + a)))
        self.hw = max(1.0, (iw - (self.sutun - 1) * a) / float(self.sutun))
        self.hh = max(1.0, (ih - (self.satir - 1) * a) / float(self.satir))
        self.x0, self.y0, self.a = x + k, y + k, a

    def __eq__(self, o):
        return isinstance(o, Izgara) and self.alan == o.alan

    def __ne__(self, o):
        return not self.__eq__(o)

    def _kx(self, c):
        return int(round(self.x0 + c * (self.hw + self.a)))

    def _ky(self, r):
        return int(round(self.y0 + r * (self.hh + self.a)))

    def dikdortgen(self, c, r, cw, ch):
        """Hucre dikdortgeni -> ekran pikseli (x, y, w, h)."""
        x, y = self._kx(c), self._ky(r)
        x1 = int(round(self.x0 + (c + cw) * (self.hw + self.a) - self.a))
        y1 = int(round(self.y0 + (r + ch) * (self.hh + self.a) - self.a))
        return (x, y, max(1, x1 - x), max(1, y1 - y))

    def sinirla(self, c, r, cw, ch):
        cw = max(1, min(int(cw), self.sutun))
        ch = max(1, min(int(ch), self.satir))
        c = max(0, min(int(c), self.sutun - cw))
        r = max(0, min(int(r), self.satir - ch))
        return (c, r, cw, ch)

    def hucreye(self, x, y):
        """Ekran pikseli -> en yakin hucre (sutun, satir)."""
        return (int(round((x - self.x0) / (self.hw + self.a))), int(round((y - self.y0) / (self.hh + self.a))))

    def boyuta(self, w, h):
        """Piksel boyutu -> en yakin hucre sayisi."""
        return (max(1, int(round((w + self.a) / (self.hw + self.a)))),
                max(1, int(round((h + self.a) / (self.hh + self.a)))))

    def pikselden(self, x, y, w, h):
        cw, ch = self.boyuta(w, h)
        c, r = self.hucreye(x, y)
        return self.sinirla(c, r, cw, ch)


def sicaklik_rengi(c):
    return YESIL if c < 55 else (SARI if c < 70 else KIRMIZI)


def oran_rengi(o, vrg):
    return vrg if o < 0.70 else (SARI if o < 0.88 else KIRMIZI)


# ---------------------------------------------------------------------------
# Veri toplayici
# ---------------------------------------------------------------------------

def _oku(yol, varsayilan=""):
    try:
        with open(yol, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return varsayilan


_ORTAM = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}


def _arac(ad):
    """Calistirilabilir dosyanin tam yolu ya da None."""
    for d in ("/usr/bin", "/usr/sbin", "/bin", "/sbin", "/usr/local/bin"):
        p = os.path.join(d, ad)
        if os.access(p, os.X_OK):
            return p
    return None


def _komut(argv, zaman=4):
    """Zaman asimli alt surec. YALNIZCA is parcaciginda cagrilmali (ana donguyu bloklar)."""
    return subprocess.run(argv, capture_output=True, text=True, timeout=zaman, env=dict(_ORTAM),
                          stdin=subprocess.DEVNULL)


def _nm_bol(s):
    """nmcli -t satirini ':' ile boler; '\\:' kacislarini cozer."""
    alan, cur, i = [], [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            cur.append(s[i + 1])
            i += 2
            continue
        if c == ":":
            alan.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    alan.append("".join(cur))
    return alan


class ArkaIs:
    """Ana donguyu bloklamadan, en fazla `aralik` saniyede bir arka planda calisan is.

    Sonuc self.sonuc'a yazilir (tek atama, kilitsiz okunabilir); bitince bildir() cagrilir.
    """

    def __init__(self, islev, aralik, bildir=None):
        self.islev, self.aralik, self.bildir = islev, aralik, bildir
        self.sonuc = None
        self.surum = 0                 # her yeni sonucta artar
        self.zaman = -1e9
        self.calisiyor = False

    def tetikle(self, zorla=False, bitince=None):
        simdi = time.monotonic()
        if self.calisiyor or (not zorla and simdi - self.zaman < self.aralik):
            return False
        self.calisiyor = True
        self.zaman = simdi

        def is_():
            try:
                s = self.islev()
                self.sonuc = s
                self.surum += 1
            except Exception:  # noqa: BLE001 - arka plan isi sureci dusurmesin
                pass
            finally:
                self.calisiyor = False
                self.zaman = time.monotonic()
                for cb in (bitince, self.bildir):
                    if cb:
                        try:
                            cb()
                        except Exception:  # noqa: BLE001
                            pass
        threading.Thread(target=is_, daemon=True).start()
        return True


SICAKLIK_ADLARI = {
    "soc": {"tr": "SoC", "en": "SoC"}, "bigcore0": {"tr": "Büyük çekirdek 1", "en": "Big cores 1"},
    "bigcore1": {"tr": "Büyük çekirdek 2", "en": "Big cores 2"},
    "littlecore": {"tr": "Küçük çekirdekler", "en": "Little cores"},
    "center": {"tr": "Merkez", "en": "Center"}, "gpu": {"tr": "GPU", "en": "GPU"},
    "npu": {"tr": "NPU", "en": "NPU"}, "cpu": {"tr": "İşlemci", "en": "CPU"},
    "x86_pkg_temp": {"tr": "İşlemci paketi", "en": "CPU package"},
    "acpitz": {"tr": "Anakart", "en": "Board"},
}


class Toplayici:
    """Tum veri kaynaklari. Her yontem en son degeri dondurur; gecmis self.gecmis'te."""

    def __init__(self):
        self.gecmis = collections.defaultdict(lambda: collections.deque(maxlen=GECMIS))
        self._cpu_onceki = None
        self._ag_onceki = {}
        self._disk_onceki = None
        self._surec_onceki = {}
        self._surec_zaman = None
        self._kilit = threading.Lock()
        self._cihazlar = {}             # ip -> {mac, ad, uretici, durum, gorulme}
        self._cihaz_zaman = 0.0
        self._ad_cache = {}
        self.tarama_suruyor = False
        self.son_tarama = 0.0
        self._uretici_cache = {}
        self._nm = {}
        self.son = {}
        self.degisti = None             # arka plan isi bitince cagrilir (masaustu sureci ayarlar)
        bildir = self._bildir
        self._neigh = ArkaIs(self._neigh_oku, 15, bildir)
        self._neigh_islenen = 0
        self._nm_is = ArkaIs(self._nm_oku, 30, bildir)
        self._wifi_is = ArkaIs(self._wifi_oku, 20, bildir)
        self._ping_is = ArkaIs(self._ping_tur, 2, bildir)
        self._ping_hedefler = ("1.1.1.1",)
        self._ping_islenen = 0
        self._bt_is = ArkaIs(self._bt_oku, 15, bildir)
        self._guv_is = ArkaIs(self._guvenlik_oku, 60, bildir)
        self._usb_ilk = {}
        self._sabit = {}

    def _bildir(self):
        if self.degisti:
            self.degisti()

    # -- islemci ------------------------------------------------------------
    def cpu(self):
        satirlar = [s.split() for s in _oku("/proc/stat").splitlines() if s.startswith("cpu")]
        simdi = {s[0]: [int(v) for v in s[1:9]] for s in satirlar}
        sonuc = {"toplam": 0.0, "cekirdekler": []}
        if self._cpu_onceki:
            for ad in sorted(simdi, key=lambda a: (a != "cpu", len(a), a)):
                a, b = self._cpu_onceki.get(ad), simdi[ad]
                if not a:
                    continue
                bos = (b[3] + b[4]) - (a[3] + a[4])
                top = sum(b) - sum(a)
                o = 0.0 if top <= 0 else max(0.0, min(1.0, 1.0 - bos / float(top)))
                if ad == "cpu":
                    sonuc["toplam"] = o
                else:
                    sonuc["cekirdekler"].append(o)
        self._cpu_onceki = simdi
        frek = []
        for i in range(len(simdi) - 1):
            f = _oku("/sys/devices/system/cpu/cpu%d/cpufreq/scaling_cur_freq" % i).strip()
            frek.append(int(f) // 1000 if f.isdigit() else 0)
        sonuc["frekans"] = frek
        self.gecmis["cpu"].append(sonuc["toplam"])
        self.son["cpu"] = sonuc
        return sonuc

    # -- bellek -------------------------------------------------------------
    def bellek(self):
        m = {}
        for s in _oku("/proc/meminfo").splitlines():
            k, _, v = s.partition(":")
            p = v.split()
            if p and p[0].isdigit():
                m[k] = int(p[0]) * 1024
        top = m.get("MemTotal", 1)
        kul = top - m.get("MemAvailable", 0)
        onbellek = m.get("Cached", 0) + m.get("Buffers", 0) + m.get("SReclaimable", 0)
        gercek = top - m.get("MemFree", 0) - onbellek
        swt, swb = m.get("SwapTotal", 0), m.get("SwapFree", 0)
        sonuc = {"toplam": top, "kullanilan": kul, "gercek": max(0, gercek), "onbellek": onbellek,
                 "paylasilan": m.get("Shmem", 0), "swap_toplam": swt, "swap_kul": swt - swb,
                 "oran": kul / float(top)}
        self.gecmis["bellek"].append(sonuc["oran"])
        self.son["bellek"] = sonuc
        return sonuc

    def yuk(self):
        p = _oku("/proc/loadavg").split()
        u = _oku("/proc/uptime").split()
        sonuc = {"yuk": [float(x) for x in p[:3]] if len(p) >= 3 else [0, 0, 0],
                 "acik": float(u[0]) if u else 0.0, "cekirdek": os.cpu_count() or 1}
        self.son["yuk"] = sonuc
        return sonuc

    # -- sicaklik -----------------------------------------------------------
    def sicaklik(self):
        sonuc = []
        kok = "/sys/class/thermal"
        try:
            adlar = sorted(a for a in os.listdir(kok) if a.startswith("thermal_zone"))
        except OSError:
            adlar = []
        for a in adlar:
            tur = _oku(os.path.join(kok, a, "type")).strip()
            t = _oku(os.path.join(kok, a, "temp")).strip()
            if not t.lstrip("-").isdigit():
                continue
            c = int(t) / 1000.0
            anahtar = tur.replace("-thermal", "")
            ad = T(SICAKLIK_ADLARI.get(anahtar, anahtar))
            sonuc.append({"ad": ad, "c": c, "anahtar": anahtar})
            self.gecmis["isi:" + anahtar].append(c)
        if sonuc:
            self.gecmis["isi_maks"].append(max(s["c"] for s in sonuc))
        self.son["sicaklik"] = sonuc
        return sonuc

    # -- ag -----------------------------------------------------------------
    @staticmethod
    def varsayilan_arayuz():
        for s in _oku("/proc/net/route").splitlines()[1:]:
            p = s.split()
            if len(p) > 2 and p[1] == "00000000" and p[0] != "lo":
                return p[0]
        for s in _oku("/proc/net/dev").splitlines()[2:]:
            ad = s.split(":")[0].strip()
            if ad and ad != "lo":
                return ad
        return "lo"

    @staticmethod
    def arayuzler():
        return [s.split(":")[0].strip() for s in _oku("/proc/net/dev").splitlines()[2:]
                if s.split(":")[0].strip() not in ("lo", "")]

    @staticmethod
    def ipv4(arayuz):
        try:
            import fcntl
            sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                v = fcntl.ioctl(sk.fileno(), 0x8915, struct.pack("256s", arayuz[:15].encode()))
                ip = socket.inet_ntoa(v[20:24])
                m = fcntl.ioctl(sk.fileno(), 0x891b, struct.pack("256s", arayuz[:15].encode()))
                maske = socket.inet_ntoa(m[20:24])
            finally:
                sk.close()
            onek = sum(bin(int(x)).count("1") for x in maske.split("."))
            return ip, onek
        except (OSError, ImportError):
            return None, None

    def ag(self, arayuz=None):
        arayuz = arayuz if arayuz and arayuz != "otomatik" else self.varsayilan_arayuz()
        rx = tx = 0
        for s in _oku("/proc/net/dev").splitlines()[2:]:
            ad, _, v = s.partition(":")
            if ad.strip() == arayuz:
                p = v.split()
                rx, tx = int(p[0]), int(p[8])
        simdi = time.monotonic()
        onceki = self._ag_onceki.get(arayuz)
        hrx = htx = 0.0
        if onceki:
            dt = max(0.001, simdi - onceki[0])
            hrx, htx = max(0, rx - onceki[1]) / dt, max(0, tx - onceki[2]) / dt
        self._ag_onceki[arayuz] = (simdi, rx, tx)
        self.gecmis["rx:" + arayuz].append(hrx)
        self.gecmis["tx:" + arayuz].append(htx)
        ip, onek = self.ipv4(arayuz)
        durum = _oku("/sys/class/net/%s/operstate" % arayuz).strip()
        sonuc = {"arayuz": arayuz, "rx": hrx, "tx": htx, "rx_top": rx, "tx_top": tx, "ip": ip,
                 "onek": onek, "durum": durum, "kablosuz": os.path.isdir("/sys/class/net/%s/wireless" % arayuz)}
        self.son["ag"] = sonuc
        return sonuc

    # -- disk ---------------------------------------------------------------
    def disk(self, secim=None):
        okunan = yazilan = 0
        diskler = []
        for s in _oku("/proc/diskstats").splitlines():
            p = s.split()
            if len(p) < 10:
                continue
            ad = p[2]
            if not os.path.isdir("/sys/block/" + ad) or ad.startswith(("loop", "ram", "zram")):
                continue
            if secim and secim != "otomatik" and ad != secim:
                continue
            diskler.append(ad)
            okunan += int(p[5]) * 512
            yazilan += int(p[9]) * 512
        simdi = time.monotonic()
        ho = hy = 0.0
        if self._disk_onceki and self._disk_onceki[3] == secim:
            dt = max(0.001, simdi - self._disk_onceki[0])
            ho = max(0, okunan - self._disk_onceki[1]) / dt
            hy = max(0, yazilan - self._disk_onceki[2]) / dt
        self._disk_onceki = (simdi, okunan, yazilan, secim)
        self.gecmis["d_oku"].append(ho)
        self.gecmis["d_yaz"].append(hy)
        baglar = []
        gorulen = set()
        for s in _oku("/proc/mounts").splitlines():
            p = s.split()
            if len(p) < 3 or not p[0].startswith("/dev/") or p[0] in gorulen:
                continue
            nokta = p[1].replace("\\040", " ")
            if nokta != "/" and not nokta.startswith(("/media/", "/run/media/", "/mnt/", "/home")):
                continue
            try:
                st = os.statvfs(nokta)
            except OSError:
                continue
            top = st.f_blocks * st.f_frsize
            if top <= 0:
                continue
            gorulen.add(p[0])
            bos = st.f_bavail * st.f_frsize
            baglar.append({"nokta": nokta, "ad": "/" if nokta == "/" else os.path.basename(nokta),
                           "toplam": top, "kullanilan": top - bos, "oran": (top - bos) / float(top)})
        sonuc = {"oku": ho, "yaz": hy, "diskler": diskler, "baglar": baglar[:4]}
        self.son["disk"] = sonuc
        return sonuc

    # -- surecler -----------------------------------------------------------
    def surecler(self, sirala="cpu", adet=6):
        simdi = time.monotonic()
        tik = os.sysconf("SC_CLK_TCK")
        sayfa = os.sysconf("SC_PAGE_SIZE")
        yeni = {}
        liste = []
        dt = (simdi - self._surec_zaman) if self._surec_zaman else None
        ncpu = os.cpu_count() or 1
        for p in os.listdir("/proc"):
            if not p.isdigit():
                continue
            try:
                with open("/proc/%s/stat" % p, "rb") as f:
                    st = f.read().decode("utf-8", "replace")
                with open("/proc/%s/statm" % p, "rb") as f:
                    rss = int(f.read().split()[1]) * sayfa
            except (OSError, ValueError, IndexError):
                continue
            ad = st[st.find("(") + 1:st.rfind(")")]
            alan = st[st.rfind(")") + 2:].split()
            try:
                zaman = int(alan[11]) + int(alan[12])
            except (ValueError, IndexError):
                continue
            yeni[p] = zaman
            cpu = 0.0
            if dt and p in self._surec_onceki:
                cpu = (zaman - self._surec_onceki[p]) / float(tik) / dt / ncpu
            if rss == 0:
                continue                              # cekirdek is parcaciklari
            liste.append({"pid": int(p), "ad": ad, "cpu": cpu, "rss": rss})
        self._surec_onceki, self._surec_zaman = yeni, simdi
        liste.sort(key=lambda s: s["rss"] if sirala == "bellek" else (s["cpu"], s["rss"]), reverse=True)
        self.son["surec"] = liste[:adet]
        return liste[:adet]

    # -- baglantilar --------------------------------------------------------
    @staticmethod
    def _soket_tablosu(yol, v6=False):
        sonuc = []
        for s in _oku(yol).splitlines()[1:]:
            p = s.split()
            if len(p) < 4:
                continue
            yerel, uzak, durum = p[1], p[2], p[3]
            adr, _, port = yerel.partition(":")
            try:
                port = int(port, 16)
            except ValueError:
                continue
            if v6:
                acik = adr in ("00000000000000000000000000000000",)
                lo = adr == "00000000000000000000000001000000"
            else:
                acik = adr == "00000000"
                lo = adr.endswith("7F")
            sonuc.append({"port": port, "durum": durum, "herkese": acik, "yerel": lo,
                          "uzak": uzak})
        return sonuc

    def baglantilar(self):
        tcp = self._soket_tablosu("/proc/net/tcp") + self._soket_tablosu("/proc/net/tcp6", True)
        udp = self._soket_tablosu("/proc/net/udp") + self._soket_tablosu("/proc/net/udp6", True)
        dinleyen = {}
        for s in tcp:
            if s["durum"] == "0A":
                k = ("tcp", s["port"])
                dinleyen[k] = dinleyen.get(k, False) or s["herkese"]
        for s in udp:
            if s["durum"] == "07" and s["uzak"].startswith("0000") and s["port"] < 32768:
                k = ("udp", s["port"])
                dinleyen[k] = dinleyen.get(k, False) or s["herkese"]
        kurulu = sum(1 for s in tcp if s["durum"] == "01")
        liste = sorted(({"proto": k[0], "port": k[1], "herkese": v} for k, v in dinleyen.items()),
                       key=lambda d: (not d["herkese"], d["port"]))
        sonuc = {"dinleyen": liste, "kurulu": kurulu}
        self.gecmis["baglanti"].append(kurulu)
        self.son["baglanti"] = sonuc
        return sonuc

    # -- agdaki cihazlar ----------------------------------------------------
    def _uretici(self, mac):
        on = mac.replace(":", "").upper()[:6]
        if on in self._uretici_cache:
            return self._uretici_cache[on]
        ad = ""
        if int(on[1], 16) & 2:                      # yerel yonetilen (rastgele) MAC
            ad = T({"tr": "Rastgele MAC", "en": "Random MAC"})
        else:
            try:
                with open("/usr/share/nmap/nmap-mac-prefixes", encoding="utf-8", errors="replace") as f:
                    for s in f:
                        if s.startswith(on):
                            ad = s[7:].strip()
                            break
            except OSError:
                pass
        self._uretici_cache[on] = ad
        return ad

    def _ad_coz(self, ip):
        try:
            socket.setdefaulttimeout(2.0)
            ad = socket.gethostbyaddr(ip)[0]
        except (OSError, UnicodeError):
            ad = ""
        finally:
            socket.setdefaulttimeout(None)
        with self._kilit:
            self._ad_cache[ip] = ad.split(".")[0] if ad and not ad[0].isdigit() else ""

    @staticmethod
    def gecit():
        for s in _oku("/proc/net/route").splitlines()[1:]:
            p = s.split()
            if len(p) > 2 and p[1] == "00000000" and p[0] != "lo":
                try:
                    return socket.inet_ntoa(struct.pack("<L", int(p[2], 16)))
                except (ValueError, struct.error):
                    return None
        return None

    def _neigh_oku(self):
        """Is parcaciginda: `ip -j neigh` + uretici adlari (dosya taramasi ana dongude yapilmaz)."""
        ip_ = _arac("ip") or "ip"
        try:
            veri = json.loads(_komut([ip_, "-j", "neigh", "show"], 4).stdout or "[]")
        except (OSError, subprocess.SubprocessError, ValueError):
            veri = []
        sonuc = []
        for d in veri:
            ip, mac, durum = d.get("dst"), d.get("lladdr"), d.get("state") or []
            if not ip or not mac or ":" in ip or "FAILED" in durum or "INCOMPLETE" in durum:
                continue
            sonuc.append({"ip": ip, "mac": mac.lower(), "durum": durum[0] if durum else "",
                          "uretici": self._uretici(mac)})
        return sonuc

    def cihazlar(self, zorla=False):
        self._neigh.tetikle(zorla)
        if self._neigh.sonuc is not None and self._neigh.surum != self._neigh_islenen:
            self._neigh_islenen = self._neigh.surum
            gecit = self.gecit()
            for d in self._neigh.sonuc:
                ip = d["ip"]
                g = self._cihazlar.setdefault(ip, {"ip": ip})
                g.update(d, gorulme=time.time(), gecit=ip == gecit)
                if ip not in self._ad_cache:
                    self._ad_cache[ip] = ""
                    threading.Thread(target=self._ad_coz, args=(ip,), daemon=True).start()
            # 10 dakikadir gorulmeyenler listeden duser
            for ip in [i for i, g in self._cihazlar.items() if time.time() - g.get("gorulme", 0) > 600]:
                del self._cihazlar[ip]
        with self._kilit:
            for ip, g in self._cihazlar.items():
                g["ad"] = self._ad_cache.get(ip, "")
        liste = sorted(self._cihazlar.values(),
                       key=lambda g: (not g.get("gecit"), tuple(int(x) for x in g["ip"].split("."))))
        self.son["cihaz"] = liste
        return liste

    def tara(self, bitince=None):
        """nmap -sn ile yerel aga ping taramasi (root gerekmez). Arka planda calisir."""
        if self.tarama_suruyor:
            return False
        ag_ = self.ag()
        if not ag_.get("ip") or not ag_.get("onek"):
            return False
        onek = max(ag_["onek"], 22)                  # en fazla /22 (1024 adres)
        ip = struct.unpack("!L", socket.inet_aton(ag_["ip"]))[0]
        maske = (0xFFFFFFFF << (32 - onek)) & 0xFFFFFFFF
        hedef = "%s/%d" % (socket.inet_ntoa(struct.pack("!L", ip & maske)), onek)
        nmap = next((p for p in ("/usr/bin/nmap", "/usr/sbin/nmap") if os.access(p, os.X_OK)), None)

        def is_():
            self.tarama_suruyor = True
            try:
                if nmap:
                    subprocess.run([nmap, "-sn", "-n", "-T4", "--max-retries", "1", hedef],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
                                   env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
                else:                                # nmap yoksa: ping ile kisa tarama
                    taban = ip & maske
                    for i in range(1, min(254, (1 << (32 - onek)) - 2) + 1):
                        subprocess.Popen(["ping", "-c1", "-W1", socket.inet_ntoa(struct.pack("!L", taban + i))],
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    time.sleep(3)
            except (OSError, subprocess.SubprocessError):
                pass
            finally:
                self.tarama_suruyor = False
                self.son_tarama = time.monotonic()
                self._neigh.zaman = -1e9          # tarama bitti: komsu tablosunu hemen yeniden oku
                if bitince:
                    bitince()
        threading.Thread(target=is_, daemon=True).start()
        return True

    # -- ag kimligi ---------------------------------------------------------
    def _nm_oku(self):
        nm = _arac("nmcli")
        if not nm:
            return {}
        try:
            r = _komut([nm, "-t", "-f", "ACTIVE,SSID,SIGNAL", "dev", "wifi", "list", "--rescan", "no"], 4)
        except (OSError, subprocess.SubprocessError):
            return {}
        for s in r.stdout.splitlines():
            p = _nm_bol(s)
            if len(p) >= 3 and p[0] == "yes":
                try:
                    return {"ssid": p[1], "sinyal": int(p[2] or 0)}
                except ValueError:
                    return {"ssid": p[1], "sinyal": 0}
        return {}

    def ag_bilgi(self):
        a = self.ag()
        self._nm_is.tetikle()
        self._nm = self._nm_is.sonuc or {}
        gecit = self.gecit() or ""
        dns = []
        for s in _oku("/run/systemd/resolve/resolv.conf").splitlines() or _oku("/etc/resolv.conf").splitlines():
            if s.startswith("nameserver"):
                dns.append(s.split()[1])
        mac = _oku("/sys/class/net/%s/address" % a["arayuz"]).strip()
        sonuc = dict(a, ana_bilgisayar=socket.gethostname(), gecit=gecit, dns=dns[:2], mac=mac,
                     ssid=self._nm.get("ssid", ""), sinyal=self._nm.get("sinyal"))
        self.son["ag_bilgi"] = sonuc
        return sonuc

    # -- yakindaki Wi-Fi aglari ---------------------------------------------
    def _wifi_oku(self):
        nm = _arac("nmcli")
        if not nm:
            return {"hata": "nmcli"}
        try:
            r = _komut([nm, "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,CHAN,BSSID", "dev", "wifi", "list",
                        "--rescan", "auto"], 8)
        except subprocess.TimeoutExpired:
            return {"hata": "zaman"}
        except (OSError, subprocess.SubprocessError):
            return {"hata": "nmcli"}
        aglar = {}
        for s in r.stdout.splitlines():
            p = _nm_bol(s)
            if len(p) < 6:
                continue
            try:
                sinyal = int(p[2] or 0)
            except ValueError:
                sinyal = 0
            ssid = p[1] or T({"tr": "(gizli ağ)", "en": "(hidden)"})
            a = {"bagli": p[0].strip() == "*", "ssid": ssid, "sinyal": sinyal,
                 "guvenlik": p[3].strip() if p[3].strip() not in ("", "--") else "", "kanal": p[4], "bssid": p[5]}
            onceki = aglar.get(ssid)
            if onceki is None or a["bagli"] or (sinyal > onceki["sinyal"] and not onceki["bagli"]):
                aglar[ssid] = a
        liste = sorted(aglar.values(), key=lambda a: (not a["bagli"], -a["sinyal"]))
        if not liste and r.returncode != 0:
            return {"hata": "aygit"}
        return {"aglar": liste}

    def wifi(self, zorla=False):
        self._wifi_is.tetikle(zorla)
        self.son["wifi"] = self._wifi_is.sonuc or {"bekle": True}
        return self.son["wifi"]

    # -- gecikme (ping) -----------------------------------------------------
    @staticmethod
    def _ping_bir(hedef, gecit=False):
        """Milisaniye ya da None. ping yoksa TCP baglanti suresiyle olcer (root gerekmez)."""
        ping = _arac("ping")
        if ping:
            try:
                r = _komut([ping, "-n", "-c1", "-W1", hedef], 3)
                i = r.stdout.find("time=")
                if i < 0:
                    i = r.stdout.find("time<")
                if i >= 0:
                    return float(r.stdout[i + 5:].split()[0].replace("ms", "")), "icmp"
                return None, "icmp"
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
        for port in ((53, 80, 443) if gecit else (443, 53, 80)):
            t0 = time.monotonic()
            try:
                sk = socket.create_connection((hedef, port), timeout=1.2)
                sk.close()
                return (time.monotonic() - t0) * 1000.0, "tcp"
            except ConnectionRefusedError:            # RST de bir cevaptir: yol acik
                return (time.monotonic() - t0) * 1000.0, "tcp"
            except OSError:
                continue
        return None, "tcp"

    def _ping_tur(self):
        sonuc = {}
        g = self.gecit()
        if g:
            sonuc["gecit"] = self._ping_bir(g, True) + (g,)
        for h in self._ping_hedefler:
            sonuc[h] = self._ping_bir(h) + (h,)
        return sonuc

    def ping(self, hedefler=("1.1.1.1",), aralik=2):
        self._ping_hedefler = tuple(hedefler) or ("1.1.1.1",)
        self._ping_is.aralik = max(1, int(aralik))
        self._ping_is.tetikle()
        if self._ping_is.sonuc is not None and self._ping_is.surum != self._ping_islenen:
            self._ping_islenen = self._ping_is.surum
            for anahtar, (ms, yontem, adres) in self._ping_is.sonuc.items():
                self.gecmis["ping:" + anahtar].append(ms if ms is not None else -1.0)
        s = self._ping_is.sonuc or {}
        self.son["ping"] = {k: {"ms": v[0], "yontem": v[1], "adres": v[2]} for k, v in s.items()}
        return self.son["ping"]

    # -- USB aygitlari ------------------------------------------------------
    def usb(self):
        kok = "/sys/bus/usb/devices"
        try:
            adlar = os.listdir(kok)
        except OSError:
            self.son["usb"] = None
            return None
        liste = []
        simdi = time.time()
        gorulen = set()
        ilk_tarama = not self._usb_ilk
        for a in adlar:
            if ":" in a or a.startswith("usb"):
                continue
            d = os.path.join(kok, a)
            vid, pid = _oku(d + "/idVendor").strip(), _oku(d + "/idProduct").strip()
            if not vid:
                continue
            anahtar = "%s/%s:%s" % (a, vid, pid)
            gorulen.add(anahtar)
            ilk = self._usb_ilk.setdefault(anahtar, 0 if ilk_tarama else simdi)
            sinif = _oku(d + "/bDeviceClass").strip().lower()
            if sinif in ("00", ""):                  # sinif arayuzde: ilk arayuzun sinifina bak
                sinif = _oku(os.path.join(d, a + ":1.0", "bInterfaceClass")).strip().lower()
            try:
                hiz = float(_oku(d + "/speed").strip() or 0)
            except ValueError:
                hiz = 0
            liste.append({"yol": a, "vid": vid, "pid": pid, "urun": _oku(d + "/product").strip(),
                          "uretici": _oku(d + "/manufacturer").strip(), "sinif": sinif, "hiz": hiz,
                          "hub": sinif == "09", "yeni": ilk and simdi - ilk < 120})
        if not self._usb_ilk:
            self._usb_ilk[""] = 0                      # ilk tarama yapildi isareti
        for k in [k for k in self._usb_ilk if k and k not in gorulen]:
            del self._usb_ilk[k]
        liste.sort(key=lambda u: [int(x) if x.isdigit() else 0 for x in u["yol"].replace("-", ".").split(".")])
        self.son["usb"] = liste
        return liste

    # -- guvenlik durumu ----------------------------------------------------
    def _guvenlik_oku(self):
        s = {}
        conf = _oku("/etc/ufw/ufw.conf")
        s["ufw_kurulu"] = bool(conf) or bool(_arac("ufw"))
        s["ufw_acik"] = "ENABLED=yes" in conf.replace(" ", "")
        birimler = ("ufw", "ssh", "fail2ban", "carotpot")
        s["servis"] = {}
        sc = _arac("systemctl")
        if sc:
            try:
                r = _komut([sc, "is-active"] + list(birimler), 4)
                s["servis"] = dict(zip(birimler, r.stdout.split()))
            except (OSError, subprocess.SubprocessError):
                pass
        if s["servis"].get("ufw") == "inactive":
            s["ufw_acik"] = False
        s["basarisiz"] = None
        jc = _arac("journalctl")
        if jc:
            try:
                r = _komut([jc, "--no-pager", "-o", "cat", "--since", "-24h", "-g",
                            "Failed password|authentication failure|FAILED LOGIN|Invalid user"], 8)
                hata = (r.stderr or "").lower()
                if "not seeing messages" not in hata and "insufficient permissions" not in hata and \
                        "pattern" not in hata:
                    s["basarisiz"] = sum(1 for x in r.stdout.splitlines() if x.strip() and not x.startswith("-- "))
            except (OSError, subprocess.SubprocessError):
                pass
        return s

    def guvenlik(self):
        self._guv_is.tetikle()
        b = self.son.get("baglanti") or self.baglantilar()
        s = dict(self._guv_is.sonuc or {"bekle": True})
        s["acik_port"] = sum(1 for d in b["dinleyen"] if d["herkese"])
        self.son["guvenlik"] = s
        return s

    # -- GPU / NPU (devfreq) ------------------------------------------------
    def gpu(self):
        kok = "/sys/class/devfreq"
        liste = []
        try:
            adlar = sorted(os.listdir(kok))
        except OSError:
            adlar = []
        for a in adlar:
            d = os.path.join(kok, a)
            try:
                cur = int(_oku(d + "/cur_freq").strip() or 0)
                mx = int(_oku(d + "/max_freq").strip() or 0)
            except ValueError:
                continue
            ys = _oku(d + "/load").strip().split("@")[0]
            yuk = int(ys) / 100.0 if ys.isdigit() else None
            al = a.lower()
            tur = "gpu" if "gpu" in al else ("npu" if "npu" in al else ("dmc" if "dmc" in al else "diger"))
            oran = yuk if yuk is not None else (cur / float(mx) if mx else 0.0)
            self.gecmis["gpu:" + a].append(oran)
            liste.append({"ad": a, "tur": tur, "cur": cur, "max": mx, "yuk": yuk, "oran": oran,
                          "vali": _oku(d + "/governor").strip()})
        liste.sort(key=lambda x: ("gpu", "npu", "dmc", "diger").index(x["tur"]))
        isi = {}
        for z in (self.son.get("sicaklik") or self.sicaklik()):
            if z["anahtar"] in ("gpu", "npu"):
                isi[z["anahtar"]] = z["c"]
        self.son["gpu"] = {"aygitlar": liste, "isi": isi}
        return self.son["gpu"]

    # -- Bluetooth ----------------------------------------------------------
    def _bt_oku(self):
        try:
            adaptorler = sorted(a for a in os.listdir("/sys/class/bluetooth") if a.startswith("hci"))
        except OSError:
            adaptorler = []
        engelli = False
        try:
            for r in os.listdir("/sys/class/rfkill"):
                if _oku("/sys/class/rfkill/%s/type" % r).strip() == "bluetooth" and \
                        (_oku("/sys/class/rfkill/%s/soft" % r).strip() == "1" or
                         _oku("/sys/class/rfkill/%s/hard" % r).strip() == "1"):
                    engelli = True
        except OSError:
            pass
        if not adaptorler:
            return {"durum": "yok"}
        bc = _arac("bluetoothctl")
        if not bc:
            return {"durum": "arac_yok", "adaptor": adaptorler[0], "engelli": engelli}

        def aygitlar(*arg):
            try:
                r = _komut([bc] + list(arg), 3)
            except (OSError, subprocess.SubprocessError):
                return None
            if r.returncode != 0 or "Invalid" in r.stdout:
                return None
            out = []
            for s in r.stdout.splitlines():
                p = s.split(" ", 2)
                if len(p) >= 2 and p[0] == "Device":
                    out.append({"mac": p[1], "ad": p[2] if len(p) > 2 else p[1]})
            return out
        try:
            show = _komut([bc, "show"], 3).stdout
        except (OSError, subprocess.SubprocessError):
            show = ""
        acik = "Powered: yes" in show
        bagli = aygitlar("devices", "Connected") or []
        eslesmis = aygitlar("devices", "Paired")
        if eslesmis is None:
            eslesmis = aygitlar("paired-devices") or []
        bmac = {d["mac"] for d in bagli}
        return {"durum": "tamam", "adaptor": adaptorler[0], "engelli": engelli, "acik": acik,
                "bagli": bagli, "eslesmis": [d for d in eslesmis if d["mac"] not in bmac],
                "servis": bool(show.strip())}

    def bluetooth(self):
        self._bt_is.tetikle()
        self.son["bluetooth"] = self._bt_is.sonuc or {"durum": "bekle"}
        return self.son["bluetooth"]

    # -- sistem bilgisi -----------------------------------------------------
    def sistem_bilgi(self):
        if not self._sabit:
            os_ad = ""
            for s in _oku("/etc/os-release").splitlines():
                if s.startswith("PRETTY_NAME="):
                    os_ad = s.split("=", 1)[1].strip().strip('"')
            model = _oku("/proc/device-tree/model").strip("\x00\n ")
            if not model:
                for s in _oku("/proc/cpuinfo").splitlines():
                    if s.lower().startswith(("model name", "hardware")):
                        model = s.split(":", 1)[1].strip()
                        break
            u = os.uname()
            try:
                import pwd
                kul = pwd.getpwuid(os.getuid()).pw_name
            except (ImportError, KeyError):
                kul = os.environ.get("USER", "")
            self._sabit = {"os": os_ad or u.sysname, "cekirdek": u.release, "mimari": u.machine,
                           "model": model, "kullanici": kul}
        acik = _oku("/proc/uptime").split()
        arayuz = self.varsayilan_arayuz()
        ip, _o = self.ipv4(arayuz)
        b = self.son.get("bellek") or self.bellek()
        s = dict(self._sabit, ana=socket.gethostname(), acik=float(acik[0]) if acik else 0.0, ip=ip,
                 arayuz=arayuz, ram=b["toplam"], cekirdek_sayisi=os.cpu_count() or 1)
        self.son["sistem_bilgi"] = s
        return s


# ---------------------------------------------------------------------------
# Kart cercevesi
# ---------------------------------------------------------------------------

UST = 40          # baslik seridi yuksekligi


def kart(cr, w, h, ayar, baslik=None, alt_baslik=None):
    """Kart zemini + baslik. Icerigin basladigi y'yi dondurur."""
    alfa = float((ayar or {}).get("saydamlik", 0.80))
    vrg = vurgu(ayar)
    yuvarlak(cr, 0.5, 0.5, w - 1, h - 1, 14)
    cr.set_source_rgba(ZEMIN[0], ZEMIN[1], ZEMIN[2], alfa)
    cr.fill_preserve()
    cr.set_source_rgba(vrg[0], vrg[1], vrg[2], 0.38)
    cr.set_line_width(1)
    cr.stroke()
    if baslik is None or not (ayar or {}).get("baslik", True):
        return 14
    # vurgu noktasi + baslik
    cr.arc(18, 20, 3.2, 0, 2 * math.pi)
    cr.set_source_rgb(*vrg)
    cr.fill()
    yaz(cr, buyuk(baslik), 28, 12, 10.5, SOLUK, kalin=Pango.Weight.SEMIBOLD, harf_araligi=1.1,
        genislik=w - 28 - 44)
    if alt_baslik:
        yaz(cr, alt_baslik, w - 42, 13, 10, SILIK, hiza="sag")
    return UST


# ---------------------------------------------------------------------------
# Widget cizimleri: ciz(cr, w, h, t: Toplayici, ayar)
# ---------------------------------------------------------------------------

def ciz_sistem(cr, w, h, t, ayar):
    c = t.son.get("cpu") or {"toplam": 0, "cekirdekler": [], "frekans": []}
    b = t.son.get("bellek") or {}
    y = t.son.get("yuk") or {"yuk": [0, 0, 0], "acik": 0}
    vrg = vurgu(ayar)
    ust = kart(cr, w, h, ayar, T({"tr": "Sistem", "en": "System"}), sure(y.get("acik", 0)))
    sol = 16
    gw = w - 32
    # islemci satiri
    yaz(cr, T({"tr": "İşlemci", "en": "CPU"}), sol, ust, 11, SOLUK)
    yaz(cr, "%d%%" % round(c["toplam"] * 100), w - 16, ust - 3, 17, YAZI, kalin=True, hiza="sag")
    grafik_h = max(24, int((h - ust - 110) * 0.55))
    cizgi_grafik(cr, sol, ust + 22, gw, grafik_h, t.gecmis["cpu"], vrg, maks=1.0)
    yy = ust + 22 + grafik_h + 8
    # cekirdek cubuklari
    ck = c["cekirdekler"] or [0] * (os.cpu_count() or 4)
    n = len(ck)
    aralik = 4
    cw = (gw - aralik * (n - 1)) / float(n)
    ch = 18
    for i, o in enumerate(ck):
        x = sol + i * (cw + aralik)
        yuvarlak(cr, x, yy, cw, ch, 3)
        cr.set_source_rgba(1, 1, 1, 0.10)
        cr.fill()
        if o > 0.01:
            yuvarlak(cr, x, yy + ch * (1 - o), cw, ch * o, 3)
            cr.set_source_rgb(*oran_rengi(o, vrg))
            cr.fill()
    yy += ch + 12
    # bellek
    if b:
        yaz(cr, T({"tr": "Bellek", "en": "Memory"}), sol, yy, 11, SOLUK)
        yaz(cr, "%s / %s" % (bayt(b["kullanilan"]), bayt(b["toplam"])), w - 16, yy, 11, YAZI,
            hiza="sag", kalin=Pango.Weight.SEMIBOLD)
        cubuk(cr, sol, yy + 20, gw, 6, b["oran"], oran_rengi(b["oran"], vrg))
        yy += 34
    if yy + 14 < h:
        l = y["yuk"]
        yaz(cr, T({"tr": "Yük", "en": "Load"}) + "  " + "  ".join(sayi(v, 2) for v in l), sol, yy, 10.5, SILIK,
            mono=False)


def ciz_bellek(cr, w, h, t, ayar):
    b = t.son.get("bellek") or {"toplam": 1, "kullanilan": 0, "gercek": 0, "onbellek": 0,
                                "swap_toplam": 0, "swap_kul": 0, "oran": 0, "paylasilan": 0}
    vrg = vurgu(ayar)
    ust = kart(cr, w, h, ayar, T({"tr": "Bellek", "en": "Memory"}))
    r = min((h - ust - 18) / 2.0, w * 0.22)
    cx, cy = 16 + r + 6, ust + (h - ust - 10) / 2.0
    halka(cr, cx, cy, r - 6, b["oran"], oran_rengi(b["oran"], vrg), kalinlik=max(7, r * 0.17))
    yaz(cr, "%d%%" % round(b["oran"] * 100), cx, cy - r * 0.32, max(14, r * 0.42), YAZI, kalin=True,
        hiza="orta")
    yaz(cr, T({"tr": "kullanımda", "en": "in use"}), cx, cy + r * 0.18, 10, SOLUK, hiza="orta")
    x = cx + r + 16
    gw = w - x - 16
    satirlar = [
        (T({"tr": "Kullanılan", "en": "Used"}), bayt(b["kullanilan"]), YAZI),
        (T({"tr": "Uygulamalar", "en": "Apps"}), bayt(b["gercek"]), vrg),
        (T({"tr": "Önbellek", "en": "Cache"}), bayt(b["onbellek"]), SOLUK),
        (T({"tr": "Toplam", "en": "Total"}), bayt(b["toplam"]), SOLUK),
    ]
    if b["swap_toplam"]:
        satirlar.append(("zram", "%s / %s" % (bayt(b["swap_kul"]), bayt(b["swap_toplam"])), SOLUK))
    yy = ust + 2
    adim = min(24, (h - ust - 50) / float(len(satirlar)))
    for ad, deger, renk in satirlar:
        yaz(cr, ad, x, yy, 11, SILIK)
        yaz(cr, deger, x + gw, yy, 11.5, renk, hiza="sag", kalin=Pango.Weight.SEMIBOLD)
        yy += adim
    cizgi_grafik(cr, x, h - 40, gw, 26, t.gecmis["bellek"], vrg, maks=1.0)


def ciz_sicaklik(cr, w, h, t, ayar):
    s = t.son.get("sicaklik") or []
    vrg = vurgu(ayar)
    f = (ayar or {}).get("birim") == "F"

    def d(c):
        return ("%d°F" % round(c * 9 / 5 + 32)) if f else ("%d°C" % round(c))
    maks = max((x["c"] for x in s), default=0)
    ust = kart(cr, w, h, ayar, T({"tr": "Sıcaklık", "en": "Temperature"}), d(maks) if s else None)
    if not s:
        yaz(cr, T({"tr": "Sıcaklık algılayıcısı bulunamadı", "en": "No temperature sensors"}), w / 2.0,
            h / 2.0 - 8, 11, SOLUK, hiza="orta")
        return
    sol, gw = 16, w - 32
    graf_h = 0
    kalan = h - ust - 14
    satir_h = 26
    if kalan - len(s) * satir_h > 50:
        graf_h = min(54, kalan - len(s) * satir_h - 12)
        cizgi_grafik(cr, sol, ust, gw, graf_h, t.gecmis["isi_maks"], sicaklik_rengi(maks), maks=100.0)
        ust += graf_h + 12
    satir_h = min(28, max(18, (h - ust - 10) / float(len(s))))
    for i, x in enumerate(sorted(s, key=lambda x: -x["c"])):
        yy = ust + i * satir_h
        if yy + 14 > h - 6:
            break
        yaz(cr, x["ad"], sol, yy, 11, SOLUK, genislik=gw * 0.45)
        cubuk(cr, sol + gw * 0.47, yy + 6, gw * 0.35, 5, x["c"] / 100.0, sicaklik_rengi(x["c"]))
        yaz(cr, d(x["c"]), sol + gw, yy, 11.5, YAZI, hiza="sag", kalin=Pango.Weight.SEMIBOLD)


def ciz_ag_hiz(cr, w, h, t, ayar):
    a = t.son.get("ag") or {"arayuz": "-", "rx": 0, "tx": 0, "rx_top": 0, "tx_top": 0, "ip": None,
                            "durum": ""}
    vrg = vurgu(ayar)
    ust = kart(cr, w, h, ayar, T({"tr": "Ağ trafiği", "en": "Network traffic"}), a["arayuz"])
    sol, gw = 16, w - 32
    yari = gw / 2.0
    yaz(cr, "↓ " + T({"tr": "İndirme", "en": "Down"}), sol, ust, 10.5, SOLUK)
    yaz(cr, bayt(a["rx"], hiz=True), sol, ust + 16, 17, YAZI, kalin=True)
    yaz(cr, "↑ " + T({"tr": "Yükleme", "en": "Up"}), sol + yari, ust, 10.5, SOLUK)
    yaz(cr, bayt(a["tx"], hiz=True), sol + yari, ust + 16, 17, (1.0, 0.549, 0.169), kalin=True)
    gy = ust + 48
    gh = h - gy - 30
    if gh > 16:
        rx, tx = t.gecmis["rx:" + a["arayuz"]], t.gecmis["tx:" + a["arayuz"]]
        m = max(max(rx, default=0), max(tx, default=0), 1024)
        cizgi_grafik(cr, sol, gy, gw, gh, rx, vrg, maks=m)
        cizgi_grafik(cr, sol, gy, gw, gh, tx, (1.0, 0.549, 0.169), maks=m, dolgu=False, kalinlik=1.3)
        yaz(cr, bayt(m, hiz=True), sol + gw, gy - 2, 9, SILIK, hiza="sag")
    durum = a["ip"] or T({"tr": "bağlı değil", "en": "not connected"})
    yaz(cr, "%s   ·   ↓ %s  ↑ %s" % (durum, bayt(a["rx_top"]), bayt(a["tx_top"])), sol, h - 24, 10,
        SILIK, genislik=gw)


def ciz_disk(cr, w, h, t, ayar):
    d = t.son.get("disk") or {"oku": 0, "yaz": 0, "baglar": [], "diskler": []}
    vrg = vurgu(ayar)
    ust = kart(cr, w, h, ayar, T({"tr": "Disk", "en": "Disk"}), ", ".join(d["diskler"][:2]) or None)
    sol, gw = 16, w - 32
    yari = gw / 2.0
    yaz(cr, T({"tr": "Okuma", "en": "Read"}), sol, ust, 10.5, SOLUK)
    yaz(cr, bayt(d["oku"], hiz=True), sol, ust + 16, 16, YAZI, kalin=True)
    yaz(cr, T({"tr": "Yazma", "en": "Write"}), sol + yari, ust, 10.5, SOLUK)
    yaz(cr, bayt(d["yaz"], hiz=True), sol + yari, ust + 16, 16, (1.0, 0.549, 0.169), kalin=True)
    gy = ust + 46
    bag_h = 30 * len(d["baglar"])
    gh = h - gy - bag_h - 16
    if gh > 14:
        m = max(max(t.gecmis["d_oku"], default=0), max(t.gecmis["d_yaz"], default=0), 64 * 1024)
        cizgi_grafik(cr, sol, gy, gw, gh, t.gecmis["d_oku"], vrg, maks=m)
        cizgi_grafik(cr, sol, gy, gw, gh, t.gecmis["d_yaz"], (1.0, 0.549, 0.169), maks=m, dolgu=False,
                     kalinlik=1.3)
        gy += gh + 10
    for b in d["baglar"]:
        if gy + 22 > h:
            break
        yaz(cr, b["ad"], sol, gy, 10.5, SOLUK, genislik=gw * 0.5)
        yaz(cr, "%s / %s" % (bayt(b["kullanilan"]), bayt(b["toplam"])), sol + gw, gy, 10.5, YAZI,
            hiza="sag")
        cubuk(cr, sol, gy + 17, gw, 5, b["oran"], oran_rengi(b["oran"], vrg))
        gy += 30


def ciz_ag_cihaz(cr, w, h, t, ayar):
    liste = t.son.get("cihaz") or []
    vrg = vurgu(ayar)
    alt = ("%d " % len(liste)) + T({"tr": "cihaz", "en": "devices"})
    if t.tarama_suruyor:
        alt = T({"tr": "taranıyor…", "en": "scanning…"})
    ust = kart(cr, w, h, ayar, T({"tr": "Ağdaki cihazlar", "en": "Devices on network"}), alt)
    sol, gw = 16, w - 32
    # tara dugmesi (alt serit); konumu ciz_ag_cihaz_dugme ile ayni
    dx, dy, dw, dh = tara_dugmesi(w, h)
    yuvarlak(cr, dx, dy, dw, dh, dh / 2.0)
    cr.set_source_rgba(vrg[0], vrg[1], vrg[2], 0.22 if not t.tarama_suruyor else 0.10)
    cr.fill()
    yaz(cr, T({"tr": "Ağı tara", "en": "Scan network"}) if not t.tarama_suruyor else
        T({"tr": "Taranıyor…", "en": "Scanning…"}), dx + dw / 2.0, dy + 5, 10.5, YAZI, hiza="orta",
        kalin=Pango.Weight.SEMIBOLD)
    kendi = t.son.get("ag", {}).get("ip")
    if kendi:
        yaz(cr, T({"tr": "Bu cihaz: ", "en": "This device: "}) + kendi, sol, dy + 6, 10, SILIK,
            genislik=gw - dw - 10)
    satir_h = 34
    sig = int((dy - ust - 4) // satir_h)
    if not liste:
        yaz(cr, T({"tr": "Henüz cihaz görülmedi.\n“Ağı tara” ile arayın.",
                   "en": "No devices seen yet.\nUse “Scan network”."}), w / 2.0, ust + 14, 11, SOLUK,
            hiza="orta", genislik=gw)
        return
    for i, g in enumerate(liste[:sig]):
        yy = ust + i * satir_h
        renk = SARI if g.get("gecit") else (YESIL if g.get("durum") == "REACHABLE" else SOLUK)
        cr.arc(sol + 4, yy + 9, 3.5, 0, 2 * math.pi)
        cr.set_source_rgb(*renk)
        cr.fill()
        ad = g.get("ad") or g.get("uretici") or T({"tr": "Bilinmeyen cihaz", "en": "Unknown device"})
        if g.get("gecit"):
            ad = T({"tr": "Ağ geçidi", "en": "Gateway"}) + " · " + ad
        yaz(cr, ad, sol + 14, yy, 11, YAZI, genislik=gw * 0.6 - 14, kalin=Pango.Weight.MEDIUM)
        yaz(cr, g["ip"], sol + gw, yy, 11, vrg, hiza="sag", mono=True)
        yaz(cr, g.get("mac", ""), sol + 14, yy + 16, 9.5, SILIK, mono=True)
        if g.get("uretici") and g.get("ad"):
            yaz(cr, g["uretici"], sol + gw, yy + 16, 9.5, SILIK, hiza="sag", genislik=gw * 0.45)
    if len(liste) > sig:
        yaz(cr, "+%d" % (len(liste) - sig), sol + gw, dy - 16, 9.5, SILIK, hiza="sag")


def tara_dugmesi(w, h):
    dw, dh = 112, 26
    return w - 16 - dw, h - 12 - dh, dw, dh


def ciz_saat(cr, w, h, t, ayar):
    ayar = ayar or {}
    vrg = vurgu(ayar)
    kart(cr, w, h, ayar)
    simdi = time.localtime()
    bicim = "%H:%M:%S" if ayar.get("saniye") else "%H:%M"
    tarih = ayar.get("tarih", True)
    # yukseklige gore olcekle: saat + (tarih) + vurgu cizgisi dikeyde ortali, tasma yok
    boyut = min((h - 22) / (1.75 if tarih else 1.25), w * (0.20 if ayar.get("saniye") else 0.28))
    tb = max(10, min(15, boyut * 0.26))
    toplam = boyut * 1.22 + (tb * 1.5 if tarih else 0)
    y0 = max(4, (h - 10 - toplam) / 2.0)
    yaz(cr, time.strftime(bicim, simdi), w / 2.0, y0, boyut, YAZI, kalin=Pango.Weight.SEMIBOLD,
        hiza="orta", harf_araligi=1)
    if tarih:
        metin = tarih_metni(simdi.tm_year, simdi.tm_mon, simdi.tm_mday, simdi.tm_wday)
        yaz(cr, metin, w / 2.0, y0 + boyut * 1.28, tb, SOLUK, hiza="orta", genislik=w - 24)
    cr.rectangle(w / 2.0 - 18, h - 9, 36, 3)
    cr.set_source_rgb(*vrg)
    cr.fill()


def _b(metin):
    return metin.split()


AYLAR = {
    "tr": _b("Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık"),
    "en": _b("January February March April May June July August September October November December"),
    "de": _b("Januar Februar März April Mai Juni Juli August September Oktober November Dezember"),
    "ru": _b("Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь"),
    "es": _b("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"),
    "pt": _b("janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro"),
    "fr": _b("janvier février mars avril mai juin juillet août septembre octobre novembre décembre"),
    "ar": _b("يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر"),
    "ja": ["%d月" % i for i in range(1, 13)],
    "zh": ["%d月" % i for i in range(1, 13)],
    "hi": _b("जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर"),
}
# Rusca tarihte ay adi tamlayan halinde yazilir (22 декабря), takvim basliginda yalin (Декабрь)
AYLAR_RU_TARIH = _b("января февраля марта апреля мая июня июля августа сентября октября ноября декабря")
GUNLER_UZUN = {
    "tr": _b("Pazartesi Salı Çarşamba Perşembe Cuma Cumartesi Pazar"),
    "en": _b("Monday Tuesday Wednesday Thursday Friday Saturday Sunday"),
    "de": _b("Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag"),
    "ru": _b("понедельник вторник среда четверг пятница суббота воскресенье"),
    "es": _b("lunes martes miércoles jueves viernes sábado domingo"),
    "pt": _b("segunda-feira terça-feira quarta-feira quinta-feira sexta-feira sábado domingo"),
    "fr": _b("lundi mardi mercredi jeudi vendredi samedi dimanche"),
    "ar": _b("الاثنين الثلاثاء الأربعاء الخميس الجمعة السبت الأحد"),
    "ja": _b("月曜日 火曜日 水曜日 木曜日 金曜日 土曜日 日曜日"),
    "zh": _b("星期一 星期二 星期三 星期四 星期五 星期六 星期日"),
    "hi": _b("सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार"),
}
GUNLER_KISA = {
    "tr": _b("Pt Sa Ça Pe Cu Ct Pz"), "en": _b("Mo Tu We Th Fr Sa Su"), "de": _b("Mo Di Mi Do Fr Sa So"),
    "ru": _b("Пн Вт Ср Чт Пт Сб Вс"), "es": _b("L M X J V S D"), "pt": _b("S T Q Q S S D"),
    "fr": _b("L M M J V S D"), "ar": _b("ن ث ر خ ج س ح"), "ja": _b("月 火 水 木 金 土 日"),
    "zh": _b("一 二 三 四 五 六 日"), "hi": _b("सो मं बु गु शु श र"),
}


def _tablo(tablo):
    return tablo.get(DIL) or tablo["en"]


def tarih_metni(yil, ay, gun, hg):
    """Uzun tarih, dilin kendi sirasiyla. hg: 0 = Pazartesi."""
    g, a = _tablo(GUNLER_UZUN)[hg], _tablo(AYLAR)[ay - 1]
    if DIL == "de":
        return "%s, %d. %s %d" % (g, gun, a, yil)
    if DIL == "ru":
        return "%s, %d %s %d" % (g[0].upper() + g[1:], gun, AYLAR_RU_TARIH[ay - 1], yil)
    if DIL in ("es", "pt"):
        return "%s, %d de %s de %d" % (g[0].upper() + g[1:], gun, a, yil)
    if DIL == "fr":
        return "%s %s %s %d" % (g[0].upper() + g[1:], "1er" if gun == 1 else gun, a, yil)
    if DIL == "ar":
        return "%s، %d %s %d" % (g, gun, a, yil)
    if DIL in ("ja", "zh"):
        return "%d年%s%d日 %s" % (yil, a, gun, g)
    if DIL in ("tr", "hi"):
        return "%s, %d %s %d" % (g, gun, a, yil)
    return "%s, %s %d %d" % (g, a, gun, yil)


def ay_basligi(yil, ay):
    a = _tablo(AYLAR)[ay - 1]
    if DIL in ("ja", "zh"):
        return "%d年%s" % (yil, a)
    return "%s %d" % (a[0].upper() + a[1:], yil)


def _orta_mesaj(cr, w, h, ust, metin, renk=SOLUK):
    yaz(cr, metin, w / 2.0, ust + max(6, (h - ust) / 2.0 - 26), 11, renk, hiza="orta", genislik=w - 32)


def _sinyal_cubuklari(cr, x, y, oran, renk):
    """4 cubuklu sinyal simgesi; (x, y) sol alt kose."""
    dolu = 0 if oran <= 0 else min(4, int(math.ceil(oran * 4)))
    for i in range(4):
        bh = 4 + i * 3
        cr.rectangle(x + i * 4, y - bh, 3, bh)
        if i < dolu:
            cr.set_source_rgb(*renk)
        else:
            cr.set_source_rgba(1, 1, 1, 0.16)
        cr.fill()


def ciz_wifi(cr, w, h, t, ayar):
    d = t.son.get("wifi") or {}
    liste = d.get("aglar") or []
    vrg = vurgu(ayar)
    ust = kart(cr, w, h, ayar, T({"tr": "Yakındaki Wi-Fi", "en": "Nearby Wi-Fi"}),
               ("%d " % len(liste) + T({"tr": "ağ", "en": "networks"})) if liste else None)
    sol, gw = 16, w - 32
    if d.get("hata"):
        _orta_mesaj(cr, w, h, ust, {
            "nmcli": T({"tr": "NetworkManager (nmcli) bulunamadı.", "en": "NetworkManager (nmcli) not found."}),
            "aygit": T({"tr": "Wi-Fi aygıtı yok ya da kapalı.", "en": "No Wi-Fi device, or it is off."}),
            "zaman": T({"tr": "Tarama zaman aşımına uğradı.", "en": "Scan timed out."}),
        }.get(d["hata"], d["hata"]))
        return
    if not liste:
        _orta_mesaj(cr, w, h, ust, T({"tr": "Taranıyor…", "en": "Scanning…"}) if d.get("bekle") else
                    T({"tr": "Ağ bulunamadı.", "en": "No networks found."}))
        return
    satir_h = 25
    acik_ag = 0
    for i, a in enumerate(liste):
        yy = ust + i * satir_h
        if yy + 18 > h - 8:
            yaz(cr, "+%d" % (len(liste) - i), sol + gw, h - 20, 9.5, SILIK, hiza="sag")
            break
        renk = vrg if a["bagli"] else SOLUK
        _sinyal_cubuklari(cr, sol, yy + 15, a["sinyal"] / 100.0, SARI if a["sinyal"] < 35 else renk)
        yaz(cr, a["ssid"], sol + 24, yy, 11, YAZI if a["bagli"] else SOLUK, genislik=gw * 0.55 - 24,
            kalin=Pango.Weight.SEMIBOLD if a["bagli"] else None)
        g = a["guvenlik"]
        if not g:
            acik_ag += 1
            et, er = T({"tr": "AÇIK", "en": "OPEN"}), KIRMIZI
        elif "WEP" in g:
            et, er = "WEP", KIRMIZI
        elif "WPA3" in g:
            et, er = "WPA3", YESIL
        elif "WPA2" in g:
            et, er = "WPA2", SOLUK
        else:
            et, er = g.split()[0], SARI
        yaz(cr, et, sol + gw * 0.80, yy + 1, 9.5, er, hiza="sag", kalin=True)
        yaz(cr, "%d%%" % a["sinyal"], sol + gw, yy, 10.5, YAZI if a["bagli"] else SILIK, hiza="sag", mono=True)


def ciz_ping(cr, w, h, t, ayar):
    ayar = ayar or {}
    p = t.son.get("ping") or {}
    hedef = ayar.get("hedef", "1.1.1.1")
    vrg = vurgu(ayar)
    tur = (p.get(hedef) or p.get("gecit") or {}).get("yontem")
    ust = kart(cr, w, h, ayar, T({"tr": "Gecikme", "en": "Latency"}),
               ("ICMP" if tur == "icmp" else ("TCP" if tur == "tcp" else None)))
    sol, gw = 16, w - 32
    yari = gw / 2.0
    turuncu = (1.0, 0.549, 0.169)

    def deger(k):
        v = (p.get(k) or {}).get("ms")
        return ("%s ms" % sayi(v, 1 if v < 10 else 0)) if v is not None else "—"

    def renk(k, normal):
        v = (p.get(k) or {}).get("ms")
        if not p.get(k):
            return SILIK
        return KIRMIZI if v is None else (normal if v < 80 else (SARI if v < 200 else KIRMIZI))
    yaz(cr, T({"tr": "Ağ geçidi", "en": "Gateway"}), sol, ust, 10.5, SOLUK)
    yaz(cr, deger("gecit"), sol, ust + 16, 17, renk("gecit", YAZI), kalin=True)
    yaz(cr, hedef, sol + yari, ust, 10.5, SOLUK, genislik=yari)
    yaz(cr, deger(hedef), sol + yari, ust + 16, 17, renk(hedef, turuncu), kalin=True)
    gy = ust + 48
    gh = h - gy - 28
    g1 = [max(0, v) for v in t.gecmis["ping:gecit"]]
    g2 = [max(0, v) for v in t.gecmis["ping:" + hedef]]
    if gh > 16:
        m = max(max(g1, default=0), max(g2, default=0), 20.0)
        cizgi_grafik(cr, sol, gy, gw, gh, g1, vrg, maks=m)
        cizgi_grafik(cr, sol, gy, gw, gh, g2, turuncu, maks=m, dolgu=False, kalinlik=1.3)
        yaz(cr, "%d ms" % m, sol + gw, gy - 2, 9, SILIK, hiza="sag")
    olc = list(t.gecmis["ping:" + hedef])
    kayip = (100.0 * sum(1 for v in olc if v < 0) / len(olc)) if olc else 0
    adres = (p.get("gecit") or {}).get("adres") or T({"tr": "ağ geçidi yok", "en": "no gateway"})
    yuzde = ("%" + sayi(kayip, 0)) if DIL == "tr" else (sayi(kayip, 0) + "%")
    yaz(cr, "%s   ·   %s %s" % (adres, T({"tr": "kayıp", "en": "loss"}), yuzde), sol, h - 22, 10,
        KIRMIZI if kayip >= 20 else SILIK, genislik=gw)


USB_SINIF_ADLARI = {"01": {"tr": "Ses", "en": "Audio"}, "02": {"tr": "Modem", "en": "Comms"},
                    "03": {"tr": "Klavye/Fare", "en": "HID"}, "06": {"tr": "Görüntü", "en": "Imaging"},
                    "07": {"tr": "Yazıcı", "en": "Printer"}, "08": {"tr": "Depolama", "en": "Storage"},
                    "09": {"tr": "Hub", "en": "Hub"}, "0a": {"tr": "Veri", "en": "Data"},
                    "0e": {"tr": "Kamera", "en": "Video"}, "e0": {"tr": "Kablosuz", "en": "Wireless"},
                    "ef": {"tr": "Çok işlevli", "en": "Misc"}, "ff": {"tr": "Üreticiye özel", "en": "Vendor"}}


def ciz_usb(cr, w, h, t, ayar):
    ayar = ayar or {}
    liste = t.son.get("usb")
    vrg = vurgu(ayar)
    if liste is not None and not ayar.get("hub", False):
        liste = [u for u in liste if not u["hub"]]
    ust = kart(cr, w, h, ayar, T({"tr": "USB aygıtları", "en": "USB devices"}),
               ("%d " % len(liste) + T({"tr": "aygıt", "en": "devices"})) if liste else None)
    sol, gw = 16, w - 32
    if liste is None:
        _orta_mesaj(cr, w, h, ust, T({"tr": "USB bilgisi okunamadı (/sys/bus/usb).",
                                     "en": "Cannot read USB info (/sys/bus/usb)."}))
        return
    if not liste:
        _orta_mesaj(cr, w, h, ust, T({"tr": "Takılı USB aygıtı yok.", "en": "No USB devices attached."}))
        return
    satir_h = 34
    for i, u in enumerate(liste):
        yy = ust + i * satir_h
        if yy + 28 > h - 6:
            yaz(cr, "+%d" % (len(liste) - i), sol + gw, h - 20, 9.5, SILIK, hiza="sag")
            break
        cr.arc(sol + 4, yy + 9, 3.5, 0, 2 * math.pi)
        cr.set_source_rgb(*(SARI if u["yeni"] else vrg))
        cr.fill()
        ad = u["urun"] or ("%s:%s" % (u["vid"], u["pid"]))
        yaz(cr, ad, sol + 14, yy, 11, YAZI, genislik=gw * 0.68 - 14, kalin=Pango.Weight.MEDIUM)
        hiz = u["hiz"]
        surum = "USB 3" if hiz >= 5000 else ("USB 2" if hiz >= 480 else ("USB 1.1" if hiz > 0 else ""))
        if u["yeni"]:
            surum = T({"tr": "YENİ", "en": "NEW"})
        yaz(cr, surum, sol + gw, yy + 1, 9.5, SARI if u["yeni"] else (vrg if hiz >= 5000 else SOLUK), hiza="sag",
            kalin=True)
        alt = "%s:%s" % (u["vid"], u["pid"])
        sinif = USB_SINIF_ADLARI.get(u["sinif"])
        alt += "  ·  " + (u["uretici"] or "") + (("  ·  " + T(sinif)) if sinif else "")
        yaz(cr, alt.replace("  ·    ·  ", "  ·  "), sol + 14, yy + 16, 9.5, SILIK, genislik=gw - 14, mono=False)


def ciz_guvenlik(cr, w, h, t, ayar):
    s = t.son.get("guvenlik") or {"bekle": True}
    vrg = vurgu(ayar)
    sv = s.get("servis") or {}
    satirlar = []
    sorun = 0
    if not s.get("bekle"):
        if s.get("ufw_kurulu"):
            ok = s.get("ufw_acik")
            satirlar.append((T({"tr": "Güvenlik duvarı (ufw)", "en": "Firewall (ufw)"}),
                             T({"tr": "Açık", "en": "On"}) if ok else T({"tr": "Kapalı", "en": "Off"}),
                             YESIL if ok else KIRMIZI))
            sorun += 0 if ok else 2
        else:
            satirlar.append((T({"tr": "Güvenlik duvarı", "en": "Firewall"}), T({"tr": "kurulu değil", "en": "missing"}),
                             SARI))
            sorun += 1
        ssh = sv.get("ssh")
        if ssh:
            satirlar.append((T({"tr": "SSH sunucusu", "en": "SSH server"}),
                             T({"tr": "çalışıyor", "en": "running"}) if ssh == "active" else
                             T({"tr": "kapalı", "en": "stopped"}), SARI if ssh == "active" else YESIL))
        f2b = sv.get("fail2ban")
        if f2b:
            satirlar.append(("Fail2ban", T({"tr": "çalışıyor", "en": "running"}) if f2b == "active" else
                             T({"tr": "kapalı", "en": "stopped"}), YESIL if f2b == "active" else SILIK))
        cp = sv.get("carotpot")
        if cp:
            satirlar.append((T({"tr": "CarotPot (tuzak)", "en": "CarotPot (honeypot)"}),
                             T({"tr": "dinliyor", "en": "listening"}) if cp == "active" else
                             T({"tr": "kapalı", "en": "stopped"}), SARI if cp == "active" else SILIK))
    ap = s.get("acik_port", 0)
    satirlar.append((T({"tr": "Ağa açık port", "en": "Ports open to network"}), str(ap),
                     YESIL if ap == 0 else (SARI if ap <= 2 else KIRMIZI)))
    sorun += 0 if ap == 0 else (1 if ap <= 2 else 2)
    if not s.get("bekle"):
        b = s.get("basarisiz")
        if b is None:
            satirlar.append((T({"tr": "Başarısız giriş (24 sa)", "en": "Failed logins (24 h)"}),
                             T({"tr": "erişim yok", "en": "no access"}), SILIK))
        else:
            satirlar.append((T({"tr": "Başarısız giriş (24 sa)", "en": "Failed logins (24 h)"}), str(b),
                             YESIL if b == 0 else (SARI if b < 20 else KIRMIZI)))
            sorun += 0 if b == 0 else (1 if b < 20 else 2)
    if s.get("bekle"):
        ozet, oz_renk = T({"tr": "denetleniyor…", "en": "checking…"}), SILIK
    else:
        ozet, oz_renk = ((T({"tr": "iyi", "en": "good"}), YESIL) if sorun == 0 else
                         ((T({"tr": "dikkat", "en": "attention"}), SARI) if sorun < 3 else
                          (T({"tr": "risk", "en": "risk"}), KIRMIZI)))
    ust = kart(cr, w, h, ayar, T({"tr": "Güvenlik durumu", "en": "Security status"}))
    sol, gw = 16, w - 32
    yaz(cr, buyuk(ozet), w - 42, 12, 10, oz_renk, hiza="sag", kalin=True)
    satir_h = min(24, max(18, (h - ust - 8) / float(max(1, len(satirlar)))))
    for i, (ad, deger, renk) in enumerate(satirlar):
        yy = ust + i * satir_h
        if yy + 14 > h - 4:
            break
        cr.arc(sol + 4, yy + 8, 3.5, 0, 2 * math.pi)
        cr.set_source_rgb(*renk)
        cr.fill()
        yaz(cr, ad, sol + 14, yy, 11, SOLUK, genislik=gw * 0.64)
        yaz(cr, deger, sol + gw, yy, 11, renk if renk != SILIK else SILIK, hiza="sag", kalin=Pango.Weight.SEMIBOLD)
    _ = vrg


DEVFREQ_ADLARI = {"gpu": "GPU", "npu": "NPU", "dmc": {"tr": "Bellek denetleyici", "en": "Memory ctrl."}}


def ciz_gpu(cr, w, h, t, ayar):
    g = t.son.get("gpu") or {"aygitlar": [], "isi": {}}
    vrg = vurgu(ayar)
    isi = g.get("isi") or {}
    ust = kart(cr, w, h, ayar, T({"tr": "GPU / NPU", "en": "GPU / NPU"}),
               ("%d°C" % round(isi["gpu"])) if "gpu" in isi else None)
    sol, gw = 16, w - 32
    ayg = g.get("aygitlar") or []
    if not ayg:
        _orta_mesaj(cr, w, h, ust, T({"tr": "Bu sistemde GPU/NPU frekans bilgisi yok (devfreq).",
                                     "en": "No GPU/NPU frequency info on this system (devfreq)."}))
        return
    ana = ayg[0]
    gh = 0
    if h - ust - len(ayg) * 30 > 60:
        gh = min(56, h - ust - len(ayg) * 30 - 14)
        cizgi_grafik(cr, sol, ust, gw, gh, t.gecmis["gpu:" + ana["ad"]], vrg, maks=1.0)
        ust += gh + 10
    for i, a in enumerate(ayg):
        yy = ust + i * 30
        if yy + 22 > h - 4:
            break
        ad = T(DEVFREQ_ADLARI.get(a["tur"], a["ad"]))
        if a["tur"] in isi:
            ad += "  %d°C" % round(isi[a["tur"]])
        yaz(cr, ad, sol, yy, 11, SOLUK, genislik=gw * 0.55)
        deger = "%d MHz" % (a["cur"] // 1000000)
        if a["yuk"] is not None:
            deger = "%d%%  ·  " % round(a["yuk"] * 100) + deger
        yaz(cr, deger, sol + gw, yy, 11, YAZI, hiza="sag", kalin=Pango.Weight.SEMIBOLD)
        cubuk(cr, sol, yy + 18, gw, 4, a["oran"], oran_rengi(a["oran"], vrg))
    if ana["yuk"] is None and h - 18 > ust + len(ayg) * 30:
        yaz(cr, T({"tr": "Çubuk: anlık frekans / en yüksek frekans", "en": "Bar: current / max frequency"}),
            sol, h - 20, 9, SILIK, genislik=gw)


def ciz_bluetooth(cr, w, h, t, ayar):
    b = t.son.get("bluetooth") or {"durum": "bekle"}
    vrg = vurgu(ayar)
    d = b.get("durum")
    alt = None
    if d == "tamam":
        alt = (T({"tr": "engelli", "en": "blocked"}) if b.get("engelli") else
               (T({"tr": "açık", "en": "on"}) if b.get("acik") else T({"tr": "kapalı", "en": "off"})))
    ust = kart(cr, w, h, ayar, "Bluetooth", alt)
    sol, gw = 16, w - 32
    if d == "bekle":
        _orta_mesaj(cr, w, h, ust, T({"tr": "Okunuyor…", "en": "Reading…"}))
        return
    if d == "yok":
        _orta_mesaj(cr, w, h, ust, T({"tr": "Bluetooth bağdaştırıcısı bulunamadı.",
                                     "en": "No Bluetooth adapter found."}))
        return
    if d == "arac_yok":
        _orta_mesaj(cr, w, h, ust, T({"tr": "Bağdaştırıcı var (%s) ama bluetoothctl kurulu değil.",
                                     "en": "Adapter found (%s) but bluetoothctl is not installed."}) % b.get("adaptor"))
        return
    if not b.get("servis"):
        _orta_mesaj(cr, w, h, ust, T({"tr": "Bluetooth hizmeti çalışmıyor.", "en": "Bluetooth service not running."}))
        return
    liste = [(x, True) for x in b.get("bagli", [])] + [(x, False) for x in b.get("eslesmis", [])]
    if not liste:
        _orta_mesaj(cr, w, h, ust, T({"tr": "Eşleşmiş aygıt yok.", "en": "No paired devices."}))
        return
    satir_h = 32
    for i, (a, bagli) in enumerate(liste):
        yy = ust + i * satir_h
        if yy + 26 > h - 6:
            yaz(cr, "+%d" % (len(liste) - i), sol + gw, h - 20, 9.5, SILIK, hiza="sag")
            break
        cr.arc(sol + 4, yy + 9, 3.5, 0, 2 * math.pi)
        cr.set_source_rgb(*(vrg if bagli else SILIK))
        cr.fill()
        yaz(cr, a["ad"], sol + 14, yy, 11, YAZI if bagli else SOLUK, genislik=gw * 0.66 - 14,
            kalin=Pango.Weight.MEDIUM if bagli else None)
        yaz(cr, T({"tr": "bağlı", "en": "connected"}) if bagli else T({"tr": "eşleşmiş", "en": "paired"}),
            sol + gw, yy + 1, 10, vrg if bagli else SILIK, hiza="sag")
        yaz(cr, a["mac"], sol + 14, yy + 16, 9.5, SILIK, mono=True)


def ciz_takvim(cr, w, h, t, ayar):
    ayar = ayar or {}
    vrg = vurgu(ayar)
    bugun = datetime.date.today()
    ilk_gun = 6 if ayar.get("hafta_basi") == "pazar" else 0
    ust = kart(cr, w, h, ayar, ay_basligi(bugun.year, bugun.month))
    hn = bool(ayar.get("hafta_no"))
    sol = 14 + (22 if hn else 0)
    gw = w - sol - 14
    hw = gw / 7.0
    gunler = _tablo(GUNLER_KISA)[ilk_gun:] + _tablo(GUNLER_KISA)[:ilk_gun]
    for i, g in enumerate(gunler):
        hafta_sonu = (i + ilk_gun) % 7 >= 5
        yaz(cr, g, sol + hw * i + hw / 2.0, ust - 4, 9.5, SARI if hafta_sonu else SILIK, hiza="orta",
            kalin=Pango.Weight.SEMIBOLD)
    bas = bugun.replace(day=1)
    kayma = (bas.weekday() - ilk_gun) % 7
    gun0 = bas - datetime.timedelta(days=kayma)
    satir = 6
    sh = (h - ust - 14 - 8) / float(satir)
    boyut = max(9, min(13, sh * 0.5, hw * 0.42))
    for r in range(satir):
        yy = ust + 14 + r * sh
        if hn:
            yaz(cr, str((gun0 + datetime.timedelta(days=r * 7 + 3)).isocalendar()[1]), 14 + 10, yy + sh / 2.0 -
                boyut * 0.62, max(8, boyut - 2), SILIK, hiza="orta")
        for c in range(7):
            gun = gun0 + datetime.timedelta(days=r * 7 + c)
            cx, cy = sol + hw * c + hw / 2.0, yy + sh / 2.0
            if gun == bugun:
                cr.arc(cx, cy, min(hw, sh) * 0.44, 0, 2 * math.pi)
                cr.set_source_rgb(*vrg)
                cr.fill()
            if gun.month != bugun.month:
                renk, alfa = SILIK, 0.55
            else:
                renk, alfa = (ZEMIN if gun == bugun else (SARI if gun.weekday() >= 5 else YAZI)), 1.0
            yaz(cr, str(gun.day), cx, cy - boyut * 0.62, boyut, renk, hiza="orta", alfa=alfa,
                kalin=True if gun == bugun else None)


def ciz_sistem_bilgi(cr, w, h, t, ayar):
    s = t.son.get("sistem_bilgi") or {}
    vrg = vurgu(ayar)
    ust = kart(cr, w, h, ayar, T({"tr": "Sistem bilgisi", "en": "System info"}), s.get("mimari"))
    sol, gw = 16, w - 32
    yaz(cr, s.get("ana", ""), sol, ust - 4, 19, YAZI, kalin=True, genislik=gw)
    satirlar = [(T({"tr": "Sistem", "en": "OS"}), s.get("os", "")),
                (T({"tr": "Çekirdek", "en": "Kernel"}), s.get("cekirdek", "")),
                (T({"tr": "Açık kalma", "en": "Uptime"}), sure(s.get("acik", 0))),
                ("IP", ("%s  (%s)" % (s["ip"], s.get("arayuz", ""))) if s.get("ip") else
                 T({"tr": "bağlı değil", "en": "offline"})),
                (T({"tr": "Donanım", "en": "Hardware"}), s.get("model", "")),
                (T({"tr": "İşlemci / RAM", "en": "CPU / RAM"}), "%d %s · %s" % (
                    s.get("cekirdek_sayisi", 1), T({"tr": "çekirdek", "en": "cores"}), bayt(s.get("ram", 0)))),
                (T({"tr": "Kullanıcı", "en": "User"}), s.get("kullanici", ""))]
    yy = ust + 28
    for ad, deger in satirlar:
        if yy + 15 > h - 6:
            break
        yaz(cr, ad, sol, yy, 10.5, SILIK)
        yaz(cr, deger, sol + gw, yy, 10.5, YAZI, hiza="sag", genislik=gw * 0.68, mono=ad == "IP")
        yy += 21
    _ = vrg


def ciz_baglanti(cr, w, h, t, ayar):
    b = t.son.get("baglanti") or {"dinleyen": [], "kurulu": 0}
    vrg = vurgu(ayar)
    acik = sum(1 for d in b["dinleyen"] if d["herkese"])
    ust = kart(cr, w, h, ayar, T({"tr": "Açık portlar", "en": "Open ports"}),
               "%d " % b["kurulu"] + T({"tr": "bağlantı", "en": "conn."}))
    sol, gw = 16, w - 32
    renk = YESIL if acik == 0 else (SARI if acik <= 2 else KIRMIZI)
    yaz(cr, str(acik), sol, ust - 4, 26, renk, kalin=True)
    yaz(cr, T({"tr": "dışarıya açık port", "en": "ports open to the network"}), sol + 40, ust + 2, 11, SOLUK)
    yaz(cr, T({"tr": "(yalnız bu cihaz: %d)", "en": "(local only: %d)"}) % (len(b["dinleyen"]) - acik),
        sol + 40, ust + 17, 9.5, SILIK)
    yy = ust + 44
    satir_h = 21
    for d in b["dinleyen"]:
        if yy + 16 > h - 8:
            break
        yuvarlak(cr, sol, yy + 1, 40, 16, 8)
        cr.set_source_rgba(1, 1, 1, 0.08)
        cr.fill()
        yaz(cr, d["proto"].upper(), sol + 20, yy + 2, 9, SOLUK, hiza="orta", kalin=True)
        yaz(cr, str(d["port"]), sol + 50, yy, 11.5, YAZI, mono=True)
        yaz(cr, PORT_ADLARI.get(d["port"], ""), sol + 110, yy + 1, 10.5, SILIK, genislik=gw - 200)
        yaz(cr, T({"tr": "ağa açık", "en": "network"}) if d["herkese"] else T({"tr": "yerel", "en": "local"}),
            sol + gw, yy + 1, 10, KIRMIZI if d["herkese"] else vrg, hiza="sag")
        yy += satir_h


PORT_ADLARI = {22: "SSH", 53: "DNS", 67: "DHCP", 68: "DHCP", 80: "HTTP", 123: "NTP", 139: "SMB",
               443: "HTTPS", 445: "SMB", 631: "CUPS", 3389: "RDP", 5353: "mDNS", 5355: "LLMNR",
               8080: "HTTP-alt", 2222: "CarotPot", 2121: "CarotPot", 323: "chrony"}


def ciz_surec(cr, w, h, t, ayar):
    liste = t.son.get("surec") or []
    vrg = vurgu(ayar)
    sirala = (ayar or {}).get("sirala", "cpu")
    ust = kart(cr, w, h, ayar, T({"tr": "İşlemler", "en": "Processes"}),
               T({"tr": "İşlemci", "en": "CPU"}) if sirala == "cpu" else T({"tr": "Bellek", "en": "Memory"}))
    sol, gw = 16, w - 32
    satir_h = 26
    for i, s in enumerate(liste):
        yy = ust + i * satir_h
        if yy + 20 > h - 4:
            break
        yaz(cr, s["ad"], sol, yy, 11, YAZI, genislik=gw * 0.46)
        yaz(cr, "%s%%" % sayi(s["cpu"] * 100, 1), sol + gw * 0.70, yy, 11, vrg if sirala == "cpu" else SOLUK,
            hiza="sag", mono=True)
        yaz(cr, bayt(s["rss"]), sol + gw, yy, 11, vrg if sirala == "bellek" else SOLUK, hiza="sag", mono=True)
        o = s["cpu"] if sirala == "cpu" else s["rss"] / float(max(1, liste[0]["rss"]))
        cubuk(cr, sol, yy + 17, gw, 3, o, vrg, zemin_alfa=0.06)


def ciz_ag_bilgi(cr, w, h, t, ayar):
    a = t.son.get("ag_bilgi") or {}
    vrg = vurgu(ayar)
    ust = kart(cr, w, h, ayar, T({"tr": "Ağ kimliği", "en": "Network identity"}), a.get("arayuz"))
    sol, gw = 16, w - 32
    yaz(cr, a.get("ip") or T({"tr": "Bağlı değil", "en": "Offline"}), sol, ust - 4, 20,
        YAZI if a.get("ip") else KIRMIZI, kalin=True, mono=True)
    if a.get("onek"):
        yaz(cr, "/%d" % a["onek"], sol + gw, ust + 2, 11, SILIK, hiza="sag", mono=True)
    satirlar = [(T({"tr": "Cihaz adı", "en": "Hostname"}), a.get("ana_bilgisayar", "")),
                (T({"tr": "Ağ geçidi", "en": "Gateway"}), a.get("gecit") or "—"),
                ("DNS", ", ".join(a.get("dns") or []) or "—"),
                ("MAC", a.get("mac") or "—")]
    if a.get("ssid"):
        satirlar.insert(0, ("Wi-Fi", "%s  (%d%%)" % (a["ssid"], a.get("sinyal") or 0)))
    yy = ust + 30
    for ad, deger in satirlar:
        if yy + 16 > h - 6:
            break
        yaz(cr, ad, sol, yy, 10.5, SILIK)
        yaz(cr, deger, sol + gw, yy, 11, YAZI, hiza="sag", genislik=gw * 0.66, mono=ad in ("MAC", "DNS"))
        yy += 22
    cr.rectangle(sol, h - 6, gw, 2)
    cr.set_source_rgba(vrg[0], vrg[1], vrg[2], 0.0)
    cr.fill()


# ---------------------------------------------------------------------------
# Tur kayitlari
# ---------------------------------------------------------------------------

ORTAK_AYARLAR = [
    ("vurgu", "secim", {"tr": "Vurgu rengi", "en": "Accent colour"},
     [(k, VURGU_ADLARI[k]) for k in VURGULAR], "mavi"),
    ("saydamlik", "kaydir", {"tr": "Kart koyuluğu", "en": "Card opacity"}, (0.45, 0.98), 0.80),
    ("baslik", "acik", {"tr": "Başlığı göster", "en": "Show title"}, None, True),
    ("aralik", "secim", {"tr": "Yenileme", "en": "Refresh"},
     [(1, {"tr": "1 saniye", "en": "1 second"}), (2, {"tr": "2 saniye", "en": "2 seconds"}),
      (5, {"tr": "5 saniye", "en": "5 seconds"}), (10, {"tr": "10 saniye", "en": "10 seconds"}),
      (30, {"tr": "30 saniye", "en": "30 seconds"})], 2),
]

def _tur(ad, aciklama, hucre, min_hucre, kaynak, ciz, ayarlar=()):
    return {"ad": ad, "aciklama": aciklama, "hucre": hucre, "min_hucre": min_hucre, "kaynak": kaynak,
            "ciz": ciz, "ayarlar": list(ayarlar),
            # piksel karsiliklari (Magaza onizlemesi ve eski kod icin; masaustu hucreyi kullanir)
            "boyut": hucre_piksel(*hucre), "min": hucre_piksel(*min_hucre)}


TURLER = collections.OrderedDict([
    ("sistem", _tur({"tr": "Sistem Monitörü", "en": "System Monitor"},
                    {"tr": "İşlemci grafiği, çekirdek başına yük, bellek ve sistem yükü.",
                     "en": "CPU graph, per-core load, memory and load average."},
                    (3, 2), (3, 2), ("cpu", "bellek", "yuk"), ciz_sistem)),
    ("bellek", _tur({"tr": "Bellek", "en": "Memory"},
                    {"tr": "RAM kullanımı halkası; uygulama, önbellek ve zram ayrımı.",
                     "en": "RAM usage ring with apps, cache and zram breakdown."},
                    (3, 2), (3, 2), ("bellek",), ciz_bellek)),
    ("sicaklik", _tur({"tr": "Sıcaklıklar", "en": "Temperatures"},
                      {"tr": "SoC, çekirdek, GPU ve NPU sıcaklıkları; en sıcak değerin grafiği.",
                       "en": "SoC, core, GPU and NPU temperatures with a graph of the hottest."},
                      (3, 3), (3, 2), ("sicaklik",), ciz_sicaklik,
                      [("birim", "secim", {"tr": "Birim", "en": "Unit"}, [("C", "°C"), ("F", "°F")], "C")])),
    ("ag_hiz", _tur({"tr": "Ağ Trafiği", "en": "Network Traffic"},
                    {"tr": "Anlık indirme/yükleme hızı ve son 60 ölçümün grafiği.",
                     "en": "Live download/upload speed with a 60-sample graph."},
                    (3, 2), (3, 2), ("ag",), ciz_ag_hiz,
                    [("arayuz", "arayuz", {"tr": "Ağ arayüzü", "en": "Interface"}, None, "otomatik")])),
    ("ag_cihaz", _tur({"tr": "Ağdaki Cihazlar", "en": "Network Devices"},
                      {"tr": "Yerel ağda görülen cihazlar: IP, MAC, ad ve üretici. Tek tıkla tarama.",
                       "en": "Devices seen on the local network: IP, MAC, name and vendor. One-click scan."},
                      (3, 3), (3, 2), ("ag", "cihaz"), ciz_ag_cihaz,
                      [("oto_tara", "secim", {"tr": "Otomatik tarama", "en": "Auto scan"},
                        [(0, {"tr": "Kapalı", "en": "Off"}), (5, {"tr": "5 dakikada bir", "en": "Every 5 min"}),
                         (15, {"tr": "15 dakikada bir", "en": "Every 15 min"})], 0)])),
    ("disk", _tur({"tr": "Disk G/Ç", "en": "Disk I/O"},
                  {"tr": "Okuma/yazma hızı ve takılı disklerin doluluğu (USB dahil).",
                   "en": "Read/write speed and usage of mounted disks (including USB)."},
                  (3, 2), (3, 2), ("disk",), ciz_disk)),
    ("baglanti", _tur({"tr": "Açık Portlar", "en": "Open Ports"},
                      {"tr": "Dinleyen TCP/UDP portları; ağa açık olanlar kırmızı işaretlenir.",
                       "en": "Listening TCP/UDP ports; ones open to the network are marked red."},
                      (3, 3), (3, 2), ("baglanti",), ciz_baglanti)),
    ("surec", _tur({"tr": "İşlemler", "en": "Processes"},
                   {"tr": "En çok işlemci ya da bellek kullanan programlar.",
                    "en": "Programs using the most CPU or memory."},
                   (3, 2), (3, 2), ("surec",), ciz_surec,
                   [("sirala", "secim", {"tr": "Sıralama", "en": "Sort by"},
                     [("cpu", {"tr": "İşlemci", "en": "CPU"}), ("bellek", {"tr": "Bellek", "en": "Memory"})], "cpu")])),
    ("ag_bilgi", _tur({"tr": "Ağ Kimliği", "en": "Network Identity"},
                      {"tr": "IP adresi, ağ geçidi, DNS, MAC ve Wi-Fi sinyali.",
                       "en": "IP address, gateway, DNS, MAC and Wi-Fi signal."},
                      (3, 2), (3, 2), ("ag_bilgi",), ciz_ag_bilgi)),
    ("saat", _tur({"tr": "Saat", "en": "Clock"},
                  {"tr": "Büyük, okunaklı saat ve tarih.", "en": "Large, readable time and date."},
                  (3, 1), (2, 1), (), ciz_saat,
                  [("saniye", "acik", {"tr": "Saniyeyi göster", "en": "Show seconds"}, None, False),
                   ("tarih", "acik", {"tr": "Tarihi göster", "en": "Show date"}, None, True)])),
    ("wifi", _tur({"tr": "Yakındaki Wi-Fi Ağları", "en": "Nearby Wi-Fi"},
                  {"tr": "Çevredeki kablosuz ağlar: sinyal gücü ve şifreleme. Açık ve WEP ağlar kırmızı.",
                   "en": "Wireless networks around you: signal and encryption. Open and WEP networks in red."},
                  (3, 3), (3, 2), ("wifi",), ciz_wifi)),
    ("ping", _tur({"tr": "Gecikme (Ping)", "en": "Latency (Ping)"},
                  {"tr": "Ağ geçidine ve seçtiğin hedefe gecikme grafiği, paket kaybı.",
                   "en": "Latency graph to the gateway and a chosen target, with packet loss."},
                  (3, 2), (3, 2), ("ping",), ciz_ping,
                  [("hedef", "secim", {"tr": "Hedef", "en": "Target"},
                    [("1.1.1.1", "1.1.1.1 (Cloudflare)"), ("8.8.8.8", "8.8.8.8 (Google)"),
                     ("9.9.9.9", "9.9.9.9 (Quad9)"), ("208.67.222.222", "208.67.222.222 (OpenDNS)")], "1.1.1.1")])),
    ("usb", _tur({"tr": "USB Aygıtları", "en": "USB Devices"},
                 {"tr": "Takılı USB aygıtları: ad, üretici, kimlik ve hız. Yeni takılanlar sarı işaretlenir.",
                  "en": "Attached USB devices: name, vendor, ID and speed. New ones are marked yellow."},
                 (3, 3), (3, 2), ("usb",), ciz_usb,
                 [("hub", "acik", {"tr": "Hub'ları göster", "en": "Show hubs"}, None, False)])),
    ("guvenlik", _tur({"tr": "Güvenlik Durumu", "en": "Security Status"},
                      {"tr": "Güvenlik duvarı, SSH, Fail2ban, CarotPot, açık portlar ve başarısız girişler.",
                       "en": "Firewall, SSH, Fail2ban, CarotPot, open ports and failed logins."},
                      (3, 2), (3, 2), ("guvenlik", "baglanti"), ciz_guvenlik)),
    ("gpu", _tur({"tr": "GPU / NPU", "en": "GPU / NPU"},
                 {"tr": "Grafik ve yapay zekâ işlemcisinin frekansı, yükü ve sıcaklığı (devfreq).",
                  "en": "Graphics and AI processor frequency, load and temperature (devfreq)."},
                 (3, 2), (3, 2), ("gpu", "sicaklik"), ciz_gpu)),
    ("bluetooth", _tur({"tr": "Bluetooth", "en": "Bluetooth"},
                       {"tr": "Bağdaştırıcı durumu, bağlı ve eşleşmiş aygıtlar.",
                        "en": "Adapter state, connected and paired devices."},
                       (3, 2), (3, 2), ("bluetooth",), ciz_bluetooth)),
    ("takvim", _tur({"tr": "Takvim", "en": "Calendar"},
                    {"tr": "Ay görünümü; bugün vurgulu, hafta sonları ayrı renkte.",
                     "en": "Month view with today highlighted and weekends coloured."},
                    (3, 3), (2, 2), (), ciz_takvim,
                    [("hafta_basi", "secim", {"tr": "Hafta başlangıcı", "en": "Week starts on"},
                      [("pazartesi", {"tr": "Pazartesi", "en": "Monday"}), ("pazar", {"tr": "Pazar", "en": "Sunday"})],
                      "pazartesi"),
                     ("hafta_no", "acik", {"tr": "Hafta numaraları", "en": "Week numbers"}, None, False)])),
    ("sistem_bilgi", _tur({"tr": "Sistem Bilgisi", "en": "System Info"},
                          {"tr": "Cihaz adı, işletim sistemi, çekirdek, açık kalma süresi, IP ve donanım.",
                           "en": "Hostname, OS, kernel, uptime, IP and hardware."},
                          (3, 2), (3, 2), ("sistem_bilgi",), ciz_sistem_bilgi)),
])

# Turlerin varsayilan yenileme araligi (ORTAK "aralik" ayarinin varsayilani)
VARSAYILAN_ARALIK = {"saat": 1, "takvim": 30, "wifi": 10, "usb": 2, "guvenlik": 10, "bluetooth": 5,
                     "sistem_bilgi": 5}

# Boyut on ayarlari (hucre): kucuk = turun en kucugu, orta = varsayilan, buyuk = varsayilan + 1 sutun/satir
BOYUT_ONAYARLARI = [("kucuk", {"tr": "Küçük", "en": "Small"}, "min"),
                    ("orta", {"tr": "Orta", "en": "Medium"}, "varsayilan"),
                    ("buyuk", {"tr": "Büyük", "en": "Large"}, "buyuk")]


def onayar_hucre(tur, onayar):
    b = TURLER[tur]
    if onayar == "min":
        return b["min_hucre"]
    if onayar == "buyuk":
        return (b["hucre"][0] + 1, b["hucre"][1] + 1)
    return b["hucre"]


def varsayilan_ayar(tur):
    a = {k: v for k, _t, _e, _s, v in ORTAK_AYARLAR}
    for k, _t, _e, _s, v in TURLER[tur]["ayarlar"]:
        a[k] = v
    if tur in VARSAYILAN_ARALIK:
        a["aralik"] = VARSAYILAN_ARALIK[tur]
    return a


def guncelle(t, kaynaklar, ayarlar_listesi=()):
    """Istenen kaynaklari bir kez okur. ayarlar_listesi: kaynaga ozel ayar icin (arayuz, sirala)."""
    ayar_ = {}
    hedefler = []
    for a in ayarlar_listesi:
        ayar_.update({k: v for k, v in a.items() if k in ("arayuz", "sirala")})
        if a.get("hedef") and a["hedef"] not in hedefler:
            hedefler.append(a["hedef"])
    if "cpu" in kaynaklar:
        t.cpu()
    if "bellek" in kaynaklar:
        t.bellek()
    if "yuk" in kaynaklar:
        t.yuk()
    if "sicaklik" in kaynaklar:
        t.sicaklik()
    if "ag" in kaynaklar:
        t.ag(ayar_.get("arayuz"))
    if "disk" in kaynaklar:
        t.disk()
    if "surec" in kaynaklar:
        t.surecler(ayar_.get("sirala", "cpu"))
    if "baglanti" in kaynaklar:
        t.baglantilar()
    if "cihaz" in kaynaklar:
        t.cihazlar()
    if "ag_bilgi" in kaynaklar:
        t.ag_bilgi()
    if "wifi" in kaynaklar:
        t.wifi()
    if "ping" in kaynaklar:
        t.ping(hedefler or ["1.1.1.1"])
    if "usb" in kaynaklar:
        t.usb()
    if "guvenlik" in kaynaklar:
        t.guvenlik()
    if "gpu" in kaynaklar:
        t.gpu()
    if "bluetooth" in kaynaklar:
        t.bluetooth()
    if "sistem_bilgi" in kaynaklar:
        t.sistem_bilgi()


# ---------------------------------------------------------------------------
# Ayar dosyasi (masaustu sureci ve Magaza ortak)
# ---------------------------------------------------------------------------

def ayar_yolu():
    kok = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(kok, "carotos", "widgetlar.json")


def ayar_oku():
    try:
        with open(ayar_yolu(), encoding="utf-8") as f:
            v = json.load(f)
        liste = [w for w in v.get("widgetlar", []) if isinstance(w, dict) and w.get("tur") in TURLER]
        return liste
    except (OSError, ValueError, AttributeError):
        return []


def ayar_yaz(liste):
    yol = ayar_yolu()
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    gecici = yol + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump({"surum": SURUM, "widgetlar": liste}, f, ensure_ascii=False, indent=1)
    os.replace(gecici, yol)


def tur_sayilari():
    s = collections.Counter(w["tur"] for w in ayar_oku())
    return dict(s)


# ---------------------------------------------------------------------------
# Onizleme verisi (Magaza): gercek olcum + birkac saniyelik gecmis yoksa ornek
# ---------------------------------------------------------------------------

def ornek_toplayici():
    """Magaza onizlemesi icin: gercek verilerle doldurulmus, grafikleri ornek egriyle on yuklu."""
    t = Toplayici()
    guncelle(t, ("cpu", "bellek", "yuk", "sicaklik", "ag", "disk", "baglanti", "surec"))
    for i in range(GECMIS):
        f = i / float(GECMIS)
        t.gecmis["cpu"].append(0.18 + 0.12 * math.sin(f * 9) + 0.08 * math.sin(f * 23))
        t.gecmis["bellek"].append(0.30 + 0.02 * math.sin(f * 4))
        ad = t.son["ag"]["arayuz"]
        t.gecmis["rx:" + ad].append(max(0, 380e3 * (0.5 + 0.5 * math.sin(f * 7)) * (1 + math.sin(f * 31) * 0.3)))
        t.gecmis["tx:" + ad].append(max(0, 60e3 * (0.5 + 0.5 * math.sin(f * 5 + 1))))
        t.gecmis["d_oku"].append(max(0, 2e6 * (0.5 + 0.5 * math.sin(f * 6))))
        t.gecmis["d_yaz"].append(max(0, 0.8e6 * (0.5 + 0.5 * math.sin(f * 4 + 2))))
        t.gecmis["isi_maks"].append(46 + 6 * math.sin(f * 5))
    t.cpu()
    if not t.son.get("sicaklik"):
        t.son["sicaklik"] = [{"ad": T(SICAKLIK_ADLARI[k]), "c": c, "anahtar": k} for k, c in
                             (("soc", 47.2), ("bigcore0", 48.1), ("bigcore1", 47.7), ("littlecore", 46.0),
                              ("center", 45.4), ("gpu", 44.8), ("npu", 44.6))]
    t.son["cihaz"] = [
        {"ip": "192.168.1.1", "mac": "a4:2b:b0:11:22:33", "ad": "", "uretici": "TP-Link", "gecit": True,
         "durum": "REACHABLE"},
        {"ip": "192.168.1.24", "mac": "3c:22:fb:aa:bb:cc", "ad": "ogretmen-pc", "uretici": "Apple",
         "durum": "REACHABLE"},
        {"ip": "192.168.1.37", "mac": "dc:a6:32:12:34:56", "ad": "raspberrypi", "uretici": "Raspberry Pi",
         "durum": "STALE"},
        {"ip": "192.168.1.52", "mac": "8e:1f:64:9a:bc:de", "ad": "", "uretici": T({"tr": "Rastgele MAC", "en": "Random MAC"}),
         "durum": "STALE"},
    ]
    t.son["ag_bilgi"] = dict(t.son["ag"], ana_bilgisayar=socket.gethostname(), gecit="192.168.1.1",
                             dns=["192.168.1.1"], mac="c0:74:2b:00:00:01", ssid="", sinyal=None)
    if not t.son["ag_bilgi"].get("ip"):
        t.son["ag_bilgi"].update(ip="192.168.1.112", onek=24)
    # yeni turler: alt surec calistirmadan ornek veri
    t.son["wifi"] = {"aglar": [
        {"bagli": True, "ssid": "Okul-Lab", "sinyal": 82, "guvenlik": "WPA2", "kanal": "6", "bssid": ""},
        {"bagli": False, "ssid": "Kutuphane", "sinyal": 64, "guvenlik": "WPA2 WPA3", "kanal": "11", "bssid": ""},
        {"bagli": False, "ssid": "Misafir", "sinyal": 51, "guvenlik": "", "kanal": "1", "bssid": ""},
        {"bagli": False, "ssid": "EskiModem", "sinyal": 30, "guvenlik": "WEP", "kanal": "3", "bssid": ""},
        {"bagli": False, "ssid": "TP-Link_4F2A", "sinyal": 22, "guvenlik": "WPA1 WPA2", "kanal": "9", "bssid": ""}]}
    t.son["ping"] = {"gecit": {"ms": 2.4, "yontem": "icmp", "adres": "192.168.1.1"},
                     "1.1.1.1": {"ms": 18.0, "yontem": "icmp", "adres": "1.1.1.1"}}
    for i in range(GECMIS):
        f = i / float(GECMIS)
        t.gecmis["ping:gecit"].append(2 + 1.2 * abs(math.sin(f * 13)))
        t.gecmis["ping:1.1.1.1"].append(-1.0 if i in (21, 44) else 16 + 6 * abs(math.sin(f * 7)) + 9 * (i % 17 == 0))
        t.gecmis["gpu:fb000000.gpu"].append(0.25 + 0.2 * math.sin(f * 6))
    t.son["usb"] = [
        {"yol": "1-1", "vid": "0bda", "pid": "8179", "urun": "802.11n WLAN Adapter", "uretici": "Realtek",
         "sinif": "ff", "hiz": 480, "hub": False, "yeni": False},
        {"yol": "3-1", "vid": "30de", "pid": "6545", "urun": "TransMemory", "uretici": "KIOXIA", "sinif": "08",
         "hiz": 5000, "hub": False, "yeni": False},
        {"yol": "2-1", "vid": "046d", "pid": "c534", "urun": "USB Receiver", "uretici": "Logitech", "sinif": "03",
         "hiz": 12, "hub": False, "yeni": True}]
    t.son["guvenlik"] = {"ufw_kurulu": True, "ufw_acik": True, "acik_port": 1, "basarisiz": 3,
                         "servis": {"ufw": "active", "ssh": "inactive", "fail2ban": "active", "carotpot": "inactive"}}
    t.son["gpu"] = {"aygitlar": [
        {"ad": "fb000000.gpu", "tur": "gpu", "cur": 600000000, "max": 1000000000, "yuk": 0.31, "oran": 0.31,
         "vali": "simple_ondemand"},
        {"ad": "fdab0000.npu", "tur": "npu", "cur": 300000000, "max": 1000000000, "yuk": None, "oran": 0.3,
         "vali": "userspace"},
        {"ad": "dmc", "tur": "dmc", "cur": 528000000, "max": 2112000000, "yuk": None, "oran": 0.25,
         "vali": "dmc_ondemand"}], "isi": {"gpu": 44.8, "npu": 44.6}}
    t.son["bluetooth"] = {"durum": "tamam", "adaptor": "hci0", "engelli": False, "acik": True, "servis": True,
                          "bagli": [{"mac": "AC:12:2F:4B:9E:01", "ad": "Kulaklik"}],
                          "eslesmis": [{"mac": "F4:7B:09:22:10:3C", "ad": "Klavye K380"}]}
    t.sistem_bilgi()
    return t
