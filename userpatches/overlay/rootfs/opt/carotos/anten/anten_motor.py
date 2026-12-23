# -*- coding: utf-8 -*-
"""Carot Anten motoru: ayrilmis USB Wi-Fi kartini (Ralink RT3070, 148f:3070) bulur, durumunu okur, kipini degistirir.

Kart adiyla degil USB kimligiyle bulunur; baska hicbir ag arayuzune komut gonderilmez.
  Standart Mod  managed kip, arayuz kapali. NetworkManager karta dokunmaz
                (/etc/NetworkManager/conf.d/carotos-anten.conf), yani internet icin kullanilmaz.
  Saldiri Modu  monitor kipi, arayuz acik. rt2800usb surucusu bu kipte paket enjeksiyonuna izin verir.
Yeniden baslatinca ya da kart cikarilip takilinca cekirdek karti Standart Mod'da acar.

Okuma (durum, digerleri) yetki istemez, yalnizca /sys'e bakar. gecir() root ister.
GTK gerektirmez; yalnizca standart kutuphane.
"""
import os
import subprocess
import time

USB_KIMLIK = ("148f", "3070")
TERCIH_AD = "wlan_monitor"                 # etc/udev/rules.d/70-carotos-wifi-ad.rules
TIP_YONETILEN, TIP_MONITOR = 1, 803        # ARPHRD_ETHER, ARPHRD_IEEE80211_RADIOTAP
IFF_UP = 0x1
DIZINLER = ("/usr/sbin", "/usr/bin", "/sbin", "/bin")
ORTAM = {"PATH": ":".join(DIZINLER), "LC_ALL": "C"}


class AntenHatasi(Exception):
    def __init__(self, kod, ayrinti=""):
        super().__init__(kod)
        self.kod, self.ayrinti = kod, ayrinti


def _oku(yol):
    try:
        with open(yol, encoding="ascii", errors="replace") as f:
            return f.read(256).strip()
    except OSError:
        return ""


def _ag(kok):
    return os.path.join(kok or "/", "sys/class/net")


def _arayuzler(kok):
    try:
        return sorted(os.listdir(_ag(kok)))
    except OSError:
        return []


def _usb_kimligi(ad, kok):
    """Arayuzun bagli oldugu USB aygitinin (idVendor, idProduct) kimligi; USB degilse ("", "")."""
    arayuz = os.path.realpath(os.path.join(_ag(kok), ad, "device"))     # .../1-1/1-1:1.0
    aygit = os.path.dirname(arayuz)
    return (_oku(os.path.join(aygit, "idVendor")).lower(), _oku(os.path.join(aygit, "idProduct")).lower())


def kart_bul(kok=""):
    """Ayrilmis kartin arayuz adi ya da None. Birden cok varsa udev'in verdigi ad onceliklidir."""
    adaylar = [a for a in _arayuzler(kok) if _usb_kimligi(a, kok) == USB_KIMLIK]
    if TERCIH_AD in adaylar:
        return TERCIH_AD
    return adaylar[0] if adaylar else None


def _sayi(metin, taban=10):
    try:
        return int(metin, taban)
    except ValueError:
        return 0


def durum(kok=""):
    """{"takili": False} ya da kartin bilgileri. mod: "standart" | "saldiri" | "diger"."""
    ad = kart_bul(kok)
    if ad is None:
        return {"takili": False}
    yol = os.path.join(_ag(kok), ad)
    tip = _sayi(_oku(os.path.join(yol, "type")))
    acik = bool(_sayi(_oku(os.path.join(yol, "flags")) or "0", 0) & IFF_UP)
    surucu = os.path.join(yol, "device/driver")
    if tip == TIP_MONITOR and acik:
        mod = "saldiri"
    elif tip == TIP_YONETILEN and not acik:
        mod = "standart"
    else:
        mod = "diger"                      # baska bir arac karti yari yolda birakmis olabilir
    return {"takili": True, "ad": ad, "mod": mod, "monitor": tip == TIP_MONITOR, "acik": acik,
            "usb": ":".join(USB_KIMLIK), "mac": _oku(os.path.join(yol, "address")),
            "surucu": os.path.basename(os.path.realpath(surucu)) if os.path.exists(surucu) else ""}


def digerleri(kok=""):
    """Dokunulmayan fiziksel ag arayuzleri: [{"ad", "kablosuz", "bagli"}]."""
    kart, sonuc = kart_bul(kok), []
    for ad in _arayuzler(kok):
        yol = os.path.join(_ag(kok), ad)
        if ad == kart or not os.path.exists(os.path.join(yol, "device")):
            continue                       # lo, kopru ve sanal arayuzler
        if _usb_kimligi(ad, kok) == USB_KIMLIK:
            continue
        sonuc.append({"ad": ad, "kablosuz": os.path.exists(os.path.join(yol, "phy80211")),
                      "bagli": _oku(os.path.join(yol, "operstate")) == "up"})
    return sonuc


def _calistir(komut):
    try:
        p = subprocess.run(komut, env=ORTAM, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError) as h:
        return 1, str(h)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip()[-300:]


def _program(ad):
    for d in DIZINLER:
        yol = os.path.join(d, ad)
        if os.path.isfile(yol) and os.access(yol, os.X_OK):
            return yol
    raise AntenHatasi("arac_yok", ad)


def _rfkill_ac(ad, kok):
    """Yalnizca bu kartin yazilim kilidini kaldirir; diger kartlarin ve Bluetooth'un kilidine dokunmaz."""
    phy = os.path.join(_ag(kok), ad, "phy80211")
    try:
        kilitler = [k for k in os.listdir(phy) if k.startswith("rfkill")]
    except OSError:
        return
    for k in kilitler:
        yol = os.path.join(phy, k, "soft")
        if _oku(yol) == "1":
            try:
                with open(yol, "w", encoding="ascii") as f:
                    f.write("0")
            except OSError as h:
                raise AntenHatasi("rfkill", str(h))


def gecir(mod, kok="", calistir=None):
    """Karti istenen moda alir, sonucu /sys'ten dogrular ve durum() doner. Olmazsa Standart Mod'a dondurur."""
    if mod not in ("standart", "saldiri"):
        raise ValueError(mod)
    calistir = calistir or _calistir
    ad = kart_bul(kok)
    if ad is None:
        raise AntenHatasi("kart_yok")
    ip, iw = _program("ip"), _program("iw")
    kapat = [ip, "link", "set", "dev", ad, "down"]
    yonetilen = [iw, "dev", ad, "set", "type", "managed"]

    def uygula(komutlar):
        for k in komutlar:
            kod, cikti = calistir(k)
            if kod != 0:
                raise AntenHatasi("komut", "%s: %s" % (" ".join(k[1:]), cikti))

    if mod == "standart":
        uygula([kapat, yonetilen])
    else:
        try:
            _rfkill_ac(ad, kok)
            uygula([kapat, [iw, "dev", ad, "set", "type", "monitor"], [ip, "link", "set", "dev", ad, "up"]])
        except AntenHatasi:
            calistir(kapat)
            calistir(yonetilen)
            raise
    for _ in range(10):
        d = durum(kok)
        if d.get("mod") == mod:
            return d
        time.sleep(0.2)
    if mod == "saldiri":
        calistir(kapat)
        calistir(yonetilen)
    raise AntenHatasi("dogrulama", d.get("mod", "kart_yok"))
