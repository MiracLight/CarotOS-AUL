#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""IceWM baslat menusu ve hizli baslatma ipuclari: secilen dilde.

IceWM menu dosyasinda ceviri destegi yoktur. Sistem dosyalari (/etc/X11/icewm/{menu,toolbar}) Turkcedir; bu betik
baska bir dil seciliyse onlardan kullanicinin ~/.config/icewm dizinine cevrilmis bir kopya yazar. IceWM kullanici
dosyasini one alir ama hangi dosyayi okuyacagini acilista secer: degisiklikten sonra "icesh restart" gerekir
(pencereler kapanmaz).

 - Dil: Karsilama Sihirbazi'ndaki secim > sistem dili. Turkcede kopya silinir, sistem dosyasi gecerli olur.
 - Kopyanin ilk satirinda IMZA vardir. Imzasiz dosya kullanicinindir: dokunulmaz.
 - Kalici surec degildir: oturum acilisinda (carotos-oturum, X'ten once) ve sihirbaz dili uygulayinca calisir.

Kullanim: menu_dili.py [dil]
"""
import json
import os
import re
import sys

_BURASI = os.path.dirname(os.path.abspath(__file__))
if _BURASI not in sys.path:
    sys.path.insert(0, _BURASI)          # "python3 -I" betigin dizinini eklemez

import dil as _dil  # noqa: E402

SISTEM = os.environ.get("CAROTOS_ICEWM_SISTEM", "/etc/X11/icewm")
IMZA = "# CarotOS-DIL: "
DOSYALAR = ("menu", "toolbar")


def T(tr, en):
    return {"tr": tr, "en": en}


# Menude gecen her ad burada olmali (customize-image.sh denetler). Ozel adlar AYNI'dadir.
ADLAR = {m["tr"]: m for m in (
    T("Carot Merkezi", "Carot Hub"),
    T("Dosyalar", "Files"),
    T("CarotOS Uygulamaları", "CarotOS Apps"),
    T("Güvenlik Paneli", "Security Panel"),
    T("Sistem Sağlığı", "System Health"),
    T("Carot Anten", "Carot Antenna"),
    T("USB Denetimi", "USB Check"),
    T("Mağaza", "Store"),
    T("Kurtarma", "Recovery"),
    T("Paket Yükleyici", "Package Installer"),
    T("Poligon (Öğrenci)", "Poligon (Student)"),
    T("Poligon (Öğretmen)", "Poligon (Teacher)"),
    T("Karşılama Sihirbazı", "Welcome Wizard"),
    T("Ayarlar", "Settings"),
    T("Görünüm ve Kişiselleştirme", "Appearance and Personalization"),
    T("Panel Ayarları", "Panel Settings"),
    T("Masaüstü Widget'ları", "Desktop Widgets"),
    T("Ağ Bağlantıları", "Network Connections"),
    T("Ağ Bağlantılarını Düzenle", "Edit Network Connections"),
    T("Ses Düzeyi", "Volume"),
    T("Sertifika Ekle (MEB)", "Add Certificate (MEB)"),
    T("Sistem Bilgisi", "System info"),
    T("Diğer Uygulamalar", "Other Applications"),
    T("Güç", "Power"),
    T("Ekranı Kilitle", "Lock Screen"),
    T("Oturumu Kapat", "Log out"),
    T("Yeniden Başlat", "Restart"),
    T("Kapat", "Shut Down"),
    T("Terminal", "Terminal"),
)}
AYNI = {"Firefox", "Carotene", "CarotPot", "Filenor", "Former", "GSD", "Bluetooth"}

_SATIR = re.compile(r'^(\s*(?:prog|runonce|restart|menu|menufile|menuprog|menuprogreload)\s+)"([^"]*)"')


def _ayar_dizini():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


def icewm_dizini():
    return os.environ.get("ICEWM_PRIVCFG") or os.path.join(_ayar_dizini(), "icewm")


def secili_dil():
    try:
        with open(os.path.join(_ayar_dizini(), "carotos-welcome", "settings.json"), encoding="utf-8") as f:
            kod = json.load(f).get("lang")
    except (OSError, ValueError, AttributeError):
        kod = None
    return _dil.gecerli(kod) if isinstance(kod, str) and kod else _dil.varsayilan_dil()


# IceWM (Xft) Hintce harfleri birlestirmez: unsuzden sonra yazilip once gorunen "i" isareti yanlis yerde cizilir.
# Yalniz bu gosterim kopyasinda gorundugu sirayla yazilir.
_HINTCE_I = re.compile("([\u0915-\u0939\u0958-\u095f]\u093c?)\u093f")


def _goster(metin, kod):
    return _HINTCE_I.sub("\u093f\\1", metin) if kod == "hi" else metin


def cevir(icerik, kod):
    """Dosyadaki adlari cevirir. Bilinmeyen ad (yoneticinin ekledigi satir) oldugu gibi kalir."""
    def degistir(m):
        ad = ADLAR.get(m.group(2))
        return m.group(0) if ad is None else m.group(1) + '"' + _goster(_dil.metin(ad, kod), kod).replace('"', "'") + '"'
    return "".join(_SATIR.sub(degistir, s) for s in icerik.splitlines(keepends=True))


def bilinmeyenler(icerik):
    """Cevirisi tanimlanmamis adlar (derleme denetimi)."""
    return [m.group(2) for m in map(_SATIR.match, icerik.splitlines())
            if m and m.group(2) not in ADLAR and m.group(2) not in AYNI]


def _oku(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            return f.read()
    except (OSError, ValueError):
        return None


def uygula(kod=None):
    """Kullanici kopyalarini gunceller; degisen dosya adlarini dondurur."""
    kod = _dil.gecerli(kod) if kod else secili_dil()
    dizin, degisen = icewm_dizini(), []
    for ad in DOSYALAR:
        yol = os.path.join(dizin, ad)
        eski = _oku(yol)
        if os.path.lexists(yol) and (eski is None or not eski.startswith(IMZA)):
            continue                                  # kullanicinin kendi dosyasi
        if kod == "tr":
            if eski is not None:
                os.unlink(yol)
                degisen.append(ad)
            continue
        sistem = _oku(os.path.join(SISTEM, ad))
        if sistem is None:
            continue
        yeni = (IMZA + kod + " (otomatik uretilir; kendi menunuz icin bu satiri silin)\n") + cevir(sistem, kod)
        if yeni == eski:
            continue
        os.makedirs(dizin, exist_ok=True)
        gecici = yol + ".yeni"
        with open(gecici, "w", encoding="utf-8", newline="\n") as f:
            f.write(yeni)
        os.replace(gecici, yol)
        degisen.append(ad)
    return degisen


if __name__ == "__main__":
    try:
        uygula(sys.argv[1] if len(sys.argv) > 1 else None)
    except OSError as e:
        print("menu_dili:", e, file=sys.stderr)
        sys.exit(1)
