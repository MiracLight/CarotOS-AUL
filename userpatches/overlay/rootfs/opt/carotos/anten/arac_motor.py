# -*- coding: utf-8 -*-
"""Carot Anten saldiri araclari motoru (GTK'siz, yalniz standart kutuphane).

Carot Anten'in Saldiri Modu altinda, ayrilmis monitor kartiyla (wlan_monitor)
kullanilan kablosuz guvenlik araclarini listeler.

Bu modul kendisi SALDIRI YAPMAZ ve saldiri komutu KURMAZ. Yalnizca:
  - araclarin kurulu olup olmadigini bulur (sistem dizinlerinde ikili dosya arar),
  - kurulu degilse hangi Magaza paketinden kurulacagini soyler,
  - kurulu terminal emulatorunun yolunu verir.
Araci kendi arayuzunde acma ve yetki (root) isi arayuz katmanina + polkit'e birakilir;
mod gecisini (managed -> monitor) Carot Anten'in kendi kapisi (anten_motor.gecir) yapar.

Metin/ceviri burada TUTULMAZ: her aracin ne/ne zaman/yasal aciklamasi arayuz
dosyasindaki METIN sozlugunde (arac_<anahtar>_*) durur, boylece ceviri denetleyici gorur.
"""
import os

# Yalnizca root'un yazabildigi dizinler (yetkili.py ile ayni gerekce: kullanici PATH'ine guvenilmez).
SISTEM_DIZINLERI = ("/usr/sbin", "/usr/bin", "/sbin", "/bin")

# Terminal: imajda lxterminal var; x-terminal-emulator ona baglanir.
TERMINAL_ADAYLARI = ("x-terminal-emulator", "lxterminal", "xterm")

# Ayrilmis monitor kartinin arayuz adi (anten_motor ile ayni kaynak: 70-carotos-wifi-ad.rules).
ARAYUZ = "wlan_monitor"

# Arac katalogu. SALDIRI KOMUTU URETMEZ; her girdi yalnizca araci tanimlar.
#   anahtar : ic kimlik (ceviri anahtarlari bunun uzerine kurulur: arac_<anahtar>_ne ...)
#   ad      : gorunen ad (cogu arac icin her dilde ayni)
#   paket   : Magaza/Debian paket adi (None: paket yok -> GitHub'dan ya da gomulu)
#   ikili   : kurulu mu diye sistem dizinlerinde aranacak program adlari
#   kaynak  : "magaza" (paketle kurulur) | "github" (elle kurulur) | "gomulu" (CarotOS'un kendi araci)
#   monitor : kullanmak icin kart Saldiri Modu'nda (monitor) olmali mi
ARACLAR = (
    {"anahtar": "wifite",    "ad": "Wifite",      "paket": "wifite",
     "ikili": ("wifite",),                      "kaynak": "magaza", "monitor": True},
    {"anahtar": "aircrack",  "ad": "Aircrack-ng", "paket": "aircrack-ng",
     "ikili": ("airodump-ng", "aircrack-ng"),   "kaynak": "magaza", "monitor": True},
    {"anahtar": "bettercap", "ad": "bettercap",   "paket": "bettercap",
     "ikili": ("bettercap",),                   "kaynak": "magaza", "monitor": True},
    {"anahtar": "airgeddon", "ad": "airgeddon",   "paket": None,
     "ikili": ("airgeddon",),                   "kaynak": "github", "monitor": True,
     "depo": "https://github.com/v1s1t0r1sh3r3/airgeddon.git", "surum": "v12.10",
     "yol": "/opt/airgeddon", "giris": "airgeddon.sh",
     # B secenegi: yalnizca DINLEME + cevrimdisi araclar. Evil-twin/WPS/deauth araclari
     # (hostapd, mdk4, reaver, bully, pixiewps, ettercap, beef, lighttpd) BILEREK yok.
     "bagimli": ("aircrack-ng", "hcxtools", "hcxdumptool", "hashcat", "john", "crunch", "tshark"),
     # Ayri "Saldiri araclarini da indir" dugmesi (ek onay). Calisma aninda apt'tan iner (imaja yuk yok).
     "saldiri_bagimli": ("reaver", "bully", "pixiewps", "hostapd", "dnsmasq", "lighttpd",
                         "mdk4", "ettercap-text-only", "kea-dhcp4-server"),
     "saldiri_ikili": ("reaver", "bully", "pixiewps", "hostapd", "mdk4", "ettercap")},
    {"anahtar": "fluxion",   "ad": "Fluxion",     "paket": None,
     "ikili": ("fluxion",),                     "kaynak": "github", "monitor": True,
     "depo": "https://github.com/FluxionNetwork/fluxion.git", "surum": "v6.39",
     "yol": "/opt/fluxion", "giris": "fluxion.sh"},
    {"anahtar": "gsd",       "ad": "GSD",         "paket": None,
     "ikili": (),                               "kaynak": "gomulu", "monitor": False},
    {"anahtar": "former",    "ad": "Former",      "paket": None,
     "ikili": (),                               "kaynak": "gomulu", "monitor": False},
)


def _sistemde(ad):
    """Program adi sistem dizinlerinde calistirilabilir olarak var mi -> tam yol ya da None."""
    if not ad or "/" in ad:
        return None
    for d in SISTEM_DIZINLERI:
        yol = os.path.join(d, ad)
        if os.path.isfile(yol) and os.access(yol, os.X_OK):
            return yol
    return None


def _github_kurulu(arac):
    """GitHub'dan kurulan arac yerinde mi: kurulum dizini + giris betigi var mi."""
    yol, giris = arac.get("yol"), arac.get("giris")
    if not yol or not giris:
        return False
    return os.path.isdir(yol) and os.path.isfile(os.path.join(yol, giris))


def kurulu(arac):
    """Arac kurulu mu? gomulu: her zaman; github: kurulum dizininde; digeri: sistem ikilisi."""
    kaynak = arac.get("kaynak")
    if kaynak == "gomulu":
        return True
    if kaynak == "github":
        return _github_kurulu(arac)
    return any(_sistemde(ad) for ad in arac.get("ikili", ()))


def calistirma_argv(arac):
    """Araci calistirmak icin argv (pkexec'siz) ya da None. github: 'bash <yol>/<giris>'
    (arac kendi menusuyle acilir); digeri: ilk bulunan sistem ikilisi."""
    if not kurulu(arac):
        return None
    if arac.get("kaynak") == "github":
        return ["bash", os.path.join(arac["yol"], arac["giris"])]
    for ad in arac.get("ikili", ()):
        y = _sistemde(ad)
        if y:
            return [y]
    return None


def kur_komutu(arac):
    """github araci icin kurulum komutu (root'ta calisir) ya da None. SALDIRI DEGIL:
    resmi depodan SABIT surume (--branch) sig kopya (--depth 1); kabuk yorumu yok (liste)."""
    if arac.get("kaynak") != "github" or not arac.get("depo") or not arac.get("surum"):
        return None
    return ["git", "clone", "--depth", "1", "--branch", arac["surum"],
            "--", arac["depo"], arac["yol"]]


def terminal_yolu():
    """Kurulu terminal emulatorunun tam yolu ya da None."""
    for ad in TERMINAL_ADAYLARI:
        yol = _sistemde(ad)
        if yol:
            return yol
    return None


def saldiri_kurulu(arac):
    """airgeddon icin saldiri (aktif) araclari kurulu mu: temsil eden ikililerin hepsi sistemde."""
    ik = arac.get("saldiri_ikili")
    return bool(ik) and all(_sistemde(a) for a in ik)


def durum():
    """Katalogu, her aracin kurulu olup olmadigi bilgisiyle birlikte doner (arayuz icin)."""
    return [dict(a, kurulu=kurulu(a), saldiri_kurulu=saldiri_kurulu(a)) for a in ARACLAR]


def arac_bul(anahtar):
    """Anahtara gore katalog girdisi ya da None."""
    for a in ARACLAR:
        if a["anahtar"] == anahtar:
            return a
    return None
