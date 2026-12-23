# -*- coding: utf-8 -*-
"""CarotOS AUL -- Hafif Mod / Konfor Modu ve servis tanimlari (tek dogruluk kaynagi).

Kullananlar: Karsilama Sihirbazi (Konfor Modu dugmesi), Magaza > Servisler, /usr/local/bin/carotos-mod.
GTK gerektirmez; yalnizca standart kutuphane + ortak/yetkili.py.

Modlar (~/.config/carotos/mod = hafif | konfor):
  Hafif Mod  (varsayilan): masaustu simgeleri (PCManFM) ve widget'lar KAPALI; arka plani icewmbg cizer.
  Konfor Modu            : masaustu simgeleri + duvar kagidi (PCManFM), widget'lar (yoksa 3 widget'lik
                           varsayilan duzen), kompozitor ve tepsi simgeleri ACIK.
  Kompozitor ve tepsi simgeleri iki modda da aciktir (kompozitor pencere surukleme kasmasini onler);
  yalnizca Servisler'den tek tek kapatilabilir. Hafif Mod bunlara dokunmaz.

Servis turleri:
  yerel  : kullanici oturumundaki surecler; bayrak/ayar dosyasi + sureci hemen baslat/durdur (yetki yok).
  sistem : imajda kurulu systemd birimleri; `pkexec systemctl enable|disable --now` (ya da start|stop).
  paket  : kurulmasi gereken paketler; kurulum Magaza'nin apt yoluyla (pkexec apt-get), sonra sistem gibi.

RAM degerleri yaklasiktir (MB). Kaynak her tanimin "ram_kaynak" alaninda: "olcum" = onizleme kabinda
(x86, Xvfb) /proc/PID/smaps_rollup Pss/Anon olcumu, "tahmin" = olculmedi, tipik deger.
"""
from __future__ import annotations

import json
import os
import re
import subprocess

try:                                    # /opt/carotos/ortak icinden ya da sys.path'e eklenerek yuklenir
    from yetkili import sistem_yolu, temiz_ortam
except ImportError:                     # pragma: no cover
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from yetkili import sistem_yolu, temiz_ortam

WIDGET_PROGRAM = "/opt/carotos/widget/carotos-widget.py"
KOMPOZITOR = "/usr/local/bin/carotos-kompozitor"
TEPSI_YARDIMCISI = "/usr/local/bin/carotos-panel-tepsi"
ICEWM_SYS_PREFOVERRIDE = "/etc/X11/icewm/prefoverride"
PCMANFM_PROFIL = "default"
MODLAR = ("hafif", "konfor")

# Konfor Modu'nda masaustune konan widget'lar (masaustunde hic widget yoksa). Sutun 99: widget sureci
# izgaraya sigdirirken en sag sutuna ceker (Izgara.sinirla); satirlar ust uste dizilir, cakisma olmaz.
VARSAYILAN_WIDGETLAR = (("saat", [99, 0, 3, 1]), ("sistem", [99, 1, 3, 2]), ("guvenlik", [99, 3, 3, 2]))


def T(tr, en):
    return {"tr": tr, "en": en}


# ---------------------------------------------------------------------------
# Servis tanimlari
# ---------------------------------------------------------------------------
# alanlar: kimlik, tur (yerel|sistem|paket), grup, ad, aciklama, ram (MB, yaklasik), ram_kaynak, ikon,
#          konfor (Konfor Modu acar), her_modda (iki modda da acik), not (istege bagli uyari),
#          birimler (systemd), kapat_ek (kapatirken ek birimler), yalniz_baslat (enable yok: start/stop),
#          paketler (kurulacaklar; ilki "kurulu mu" denetimi icin)
SERVISLER = [
    {
        "kimlik": "masaustu", "tur": "yerel", "grup": "oturum", "ikon": "ev", "konfor": True,
        "ad": T("Masaüstü simgeleri", "Desktop icons"),
        "aciklama": T("Masaüstünde dosyalar, çöp kutusu ve takılı USB bellekler (PCManFM). Kapalıyken duvar "
                      "kâğıdını pencere yöneticisi çizer; simge görünmez.",
                      "Files, trash and mounted USB drives on the desktop (PCManFM). When off, the window "
                      "manager draws the wallpaper; no icons are shown."),
        "ram": 35, "ram_kaynak": "olcum",
    },
    {
        "kimlik": "widget", "tur": "yerel", "grup": "oturum", "ikon": "pano", "konfor": True,
        "ad": T("Masaüstü widget'ları", "Desktop widgets"),
        "aciklama": T("Saat, sistem ve güvenlik durumu gibi canlı kartlar. Hiç widget yoksa hiçbir şey "
                      "çalışmaz. Hangi widget'ların görüneceğini Widget'lar bölümünden seçersin.",
                      "Live cards such as clock, system and security status. With no widgets nothing runs. "
                      "Choose which widgets appear in the Widgets section."),
        "ram": 40, "ram_kaynak": "olcum",
    },
    {
        "kimlik": "kompozitor", "tur": "yerel", "grup": "oturum", "ikon": "elmas", "konfor": True,
        "her_modda": True,
        "ad": T("Akıcı pencere hareketi (kompozitör)", "Smooth window movement (compositor)"),
        "aciklama": T("picom: pencere sürüklerken takılmayı ve iz kalmasını önler. Kasmayı önlediği için "
                      "Hafif Mod'da da açık kalır; yalnızca buradan kapatılabilir.",
                      "picom: prevents stutter and trails while dragging windows. Because it prevents lag it "
                      "stays on in Light Mode too; it can only be turned off here."),
        "ram": 30, "ram_kaynak": "olcum",
    },
    {
        "kimlik": "tepsi", "tur": "yerel", "grup": "oturum", "ikon": "ayar", "konfor": True,
        "her_modda": True,
        "ad": T("Tepsi simgeleri", "Tray icons"),
        "aciklama": T("Paneldeki ses, Bluetooth ve ağ simgeleri (tek süreç). İki modda da açıktır.",
                      "Volume, Bluetooth and network icons on the panel (one process). On in both modes."),
        "ram": 30, "ram_kaynak": "olcum",
    },
    {
        "kimlik": "ssh", "tur": "sistem", "grup": "sistem", "ikon": "anahtar",
        "birimler": ("ssh.service",), "kapat_ek": ("ssh.socket",),
        "ad": T("SSH sunucusu", "SSH server"),
        "aciklama": T("Bu karta ağdan uzaktan bağlanmayı sağlar. Kullanmıyorsan kapatmak saldırı yüzeyini "
                      "küçültür (güvenlik için önerilir).",
                      "Lets others connect to this board over the network. If you don't use it, turning it "
                      "off shrinks the attack surface (recommended for security)."),
        "not": T("Kart başka bir bilgisayardan SSH ile yönetiliyorsa kapatma: bağlantı bir daha kurulamaz.",
                 "Don't turn it off if the board is managed over SSH: new connections will be refused."),
        "ram": 3, "ram_kaynak": "olcum",
    },
    {
        "kimlik": "bluetooth", "tur": "sistem", "grup": "sistem", "ikon": "ag",
        "birimler": ("bluetooth.service",),
        "ad": T("Bluetooth hizmeti", "Bluetooth service"),
        "aciklama": T("Bluetooth klavye, fare ve kulaklık için gerekir. Bluetooth kullanmıyorsan "
                      "kapatabilirsin.",
                      "Needed for Bluetooth keyboards, mice and headphones. Turn it off if you don't use "
                      "Bluetooth."),
        "ram": 3, "ram_kaynak": "tahmin",
    },
    {
        "kimlik": "bluealsa", "tur": "sistem", "grup": "sistem", "ikon": "nota",
        "birimler": ("bluealsa.service",),
        "ad": T("Bluetooth kulaklık ve hoparlör sesi", "Bluetooth headphone and speaker audio"),
        "aciklama": T("Kulaklık ya da hoparlör bağlanınca ses kendiliğinden ona geçer, bağlantı kesilince eski "
                      "çıkışa döner. Yalnızca Bluetooth bağdaştırıcısı takılıyken çalışır.",
                      "When headphones or a speaker connect, sound moves to them automatically and returns to "
                      "the previous output when they disconnect. Runs only while a Bluetooth adapter is "
                      "plugged in."),
        "not": T("Yalnızca ses dinlemek içindir; kulaklığın mikrofonu kullanılamaz.",
                 "For listening only; the headset's microphone cannot be used."),
        "ram": 10, "ram_kaynak": "tahmin",
    },
    {
        "kimlik": "wifi", "tur": "sistem", "grup": "sistem", "ikon": "wifi",
        "birimler": ("wpa_supplicant.service",),
        "ad": T("Wi-Fi desteği", "Wi-Fi support"),
        "aciklama": T("Kablosuz ağlara bağlanmak için gerekir (wpa_supplicant). Orange Pi 5'te yerleşik "
                      "Wi-Fi yoktur; USB Wi-Fi kullanmıyorsan kapatabilirsin.",
                      "Needed to join wireless networks (wpa_supplicant). The Orange Pi 5 has no built-in "
                      "Wi-Fi; turn it off if you don't use a USB Wi-Fi adapter."),
        "not": T("Kapalıyken USB Wi-Fi bağdaştırıcısı da çalışmaz.",
                 "While off, USB Wi-Fi adapters won't work either."),
        "ram": 5, "ram_kaynak": "tahmin",
    },
    {
        "kimlik": "freshclam", "tur": "sistem", "grup": "sistem", "ikon": "kalkan",
        "birimler": ("clamav-freshclam.service",),
        "ad": T("ClamAV otomatik güncelleme", "ClamAV automatic updates"),
        "aciklama": T("Virüs tarayıcısının (ClamAV) imza veritabanını arka planda günceller. Kapalıyken "
                      "Carotene'deki güncelleme düğmesiyle elle güncellenir.",
                      "Keeps the virus scanner's (ClamAV) signature database up to date in the background. "
                      "When off, update by hand from Carotene."),
        "not": T("Boştayken az bellek harcar; ama güncelleme sırasında veritabanını denetlerken birkaç dakika "
                 "yüzlerce MB kullanabilir. İnternet bağlantısı gerekir.",
                 "Uses little memory when idle, but while checking a new database it can use hundreds of MB "
                 "for a few minutes. Needs an internet connection."),
        "ram": 10, "ram_kaynak": "tahmin",
    },
    {
        "kimlik": "carotpot", "tur": "sistem", "grup": "sistem", "ikon": "hedef",
        "birimler": ("carotpot.service",), "yalniz_baslat": True,
        "ad": T("CarotPot tuzağı (honeypot)", "CarotPot trap (honeypot)"),
        "aciklama": T("Yerel ağdaki tarama ve giriş denemelerini yakalayan tuzak hizmeti. Açılışta kendiliğinden "
                      "başlamaz; buradan ya da CarotPot uygulamasından açılır.",
                      "A trap service that catches scans and login attempts on the local network. It never "
                      "starts at boot; start it here or from the CarotPot app."),
        "ram": 20, "ram_kaynak": "tahmin",
    },
    {
        "kimlik": "cups", "tur": "paket", "grup": "paket", "ikon": "rapor",
        "paketler": ("cups",), "birimler": ("cups.service", "cups.socket", "cups.path"),
        "ad": T("Yazıcı desteği (CUPS)", "Printing (CUPS)"),
        "aciklama": T("USB ve ağ yazıcılarından çıktı almayı sağlar. Yazıcı eklemek için tarayıcıda "
                      "http://localhost:631 adresini aç (Yönetim › Yazıcı ekle).",
                      "Lets you print to USB and network printers. To add a printer open "
                      "http://localhost:631 in a browser (Administration › Add Printer)."),
        "ram": 5, "ram_kaynak": "olcum",
    },
    {
        "kimlik": "fail2ban", "tur": "paket", "grup": "paket", "ikon": "kilit",
        "paketler": ("fail2ban", "python3-systemd", "nftables"),
        "birimler": ("fail2ban.service",),
        "ad": T("Fail2ban (SSH koruması)", "Fail2ban (SSH protection)"),
        "aciklama": T("SSH'ye art arda yanlış parola deneyen adresleri bir süre engeller. Güvenlik Durumu "
                      "widget'ı engellenenleri gösterir. SSH sunucusu kapalıysa gerekmez.",
                      "Temporarily blocks addresses that keep trying wrong SSH passwords. The Security Status "
                      "widget shows them. Not needed if the SSH server is off."),
        "ram": 25, "ram_kaynak": "olcum",
    },
]
SERVIS = {s["kimlik"]: s for s in SERVISLER}
GRUPLAR = (
    ("oturum", T("Masaüstü ve oturum", "Desktop and session"),
     T("Yalnızca bu kullanıcının oturumunu etkiler; değişiklik hemen uygulanır, parola gerekmez.",
       "Affects only your session; changes apply at once and need no password.")),
    ("sistem", T("Sistem hizmetleri", "System services"),
     T("İmajda kurulu hizmetler. Açıp kapatmak yönetici parolası ister; seçim yeniden başlatmada da korunur.",
       "Services that come with the image. Turning them on or off asks for the administrator password; the "
       "choice survives a reboot.")),
    ("paket", T("Kurulabilir hizmetler", "Installable services"),
     T("Bellek kazanmak için imajda gelmeyen hizmetler. “Kur” düğmesi paketi internetten indirip kurar.",
       "Services left out of the image to save memory. “Install” downloads and installs the package.")),
)
# Magaza'nin root'a gidecek paket adlari icin izin kumesi (M-05: yalnizca bu adlar)
PAKET_IZINLI = frozenset(p for s in SERVISLER for p in s.get("paketler", ()))


def metin(sozluk, dil="tr"):
    if not isinstance(sozluk, dict):
        return sozluk or ""
    return sozluk.get(dil) or sozluk.get("en") or sozluk.get("tr") or ""


def konfor_ram():
    """Konfor Modu'nun Hafif Mod'a gore ek bellegi (MB, yaklasik): yalniz Hafif'te kapali olanlar."""
    return sum(s["ram"] for s in SERVISLER if s.get("konfor") and not s.get("her_modda"))


# ---------------------------------------------------------------------------
# Yollar ve kucuk yardimcilar
# ---------------------------------------------------------------------------

def _cfg():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


def carotos_yolu(*ad):
    return os.path.join(_cfg(), "carotos", *ad)


def _oku(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _yaz(yol, metin_):
    """Atomik yazim (yarim dosya kalmasin)."""
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    gecici = yol + ".yeni"
    with open(gecici, "w", encoding="utf-8") as f:
        f.write(metin_)
    os.replace(gecici, yol)


def _bayrak(ad, var):
    """Bos bayrak dosyasini olusturur (var=True) ya da siler. Degisti ise True."""
    yol = carotos_yolu(ad)
    simdi = os.path.exists(yol)
    try:
        if var and not simdi:
            _yaz(yol, "")
            return True
        if not var and simdi:
            os.unlink(yol)
            return True
    except OSError:
        pass
    return False


def _calistir(argv, zaman=15):
    """(cikis_kodu, cikti). Program bulunamazsa (127, '')."""
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors="replace", timeout=zaman, env=temiz_ortam())
        return r.returncode, r.stdout
    except FileNotFoundError:
        return 127, ""
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


def _arka(argv):
    """Programi oturumdan bagimsiz baslatir, beklemez. `setsid -f` ile: cagiran surec (sihirbaz) cocugu
    beklemedigi icin, program kapaninca <defunct> (zombi) kalmasin; program init'e devredilir."""
    setsid = sistem_yolu("setsid")
    try:
        if setsid:
            subprocess.run([setsid, "-f", *argv], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10, close_fds=True)
        else:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def _surec_var(desen):
    """Bu kullanicinin komut satiri desene uyan sureci var mi? (pgrep -f)"""
    pgrep = sistem_yolu("pgrep")
    if not pgrep:
        return False
    return _calistir([pgrep, "-u", str(os.getuid()), "-f", desen], 5)[0] == 0


def _surec_durdur(desen):
    pkill = sistem_yolu("pkill")
    if pkill:
        _calistir([pkill, "-u", str(os.getuid()), "-f", desen], 5)


# ---------------------------------------------------------------------------
# Yerel: masaustu (PCManFM) ve IceWM arka plani
# ---------------------------------------------------------------------------

def _pcmanfm_conf():
    return os.path.join(_cfg(), "pcmanfm", PCMANFM_PROFIL, "desktop-items-0.conf")


def pcmanfm_duvar():
    """PCManFM masaustu ayarindaki duvar kagidi: ('resim', yol) | ('renk', 'RRGGBB') | None."""
    import configparser
    for kaynak in (_pcmanfm_conf(), os.path.join("/etc/xdg/pcmanfm", PCMANFM_PROFIL, "desktop-items-0.conf"),
                   os.path.join("/etc/skel/.config/pcmanfm", PCMANFM_PROFIL, "desktop-items-0.conf")):
        if not os.path.isfile(kaynak):
            continue
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cp.read(kaynak, encoding="utf-8")
        except (OSError, configparser.Error):
            continue
        if not cp.has_section("*"):
            continue
        s = cp["*"]
        if s.get("wallpaper_mode", "") == "color":
            bg = s.get("desktop_bg", "").lstrip("#").upper()
            if re.fullmatch(r"[0-9A-F]{6}", bg):
                return ("renk", bg)
        wp = s.get("wallpaper", "")
        if wp and os.path.isfile(wp):
            return ("resim", wp)
    return None


def _icewm_prefoverride():
    ozel = os.environ.get("ICEWM_PRIVCFG") or os.path.join(_cfg(), "icewm")
    return os.path.join(ozel, "prefoverride")


def _pref_ayarla(metin_, degerler):
    """IceWM tercih metninde Anahtar=Deger satirlarini gunceller (yoksa ekler; yorumlara dokunmaz)."""
    cikti, yapilan = [], set()
    for ln in metin_.splitlines():
        m = re.match(r"\s*([A-Za-z0-9_]+)\s*=", ln)
        if m and m.group(1) in degerler:
            if m.group(1) in yapilan:
                continue
            cikti.append("%s=%s" % (m.group(1), degerler[m.group(1)]))
            yapilan.add(m.group(1))
        else:
            cikti.append(ln)
    for a, d in degerler.items():
        if a not in yapilan:
            cikti.append("%s=%s" % (a, d))
    return "\n".join(cikti).rstrip("\n") + "\n"


def icewm_arkaplani_esle():
    """Masaustu kapanirken arka plani icewmbg devralir: PCManFM'in gosterdigi duvar kagidini kullanicinin
    IceWM prefoverride dosyasina yazar (yoksa sistem dosyasi temel alinir). Degisti ise True."""
    duvar = pcmanfm_duvar()
    if duvar is None:
        return False
    if duvar[0] == "renk":
        h = duvar[1]
        degerler = {"DesktopBackgroundImage": '""',
                    "DesktopBackgroundColor": '"rgb:%s/%s/%s"' % (h[0:2], h[2:4], h[4:6])}
    else:
        degerler = {"DesktopBackgroundImage": '"%s"' % duvar[1]}
    degerler["DesktopBackgroundScaled"] = "1"
    hedef = _icewm_prefoverride()
    eski = _oku(hedef)
    if eski is None:
        eski = _oku(ICEWM_SYS_PREFOVERRIDE) or ""
    yeni = _pref_ayarla(eski, degerler)
    if yeni == eski and os.path.isfile(hedef):
        return False
    try:
        _yaz(hedef, yeni)
    except OSError:
        return False
    return True


def masaustu_acik():
    return not os.path.exists(carotos_yolu("masaustu-kapali"))


def masaustu_ayarla(acik, surecler=True):
    _bayrak("masaustu-kapali", not acik)
    if not surecler:
        if not acik:
            icewm_arkaplani_esle()
        return True
    if acik:
        if not _surec_var("pcmanfm --desktop"):
            pcmanfm = sistem_yolu("pcmanfm")
            if pcmanfm:
                _arka([pcmanfm, "--desktop", "--profile", PCMANFM_PROFIL])
    else:
        icewm_arkaplani_esle()
        pcmanfm = sistem_yolu("pcmanfm")
        if pcmanfm and _surec_var("pcmanfm --desktop"):
            _calistir([pcmanfm, "--desktop-off"], 8)
        icewmbg = sistem_yolu("icewmbg")
        if icewmbg:
            # icewmbg -r: calisan icewmbg ayarlari yeniden okur (prefoverride degistiyse yeni resim)
            _calistir([icewmbg, "-r"], 8)
    return True


# ---------------------------------------------------------------------------
# Yerel: widget'lar
# ---------------------------------------------------------------------------

def widget_dosyasi():
    return carotos_yolu("widgetlar.json")


def widget_yedegi():
    """Hafif Mod'a gecerken widget duzeni buraya tasinir; Konfor'a donunce geri gelir."""
    return carotos_yolu("widgetlar-hafif.json")


def _widget_sayisi(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            v = json.load(f)
        return len([w for w in v.get("widgetlar", []) if isinstance(w, dict) and w.get("tur")])
    except (OSError, ValueError, AttributeError):
        return 0


def widget_acik():
    return _widget_sayisi(widget_dosyasi()) > 0


def varsayilan_widget_duzeni():
    return {"surum": 1, "widgetlar": [
        {"id": "w%d" % (i + 1), "tur": tur, "hucre": list(hucre), "sabit": True}
        for i, (tur, hucre) in enumerate(VARSAYILAN_WIDGETLAR)]}


def widget_ayarla(acik, surecler=True):
    """Acik: kayitli duzen (Hafif'e gecerken saklanan) ya da varsayilan 3 widget; sureci baslatir.
    Kapali: sureci durdurur, duzeni widgetlar-hafif.json'a tasir (kaybolmaz)."""
    dosya, yedek = widget_dosyasi(), widget_yedegi()
    if acik:
        if _widget_sayisi(dosya) == 0:
            try:
                if _widget_sayisi(yedek) > 0:
                    os.replace(yedek, dosya)
                else:
                    _yaz(dosya, json.dumps(varsayilan_widget_duzeni(), ensure_ascii=False, indent=1) + "\n")
            except OSError:
                return False
        if surecler and os.path.isfile(WIDGET_PROGRAM) and not _surec_var("carotos-widget.py"):
            _arka(["/usr/bin/python3", "-I", WIDGET_PROGRAM])
        return True
    if surecler:
        _surec_durdur("carotos-widget.py")      # once surec: kapanirken dosyaya yazmasin
    if _widget_sayisi(dosya) > 0:
        try:
            os.replace(dosya, yedek)
        except OSError:
            return False
    return True


# ---------------------------------------------------------------------------
# Yerel: kompozitor ve tepsi
# ---------------------------------------------------------------------------

def kompozitor_acik():
    return not os.path.exists(carotos_yolu("kompozitor-kapali"))


def kompozitor_ayarla(acik, surecler=True):
    _bayrak("kompozitor-kapali", not acik)
    if surecler and os.access(KOMPOZITOR, os.X_OK):
        _calistir([KOMPOZITOR, "baslat" if acik else "durdur"], 15)
    return True


TEPSI_ANAHTARLARI = ("ses", "bluetooth", "ag")      # panel.conf (carotos-panel-tepsi okur)


def panel_conf():
    return carotos_yolu("panel.conf")


def tepsi_oku():
    """{'ses': bool, 'bluetooth': bool, 'ag': bool}; dosya/anahtar yoksa acik (varsayilan)."""
    m_ = _oku(panel_conf()) or ""
    sonuc = {}
    for a in TEPSI_ANAHTARLARI:
        bul = re.findall(r"^\s*%s\s*=\s*([01])\s*$" % a, m_, re.M)
        sonuc[a] = (bul[-1] == "1") if bul else True
    return sonuc


def tepsi_acik():
    return any(tepsi_oku().values())


def tepsi_ayarla(degerler, surecler=True):
    """degerler: {'ses'|'bluetooth'|'ag': bool}. Diger satirlar korunur. Sonra carotos-panel-tepsi."""
    eski = _oku(panel_conf())
    satirlar = (eski if eski is not None else
                "# CarotOS panel tepsi uygulamalari (1 acik, 0 kapali). Okuyan: carotos-panel-tepsi\n").splitlines()
    for a, d in degerler.items():
        if a not in TEPSI_ANAHTARLARI:
            continue
        yeni = "%s=%d" % (a, 1 if d else 0)
        idx = [i for i, ln in enumerate(satirlar) if re.match(r"\s*%s\s*=" % a, ln)]
        if idx:
            satirlar[idx[-1]] = yeni
            for i in reversed(idx[:-1]):
                del satirlar[i]
        else:
            satirlar.append(yeni)
    yeni_metin = "\n".join(satirlar).rstrip("\n") + "\n"
    if yeni_metin != eski:
        try:
            _yaz(panel_conf(), yeni_metin)
        except OSError:
            return False
    if surecler and os.access(TEPSI_YARDIMCISI, os.X_OK):
        _arka([TEPSI_YARDIMCISI])
    return True


# ---------------------------------------------------------------------------
# Sistem ve paket servisleri
# ---------------------------------------------------------------------------

def paket_kurulu(paket):
    dpkg_query = sistem_yolu("dpkg-query")
    if not dpkg_query:
        return False
    kod, cikti = _calistir([dpkg_query, "-W", "-f=${Status}", "--", paket], 10)
    return kod == 0 and cikti.strip().endswith("install ok installed")


def birim_durumu(birim, yalniz_baslat=False):
    """'acik' | 'kapali' | 'bilinmiyor'. Etkinlestirilen birimlerde is-enabled (Bluetooth gibi
    bagdastirici yokken calismayan hizmet de 'acik' gorunsun); yalniz_baslat'ta is-active."""
    systemctl = sistem_yolu("systemctl")
    if not systemctl:
        return "bilinmiyor"
    if yalniz_baslat:
        kod, cikti = _calistir([systemctl, "is-active", "--", birim], 8)
        c = cikti.strip().splitlines()[-1] if cikti.strip() else ""
        if c in ("active", "activating", "reloading"):
            return "acik"
        if c in ("inactive", "failed", "deactivating"):
            return "kapali"
        return "bilinmiyor"
    kod, cikti = _calistir([systemctl, "is-enabled", "--", birim], 8)
    c = cikti.strip().splitlines()[-1] if cikti.strip() else ""
    if c in ("enabled", "enabled-runtime", "alias", "linked", "linked-runtime"):
        return "acik"
    if c in ("disabled", "masked", "masked-runtime", "static", "indirect"):
        return "kapali"
    return "bilinmiyor"


def durum(kimlik):
    """'acik' | 'kapali' | 'kurulu_degil' | 'bilinmiyor'."""
    s = SERVIS[kimlik]
    if kimlik == "masaustu":
        return "acik" if masaustu_acik() else "kapali"
    if kimlik == "widget":
        return "acik" if widget_acik() else "kapali"
    if kimlik == "kompozitor":
        if not sistem_yolu("picom"):
            return "kurulu_degil"
        return "acik" if kompozitor_acik() else "kapali"
    if kimlik == "tepsi":
        return "acik" if tepsi_acik() else "kapali"
    if s["tur"] == "paket" and not paket_kurulu(s["paketler"][0]):
        return "kurulu_degil"
    if s["tur"] == "sistem" and not _birim_dosyasi_var(s["birimler"][0]):
        return "kurulu_degil"
    return birim_durumu(s["birimler"][0], s.get("yalniz_baslat", False))


def _birim_dosyasi_var(birim):
    for d in ("/etc/systemd/system", "/usr/lib/systemd/system", "/lib/systemd/system"):
        if os.path.exists(os.path.join(d, birim)):
            return True
    return False


def yerel_ayarla(kimlik, acik, surecler=True):
    if kimlik == "masaustu":
        return masaustu_ayarla(acik, surecler)
    if kimlik == "widget":
        return widget_ayarla(acik, surecler)
    if kimlik == "kompozitor":
        return kompozitor_ayarla(acik, surecler)
    if kimlik == "tepsi":
        return tepsi_ayarla({a: acik for a in TEPSI_ANAHTARLARI}, surecler)
    raise ValueError("yerel servis degil: %r" % (kimlik,))


def sistem_komutu(kimlik, acik):
    """Sistem/paket servisini acip kapatan root komutu (liste; kabuk yok). pkexec/systemctl yalnizca
    sistem dizinlerinden (yetkili.sistem_yolu). Bulunamazsa None."""
    s = SERVIS[kimlik]
    if s["tur"] not in ("sistem", "paket"):
        raise ValueError("sistem servisi degil: %r" % (kimlik,))
    pkexec, systemctl = sistem_yolu("pkexec"), sistem_yolu("systemctl")
    if not (pkexec and systemctl):
        return None
    birimler = list(s["birimler"])
    if s.get("yalniz_baslat"):
        eylem = ["start"] if acik else ["stop"]
    else:
        eylem = ["enable", "--now"] if acik else ["disable", "--now"]
        if not acik:
            birimler += [b for b in s.get("kapat_ek", ()) if _birim_dosyasi_var(b)]
    if s["tur"] == "paket":
        birimler = [b for b in birimler if _birim_dosyasi_var(b)] or birimler[:1]
    return [pkexec, systemctl, *eylem, "--", *birimler]


def elle_komut(kimlik, acik):
    """pkexec yoksa kullaniciya gosterilecek komut (metin)."""
    s = SERVIS[kimlik]
    eylem = ("start" if acik else "stop") if s.get("yalniz_baslat") else ("enable --now" if acik else "disable --now")
    return "sudo systemctl %s %s" % (eylem, " ".join(s["birimler"]))


def sistem_ayarla(kimlik, acik):
    """Yetkiyle (pkexec: parola penceresi) acar/kapatir; BEKLER. (basarili, cikti)."""
    komut = sistem_komutu(kimlik, acik)
    if komut is None:
        return False, elle_komut(kimlik, acik)
    kod, cikti = _calistir(komut, 180)
    return kod == 0, cikti


def kur_paketleri(kimlik):
    s = SERVIS[kimlik]
    if s["tur"] != "paket":
        raise ValueError("paket servisi degil: %r" % (kimlik,))
    return tuple(s["paketler"])


# ---------------------------------------------------------------------------
# Modlar
# ---------------------------------------------------------------------------

def mod_dosyasi():
    return carotos_yolu("mod")


def mod_oku():
    """'hafif' | 'konfor'. Dosya yoksa (eski kurulum) masaustu durumundan cikarilir."""
    m_ = (_oku(mod_dosyasi()) or "").strip()
    if m_ in MODLAR:
        return m_
    return "konfor" if masaustu_acik() else "hafif"


def mod_yaz(mod):
    if mod not in MODLAR:
        raise ValueError("gecersiz mod: %r" % (mod,))
    try:
        _yaz(mod_dosyasi(), mod + "\n")
        return True
    except OSError:
        return False


def konfor_uygula(surecler=True):
    """Konfor Modu: masaustu, widget'lar, kompozitor ve tepsi simgeleri acik. Hemen uygulanir."""
    masaustu_ayarla(True, surecler)
    widget_ayarla(True, surecler)
    if sistem_yolu("picom") or not surecler:
        kompozitor_ayarla(True, surecler)
    tepsi_ayarla({a: True for a in TEPSI_ANAHTARLARI}, surecler)
    return mod_yaz("konfor")


def hafif_uygula(surecler=True):
    """Hafif Mod: masaustu simgeleri ve widget'lar kapali (kompozitor ve tepsiye dokunulmaz)."""
    widget_ayarla(False, surecler)
    masaustu_ayarla(False, surecler)
    return mod_yaz("hafif")


def mod_uygula(mod, surecler=True):
    if mod == "konfor":
        return konfor_uygula(surecler)
    if mod == "hafif":
        return hafif_uygula(surecler)
    raise ValueError("gecersiz mod: %r" % (mod,))


def ozet(dil="tr"):
    """carotos-mod durum ciktisi icin satirlar."""
    satirlar = ["mod: %s" % mod_oku()]
    for s in SERVISLER:
        satirlar.append("  %-11s %-13s ~%3d MB  %s" % (s["kimlik"], durum(s["kimlik"]), s["ram"], metin(s["ad"], dil)))
    return satirlar
