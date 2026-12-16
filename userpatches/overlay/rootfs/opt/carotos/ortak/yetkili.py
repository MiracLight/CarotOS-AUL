# -*- coding: utf-8 -*-
"""CarotOS ortak -- yetkiyle (pkexec/sudo) calistirilacak programlarin yolunu bulma.

NEDEN: pkexec'e ya da sudo'ya verilen program adi kullanicinin PATH'inden cozulurse, kullanici
hesabinda calisan bir yazilim ~/.local/bin gibi bir dizine ayni adli bir dosya birakip kullanicinin
bir sonraki parola girisini root yetkisine cevirebilir (Debian'in ~/.profile dosyasi ~/.local/bin'i
PATH'in BASINA ekler). Parola penceresi yolu gosterse de yeni baslayan biri bunu fark etmez.

Bu yuzden root olarak calisacak HER program yalnizca asagidaki, yalnizca root'un yazabildigi sistem
dizinlerinde aranir. Uygulamalar `shutil.which(ad)` yerine `sistem_yolu(ad)` kullanir.

GTK gerektirmez; yalnizca standart kutuphane.
"""
from __future__ import annotations

import os
import re

# Yalnizca root'un yazabildigi dizinler. /usr/local BILEREK yok: Debian'da /usr/local 'staff' grubuna
# yazilabilir; CarotOS'un kendi yetkili betikleri (/usr/local/sbin/carotos-*) tam yoluyla cagrilir.
SISTEM_DIZINLERI = ("/usr/sbin", "/usr/bin", "/sbin", "/bin")
# pkexec/sudo ile calisan komutlara verilecek ortam: sabit PATH, ceviriden bagimsiz cikti
SISTEM_PATH = os.pathsep.join(SISTEM_DIZINLERI)
_PROGRAM_ADI = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}\Z")


def sistem_yolu(ad, dizinler=SISTEM_DIZINLERI):
    """Program adinin sistem dizinlerindeki tam yolunu doner; yoksa None.

    `ad` duz bir program adi olmalidir (yol ayirici, bosluk, '-' ile baslayan ad kabul edilmez);
    aksi halde None. PATH ortam degiskenine HIC bakilmaz."""
    if not isinstance(ad, str) or not _PROGRAM_ADI.match(ad):
        return None
    for dizin in dizinler:
        yol = os.path.join(dizin, ad)
        if os.path.isfile(yol) and os.access(yol, os.X_OK):
            if ad == "pkexec":
                yetki_ajani_hazirla()
            return yol
    return None


def _ajan_calisiyor(uid):
    """Bu kullanicinin lxpolkit sureci var mi? (/proc taramasi; pgrep'e bagimli degil)"""
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            if os.stat("/proc/" + p).st_uid != uid:
                continue
            with open("/proc/%s/comm" % p, encoding="utf-8", errors="replace") as f:
                if f.read().strip() == "lxpolkit":
                    return True
        except OSError:
            continue
    return False


def yetki_ajani_hazirla(bekle=3.0):
    """Grafik oturumda polkit yetki ajani (parola penceresi) yoksa baslatir.

    NEDEN (2026-12-15, kartta yakalandi): RAM icin lxpolkit oturumla baslamaz; /usr/local/bin/pkexec
    sarmalayicisi ilk ihtiyacta baslatiyordu. Ama CarotOS uygulamalari guvenlik geregi gercek pkexec'i
    TAM YOLUYLA (/usr/bin/pkexec) cagirdigi icin sarmalayici hic devreye girmiyor, pkexec ajan
    bulamayinca "textual authentication agent ... /dev/tty" hatasiyla dusuyordu (Magaza kurulumu).
    Ajan burada, pkexec yolu istendigi anda baslatilir. Yetki yukseltmez: parolayi polkit sorar."""
    if os.geteuid() == 0 or not os.environ.get("DISPLAY"):
        return False
    uid = os.getuid()
    if _ajan_calisiyor(uid):
        return True
    ajan = sistem_yolu("lxpolkit")
    if ajan is None:
        return False
    import subprocess
    import time
    ortam = dict(os.environ)
    ortam.update({"NO_AT_BRIDGE": "1", "GIO_USE_VFS": "local"})
    try:
        subprocess.Popen([ajan], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, env=ortam, start_new_session=True,
                         close_fds=True)
    except OSError:
        return False
    son = time.monotonic() + bekle
    while time.monotonic() < son:
        if _ajan_calisiyor(uid):
            time.sleep(0.8)          # ajanin polkit'e kaydolmasi icin
            return True
        time.sleep(0.1)
    return False


def temiz_ortam(ek=None):
    """Alt surec icin ortam: PATH yalnizca sistem dizinleri, cikti dili sabit (LC_ALL=C).

    Komut ciktisini ayristiran her cagri bunu kullanmalidir: sistem Turkce yerelde calisir ve
    cevrilmis cikti ('active' yerine 'etkin' gibi) ayristirmayi sessizce bozar."""
    ortam = dict(os.environ)
    ortam.update({"PATH": SISTEM_PATH, "LC_ALL": "C", "LANGUAGE": "C"})
    if ek:
        ortam.update(ek)
    return ortam
