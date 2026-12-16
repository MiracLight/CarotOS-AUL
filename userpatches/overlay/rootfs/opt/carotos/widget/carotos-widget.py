#!/usr/bin/python3 -I
# -*- coding: utf-8 -*-
"""CarotOS AUL masaustu widget'lari (tek surec, tek ornek).

Kullanim:
  carotos-widget.py                 kayitli widget'lari masaustune koyar (yoksa hemen cikar)
  carotos-widget.py --ekle <tur>    yeni widget: yari saydam taslak cikar, yeri secilip onaylanir
  carotos-widget.py --kaldir-tur <tur>   o turdeki tum widget'lari kaldirir
  carotos-widget.py --kaldir <kimlik>

Tasarim:
  - Tum widget'lar tek Python surecindedir; hic widget yoksa surec calismaz (0 MB).
  - Bilesik yonetici (compositor) yok: saydamlik, duvar kagidinin widget'in altina dusen parcasi
    cizilerek saglanir (sahte saydamlik). Duvar kagidi degisince parcalar yenilenir.
  - Yerlesim izgarasi: calisma alani sabit hucrelere bolunur (wt.Izgara). Boyut ve konum hucre
    cinsindendir; tasima/boyutlandirma hucrelere oturur. Cakisma hucre dolulugu uzerinden denetlenir:
    taslak modunda cakisan konumda cerceve kirmizi olur ve onay dugmesi kapanir.
  - Cizim onbellegi: her widget'in son cizimi bir cairo yuzeyinde tutulur. Expose (ustunden pencere
    gecmesi, donma sonrasi) yalnizca bu yuzeyden kopyalanir; Python/Pango cizimi yalnizca veri, boyut
    ya da ayar degisince yapilir. Alt surecler ana dongude calismaz (wt.ArkaIs).
  - Pencereler IceWM'de "Below" katmanindadir; gorev cubugunda gorunmez. IceWM winoptions kurallari
    pencere rolu ROL ile eslesir (/etc/X11/icewm/winoptions: carotos-widget-kart.*).
Ayar: ~/.config/carotos/widgetlar.json  (kayit: {"id","tur","hucre":[sutun,satir,gen,yuk],"ayar",...})
"""
import os
import sys
import time

sys.dont_write_bytecode = True
os.environ.setdefault("NO_AT_BRIDGE", "1")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gi  # noqa: E402
from gi.repository import GLib  # noqa: E402
# WM_CLASS GTK baslamadan belirlenmeli
GLib.set_prgname("carotos-widget")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402
import cairo  # noqa: E402
Gdk.set_program_class("Carotos-widget")

import widget_turleri as wt  # noqa: E402
from widget_turleri import T  # noqa: E402

UYGULAMA_KIMLIGI = "org.carotos.Widget"
# IceWM winoptions bu role gore eslesir (rol tek basina sinif yerine yazilir: "carotos-widget-kart.layer").
# Ozellestir penceresi ve sorular rol tasimaz, normal pencere gibi davranir.
ROL = "carotos-widget-kart"
TUTAMAK = 18         # sag alt boyutlandirma tutamagi
DUGME = 24           # sag ust yuvarlak dugmeler (cap)
DUGME_KENAR = 8      # dugmenin widget kenarina uzakligi
MAGAZA = "/opt/carotos/magaza/carotos-magaza.py"
ARKA_KAYNAKLAR = {"cihaz", "ag_bilgi", "wifi", "ping", "bluetooth", "guvenlik"}

METIN = {
    "tasi": {"tr": "Taşı ve boyutlandır…", "en": "Move and resize…"},
    "boyut": {"tr": "Boyut", "en": "Size"},
    "serbest": {"tr": "Izgarada boyutlandır…", "en": "Resize on grid…"},
    "sabitle": {"tr": "Sabitle", "en": "Lock in place"},
    "ozellestir": {"tr": "Özelleştir…", "en": "Customize…"},
    "yenile": {"tr": "Şimdi yenile", "en": "Refresh now"},
    "tara": {"tr": "Ağı şimdi tara", "en": "Scan network now"},
    "wifi_tara": {"tr": "Wi-Fi ağlarını şimdi tara", "en": "Scan Wi-Fi now"},
    "yeni": {"tr": "Yeni widget ekle…", "en": "Add a widget…"},
    "kaldir": {"tr": "Widget'ı kaldır", "en": "Remove widget"},
    "kaldir_soru": {"tr": "Bu widget masaüstünden kaldırılsın mı?", "en": "Remove this widget from the desktop?"},
    "kaldir_alt": {"tr": "Mağaza › Widget'lar bölümünden istediğin zaman yeniden ekleyebilirsin.",
                   "en": "You can add it again any time from Store › Widgets."},
    "vazgec": {"tr": "Vazgeç", "en": "Cancel"},
    "kapat": {"tr": "Kapat", "en": "Close"},
    "varsayilan": {"tr": "Varsayılana dön", "en": "Reset"},
    "ipucu_yeni": {"tr": "Sürükle: hücrelere oturur  ·  köşeden boyutlandır  ·  ✓ onayla",
                   "en": "Drag: snaps to the grid  ·  resize from the corner  ·  ✓ to confirm"},
    "ipucu_cakisma": {"tr": "Başka bir widget ile çakışıyor", "en": "Overlaps another widget"},
    "otomatik": {"tr": "Otomatik", "en": "Automatic"},
    "hucre": {"tr": "hücre", "en": "cells"},
}


def M(k):
    return T(METIN[k])


# ---------------------------------------------------------------------------
# Duvar kagidi (sahte saydamlik)
# ---------------------------------------------------------------------------

class Arkaplan:
    def __init__(self, ew, eh):
        self.ew, self.eh = ew, eh
        self._kaynak = None
        self._tut = 0
        self.yenile()

    @staticmethod
    def _cfg():
        return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")

    def izlenecek_dosyalar(self):
        return [os.path.join(self._cfg(), "pcmanfm", "default", "desktop-items-0.conf"),
                os.path.join(self._cfg(), "carotos", "masaustu-kapali"),
                os.path.join(self._cfg(), "icewm", "prefoverride")]

    def yenile(self):
        """Etkin duvar kagidini bulur: (kip, renk, dosya)."""
        import configparser
        self.kip, self.renk, self.dosya = "color", (0.0, 0.07, 0.22), None
        self._kaynak = None
        kapali = os.path.exists(os.path.join(self._cfg(), "carotos", "masaustu-kapali"))
        if not kapali:
            for yol in (os.path.join(self._cfg(), "pcmanfm", "default", "desktop-items-0.conf"),
                        "/etc/xdg/pcmanfm/default/desktop-items-0.conf"):
                if not os.path.isfile(yol):
                    continue
                c = configparser.ConfigParser(interpolation=None, strict=False)
                try:
                    c.read(yol, encoding="utf-8")
                except (configparser.Error, OSError):
                    continue
                if not c.has_section("*"):
                    continue
                s = c["*"]
                self.kip = s.get("wallpaper_mode", "crop")
                self.renk = self._renk(s.get("desktop_bg", "#001239"))
                self.dosya = s.get("wallpaper") or None
                break
        else:
            for yol in (os.path.join(self._cfg(), "icewm", "prefoverride"), "/etc/X11/icewm/prefoverride",
                        "/etc/X11/icewm/preferences"):
                try:
                    with open(yol, encoding="utf-8") as f:
                        for s in f:
                            if s.startswith("DesktopBackgroundImage="):
                                self.dosya = s.split("=", 1)[1].strip().strip('"') or None
                                self.kip = "crop"
                            elif s.startswith("DesktopBackgroundColor="):
                                v = s.split("=", 1)[1].strip().strip('"')
                                if v.startswith("rgb:"):
                                    p = v[4:].split("/")
                                    self.renk = tuple(int(x, 16) / 255.0 for x in p[:3])
                    if self.dosya:
                        break
                except OSError:
                    continue
        if self.dosya and not os.path.isfile(self.dosya):
            self.dosya = None
        if not self.dosya:
            self.kip = "color"

    @staticmethod
    def _renk(h):
        h = h.strip().lstrip("#")
        try:
            return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
        except ValueError:
            return (0.0, 0.07, 0.22)

    def tut(self, evet):
        """Surukleme surerken kaynak resim bellekte tutulur, sonra birakilir (~6 MB)."""
        self._tut += 1 if evet else -1
        if self._tut <= 0:
            self._tut = 0
            self._kaynak = None

    def _yukle(self):
        if self._kaynak is None and self.dosya:
            try:
                self._kaynak = GdkPixbuf.Pixbuf.new_from_file(self.dosya)
            except GLib.Error:
                self.dosya, self.kip = None, "color"
        return self._kaynak

    def bolge(self, x, y, w, h):
        w, h = max(1, int(w)), max(1, int(h))
        yuzey = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
        cr = cairo.Context(yuzey)
        cr.set_source_rgb(*self.renk)
        cr.paint()
        src = self._yukle() if self.kip != "color" else None
        if src is not None:
            iw, ih = src.get_width(), src.get_height()
            if self.kip == "stretch":
                sx, sy = self.ew / float(iw), self.eh / float(ih)
                ox = oy = 0.0
            elif self.kip in ("fit",):
                sx = sy = min(self.ew / float(iw), self.eh / float(ih))
                ox, oy = (iw * sx - self.ew) / 2.0, (ih * sy - self.eh) / 2.0
            elif self.kip == "center":
                sx = sy = 1.0
                ox, oy = (iw - self.ew) / 2.0, (ih - self.eh) / 2.0
            else:                                   # crop (varsayilan), tile, screen
                sx = sy = max(self.ew / float(iw), self.eh / float(ih))
                ox, oy = (iw * sx - self.ew) / 2.0, (ih * sy - self.eh) / 2.0
            hedef = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, w, h)
            src.scale(hedef, 0, 0, w, h, -(x + ox), -(y + oy), sx, sy, GdkPixbuf.InterpType.BILINEAR)
            Gdk.cairo_set_source_pixbuf(cr, hedef, 0, 0)
            cr.paint()
            if not self._tut:
                self._kaynak = None
        yuzey.flush()
        return yuzey


# ---------------------------------------------------------------------------
# Widget penceresi
# ---------------------------------------------------------------------------

class WidgetPencere(Gtk.Window):
    def __init__(self, app, kayit, yeni=False):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.app = app
        self.k = kayit
        self.tur = wt.TURLER[kayit["tur"]]
        self.duzen = yeni                # taslak/duzenleme kipi
        self.yeni = yeni
        self.yedek = None                # duzenlemede iptal icin hucre dikdortgeni
        self.ustte = False               # fare widget'in ustunde
        self.dugme_ustte = None          # farenin ustunde oldugu dugme: "menu" | "onay" | "iptal"
        self.dugme_basili = None
        self.menu_acik = False
        self.surukle = None              # (tur, bas_x_root, bas_y_root, hucre0, piksel0)
        self.gecerli = True
        self.zemin = None
        self._onbellek = None            # zemin + icerik (cairo.ImageSurface); Expose yalnizca bunu kopyalar
        self._gecersiz = True
        self.set_title("CarotOS widget: " + T(self.tur["ad"]))
        self.set_role(ROL)               # IceWM winoptions bu role uygulanir (eslemeden ONCE ayarlanmali)
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_below(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_urgency_hint(False)
        self.stick()
        self.set_app_paintable(True)
        self.set_resizable(True)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.VISIBILITY_NOTIFY_MASK |
                        Gdk.EventMask.STRUCTURE_MASK)
        self.connect("draw", self._ciz)
        self.connect("button-press-event", self._bas)
        self.connect("button-release-event", self._birak)
        self.connect("motion-notify-event", self._hareket)
        self.connect("enter-notify-event", self._gir)
        self.connect("leave-notify-event", self._cik)
        # donma/ortulme sonrasi: gorunur olur olmaz tam yeniden ciz (onbellekten, ucuz)
        self.connect("visibility-notify-event", lambda *_: self.queue_draw())
        self.connect("map-event", lambda *_: self.queue_draw())
        self.connect("window-state-event", self._durum_degisti)
        x, y, w, h = self.dikdortgen()
        self.k.update(x=x, y=y, w=w, h=h)
        self.set_default_size(w, h)
        self.move(x, y)
        self.resize(w, h)
        self.zemini_yenile()

    # -- geometri -------------------------------------------------------------
    def hucre(self):
        return tuple(int(v) for v in self.k["hucre"])

    def dikdortgen(self):
        return self.app.izgara().dikdortgen(*self.hucre())

    def yerlestir(self, hucre, zemin=True):
        """Hucre dikdortgenine tasi/boyutlandir (piksel konumu izgaradan hesaplanir)."""
        self.k["hucre"] = [int(v) for v in hucre]
        x, y, w, h = self.dikdortgen()
        boyut_degisti = (w, h) != (self.k["w"], self.k["h"])
        konum_degisti = (x, y) != (self.k["x"], self.k["y"])
        self.k.update(x=x, y=y, w=w, h=h)
        if konum_degisti:
            self.move(x, y)
        if boyut_degisti:
            self.resize(w, h)
        if zemin and (konum_degisti or boyut_degisti):
            self.zemini_yenile()
        else:
            self.gecersiz()

    def zemini_yenile(self):
        self.zemin = self.app.arkaplan.bolge(self.k["x"], self.k["y"], self.k["w"], self.k["h"])
        self.gecersiz()

    def gecersiz(self):
        """Veri/ayar/boyut degisti: onbellek bir sonraki cizimde yeniden uretilir."""
        self._gecersiz = True
        self.queue_draw()

    def _durum_degisti(self, _w, olay):
        # widget asla simge durumuna kucultulmemeli (orn. gorev cubugu ya da "masaustunu goster")
        if olay.new_window_state & Gdk.WindowState.ICONIFIED:
            GLib.idle_add(lambda: self.deiconify() and False)
        self.queue_draw()
        return False

    # -- cizim ----------------------------------------------------------------
    def _icerik_uret(self, w, h):
        y = self._onbellek
        if y is None or y.get_width() != w or y.get_height() != h:
            y = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
            self._onbellek = y
        cr = cairo.Context(y)
        if self.zemin is not None:
            cr.set_source_surface(self.zemin, 0, 0)
        else:
            cr.set_source_rgb(*self.app.arkaplan.renk)
        cr.paint()
        ayar = self.k.get("ayar", {})
        try:
            if self.duzen:
                cr.push_group()
                self.tur["ciz"](cr, w, h, self.app.toplayici, ayar)
                cr.pop_group_to_source()
                cr.paint_with_alpha(0.55 if self.yeni else 0.8)
            else:
                self.tur["ciz"](cr, w, h, self.app.toplayici, ayar)
        except Exception as e:  # noqa: BLE001 - bir widget hatasi digerlerini durdurmasin
            cr = cairo.Context(y)
            if self.zemin is not None:
                cr.set_source_surface(self.zemin, 0, 0)
                cr.paint()
            wt.kart(cr, w, h, ayar, T(self.tur["ad"]))
            wt.yaz(cr, "⚠ " + str(e)[:80], 16, 50, 10, wt.KIRMIZI, genislik=w - 32)
        y.flush()
        self._gecersiz = False

    def _ciz(self, _w, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        if self._gecersiz or self._onbellek is None or \
                (self._onbellek.get_width(), self._onbellek.get_height()) != (w, h):
            self._icerik_uret(w, h)
        cr.set_source_surface(self._onbellek, 0, 0)   # GTK zaten Expose bolgesine kirpar
        cr.paint()
        ayar = self.k.get("ayar", {})
        if self.duzen:
            self._duzen_ciz(cr, w, h)
            return True
        if not self.k.get("sabit", True):
            self._kesikli(cr, w, h, wt.vurgu(ayar), 0.65)
            self._tutamak(cr, w, h, wt.vurgu(ayar))
        if self.ustte or self.surukle or self.menu_acik:
            durum = "basili" if (self.dugme_basili == "menu" or self.menu_acik) else \
                ("ustte" if self.dugme_ustte == "menu" else "normal")
            self._dugme_ciz(cr, *self._dugme_yeri("menu", w), "menu", durum, wt.vurgu(ayar))
        return True

    @staticmethod
    def _kesikli(cr, w, h, renk, alfa=1.0, kalinlik=1.6):
        cr.save()
        wt.yuvarlak(cr, 1.5, 1.5, w - 3, h - 3, 14)
        cr.set_dash([7, 5])
        cr.set_line_width(kalinlik)
        cr.set_source_rgba(renk[0], renk[1], renk[2], alfa)
        cr.stroke()
        cr.restore()

    @staticmethod
    def _tutamak(cr, w, h, renk):
        cr.save()
        cr.set_source_rgba(renk[0], renk[1], renk[2], 0.9)
        cr.set_line_width(1.6)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for i in (5, 10):
            cr.move_to(w - 6 - i, h - 6)
            cr.line_to(w - 6, h - 6 - i)
        cr.stroke()
        cr.restore()

    @staticmethod
    def _dugme_yeri(ad, w):
        """Dugmenin sol ust kosesi. menu/iptal sag ustte; onay onun solunda."""
        x = w - DUGME_KENAR - DUGME
        if ad == "onay":
            x -= DUGME + 8
        return x, DUGME_KENAR

    @staticmethod
    def _dugme_ciz(cr, x, y, ad, durum, vrg, etkin=True):
        """Cairo ile cizilmis yuvarlak dugme (yazi tipi glifi yok: her boyutta tam ortali)."""
        r = DUGME / 2.0
        cx, cy = x + r, y + r
        cr.save()
        cr.new_path()
        cr.arc(cx, cy, r - 0.5, 0, 6.2832)
        if ad == "onay" and etkin:
            g = wt.YESIL if durum == "normal" else (0.42, 0.93, 0.70)
            cr.set_source_rgba(g[0], g[1], g[2], 0.95)
        elif ad == "iptal" and durum != "normal":
            cr.set_source_rgba(wt.KIRMIZI[0], wt.KIRMIZI[1], wt.KIRMIZI[2], 0.90 if durum == "basili" else 0.75)
        elif durum == "basili":
            cr.set_source_rgba(vrg[0] * 0.55, vrg[1] * 0.55, vrg[2] * 0.55, 0.95)
        elif durum == "ustte":
            cr.set_source_rgba(0.13, 0.22, 0.44, 0.94)
        else:
            cr.set_source_rgba(0.05, 0.10, 0.22, 0.86)
        cr.fill_preserve()
        cr.set_line_width(1.0)
        if ad == "onay" and etkin:
            cr.set_source_rgba(1, 1, 1, 0.35)
        elif durum == "normal":
            cr.set_source_rgba(1, 1, 1, 0.16)
        else:
            cr.set_source_rgba(vrg[0], vrg[1], vrg[2], 0.85)
        cr.stroke()
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        if ad == "menu":
            cr.set_source_rgb(*wt.YAZI)
            for dx in (-5.5, 0.0, 5.5):
                cr.new_sub_path()
                cr.arc(cx + dx, cy, 1.9, 0, 6.2832)
            cr.fill()
        elif ad == "onay":
            cr.move_to(cx - 5.2, cy + 0.4)
            cr.line_to(cx - 1.6, cy + 4.0)
            cr.line_to(cx + 5.4, cy - 3.8)
            cr.set_line_width(2.3)
            if etkin:
                cr.set_source_rgb(0.02, 0.12, 0.07)
            else:
                cr.set_source_rgb(*wt.SILIK)
            cr.stroke()
        else:
            for a, b in ((-4.3, 4.3), (4.3, -4.3)):
                cr.move_to(cx - 4.3, cy + a)
                cr.line_to(cx + 4.3, cy + b)
            cr.set_line_width(2.0)
            cr.set_source_rgb(*wt.YAZI)
            cr.stroke()
        cr.restore()

    def _duzen_ciz(self, cr, w, h):
        vrg = wt.vurgu(self.k.get("ayar"))
        renk = vrg if self.gecerli else wt.KIRMIZI
        # izgara: widget'in kapladigi hucrelerin sinirlari
        iz = self.app.izgara()
        c, r, cw, ch = self.hucre()
        cr.save()
        cr.set_line_width(1.0)
        cr.set_dash([4, 4])
        for i in range(cw):
            for j in range(ch):
                hx, hy, hw_, hh_ = iz.dikdortgen(c + i, r + j, 1, 1)
                wt.yuvarlak(cr, hx - self.k["x"] + 4.5, hy - self.k["y"] + 4.5, hw_ - 9, hh_ - 9, 8)
        cr.set_source_rgba(renk[0], renk[1], renk[2], 0.10)
        cr.fill_preserve()
        cr.set_source_rgba(renk[0], renk[1], renk[2], 0.55)
        cr.stroke()
        cr.restore()
        self._kesikli(cr, w, h, renk, 1.0, 2.0)
        self._tutamak(cr, w, h, renk)
        # onay / iptal
        d = self.dugme_basili or self.dugme_ustte
        self._dugme_ciz(cr, *self._dugme_yeri("iptal", w), "iptal",
                        ("basili" if self.dugme_basili == "iptal" else "ustte") if d == "iptal" else "normal", vrg)
        self._dugme_ciz(cr, *self._dugme_yeri("onay", w), "onay",
                        ("basili" if self.dugme_basili == "onay" else "ustte") if d == "onay" else "normal", vrg,
                        etkin=self.gecerli)
        # ipucu seridi
        ipucu = M("ipucu_yeni") if self.gecerli else M("ipucu_cakisma")
        wt.yuvarlak(cr, 10, h - 34, w - 20, 24, 12)
        cr.set_source_rgba(0.02, 0.05, 0.13, 0.88)
        cr.fill()
        wt.yaz(cr, ipucu, w / 2.0, h - 30, 10, wt.YAZI if self.gecerli else wt.KIRMIZI, hiza="orta",
               genislik=w - 36)
        etiket = "%d × %d %s" % (cw, ch, M("hucre"))
        ew = wt.yaz(cr, etiket, 19, 13, 10, wt.YAZI, kalin=True, alfa=0.0)     # yalnizca olc
        wt.yuvarlak(cr, 10, 9, ew + 18, 22, 11)
        cr.set_source_rgba(0.02, 0.05, 0.13, 0.80)
        cr.fill()
        wt.yaz(cr, etiket, 19, 13, 10, wt.YAZI, kalin=True)

    # -- isabet ---------------------------------------------------------------
    def _dugme_bul(self, x, y):
        w = self.get_allocated_width()
        adlar = ("iptal", "onay") if self.duzen else (("menu",) if (self.ustte or self.menu_acik) else ())
        for ad in adlar:
            dx, dy = self._dugme_yeri(ad, w)
            if dx - 3 <= x <= dx + DUGME + 3 and dy - 3 <= y <= dy + DUGME + 3:
                return ad
        return None

    def _tutamakta(self, x, y):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        return x >= w - TUTAMAK - 4 and y >= h - TUTAMAK - 4

    # -- fare -----------------------------------------------------------------
    def _gir(self, _w, olay):
        self.ustte = True
        self.dugme_ustte = self._dugme_bul(olay.x, olay.y)
        self.queue_draw()

    def _cik(self, _w, olay):
        if olay.detail == Gdk.NotifyType.INFERIOR:
            return
        self.ustte = False
        self.dugme_ustte = None
        self.queue_draw()

    def _bas(self, _w, olay):
        if olay.type != Gdk.EventType.BUTTON_PRESS:
            return True
        x, y = olay.x, olay.y
        if olay.button == 3 and not self.duzen:
            self.menu_ac(olay)
            return True
        if olay.button != 1:
            return True
        dugme = self._dugme_bul(x, y)
        if self.duzen:
            if dugme:
                self.dugme_basili = dugme      # eylem birakinca (dugme ustundeyse) yapilir
                self.queue_draw()
            else:
                self._surukle_basla("boyut" if self._tutamakta(x, y) else "tasi", olay)
            return True
        if dugme == "menu":
            self.menu_ac(olay)
            return True
        if self.k["tur"] == "ag_cihaz":
            dx, dy, dw, dh = wt.tara_dugmesi(self.get_allocated_width(), self.get_allocated_height())
            if dx <= x <= dx + dw and dy <= y <= dy + dh:
                self.app.toplayici.tara(lambda: GLib.idle_add(self.app.yenile_hemen))
                self.gecersiz()
                return True
        if not self.k.get("sabit", True):
            self._surukle_basla("boyut" if self._tutamakta(x, y) else "tasi", olay)
        return True

    def _surukle_basla(self, tur, olay):
        self.surukle = (tur, olay.x_root, olay.y_root, self.hucre(), self.dikdortgen())
        self.app.arkaplan.tut(True)

    def _hareket(self, _w, olay):
        if not self.surukle:
            d = self._dugme_bul(olay.x, olay.y)
            if d != self.dugme_ustte:
                self.dugme_ustte = d
                self.queue_draw()
            return True
        tur, bx, by, (c0, r0, cw0, ch0), (x0, y0, w0, h0) = self.surukle
        dx, dy = olay.x_root - bx, olay.y_root - by
        iz = self.app.izgara()
        mw, mh = self.tur["min_hucre"]
        if tur == "tasi":
            c, r = iz.hucreye(x0 + dx, y0 + dy)
            aday = iz.sinirla(c, r, cw0, ch0)
        else:
            cw, ch = iz.boyuta(w0 + dx, h0 + dy)
            cw = max(mw, min(cw, iz.sutun - c0))
            ch = max(mh, min(ch, iz.satir - r0))
            aday = (c0, r0, cw, ch)
        if aday == self.hucre():
            return True
        if self.duzen:
            self.gecerli = self.app.bos_mu(aday, self)
            self.yerlestir(aday)
        else:
            # sabit olmayan kip: cakisan konuma hic gidilmez; engel boyunca kaymaya izin ver
            su = self.hucre()
            for a in (aday, (aday[0], su[1]) + aday[2:], (su[0], aday[1]) + aday[2:]):
                if a != su and self.app.bos_mu(a, self):
                    self.yerlestir(a)
                    break
        return True

    def _birak(self, _w, olay):
        if olay.button != 1:
            return True
        if self.dugme_basili:
            ad, self.dugme_basili = self.dugme_basili, None
            if self._dugme_bul(olay.x, olay.y) == ad:
                if ad == "iptal":
                    self.iptal()
                    return True
                if ad == "onay" and self.gecerli:
                    self.onayla()
                    return True
            self.queue_draw()
            return True
        if self.surukle:
            self.surukle = None
            self.app.arkaplan.tut(False)
            if not self.duzen:
                self.app.kaydet()
            self.queue_draw()
        return True

    # -- duzenleme kipi -------------------------------------------------------
    def duzenle(self):
        if self.duzen:
            return
        self.yedek = self.hucre()
        self.duzen = True
        self.app.arkaplan.tut(True)
        self.gecerli = self.app.bos_mu(self.hucre(), self)
        self.gecersiz()

    def onayla(self):
        self.duzen = False
        self.yeni = False
        self.yedek = None
        self.k["sabit"] = True
        self.app.duzenleme_bitti(self, True)
        self.gecersiz()

    def iptal(self):
        if self.yeni:
            self.app.kaldir(self, sor=False)
            return
        self.duzen = False
        if self.yedek:
            self.yerlestir(self.yedek)
        self.gecerli = True
        self.app.duzenleme_bitti(self, False)
        self.gecersiz()

    # -- menu -----------------------------------------------------------------
    def menu_ac(self, olay):
        menu = Gtk.Menu()
        menu.get_style_context().add_class("widget-menu")

        def oge(metin, islev, etkin=True):
            m = Gtk.MenuItem(label=metin)
            m.set_sensitive(etkin)
            m.connect("activate", lambda *_: islev())
            menu.append(m)
            return m
        baslik = Gtk.MenuItem(label=T(self.tur["ad"]))
        baslik.set_sensitive(False)
        menu.append(baslik)
        menu.append(Gtk.SeparatorMenuItem())
        oge(M("tasi"), self.duzenle)
        bm = Gtk.MenuItem(label=M("boyut"))
        alt = Gtk.Menu()
        su = self.hucre()[2:]
        sirali = [o[0] for o in wt.BOYUT_ONAYARLARI]
        ogeler, gosterilen = [], set()
        for anahtar, ad, onayar in sorted(wt.BOYUT_ONAYARLARI, key=lambda o: o[0] != "orta"):
            hw, hh = wt.onayar_hucre(self.k["tur"], onayar)
            if (hw, hh) in gosterilen:          # orn. kucuk == orta ise tekrar gosterme
                continue
            gosterilen.add((hw, hh))
            m = Gtk.CheckMenuItem(label="%s  (%d × %d)" % (T(ad), hw, hh))
            m.set_draw_as_radio(True)
            m.set_active((hw, hh) == su)
            m.connect("activate", lambda _m, c=(hw, hh): self.app.boyut_ver(self, c))
            ogeler.append((sirali.index(anahtar), m))
        for _s, m in sorted(ogeler, key=lambda x: x[0]):    # kucuk, orta, buyuk sirasi
            alt.append(m)
        alt.append(Gtk.SeparatorMenuItem())
        m = Gtk.MenuItem(label=M("serbest"))
        m.connect("activate", lambda *_: self.duzenle())
        alt.append(m)
        bm.set_submenu(alt)
        menu.append(bm)
        sb = Gtk.CheckMenuItem(label=M("sabitle"))
        sb.set_active(self.k.get("sabit", True))
        sb.connect("toggled", lambda m: self.sabit_ayarla(m.get_active()))
        menu.append(sb)
        oge(M("ozellestir"), lambda: OzellestirPenceresi(self).show_all())
        oge(M("yenile"), self.app.yenile_hemen)
        if self.k["tur"] == "ag_cihaz":
            oge(M("tara"), lambda: self.app.toplayici.tara(lambda: GLib.idle_add(self.app.yenile_hemen)),
                not self.app.toplayici.tarama_suruyor)
        if self.k["tur"] == "wifi":
            oge(M("wifi_tara"), lambda: self.app.toplayici.wifi(zorla=True))
        menu.append(Gtk.SeparatorMenuItem())
        oge(M("yeni"), self.app.magazayi_ac)
        oge(M("kaldir"), lambda: self.app.kaldir(self))
        menu.show_all()
        menu.attach_to_widget(self, None)
        self.menu_acik = True
        menu.connect("deactivate", self._menu_kapandi)
        menu.popup_at_pointer(olay)
        self._menu = menu
        self.queue_draw()

    def _menu_kapandi(self, *_):
        self.menu_acik = False
        self.queue_draw()

    def sabit_ayarla(self, sabit):
        self.k["sabit"] = bool(sabit)
        self.app.kaydet()
        self.queue_draw()


# ---------------------------------------------------------------------------
# Ozellestirme penceresi
# ---------------------------------------------------------------------------

class OzellestirPenceresi(Gtk.Window):
    def __init__(self, wp):
        super().__init__(title="%s — %s" % (T(wp.tur["ad"]), M("ozellestir").rstrip("…")))
        self.wp = wp
        self.get_style_context().add_class("widget-ayar")
        self.set_default_size(380, -1)
        self.set_position(Gtk.WindowPosition.MOUSE)
        self.set_resizable(False)
        self.set_keep_above(True)
        kok = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        kok.set_border_width(18)
        self.add(kok)
        b = Gtk.Label(label=T(wp.tur["ad"]), xalign=0)
        b.get_style_context().add_class("baslik")
        kok.pack_start(b, False, False, 0)
        izgara = Gtk.Grid(column_spacing=16, row_spacing=12)
        kok.pack_start(izgara, False, False, 0)
        ayar = wp.k.setdefault("ayar", wt.varsayilan_ayar(wp.k["tur"]))
        satir = 0
        for anahtar, tur, etiket, secenek, vars in list(wp.tur["ayarlar"]) + list(wt.ORTAK_AYARLAR):
            e = Gtk.Label(label=T(etiket), xalign=0)
            e.get_style_context().add_class("etiket")
            izgara.attach(e, 0, satir, 1, 1)
            deger = ayar.get(anahtar, vars)
            if tur == "acik":
                d = Gtk.Switch(active=bool(deger), halign=Gtk.Align.END)
                d.connect("notify::active", lambda s, _p, a=anahtar: self._ayar(a, s.get_active()))
            elif tur == "kaydir":
                d = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, secenek[0], secenek[1], 0.01)
                d.set_value(float(deger))
                d.set_draw_value(False)
                d.set_hexpand(True)
                d.connect("value-changed", lambda s, a=anahtar: self._ayar(a, round(s.get_value(), 2)))
            else:
                d = Gtk.ComboBoxText()
                if tur == "arayuz":
                    secenek = [("otomatik", METIN["otomatik"])] + [(a, a) for a in wt.Toplayici.arayuzler()]
                for k, ad in secenek:
                    d.append(str(k), T(ad))
                d.set_active_id(str(deger))
                if d.get_active() < 0:
                    d.set_active(0)
                d.set_hexpand(True)
                tipler = {str(k): k for k, _a in secenek}
                d.connect("changed", lambda c, a=anahtar, tp=tipler: self._ayar(a, tp.get(c.get_active_id())))
            izgara.attach(d, 1, satir, 1, 1)
            satir += 1
        alt = Gtk.Box(spacing=8)
        sifirla = Gtk.Button(label=M("varsayilan"))
        sifirla.connect("clicked", self._sifirla)
        kapat = Gtk.Button(label=M("kapat"))
        kapat.get_style_context().add_class("ana")
        kapat.connect("clicked", lambda *_: self.destroy())
        alt.pack_start(sifirla, False, False, 0)
        alt.pack_end(kapat, False, False, 0)
        kok.pack_start(alt, False, False, 4)

    def _ayar(self, anahtar, deger):
        self.wp.k.setdefault("ayar", {})[anahtar] = deger
        self.wp.app.kaydet()
        self.wp.app.yenile_hemen()

    def _sifirla(self, *_):
        self.wp.k["ayar"] = wt.varsayilan_ayar(self.wp.k["tur"])
        self.wp.app.kaydet()
        self.wp.app.yenile_hemen()
        wp = self.wp
        self.destroy()
        OzellestirPenceresi(wp).show_all()


CSS = b"""
.widget-ayar { background-color: #0a1630; color: #e8eefc; }
.widget-ayar .baslik { font-size: 15px; font-weight: 700; }
.widget-ayar .etiket { color: #9fb2d8; }
.widget-ayar button { background: #132650; color: #e8eefc; border: 1px solid #27457f; border-radius: 8px;
                      padding: 5px 12px; box-shadow: none; text-shadow: none; }
.widget-ayar button.ana { background: #2b5fb4; border-color: #3b74d0; }
.widget-ayar combobox button { padding: 3px 8px; }
.widget-ayar scale trough { background: #1b3263; min-height: 4px; border-radius: 4px; }
.widget-ayar scale highlight { background: #5196d6; border-radius: 4px; }
.widget-ayar scale slider { background: #e8eefc; min-width: 14px; min-height: 14px; border-radius: 7px; }
.widget-menu { background-color: #0e1d3d; color: #e8eefc; border: 1px solid #27457f; padding: 4px 0; }
.widget-menu menuitem { padding: 6px 14px; }
.widget-menu menuitem:hover { background-color: #1b3a78; }
.widget-menu menuitem:disabled label { color: #8ea6d4; font-weight: 700; }
"""


CSS = b"""
.widget-ayar { background-color: #0a1630; color: #e8eefc; }
.widget-ayar .baslik { font-size: 15px; font-weight: 700; }
.widget-ayar .etiket { color: #9fb2d8; }
.widget-ayar button { background: #132650; color: #e8eefc; border: 1px solid #27457f; border-radius: 8px;
                      padding: 5px 12px; box-shadow: none; text-shadow: none; }
.widget-ayar button.ana { background: #2b5fb4; border-color: #3b74d0; }
.widget-ayar combobox button { padding: 3px 8px; }
.widget-ayar scale trough { background: #1b3263; min-height: 4px; border-radius: 4px; }
.widget-ayar scale highlight { background: #5196d6; border-radius: 4px; }
.widget-ayar scale slider { background: #e8eefc; min-width: 14px; min-height: 14px; border-radius: 7px; }
.widget-menu { background-color: #0e1d3d; color: #e8eefc; border: 1px solid #27457f; padding: 4px 0; }
.widget-menu menuitem { padding: 6px 14px; }
.widget-menu menuitem:hover { background-color: #1b3a78; }
.widget-menu menuitem:disabled label { color: #8ea6d4; font-weight: 700; }
"""


# ---------------------------------------------------------------------------
# Uygulama
# ---------------------------------------------------------------------------

class Uygulama(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=UYGULAMA_KIMLIGI, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.pencereler = []
        self.toplayici = None
        self.arkaplan = None
        self._tik = 0
        self._izleyiciler = []
        self._kaydet_id = None
        self._son_oto_tara = {}
        self._izgara = None
        self._veri_id = None

    # -- yasam dongusu --------------------------------------------------------
    def do_startup(self):
        Gtk.Application.do_startup(self)
        Gtk.Window.set_default_icon_name("utilities-system-monitor")
        saglayici = Gtk.CssProvider()
        saglayici.load_from_data(CSS)
        ekran = Gdk.Screen.get_default()
        Gtk.StyleContext.add_provider_for_screen(ekran, saglayici, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.arkaplan = Arkaplan(ekran.get_width(), ekran.get_height())
        self.toplayici = wt.Toplayici()
        # arka plan isi (is parcacigi) bitince: ana dongude yalnizca o kaynaklari tazele
        self.toplayici.degisti = lambda: GLib.idle_add(self._veri_geldi)
        for yol in self.arkaplan.izlenecek_dosyalar():
            try:
                iz = Gio.File.new_for_path(yol).monitor_file(Gio.FileMonitorFlags.NONE, None)
                iz.connect("changed", self._duvar_degisti)
                self._izleyiciler.append(iz)
            except GLib.Error:
                pass
        ekran.connect("size-changed", lambda *_: GLib.timeout_add(700, self._izgara_denetle))
        ekran.connect("monitors-changed", lambda *_: GLib.timeout_add(700, self._izgara_denetle))
        self.hold()
        kayitlar, gocen = self._kayitlari_yukle()
        for kayit in kayitlar:
            self.pencereler.append(WidgetPencere(self, kayit))
        if gocen:
            self._kaydet_simdi()
        self.yenile_hemen()
        for p in self.pencereler:
            p.show_all()
        GLib.timeout_add(1000, self._saniye)

    def do_command_line(self, komut):
        argv = komut.get_arguments()[1:]
        for i, a in enumerate(argv):
            deger = argv[i + 1] if i + 1 < len(argv) else None
            if a == "--ekle" and deger in wt.TURLER:
                self.yerlestir(deger)
            elif a == "--kaldir-tur" and deger in wt.TURLER:
                for p in [p for p in self.pencereler if p.k["tur"] == deger]:
                    self.kaldir(p, sor=False)
            elif a == "--kaldir" and deger:
                for p in [p for p in self.pencereler if p.k.get("id") == deger]:
                    self.kaldir(p, sor=False)
        self._bos_ise_cik()
        return 0

    def _bos_ise_cik(self):
        if not self.pencereler:
            self.quit()

    # -- kayitlar ve goc --------------------------------------------------------
    def _kayitlari_yukle(self):
        """Ayar dosyasini okur; eski (piksel koordinatli) kayitlari en yakin hucreye tasir.

        Hicbir kayit dusurulmez: cakisan bir kayit en yakin bos yere, sigmazsa en kucuk boyutuyla,
        o da olmazsa ozgun yerine konur. Ilk gocte eski dosyanin bir kopyasi saklanir.
        """
        iz = self.izgara()
        sonuc, dolu = [], []
        gocen = False
        kimlikler = set()
        for kayit in wt.ayar_oku():
            tur = wt.TURLER[kayit["tur"]]
            kayit.setdefault("ayar", wt.varsayilan_ayar(kayit["tur"]))
            kayit.setdefault("sabit", True)
            if not kayit.get("id") or kayit["id"] in kimlikler:
                kayit["id"] = self._yeni_kimlik(kimlikler)
            kimlikler.add(kayit["id"])
            mw, mh = tur["min_hucre"]
            h = kayit.get("hucre")
            if isinstance(h, list) and len(h) == 4 and all(isinstance(v, int) for v in h):
                h = iz.sinirla(h[0], h[1], max(mw, h[2]), max(mh, h[3]))
            else:                                   # goc: piksel -> hucre
                gocen = True
                dw, dh = tur["boyut"]
                try:
                    px = [int(kayit.get(a, v)) for a, v in (("x", 40), ("y", 40), ("w", dw), ("h", dh))]
                except (TypeError, ValueError):
                    px = [40, 40, dw, dh]
                c, r, cw, ch = iz.pikselden(*px)
                h = iz.sinirla(c, r, max(mw, cw), max(mh, ch))
            if any(wt.hucre_kesisir(h, d) for d in dolu):
                gocen = True
                h = (self._en_yakin_bos(h, dolu) or
                     self._en_yakin_bos(iz.sinirla(h[0], h[1], mw, mh), dolu) or h)
            kayit["hucre"] = list(h)
            dolu.append(h)
            x, y, w, hh = iz.dikdortgen(*h)
            kayit.update(x=x, y=y, w=w, h=hh)
            sonuc.append(kayit)
        if gocen:
            try:
                yol = wt.ayar_yolu()
                yedek = yol + ".piksel-yedek"
                if os.path.isfile(yol) and not os.path.exists(yedek):
                    with open(yol, "rb") as f, open(yedek, "wb") as g:
                        g.write(f.read())
            except OSError:
                pass
        return sonuc, gocen

    def _en_yakin_bos(self, h, dolu):
        """h boyutunda, dolu hucrelerle kesismeyen ve h'nin konumuna en yakin yer."""
        iz = self.izgara()
        c0, r0, cw, ch = iz.sinirla(*h)
        en, en_d = None, None
        for c in range(0, iz.sutun - cw + 1):
            for r in range(0, iz.satir - ch + 1):
                a = (c, r, cw, ch)
                if any(wt.hucre_kesisir(a, d) for d in dolu):
                    continue
                d = (c - c0) ** 2 + (r - r0) ** 2
                if en_d is None or d < en_d:
                    en, en_d = a, d
        return en

    # -- yardimcilar ----------------------------------------------------------
    @staticmethod
    def calisma_alani():
        ekran = Gdk.Display.get_default()
        mon = ekran.get_primary_monitor() or ekran.get_monitor(0)
        return mon.get_workarea()

    def izgara(self):
        wa = self.calisma_alani()
        alan = (wa.x, wa.y, wa.width, wa.height)
        if self._izgara is None or self._izgara.alan != alan:
            self._izgara = wt.Izgara(*alan)
        return self._izgara

    def _izgara_denetle(self):
        """Calisma alani degistiyse (panel, cozunurluk) tum widget'lari yeni izgaraya yerlestir."""
        eski = self._izgara
        yeni = self.izgara()
        if eski is not None and eski.alan == yeni.alan:
            return False
        dolu = []
        for p in self.pencereler:
            mw, mh = p.tur["min_hucre"]
            c, r, cw, ch = p.hucre()
            h = yeni.sinirla(c, r, max(mw, cw), max(mh, ch))
            if any(wt.hucre_kesisir(h, d) for d in dolu):
                h = self._en_yakin_bos(h, dolu) or h
            dolu.append(h)
            p.yerlestir(h)
        self.kaydet()
        return False

    def bos_mu(self, h, haric=None):
        iz = self.izgara()
        c, r, cw, ch = h
        if c < 0 or r < 0 or c + cw > iz.sutun or r + ch > iz.satir:
            return False
        return not any(wt.hucre_kesisir(h, p.hucre()) for p in self.pencereler if p is not haric)

    def bos_yer(self, cw, ch, haric=None):
        """Sag ustten baslayarak (sutun sutun, yukaridan asagi) ilk bos yer."""
        iz = self.izgara()
        cw, ch = min(cw, iz.sutun), min(ch, iz.satir)
        for c in range(iz.sutun - cw, -1, -1):
            for r in range(0, iz.satir - ch + 1):
                if self.bos_mu((c, r, cw, ch), haric):
                    return (c, r, cw, ch)
        return None

    def _yeni_kimlik(self, mevcut=None):
        if mevcut is None:
            mevcut = {p.k.get("id") for p in self.pencereler}
        i = 1
        while "w%d" % i in mevcut:
            i += 1
        return "w%d" % i

    # -- islemler -------------------------------------------------------------
    def yerlestir(self, tur):
        # ayni anda tek taslak
        for p in self.pencereler:
            if p.yeni:
                p.present()
                return
        cw, ch = wt.TURLER[tur]["hucre"]
        iz = self.izgara()
        h = self.bos_yer(cw, ch)
        if h is None:
            mw, mh = wt.TURLER[tur]["min_hucre"]
            h = self.bos_yer(mw, mh) or iz.sinirla((iz.sutun - cw) // 2, (iz.satir - ch) // 2, cw, ch)
        kayit = {"id": self._yeni_kimlik(), "tur": tur, "hucre": list(h), "x": 0, "y": 0, "w": 0, "h": 0,
                 "sabit": True, "ayar": wt.varsayilan_ayar(tur)}
        p = WidgetPencere(self, kayit, yeni=True)
        p.gecerli = self.bos_mu(p.hucre(), p)
        self.pencereler.append(p)
        self.arkaplan.tut(True)
        self.yenile_hemen()
        p.show_all()

    def duzenleme_bitti(self, p, onaylandi):
        self.arkaplan.tut(False)              # her duzenle()/taslak bir kez tut(True) yapti
        p.zemini_yenile()
        if onaylandi:
            self.kaydet()

    def boyut_ver(self, p, boyut):
        iz = self.izgara()
        c, r = p.hucre()[:2]
        h = iz.sinirla(c, r, boyut[0], boyut[1])
        if self.bos_mu(h, p):
            p.yerlestir(h)
            self.kaydet()
            return
        yer = self.bos_yer(h[2], h[3], p)
        if yer:
            p.yerlestir(yer)
            self.kaydet()
        else:                                  # sigmiyor: kullanici taslakla yer bulsun
            p.duzenle()
            p.yerlestir(h)
            p.gecerli = False
            p.queue_draw()

    def kaldir(self, p, sor=True):
        if sor:
            d = Gtk.MessageDialog(message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE,
                                  text=M("kaldir_soru"))
            d.format_secondary_text(M("kaldir_alt"))
            d.add_button(M("vazgec"), Gtk.ResponseType.CANCEL)
            d.add_button(M("kaldir"), Gtk.ResponseType.OK)
            d.set_keep_above(True)
            cevap = d.run()
            d.destroy()
            if cevap != Gtk.ResponseType.OK:
                return
        if p.duzen:
            self.arkaplan.tut(False)
        if p in self.pencereler:
            self.pencereler.remove(p)
        p.destroy()
        self.kaydet()
        self._bos_ise_cik()

    def magazayi_ac(self):
        try:
            Gio.Subprocess.new([sys.executable, "-I", MAGAZA, "--widget"], Gio.SubprocessFlags.NONE)
        except GLib.Error:
            pass

    def kaydet(self):
        if self._kaydet_id:
            GLib.source_remove(self._kaydet_id)
        self._kaydet_id = GLib.timeout_add(400, self._kaydet_simdi)

    def _kaydet_simdi(self):
        self._kaydet_id = None
        liste = [dict(p.k) for p in self.pencereler if not p.yeni]
        try:
            wt.ayar_yaz(liste)
        except OSError:
            pass
        return False

    def _duvar_degisti(self, *_):
        GLib.timeout_add(600, self._duvar_uygula)

    def _duvar_uygula(self):
        self.arkaplan.yenile()
        for p in self.pencereler:
            p.zemini_yenile()
        return False

    # -- veri dongusu ---------------------------------------------------------
    def _guncelle(self, pencereler, yalniz=None):
        kaynaklar = set()
        for p in pencereler:
            kaynaklar.update(p.tur["kaynak"])
        if yalniz is not None:
            kaynaklar &= yalniz
        wt.guncelle(self.toplayici, kaynaklar, [p.k.get("ayar", {}) for p in pencereler])
        for p in pencereler:
            p.gecersiz()

    def _veri_geldi(self):
        """Arka plan isi bitti (is parcacigindan idle_add ile). Ust uste gelenler birlestirilir."""
        if self._veri_id is None:
            self._veri_id = GLib.timeout_add(150, self._veri_uygula)
        return False

    def _veri_uygula(self):
        self._veri_id = None
        ilgili = [p for p in self.pencereler if ARKA_KAYNAKLAR & set(p.tur["kaynak"])]
        if ilgili:
            self._guncelle(ilgili, ARKA_KAYNAKLAR)
        return False

    def yenile_hemen(self):
        self._guncelle(self.pencereler)
        return False

    def _saniye(self):
        self._tik += 1
        vadesi = [p for p in self.pencereler if self._tik % max(1, int(p.k.get("ayar", {}).get("aralik", 2))) == 0]
        if vadesi:
            self._guncelle(vadesi)
        # guvenlik agi: birkac saniyede bir tum widget'lari onbellekten tam yeniden ciz.
        # (donma/ortulme sonrasi bir Expose kacsa bile leke en gec 3 sn'de silinir; maliyet: tek kopyalama)
        if self._tik % 3 == 0:
            for p in self.pencereler:
                if p not in vadesi:
                    p.queue_draw()
        if self._tik % 2 == 0:
            self._izgara_denetle()
        # agdaki cihazlar: otomatik tarama
        simdi = time.monotonic()
        for p in self.pencereler:
            dk = int(p.k.get("ayar", {}).get("oto_tara") or 0)
            if p.k["tur"] == "ag_cihaz" and dk and simdi - self._son_oto_tara.get(p.k["id"], -1e9) > dk * 60:
                self._son_oto_tara[p.k["id"]] = simdi
                self.toplayici.tara(lambda: GLib.idle_add(self.yenile_hemen))
        return True


def main():
    GLib.set_application_name("CarotOS Widget")
    return Uygulama().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
