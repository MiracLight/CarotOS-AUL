# -*- coding: utf-8 -*-
# Baslatici: /usr/local/bin/carotos-tepsi (bu dosya modul olarak ice aktarilir; .pyc imajda uretilir)
"""carotos-tepsi -- CarotOS-AUL panel tepsisi: ag, ses duzeyi ve Bluetooth, tek surecte.

Kipler:
  carotos-tepsi --tepsi          Tepsi simgeleri. carotos-panel-tepsi baslatir; ayar ~/.config/carotos/panel.conf:
                                 ses=1 bluetooth=1 bluetooth_yok_goster=0 ag=1 ag_nmapplet=0. Dosya degisince
                                 kendini gunceller; ses, bluetooth ve ag ucu de kapali olursa kendiliginden kapanir.
                                 ag_nmapplet=1: ag simgesini eski nm-applet gosterir (carotos-panel-tepsi baslatir),
                                 bu surec ag simgesi gostermez.
  carotos-tepsi --ses-penceresi  Ses penceresi (tepsi calisiyorsa onun icinde acilir, yoksa bagimsiz surec)
  carotos-tepsi --bluetooth      Bluetooth aygitlari penceresi (ayni)
  carotos-tepsi --ag             Ag baglantilari penceresi (ayni)
  carotos-tepsi --ses +5|-5|N|sessiz|ac|degistir   Klavye kisayollari icin; GTK yuklemez
  carotos-tepsi --durum          Ses kartlari, secilen denetim, Bluetooth ve ag durumu (teshis); GTK yuklemez

Ses: yalniz ALSA. amixer/aplay alt surecleri (LC_ALL=C, zaman asimli, ana donguyu bloklamaz).
  Kart listesi /proc/asound/cards'tan okunur (USB ses karti takilip cikarilinca liste yenilenir).
  Cikis secimi: ~/.asoundrc icindeki isaretli blok "default" aygitini ~/.config/carotos/ses-cikisi.conf
  dosyasina yonlendirir (@func refer + file). ALSA ~/.asoundrc'yi surec basina BIR KEZ okur, ama bu dosyayi
  her aygit acilisinda okur: acik duran program (Firefox) yeniden baslatilmadan yeni cikisi kullanir.
  Secilen kart cikarilirsa sistem varsayilanina donulur. ~/.asoundrc'de elle yazilmis bir varsayilan varsa
  hicbir sey yazilmaz.
  Bluetooth kulaklik/hoparlor: BlueALSA (bluealsa.service, yalniz bagdastirici takiliyken calisir). Baglaninca
  ses kendiliginden kulakliga gecer, kopunca kablolu cikisa doner; kullanici bagliyken baska cikis secerse
  o baglanti boyunca secimine uyulur (durum dosyasi: bt_haric).
  Donanim ses duzeyi olmayan cikis (HDMI) icin istege bagli ALSA softvol: blok yazildiktan sonra 1 sn sessiz
  deneme calinir; basarisizsa blok aninda geri alinir (ses cikisi bozuk birakilmaz).
Bluetooth: BlueZ'in D-Bus arayuzu (org.bluez; bluetoothctl de bunu kullanir), Gio ile, olay tabanli (yoklama
  yok). Eslestirme ajani KeyboardDisplay: PIN/onay gerektiren aygitlar icin kucuk pencereler. Bagdastirici
  acma: rfkill (oturum sahibi kullanici yazabilir; olmazsa pkexec) + Adapter1.Powered.
  USB'de Bluetooth aygiti (arayuz sinifi e0/01/01) ya da sysfs'te hci varken BlueZ bagdastirici gostermiyorsa
  (cogunlukla firmware eksik: Realtek icin firmware-realtek) simge "calistirilamadi" uyarisi gosterir.
Ag: NetworkManager'in D-Bus arayuzu (org.freedesktop.NetworkManager; nmcli/nm-applet de bunu kullanir), Gio
  ObjectManager ile, olay tabanli (yoklama yok). Wi-Fi ac/kapat, tara, kayitli baglantiyi etkinlestir, yeni
  WPA/WPA2/WPA3 kisisel ya da acik aga parolayla baglan (AddAndActivateConnection), baglantiyi kes, kablolu
  baglantilar. Parola ajani (SecretAgent): yanlis parolada NetworkManager yeni parola ister, kucuk pencere
  acilir. Kurumsal (802.1X), WEP ve VPN icin pencere acilmaz: nm-connection-editor'e yonlendirilir.

Yalniz standart kutuphane + gi (GTK3). Bilerek kucuk tutuldu: tepsi surekli calisir (RAM hedefi).
"""
import fcntl
import glob
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time

ORTAK = "/opt/carotos/ortak"
if os.path.isdir(ORTAK):
    sys.path.insert(0, ORTAK)
try:
    import dil as _dil
except Exception:          # ortak modul yoksa yalniz tr/en
    _dil = None
try:
    from yetkili import sistem_yolu
except Exception:
    sistem_yolu = None
try:
    from yetkili import yetki_ajani_hazirla
except Exception:
    yetki_ajani_hazirla = None

SYSFS = os.environ.get("CAROTOS_TEPSI_SYSFS", "/sys")           # testte sahte /sys
PROC = os.environ.get("CAROTOS_TEPSI_PROC", "/proc")            # testte sahte /proc/asound
TEST_BIN = os.environ.get("CAROTOS_TEPSI_TEST_BIN", "")         # testte sahte amixer/aplay/rfkill
SISTEM_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
HOME = os.path.expanduser("~")
CFG = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
PANEL_CONF = os.path.join(CFG, "carotos", "panel.conf")
DURUM_DOSYASI = os.path.join(CFG, "carotos", "tepsi.json")
ASOUNDRC = os.path.join(HOME, ".asoundrc")
CIKIS = os.path.join(CFG, "carotos", "ses-cikisi.conf")     # etkin cikis (ALSA her aciliste okur)
KILIT = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "carotos-tepsi-%d.kilit" % os.getuid())
ISTEK = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "carotos-tepsi-%d.istek" % os.getuid())
PANEL_AYARLARI = ["/usr/bin/python3", "/opt/carotos/welcome/carotos-welcome.py", "--panel"]
PANEL_VARSAYILAN = {"ses": 1, "bluetooth": 1, "bluetooth_yok_goster": 0, "ag": 1, "ag_nmapplet": 0}


# --------------------------------------------------------------------------- dil
def _dil_kodu():
    kod = None
    try:
        with open(os.path.join(CFG, "carotos-welcome", "settings.json"), encoding="utf-8") as f:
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
    return "tr" if (os.environ.get("LANG") or "").startswith("tr") else "en"


DIL = _dil_kodu()


def M(tr, en):
    """Metin: Turkce/Ingilizce kaynak; diger diller ortak/diller/*.json'dan (Ingilizce metin anahtar)."""
    if DIL == "tr":
        return tr
    if DIL == "en" or _dil is None:
        return en
    try:
        return _dil.metin({"tr": tr, "en": en}, DIL)
    except Exception:
        return en


# --------------------------------------------------------------------------- genel yardimcilar
def ortam():
    """Alt surec ortami: sabit PATH (sistem dizinleri), ceviriden bagimsiz cikti (ayristirma icin)."""
    e = dict(os.environ)
    e["PATH"] = (TEST_BIN + ":" if TEST_BIN else "") + SISTEM_PATH
    e["LC_ALL"] = "C"
    e["LANGUAGE"] = "C"
    return e


def yol_bul(ad):
    """Program adini sabit dizinlerde arar (kullanicinin PATH'ine bakilmaz). Bulunamazsa adin kendisi."""
    if "/" in ad:
        return ad
    for d in ([TEST_BIN] if TEST_BIN else []) + SISTEM_PATH.split(":"):
        y = os.path.join(d, ad)
        if os.path.isfile(y) and os.access(y, os.X_OK):
            return y
    return ad


def komut(argv, zaman=5):
    """Esza zamanli komut (yalniz GTK'siz kiplerde). -> (cikis_kodu, cikti)"""
    try:
        r = subprocess.run([yol_bul(argv[0])] + list(argv[1:]), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, timeout=zaman, env=ortam())
        return r.returncode, r.stdout
    except subprocess.TimeoutExpired:
        return 124, "zaman asimi"
    except OSError as e:
        return 127, str(e)


def _oku(yol):
    try:
        with open(yol, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def _atomik_yaz(yol, metin):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    gecici = "%s.%d.yeni" % (yol, os.getpid())
    with open(gecici, "w", encoding="utf-8") as f:
        f.write(metin)
    os.replace(gecici, yol)


def panel_ayari():
    d = dict(PANEL_VARSAYILAN)
    for ln in (_oku(PANEL_CONF) or "").splitlines():
        m = re.match(r"\s*([a-z_]+)\s*=\s*([01])\s*$", ln)
        if m and m.group(1) in d:
            d[m.group(1)] = int(m.group(2))
    return d


def ag_tepside(a):
    """Ag simgesini bu surec mi gosterir? (ag=1 ve geri donus secenegi ag_nmapplet=0)"""
    return bool(a["ag"]) and not a["ag_nmapplet"]


def tepsi_gerekli(a):
    return bool(a["ses"] or a["bluetooth"] or ag_tepside(a))


def durum_oku():
    try:
        d = json.loads(_oku(DURUM_DOSYASI) or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def durum_yaz(d):
    try:
        _atomik_yaz(DURUM_DOSYASI, json.dumps(d, ensure_ascii=False, indent=1) + "\n")
    except OSError:
        pass


# Tepsi sureci RAM icin bu degiskenlerle calisir; baslattigi uygulamalara (terminal, panel ayarlari) gecmesin.
KENDI_ORTAMIM = ("GIO_USE_VFS", "GIO_USE_VOLUME_MONITOR", "NO_AT_BRIDGE")
_ILK_ORTAM = {}


def uygulama_ortami():
    e = dict(os.environ)
    for k in KENDI_ORTAMIM:
        if k in _ILK_ORTAM:
            e[k] = _ILK_ORTAM[k]
        else:
            e.pop(k, None)
    return e


def bellegi_birak():
    """Kapatilan pencerelerin bosalttigi yigini isletim sistemine geri verir (glibc malloc_trim)."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass
    return False


def terminalde_ac(ic_komut, baslik):
    """Komutu terminalde acar; komut hata verirse pencere hemen kapanmaz (hata okunabilsin)."""
    import shutil
    term = shutil.which("lxterminal") or shutil.which("x-terminal-emulator")
    if not term:
        return False
    sarmal = "%s || { echo; echo %s; read _; }" % (ic_komut, shlex.quote(
        M("Komut hata verdi. Kapatmak için Enter'a basın.", "The command failed. Press Enter to close.")))
    argv = [term, "-t", baslik, "-e", "sh -c " + shlex.quote(sarmal)]
    if not term.endswith("lxterminal"):
        argv = [term, "-e", "sh", "-c", sarmal]
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, env=uygulama_ortami())
        return True
    except OSError:
        return False


def arka_planda(argv):
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, env=uygulama_ortami())
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------- ALSA (GTK'siz)
KART_RE = re.compile(r"^\s*(\d+)\s+\[(\S+)\s*\]:\s*(\S+)\s+-\s+(.*?)\s*$")
KIMLIK_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,31}$")


def kartlar_metni():
    return _oku(os.path.join(PROC, "asound", "cards")) or ""


def kartlari_oku(metin=None):
    """Oynatma aygiti olan ses kartlari: [{"no", "kimlik", "surucu", "ad", "uzun"}]"""
    satirlar = (kartlar_metni() if metin is None else metin).splitlines()
    sonuc = []
    for i, ln in enumerate(satirlar):
        m = KART_RE.match(ln)
        if not m:
            continue
        no = int(m.group(1))
        if not glob.glob(os.path.join(PROC, "asound", "card%d" % no, "pcm*p")):
            continue          # yalniz kayit aygiti olan kart (mikrofon) cikis listesine girmez
        uzun = ""
        if i + 1 < len(satirlar) and not KART_RE.match(satirlar[i + 1]):
            uzun = satirlar[i + 1].strip()
        sonuc.append({"no": no, "kimlik": m.group(2), "surucu": m.group(3), "ad": m.group(4), "uzun": uzun})
    return sonuc


# ---- Bluetooth kulaklik/hoparlor (BlueALSA). Kart listesinde sanal kart gibi durur: {"bt": "AA:BB:..."}
BT_YOL_RE = re.compile(r"/dev_((?:[0-9A-F]{2}_){5}[0-9A-F]{2})/a2dpsrc/sink$")


def bt_karti(yol, ad=""):
    """BlueALSA PCM yolu -> sanal kart; ses cikisi degilse None."""
    m = BT_YOL_RE.search(yol)
    if not m:
        return None
    mac = m.group(1).replace("_", ":")
    return {"no": -1, "kimlik": "BT_" + m.group(1), "surucu": "bluealsa", "bt": mac, "uzun": "",
            "ad": ad or "Bluetooth " + mac}


def bt_kartlari_oku():
    """GTK'siz kipler icin: bagli kulakliklar (bluealsa-cli). Hizmet yoksa bos liste."""
    kod, cikti = komut(["bluealsa-cli", "-q", "list-pcms"], zaman=3)
    return [k for k in (bt_karti(ln.strip()) for ln in cikti.splitlines()) if k] if kod == 0 else []


def amixer_hedef(kart):
    return ["-D", "bluealsa:DEV=" + kart["bt"]] if kart.get("bt") else ["-c", str(kart["no"])]


def _hdmi_mi(k):
    return "hdmi" in " ".join((k["kimlik"], k["surucu"], k["ad"])).lower()


def kart_adi(k, kartlar=()):
    if k.get("bt"):
        return k["ad"]
    metin = " ".join((k["kimlik"], k["surucu"], k["ad"], k["uzun"])).lower()
    if _hdmi_mi(k):
        ad = M("HDMI (ekran)", "HDMI (display)")
        if sum(1 for x in kartlar if _hdmi_mi(x)) > 1:
            ad += " – " + k["kimlik"]
        return ad
    if "es8388" in metin or "es8328" in metin:
        return M("Kulaklık çıkışı (3,5 mm)", "Headphone jack (3.5 mm)")
    if k["surucu"] == "USB-Audio":
        return M("USB ses: %s", "USB audio: %s") % k["ad"]
    return k["ad"] or k["kimlik"]


DENETIM_RE = re.compile(r"^Simple mixer control '(.*)',(\d+)\s*$")
_ATLA = ("Capabilities:", "Playback channels:", "Capture channels:", "Limits:", "Items:", "Item0:",
         "Capture exclusive")


def denetimleri_ayristir(metin):
    """`amixer scontents` / `amixer sget` ciktisi -> [{"ad","no","yetenek","yuzdeler","acik"}]"""
    sonuc, cur = [], None
    for ln in metin.splitlines():
        m = DENETIM_RE.match(ln)
        if m:
            cur = {"ad": m.group(1), "no": int(m.group(2)), "yetenek": set(), "yuzdeler": [], "acik": []}
            sonuc.append(cur)
            continue
        if cur is None:
            continue
        s = ln.strip()
        if s.startswith("Capabilities:"):
            cur["yetenek"] = set(s.split(":", 1)[1].split())
            continue
        if not s or s.startswith(_ATLA) or ":" not in s:
            continue
        parca = s.split(" Capture", 1)[0]      # "Front Left: Playback 5 [50%] [on] Capture ..." -> oynatma kismi
        y = re.search(r"\[(\d+)%\]", parca)
        if y:
            cur["yuzdeler"].append(int(y.group(1)))
        a = re.search(r"\[(on|off)\]", parca)
        if a:
            cur["acik"].append(a.group(1) == "on")
    return sonuc


YAZILIM_DENETIMI = "CarotOS Ses"          # softvol denetimi (ALSA'da "CarotOS Ses Playback Volume")
HARIC_RE = re.compile(r"capture|\bmic|bypass|boost|\badc\b|\balc\b|\b3d\b|beep|loopback|input|differential|"
                      r"mixer|deemph|\bpga\b|monitor|sidetone|line in|zero cross|\bcd\b|\bphone\b|\bvideo\b|"
                      r"\baux\b|^line$|master mono", re.I)
ONCELIK = ("master", YAZILIM_DENETIMI.lower(), "pcm", "headphone", "headphones", "speaker", "output 1",
           "output 2", "output", "front", "line out", "dac")


def ses_denetimleri(denetimler):
    """Oynatma ses duzeyi denetimleri, en uygun once: Master > PCM > Headphone > Speaker > Output > digerleri."""
    adaylar = []
    for d in denetimler:
        y = d["yetenek"]
        if not ({"pvolume", "volume"} & y):
            continue
        if d["ad"].lower() not in ONCELIK and HARIC_RE.search(d["ad"]):
            continue
        adaylar.append(d)

    def anahtar(d):
        ad = d["ad"].lower()
        if ad in ONCELIK:
            return (0, ONCELIK.index(ad), d["no"], ad)
        for i, o in enumerate(ONCELIK):
            if ad.startswith(o):
                return (1, i, d["no"], ad)
        return (2 if "pvolume" in d["yetenek"] else 3, 0, d["no"], ad)
    return sorted(adaylar, key=anahtar)


def denetim_anahtari(d):
    return "%s,%d" % (d["ad"], d["no"])


def denetim_kimligi(d):
    """amixer'a verilecek basit denetim kimligi."""
    return "'%s',%d" % (d["ad"].replace("'", ""), d["no"])


def anahtarli_ses(d):
    return bool({"pswitch", "switch"} & d["yetenek"])


def denetim_degeri(d):
    """-> (yuzde veya None, sessiz)"""
    yuzde = round(sum(d["yuzdeler"]) / len(d["yuzdeler"])) if d["yuzdeler"] else None
    sessiz = bool(d["acik"]) and not any(d["acik"])
    return yuzde, sessiz


# ---- ~/.asoundrc blogu
BLOK_BAS = "# >>> carotos-tepsi: ses cikisi (bu blogu CarotOS Ses penceresi yazar; elle degistirmeyin)"
BLOK_SON = "# <<< carotos-tepsi"


def asoundrc_oku():
    try:
        with open(ASOUNDRC, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError):
        return None


def blok_ayir(metin):
    """-> (blok disindaki metin, blok veya None)"""
    i = metin.find(BLOK_BAS)
    j = metin.find(BLOK_SON, i + 1) if i >= 0 else -1
    if i < 0 or j < 0:
        return metin, None
    son = metin.find("\n", j)
    son = len(metin) if son < 0 else son + 1
    return metin[:i] + metin[son:], metin[i:son]


def blok_karti(blok):
    """Bloktaki kart kimligi (yorum satirindan); secim yoksa None."""
    m = re.search(r"^# kart: (\S+)", blok or "", re.M)
    return m.group(1) if m and m.group(1) != "-" else None


def elle_ayar_var(disarisi):
    """Kullanicinin kendi yazdigi varsayilan cikis tanimi (bunu ezmeyiz)."""
    temiz = "\n".join(ln.split("#", 1)[0] for ln in disarisi.splitlines())
    return re.search(r"^\s*(pcm\.!?default\b|defaults\.pcm\.card|ctl\.!?default\b|defaults\.ctl\.card)",
                     temiz, re.M) is not None


YAZILIM_KOLELERI = ("sysdefault:CARD=%d", "plughw:%d,0")


def blok_uret(kart):
    """~/.asoundrc blogu. kart None: kullanici secim yapmamis (ALSA varsayilan karti).
    NOT: defaults.pcm.card yalniz SAYI kabul eder (kimlik yazilirsa ALSA tum yapilandirmayi reddeder, hicbir
    program ses cikaramaz; VM'deki gercek kartla denendi). Kimlik yorumda tutulur, kart numarasi degisince
    (USB kart takilinca) tepsi blogu yeniden yazar."""
    s = [BLOK_BAS, "# kart: %s" % (kart["kimlik"] if kart else "-")]
    if kart:
        s += ["defaults.pcm.card %d" % kart["no"], "defaults.ctl.card %d" % kart["no"]]
    for tur in ("pcm", "ctl"):
        s += ["%s.!default {" % tur, "\t@func refer", '\tfile "%s"' % CIKIS.replace("\\", "\\\\").replace('"', '\\"'),
              '\tname "%s.carotos_cikis"' % tur, "}"]
    s.append(BLOK_SON)
    return "\n".join(s) + "\n"


def cikis_uret(kart, bt=None, yazilim=False, kole=0):
    """ses-cikisi.conf icerigi: etkin cikisin tanimi. ALSA bunu ayni surecte tekrar tekrar okur: "!" eski tanimi
    siler. bt: kulaklik (varsa cikis odur; mikrofon girisi kablolu kartta kalir)."""
    s = ["# CarotOS Ses penceresi yazar; elle degistirmeyin. Etkin ses cikisi."]
    kablolu = "sysdefault:CARD=%d" % kart["no"] if kart else "sysdefault"
    if bt:
        s += ["pcm.!carotos_cikis {", "\ttype asym", '\tplayback.pcm "bluealsa:DEV=%s,PROFILE=a2dp"' % bt["bt"],
              '\tcapture.pcm "%s"' % kablolu, "}", 'ctl.!carotos_cikis "bluealsa:DEV=%s"' % bt["bt"]]
        return "\n".join(s) + "\n"
    if yazilim and kart:
        no = kart["no"]
        s += ["# Yazilim ses duzeyi (bu cikisin donanim ses duzeyi yok). Kapatmak: Ses penceresi.",
              "pcm.!carotos_cikis {", "\ttype plug", '\tslave.pcm "carotos_yazilim_ses"', "}",
              "pcm.!carotos_yazilim_ses {", "\ttype softvol",
              '\tslave.pcm "%s"' % (YAZILIM_KOLELERI[kole % len(YAZILIM_KOLELERI)] % no),
              "\tcontrol {", '\t\tname "%s Playback Volume"' % YAZILIM_DENETIMI, "\t\tcard %d" % no, "\t}",
              "\tmin_dB -50.0", "\tmax_dB 0.0", "\tresolution 101", "}"]
    else:
        s.append('pcm.!carotos_cikis "%s"' % kablolu)
    s.append('ctl.!carotos_cikis "%s"' % kablolu)
    return "\n".join(s) + "\n"


def alsa_saglam():
    """Varsayilan denetim aygiti acilabiliyor mu (ALSA ~/.asoundrc'yi kabul ediyor mu)."""
    return komut(["amixer", "-q", "info"], zaman=3)[0] == 0


def _geri_koy(yol, metin):
    try:
        if metin:
            _atomik_yaz(yol, metin)
        elif os.path.exists(yol):
            os.remove(yol)
    except OSError:
        pass


def cikis_yaz(kart, bt=None, yazilim=False, kole=0):
    """Etkin cikisi yazar (ses-cikisi.conf + ~/.asoundrc blogu; degismeyen dosyaya dokunmaz). kart None: ALSA
    varsayilan karti. Yazdiktan sonra ALSA reddederse (onceden kabul ediyordu) iki dosya da eski hâline doner.
    -> (basarili, hata_metni)"""
    metin = asoundrc_oku()
    if metin is None:
        return False, M("~/.asoundrc okunamadı.", "~/.asoundrc could not be read.")
    disari, _eski = blok_ayir(metin)
    if elle_ayar_var(disari):
        return False, M("~/.asoundrc dosyasında elle yazılmış bir varsayılan çıkış var; dosyaya dokunulmadı.",
                        "~/.asoundrc already defines a default output by hand; the file was left alone.")
    if kart is not None and not KIMLIK_RE.match(kart["kimlik"]):
        return False, "kart kimligi gecersiz"
    govde = disari.rstrip("\n")
    yeni = (govde + "\n\n" if govde.strip() else "") + blok_uret(kart)
    yeni_cikis, eski_cikis = cikis_uret(kart, bt, yazilim, kole), _oku(CIKIS)
    if yeni == metin and yeni_cikis == eski_cikis:
        return True, ""
    onceden = alsa_saglam()
    try:
        if yeni_cikis != eski_cikis:           # once hedef dosya: blok onu gosterirken hep var olsun
            _atomik_yaz(CIKIS, yeni_cikis)
        if yeni != metin:
            _atomik_yaz(ASOUNDRC, yeni)
    except OSError as e:
        _geri_koy(ASOUNDRC, metin)
        _geri_koy(CIKIS, eski_cikis)
        return False, str(e)
    if onceden and not alsa_saglam():
        _geri_koy(ASOUNDRC, metin)
        _geri_koy(CIKIS, eski_cikis)
        return False, M("ALSA yeni ses ayarını kabul etmedi; ~/.asoundrc eski hâline döndürüldü.",
                        "ALSA rejected the new sound setting; ~/.asoundrc was restored.")
    return True, ""


def etkin_kart(kartlar, durum):
    """-> (etkin kart, kablolu kart, hedef_kimlik). Bagli kulaklik varsa o etkindir (kullanici bu baglantida baska
    cikis secmediyse). Kablolu: tercih edilen kart takiliysa o, degilse ALSA varsayilani (kart 0 / ilk kart)."""
    kablolular = [k for k in kartlar if not k.get("bt")]
    kimlikler = {k["kimlik"]: k for k in kablolular}
    tercih = durum.get("kart")
    if tercih in kimlikler:
        kablolu, hedef = kimlikler[tercih], tercih
    else:
        kablolu = next((k for k in kablolular if k["no"] == 0), kablolular[0] if kablolular else None)
        hedef = None
    haric = durum.get("bt_haric") or []
    bt = next((k for k in kartlar if k.get("bt") and k["kimlik"] not in haric), None)
    return bt or kablolu, kablolu, hedef


def eszamanli_durum():
    """GTK'siz kipler icin: (kartlar, kart, adaylar, secili_denetim)"""
    durum = durum_oku()
    kartlar = kartlari_oku() + bt_kartlari_oku()
    kart = etkin_kart(kartlar, durum)[0]
    if kart is None:
        return kartlar, None, [], None
    _, cikti = komut(["amixer", "-M"] + amixer_hedef(kart) + ["scontents"])
    adaylar = ses_denetimleri(denetimleri_ayristir(cikti))
    secili = None
    tercih = (durum.get("denetim") or {}).get(kart["kimlik"])
    for d in adaylar:
        if denetim_anahtari(d) == tercih:
            secili = d
    if secili is None and adaylar:
        secili = adaylar[0]
    return kartlar, kart, adaylar, secili


def cli_ses(arg):
    _, kart, _, d = eszamanli_durum()
    if kart is None or d is None:
        print(M("Ayarlanabilir ses düzeyi yok.", "No adjustable volume."), file=sys.stderr)
        return 1
    temel = ["amixer", "-M", "-q"] + amixer_hedef(kart) + ["sset", denetim_kimligi(d)]
    yuzde, sessiz = denetim_degeri(d)
    if arg in ("sessiz", "ac", "degistir"):
        if anahtarli_ses(d):
            kod, _ = komut(temel + [{"sessiz": "mute", "ac": "unmute", "degistir": "toggle"}[arg]])
            return kod
        return komut(temel + ["0%" if arg == "sessiz" or (arg == "degistir" and yuzde) else "50%"])[0]
    m = re.match(r"^([+-]?)(\d{1,3})%?$", arg)
    if not m:
        print("kullanim: carotos-tepsi --ses +5|-5|N|sessiz|ac|degistir", file=sys.stderr)
        return 2
    n = int(m.group(2))
    hedef = (yuzde or 0) + n if m.group(1) == "+" else (yuzde or 0) - n if m.group(1) == "-" else n
    ek = ["unmute"] if anahtarli_ses(d) and sessiz else []
    return komut(temel + ["%d%%" % max(0, min(100, hedef))] + ek)[0]


def cli_durum():
    kartlar, kart, adaylar, secili = eszamanli_durum()
    print("== Ses kartlari (/proc/asound/cards, yalniz oynatma aygiti olanlar)")
    for k in kartlar:
        print("  %s%d [%s] surucu=%s ad=%s -> %s" % ("*" if kart and k["kimlik"] == kart["kimlik"] else " ", k["no"],
              k["kimlik"], k["surucu"], k["ad"], kart_adi(k, kartlar)))
    if not kartlar:
        print("  (yok)")
    print("== Secili denetim:", ("%s (%s)" % (denetim_kimligi(secili), " ".join(sorted(secili["yetenek"])))
                                 if secili else "YOK (donanim ses duzeyi yok)"))
    if secili:
        print("   duzey: %s%%  sessiz: %s" % denetim_degeri(secili))
    print("   adaylar:", ", ".join(denetim_kimligi(d) for d in adaylar) or "-")
    _, blok = blok_ayir(asoundrc_oku() or "")
    print("== ~/.asoundrc blogu:", "kart=%s" % (blok_karti(blok) or "(secim yok)") if blok else "yok")
    print("== etkin cikis (%s):" % CIKIS)
    for ln in (_oku(CIKIS) or "(dosya yok)").splitlines()[1:]:
        print("   " + ln)
    print("  bluealsa.service:", komut(["systemctl", "is-active", "bluealsa"])[1].strip())
    print("== Bluetooth")
    print("  bagdastirici (sysfs):", " ".join(os.path.basename(p) for p in glob.glob(SYSFS + "/class/bluetooth/hci*"))
          or "yok")
    print("  USB Bluetooth aygiti (e0/01/01):", " ".join(usb_bt_aygitlari()) or "yok",
          "| /lib/firmware/rtl_bt:", "var" if realtek_bt_firmware_var() else "yok")
    print("  rfkill:", rfkill_durumu())
    print("  bluetooth.service:", komut(["systemctl", "is-active", "bluetooth"])[1].strip())
    kod, cikti = komut(["bluetoothctl", "show"], zaman=4)
    for ln in cikti.splitlines():
        if re.match(r"\s*(Controller|Powered|PowerState|Discovering|Pairable)", ln):
            print("  " + ln.strip())
    a = panel_ayari()
    print("== Ag (panel.conf ag=%d ag_nmapplet=%d -> simge: %s)" % (a["ag"], a["ag_nmapplet"], "carotos-tepsi" if
          ag_tepside(a) else ("nm-applet" if a["ag"] else "yok")))
    print("  NetworkManager.service:", komut(["systemctl", "is-active", "NetworkManager"])[1].strip())
    for argv in (["nmcli", "-t", "-f", "STATE,CONNECTIVITY,WIFI-HW,WIFI", "general"],
                 ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]):
        kod, cikti = komut(argv, zaman=4)
        for ln in cikti.splitlines()[:12]:
            print("  " + ln.strip())
    return 0


# --------------------------------------------------------------------------- Bluetooth sysfs (GTK'siz)
def hci_var():
    return bool(glob.glob(SYSFS + "/class/bluetooth/hci*"))


def usb_bt_aygitlari():
    """USB'de Bluetooth arayuzu olan aygitlar (arayuz sinifi e0 = kablosuz denetleyici, alt sinif 01, protokol 01
    = Bluetooth; btusb surucusu de bunlara baglanir). -> ["vvvv:pppp", ...]. Surucu/firmware olmasa da gorunur."""
    sonuc = []
    for d in glob.glob(SYSFS + "/bus/usb/devices/*:*"):
        if [(_oku(os.path.join(d, a)) or "").strip().lower() for a in
                ("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol")] != ["e0", "01", "01"]:
            continue
        ust = os.path.dirname(os.path.realpath(d))
        kimlik = "%s:%s" % ((_oku(ust + "/idVendor") or "?").strip(), (_oku(ust + "/idProduct") or "?").strip())
        if kimlik not in sonuc:
            sonuc.append(kimlik)
    return sonuc


def realtek_bt_firmware_var():
    return any(os.path.isdir(d) for d in ("/lib/firmware/rtl_bt", "/usr/lib/firmware/rtl_bt"))


def bt_sorun_metni():
    """Bagdastirici takili ama BlueZ'de gorunmuyor: kullaniciya gosterilecek aciklama (yalniz olasilik)."""
    m = M("Bağdaştırıcı takılı ama çalıştırılamadı: firmware eksik olabilir. "
          "“sudo dmesg | grep -i bluetooth” çıktısına bakın.",
          "The adapter is plugged in but could not be started: firmware may be missing. "
          "Check the output of “sudo dmesg | grep -i bluetooth”.")
    if not realtek_bt_firmware_var():
        m += " " + M("Realtek yongalı bağdaştırıcılar için firmware-realtek paketi gerekir.",
                     "Realtek-based adapters need the firmware-realtek package.")
    return m


def rfkill_durumu():
    """-> (bluetooth rfkill var mi, yazilimla engelli mi, donanimla engelli mi)"""
    var = soft = hard = False
    for d in glob.glob(SYSFS + "/class/rfkill/rfkill*"):
        if (_oku(d + "/type") or "").strip() != "bluetooth":
            continue
        var = True
        soft = soft or (_oku(d + "/soft") or "0").strip() == "1"
        hard = hard or (_oku(d + "/hard") or "0").strip() == "1"
    return var, soft, hard


# --------------------------------------------------------------------------- tek surec / sinyal
def kilit_al():
    """Tepsi kipinde tek surec. Kilit tutulursa dosya tanimlayicisi, baskasi tutuyorsa None."""
    try:
        fd = os.open(KILIT, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    os.ftruncate(fd, 0)
    os.write(fd, str(os.getpid()).encode())
    return fd


def tepsiye_sinyal(sig, istek=None):
    """Calisan tepsi surecine pencere actirir. Basarili ise True. istek: SIGUSR2 ile acilacak pencere
    ("ag"; verilmezse Bluetooth). Istek dosyasi XDG_RUNTIME_DIR'dedir (yalniz kullanici yazabilir)."""
    try:
        with open(KILIT, encoding="ascii") as f:
            pid = int(f.read().strip() or "0")
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            if b"carotos-tepsi" not in f.read():
                return False
        fd = os.open(KILIT, os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False          # kilit bosta: tepsi calismiyor (eski pid)
        except OSError:
            pass
        finally:
            os.close(fd)
        if istek:
            _atomik_yaz(ISTEK, istek)
        elif os.path.exists(ISTEK):
            os.remove(ISTEK)
        os.kill(pid, sig)
        return True
    except (OSError, ValueError):
        return False


# =========================================================================== GTK kismi
Gtk = Gdk = GLib = Gio = Pango = None


def gtk_yukle():
    global Gtk, Gdk, GLib, Gio, Pango
    import warnings
    warnings.filterwarnings("ignore", category=DeprecationWarning)   # Gtk.StatusIcon (XEmbed tepsi icin gerekli)
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk as _Gtk, Gdk as _Gdk, GLib as _GLib, Gio as _Gio, Pango as _Pango
    Gtk, Gdk, GLib, Gio, Pango = _Gtk, _Gdk, _GLib, _Gio, _Pango


# Simgeler: Papirus panel simgelerinden uretilmis PNG'ler (/usr/share/icons/hicolor/*/status/carotos-tepsi-*.png).
# NEDEN PNG: imajda SVG yukleyicisi (librsvg2-common) yok; GTK Papirus SVG'lerini cizemez, "eksik simge" gosterir.
AYGIT_SIMGELERI = {"input-keyboard": "klavye", "input-mouse": "fare", "input-tablet": "fare", "input-gaming": "oyun",
                   "audio-headset": "kulaklik", "audio-headphones": "kulaklik2", "audio-card": "hoparlor",
                   "phone": "telefon", "computer": "bilgisayar"}


def aygit_simgesi(bluez_simgesi):
    return "carotos-tepsi-aygit-" + AYGIT_SIMGELERI.get(bluez_simgesi or "", "genel")


def simge_sec(adlar):
    tema = Gtk.IconTheme.get_default()
    for ad in adlar:
        if tema.has_icon(ad):
            return ad
    return adlar[-1]


class Calistirici:
    """Zaman asimli, bloklamayan alt surec (Gio.Subprocess)."""

    def __init__(self):
        self.l = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        self.l.set_environ(["%s=%s" % kv for kv in ortam().items()])

    def calistir(self, argv, geri=None, zaman=6):
        try:
            p = self.l.spawnv([yol_bul(argv[0])] + list(argv[1:]))
        except GLib.Error as e:
            if geri:
                hata = e.message
                GLib.idle_add(lambda: geri(127, hata) and False)
            return
        izleme = {"id": GLib.timeout_add_seconds(zaman, self._oldur, p)}

        def bitti(p, sonuc):
            if izleme["id"]:
                GLib.source_remove(izleme["id"])
                izleme["id"] = 0
            try:
                _ok, cikti, _h = p.communicate_utf8_finish(sonuc)
            except GLib.Error as e:
                cikti = e.message
            kod = p.get_exit_status() if p.get_if_exited() else 124
            if geri:
                geri(kod, cikti or "")
        p.communicate_utf8_async(None, None, bitti)

    def _oldur(self, p):
        p.force_exit()
        return False


# --------------------------------------------------------------------------- ses modeli
class BtSesIzleyici:
    """BlueALSA'nin ses cikislarini D-Bus'tan izler (olay tabanli). Hizmet yoksa liste bostur; sonradan
    baslarsa kendiliginden gorunur. Kullanici 'audio' grubunda olmalidir (Armbian ekler)."""

    def __init__(self, degisti):
        self.degisti = degisti
        self.mgr = None
        self._adlar = {}
        tur = Gio.BusType.SESSION if os.environ.get("CAROTOS_TEPSI_BT_BUS") == "session" else Gio.BusType.SYSTEM
        try:
            self.conn = Gio.bus_get_sync(tur, None)
            self.mgr = Gio.DBusObjectManagerClient.new_sync(
                self.conn, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START, "org.bluealsa", "/org/bluealsa",
                None, None, None)
        except GLib.Error:
            return
        for sinyal in ("object-added", "object-removed", "notify::name-owner"):
            self.mgr.connect(sinyal, lambda *_a: self.degisti())

    def _ad(self, aygit):
        if aygit not in self._adlar:
            try:
                self._adlar[aygit] = self.conn.call_sync(
                    BLUEZ, aygit, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (AYGIT, "Alias")),
                    None, Gio.DBusCallFlags.NO_AUTO_START, 800, None).unpack()[0]
            except GLib.Error:
                return ""
        return self._adlar[aygit]

    def kartlar(self):
        """En son baglanan kulaklik basta."""
        if self.mgr is None or not self.mgr.get_name_owner():
            return []
        sonuc = []
        for o in self.mgr.get_objects():
            p = o.get_interface("org.bluealsa.PCM1")
            k = bt_karti(o.get_object_path()) if p is not None else None
            if k:
                k["ad"] = self._ad(_deger(p, "Device", "")) or k["ad"]
                sonuc.append((-_deger(p, "Sequence", 0), k["kimlik"], k))
        if not sonuc:
            self._adlar.clear()          # yeniden adlandirilan aygit sonraki baglantida dogru gorunsun
        return [k for _s, _a, k in sorted(sonuc, key=lambda x: x[:2])]


class SesModeli:
    YOKLAMA_SN = 3

    def __init__(self, c):
        self.c = c
        self.dinleyiciler = []
        self.durum = durum_oku()
        self.kartlar, self.kart = [], None
        self.adaylar, self.denetim = [], None
        self.yuzde, self.sessiz = None, False
        self.hata = ""            # son islem hatasi (pencerede gosterilir)
        self.elle = False         # ~/.asoundrc elle yazilmis: cikis secimi kapali
        self.yukleniyor = True
        self.yazilim_deneniyor = False
        self._imza = None
        self._mesgul = False
        self._bekleyen = None
        self._yazilim_hazirlandi = set()
        self.bt = BtSesIzleyici(self.yenile)
        self.yenile(tam=True)
        GLib.timeout_add_seconds(self.YOKLAMA_SN, self._tik)

    def bildir(self):
        for f in list(self.dinleyiciler):
            f()

    def _kaydet(self):
        durum_yaz(self.durum)

    # ---- kart ve denetim
    def _tik(self):
        self.yenile()
        return True

    def yenile(self, tam=False):
        metin, bt = kartlar_metni(), self.bt.kartlar()
        imza = (metin, tuple(k["kimlik"] for k in bt))
        if tam or imza != self._imza or (not self.elle and not os.path.exists(CIKIS)):
            self._imza = imza
            self.kartlar = kartlari_oku(metin) + bt
            self._bt_haric_buda()
            self._kart_belirle()
            self.yukleniyor = True
            self._denetimleri_yukle()
        elif not self._mesgul:
            self._duzey_oku()

    def _bt_haric_buda(self):
        """Kopan kulaklik bir sonraki baglantida yine kendiliginden secilsin."""
        eski = self.durum.get("bt_haric") or []
        yeni = [k["kimlik"] for k in self.kartlar if k.get("bt") and k["kimlik"] in eski]
        if yeni != eski:
            self.durum["bt_haric"] = yeni
            self._kaydet()

    def yazilim_kartlari(self):
        return [k for k in self.durum.get("yazilim_ses", []) if isinstance(k, str)]

    def _kart_belirle(self):
        metin = asoundrc_oku()
        disari, blok = blok_ayir(metin or "")
        self.elle = metin is not None and elle_ayar_var(disari)
        yazili = blok_karti(blok)
        if "kart" not in self.durum and yazili:
            self.durum["kart"] = yazili            # durum dosyasi silinmisse bloktan geri al
        self.kart, kablolu, hedef = etkin_kart(self.kartlar, self.durum)
        if self.elle:
            self.kart = kablolu                    # cikisi biz yonetmiyoruz: kulakliga gecis yok
            return
        yazilim = hedef is not None and hedef in self.yazilim_kartlari()
        # Dosyalari takili kartlarla uyumlu tut: secilen kart cikarildiysa varsayilana donulur (yoksa HIC ses
        # cikmazdi), geri takilinca yeniden yazilir. Degisiklik yoksa cikis_yaz dosyalara dokunmaz.
        bt = self.kart if self.kart and self.kart.get("bt") else None
        ok, hata = cikis_yaz(kablolu if hedef else None, bt, yazilim, self.durum.get("yazilim_kole", 0))
        if not ok:
            self.hata = hata
            if bt:
                self.kart = kablolu

    def _denetimleri_yukle(self):
        if self.kart is None:
            self.adaylar, self.denetim, self.yuzde = [], None, None
            self.yukleniyor = False
            self.bildir()
            return
        kart = self.kart

        def geri(kod, cikti):
            if kart is not self.kart:
                return
            self.yukleniyor = False
            self.adaylar = ses_denetimleri(denetimleri_ayristir(cikti)) if kod == 0 else []
            tercih = (self.durum.get("denetim") or {}).get(kart["kimlik"])
            self.denetim = next((d for d in self.adaylar if denetim_anahtari(d) == tercih),
                                self.adaylar[0] if self.adaylar else None)
            if self.denetim:
                self.yuzde, self.sessiz = denetim_degeri(self.denetim)
            else:
                self.yuzde, self.sessiz = None, False
            self.bildir()
            # Yazilim ses duzeyi acik ama denetim henuz yok (ilk acilis): ALSA denetimi ancak aygit bir kez
            # acilinca olusturur. Bir kez sessiz deneme calinir (aygit mesgulse sorun degil, sonra yine olusur).
            if (self.denetim is None and kart["kimlik"] in self.yazilim_kartlari()
                    and kart["kimlik"] not in self._yazilim_hazirlandi):
                self._yazilim_hazirlandi.add(kart["kimlik"])
                self._sessiz_deneme(lambda kod, _c: kod == 0 and self._denetimleri_yukle())
        self.c.calistir(["amixer", "-M"] + amixer_hedef(kart) + ["scontents"], geri)

    def _duzey_oku(self):
        if not self.kart or not self.denetim:
            return
        kart, d = self.kart, self.denetim

        def geri(kod, cikti):
            if kart is not self.kart or self._mesgul:
                return
            liste = denetimleri_ayristir(cikti) if kod == 0 else []
            if not liste:
                self._denetimleri_yukle()          # denetim kayboldu (kart degisti?)
                return
            yeni = denetim_degeri(liste[0])
            if yeni != (self.yuzde, self.sessiz):
                self.yuzde, self.sessiz = yeni
                self.bildir()
        self.c.calistir(["amixer", "-M"] + amixer_hedef(kart) + ["sget", denetim_kimligi(d)], geri)

    # ---- eylemler
    def _sset(self, args, sonra=None):
        if not self.kart or not self.denetim:
            return
        self._mesgul = True
        kart = self.kart

        def geri(kod, cikti):
            self._mesgul = False
            if kod != 0:
                self.hata = M("Ses düzeyi ayarlanamadı: %s", "Could not set the volume: %s") % cikti.strip()[-160:]
                self.bildir()
            if self._bekleyen is not None and kart is self.kart:
                y, self._bekleyen = self._bekleyen, None
                self.ayarla(y)
                return
            if sonra:
                sonra()
            self._duzey_oku()
        self.c.calistir(["amixer", "-M", "-q"] + amixer_hedef(kart)
                        + ["sset", denetim_kimligi(self.denetim)] + args, geri)

    def ayarla(self, yuzde):
        yuzde = max(0, min(100, int(round(yuzde))))
        if not self.denetim:
            return
        if self._mesgul:
            self._bekleyen = yuzde            # surukleme sirasinda yalniz son deger uygulanir
            self.yuzde = yuzde
            return
        if yuzde == self.yuzde and not self.sessiz:
            return
        ek = ["unmute"] if self.sessiz and anahtarli_ses(self.denetim) else []
        if self.sessiz and not anahtarli_ses(self.denetim):
            self.sessiz = False
        self.yuzde = yuzde
        if ek:
            self.sessiz = False
        self.bildir()
        self._sset(["%d%%" % yuzde] + ek)

    def adim(self, fark):
        if self.yuzde is not None:
            self.ayarla(self.yuzde + fark)

    def sessiz_degistir(self):
        d = self.denetim
        if not d:
            return
        if anahtarli_ses(d):
            self.sessiz = not self.sessiz
            self.bildir()
            self._sset(["mute" if self.sessiz else "unmute"])
            return
        onceki = self.durum.setdefault("sessiz_oncesi", {})
        anahtar = self.kart["kimlik"]
        if self.yuzde:                       # anahtari olmayan denetim: sessiz = %0, eski duzey saklanir
            onceki[anahtar] = self.yuzde
            self._kaydet()
            self.ayarla(0)
        else:
            self.ayarla(onceki.get(anahtar) or 50)

    def kart_sec(self, kimlik):
        yeni = next((k for k in self.kartlar if k["kimlik"] == kimlik), None)
        if self.elle or yeni is None or (self.kart and self.kart["kimlik"] == kimlik
                                         and (yeni.get("bt") or self.durum.get("kart") == kimlik)):
            return
        self.hata = ""
        self.durum["bt_haric"] = [k["kimlik"] for k in self.kartlar if k.get("bt") and k["kimlik"] != kimlik]
        if not yeni.get("bt"):
            self.durum["kart"] = kimlik
        self._kaydet()
        self._kart_belirle()
        self.yukleniyor = True
        self.bildir()
        self._denetimleri_yukle()

    def denetim_sec(self, anahtar):
        if not self.kart:
            return
        self.durum.setdefault("denetim", {})[self.kart["kimlik"]] = anahtar
        self._kaydet()
        self.denetim = next((d for d in self.adaylar if denetim_anahtari(d) == anahtar), self.denetim)
        if self.denetim:
            self.yuzde, self.sessiz = denetim_degeri(self.denetim)
        self.bildir()
        self._duzey_oku()

    def _sessiz_deneme(self, geri):
        """1 sn sessizlik calar: varsayilan cikisin gercekten acilabildigini dogrular (softvol denetimini de
        olusturur)."""
        self.c.calistir(["aplay", "-q", "-D", "default", "-t", "raw", "-f", "S16_LE", "-c", "2", "-r", "48000",
                         "-d", "1", "/dev/zero"], geri, zaman=8)

    def yazilim_ses(self, ac):
        """Donanim ses duzeyi olmayan karta ALSA softvol ekler/kaldirir. Deneme basarisizsa geri alir."""
        if not self.kart or self.kart.get("bt") or self.elle or self.yazilim_deneniyor:
            return
        kimlik = self.kart["kimlik"]
        liste = [k for k in self.yazilim_kartlari() if k != kimlik]
        self.hata = ""
        if not ac:
            self.durum["yazilim_ses"] = liste
            self._kaydet()
            self._kart_belirle()
            self.yukleniyor = True
            self.bildir()
            self._denetimleri_yukle()
            return
        self.durum["kart"] = kimlik           # softvol varsayilan cikisa baglidir: karti acikca sec
        self.durum["yazilim_ses"] = liste + [kimlik]
        self.yazilim_deneniyor = True
        self.bildir()
        self._yazilim_dene(kimlik, 0, "")

    def _yazilim_dene(self, kimlik, kole, son_hata):
        if kole >= len(YAZILIM_KOLELERI):
            # hicbir zincir calismadi: geri al
            self.durum["yazilim_ses"] = [k for k in self.yazilim_kartlari() if k != kimlik]
            self._kaydet()
            self._kart_belirle()
            self.yazilim_deneniyor = False
            self.hata = M("Yazılım ses düzeyi bu çıkışta çalışmadı ve geri alındı (ses çıkışı eski hâlinde). "
                          "Ayrıntı: %s", "Software volume did not work on this output and was undone (audio output "
                          "is as before). Details: %s") % (son_hata.strip().splitlines() or ["-"])[-1][:160]
            self.bildir()
            self._denetimleri_yukle()
            return
        self.durum["yazilim_kole"] = kole
        self._kaydet()
        kart = next((k for k in self.kartlar if k["kimlik"] == kimlik), None)
        ok, hata = cikis_yaz(kart, None, True, kole) if kart else (False, "kart yok")
        if not ok:
            self._yazilim_dene(kimlik, len(YAZILIM_KOLELERI), hata)
            return

        def geri(kod, cikti):
            if kod == 0:
                self.yazilim_deneniyor = False
                self._kart_belirle()
                self.yukleniyor = True
                self.bildir()
                self._denetimleri_yukle()
            else:
                self._yazilim_dene(kimlik, kole + 1, cikti)
        self._sessiz_deneme(geri)

    def alsamixer(self):
        ek = " " + " ".join(amixer_hedef(self.kart)) if self.kart else ""
        terminalde_ac("alsamixer -V all" + ek, M("Ses ayarları (alsamixer)", "Sound settings (alsamixer)"))

    # ---- gorunum yardimcilari
    def simge_adi(self):
        if self.kart is None:
            return simge_sec(["carotos-tepsi-ses-yok", "audio-volume-muted"])
        if self.denetim is None or self.yuzde is None:
            return simge_sec(["carotos-tepsi-ses-yuksek", "audio-volume-high"])
        if self.sessiz or self.yuzde == 0:
            return simge_sec(["carotos-tepsi-ses-sessiz", "audio-volume-muted"])
        seviye = "dusuk" if self.yuzde < 34 else "orta" if self.yuzde < 67 else "yuksek"
        return simge_sec(["carotos-tepsi-ses-" + seviye, "audio-volume-high"])

    def ipucu(self):
        if self.kart is None:
            return M("Ses kartı bulunamadı", "No sound card found")
        ad = kart_adi(self.kart, self.kartlar)
        if self.denetim is None or self.yuzde is None:
            if self.yukleniyor:
                return ad
            return "%s\n%s" % (ad, M("Ses düzeyi donanımla ayarlanamıyor", "Volume cannot be set in hardware"))
        if self.sessiz:
            return M("Ses: sessiz", "Volume: muted") + "\n" + ad
        return M("Ses: %%%d", "Volume: %d%%") % self.yuzde + "\n" + ad


# --------------------------------------------------------------------------- pencere yardimcilari
def kalin(metin):
    lb = Gtk.Label(xalign=0)
    lb.set_markup("<b>%s</b>" % GLib.markup_escape_text(metin))
    return lb


def soluk(metin, sar=True):
    lb = Gtk.Label(label=metin, xalign=0)
    lb.set_line_wrap(sar)
    lb.set_max_width_chars(44)
    lb.get_style_context().add_class("dim-label")
    return lb


def menu_bilgisi(metin, genislik=46):
    """Menude secilemeyen, satir kaydirmali aciklama ogesi."""
    oge = Gtk.MenuItem()
    lb = Gtk.Label(label=metin, xalign=0)
    lb.set_line_wrap(True)
    lb.set_max_width_chars(genislik)
    oge.add(lb)
    oge.set_sensitive(False)
    return oge


def simge_yanina(win, si):
    """Acilir pencereyi tepsi simgesinin hemen ustune/altina yerlestirir."""
    _min, dogal = win.get_preferred_size()
    gen, yuk = dogal.width, dogal.height
    try:
        ok, _ekran, alan, _yon = si.get_geometry()
    except Exception:
        ok = False
    ekran = Gdk.Display.get_default()
    if not ok:
        _s, px, py = ekran.get_default_seat().get_pointer().get_position()
        alan = Gdk.Rectangle()
        alan.x, alan.y, alan.width, alan.height = px, py, 1, 1
    mon = ekran.get_monitor_at_point(alan.x, alan.y).get_geometry()
    x = max(mon.x + 4, min(alan.x + alan.width // 2 - gen // 2, mon.x + mon.width - gen - 4))
    if alan.y > mon.y + mon.height // 2:
        y = alan.y - yuk - 6
    else:
        y = alan.y + alan.height + 6
    y = max(mon.y, min(y, mon.y + mon.height - yuk))
    win.move(x, y)


class AcilirPencere:
    """Kenarliksiz, odak kaybedince kapanan kucuk pencere (tepsi simgesinin yaninda)."""

    def __init__(self, icerik, si, kapaninca):
        self.kapaninca = kapaninca
        self.si = si
        self._yer_id = 0
        self.kilit = 0                       # acilir liste acikken odak kaybi yok sayilir
        w = self.w = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        w.set_decorated(False)
        w.set_resizable(False)
        w.set_skip_taskbar_hint(True)
        w.set_skip_pager_hint(True)
        w.set_keep_above(True)
        w.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        w.set_title(M("Ses düzeyi", "Volume"))
        cerceve = Gtk.Frame()
        cerceve.set_shadow_type(Gtk.ShadowType.OUT)
        cerceve.add(icerik)
        w.add(cerceve)
        w.connect("focus-out-event", self._odak)
        w.connect("key-press-event", lambda _w, e: e.keyval == Gdk.KEY_Escape and self.kapat())
        w.connect("destroy", lambda _w: self.kapaninca())
        cerceve.show_all()
        w.realize()
        simge_yanina(w, si)
        w.show()
        w.present()

    def yerlestir(self):
        """Icerik buyuyup kuculunce pencereyi yeniden boyutlandirip simgeye hizalar (alta tasmasin)."""
        if not self._yer_id:
            self._yer_id = GLib.idle_add(self._yerlestir)

    def _yerlestir(self):
        self._yer_id = 0
        _min, dogal = self.w.get_preferred_size()
        self.w.resize(dogal.width, dogal.height)
        simge_yanina(self.w, self.si)
        return False

    def _odak(self, *_a):
        if not self.kilit:
            GLib.timeout_add(120, self._odak_kontrol)
        return False

    def _odak_kontrol(self):
        if not self.kilit and not self.w.is_active():
            self.kapat()
        return False

    def kapat(self):
        self.w.destroy()
        return True


class SesPaneli:
    """Ses duzeyi kaydiricisi, sessiz dugmesi, cikis aygiti ve denetim secimi."""

    def __init__(self, model, acilir=None):
        self.m = model
        self.acilir = acilir            # AcilirPencere (odak kilidi icin) ya da None
        self._guncelliyor = False
        self._kart_imza = None
        self._denetim_imza = None
        k = self.kutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        k.set_border_width(14)

        ust = Gtk.Box(spacing=8)
        self.simge = Gtk.Image()
        ust.pack_start(self.simge, False, False, 0)
        ust.pack_start(kalin(M("Ses düzeyi", "Volume")), False, False, 0)
        self.yuzde_lb = Gtk.Label(xalign=1)
        ust.pack_end(self.yuzde_lb, False, False, 0)
        k.pack_start(ust, False, False, 0)

        satir = Gtk.Box(spacing=6)
        self.olcek = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.olcek.set_draw_value(False)
        self.olcek.set_size_request(250, -1)
        self.olcek.set_increments(5, 10)
        self.olcek.connect("value-changed", self._olcek_degisti)
        satir.pack_start(self.olcek, True, True, 0)
        self.sessiz_dg = Gtk.ToggleButton()
        self.sessiz_dg.set_tooltip_text(M("Sessiz", "Mute"))
        self.sessiz_dg.connect("toggled", self._sessiz)
        satir.pack_start(self.sessiz_dg, False, False, 0)
        k.pack_start(satir, False, False, 0)

        self.bilgi = soluk("")
        self.bilgi.set_no_show_all(True)
        k.pack_start(self.bilgi, False, False, 0)
        self.yazilim_dg = Gtk.Button()
        self.yazilim_dg.set_no_show_all(True)
        self.yazilim_dg.connect("clicked", self._yazilim)
        k.pack_start(self.yazilim_dg, False, False, 0)

        self.denetim_satiri = Gtk.Box(spacing=8)
        dlb = Gtk.Label(label=M("Denetim", "Control"), xalign=0)
        dlb.show()
        self.denetim_satiri.pack_start(dlb, False, False, 0)
        self.denetim_kutu = Gtk.ComboBoxText()
        self.denetim_kutu.set_tooltip_text(M("Bu çıkışta hangi ses düzeyi denetiminin kullanılacağı",
                                             "Which volume control to use on this output"))
        self.denetim_kutu.connect("changed", self._denetim_degisti)
        self.denetim_kutu.connect("notify::popup-shown", self._liste_acik)
        self.denetim_kutu.show()
        self.denetim_satiri.pack_start(self.denetim_kutu, True, True, 0)
        self.denetim_satiri.set_no_show_all(True)
        k.pack_start(self.denetim_satiri, False, False, 0)

        k.pack_start(Gtk.Separator(), False, False, 2)
        k.pack_start(kalin(M("Çıkış aygıtı", "Output device")), False, False, 0)
        self.kartlar_kutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        k.pack_start(self.kartlar_kutu, False, False, 0)
        self.hata_lb = soluk("")
        self.hata_lb.set_no_show_all(True)
        k.pack_start(self.hata_lb, False, False, 0)

        k.pack_start(Gtk.Separator(), False, False, 2)
        gelismis = Gtk.Button(label=M("Gelişmiş ses ayarları (alsamixer)", "Advanced sound settings (alsamixer)"))
        gelismis.set_relief(Gtk.ReliefStyle.NONE)
        gelismis.connect("clicked", self._alsamixer)
        k.pack_start(gelismis, False, False, 0)

        model.dinleyiciler.append(self.guncelle)
        k.connect("destroy", lambda _w: model.dinleyiciler.remove(self.guncelle)
                  if self.guncelle in model.dinleyiciler else None)
        self.guncelle()

    def _liste_acik(self, kutu, _p):
        if self.acilir:
            self.acilir.kilit = 1 if kutu.get_property("popup-shown") else 0

    def guncelle(self):
        m = self.m
        self._guncelliyor = True
        try:
            self.simge.set_from_icon_name(m.simge_adi(), Gtk.IconSize.LARGE_TOOLBAR)
            ayarlanir = m.denetim is not None and m.yuzde is not None
            self.olcek.set_sensitive(ayarlanir)
            self.sessiz_dg.set_sensitive(ayarlanir)
            if ayarlanir:
                if abs(self.olcek.get_value() - m.yuzde) >= 1 and not m._mesgul:
                    self.olcek.set_value(m.yuzde)
                self.yuzde_lb.set_text(M("Sessiz", "Muted") if m.sessiz else "%%%d" % m.yuzde if DIL == "tr"
                                       else "%d%%" % m.yuzde)
            else:
                self.yuzde_lb.set_text("–")
            self.sessiz_dg.set_active(bool(m.sessiz))
            self.sessiz_dg.set_image(Gtk.Image.new_from_icon_name(
                "carotos-tepsi-ses-sessiz" if m.sessiz else "carotos-tepsi-ses-yuksek", Gtk.IconSize.BUTTON))

            # bilgi + yazilim ses dugmesi
            yazilim_acik = bool(m.kart) and m.kart["kimlik"] in m.yazilim_kartlari()
            if m.kart is None:
                self._goster(self.bilgi, M("Ses kartı bulunamadı.", "No sound card found."))
                self.yazilim_dg.hide()
            elif m.yazilim_deneniyor:
                self._goster(self.bilgi, M("Yazılım ses düzeyi deneniyor…", "Trying software volume…"))
                self.yazilim_dg.hide()
            elif m.yukleniyor:
                self.bilgi.hide()
                self.yazilim_dg.hide()
            elif m.kart.get("bt"):
                self.bilgi.hide()
                self.yazilim_dg.hide()
            elif m.denetim is None:
                if yazilim_acik:
                    self._goster(self.bilgi, M("Yazılım ses düzeyi açık; ilk ses çalındığında etkinleşir.",
                                               "Software volume is on; it becomes active when sound first plays."))
                else:
                    self._goster(self.bilgi, M("Bu çıkışın ses düzeyi donanımla ayarlanamıyor. Ses düzeyini "
                                               "uygulama içinden ayarlayın ya da yazılım ses düzeyini açın.",
                                               "This output's volume cannot be set in hardware. Set the volume "
                                               "in the application, or turn on software volume."))
                self._yazilim_dugmesi(yazilim_acik)
            elif yazilim_acik:
                self._goster(self.bilgi, M("Yazılım ses düzeyi kullanılıyor (bu çıkışın donanım ses düzeyi yok).",
                                           "Using software volume (this output has no hardware volume)."))
                self._yazilim_dugmesi(True)
            else:
                self.bilgi.hide()
                self.yazilim_dg.hide()
            if m.elle:
                self._goster(self.hata_lb, M("~/.asoundrc dosyasında elle yazılmış bir varsayılan çıkış var; çıkış "
                                             "seçimi bu yüzden kapalı.", "~/.asoundrc sets a default output by hand, "
                                             "so output selection is disabled."))
            elif m.hata:
                self._goster(self.hata_lb, m.hata)
            else:
                self.hata_lb.hide()

            # denetim secimi (birden fazla aday varsa)
            imza = (m.kart and m.kart["kimlik"], tuple(denetim_anahtari(d) for d in m.adaylar))
            if imza != self._denetim_imza:
                self._denetim_imza = imza
                self.denetim_kutu.remove_all()
                for d in m.adaylar:
                    self.denetim_kutu.append(denetim_anahtari(d), d["ad"] if d["no"] == 0 else
                                             "%s %d" % (d["ad"], d["no"]))
            if m.denetim:
                self.denetim_kutu.set_active_id(denetim_anahtari(m.denetim))
            self.denetim_satiri.set_visible(len(m.adaylar) > 1)

            # cikis aygitlari (radyo dugmeleri)
            kimlik = (m.kart or {}).get("kimlik")
            kimza = (tuple((k["kimlik"], k["ad"]) for k in m.kartlar), kimlik, m.elle)
            if kimza != self._kart_imza:
                self._kart_imza = kimza
                for c in self.kartlar_kutu.get_children():
                    c.destroy()
                grup = None
                for kart in m.kartlar:
                    r = Gtk.RadioButton.new_with_label_from_widget(grup, kart_adi(kart, m.kartlar))
                    r.set_tooltip_text("Bluetooth, " + kart["bt"] if kart.get("bt") else
                                       "%s (%s, kart %d)" % (kart["uzun"] or kart["ad"], kart["kimlik"], kart["no"]))
                    grup = grup or r
                    r.set_active(kart["kimlik"] == kimlik)
                    r.set_sensitive(not m.elle)
                    r.connect("toggled", self._kart_degisti, kart["kimlik"])
                    self.kartlar_kutu.pack_start(r, False, False, 0)
                if not m.kartlar:
                    self.kartlar_kutu.pack_start(soluk("–"), False, False, 0)
                self.kartlar_kutu.show_all()
        finally:
            self._guncelliyor = False
        if self.acilir:
            self.acilir.yerlestir()

    def _goster(self, lb, metin):
        lb.set_text(metin)
        lb.show()

    def _yazilim_dugmesi(self, acik):
        self.yazilim_dg.set_label(M("Yazılım ses düzeyini kapat", "Turn off software volume") if acik else
                                  M("Yazılım ses düzeyini aç", "Turn on software volume"))
        self.yazilim_dg.set_tooltip_text(M(
            "ALSA softvol: sesi yazılımla kısar. Açılınca 1 saniyelik sessiz bir deneme çalınır; çalışmazsa "
            "ayar kendiliğinden geri alınır.", "ALSA softvol: lowers the volume in software. When turned on, one "
            "second of silence is played as a test; if it fails the setting is undone automatically."))
        self.yazilim_dg._acik = acik
        self.yazilim_dg.show()

    def _olcek_degisti(self, olcek):
        if not self._guncelliyor:
            self.m.ayarla(olcek.get_value())

    def _sessiz(self, dg):
        if not self._guncelliyor and bool(dg.get_active()) != bool(self.m.sessiz):
            self.m.sessiz_degistir()

    def _kart_degisti(self, r, kimlik):
        if not self._guncelliyor and r.get_active():
            self.m.kart_sec(kimlik)

    def _denetim_degisti(self, kutu):
        if not self._guncelliyor and kutu.get_active_id():
            self.m.denetim_sec(kutu.get_active_id())

    def _yazilim(self, dg):
        self.m.yazilim_ses(not getattr(dg, "_acik", False))

    def _alsamixer(self, _dg):
        self.m.alsamixer()
        if self.acilir:
            self.acilir.kapat()


# --------------------------------------------------------------------------- Bluetooth modeli
BLUEZ = "org.bluez"
ADAPTOR = "org.bluez.Adapter1"
AYGIT = "org.bluez.Device1"
AJAN_YOLU = "/org/carotos/tepsi/ajan"
AJAN_XML = """<node><interface name="org.bluez.Agent1">
<method name="Release"/>
<method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
<method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
<method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
<method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
<method name="RequestAuthorization"><arg type="o" direction="in"/></method>
<method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="Cancel"/>
</interface></node>"""

BT_HATALARI = {
    "AuthenticationFailed": ("Eşleştirme başarısız (PIN/onay yanlış).", "Pairing failed (wrong PIN/confirmation)."),
    "AuthenticationCanceled": ("Eşleştirme iptal edildi.", "Pairing was cancelled."),
    "AuthenticationRejected": ("Eşleştirme reddedildi.", "Pairing was rejected."),
    "AuthenticationTimeout": ("Eşleştirme zaman aşımına uğradı.", "Pairing timed out."),
    "ConnectionAttemptFailed": ("Aygıta ulaşılamadı. Açık ve yakında mı?", "Could not reach the device. Is it on "
                                "and nearby?"),
    "InProgress": ("Bu aygıtla zaten bir işlem sürüyor.", "An operation is already in progress for this device."),
    "NotReady": ("Bluetooth hazır değil (kapalı olabilir).", "Bluetooth is not ready (it may be off)."),
    "Blocked": ("Bluetooth rfkill ile engelli.", "Bluetooth is blocked by rfkill."),
    "DoesNotExist": ("Aygıt artık yok (kapsama dışına çıkmış olabilir).", "The device is gone (it may be out "
                     "of range)."),
    "br-connection-profile-unavailable": (
        "Bu aygıt türü için gereken hizmet çalışmıyor. Bluetooth kulaklık ve hoparlör için Mağaza › Servisler "
        "bölümünden “Bluetooth kulaklık ve hoparlör sesi” hizmetini açın.",
        "The service this device type needs is not running. For Bluetooth headphones and speakers, turn on "
        "“Bluetooth headphone and speaker audio” in Store › Services."),
    "br-connection-page-timeout": ("Aygıt yanıt vermedi. Açık ve eşleştirme kipinde mi?", "The device did not "
                                   "answer. Is it on and in pairing mode?"),
    "le-connection-abort-by-local": ("Bağlantı kurulamadı; aygıtı kapatıp açın ve yeniden deneyin.",
                                     "Could not connect; turn the device off and on and try again."),
}


def bt_hata_metni(e):
    ham = e.message if hasattr(e, "message") else str(e)
    try:
        uzak = Gio.DBusError.get_remote_error(e) or ""
    except Exception:
        uzak = ""
    govde = re.sub(r"^GDBus\.Error:[\w.]+:\s*", "", ham)
    for anahtar, (tr, en) in BT_HATALARI.items():
        if uzak.endswith("." + anahtar) or anahtar in govde:
            return M(tr, en)
    return govde or ham


def _deger(proxy, ad, varsayilan=None):
    if proxy is None:
        return varsayilan
    v = proxy.get_cached_property(ad)
    return v.unpack() if v is not None else varsayilan


class BluetoothModeli:
    def __init__(self, c):
        self.c = c
        self.dinleyiciler = []
        self.mgr = None
        self.conn = None
        self.hata = ""
        self.islemler = {}            # aygit yolu -> "Bağlanıyor…" gibi
        self.ajan_istekleri = {}      # Cancel icin acik ajan pencereleri
        self._ajan_kayit_id = 0
        self._ajan_kayitli = False
        self._tarama_id = 0
        self._bildir_id = 0
        self._yokla_id = 0
        self._sorun_ilk = 0          # bagdastirici takili ama BlueZ'de yok: ilk gorulme (monotonic us)
        self._baglan()

    # ---- baglanti
    def _baglan(self):
        tur = Gio.BusType.SESSION if os.environ.get("CAROTOS_TEPSI_BT_BUS") == "session" else Gio.BusType.SYSTEM
        try:
            self.conn = Gio.bus_get_sync(tur, None)
            self.mgr = Gio.DBusObjectManagerClient.new_sync(
                self.conn, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START, BLUEZ, "/", None, None, None)
        except GLib.Error as e:
            self.hata = e.message
            self.mgr = None
            self._yoklamayi_ayarla(True)
            return
        for sinyal in ("object-added", "object-removed", "interface-added", "interface-removed",
                       "interface-proxy-properties-changed"):
            self.mgr.connect(sinyal, self._degisti)
        self.mgr.connect("notify::name-owner", self._sahip_degisti)
        try:
            bilgi = Gio.DBusNodeInfo.new_for_xml(AJAN_XML).interfaces[0]
            self._ajan_kayit_id = self.conn.register_object(AJAN_YOLU, bilgi, self._ajan_cagri, None, None)
        except GLib.Error as e:
            self.hata = e.message
        self._sahip_degisti()

    def _sahip_degisti(self, *_a):
        self._ajan_kayitli = False
        if self.calisiyor():
            self._ajan_kaydet()
        self._yoklamayi_ayarla(not self.calisiyor())
        self._degisti()

    def _yoklamayi_ayarla(self, ac):
        # bluetoothd yokken (bagdastirici takili degilken hizmet baslamaz) yalniz sysfs'e bakilir: 10 sn'de bir
        if ac and not self._yokla_id:
            self._yokla_id = GLib.timeout_add_seconds(10, self._yokla)
        elif not ac and self._yokla_id:
            GLib.source_remove(self._yokla_id)
            self._yokla_id = 0

    def _yokla(self):
        self._degisti()
        return True

    def calisiyor(self):
        return self.mgr is not None and bool(self.mgr.get_name_owner())

    def _degisti(self, *_a):
        if not self._bildir_id:
            self._bildir_id = GLib.timeout_add(150, self._bildir)

    def _bildir(self):
        self._bildir_id = 0
        # bluetoothd calisiyor ama bagdastirici yokken de sysfs'e bakilir: takilan ama firmware'i yuklenemeyen
        # bagdastirici BlueZ'de hic gorunmez (D-Bus olayi gelmez)
        self._yoklamayi_ayarla(not self.calisiyor() or self.adaptor() is None)
        for f in list(self.dinleyiciler):
            f()
        return False

    def kapat(self):
        if self._ajan_kayitli:
            self._cagir("/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent",
                        GLib.Variant("(o)", (AJAN_YOLU,)))
        self._ajan_kayitli = False

    # ---- durum
    def adaptor(self):
        if not self.calisiyor():
            return None
        adaylar = sorted((o.get_object_path(), o.get_interface(ADAPTOR)) for o in self.mgr.get_objects()
                         if o.get_interface(ADAPTOR) is not None)
        return adaylar[0] if adaylar else None

    def aygitlar(self):
        ad = self.adaptor()
        if ad is None:
            return []
        sonuc = []
        for o in self.mgr.get_objects():
            p = o.get_interface(AYGIT)
            if p is None or _deger(p, "Adapter") != ad[0]:
                continue
            adres = _deger(p, "Address", "")
            sonuc.append({"yol": o.get_object_path(), "adres": adres,
                          "ad": _deger(p, "Alias") or _deger(p, "Name") or adres,
                          "adli": _deger(p, "Name") is not None,
                          "eslesmis": bool(_deger(p, "Paired", False)) or bool(_deger(p, "Bonded", False)),
                          "guvenilir": bool(_deger(p, "Trusted", False)),
                          "bagli": bool(_deger(p, "Connected", False)),
                          "simge": _deger(p, "Icon") or "", "rssi": _deger(p, "RSSI")})
        sonuc.sort(key=lambda a: (not a["bagli"], a["ad"].lower()))
        return sonuc

    def durum(self):
        """'yok' | 'calismiyor' | 'hizmet_yok' | 'engelli' | 'kapali' | 'acik' | 'bagli'"""
        if not self.calisiyor():
            if hci_var():
                return "hizmet_yok"
            return self._sorunlu() or "yok"
        ad = self.adaptor()
        if ad is None:
            return self._sorunlu() or "yok"
        self._sorun_ilk = 0
        if not _deger(ad[1], "Powered", False):
            _v, soft, hard = rfkill_durumu()
            return "engelli" if (soft or hard or _deger(ad[1], "PowerState") == "off-blocked") else "kapali"
        return "bagli" if any(a["bagli"] for a in self.aygitlar()) else "acik"

    SORUN_GECIKME_SN = 5

    def _sorunlu(self):
        """USB'de Bluetooth aygiti ya da sysfs'te hci var, BlueZ bagdastirici gostermiyor -> 'calismiyor'.
        Takildiktan hemen sonra bluetoothd'nin bagdastiriciyi eklemesi birkac saniye surer: o arada 'yok'."""
        if not (hci_var() or usb_bt_aygitlari()):
            self._sorun_ilk = 0
            return None
        simdi = GLib.get_monotonic_time()
        if not self._sorun_ilk:
            self._sorun_ilk = simdi
            GLib.timeout_add((self.SORUN_GECIKME_SN * 1000) + 300, lambda: self._degisti() and False)
        return "calismiyor" if simdi - self._sorun_ilk >= self.SORUN_GECIKME_SN * 1000000 else None

    def taraniyor(self):
        ad = self.adaptor()
        return bool(ad and _deger(ad[1], "Discovering", False))

    def adaptor_adi(self):
        ad = self.adaptor()
        return (_deger(ad[1], "Alias") or ad[0].rsplit("/", 1)[-1]) if ad else ""

    # ---- D-Bus cagrilari
    def _cagir(self, yol, arayuz, yontem, parametre=None, geri=None, zaman_ms=25000):
        if self.conn is None:
            if geri:
                geri(False, M("Bluetooth hizmetine bağlanılamadı.", "Could not connect to the Bluetooth service."))
            return

        def bitti(conn, sonuc):
            try:
                cevap = conn.call_finish(sonuc)
            except GLib.Error as e:
                if geri:
                    geri(False, bt_hata_metni(e))
                return
            if geri:
                geri(True, cevap)
        self.conn.call(BLUEZ, yol, arayuz, yontem, parametre, None, Gio.DBusCallFlags.NONE, zaman_ms, None, bitti)

    def _ozellik(self, yol, arayuz, ad, deger, geri=None):
        self._cagir(yol, "org.freedesktop.DBus.Properties", "Set", GLib.Variant("(ssv)", (arayuz, ad, deger)), geri)

    def _ajan_kaydet(self):
        def varsayilan(ok, _c):
            self._ajan_kayitli = ok

        def kaydedildi(ok, cevap):
            if ok or "AlreadyExists" in str(cevap):
                self._cagir("/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent",
                            GLib.Variant("(o)", (AJAN_YOLU,)), varsayilan)
        self._cagir("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent",
                    GLib.Variant("(os)", (AJAN_YOLU, "KeyboardDisplay")), kaydedildi)

    # ---- eylemler (geri(ok, mesaj))
    def guc(self, ac, geri):
        ad = self.adaptor()
        if ad is None:
            geri(False, M("Bluetooth bağdaştırıcısı yok.", "No Bluetooth adapter."))
            return
        if ac:
            _v, soft, hard = rfkill_durumu()
            if hard:
                geri(False, M("Bluetooth donanım anahtarıyla kapatılmış.", "Bluetooth is off by a hardware switch."))
                return
            if soft:
                self._rfkill_ac(lambda ok, msg: self._guc_yaz(ad[0], True, geri, False) if ok else geri(False, msg))
                return
        self._guc_yaz(ad[0], ac, geri, ac)

    def _guc_yaz(self, yol, ac, geri, rfkill_dene):
        def bitti(ok, cevap):
            if not ok and rfkill_dene and "rfkill" in str(cevap).lower():
                self._rfkill_ac(lambda ok2, msg: self._guc_yaz(yol, True, geri, False) if ok2 else geri(False, msg))
                return
            geri(ok, "" if ok else cevap)
        self._ozellik(yol, ADAPTOR, "Powered", GLib.Variant("b", ac), bitti)

    def _rfkill_ac(self, geri):
        def yetkili(kod, cikti):
            if kod == 0:
                GLib.timeout_add(700, lambda: geri(True, "") and False)     # bluetoothd'nin gormesi icin
            else:
                geri(False, M("Bluetooth engeli kaldırılamadı: %s", "Could not unblock Bluetooth: %s")
                     % (cikti.strip() or kod))

        def dogrudan(kod, _cikti):
            if kod == 0:
                yetkili(0, "")
                return
            # /dev/rfkill'e yazma izni yok (oturum etkin degil?): parola sorularak
            pk = sistem_yolu("pkexec") if sistem_yolu else None
            rf = sistem_yolu("rfkill") if sistem_yolu else None
            if not (pk and rf):
                geri(False, M("rfkill engeli kaldırılamadı (pkexec yok).", "Could not remove the rfkill block "
                              "(no pkexec)."))
                return
            self.c.calistir([pk, rf, "unblock", "bluetooth"], yetkili, zaman=120)
        self.c.calistir(["rfkill", "unblock", "bluetooth"], dogrudan)

    def hizmeti_baslat(self, geri):
        pk = sistem_yolu("pkexec") if sistem_yolu else None
        sc = sistem_yolu("systemctl") if sistem_yolu else None
        if not (pk and sc):
            geri(False, "pkexec/systemctl yok")
            return
        self.c.calistir([pk, sc, "start", "bluetooth.service"],
                        lambda kod, cikti: geri(kod == 0, cikti.strip()), zaman=120)

    def baglan(self, yol, geri):
        self._islem(yol, M("Bağlanıyor…", "Connecting…"))
        self._cagir(yol, AYGIT, "Connect", None, self._islem_bitti(yol, geri), 40000)

    def kes(self, yol, geri):
        self._islem(yol, M("Bağlantı kesiliyor…", "Disconnecting…"))
        self._cagir(yol, AYGIT, "Disconnect", None, self._islem_bitti(yol, geri))

    def unut(self, yol, geri):
        ad = self.adaptor()
        if ad is None:
            geri(False, "")
            return
        self._cagir(ad[0], ADAPTOR, "RemoveDevice", GLib.Variant("(o)", (yol,)), geri)

    def eslestir(self, yol, geri):
        """Eslestir -> Guven -> Baglan."""
        self._islem(yol, M("Eşleştiriliyor…", "Pairing…"))

        def baglandi(ok, cevap):
            self.islemler.pop(yol, None)
            self._degisti()
            geri(True, M("Eşleştirildi ve bağlandı.", "Paired and connected.") if ok else
                 M("Eşleştirildi, ancak bağlanamadı: %s", "Paired, but could not connect: %s") % cevap)

        def guvenildi(_ok, _c):
            self._islem(yol, M("Bağlanıyor…", "Connecting…"))
            self._cagir(yol, AYGIT, "Connect", None, baglandi, 40000)

        def eslesti(ok, cevap):
            pencere = self.ajan_istekleri.pop(yol, None)
            if isinstance(pencere, Gtk.MessageDialog):    # "aygitta su kodu yazin" penceresi artik gereksiz
                pencere.destroy()
            if not ok and "AlreadyExists" not in str(cevap):
                self.islemler.pop(yol, None)
                self._degisti()
                geri(False, cevap)
                return
            self._ozellik(yol, AYGIT, "Trusted", GLib.Variant("b", True), guvenildi)
        self._cagir(yol, AYGIT, "Pair", None, eslesti, 90000)

    def _islem(self, yol, metin):
        self.islemler[yol] = metin
        self._degisti()

    def _islem_bitti(self, yol, geri):
        def f(ok, cevap):
            self.islemler.pop(yol, None)
            self._degisti()
            geri(ok, "" if ok else cevap)
        return f

    def tarama_baslat(self, sure=20):
        ad = self.adaptor()
        if ad is None:
            return
        self._cagir(ad[0], ADAPTOR, "StartDiscovery")
        if self._tarama_id:
            GLib.source_remove(self._tarama_id)
        self._tarama_id = GLib.timeout_add_seconds(sure, self.tarama_durdur)

    def tarama_durdur(self):
        if self._tarama_id:
            GLib.source_remove(self._tarama_id)
            self._tarama_id = 0
        ad = self.adaptor()
        if ad is not None and _deger(ad[1], "Discovering", False):
            self._cagir(ad[0], ADAPTOR, "StopDiscovery")
        return False

    # ---- eslestirme ajani (bluetoothd cagirir)
    def _aygit_adi(self, yol):
        o = self.mgr.get_object(yol) if self.mgr else None
        p = o.get_interface(AYGIT) if o else None
        return _deger(p, "Alias") or _deger(p, "Address") or yol.rsplit("/", 1)[-1]

    def _ajan_cagri(self, _conn, gonderen, _yol, _arayuz, yontem, prm, cagri):
        if self.mgr is None or gonderen != self.mgr.get_name_owner():
            cagri.return_dbus_error("org.bluez.Error.Rejected", "yetkisiz")
            return
        a = prm.unpack() if prm is not None else ()
        if yontem == "Release":
            self._ajan_kayitli = False
            cagri.return_value(None)
        elif yontem == "Cancel":
            for pencere in list(self.ajan_istekleri.values()):
                pencere.destroy()
            self.ajan_istekleri.clear()
            cagri.return_value(None)
        elif yontem == "DisplayPinCode":
            self._bilgi_penceresi(a[0], M("%s aygıtında şu PIN'i yazıp Enter'a basın:",
                                          "Type this PIN on %s and press Enter:") % self._aygit_adi(a[0]), a[1])
            cagri.return_value(None)
        elif yontem == "DisplayPasskey":
            self._bilgi_penceresi(a[0], M("%s aygıtında şu kodu yazıp Enter'a basın:",
                                          "Type this code on %s and press Enter:") % self._aygit_adi(a[0]),
                                  "%06d" % a[1])
            cagri.return_value(None)
        elif yontem == "RequestConfirmation":
            self._soru(a[0], cagri, M("%s ile eşleştirme", "Pairing with %s") % self._aygit_adi(a[0]),
                       M("Aygıtta şu kod görünüyor mu?\n\n<big><b>%06d</b></big>", "Does the device show this code?"
                         "\n\n<big><b>%06d</b></big>") % a[1], None)
        elif yontem == "RequestAuthorization":
            self._soru(a[0], cagri, M("Eşleştirme isteği", "Pairing request"),
                       M("%s eşleşmek istiyor. İzin verilsin mi?", "%s wants to pair. Allow?")
                       % GLib.markup_escape_text(self._aygit_adi(a[0])), None)
        elif yontem == "AuthorizeService":
            o = self.mgr.get_object(a[0])
            if o and _deger(o.get_interface(AYGIT), "Trusted", False):
                cagri.return_value(None)
            else:
                self._soru(a[0], cagri, M("Bağlantı isteği", "Connection request"),
                           M("%s bir hizmete bağlanmak istiyor. İzin verilsin mi?",
                             "%s wants to connect to a service. Allow?")
                           % GLib.markup_escape_text(self._aygit_adi(a[0])), None)
        elif yontem == "RequestPinCode":
            self._soru(a[0], cagri, M("%s için PIN", "PIN for %s") % self._aygit_adi(a[0]),
                       M("Aygıtın PIN kodunu yazın (çoğu kulaklık ve hoparlörde 0000 ya da 1234).",
                         "Enter the device PIN (0000 or 1234 on most headsets and speakers)."), "s")
        elif yontem == "RequestPasskey":
            self._soru(a[0], cagri, M("%s için kod", "Passkey for %s") % self._aygit_adi(a[0]),
                       M("Aygıtta görünen 6 haneli kodu yazın.", "Enter the 6-digit code shown on the device."), "u")
        else:
            cagri.return_dbus_error("org.bluez.Error.Rejected", "bilinmeyen")

    def _bilgi_penceresi(self, yol, metin, kod):
        eski = self.ajan_istekleri.get(yol)
        if isinstance(eski, Gtk.MessageDialog):       # DisplayPasskey her tus basisinda yeniden cagrilir
            eski.format_secondary_markup("%s\n\n<big><b>%s</b></big>" % (GLib.markup_escape_text(metin),
                                                                         GLib.markup_escape_text(str(kod))))
            return
        d = Gtk.MessageDialog(message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.CLOSE,
                              text=M("Bluetooth eşleştirme", "Bluetooth pairing"))
        d.format_secondary_markup("%s\n\n<big><b>%s</b></big>" % (GLib.markup_escape_text(metin),
                                                                  GLib.markup_escape_text(str(kod))))
        d.set_keep_above(True)
        d.connect("response", lambda w, _r: w.destroy())
        d.connect("destroy", lambda w: self.ajan_istekleri.pop(yol, None))
        self.ajan_istekleri[yol] = d
        d.show_all()

    def _soru(self, yol, cagri, baslik, metin_markup, giris):
        d = Gtk.Dialog(title=M("Bluetooth", "Bluetooth"))
        d.set_keep_above(True)
        d.set_position(Gtk.WindowPosition.CENTER)
        d.set_border_width(10)
        kutu = d.get_content_area()
        kutu.set_spacing(8)
        kutu.pack_start(kalin(baslik), False, False, 0)
        lb = Gtk.Label(xalign=0)
        lb.set_markup(metin_markup)
        lb.set_line_wrap(True)
        lb.set_max_width_chars(46)
        kutu.pack_start(lb, False, False, 0)
        gir = None
        if giris:
            gir = Gtk.Entry()
            gir.set_activates_default(True)
            if giris == "s":
                gir.set_text("0000")
            else:
                gir.set_max_length(6)
                gir.set_input_purpose(Gtk.InputPurpose.DIGITS)
            kutu.pack_start(gir, False, False, 0)
        d.add_button(M("Reddet", "Reject") if not giris else M("İptal", "Cancel"), Gtk.ResponseType.CANCEL)
        d.add_button(M("Evet, eşleştir", "Yes, pair") if not giris else M("Tamam", "OK"), Gtk.ResponseType.OK)
        d.set_default_response(Gtk.ResponseType.OK)
        durum = {"cevaplandi": False}

        def cevap(w, r):
            if durum["cevaplandi"]:
                return
            durum["cevaplandi"] = True
            if r == Gtk.ResponseType.OK:
                if giris == "s":
                    cagri.return_value(GLib.Variant("(s)", (gir.get_text().strip()[:16],)))
                elif giris == "u":
                    metin = gir.get_text().strip()
                    if metin.isdigit() and len(metin) <= 6:
                        cagri.return_value(GLib.Variant("(u)", (int(metin),)))
                    else:
                        cagri.return_dbus_error("org.bluez.Error.Rejected", "gecersiz kod")
                else:
                    cagri.return_value(None)
            else:
                cagri.return_dbus_error("org.bluez.Error.Rejected", "kullanici reddetti")
            w.destroy()

        def yok_edildi(w):
            self.ajan_istekleri.pop(yol, None)
            if not durum["cevaplandi"]:       # Cancel ya da pencere kapatildi
                durum["cevaplandi"] = True
                cagri.return_dbus_error("org.bluez.Error.Canceled", "iptal")
        d.connect("response", cevap)
        d.connect("destroy", yok_edildi)
        self.ajan_istekleri[yol] = d
        d.show_all()
        d.present()

    # ---- gorunum
    def simge_adi(self):
        d = self.durum()
        ad = {"yok": "yok", "hizmet_yok": "yok", "calismiyor": "yok", "kapali": "kapali", "engelli": "kapali",
              "bagli": "bagli"}.get(d, "acik")
        return simge_sec(["carotos-tepsi-bt-" + ad, "bluetooth"])

    def ipucu(self):
        d = self.durum()
        if d == "yok":
            return M("Bluetooth bağdaştırıcısı yok", "No Bluetooth adapter")
        if d == "hizmet_yok":
            return M("Bluetooth hizmeti çalışmıyor", "Bluetooth service is not running")
        if d == "calismiyor":
            return M("Bluetooth bağdaştırıcısı çalıştırılamadı", "The Bluetooth adapter could not be started")
        if d == "engelli":
            return M("Bluetooth kapalı (rfkill)", "Bluetooth off (rfkill)")
        if d == "kapali":
            return M("Bluetooth kapalı", "Bluetooth off")
        bagli = [a["ad"] for a in self.aygitlar() if a["bagli"]]
        if bagli:
            return M("Bluetooth: %d aygıt bağlı", "Bluetooth: %d device(s) connected") % len(bagli) + \
                "\n" + "\n".join(bagli[:6])
        return M("Bluetooth açık", "Bluetooth on")


# --------------------------------------------------------------------------- Bluetooth penceresi
class BluetoothPenceresi:
    def __init__(self, model, kapaninca):
        self.m = model
        self.kapaninca = kapaninca
        self._yenile_id = 0
        self._guncelliyor = False
        w = self.w = Gtk.Window(title=M("Bluetooth aygıtları", "Bluetooth devices"))
        w.set_default_size(440, 500)
        w.set_icon_name("carotos-tepsi-bt-acik")
        w.set_position(Gtk.WindowPosition.CENTER)
        w.connect("destroy", self._kapandi)
        w.connect("key-press-event", lambda _w, e: e.keyval == Gdk.KEY_Escape and w.destroy())
        k = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        k.set_border_width(14)
        w.add(k)

        ust = Gtk.Box(spacing=10)
        self.simge = Gtk.Image()
        ust.pack_start(self.simge, False, False, 0)
        sutun = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sutun.pack_start(kalin("Bluetooth"), False, False, 0)
        self.durum_lb = soluk("")
        sutun.pack_start(self.durum_lb, False, False, 0)
        ust.pack_start(sutun, True, True, 0)
        self.anahtar = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.anahtar.connect("notify::active", self._guc)
        ust.pack_end(self.anahtar, False, False, 0)
        self.hizmet_dg = Gtk.Button(label=M("Hizmeti başlat", "Start service"), valign=Gtk.Align.CENTER)
        self.hizmet_dg.connect("clicked", self._hizmet)
        self.hizmet_dg.set_no_show_all(True)
        ust.pack_end(self.hizmet_dg, False, False, 0)
        k.pack_start(ust, False, False, 0)

        kay = Gtk.ScrolledWindow()
        kay.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        ic = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        kay.add(ic)
        k.pack_start(kay, True, True, 0)

        ic.pack_start(kalin(M("Eşleşmiş aygıtlar", "Paired devices")), False, False, 0)
        self.eslesmis = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        bos = soluk(M("Eşleşmiş aygıt yok.", "No paired devices."))
        self.eslesmis.set_placeholder(bos)
        bos.show()
        ic.pack_start(self.eslesmis, False, False, 0)

        tb = Gtk.Box(spacing=8)
        tb.pack_start(kalin(M("Yakındaki aygıtlar", "Nearby devices")), False, False, 0)
        self.spinner = Gtk.Spinner()
        tb.pack_start(self.spinner, False, False, 0)
        self.ara_dg = Gtk.Button(label=M("Ara", "Search"))
        self.ara_dg.connect("clicked", self._ara)
        tb.pack_end(self.ara_dg, False, False, 0)
        ic.pack_start(tb, False, False, 8)
        self.yakin = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.yakin_bos = soluk(M("Aygıtınızı eşleştirme kipine alın ve “Ara”ya basın.",
                                 "Put your device in pairing mode and press “Search”."))
        self.yakin.set_placeholder(self.yakin_bos)
        self.yakin_bos.show()
        ic.pack_start(self.yakin, False, False, 0)

        alt = Gtk.Box(spacing=8)
        self.mesaj = soluk("")              # sonuc/hata iletisi altta: liste satirlari kaymaz
        self.mesaj.set_max_width_chars(40)
        self.mesaj.set_no_show_all(True)
        alt.pack_start(self.mesaj, True, True, 0)
        kapat = Gtk.Button(label=M("Kapat", "Close"), valign=Gtk.Align.END)
        kapat.connect("clicked", lambda _b: w.destroy())
        alt.pack_end(kapat, False, False, 0)
        k.pack_start(alt, False, False, 0)

        model.dinleyiciler.append(self._degisti)
        self._yok_mesaji = False
        w.show_all()
        self.guncelle()

    def _kapandi(self, _w):
        if self._degisti in self.m.dinleyiciler:
            self.m.dinleyiciler.remove(self._degisti)
        if self._yenile_id:
            GLib.source_remove(self._yenile_id)
        self.m.tarama_durdur()
        self.kapaninca()

    def _degisti(self):
        if not self._yenile_id:
            self._yenile_id = GLib.timeout_add(400, self._zamanli)

    def _zamanli(self):
        self._yenile_id = 0
        self.guncelle()
        return False

    def mesaj_goster(self, metin):
        self.mesaj.set_text(metin or "")
        self.mesaj.set_visible(bool(metin))

    def guncelle(self):
        m = self.m
        d = m.durum()
        self._guncelliyor = True
        self.simge.set_from_icon_name(m.simge_adi(), Gtk.IconSize.DND)
        if d in ("acik", "bagli"):
            n = sum(1 for a in m.aygitlar() if a["bagli"])
            metin = (M("Açık, %d aygıt bağlı", "On, %d device(s) connected") % n if n else M("Açık", "On")) + \
                " · " + m.adaptor_adi()
        elif d in ("kapali", "engelli"):
            metin = m.ipucu() + " · " + m.adaptor_adi()
        else:
            metin = m.ipucu()
        self.durum_lb.set_text(metin)
        acik = d in ("acik", "bagli")
        self.anahtar.set_active(acik)
        self.anahtar.set_visible(d not in ("yok", "hizmet_yok", "calismiyor"))
        self.hizmet_dg.set_visible(d == "hizmet_yok")
        if d == "yok":
            self.mesaj_goster(M("USB Bluetooth bağdaştırıcısını takın; birkaç saniye içinde burada görünür.",
                                "Plug in a USB Bluetooth adapter; it appears here within a few seconds."))
            self._yok_mesaji = True
        elif d == "calismiyor":
            self.mesaj_goster(bt_sorun_metni())
            self._yok_mesaji = True
        elif self._yok_mesaji:
            self._yok_mesaji = False
            self.mesaj_goster("")
        self._guncelliyor = False
        taraniyor = m.taraniyor()
        self.ara_dg.set_sensitive(acik)
        self.ara_dg.set_label(M("Durdur", "Stop") if taraniyor else M("Ara", "Search"))
        if taraniyor:
            self.spinner.start()
            self.yakin_bos.set_text(M("Aranıyor…", "Searching…"))
        else:
            self.spinner.stop()
            self.yakin_bos.set_text(M("Aygıtınızı eşleştirme kipine alın ve “Ara”ya basın.",
                                      "Put your device in pairing mode and press “Search”."))
        for lb in (self.eslesmis, self.yakin):
            for c in lb.get_children():
                c.destroy()
        for a in m.aygitlar():
            if a["eslesmis"]:
                self.eslesmis.add(self._satir(a, acik))
            elif a["adli"] or taraniyor:
                self.yakin.add(self._satir(a, acik))
        self.eslesmis.show_all()
        self.yakin.show_all()

    def _satir(self, a, acik):
        s = Gtk.Box(spacing=8)
        s.set_border_width(4)
        s.pack_start(Gtk.Image.new_from_icon_name(aygit_simgesi(a["simge"]), Gtk.IconSize.LARGE_TOOLBAR), False, False, 0)
        sutun = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        ad = Gtk.Label(label=a["ad"], xalign=0)
        ad.set_ellipsize(Pango.EllipsizeMode.END)
        sutun.pack_start(ad, False, False, 0)
        if a["yol"] in self.m.islemler:
            alt = self.m.islemler[a["yol"]]
        elif a["eslesmis"]:
            alt = M("Bağlı", "Connected") if a["bagli"] else M("Bağlı değil", "Not connected")
        else:
            alt = a["adres"] + ("  ·  %d dBm" % a["rssi"] if isinstance(a["rssi"], int) else "")
        sutun.pack_start(soluk(alt, sar=False), False, False, 0)
        s.pack_start(sutun, True, True, 0)
        mesgul = a["yol"] in self.m.islemler
        if a["eslesmis"]:
            unut = Gtk.Button(label=M("Unut", "Forget"))
            unut.set_tooltip_text(M("Aygıtı unut (eşleşmeyi kaldır)", "Forget device (remove pairing)"))
            unut.set_valign(Gtk.Align.CENTER)
            unut.connect("clicked", self._unut, a)
            unut.set_sensitive(not mesgul)
            s.pack_end(unut, False, False, 0)
            dg = Gtk.Button(label=M("Bağlantıyı kes", "Disconnect") if a["bagli"] else M("Bağlan", "Connect"))
            dg.connect("clicked", self._baglan_kes, a)
        else:
            dg = Gtk.Button(label=M("Eşleştir", "Pair"))
            dg.connect("clicked", self._eslestir, a)
        dg.set_sensitive(acik and not mesgul)
        dg.set_valign(Gtk.Align.CENTER)
        s.pack_end(dg, False, False, 0)
        return s

    def _sonuc(self, ok, mesaj):
        self.mesaj_goster(mesaj if mesaj else "")
        self.guncelle()

    def _guc(self, sw, _p):
        if self._guncelliyor:
            return
        self.m.guc(sw.get_active(), self._sonuc)

    def _hizmet(self, _b):
        self.m.hizmeti_baslat(lambda ok, msg: self.mesaj_goster("" if ok else msg))

    def _ara(self, _b):
        if self.m.taraniyor():
            self.m.tarama_durdur()
        else:
            self.mesaj_goster("")
            self.m.tarama_baslat(20)

    def _baglan_kes(self, _b, a):
        self.mesaj_goster("")
        (self.m.kes if a["bagli"] else self.m.baglan)(a["yol"], self._sonuc)

    def _eslestir(self, _b, a):
        self.m.tarama_durdur()        # tarama surerken eslestirme bircok bagdastiricida basarisiz olur
        self.mesaj_goster("")
        self.m.eslestir(a["yol"], self._sonuc)

    def _unut(self, _b, a):
        d = Gtk.MessageDialog(transient_for=self.w, modal=True, message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.OK_CANCEL,
                              text=M("“%s” unutulsun mu?", "Forget “%s”?") % a["ad"])
        d.format_secondary_text(M("Yeniden kullanmak için aygıtı tekrar eşleştirmeniz gerekir.",
                                  "You will need to pair the device again to use it."))
        d.set_default_response(Gtk.ResponseType.OK)
        r = d.run()
        d.destroy()
        if r == Gtk.ResponseType.OK:
            self.m.unut(a["yol"], self._sonuc)


# =========================================================================== Ag (NetworkManager)
NM = "org.freedesktop.NetworkManager"
NM_YOL = "/org/freedesktop/NetworkManager"
NM_AYGIT = NM + ".Device"
NM_KABLOSUZ = NM + ".Device.Wireless"
NM_KABLOLU = NM + ".Device.Wired"
NM_ERISIM = NM + ".AccessPoint"
NM_ETKIN = NM + ".Connection.Active"
NM_IP4 = NM + ".IP4Config"
NM_BAGLANTI = NM + ".Settings.Connection"
NM_AJAN_YOLU = NM_YOL + "/SecretAgent"
NM_AJAN_HATA = NM + ".SecretAgent."
NM_IZIN_SISTEM = NM + ".settings.modify.system"
NM_AJAN_XML = """<node><interface name="org.freedesktop.NetworkManager.SecretAgent">
<method name="GetSecrets"><arg type="a{sa{sv}}" direction="in"/><arg type="o" direction="in"/><arg type="s" direction="in"/>
<arg type="as" direction="in"/><arg type="u" direction="in"/><arg type="a{sa{sv}}" direction="out"/></method>
<method name="CancelGetSecrets"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="SaveSecrets"><arg type="a{sa{sv}}" direction="in"/><arg type="o" direction="in"/></method>
<method name="DeleteSecrets"><arg type="a{sa{sv}}" direction="in"/><arg type="o" direction="in"/></method>
</interface></node>"""
TUR_KABLOLU, TUR_WIFI = 1, 2                       # NMDeviceType
AYGIT_KULLANILAMAZ, AYGIT_ETKIN, AYGIT_BASARISIZ = 20, 100, 120     # NMDeviceState
ETKIN_BAGLANIYOR, ETKIN_BAGLI, ETKIN_BITTI = 1, 2, 4                # NMActiveConnectionState
AJAN_ETKILESIM, AJAN_YENI_ISTE = 0x1, 0x2                           # NMSecretAgentGetSecretsFlags
WIFI_TURU = "802-11-wireless"
AG_MENU_EN_COK = 10
# NM80211ApSecurityFlags (anahtar yonetimi bitleri) ve NM80211ApFlags.PRIVACY
KM_PSK, KM_8021X, KM_SAE, KM_OWE, KM_OWE_TM, KM_SUITEB = 0x100, 0x200, 0x400, 0x800, 0x1000, 0x2000
AP_GIZLILIK = 0x1

# NMDeviceStateReason -> ileti (yalniz kullanicinin anlayip bir sey yapabilecegi nedenler)
AYGIT_NEDENLERI = {
    4: ("Bağlantı yapılandırılamadı.", "The connection could not be configured."),
    5: ("Ağa bağlanıldı ama IP adresi alınamadı (DHCP yanıt vermedi).",
        "Connected to the network but no IP address was obtained (DHCP did not answer)."),
    6: ("IP adresinin süresi doldu ve yenilenemedi.", "The IP address expired and could not be renewed."),
    7: ("Parola gerekli ya da yanlış.", "A password is required or it is wrong."),
    8: ("Wi-Fi doğrulaması başarısız: parola yanlış olabilir.", "Wi-Fi authentication failed: the password "
        "may be wrong."),
    9: ("Wi-Fi ayarları geçersiz (wpa_supplicant ayarı reddetti).", "The Wi-Fi settings are invalid "
        "(wpa_supplicant rejected them)."),
    10: ("Wi-Fi doğrulaması başarısız.", "Wi-Fi authentication failed."),
    11: ("Ağ zamanında yanıt vermedi: parola yanlış ya da sinyal zayıf olabilir.",
         "The network did not answer in time: the password may be wrong or the signal weak."),
    15: ("IP adresi alınamadı (DHCP başlatılamadı).", "No IP address (DHCP could not start)."),
    16: ("IP adresi alınamadı (DHCP hatası).", "No IP address (DHCP error)."),
    17: ("IP adresi alınamadı (DHCP başarısız).", "No IP address (DHCP failed)."),
    35: ("Ağ bağdaştırıcısının firmware'i eksik.", "The network adapter's firmware is missing."),
    40: ("Kablo takılı değil.", "The cable is not plugged in."),
    53: ("Ağ bulunamadı: kapsama dışında olabilir.", "Network not found: it may be out of range."),
}
# NMActiveConnectionStateReason -> ileti (aygit nedeni yoksa)
ETKIN_NEDENLERI = {
    5: ("IP adresi alınamadı.", "No IP address was obtained."),
    6: ("Bağlantı zaman aşımına uğradı.", "The connection timed out."),
    9: ("Parola girilmedi.", "No password was given."),
    10: ("Oturum açma başarısız.", "Login failed."),
    11: ("Bağlantı ayarı silindi.", "The connection profile was removed."),
    14: ("Ağ bağdaştırıcısı çıkarıldı.", "The network adapter was removed."),
}


def _bayt(v):
    try:
        return bytes(v or b"")
    except (TypeError, ValueError):
        return b""


def ssid_metni(ssid):
    return _bayt(ssid).rstrip(b"\0").decode("utf-8", "replace")


def ap_guvenligi(bayrak, wpa, rsn):
    """-> 'acik' | 'owe' | 'wpa-psk' | 'sae' | 'kurumsal' | 'wep'"""
    her = (wpa or 0) | (rsn or 0)
    if her & (KM_8021X | KM_SUITEB):
        return "kurumsal"
    if her & KM_PSK:
        return "wpa-psk"              # WPA3 gecis kipi (PSK + SAE) de: wpa-psk ile baglanilir
    if (rsn or 0) & KM_SAE:
        return "sae"                  # yalniz WPA3
    if (rsn or 0) & (KM_OWE | KM_OWE_TM):
        return "owe"                  # "gelismis acik ag" (sifreli, parolasiz)
    if (bayrak or 0) & AP_GIZLILIK:
        return "wep" if not her else "kurumsal"
    return "acik"


def guvenlik_metni(g):
    return {"acik": M("Açık ağ (şifresiz)", "Open network (unencrypted)"),
            "owe": M("Açık ağ (şifreli, parolasız)", "Open network (encrypted, no password)"),
            "wpa-psk": M("WPA/WPA2 kişisel", "WPA/WPA2 personal"),
            "sae": M("WPA3 kişisel", "WPA3 personal"),
            "kurumsal": M("Kurumsal (802.1X)", "Enterprise (802.1X)"),
            "wep": M("WEP (eski, güvensiz)", "WEP (old, insecure)")}.get(g, g)


def sinyal_kademe(guc):
    """nm-applet ile ayni esikler: >80 mukemmel, >55 iyi, >30 orta, digerleri zayif."""
    return 4 if guc > 80 else 3 if guc > 55 else 2 if guc > 30 else 1


def ag_simgesi(ag):
    return "carotos-tepsi-ag-wifi-%d%s" % (sinyal_kademe(ag["guc"]),
                                           "" if ag["guvenlik"] in ("acik", "owe") else "-kilit")


def yuzde(n):
    return M("%%%d", "%d%%") % n


def parola_sorunu(anahtar, parola):
    """Parola gecerli ise None, degilse aciklama."""
    if anahtar == "wpa-psk":
        if len(parola) == 64 and all(c in "0123456789abcdefABCDEF" for c in parola):
            return None
        if not 8 <= len(parola) <= 63:
            return M("WPA parolası 8 ile 63 karakter arasında olmalı.", "A WPA password must be 8 to 63 "
                     "characters long.")
        if any(not (32 <= ord(c) < 127) for c in parola):
            return M("WPA parolasında yalnız İngilizce harf, rakam ve noktalama kullanılabilir.",
                     "A WPA password may contain only ASCII letters, digits and punctuation.")
    elif anahtar == "sae" and not parola:
        return M("Parola boş olamaz.", "The password cannot be empty.")
    return None


def nm_hata_metni(e):
    ham = e.message if hasattr(e, "message") else str(e)
    try:
        uzak = Gio.DBusError.get_remote_error(e) or ""
    except Exception:
        uzak = ""
    govde = re.sub(r"^GDBus\.Error:[\w.]+:\s*", "", ham)
    kucuk = govde.lower()
    if uzak.endswith(("PermissionDenied", "NotAuthorized")) or "not authorized" in kucuk or "insufficient" in kucuk:
        return M("Bu işlem için yetki yok.", "Not authorized for this operation.")
    if ".psk" in kucuk:
        return M("Parola geçersiz (WPA: 8-63 karakter).", "Invalid password (WPA: 8-63 characters).")
    if uzak.endswith(("ServiceUnknown", "NameHasNoOwner")):
        return M("Ağ hizmeti (NetworkManager) çalışmıyor.", "The network service (NetworkManager) is not running.")
    if uzak.endswith(("UnknownConnection", "UnknownDevice", "UnknownMethod")):
        return M("Bağlantı ya da aygıt artık yok.", "The connection or device is gone.")
    if "no suitable" in kucuk or "not available" in kucuk:
        return M("Bu aygıt için kullanılabilir bağlantı yok (kablo takılı mı?).",
                 "No connection is available for this device (is the cable plugged in?).")
    return govde or ham


def baglanti_hata_metni(etkin_nedeni, aygit_nedeni):
    if aygit_nedeni in AYGIT_NEDENLERI:
        return M(*AYGIT_NEDENLERI[aygit_nedeni])
    if etkin_nedeni in ETKIN_NEDENLERI:
        return M(*ETKIN_NEDENLERI[etkin_nedeni])
    return M("Bağlantı kurulamadı (neden kodu %d/%d).", "Could not connect (reason code %d/%d).") % (
        etkin_nedeni, aygit_nedeni)


def _ayar_sozlugu(v):
    """GetSettings sonucu (a{sa{sv}} Variant) -> {ayar: {ozellik: GLib.Variant}} (Update icin tur korunur)."""
    d = {}
    for i in range(v.n_children()):
        g = v.get_child_value(i)
        ic = g.get_child_value(1)
        d[g.get_child_value(0).get_string()] = {
            ic.get_child_value(j).get_child_value(0).get_string(): ic.get_child_value(j).get_child_value(1).get_variant()
            for j in range(ic.n_children())}
    return d


def kullanici_adi():
    import pwd
    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return os.environ.get("USER", "")


class AgModeli:
    """NetworkManager durumu ve islemleri. Tum cagrilar zaman uyumsuz; geri(ok, mesaj, parola_hatasi)."""

    def __init__(self, c):
        self.c = c
        self.dinleyiciler = []
        self.mgr = None
        self.conn = None
        self.hata = ""
        self.islemler = {}           # ag anahtari (SSID baytlari ya da aygit yolu) -> "Bağlanıyor…"
        self.izlenen = {}            # etkin baglanti yolu -> izleme kaydi (sonucu bildirmek icin)
        self.aygit_nedeni = {}       # aygit yolu -> son basarisizlik nedeni (Device.StateChanged)
        self.baglantilar = {}        # kayitli baglanti yolu -> {"id", "tur", "ssid", "anahtar"}
        self.ajan_istekleri = {}     # (baglanti yolu, ayar adi) -> {"pencere", "cagri", "bitti"}
        self.parola_sor = None       # arayuz: f(ad, anahtar, hata, cevap(parola|None)) -> pencere
        self.gelismis_gerekli = None  # arayuz: f(ad, neden)
        self._tarama = {"bitis": 0, "ls": None}
        self._okunan = set()         # GetSettings cevabi beklenen baglantilar
        self._ajan_kayit_id = 0
        self._ajan_kayitli = False
        self._bildir_id = 0
        self._baglan()

    # ---- baglanti
    def _baglan(self):
        tur = Gio.BusType.SESSION if os.environ.get("CAROTOS_TEPSI_NM_BUS") == "session" else Gio.BusType.SYSTEM
        try:
            self.conn = Gio.bus_get_sync(tur, None)
            self.mgr = Gio.DBusObjectManagerClient.new_sync(
                self.conn, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START, NM, "/org/freedesktop", None, None,
                None)
        except GLib.Error as e:
            self.hata = e.message
            self.mgr = None
            return
        for sinyal in ("object-added", "object-removed", "interface-added", "interface-removed",
                       "interface-proxy-properties-changed"):
            self.mgr.connect(sinyal, self._degisti)
        self.mgr.connect("object-added", self._nesne_eklendi)
        self.mgr.connect("object-removed", self._nesne_silindi)
        self.mgr.connect("interface-proxy-signal", self._nm_sinyali)
        self.mgr.connect("notify::name-owner", self._sahip_degisti)
        try:
            bilgi = Gio.DBusNodeInfo.new_for_xml(NM_AJAN_XML).interfaces[0]
            self._ajan_kayit_id = self.conn.register_object(NM_AJAN_YOLU, bilgi, self._ajan_cagri, None, None)
        except GLib.Error as e:
            self.hata = e.message
        self._sahip_degisti()

    def _sahip_degisti(self, *_a):
        self._ajan_kayitli = False
        self.baglantilar.clear()
        if self.calisiyor():
            self._ajan_kaydet()
            for o in self.mgr.get_objects():
                if o.get_interface(NM_BAGLANTI) is not None:
                    self._baglanti_oku(o.get_object_path())
        self._degisti()

    def calisiyor(self):
        return self.mgr is not None and bool(self.mgr.get_name_owner())

    def _degisti(self, *_a):
        if not self._bildir_id:
            self._bildir_id = GLib.timeout_add(200, self._bildir)

    def _bildir(self):
        self._bildir_id = 0
        for f in list(self.dinleyiciler):
            f()
        return False

    def kapat(self):
        if self._ajan_kayitli:
            self._cagir(NM_YOL + "/AgentManager", NM + ".AgentManager", "Unregister")
        self._ajan_kayitli = False

    def _nesne_eklendi(self, _m, nesne):
        if nesne.get_interface(NM_BAGLANTI) is not None:
            self._baglanti_oku(nesne.get_object_path())

    def _nesne_silindi(self, _m, nesne):
        yol = nesne.get_object_path()
        self.baglantilar.pop(yol, None)
        if yol in self.izlenen:              # StateChanged sinyali kacirildiysa
            self._etkin_durum(yol, ETKIN_BITTI, 0)

    def _nm_sinyali(self, _m, nesne, arayuz, _gonderen, ad, prm):
        yol = nesne.get_object_path()
        isim = arayuz.get_interface_name()
        if isim == NM_ETKIN and ad == "StateChanged":
            durum, neden = prm.unpack()
            self._etkin_durum(yol, durum, neden)
        elif isim == NM_AYGIT and ad == "StateChanged":
            yeni, _eski, neden = prm.unpack()
            if yeni == AYGIT_BASARISIZ:
                self.aygit_nedeni[yol] = neden
        elif isim == NM_BAGLANTI and ad == "Updated":
            self._baglanti_oku(yol)

    def _baglanti_oku(self, yol):
        if yol in self._okunan:
            return
        self._okunan.add(yol)

        def bitti(ok, cevap):
            self._okunan.discard(yol)
            if not ok:
                return
            try:
                ayar = cevap.unpack()[0]
            except Exception:
                return
            c = ayar.get("connection", {})
            w = ayar.get(WIFI_TURU, {})
            self.baglantilar[yol] = {"id": c.get("id", ""), "tur": c.get("type", ""), "ssid": _bayt(w.get("ssid")),
                                     "anahtar": ayar.get("802-11-wireless-security", {}).get("key-mgmt", "")}
            self._degisti()
        self._cagir(yol, NM_BAGLANTI, "GetSettings", None, bitti)

    # ---- D-Bus yardimcilari
    def _cagir(self, yol, arayuz, yontem, parametre=None, geri=None, zaman_ms=25000):
        if self.conn is None:
            if geri:
                geri(False, M("Ağ hizmetine bağlanılamadı.", "Could not connect to the network service."))
            return

        def bitti(conn, sonuc):
            try:
                cevap = conn.call_finish(sonuc)
            except GLib.Error as e:
                if geri:
                    geri(False, nm_hata_metni(e))
                return
            if geri:
                geri(True, cevap)
        # Yetki gerekirse (polkit "auth") parola penceresine izin ver
        self.conn.call(NM, yol, arayuz, yontem, parametre, None, Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION,
                       zaman_ms, None, bitti)

    def _arayuz(self, yol, ad):
        if not yol or yol == "/" or self.mgr is None:
            return None
        return self.mgr.get_interface(yol, ad)

    def _nm(self):
        return self._arayuz(NM_YOL, NM) if self.calisiyor() else None

    def _ajan_kaydet(self):
        def bitti(ok, _c):
            self._ajan_kayitli = ok
        self._cagir(NM_YOL + "/AgentManager", NM + ".AgentManager", "Register",
                    GLib.Variant("(s)", ("org.carotos.tepsi",)), bitti)

    # ---- durum
    def aygitlar(self):
        if not self.calisiyor():
            return []
        sonuc = []
        for o in self.mgr.get_objects():
            p = o.get_interface(NM_AYGIT)
            if p is None:
                continue
            tur = _deger(p, "DeviceType", 0)
            if tur not in (TUR_KABLOLU, TUR_WIFI) or not _deger(p, "Managed", True):
                continue
            d = {"yol": o.get_object_path(), "tur": tur, "ad": _deger(p, "Interface", "") or "?",
                 "durum": _deger(p, "State", 0) or 0, "etkin": _deger(p, "ActiveConnection", "/")}
            if tur == TUR_KABLOLU:
                d["kablo"] = bool(_deger(o.get_interface(NM_KABLOLU), "Carrier", False)) and \
                    d["durum"] > AYGIT_KULLANILAMAZ
            sonuc.append(d)
        sonuc.sort(key=lambda d: (d["tur"], d["ad"]))
        return sonuc

    def wifi_aygiti(self):
        """Ilk yonetilen Wi-Fi aygiti (birden cok Wi-Fi bagdastiricisi varsa yalniz ilki gosterilir)."""
        return next((d for d in self.aygitlar() if d["tur"] == TUR_WIFI), None)

    def wifi_acik(self):
        return bool(_deger(self._nm(), "WirelessEnabled", False))

    def wifi_donanim_acik(self):
        return bool(_deger(self._nm(), "WirelessHardwareEnabled", True))

    def etkin(self, yol):
        p = self._arayuz(yol, NM_ETKIN)
        if p is None:
            return None
        ip = ""
        for a in _deger(self._arayuz(_deger(p, "Ip4Config", "/"), NM_IP4), "AddressData", []) or []:
            if a.get("address"):
                ip = a["address"]
                break
        aygitlar = _deger(p, "Devices", []) or []
        aygit = self._arayuz(aygitlar[0], NM_AYGIT) if aygitlar else None
        return {"yol": yol, "id": _deger(p, "Id", "") or "", "tur": _deger(p, "Type", "") or "",
                "durum": _deger(p, "State", 0) or 0, "ip": ip, "vpn": bool(_deger(p, "Vpn", False)),
                "aygit": _deger(aygit, "Interface", "") or ""}

    def _ap(self, aygit):
        w = self._arayuz(aygit["yol"], NM_KABLOSUZ) if aygit else None
        return self._arayuz(_deger(w, "ActiveAccessPoint", "/"), NM_ERISIM)

    def bilgi(self):
        """Simge, ipucu ve menu basligi icin ozet. durum: 'yok' | 'kapali' | 'baglaniyor' | 'kablolu' | 'wifi' |
        'baglanti_yok'"""
        nm = self._nm()
        if nm is None:
            return {"durum": "yok"}
        if not _deger(nm, "NetworkingEnabled", True):
            return {"durum": "kapali", "ag_kapali": True}
        etkinler = [e for e in (self.etkin(y) for y in _deger(nm, "ActiveConnections", []) or []) if e]
        vpn = [e["id"] for e in etkinler if (e["vpn"] or e["tur"] in ("vpn", "wireguard")) and e["durum"] == ETKIN_BAGLI]
        fiziksel = [e for e in etkinler if not e["vpn"] and e["tur"] not in ("vpn", "wireguard", "loopback")]
        bagli = [e for e in fiziksel if e["durum"] == ETKIN_BAGLI]
        wifi = self.wifi_aygiti()
        if bagli:
            birincil = _deger(nm, "PrimaryConnection", "/")
            bagli.sort(key=lambda e: (e["yol"] != birincil, e["tur"] == WIFI_TURU))
            e = bagli[0]
            b = {"durum": "wifi" if e["tur"] == WIFI_TURU else "kablolu", "ad": e["id"], "ip": e["ip"],
                 "aygit": e["aygit"], "vpn": vpn, "internet": _deger(nm, "Connectivity", 0) or 0}
            if b["durum"] == "wifi":
                ap = self._ap(wifi)
                b["guc"] = int(_deger(ap, "Strength", 0) or 0)
                b["ad"] = ssid_metni(_deger(ap, "Ssid")) or e["id"]
            return b
        baglanan = [e for e in fiziksel if e["durum"] == ETKIN_BAGLANIYOR]
        if baglanan:
            return {"durum": "baglaniyor", "ad": baglanan[0]["id"], "wifi": baglanan[0]["tur"] == WIFI_TURU}
        kablo = any(d["tur"] == TUR_KABLOLU and d.get("kablo") for d in self.aygitlar())
        wifi_kapali = wifi is not None and not self.wifi_acik()
        if wifi_kapali and not kablo:
            return {"durum": "kapali", "wifi_kapali": True}
        return {"durum": "baglanti_yok", "wifi_kapali": wifi_kapali, "wifi": wifi is not None and not wifi_kapali}

    def simge_adi(self, b=None):
        """Simgeler: Papirus panel simgelerinden PNG (/usr/share/icons/hicolor/*/status/carotos-tepsi-ag-*.png)."""
        b = b or self.bilgi()
        d = b["durum"]
        if d == "wifi":
            ad = "wifi-%d" % sinyal_kademe(b.get("guc", 0))
        elif d == "kapali":
            ad = "wifi-kapali" if b.get("wifi_kapali") else "kapali"
        elif d == "baglaniyor":
            ad = "baglaniyor-wifi" if b.get("wifi") else "baglaniyor"
        elif d == "baglanti_yok":
            ad = "wifi-yok" if b.get("wifi") else "kablo-yok"
        else:
            ad = {"yok": "yok", "kablolu": "kablolu"}.get(d, "kablo-yok")
        return "carotos-tepsi-ag-" + ad

    def ipucu(self, b=None):
        b = b or self.bilgi()
        d = b["durum"]
        if d == "yok":
            return M("Ağ hizmeti (NetworkManager) çalışmıyor", "The network service (NetworkManager) is not running")
        if d == "kapali":
            return M("Ağ kapalı", "Networking is off") if b.get("ag_kapali") else \
                M("Ağ bağlantısı yok · Wi-Fi kapalı", "Not connected · Wi-Fi is off")
        if d == "baglaniyor":
            return M("Bağlanıyor: %s…", "Connecting: %s…") % b["ad"]
        if d == "baglanti_yok":
            return M("Ağ bağlantısı yok", "Not connected") + (
                M(" · Wi-Fi kapalı", " · Wi-Fi is off") if b.get("wifi_kapali") else "")
        if d == "wifi":
            metin = M("Wi-Fi: %s · sinyal %s", "Wi-Fi: %s · signal %s") % (b["ad"], yuzde(b.get("guc", 0)))
        else:
            metin = M("Kablolu: %s", "Wired: %s") % b["ad"] + (" (%s)" % b["aygit"] if b.get("aygit") else "")
        if b.get("ip"):
            metin += "\nIP: " + b["ip"]
        if b.get("internet") == 2:
            metin += "\n" + M("İnternet için oturum açma sayfası (portal) gerekiyor", "A login page (portal) is "
                              "required for Internet access")
        elif b.get("internet") in (1, 3):
            metin += "\n" + M("İnternet erişimi yok", "No Internet access")
        for v in b.get("vpn") or []:
            metin += "\nVPN: " + v
        return metin

    def aglar(self):
        """Gorunen Wi-Fi aglari (SSID basina en guclu erisim noktasi), bagli olan once, sonra sinyale gore."""
        ay = self.wifi_aygiti()
        if ay is None or not self.wifi_acik():
            return []
        w = self._arayuz(ay["yol"], NM_KABLOSUZ)
        etkin_ap = _deger(w, "ActiveAccessPoint", "/")
        bagli_ssid = None
        if etkin_ap != "/" and 40 <= ay["durum"] <= AYGIT_ETKIN:
            bagli_ssid = _bayt(_deger(self._arayuz(etkin_ap, NM_ERISIM), "Ssid"))
        kayitli = {b["ssid"] for b in self.baglantilar.values() if b["tur"] == WIFI_TURU}
        gruplar = {}
        for yol in _deger(w, "AccessPoints", []) or []:
            p = self._arayuz(yol, NM_ERISIM)
            if p is None:
                continue
            ssid = _bayt(_deger(p, "Ssid"))
            if not ssid.strip(b"\0"):
                continue                     # SSID yayinlamayan (gizli) ag: "Gizli aga baglan" ile
            guc = int(_deger(p, "Strength", 0) or 0)
            if ssid in gruplar and gruplar[ssid]["guc"] >= guc:
                continue
            gruplar[ssid] = {"ssid": ssid, "ad": ssid_metni(ssid), "guc": guc, "ap": yol,
                             "guvenlik": ap_guvenligi(_deger(p, "Flags", 0), _deger(p, "WpaFlags", 0),
                                                      _deger(p, "RsnFlags", 0)),
                             "bagli": ssid == bagli_ssid, "etkin": ssid == bagli_ssid and ay["durum"] == AYGIT_ETKIN,
                             "kayitli": ssid in kayitli}
        return sorted(gruplar.values(), key=lambda a: (not a["bagli"], -a["guc"], a["ad"].lower()))

    def kayitli_baglanti(self, ssid):
        ay = self.wifi_aygiti()
        uygun = set(_deger(self._arayuz(ay["yol"], NM_AYGIT), "AvailableConnections", []) or []) if ay else set()
        adaylar = sorted((yol not in uygun, yol) for yol, b in self.baglantilar.items()
                         if b["tur"] == WIFI_TURU and b["ssid"] == ssid)
        return adaylar[0][1] if adaylar else None

    def taraniyor(self):
        if GLib.get_monotonic_time() >= self._tarama["bitis"]:
            return False
        ay = self.wifi_aygiti()
        return ay is not None and _deger(self._arayuz(ay["yol"], NM_KABLOSUZ), "LastScan", -1) == self._tarama["ls"]

    def tarama_eski(self, sn=20):
        ay = self.wifi_aygiti()
        son = _deger(self._arayuz(ay["yol"], NM_KABLOSUZ), "LastScan", -1) if ay else -1
        if son is None or son < 0:
            return True
        return time.clock_gettime(time.CLOCK_BOOTTIME) * 1000 - son > sn * 1000

    # ---- eylemler
    def tara(self):
        ay = self.wifi_aygiti()
        if ay is None or not self.wifi_acik():
            return
        self._tarama = {"bitis": GLib.get_monotonic_time() + 8000000,
                        "ls": _deger(self._arayuz(ay["yol"], NM_KABLOSUZ), "LastScan", -1)}
        GLib.timeout_add(8200, lambda: self._degisti() and False)
        # NM cok sik taramayi reddeder ("Scanning not allowed"): o zaman eldeki sonuclar gosterilir
        self._cagir(ay["yol"], NM_KABLOSUZ, "RequestScan", GLib.Variant("(a{sv})", ({},)),
                    lambda ok, _c: ok or self._tarama.update(bitis=0) or self._degisti())
        self._degisti()

    def wifi_ac(self, ac, geri):
        self._cagir(NM_YOL, "org.freedesktop.DBus.Properties", "Set",
                    GLib.Variant("(ssv)", (NM, "WirelessEnabled", GLib.Variant("b", ac))),
                    lambda ok, c: geri(ok, "" if ok else c, False))

    def ag_etkinlestir(self, geri):
        self._cagir(NM_YOL, NM, "Enable", GLib.Variant("(b)", (True,)), lambda ok, c: geri(ok, "" if ok else c, False))

    def hizmeti_baslat(self, geri):
        pk = sistem_yolu("pkexec") if sistem_yolu else None
        sc = sistem_yolu("systemctl") if sistem_yolu else None
        if not (pk and sc):
            geri(False, "pkexec/systemctl yok", False)
            return
        self.c.calistir([pk, sc, "start", "NetworkManager.service"],
                        lambda kod, cikti: geri(kod == 0, "" if kod == 0 else cikti.strip(), False), zaman=120)

    def aygit_kes(self, aygit_yolu, geri):
        self._cagir(aygit_yolu, NM_AYGIT, "Disconnect", None, lambda ok, c: geri(ok, "" if ok else c, False))

    def kablolu_baglan(self, aygit_yolu, geri):
        """Aygit icin NetworkManager'in sectigi en uygun kayitli baglantiyi etkinlestirir."""
        self._islem(aygit_yolu, M("Bağlanıyor…", "Connecting…"))
        self._cagir(NM_YOL, NM, "ActivateConnection", GLib.Variant("(ooo)", ("/", aygit_yolu, "/")),
                    self._basladi(aygit_yolu, aygit_yolu, None, False, False, geri))

    def etkinlestir(self, ag, baglanti, geri):
        """Kayitli Wi-Fi baglantisini etkinlestirir."""
        ay = self.wifi_aygiti()
        if ay is None:
            geri(False, M("Wi-Fi bağdaştırıcısı yok.", "No Wi-Fi adapter."), False)
            return
        self._islem(ag["ssid"], M("Bağlanıyor…", "Connecting…"))
        self._cagir(NM_YOL, NM, "ActivateConnection", GLib.Variant("(ooo)", (baglanti, ay["yol"], ag.get("ap") or "/")),
                    self._basladi(ag["ssid"], ay["yol"], baglanti, False,
                                  ag["guvenlik"] in ("wpa-psk", "sae"), geri), 90000)

    def yeni(self, ag, parola, geri):
        """Yeni Wi-Fi baglantisi olusturup etkinlestirir (AddAndActivateConnection). Parola baglantiyla birlikte
        sistemde saklanir (NetworkManager'in kendi deposu; ayrica anahtarlik gerekmez)."""
        ay = self.wifi_aygiti()
        if ay is None:
            geri(False, M("Wi-Fi bağdaştırıcısı yok.", "No Wi-Fi adapter."), False)
            return
        kablosuz = {"ssid": GLib.Variant("ay", ag["ssid"]), "mode": GLib.Variant("s", "infrastructure")}
        if ag.get("gizli"):
            kablosuz["hidden"] = GLib.Variant("b", True)
        ayar = {"connection": {"id": GLib.Variant("s", ag["ad"]), "type": GLib.Variant("s", WIFI_TURU)},
                WIFI_TURU: kablosuz}
        if ag["guvenlik"] in ("wpa-psk", "sae"):
            ayar["802-11-wireless-security"] = {"key-mgmt": GLib.Variant("s", ag["guvenlik"]),
                                                "psk": GLib.Variant("s", parola or "")}
        elif ag["guvenlik"] == "owe":
            ayar["802-11-wireless-security"] = {"key-mgmt": GLib.Variant("s", "owe")}
        self._islem(ag["ssid"], M("Bağlanıyor…", "Connecting…"))

        def izinler(ok, cevap):
            izin = "yes"
            if ok:
                try:
                    izin = cevap.unpack()[0].get(NM_IZIN_SISTEM, "yes")
                except Exception:
                    pass
            if izin == "auth" and yetki_ajani_hazirla is not None:
                yetki_ajani_hazirla()        # polkit parola penceresi icin (lxpolkit oturumla baslamaz)
            elif izin == "no":
                # sistem geneli baglanti yazma yetkisi yok: yalniz bu kullaniciya ait baglanti
                ayar["connection"]["permissions"] = GLib.Variant("as", ["user:" + kullanici_adi()])
            self._cagir(NM_YOL, NM, "AddAndActivateConnection",
                        GLib.Variant("(a{sa{sv}}oo)", (ayar, ay["yol"], "/" if ag.get("gizli") else ag.get("ap") or "/")),
                        self._basladi(ag["ssid"], ay["yol"], None, True, parola is not None, geri), 90000)
        self._cagir(NM_YOL, NM, "GetPermissions", None, izinler)

    def parola_degistir(self, ag, baglanti, parola, geri):
        """Kayitli baglantinin parolasini degistirip yeniden etkinlestirir (diger ayarlari korunur)."""
        self._islem(ag["ssid"], M("Bağlanıyor…", "Connecting…"))

        def guncellendi(ok, cevap):
            if not ok:
                self._islem_bitti(ag["ssid"])
                geri(False, cevap, False)
                return
            self.etkinlestir(ag, baglanti, geri)

        def okundu(ok, cevap):
            if not ok:
                self._islem_bitti(ag["ssid"])
                geri(False, cevap, False)
                return
            d = _ayar_sozlugu(cevap.get_child_value(0))
            g = d.setdefault("802-11-wireless-security", {})
            if "key-mgmt" not in g:
                g["key-mgmt"] = GLib.Variant("s", ag["guvenlik"])
            g["psk"] = GLib.Variant("s", parola)
            g["psk-flags"] = GLib.Variant("u", 0)        # parola sistemde saklanir (ajan istemez)
            self._cagir(baglanti, NM_BAGLANTI, "Update", GLib.Variant("(a{sa{sv}})", (d,)), guncellendi)
        self._cagir(baglanti, NM_BAGLANTI, "GetSettings", None, okundu)

    def _islem(self, anahtar, metin):
        self.islemler[anahtar] = metin
        self._degisti()

    def _islem_bitti(self, anahtar):
        if self.islemler.pop(anahtar, None) is not None:
            self._degisti()

    def _basladi(self, anahtar, aygit, baglanti, yeni, parolali, geri):
        """Activate/AddAndActivate cevabi: etkin baglanti izlemeye alinir, sonuc StateChanged ile bildirilir."""
        def f(ok, cevap):
            if not ok:
                self._islem_bitti(anahtar)
                geri(False, cevap, False)
                return
            v = cevap.unpack()
            bag, etkin = (v[0], v[1]) if yeni else (baglanti, v[0])
            self.izlenen[etkin] = {"anahtar": anahtar, "aygit": aygit, "baglanti": bag, "yeni": yeni,
                                   "parola": parolali, "iptal": False, "geri": geri}
            p = self._arayuz(etkin, NM_ETKIN)
            durum = _deger(p, "State", 0) if p is not None else 0
            if durum in (ETKIN_BAGLI, ETKIN_BITTI):
                self._etkin_durum(etkin, durum, 0)
        return f

    def _etkin_durum(self, yol, durum, neden):
        iz = self.izlenen.get(yol)
        if iz is None or durum not in (ETKIN_BAGLI, ETKIN_BITTI):
            return
        del self.izlenen[yol]
        self._islem_bitti(iz["anahtar"])
        if durum == ETKIN_BAGLI:
            iz["geri"](True, "", False)
            return
        aygit_nedeni = self.aygit_nedeni.pop(iz["aygit"], 0)
        if iz["yeni"] and iz["baglanti"]:
            # hic baglanamamis yeni baglanti saklanmaz (yanlis parolali kayit birakilmaz). Onbellekten hemen
            # cikarilir: tekrar denemede silinmekte olan baglanti "kayitli" sanilmasin.
            self.baglantilar.pop(iz["baglanti"], None)
            self._cagir(iz["baglanti"], NM_BAGLANTI, "Delete")
        if iz["iptal"] or (neden == 2 and not aygit_nedeni):
            iz["geri"](False, "", False)         # kullanici iptal etti ya da kendisi kesti: ileti yok
            return
        parola_hatasi = iz["parola"] and (aygit_nedeni in (7, 8, 10, 11) or neden == 9)
        iz["geri"](False, baglanti_hata_metni(neden, aygit_nedeni), parola_hatasi)

    # ---- parola ajani (NetworkManager cagirir)
    def _ajan_cagri(self, _conn, _gonderen, _yol, _arayuz, yontem, prm, cagri):
        if yontem == "GetSecrets":
            ayar, yol, ayar_adi, _ipucu, bayrak = prm.unpack()
            c = ayar.get("connection", {})
            km = ayar.get("802-11-wireless-security", {}).get("key-mgmt", "")
            ad = ssid_metni(ayar.get(WIFI_TURU, {}).get("ssid")) or c.get("id", "")
            if ayar_adi != "802-11-wireless-security" or km not in ("wpa-psk", "sae"):
                cagri.return_dbus_error(NM_AJAN_HATA + "NoSecrets", "carotos-tepsi: bu tur desteklenmiyor")
                if bayrak & AJAN_ETKILESIM and self.gelismis_gerekli:
                    self.gelismis_gerekli(c.get("id") or ad, "vpn" if ayar_adi == "vpn" else
                                          "kurumsal" if ayar_adi == "802-1x" or km == "wpa-eap" else "diger")
                return
            if not bayrak & AJAN_ETKILESIM or self.parola_sor is None:
                cagri.return_dbus_error(NM_AJAN_HATA + "NoSecrets", "etkilesim yok")
                return
            anahtar = (yol, ayar_adi)
            eski = self.ajan_istekleri.pop(anahtar, None)
            if eski and not eski["bitti"]:
                eski["bitti"] = True
                eski["cagri"].return_dbus_error(NM_AJAN_HATA + "AgentCanceled", "yeni istek")
                eski["pencere"].kapat()
            istek = {"cagri": cagri, "bitti": False, "pencere": None}

            def cevap(parola):
                if istek["bitti"]:
                    return
                istek["bitti"] = True
                if self.ajan_istekleri.get(anahtar) is istek:
                    del self.ajan_istekleri[anahtar]
                if parola is None:
                    for iz in self.izlenen.values():
                        if iz["baglanti"] == yol:
                            iz["iptal"] = True
                    cagri.return_dbus_error(NM_AJAN_HATA + "UserCanceled", "kullanici iptal etti")
                    return
                cagri.return_value(GLib.Variant("(a{sa{sv}})", ({ayar_adi: {"psk": GLib.Variant("s", parola)}},)))
            hata = M("Parola kabul edilmedi. Parolayı kontrol edip yeniden girin.",
                     "The password was not accepted. Check it and enter it again.") if bayrak & AJAN_YENI_ISTE else None
            self.ajan_istekleri[anahtar] = istek
            istek["pencere"] = self.parola_sor(ad, km, hata, cevap)
        elif yontem == "CancelGetSecrets":
            istek = self.ajan_istekleri.pop(tuple(prm.unpack()), None)
            if istek and not istek["bitti"]:
                istek["bitti"] = True
                istek["cagri"].return_dbus_error(NM_AJAN_HATA + "AgentCanceled", "iptal")
                if istek["pencere"] is not None:
                    istek["pencere"].kapat()
            cagri.return_value(None)
        elif yontem in ("SaveSecrets", "DeleteSecrets"):
            cagri.return_value(None)          # parolalar NetworkManager'in kendi deposunda (psk-flags=0)
        else:
            cagri.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", yontem)


# --------------------------------------------------------------------------- Wi-Fi parola penceresi
class ParolaPenceresi:
    """Wi-Fi parolasi (ve gizli=True ise SSID ile guvenlik turu) sorar. cevap(sonuc) bir kez cagrilir:
    sonuc None (iptal) ya da {"parola", "ssid", "guvenlik"}."""

    GIZLI_TURLER = (("wpa-psk", M("WPA/WPA2 kişisel", "WPA/WPA2 personal")), ("sae", M("WPA3 kişisel",
                    "WPA3 personal")), ("acik", M("Yok (açık ağ)", "None (open network)")))

    def __init__(self, ad, anahtar, hata, cevap, gizli=False):
        self.cevap = cevap
        self.anahtar = anahtar
        self.gizli = gizli
        self.bitti = False
        d = self.d = Gtk.Dialog(title=M("Wi-Fi ağına bağlan", "Connect to Wi-Fi network"))
        d.set_keep_above(True)
        d.set_position(Gtk.WindowPosition.CENTER)
        d.set_border_width(10)
        d.set_icon_name("carotos-tepsi-ag-wifi-4-kilit")
        d.set_resizable(False)
        k = d.get_content_area()
        k.set_spacing(8)
        if gizli:
            k.pack_start(kalin(M("Gizli Wi-Fi ağına bağlan", "Connect to a hidden Wi-Fi network")), False, False, 0)
            k.pack_start(soluk(M("Ağın adını (SSID) ve güvenlik türünü yazın.", "Enter the network name (SSID) and "
                                 "security type.")), False, False, 0)
        else:
            k.pack_start(kalin(M("“%s” ağına bağlan", "Connect to “%s”") % ad), False, False, 0)
        self.hata_lb = Gtk.Label(xalign=0)
        self.hata_lb.set_line_wrap(True)
        self.hata_lb.set_max_width_chars(44)
        self.hata_lb.set_no_show_all(True)
        k.pack_start(self.hata_lb, False, False, 0)
        izgara = Gtk.Grid(column_spacing=10, row_spacing=8)
        satir = 0
        self.ssid_gir = self.tur = None
        if gizli:
            izgara.attach(Gtk.Label(label=M("Ağ adı", "Network name"), xalign=1), 0, satir, 1, 1)
            self.ssid_gir = Gtk.Entry(hexpand=True, max_length=32)
            self.ssid_gir.set_activates_default(True)
            izgara.attach(self.ssid_gir, 1, satir, 1, 1)
            satir += 1
            izgara.attach(Gtk.Label(label=M("Güvenlik", "Security"), xalign=1), 0, satir, 1, 1)
            self.tur = Gtk.ComboBoxText()
            for kimlik, metin in self.GIZLI_TURLER:
                self.tur.append(kimlik, metin)
            self.tur.set_active_id("wpa-psk")
            self.tur.connect("changed", lambda _c: self._tur_degisti())
            izgara.attach(self.tur, 1, satir, 1, 1)
            satir += 1
        self.parola_lb = Gtk.Label(label=M("Parola", "Password"), xalign=1)
        izgara.attach(self.parola_lb, 0, satir, 1, 1)
        self.parola = Gtk.Entry(hexpand=True, visibility=False, max_length=64)
        self.parola.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.parola.set_activates_default(True)
        self.parola.set_width_chars(28)
        izgara.attach(self.parola, 1, satir, 1, 1)
        satir += 1
        self.goster = Gtk.CheckButton(label=M("Parolayı göster", "Show password"))
        self.goster.connect("toggled", lambda b: self.parola.set_visibility(b.get_active()))
        izgara.attach(self.goster, 1, satir, 1, 1)
        k.pack_start(izgara, False, False, 0)
        if not gizli:
            k.pack_start(soluk(guvenlik_metni(anahtar)), False, False, 0)
        d.add_button(M("İptal", "Cancel"), Gtk.ResponseType.CANCEL)
        d.add_button(M("Bağlan", "Connect"), Gtk.ResponseType.OK)
        d.set_default_response(Gtk.ResponseType.OK)
        d.connect("response", self._cevap)
        d.connect("destroy", self._yok_edildi)
        d.show_all()
        self.hata_goster(hata)
        (self.ssid_gir or self.parola).grab_focus()
        d.present()

    def _tur_degisti(self):
        acik = self.tur.get_active_id() == "acik"
        for w in (self.parola_lb, self.parola, self.goster):
            w.set_sensitive(not acik)

    def hata_goster(self, metin):
        if metin:
            # koyu ve acik temada okunur kirmizi
            self.hata_lb.set_markup('<span foreground="#e5534b"><b>%s</b></span>' % GLib.markup_escape_text(metin))
        self.hata_lb.set_visible(bool(metin))

    def _cevap(self, _d, yanit):
        if yanit != Gtk.ResponseType.OK:
            self.d.destroy()
            return
        anahtar = self.tur.get_active_id() if self.tur else self.anahtar
        parola = self.parola.get_text() if anahtar not in ("acik", "owe") else ""
        ssid = None
        if self.gizli:
            ssid = self.ssid_gir.get_text().strip().encode("utf-8")
            if not ssid or len(ssid) > 32:
                self.hata_goster(M("Ağ adı 1-32 bayt olmalı.", "The network name must be 1-32 bytes."))
                return
        sorun = parola_sorunu(anahtar, parola)
        if sorun:
            self.hata_goster(sorun)
            self.parola.grab_focus()
            return
        self.bitti = True
        self.cevap({"parola": parola if anahtar not in ("acik", "owe") else None, "ssid": ssid, "guvenlik": anahtar})
        self.d.destroy()

    def _yok_edildi(self, _d):
        if not self.bitti:
            self.bitti = True
            self.cevap(None)

    def kapat(self):
        self.d.destroy()


# --------------------------------------------------------------------------- Ag penceresi
class AgPenceresi:
    def __init__(self, uyg, kapaninca):
        self.u = uyg
        self.m = uyg.ag
        self.kapaninca = kapaninca
        self._yenile_id = 0
        self._guncelliyor = False
        w = self.w = Gtk.Window(title=M("Ağ bağlantıları", "Network connections"))
        w.set_default_size(440, 520)
        w.set_icon_name("carotos-tepsi-ag-wifi-4")
        w.set_position(Gtk.WindowPosition.CENTER)
        w.connect("destroy", self._kapandi)
        w.connect("key-press-event", lambda _w, e: e.keyval == Gdk.KEY_Escape and w.destroy())
        k = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        k.set_border_width(14)
        w.add(k)

        ust = Gtk.Box(spacing=10)
        self.simge = Gtk.Image()
        ust.pack_start(self.simge, False, False, 0)
        sutun = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sutun.pack_start(kalin(M("Ağ", "Network")), False, False, 0)
        self.durum_lb = soluk("")
        sutun.pack_start(self.durum_lb, False, False, 0)
        ust.pack_start(sutun, True, True, 0)
        self.hizmet_dg = Gtk.Button(label=M("Hizmeti başlat", "Start service"), valign=Gtk.Align.CENTER)
        self.hizmet_dg.connect("clicked", lambda _b: self.m.hizmeti_baslat(self._sonuc))
        self.hizmet_dg.set_no_show_all(True)
        ust.pack_end(self.hizmet_dg, False, False, 0)
        k.pack_start(ust, False, False, 0)

        kay = Gtk.ScrolledWindow()
        kay.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        ic = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        kay.add(ic)
        k.pack_start(kay, True, True, 0)

        self.kablolu_bas = kalin(M("Kablolu", "Wired"))
        ic.pack_start(self.kablolu_bas, False, False, 0)
        self.kablolu = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        ic.pack_start(self.kablolu, False, False, 0)

        wb = Gtk.Box(spacing=8)
        wb.pack_start(kalin("Wi-Fi"), False, False, 0)
        self.spinner = Gtk.Spinner()
        wb.pack_start(self.spinner, False, False, 0)
        self.wifi_anahtar = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.wifi_anahtar.connect("notify::active", self._wifi)
        wb.pack_end(self.wifi_anahtar, False, False, 0)
        self.tara_dg = Gtk.Button(label=M("Tara", "Scan"))
        self.tara_dg.connect("clicked", lambda _b: self.m.tara())
        wb.pack_end(self.tara_dg, False, False, 0)
        ic.pack_start(wb, False, False, 8)
        self.wifi = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.wifi_bos = soluk("")
        self.wifi.set_placeholder(self.wifi_bos)
        self.wifi_bos.show()
        ic.pack_start(self.wifi, False, False, 0)

        alt = Gtk.Box(spacing=8)
        gizli = Gtk.Button(label=M("Gizli ağ…", "Hidden network…"))
        gizli.connect("clicked", lambda _b: self.u.gizli_ag())
        self.gizli_dg = gizli
        alt.pack_start(gizli, False, False, 0)
        gel = Gtk.Button(label=M("Gelişmiş…", "Advanced…"))
        gel.set_tooltip_text(M("Gelişmiş ağ ayarları (nm-connection-editor): sabit IP, kurumsal Wi-Fi, VPN",
                               "Advanced network settings (nm-connection-editor): static IP, enterprise Wi-Fi, VPN"))
        gel.connect("clicked", lambda _b: self.u.gelismis_ac())
        alt.pack_start(gel, False, False, 0)
        kapat = Gtk.Button(label=M("Kapat", "Close"))
        kapat.connect("clicked", lambda _b: w.destroy())
        alt.pack_end(kapat, False, False, 0)
        k.pack_start(alt, False, False, 0)
        self.mesaj = soluk("")
        self.mesaj.set_no_show_all(True)
        k.pack_start(self.mesaj, False, False, 0)

        self.m.dinleyiciler.append(self._degisti)
        w.show_all()
        self.guncelle()
        if self.m.wifi_acik() and self.m.tarama_eski(20):
            self.m.tara()

    def _kapandi(self, _w):
        if self._degisti in self.m.dinleyiciler:
            self.m.dinleyiciler.remove(self._degisti)
        if self._yenile_id:
            GLib.source_remove(self._yenile_id)
        self.kapaninca()

    def _degisti(self):
        if not self._yenile_id:
            self._yenile_id = GLib.timeout_add(400, self._zamanli)

    def _zamanli(self):
        self._yenile_id = 0
        self.guncelle()
        return False

    def mesaj_goster(self, metin):
        self.mesaj.set_text(metin or "")
        self.mesaj.set_visible(bool(metin))

    def _sonuc(self, ok, mesaj, parola_hatasi=False):
        self.mesaj_goster("" if ok else mesaj)

    def _wifi(self, sw, _p):
        if not self._guncelliyor:
            self.m.wifi_ac(sw.get_active(), self._sonuc)

    def guncelle(self):
        m = self.m
        b = m.bilgi()
        self._guncelliyor = True
        self.simge.set_from_icon_name(m.simge_adi(b), Gtk.IconSize.DND)
        self.durum_lb.set_text(m.ipucu(b))
        calisiyor = b["durum"] != "yok"
        self.hizmet_dg.set_visible(not calisiyor)
        wifi = m.wifi_aygiti()
        wifi_acik = m.wifi_acik()
        self.wifi_anahtar.set_active(wifi_acik)
        self.wifi_anahtar.set_sensitive(wifi is not None and m.wifi_donanim_acik())
        self._guncelliyor = False
        taraniyor = m.taraniyor()
        self.tara_dg.set_sensitive(wifi is not None and wifi_acik and not taraniyor)
        self.gizli_dg.set_sensitive(wifi is not None and wifi_acik)
        if taraniyor:
            self.spinner.start()
        else:
            self.spinner.stop()
        if not calisiyor:
            self.wifi_bos.set_text(M("NetworkManager çalışmıyor.", "NetworkManager is not running."))
        elif wifi is None:
            self.wifi_bos.set_text(M("Wi-Fi bağdaştırıcısı yok.", "No Wi-Fi adapter."))
        elif not m.wifi_donanim_acik():
            self.wifi_bos.set_text(M("Wi-Fi donanım anahtarıyla kapalı.", "Wi-Fi is off by a hardware switch."))
        elif not wifi_acik:
            self.wifi_bos.set_text(M("Wi-Fi kapalı.", "Wi-Fi is off."))
        else:
            self.wifi_bos.set_text(M("Aranıyor…", "Searching…") if taraniyor else M("Ağ bulunamadı.", "No networks found."))
        for lb in (self.kablolu, self.wifi):
            for c in lb.get_children():
                c.destroy()
        kablolu = [d for d in m.aygitlar() if d["tur"] == TUR_KABLOLU]
        for d in kablolu:
            self.kablolu.add(self._kablolu_satir(d))
        self.kablolu_bas.set_visible(bool(kablolu))
        self.kablolu.set_visible(bool(kablolu))
        for ag in m.aglar()[:30]:
            self.wifi.add(self._wifi_satir(ag))
        self.kablolu.show_all()
        self.wifi.show_all()

    def _satir(self, simge, ust_metin, alt_metin, dugme):
        s = Gtk.Box(spacing=8)
        s.set_border_width(4)
        s.pack_start(Gtk.Image.new_from_icon_name(simge, Gtk.IconSize.LARGE_TOOLBAR), False, False, 0)
        sutun = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        ad = Gtk.Label(label=ust_metin, xalign=0)
        ad.set_ellipsize(Pango.EllipsizeMode.END)
        sutun.pack_start(ad, False, False, 0)
        sutun.pack_start(soluk(alt_metin, sar=False), False, False, 0)
        s.pack_start(sutun, True, True, 0)
        if dugme is not None:
            dugme.set_valign(Gtk.Align.CENTER)
            s.pack_end(dugme, False, False, 0)
        return s

    def _kablolu_satir(self, d):
        e = self.m.etkin(d["etkin"])
        islem = self.m.islemler.get(d["yol"])
        if islem:
            alt = islem
        elif e and e["durum"] == ETKIN_BAGLI:
            alt = M("Bağlı", "Connected") + (" · " + e["ip"] if e["ip"] else "")
        elif e and e["durum"] == ETKIN_BAGLANIYOR:
            alt = M("Bağlanıyor…", "Connecting…")
        elif not d.get("kablo"):
            alt = M("Kablo takılı değil", "Cable unplugged")
        else:
            alt = M("Bağlı değil", "Not connected")
        dg = None
        if e and e["durum"] in (ETKIN_BAGLANIYOR, ETKIN_BAGLI):
            dg = Gtk.Button(label=M("Bağlantıyı kes", "Disconnect"))
            dg.connect("clicked", lambda _b: self.m.aygit_kes(d["yol"], self._sonuc))
        elif d.get("kablo"):
            dg = Gtk.Button(label=M("Bağlan", "Connect"))
            dg.connect("clicked", lambda _b: self.m.kablolu_baglan(d["yol"], self._sonuc))
        if dg is not None:
            dg.set_sensitive(not islem)
        ust = (e["id"] if e else M("Kablolu bağlantı", "Wired connection")) + " (%s)" % d["ad"]
        return self._satir("carotos-tepsi-ag-kablolu", ust, alt, dg)

    def _wifi_satir(self, ag):
        islem = self.m.islemler.get(ag["ssid"])
        parca = [yuzde(ag["guc"]), guvenlik_metni(ag["guvenlik"])]
        if ag["kayitli"]:
            parca.append(M("kayıtlı", "saved"))
        if islem:
            parca = [islem]
        elif ag["etkin"]:
            parca.insert(0, M("Bağlı", "Connected"))
        elif ag["bagli"]:
            parca.insert(0, M("Bağlanıyor…", "Connecting…"))
        if ag["bagli"]:
            dg = Gtk.Button(label=M("Bağlantıyı kes", "Disconnect"))
            wifi = self.m.wifi_aygiti()
            dg.connect("clicked", lambda _b: wifi and self.m.aygit_kes(wifi["yol"], self._sonuc))
        else:
            dg = Gtk.Button(label=M("Bağlan", "Connect"))
            dg.connect("clicked", lambda _b: (self.mesaj_goster(""), self.u.ag_baglan(ag)))
        dg.set_sensitive(not islem)
        return self._satir(ag_simgesi(ag), ag["ad"], " · ".join(parca), dg)


# --------------------------------------------------------------------------- uygulama
class Uygulama:
    def __init__(self, tepsi):
        self.tepsi = tepsi
        self.c = Calistirici()
        self._ses = self._bt = self._ag = None
        self.ses_simge = self.bt_simge = self.ag_simge = None
        self.acilir = None
        self._acilir_kapanis = 0
        self.ses_penceresi = None
        self.bt_penceresi = None
        self.ag_penceresi = None
        self._ag_menu = None
        self._ag_menu_sag = False
        self._ag_menu_imza = None
        self._ag_menu_alan = None
        self._ag_son = None
        self.ayar = dict(PANEL_VARSAYILAN)
        self._izleyici = None
        self._ayar_id = 0
        if tepsi:
            self._izleyici = Gio.File.new_for_path(PANEL_CONF).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self._izleyici.connect("changed", self._ayar_degisti)
            self.ayari_uygula()
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self._sinyal, "ses")
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, self._sinyal, "bt")
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._cikis)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self._cikis)

    @property
    def ses(self):
        if self._ses is None:
            self._ses = SesModeli(self.c)
            self._ses.dinleyiciler.append(self._ses_simgesi_guncelle)
        return self._ses

    @property
    def bt(self):
        if self._bt is None:
            self._bt = BluetoothModeli(self.c)
            self._bt.dinleyiciler.append(self._bt_simgesi_guncelle)
        return self._bt

    @property
    def ag(self):
        if self._ag is None:
            self._ag = AgModeli(self.c)
            self._ag.parola_sor = lambda ad, km, hata, cevap: ParolaPenceresi(
                ad, km, hata, lambda s: cevap(s["parola"] if s else None))
            self._ag.gelismis_gerekli = self._ag_gelismis_uyari
            self._ag.dinleyiciler.append(self._ag_simgesi_guncelle)
            self._ag.dinleyiciler.append(self._ag_menu_yenile)
        return self._ag

    def _cikis(self, *_a):
        if self._bt is not None:
            self._bt.kapat()
        if self._ag is not None:
            self._ag.kapat()
        GLib.idle_add(Gtk.main_quit)      # ana dongu henuz baslamamis olabilir
        return False

    def _sinyal(self, ne):
        if ne == "ses":
            self.ses_penceresi_ac()
            return True
        istek = (_oku(ISTEK) or "").strip()      # SIGUSR2: istek dosyasi "ag" ise ag penceresi, yoksa Bluetooth
        if istek:
            try:
                os.remove(ISTEK)
            except OSError:
                pass
        if istek == "ag":
            self.ag_penceresi_ac()
        else:
            self.bt_penceresi_ac()
        return True

    def _ayar_degisti(self, *_a):
        if not self._ayar_id:
            self._ayar_id = GLib.timeout_add(300, self._ayar_zamanli)

    def _ayar_zamanli(self):
        self._ayar_id = 0
        self.ayari_uygula()
        return False

    def ayari_uygula(self):
        self.ayar = panel_ayari()
        if not tepsi_gerekli(self.ayar):
            if not (self.ses_penceresi or self.bt_penceresi or self.ag_penceresi):
                self._cikis()
                return
        if ag_tepside(self.ayar):
            if self.ag_simge is None:
                si = self.ag_simge = Gtk.StatusIcon()
                si.set_name("carotos-tepsi-ag")
                si.set_title(M("Ağ", "Network"))
                si.connect("activate", lambda s: self._ag_menusu(s, 0, Gtk.get_current_event_time()))
                si.connect("popup-menu", lambda s, b, t: self._ag_menusu(s, b, t, sag=True))
            elif self._ag is not None and not self._ag._ajan_kayitli and self._ag.calisiyor():
                self._ag._ajan_kaydet()
            self._ag_simgesi_guncelle()
        elif self.ag_simge is not None:
            self.ag_simge.set_visible(False)
            if self._ag is not None and not self.ag_penceresi:
                self._ag.kapat()
        if self.ayar["ses"]:
            if self.ses_simge is None:
                si = self.ses_simge = Gtk.StatusIcon()
                si.set_name("carotos-tepsi-ses")
                si.set_title(M("Ses düzeyi", "Volume"))
                si.connect("activate", lambda _s: self.ses_acilir())
                si.connect("popup-menu", self._ses_menusu)
                si.connect("scroll-event", self._ses_teker)
                si.connect("button-press-event", self._ses_dugme)
            self.ses_simge.set_visible(True)
            self._ses_simgesi_guncelle()
        elif self.ses_simge is not None:
            self.ses_simge.set_visible(False)
        if self.ayar["bluetooth"]:
            if self.bt_simge is None:
                si = self.bt_simge = Gtk.StatusIcon()
                si.set_name("carotos-tepsi-bluetooth")
                si.set_title("Bluetooth")
                si.connect("activate", lambda s: self._bt_menusu(s, 0, Gtk.get_current_event_time()))
                si.connect("popup-menu", lambda s, b, t: self._bt_menusu(s, b, t, sag=True))
            elif self._bt is not None and not self._bt._ajan_kayitli and self._bt.calisiyor():
                self._bt._ajan_kaydet()
            self._bt_simgesi_guncelle()
        elif self.bt_simge is not None:
            self.bt_simge.set_visible(False)
            if self._bt is not None and not self.bt_penceresi:
                self._bt.kapat()

    # ---- ses simgesi
    def _ses_simgesi_guncelle(self):
        if self.ses_simge is None:
            return
        m = self.ses                  # ilk cagrida modeli olusturur
        self.ses_simge.set_from_icon_name(m.simge_adi())
        self.ses_simge.set_tooltip_text(m.ipucu())

    def ses_acilir(self):
        if self.acilir is not None:
            self.acilir.kapat()
            return
        if GLib.get_monotonic_time() - self._acilir_kapanis < 350000:
            return                    # simgeye tiklayinca odak kaybiyla kapandi: yeniden acma
        panel = SesPaneli(self.ses)
        self.acilir = AcilirPencere(panel.kutu, self.ses_simge, self._acilir_kapandi)
        panel.acilir = self.acilir

    def _acilir_kapandi(self):
        self.acilir = None
        self._acilir_kapanis = GLib.get_monotonic_time()
        GLib.timeout_add(1500, bellegi_birak)

    def _ses_teker(self, _si, olay):
        y = olay.direction
        if y == Gdk.ScrollDirection.SMOOTH:
            _ok, _dx, dy = olay.get_scroll_deltas()
            y = Gdk.ScrollDirection.UP if dy < 0 else Gdk.ScrollDirection.DOWN if dy > 0 else None
        if y in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.RIGHT):
            self.ses.adim(5)
        elif y in (Gdk.ScrollDirection.DOWN, Gdk.ScrollDirection.LEFT):
            self.ses.adim(-5)
        return True

    def _ses_dugme(self, _si, olay):
        if olay.button == 2 and olay.type == Gdk.EventType.BUTTON_PRESS:
            self.ses.sessiz_degistir()
            return True
        return False

    def _ses_menusu(self, si, dugme, zaman):
        m = self.ses
        menu = Gtk.Menu()
        sessiz = Gtk.CheckMenuItem(label=M("Sessiz", "Mute"))
        sessiz.set_active(bool(m.sessiz))
        sessiz.set_sensitive(m.denetim is not None)
        sessiz.connect("toggled", lambda _i: m.sessiz_degistir())
        menu.append(sessiz)
        menu.append(Gtk.SeparatorMenuItem())
        for etiket, islev in ((M("Ses düzeyi ve çıkış…", "Volume and output…"), self.ses_acilir),
                              (M("Gelişmiş ses ayarları (alsamixer)", "Advanced sound settings (alsamixer)"),
                               m.alsamixer),
                              (M("Panel ayarları…", "Panel settings…"), lambda: arka_planda(PANEL_AYARLARI))):
            oge = Gtk.MenuItem(label=etiket)
            oge.connect("activate", lambda _i, f=islev: f())
            menu.append(oge)
        self._menu_goster(menu, si, dugme, zaman)

    def _menu_goster(self, menu, si, dugme, zaman):
        menu.show_all()
        self._menu = menu            # cop toplayiciya karsi
        menu.popup(None, None, Gtk.StatusIcon.position_menu, si, dugme, zaman)

    def ses_penceresi_ac(self):
        if self.ses_penceresi is not None:
            self.ses_penceresi.present()
            return
        w = self.ses_penceresi = Gtk.Window(title=M("Ses düzeyi", "Volume"))
        w.set_icon_name("carotos-tepsi-ses-yuksek")
        w.set_resizable(False)
        w.set_position(Gtk.WindowPosition.CENTER)
        w.add(SesPaneli(self.ses).kutu)
        w.connect("key-press-event", lambda _w, e: e.keyval == Gdk.KEY_Escape and w.destroy())
        w.connect("destroy", self._ses_penceresi_kapandi)
        w.show_all()

    def _ses_penceresi_kapandi(self, _w):
        self.ses_penceresi = None
        GLib.timeout_add(1500, bellegi_birak)
        self._bagimsiz_bitti()

    # ---- Bluetooth simgesi
    def _bt_simgesi_guncelle(self):
        if self.bt_simge is None:
            return
        if not self.ayar["bluetooth"]:
            self.bt_simge.set_visible(False)
            return
        m = self.bt
        d = m.durum()
        self.bt_simge.set_from_icon_name(m.simge_adi())
        self.bt_simge.set_tooltip_text(m.ipucu())
        self.bt_simge.set_visible(d != "yok" or bool(self.ayar["bluetooth_yok_goster"]))

    def _bt_menusu(self, si, dugme, zaman, sag=False):
        m = self.bt
        d = m.durum()
        menu = Gtk.Menu()
        baslik = Gtk.MenuItem(label=m.ipucu().split("\n")[0])
        baslik.set_sensitive(False)
        menu.append(baslik)
        menu.append(Gtk.SeparatorMenuItem())
        if d == "hizmet_yok":
            oge = Gtk.MenuItem(label=M("Bluetooth hizmetini başlat", "Start the Bluetooth service"))
            oge.connect("activate", lambda _i: m.hizmeti_baslat(self._bt_hata))
            menu.append(oge)
        elif d == "calismiyor":
            menu.append(menu_bilgisi(bt_sorun_metni()))
        elif d != "yok":
            acik = d in ("acik", "bagli")
            guc = Gtk.CheckMenuItem(label=M("Bluetooth açık", "Bluetooth on"))
            guc.set_active(acik)
            guc.connect("toggled", lambda i: m.guc(i.get_active(), self._bt_hata))
            menu.append(guc)
            menu.append(Gtk.SeparatorMenuItem())
            eslesmis = [a for a in m.aygitlar() if a["eslesmis"]]
            if eslesmis:
                bl = Gtk.MenuItem(label=M("Eşleşmiş aygıtlar (tıkla: bağlan / kes)",
                                          "Paired devices (click: connect / disconnect)"))
                bl.set_sensitive(False)
                menu.append(bl)
            for a in eslesmis:
                etiket = a["ad"]
                if a["yol"] in m.islemler:
                    etiket += "  (%s)" % m.islemler[a["yol"]]
                oge = Gtk.CheckMenuItem(label=etiket)
                oge.set_active(a["bagli"])
                oge.set_sensitive(acik and a["yol"] not in m.islemler)
                oge.connect("toggled", lambda _i, a=a: (m.kes if a["bagli"] else m.baglan)(a["yol"], self._bt_hata))
                menu.append(oge)
            if not eslesmis:
                bos = Gtk.MenuItem(label=M("Eşleşmiş aygıt yok", "No paired devices"))
                bos.set_sensitive(False)
                menu.append(bos)
            menu.append(Gtk.SeparatorMenuItem())
            ara = Gtk.MenuItem(label=M("Yeni aygıt ara ve eşleştir…", "Search for and pair a new device…"))
            ara.set_sensitive(acik)
            ara.connect("activate", lambda _i: self.bt_penceresi_ac(ara=True))
            menu.append(ara)
        oge = Gtk.MenuItem(label=M("Bluetooth aygıtları…", "Bluetooth devices…"))
        oge.connect("activate", lambda _i: self.bt_penceresi_ac())
        menu.append(oge)
        if sag:
            menu.append(Gtk.SeparatorMenuItem())
            pa = Gtk.MenuItem(label=M("Panel ayarları…", "Panel settings…"))
            pa.connect("activate", lambda _i: arka_planda(PANEL_AYARLARI))
            menu.append(pa)
        self._menu_goster(menu, si, dugme, zaman)

    def _bt_hata(self, ok, mesaj):
        if ok or not mesaj:
            return
        if self.bt_penceresi is not None:
            self.bt_penceresi.mesaj_goster(mesaj)
            self.bt_penceresi.w.present()
            return
        d = Gtk.MessageDialog(message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.CLOSE, text="Bluetooth")
        d.format_secondary_text(str(mesaj))
        d.set_keep_above(True)
        d.connect("response", lambda w, _r: w.destroy())
        d.show_all()

    def bt_penceresi_ac(self, ara=False):
        if self.bt_penceresi is None:
            self.bt_penceresi = BluetoothPenceresi(self.bt, self._bt_penceresi_kapandi)
        else:
            self.bt_penceresi.w.present()
        if ara and self.bt.durum() in ("acik", "bagli") and not self.bt.taraniyor():
            self.bt.tarama_baslat(20)

    def _bt_penceresi_kapandi(self):
        self.bt_penceresi = None
        GLib.timeout_add(1500, bellegi_birak)
        self._bagimsiz_bitti()

    # ---- ag simgesi
    def _ag_simgesi_guncelle(self):
        if self.ag_simge is None:
            return
        if not ag_tepside(self.ayar):
            self.ag_simge.set_visible(False)
            return
        m = self.ag
        b = m.bilgi()
        son = (m.simge_adi(b), m.ipucu(b))
        if son != self._ag_son:              # NM sinyal gucunu sik gunceller: yalniz degisince yaz
            self._ag_son = son
            self.ag_simge.set_from_icon_name(son[0])
            self.ag_simge.set_tooltip_text(son[1])
        self.ag_simge.set_visible(True)

    def _ag_menusu(self, si, dugme, zaman, sag=False):
        m = self.ag
        menu = Gtk.Menu()
        self._ag_menu = menu
        self._ag_menu_sag = sag
        self._ag_menu_imza = self._ag_menu_imzasi()
        self._ag_menu_doldur(menu)
        menu.connect("hide", self._ag_menu_kapandi)
        if m.calisiyor() and m.wifi_aygiti() is not None and m.wifi_acik() and m.tarama_eski(20):
            m.tara()                          # sonuclar gelince acik menu yenilenir
        menu.show_all()
        self._menu = menu
        try:
            ok, _ekran, alan, _yon = si.get_geometry()
        except Exception:
            ok = False
        if not ok:
            menu.popup(None, None, Gtk.StatusIcon.position_menu, si, dugme, zaman)
            return
        # Simgeye capali: menu simgenin ustunde acilir, alt kenari sabit kalir. Tarama sonucu ag eklenince
        # menu yukari dogru buyur (eski position_menu yolu buyuyen menuyu yeniden yerlestirmiyor, alti kesiliyordu).
        self._ag_menu_alan = alan
        self._ag_menu_ac(menu)

    def _ag_menu_ac(self, menu):
        menu.set_property("anchor-hints", Gdk.AnchorHints.FLIP_Y | Gdk.AnchorHints.SLIDE | Gdk.AnchorHints.RESIZE)
        menu.popup_at_rect(Gdk.get_default_root_window(), self._ag_menu_alan, Gdk.Gravity.NORTH_WEST,
                           Gdk.Gravity.SOUTH_WEST, None)

    def _ag_menu_kapandi(self, menu):
        if self._ag_menu is menu:
            self._ag_menu = None

    def _ag_menu_imzasi(self):
        """Acik menunun yeniden kurulmasini gerektiren durum (sinyal gucu degisimi haric: imlec yerinde kalsin)."""
        m = self.ag
        b = m.bilgi()
        return (b["durum"], b.get("ad"), b.get("ag_kapali"), m.wifi_acik(), m.taraniyor(),
                tuple(sorted(m.islemler.items(), key=repr)),
                tuple((d["yol"], d["durum"], d.get("kablo"), d["etkin"]) for d in m.aygitlar()),
                tuple((a["ssid"], a["bagli"], a["etkin"], a["guvenlik"], a["kayitli"])
                      for a in m.aglar()[:AG_MENU_EN_COK]))

    def _ag_menu_yenile(self):
        menu = self._ag_menu
        if menu is None or not menu.get_visible():
            return
        imza = self._ag_menu_imzasi()
        if imza == self._ag_menu_imza:
            return
        self._ag_menu_imza = imza
        for c in menu.get_children():
            c.destroy()
        self._ag_menu_doldur(menu)
        menu.show_all()
        # GTK acik menunun pencere boyutunu icerikle buyutmuyor (olculdu: istenen 411, pencere 386 kaldi; alt
        # kisim kayan oka donusuyor). Menu penceresi boyutlandirilabilir yapilip elle buyutulur, boyut X'e
        # islenince simgeye gore yeniden yerlestirilir (ayri GTK denemesiyle dogrulandi).
        _en_az, dogal = menu.get_preferred_size()
        ust = menu.get_toplevel()
        ust.set_resizable(True)
        ust.resize(max(1, dogal.width), max(1, dogal.height))
        menu.reposition()
        GLib.timeout_add(60, lambda: menu.get_visible() and menu.reposition() and False)

    def _ag_menu_doldur(self, menu):
        m = self.ag
        b = m.bilgi()
        d = b["durum"]

        def ekle(oge):
            menu.append(oge)
            return oge

        def baslik(etiket):
            oge = ekle(Gtk.MenuItem(label=etiket))
            oge.set_sensitive(False)
            return oge

        def eylem(etiket, f, duyarli=True):
            oge = ekle(Gtk.MenuItem(label=etiket))
            oge.connect("activate", lambda _i: f())
            oge.set_sensitive(duyarli)
            return oge
        baslik(m.ipucu(b).split("\n")[0])
        ekle(Gtk.SeparatorMenuItem())
        if d == "yok":
            eylem(M("Ağ hizmetini başlat", "Start the network service"), lambda: m.hizmeti_baslat(self._ag_hata))
        elif b.get("ag_kapali"):
            eylem(M("Ağı etkinleştir", "Enable networking"), lambda: m.ag_etkinlestir(self._ag_hata))
        else:
            kablolu = [x for x in m.aygitlar() if x["tur"] == TUR_KABLOLU]
            if kablolu:
                baslik(M("Kablolu ağ", "Wired network"))
                for x in kablolu:
                    ekle(self._ag_kablolu_oge(x))
                ekle(Gtk.SeparatorMenuItem())
            wifi = m.wifi_aygiti()
            if wifi is None:
                baslik(M("Wi-Fi bağdaştırıcısı yok", "No Wi-Fi adapter"))
            else:
                acik = m.wifi_acik()
                g = Gtk.CheckMenuItem(label=M("Wi-Fi açık", "Wi-Fi on") if m.wifi_donanim_acik() else
                                      M("Wi-Fi (donanım anahtarıyla kapalı)", "Wi-Fi (off by hardware switch)"))
                g.set_active(acik)
                g.set_sensitive(m.wifi_donanim_acik())
                g.connect("toggled", lambda i: m.wifi_ac(i.get_active(), self._ag_hata))
                ekle(g)
                if acik:
                    taraniyor = m.taraniyor()
                    aglar = m.aglar()[:AG_MENU_EN_COK]
                    baslik(M("Wi-Fi ağları", "Wi-Fi networks") + (M(" (taranıyor…)", " (scanning…)") if taraniyor else ""))
                    for ag in aglar:
                        ekle(self._ag_wifi_oge(ag))
                    if not aglar:
                        baslik("    " + (M("Aranıyor…", "Searching…") if taraniyor else M("Ağ bulunamadı", "No networks found")))
                    yen = ekle(Gtk.MenuItem(label=M("Yenile (ağları tara)", "Refresh (scan for networks)")))
                    yen.set_sensitive(not taraniyor)
                    yen.connect("button-release-event", lambda _i, _e: (m.tara(), True)[1])   # menu acik kalir
                    yen.connect("activate", lambda _i: m.tara())
                    eylem(M("Gizli ağa bağlan…", "Connect to a hidden network…"), self.gizli_ag)
                    if 40 <= wifi["durum"] <= AYGIT_ETKIN:
                        eylem(M("Wi-Fi bağlantısını kes", "Disconnect Wi-Fi"),
                              lambda: m.aygit_kes(wifi["yol"], self._ag_hata))
        ekle(Gtk.SeparatorMenuItem())
        eylem(M("Ağ bağlantıları…", "Network connections…"), self.ag_penceresi_ac)
        eylem(M("Gelişmiş ağ ayarları…", "Advanced network settings…"), self.gelismis_ac, d != "yok")
        if self._ag_menu_sag:
            ekle(Gtk.SeparatorMenuItem())
            eylem(M("Panel ayarları…", "Panel settings…"), lambda: arka_planda(PANEL_AYARLARI))

    def _ag_kablolu_oge(self, x):
        m = self.ag
        e = m.etkin(x["etkin"])
        bagli = bool(e) and e["durum"] in (ETKIN_BAGLANIYOR, ETKIN_BAGLI)
        if x["yol"] in m.islemler:
            durum = m.islemler[x["yol"]]
        elif e and e["durum"] == ETKIN_BAGLI:
            durum = M("bağlı", "connected")
        elif bagli:
            durum = M("bağlanıyor…", "connecting…")
        elif x.get("kablo"):
            durum = M("bağlı değil", "not connected")
        else:
            durum = M("kablo takılı değil", "cable unplugged")
        ad = e["id"] if e else M("Kablolu bağlantı", "Wired connection")
        oge = Gtk.CheckMenuItem(label="%s (%s) · %s" % (ad, x["ad"], durum))
        oge.set_draw_as_radio(True)
        oge.set_active(bagli)
        oge.set_sensitive(bool(bagli or x.get("kablo")) and x["yol"] not in m.islemler)
        if not bagli:
            oge.set_tooltip_text(M("Tıkla: bağlan", "Click: connect"))
            oge.connect("activate", lambda _i: m.kablolu_baglan(x["yol"], self._ag_hata))
        return oge

    def _ag_wifi_oge(self, ag):
        m = self.ag
        oge = Gtk.CheckMenuItem()
        oge.set_draw_as_radio(True)
        oge.set_active(ag["bagli"])
        kutu = Gtk.Box(spacing=6)
        kutu.pack_start(Gtk.Image.new_from_icon_name(ag_simgesi(ag), Gtk.IconSize.MENU), False, False, 0)
        lb = Gtk.Label(label=ag["ad"], xalign=0)
        lb.set_ellipsize(Pango.EllipsizeMode.END)
        lb.set_max_width_chars(26)
        kutu.pack_start(lb, True, True, 0)
        islem = m.islemler.get(ag["ssid"])
        sag = islem or (M("bağlanıyor…", "connecting…") if ag["bagli"] and not ag["etkin"] else yuzde(ag["guc"]))
        s = Gtk.Label(label=sag)
        s.get_style_context().add_class("dim-label")
        kutu.pack_end(s, False, False, 0)
        oge.add(kutu)
        oge.set_tooltip_text(guvenlik_metni(ag["guvenlik"]) + (" · " + M("kayıtlı", "saved") if ag["kayitli"] else ""))
        oge.set_sensitive(islem is None)
        if not ag["bagli"]:
            oge.connect("activate", lambda _i: self.ag_baglan(ag))
        return oge

    def ag_baglan(self, ag, hata=None):
        """Wi-Fi agina baglan: kayitli baglanti varsa etkinlestir; yoksa (ya da parola yanlissa) parola sor."""
        m = self.ag
        g = ag["guvenlik"]
        if g in ("kurumsal", "wep"):
            self._ag_gelismis_uyari(ag["ad"], g)
            return
        kayit = m.kayitli_baglanti(ag["ssid"])

        def sonuc(ok, mesaj, parola_hatasi=False):
            if parola_hatasi:
                self.ag_baglan(ag, hata=mesaj + " " + M("Parolayı yeniden girin.", "Enter the password again."))
                return
            self._ag_hata(ok, mesaj)
        if kayit and hata is None:
            m.etkinlestir(ag, kayit, sonuc)
            return
        if g in ("acik", "owe"):
            m.yeni(ag, None, sonuc)
            return

        def cevap(s):
            if s is None:
                return
            kayitli = m.kayitli_baglanti(ag["ssid"])     # pencere acikken degismis olabilir
            if kayitli:
                m.parola_degistir(ag, kayitli, s["parola"], sonuc)
            else:
                m.yeni(ag, s["parola"], sonuc)
        ParolaPenceresi(ag["ad"], g, hata, cevap)

    def gizli_ag(self):
        m = self.ag

        def cevap(s):
            if s is None:
                return
            ag = {"ssid": s["ssid"], "ad": ssid_metni(s["ssid"]), "guvenlik": s["guvenlik"], "ap": None, "gizli": True,
                  "guc": 0}

            def sonuc(ok, mesaj, parola_hatasi=False):
                if parola_hatasi:
                    self.ag_baglan(ag, hata=mesaj)
                else:
                    self._ag_hata(ok, mesaj)
            kayit = m.kayitli_baglanti(ag["ssid"])
            if kayit and s["parola"] is None:
                m.etkinlestir(ag, kayit, sonuc)
            elif kayit:
                m.parola_degistir(ag, kayit, s["parola"], sonuc)
            else:
                m.yeni(ag, s["parola"], sonuc)
        ParolaPenceresi("", "wpa-psk", None, cevap, gizli=True)

    def gelismis_ac(self):
        yol = yol_bul("nm-connection-editor")
        if "/" not in yol or not arka_planda([yol]):
            self._ag_hata(False, M("Gelişmiş ağ ayarları açılamadı: nm-connection-editor kurulu değil "
                                   "(network-manager-gnome paketi).", "Could not open the advanced network settings: "
                                   "nm-connection-editor is not installed (network-manager-gnome package)."))

    def _ag_gelismis_uyari(self, ad, neden):
        baslik = {"kurumsal": M("“%s” kurumsal (802.1X) bir ağ", "“%s” is an enterprise (802.1X) network"),
                  "wep": M("“%s” eski WEP şifrelemesini kullanıyor", "“%s” uses old WEP encryption"),
                  "vpn": M("“%s” bir VPN bağlantısı", "“%s” is a VPN connection")}.get(
            neden, M("“%s” ek bilgi istiyor", "“%s” needs more information")) % ad
        d = Gtk.MessageDialog(message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.NONE, text=baslik)
        d.format_secondary_text(M("Bu ağ için Gelişmiş ağ ayarlarını kullanın: kullanıcı adı, sertifika gibi "
                                  "ayarlar orada yapılır.", "Use the Advanced network settings for this network: "
                                  "user name, certificate and similar settings are made there."))
        d.add_button(M("Kapat", "Close"), Gtk.ResponseType.CANCEL)
        d.add_button(M("Gelişmiş ağ ayarları…", "Advanced network settings…"), Gtk.ResponseType.OK)
        d.set_default_response(Gtk.ResponseType.OK)
        d.set_keep_above(True)
        d.set_position(Gtk.WindowPosition.CENTER)

        def yanit(w, r):
            w.destroy()
            if r == Gtk.ResponseType.OK:
                self.gelismis_ac()
        d.connect("response", yanit)
        d.show_all()

    def _ag_hata(self, ok, mesaj, *_a):
        if ok or not mesaj:
            return
        if self.ag_penceresi is not None:
            self.ag_penceresi.mesaj_goster(mesaj)
            self.ag_penceresi.w.present()
            return
        d = Gtk.MessageDialog(message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.CLOSE,
                              text=M("Ağ bağlantısı", "Network connection"))
        d.format_secondary_text(str(mesaj))
        d.set_keep_above(True)
        d.set_position(Gtk.WindowPosition.CENTER)
        d.connect("response", lambda w, _r: w.destroy())
        d.show_all()

    def ag_penceresi_ac(self):
        if self.ag_penceresi is None:
            self.ag_penceresi = AgPenceresi(self, self._ag_penceresi_kapandi)
        else:
            self.ag_penceresi.w.present()

    def _ag_penceresi_kapandi(self):
        self.ag_penceresi = None
        GLib.timeout_add(1500, bellegi_birak)
        if self._ag is not None and not (self.tepsi and ag_tepside(self.ayar)):
            self._ag.kapat()
        self._bagimsiz_bitti()

    def _bagimsiz_bitti(self):
        pencere = self.ses_penceresi or self.bt_penceresi or self.ag_penceresi
        if not self.tepsi and not pencere:
            self._cikis()
        elif self.tepsi and not tepsi_gerekli(self.ayar) and not pencere:
            self._cikis()


def main(argv):
    arg = argv[1] if len(argv) > 1 else "--tepsi"
    if arg in ("-h", "--help", "--yardim"):
        print(__doc__)
        return 0
    if arg == "--durum":
        return cli_durum()
    if arg == "--ses":
        if len(argv) < 3:
            print("kullanim: carotos-tepsi --ses +5|-5|N|sessiz|ac|degistir", file=sys.stderr)
            return 2
        return cli_ses(argv[2])
    if arg in ("--ses-penceresi", "--bluetooth", "--ag"):
        if tepsiye_sinyal(signal.SIGUSR1 if arg == "--ses-penceresi" else signal.SIGUSR2,
                          "ag" if arg == "--ag" else None):
            return 0
        gtk_yukle()
        u = Uygulama(tepsi=False)
        if arg == "--ses-penceresi":
            u.ses_penceresi_ac()
        elif arg == "--ag":
            u.ag_penceresi_ac()
        else:
            u.bt_penceresi_ac()
        Gtk.main()
        return 0
    if arg != "--tepsi":
        print(__doc__, file=sys.stderr)
        return 2
    if not tepsi_gerekli(panel_ayari()):
        return 0                 # ses, bluetooth ve ag (bu surecte) kapali: calisacak bir sey yok
    if kilit_al() is None:
        return 0                 # zaten calisiyor
    for k, v in (("NO_AT_BRIDGE", "1"), ("GIO_USE_VFS", "local"), ("GIO_USE_VOLUME_MONITOR", "unix")):
        if k in os.environ:
            _ILK_ORTAM[k] = os.environ[k]
        os.environ[k] = v           # erisilebilirlik koprusu ve gvfs modulleri yuklenmez (RAM)
    gtk_yukle()
    Uygulama(tepsi=True)
    # Betik her acilista derlenir (betik oldugu icin .pyc yok); derleme ve ilk D-Bus okumalarinin biraktigi bos
    # yigin isletim sistemine geri verilir (olculdu: ~4 MB anonim bellek)
    GLib.timeout_add_seconds(6, bellegi_birak)
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
