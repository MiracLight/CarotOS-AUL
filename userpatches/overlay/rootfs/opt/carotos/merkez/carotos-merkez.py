#!/usr/bin/python3 -I
# -*- coding: utf-8 -*-
"""Carot Merkezi: tum CarotOS uygulamalarini tek pencerede listeler (yanpanel'in istege bagli surumu).

Upstream "yanpanel" ekranin sol kenarinda surekli calisan bir panel idi; <=250 MB RAM butcesi icin
burada kalici surec yok: pencere istendiginde acilir, kapaninca surec tamamen sonlanir.

  - /usr/share/applications altindaki carotos-*.desktop dosyalarini okur (NoDisplay/Hidden haric),
    eksik olan dosya sessizce atlanir. Ad/Aciklama/Simge .desktop'tan, Name[tr] vb. yerele gore.
  - Gruplar: Baslangic, Guvenlik, Ogrenme, Araclar (+ taninmayanlar "Diger").
  - Tikla / Enter ile uygulamayi baslatir (Gio.DesktopAppInfo); pencere acik kalir.
  - Klavye: yazmaya baslayinca arama kutusu dolar, oklar/Tab ile gezilir, Esc kapatir.

Kullanim:  carotos-merkez.py            pencereyi acar
           carotos-merkez.py --liste    gruplari ve uygulamalari yazar (GTK acmaz)
           (--dizin <klasor>: yalniz testler icin baska bir applications klasoru)
"""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "ortak"))

import dil  # noqa: E402

UYGULAMALAR = "/usr/share/applications"
KENDI = "carotos-merkez.desktop"
_AD = re.compile(r"carotos-[A-Za-z0-9._-]+\.desktop\Z")
# (grup anahtari, {dil: baslik}, dosya adlari) - sira gosterim sirasidir
GRUPLAR = (
    ("baslangic", {"tr": "Başlangıç", "en": "Getting started"},
     ("carotos-welcome.desktop", "carotos-magaza.desktop", "carotos-paket.desktop")),
    ("guvenlik", {"tr": "Koruma ve denetim", "en": "Protection and audit"},
     ("carotos-security-panel.desktop", "carotos-health.desktop", "carotos-usb-check.desktop",
      "carotos-carotene.desktop", "carotos-carotpot.desktop", "carotos-anten.desktop",
      "carotos-kurtarma.desktop")),
    ("ogrenme", {"tr": "Öğrenme", "en": "Learning"},
     ("carotos-former.desktop", "carotos-gsd.desktop", "carotos-poligon-ogrenci.desktop",
      "carotos-poligon-ogretmen.desktop")),
    ("araclar", {"tr": "Araçlar", "en": "Tools"},
     ("carotos-filenor.desktop", "carotos-sertifika-ekle.desktop")),
)
DIGER = {"tr": "Diğer", "en": "Other"}
METIN = {
    "baslik": {"tr": "Carot Merkezi", "en": "Carot Hub"},
    "ara": {"tr": "Uygulama ara...", "en": "Search apps..."},
    "bos": {"tr": "Eşleşen uygulama yok.", "en": "No matching apps."},
    "yok": {"tr": "Kurulu CarotOS uygulaması bulunamadı.", "en": "No CarotOS apps found."},
}


def dil_kodu():
    """Sistem dilinin kodu (ortak/dil.py: etkin 11 dilden biri, yoksa 'en')."""
    return dil.varsayilan_dil()


def _yerel_adaylar(lang_ortam=None):
    """Locale degerinden anahtar adaylari: tr_TR.UTF-8 -> tr_TR, tr."""
    v = lang_ortam
    if v is None:
        v = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    v = v.split(".")[0].split("@")[0]
    if not v or v in ("C", "POSIX"):
        return []
    adaylar = [v]
    if "_" in v:
        adaylar.append(v.split("_")[0])
    return adaylar


def desktop_oku(yol, lang_ortam=None):
    """.desktop [Desktop Entry] -> {ad, aciklama, simge, exec, anahtar} ya da None (gizli/gecersiz)."""
    try:
        with open(yol, encoding="utf-8", errors="replace") as f:
            metin = f.read(65536)
    except OSError:
        return None
    alanlar = {}
    icerde = False
    for satir in metin.splitlines():
        satir = satir.strip()
        if satir.startswith("["):
            icerde = satir == "[Desktop Entry]"
            continue
        if icerde and "=" in satir and not satir.startswith("#"):
            k, _, v = satir.partition("=")
            alanlar.setdefault(k.strip(), v.strip())
    if alanlar.get("Type") != "Application":
        return None
    if alanlar.get("NoDisplay", "").lower() == "true" or alanlar.get("Hidden", "").lower() == "true":
        return None
    adaylar = _yerel_adaylar(lang_ortam)

    def yerel(anahtar):
        for a in adaylar:
            v = alanlar.get("%s[%s]" % (anahtar, a))
            if v:
                return v
        return alanlar.get(anahtar, "")
    ad = yerel("Name")
    if not ad:
        return None
    return {"dosya": os.path.basename(yol), "yol": yol, "ad": ad, "aciklama": yerel("Comment"),
            "simge": alanlar.get("Icon", ""), "exec": alanlar.get("Exec", ""),
            "arama": " ".join((ad, yerel("Comment"), alanlar.get("Name", ""), yerel("Keywords"),
                               alanlar.get("Keywords", ""))).lower()}


def girdileri_bul(dizin=UYGULAMALAR, lang_ortam=None):
    """[(grup_anahtari, grup_basligi_sozlugu, [girdi, ...]), ...]; bos gruplar atlanir."""
    try:
        adlar = [a for a in os.listdir(dizin) if _AD.match(a) and a != KENDI]
    except OSError:
        return []
    girdiler = {}
    for a in adlar:
        g = desktop_oku(os.path.join(dizin, a), lang_ortam)
        if g is not None:
            girdiler[a] = g
    sonuc, kullanilan = [], set()
    for anahtar, basliklar, dosyalar in GRUPLAR:
        liste = [girdiler[d] for d in dosyalar if d in girdiler]
        kullanilan.update(dosyalar)
        if liste:
            sonuc.append((anahtar, basliklar, liste))
    kalan = [girdiler[d] for d in sorted(girdiler) if d not in kullanilan]
    if kalan:
        sonuc.append(("diger", DIGER, kalan))
    return sonuc


CSS = """
window.merkez { background-color: #0a1630; color: #e8eefc; }
.merkez .ust { background-color: #0e1d3d; border-bottom: 1px solid #1f3566; padding: 14px 18px; }
.merkez .baslik { font-size: 17px; font-weight: 700; color: #ffffff; }
.merkez .alt-baslik { font-size: 11px; color: #8ea6d4; }
.merkez entry.ara { background-color: #0a1630; color: #ffffff; border: 1px solid #27457f;
                    border-radius: 8px; padding: 5px 10px; min-width: 260px; box-shadow: none; }
.merkez entry.ara:focus { border-color: #5196d6; }
.merkez .yan { background-color: #0c1a37; border-right: 1px solid #1a2e5a; padding: 10px 8px; }
.merkez .yan row { border-radius: 8px; padding: 8px 12px; margin: 1px 0; color: #b9c8e8; background: transparent; }
.merkez .yan row:hover { background-color: #132650; }
.merkez .yan row:selected { background-color: #1b3a78; color: #ffffff; }
.merkez .yan .sayi { color: #6f87b8; font-size: 11px; }
.merkez .yan row:selected .sayi { color: #cfe0ff; }
.merkez .grup { color: #8ea6d4; font-size: 11px; font-weight: 700; letter-spacing: 1px; margin: 14px 4px 6px 4px; }
.merkez flowboxchild { padding: 0; margin: 0; border-radius: 10px; }
.merkez .kart { background-color: #10214a; border: 1px solid #1b3263; border-radius: 10px; padding: 12px; }
.merkez flowboxchild:hover .kart { background-color: #15295a; border-color: #3a64b0; }
.merkez flowboxchild:focus .kart { border-color: #ff8c2b; }
.merkez .kart-ad { font-weight: 700; color: #ffffff; font-size: 13px; }
.merkez .kart-ac { color: #9fb2d8; font-size: 11px; }
.merkez .alt { background-color: #0c1a37; border-top: 1px solid #1a2e5a; padding: 6px 18px; color: #6f87b8; font-size: 11px; }
.merkez .bos { color: #8ea6d4; font-size: 13px; }
.merkez scrollbar slider { background-color: #27457f; border-radius: 6px; min-width: 6px; }
"""

YARDIM = {"tr": "Enter: aç   ·   Yazmaya başla: ara   ·   Esc: temizle / kapat",
          "en": "Enter: open   ·   Start typing: search   ·   Esc: clear / close"}
TUMU = {"tr": "Tüm uygulamalar", "en": "All apps"}
ADET = {"tr": "%d uygulama", "en": "%d apps"}


def main(argv):
    dizin = UYGULAMALAR
    if "--dizin" in argv[1:]:
        i = argv.index("--dizin")
        dizin = argv[i + 1] if i + 1 < len(argv) else dizin
    gruplar = girdileri_bul(dizin)
    kod = dil_kodu()

    def c(sozluk):
        return dil.metin(sozluk, kod)
    if "--liste" in argv[1:]:
        for _a, basliklar, liste in gruplar:
            print("[%s]" % c(basliklar))
            for g in liste:
                print("  %s | %s | %s | %s" % (g["dosya"], g["ad"], g["aciklama"], g["simge"]))
        return 0

    os.environ.setdefault("NO_AT_BRIDGE", "1")
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango

    t = {k: c(v) for k, v in METIN.items()}
    saglayici = Gtk.CssProvider()
    saglayici.load_from_data(CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), saglayici,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    pencere = Gtk.Window(title=t["baslik"])
    pencere.get_style_context().add_class("merkez")
    pencere.set_default_size(940, 620)
    pencere.set_position(Gtk.WindowPosition.CENTER)
    pencere.set_icon_name("carotos-merkez")
    pencere.connect("destroy", Gtk.main_quit)
    kok = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    pencere.add(kok)

    # --- ust serit: logo + baslik + arama
    ust = Gtk.Box(spacing=12)
    ust.get_style_context().add_class("ust")
    logo = Gtk.Image.new_from_icon_name("carotos-merkez", Gtk.IconSize.DIALOG)
    logo.set_pixel_size(40)
    ust.pack_start(logo, False, False, 0)
    bt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    bt.set_valign(Gtk.Align.CENTER)
    lb = Gtk.Label(label=t["baslik"], xalign=0)
    lb.get_style_context().add_class("baslik")
    toplam = sum(len(l) for _a, _b, l in gruplar)
    la = Gtk.Label(label=c(ADET) % toplam, xalign=0)
    la.get_style_context().add_class("alt-baslik")
    bt.pack_start(lb, False, False, 0)
    bt.pack_start(la, False, False, 0)
    ust.pack_start(bt, False, False, 0)
    arama = Gtk.SearchEntry()
    arama.get_style_context().add_class("ara")
    arama.set_placeholder_text(t["ara"])
    arama.set_valign(Gtk.Align.CENTER)
    ust.pack_end(arama, False, False, 0)
    kok.pack_start(ust, False, False, 0)

    # --- govde: sol kategori listesi + sag kartlar
    govde_k = Gtk.Box()
    kok.pack_start(govde_k, True, True, 0)
    yan = Gtk.ListBox()
    yan.get_style_context().add_class("yan")
    yan.set_selection_mode(Gtk.SelectionMode.SINGLE)
    yan.set_size_request(210, -1)
    govde_k.pack_start(yan, False, False, 0)

    def yan_satir(baslik, sayi, anahtar):
        r = Gtk.ListBoxRow()
        r.anahtar = anahtar
        b = Gtk.Box(spacing=8)
        b.pack_start(Gtk.Label(label=baslik, xalign=0), True, True, 0)
        s = Gtk.Label(label=str(sayi))
        s.get_style_context().add_class("sayi")
        b.pack_end(s, False, False, 0)
        r.add(b)
        yan.add(r)
        return r
    ilk = yan_satir(c(TUMU), toplam, None)
    for anahtar, basliklar, liste in gruplar:
        yan_satir(c(basliklar), len(liste), anahtar)

    kaydirici = Gtk.ScrolledWindow()
    kaydirici.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    govde_k.pack_start(kaydirici, True, True, 0)
    sag = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    sag.set_margin_start(18); sag.set_margin_end(18); sag.set_margin_bottom(18)
    kaydirici.add(sag)

    def baslat(girdi):
        try:
            bilgi = Gio.DesktopAppInfo.new_from_filename(girdi["yol"])
            if bilgi is not None:
                bilgi.launch([], Gdk.Display.get_default().get_app_launch_context())
        except (GLib.Error, TypeError):
            pass

    bolumler = []          # (anahtar, baslik_etiketi, flowbox, [(cocuk, girdi)])
    for anahtar, basliklar, liste in gruplar:
        baslik = Gtk.Label(label=c(basliklar).upper(), xalign=0)
        baslik.get_style_context().add_class("grup")
        sag.pack_start(baslik, False, False, 0)
        fb = Gtk.FlowBox()
        fb.set_selection_mode(Gtk.SelectionMode.NONE)
        fb.set_homogeneous(True)
        fb.set_column_spacing(10)
        fb.set_row_spacing(10)
        fb.set_min_children_per_line(1)
        fb.set_max_children_per_line(3)
        fb.set_activate_on_single_click(True)
        sag.pack_start(fb, False, False, 0)
        cocuklar = []
        for g in liste:
            g["arama"] += " " + " ".join(basliklar.values()).lower()
            kart = Gtk.Box(spacing=12)
            kart.get_style_context().add_class("kart")
            try:
                bilgi = Gio.DesktopAppInfo.new_from_filename(g["yol"])
            except TypeError:
                bilgi = None
            gicon = bilgi.get_icon() if bilgi is not None else None
            resim = Gtk.Image.new_from_gicon(gicon or Gio.ThemedIcon.new("application-x-executable"),
                                             Gtk.IconSize.DIALOG)
            resim.set_pixel_size(48)
            resim.set_valign(Gtk.Align.START)
            kart.pack_start(resim, False, False, 0)
            yazi = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            ad = Gtk.Label(label=g["ad"], xalign=0)
            ad.get_style_context().add_class("kart-ad")
            ad.set_ellipsize(Pango.EllipsizeMode.END)
            ac = Gtk.Label(label=g["aciklama"], xalign=0, yalign=0)
            ac.get_style_context().add_class("kart-ac")
            ac.set_line_wrap(True)
            ac.set_lines(2)
            ac.set_ellipsize(Pango.EllipsizeMode.END)
            ac.set_max_width_chars(28)
            yazi.pack_start(ad, False, False, 0)
            yazi.pack_start(ac, False, False, 0)
            kart.pack_start(yazi, True, True, 0)
            cocuk = Gtk.FlowBoxChild()
            cocuk.add(kart)
            cocuk.set_tooltip_text(g["aciklama"] or g["ad"])
            cocuk.girdi = g
            fb.add(cocuk)
            cocuklar.append((cocuk, g))
        fb.connect("child-activated", lambda _fb, c: baslat(c.girdi))
        bolumler.append((anahtar, baslik, fb, cocuklar))

    bos = Gtk.Label(label=t["bos"] if gruplar else t["yok"])
    bos.get_style_context().add_class("bos")
    sag.pack_start(bos, False, False, 40)

    alt = Gtk.Label(label=c(YARDIM), xalign=0)
    alt.get_style_context().add_class("alt")
    kok.pack_start(alt, False, False, 0)

    durum = {"kategori": None}

    def filtrele(*_):
        s = arama.get_text().strip().lower()
        hic = True
        for anahtar, baslik, fb, cocuklar in bolumler:
            kat_uygun = durum["kategori"] in (None, anahtar) or bool(s)
            say = 0
            for cocuk, g in cocuklar:
                gor = kat_uygun and (not s or s in g["arama"])
                cocuk.set_visible(gor)
                say += gor
            baslik.set_visible(say > 0)
            fb.set_visible(say > 0)
            hic = hic and say == 0
        bos.set_visible(hic)

    def kategori_secildi(_lb, satir):
        durum["kategori"] = getattr(satir, "anahtar", None) if satir is not None else None
        filtrele()
        kaydirici.get_vadjustment().set_value(0)
    yan.connect("row-selected", kategori_secildi)
    arama.connect("search-changed", filtrele)
    arama.connect("activate", lambda *_: _ilk_baslat())

    def _ilk_baslat():
        for _k, _b, _fb, cocuklar in bolumler:
            for cocuk, g in cocuklar:
                if cocuk.get_visible():
                    baslat(g)
                    return

    def tus(_w, olay):
        # GTK3'te SearchEntry.set_key_capture_widget YOK (GTK4); 2026-12-15 kartta pencere bu yuzden
        # hic acilmiyordu. Yazilan harfler handle_event ile arama kutusuna yonlendirilir.
        if olay.keyval == Gdk.KEY_Escape:
            if arama.get_text():
                arama.set_text("")
            else:
                pencere.destroy()
            return True
        if not arama.has_focus() and arama.handle_event(olay):
            arama.grab_focus_without_selecting()
            return True
        return False
    pencere.connect("key-press-event", tus)
    pencere.show_all()
    bos.hide()
    yan.select_row(ilk)
    if "--dene" in argv[1:]:                    # yalniz testler icin
        GLib.timeout_add(1500, Gtk.main_quit)
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
