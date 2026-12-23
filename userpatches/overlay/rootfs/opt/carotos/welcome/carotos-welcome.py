#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CarotOS Karşılama Sihirbazı (AUL / IceWM sürümü)
Upstream CarotOS 1.4 (141817e) sihirbazından türetilmiştir; masaüstüne özgü kısımlar IceWM karşılıklarıyla
değiştirilmiş (pencere teması, arka plan, GTK koyu/açık tercihi), kurucu/canlı oturum sayfaları çıkarılmıştır.
İlk açılışta çalışır, CarotOS'u ve Linux'un temellerini tanıtır.

Kullanım:
    carotos-welcome              Normal açılış
    carotos-welcome --autostart  Oturum açılışında (tercih kapalıysa sessizce çıkar)
    carotos-welcome --ayarlar    Doğrudan "Görünüm ve Kişiselleştirme" sayfalarını açar (tanıtım turu yok;
                                 son sayfada "Bitir" seçimleri uygular ve kapanır)
    carotos-welcome --panel      Yalnız Kişiselleştir sayfası (görev çubuğu, göstergeler, tepsi simgeleri);
                                 Menü > Ayarlar > Panel Ayarları buradan açılır

Bellek notu (hedef: tüm sistem <=250 MB): ağır modüller (subprocess, threading, configparser, sistem_dili)
ihtiyaç anında içe aktarılır; sayfalar ilk gösterildiğinde kurulur, görsel/duvar kâğıdı sayfaları ayrılınca
bellekten atılır; sürekli çalışan zamanlayıcı yoktur; pencere kapanınca süreç tamamen çıkar.
"""

import json
import os
import re
import sys


def _sessiz_cikis_mi():
    """--autostart ile cagrildi ve kullanici 'bir daha gosterme' dediyse True. GTK yuklenmeden bakilir:
    her oturum acilisinda ~50 MB'lik bir sureci bosuna baslatmamak icin (bkz. ayarlari_dogrula)."""
    if "--autostart" not in sys.argv:
        return False
    yol = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
                       "carotos-welcome", "settings.json")
    try:
        with open(yol, "r", encoding="utf-8") as fh:
            kayit = json.load(fh)
    except (OSError, ValueError):
        return False
    return isinstance(kayit, dict) and kayit.get("show_on_startup") is False


if __name__ == "__main__" and _sessiz_cikis_mi():
    sys.exit(0)

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib, Pango

# Ortak grafit tema: kurulu sistemde /opt/carotos/ortak, depoda kardes klasor
sys.dont_write_bytecode = True      # ortak klasore __pycache__ yazilmasin
ORTAK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "ortak")
if ORTAK not in sys.path:
    sys.path.insert(0, ORTAK)
import dil  # noqa: E402  (ortak dil katmani: ortak/dil.py)
_BURASI = os.path.dirname(os.path.abspath(__file__))
if _BURASI not in sys.path:
    sys.path.insert(0, _BURASI)
import gezinme  # noqa: E402  (merkez-kol gezinme modeli: gezinme.py)
import tema  # noqa: E402

VURGU = "karsilama"                 # ortak/tema.py: marka mavisi

# CarotOS AUL lacivert paleti. ortak/tema.py (tum uygulamalarin paylastigi) dosyasina dokunmadan, yalniz bu
# surecin icinde zemin/kart/yazi tonlari IceWM temasiyla (lacivert #001239, mavi #5196d6) hizalanir.
MARKA_LACIVERT = "#001239"
MARKA_MAVI = "#5196d6"
MARKA_TURUNCU = "#f5a35c"
tema.ZEMINLER["dark"].update({
    "zemin": MARKA_LACIVERT, "yan": "#000c2b", "kart": "#0a1d49", "kart2": "#102757",
    "cizgi": "#1d376a", "yazi": "#e6edf7", "soluk": "#9db0d0", "silik": "#5f7399",
})
tema.ZEMINLER["light"].update({
    "zemin": "#f3f6fb", "yan": "#e6ecf5", "kart": "#ffffff", "kart2": "#edf2f9",
    "cizgi": "#d3deec", "yazi": "#0f1b33", "soluk": "#52627f", "silik": "#8c9ab3",
})
tema.VURGULAR[VURGU] = MARKA_MAVI

APP_VERSION = "AUL"
APP_CODENAME = "ARM Ultra Light"

CONFIG_DIR = os.path.join(GLib.get_user_config_dir(), "carotos-welcome")
CONFIG_FILE = os.path.join(CONFIG_DIR, "settings.json")

IMG_DIR = os.environ.get("CAROTOS_IMG_DIR") or "/usr/share/carotos/welcome"

# Logo icin sirayla denenecek yollar (ilk bulunan kullanilir).
# NOT: Guvenlik Paneli ikonu yedek olarak KULLANILMAZ; aksi halde logo.png
# yoksa karsilama ekraninda yanlis marka (kalkan) gozukuyordu. Her zaman
# CarotOS logosu (logo.png) kullanilir.
LOGO_CANDIDATES = [
    os.path.join(IMG_DIR, "logo.png"),
    "/usr/share/carotos/welcome/logo.png",
    "/usr/share/carotos/logo.png",
]


def ufw_durumu(yol):
    """ufw acik mi: /etc/ufw/ufw.conf'taki ENABLED satirindan, parola istemeden (Guvenlik Paneli ile ayni desen).
    True/False; dosya okunamaz ya da deger tanimsizsa None."""
    try:
        with open(yol, encoding="utf-8", errors="replace") as fh:
            satirlar = fh.read(65536).splitlines()
    except OSError:
        return None
    durum = None
    for satir in satirlar:                     # kabuk dosyasi gibi okunur: son atama gecerli
        satir = satir.strip()
        if satir.startswith("ENABLED="):
            deger = satir.split("=", 1)[1].strip().strip("'\"").lower()
            durum = True if deger == "yes" else False if deger == "no" else None
    return durum


# ---------------------------------------------------------------------------
# Metinler
# ---------------------------------------------------------------------------

UI = {
    "window_title": {"tr": "CarotOS'a Hoş Geldiniz", "en": "Welcome to CarotOS"},
    "back": {"tr": "Geri", "en": "Back"},
    "next": {"tr": "İleri", "en": "Next"},
    "finish": {"tr": "Bitir", "en": "Finish"},
    "dont_show": {
        "tr": "Açılışta bir daha gösterme",
        "en": "Don't show this at startup again",
    },
    "language": {"tr": "Dil", "en": "Language"},
    "theme_light": {"tr": "Açık tema", "en": "Light theme"},
    "theme_dark": {"tr": "Koyu tema", "en": "Dark theme"},
    "image_missing": {
        "tr": "(görsel bulunamadı)",
        "en": "(image not found)",
    },
}


# Sayfa icerigi veri olarak tutulur; boylece metin duzenlemek icin
# arayuz koduna dokunmak gerekmez.
#
# Govde ogeleri:
#   ("p",       {tr, en})                      paragraf
#   ("bullets", [ {tr, en}, ... ])             madde listesi
#   ("pairs",   [ (sol, {tr, en}), ... ])      iki sutunlu tablo
#   ("code",    "metin")                       tek satirlik komut kutusu
#   ("note",    {tr, en})                      vurgulu not kutusu
#   ("links",   [ (metin, url, {tr, en}), ... ]) tiklanabilir web baglantilari
#   ("grid",    [ (baslik, {tr, en}), ... ])   iki sutunlu kutu izgarasi
#   ("ufw_anahtar", {baslik, alt, acik, kapali, bilinmiyor, hata: {tr, en}})
#                                               guvenlik duvari anahtari (pkexec carotos-ufw-ayar);
#                                               AUL: yardimci betik yoksa blok hic gosterilmez
#   ("action",  ({tr, en} baslik, {tr, en} alt, [komut, ...]))
#                                               tiklandiginda bir uygulama acan buyuk kutu

PAGES = [
    {
        "id": "welcome",
        "hero": True,
        "title": {
            "tr": f"CarotOS {APP_VERSION}",
            "en": f"CarotOS {APP_VERSION}",
        },
        "subtitle": {
            "tr": "Siber güvenlik eğitimi için ARM kartlarda çalışan hafif Linux",
            "en": "A lightweight Linux for ARM boards, built for cybersecurity education",
        },
        "body": [
            ("konfor", None),           # Konfor Modu karti: ilk ekranda, kaydirmadan gorunsun
            ("p", {
                "tr": "Bu kısa tanıtım, sisteminizi tanımanıza yardımcı olur. "
                      "Linux'u ilk kez kullanıyorsanız buradaki sayfalar "
                      "başlamanız için yeterlidir.",
                "en": "This short tour will help you get to know your system. "
                      "If this is your first time using Linux, these pages are "
                      "enough to get you started.",
            }),
            ("p", {
                "tr": "İstediğiniz zaman Başlat menüsünde CarotOS Uygulamaları > "
                      "Karşılama Sihirbazı yolundan tekrar açabilirsiniz. Görünümü "
                      "sonradan değiştirmek için Başlat menüsündeki “Görünüm ve "
                      "Kişiselleştirme” yeterlidir.",
                "en": "You can reopen it any time from Start menu > CarotOS "
                      "Applications > Welcome Wizard. To change the look later, use "
                      "“Appearance and Personalisation” in the Start menu.",
            }),
        ],
    },
    {
        "id": "appearance",
        "custom": "appearance",
        "title": {"tr": "Görünüm ve dil", "en": "Appearance and language"},
        "subtitle": {
            "tr": "Sisteminizin görünümünü ve dilini seçin",
            "en": "Choose how your system looks and which language it uses",
        },
    },
    {
        "id": "wmtheme",
        "custom": "wmtheme",
        "title": {"tr": "Pencere teması", "en": "Window theme"},
        "subtitle": {
            "tr": "Pencere çerçevelerinin ve görev çubuğunun görünümünü seçin",
            "en": "Choose how window frames and the taskbar look",
        },
    },
    {
        "id": "wallpaper",
        "custom": "wallpaper",
        "title": {"tr": "Masaüstü arka planı", "en": "Desktop wallpaper"},
        "subtitle": {
            "tr": "Bir resim ya da düz renk seçin",
            "en": "Choose a picture or a solid colour",
        },
    },
    {
        "id": "personalize",
        "custom": "personalize",
        "title": {"tr": "Kişiselleştir", "en": "Personalise"},
        "subtitle": {
            "tr": "Görev çubuğunu, masaüstünü ve yazı boyutunu kendinize göre ayarlayın",
            "en": "Set up the taskbar, the desktop and the text size your way",
        },
    },
    {
        "id": "hub",
        "title": {"tr": "Ne öğrenmek istersin?", "en": "What would you like to learn?"},
        "subtitle": {
            "tr": "İstediğin konuyu seç, bitirdiğin konunun yanında ✓ görünür. Hepsini görmek zorunda değilsin; "
                  "dilediğin zaman “Konuları atla” ile sona geçebilirsin.",
            "en": "Pick any topic; a ✓ appears next to the ones you finish. You don't have to see them all; "
                  "you can jump to the end any time with “Skip topics”.",
        },
        "body": [("hub", None)],
    },
    {
        "id": "linux",
        "title": {"tr": "Linux ve dağıtımlar", "en": "Linux and distributions"},
        "subtitle": {
            "tr": "CarotOS nedir, neyin üzerine kurulu?",
            "en": "What CarotOS is, and what it is built on",
        },
        "body": [
            ("p", {
                "tr": "Linux, işletim sisteminin çekirdeğidir. Tek başına kullanılmaz; "
                      "üzerine masaüstü, uygulamalar ve araçlar eklenerek bir "
                      "dağıtım (distro) hâline getirilir.",
                "en": "Linux is the core of the operating system. It is not used on "
                      "its own; a desktop, applications and tools are added on top "
                      "of it to form a distribution (distro).",
            }),
            ("p", {
                "tr": "CarotOS AUL (ARM Ultra Light), ARM kartlar için hazırlanmış "
                      "hafif bir sürümdür ve Armbian üzerine kuruludur. Armbian de "
                      "Debian 13 “Trixie” tabanlıdır; Ubuntu, Linux Mint ve Kali "
                      "Linux da aynı temelden "
                      "türeyen dağıtımlardır. Bu, Debian için yazılmış binlerce "
                      "yazılımın burada da çalıştığı anlamına gelir.",
                "en": "CarotOS AUL (ARM Ultra Light) is a lightweight edition for "
                      "ARM boards, built on Armbian. Armbian is itself based on "
                      "Debian 13 “Trixie”; Ubuntu, Linux Mint and Kali Linux are also "
                      "derived from the same base. This means the thousands of "
                      "programs written for Debian run here as well.",
            }),
            ("pairs", [
                ("Debian 13", {"tr": "Temel sistem", "en": "Base system"}),
                ("Armbian", {"tr": "ARM kartlar için sistem altyapısı",
                             "en": "System foundation for ARM boards"}),
                ("IceWM", {"tr": "Çok hafif masaüstü", "en": "Very light desktop"}),
                ("APT", {"tr": "Yazılım yöneticisi", "en": "Software manager"}),
                ("aarch64", {"tr": "Bu sistemin işlemci mimarisi (ARM 64 bit). "
                                   "Terminalde uname -m yazınca görürsünüz.",
                             "en": "This system's CPU architecture (64-bit ARM). "
                                   "Run uname -m in a terminal to see it."}),
                ("U-Boot", {"tr": "Açılış yükleyicisi; PC'lerdeki GRUB'ın karşılığı.",
                            "en": "The boot loader; the counterpart of GRUB on PCs."}),
                (".img", {"tr": "Sistem kalıbı. SD karta ya da USB belleğe yazılır "
                                "(PC'lerdeki .iso gibi).",
                          "en": "The system image. It is written to an SD card or USB "
                                "drive (like an .iso on PCs)."}),
            ]),
        ],
    },
    {
        "id": "desktop",
        "title": {"tr": "Masaüstü", "en": "The desktop"},
        "subtitle": {
            "tr": "Tek görev çubuğu, az bellek",
            "en": "One taskbar, little memory",
        },
        "body": [
            ("bullets", [
                {"tr": "Görev çubuğu ekranın altındadır (Kişiselleştir sayfasından "
                       "üste alabilirsiniz). Solda Başlat düğmesi ve hızlı başlatma "
                       "düğmeleri (Carot Merkezi, Terminal, Dosyalar, Firefox), ortada "
                       "açık pencereler, sağda saat bulunur.",
                 "en": "The taskbar is at the bottom of the screen (you can move it to "
                       "the top on the Personalise page). The Start button and "
                       "quick-launch buttons (Carot Center, Terminal, Files, Firefox) "
                       "are on the left, open windows in the middle and the clock on "
                       "the right."},
                {"tr": "Başlat menüsünü Super (Windows) tuşuyla açarsınız. Carot "
                       "Merkezi, tüm CarotOS uygulamalarını tek pencerede toplar; "
                       "Super+Space ile açılır.",
                 "en": "Open the Start menu with the Super (Windows) key. Carot "
                       "Center gathers all CarotOS apps in one window; open it with "
                       "Super+Space."},
                {"tr": "Dört çalışma alanı vardır; Super+1 … Super+4 ile aralarında "
                       "geçersiniz. İsterseniz görev çubuğunda numaralı düğmeler de "
                       "gösterebilirsiniz (Kişiselleştir sayfası).",
                 "en": "There are four workspaces; switch between them with Super+1 … "
                       "Super+4. You can also show numbered buttons on the taskbar "
                       "(Personalise page)."},
                {"tr": "Masaüstü simgelerini, çöp kutusunu ve takılan USB bellekleri "
                       "Dosyalar (PCManFM) çizer. İstemezseniz Kişiselleştir "
                       "sayfasından masaüstünü kapatıp bellek kazanabilirsiniz.",
                 "en": "Files (PCManFM) draws the desktop icons, the trash and "
                       "inserted USB drives. If you do not need them, you can turn "
                       "the desktop off on the Personalise page to save memory."},
                {"tr": "Oturum açma ekranından (greetd) girersiniz. Çıkmak, yeniden "
                       "başlatmak ya da kapatmak için Başlat menüsündeki Güç "
                       "bölümünü kullanın.",
                 "en": "You sign in from the login screen (greetd). To log out, "
                       "restart or shut down use the Power section of the Start "
                       "menu."},
            ]),
            ("pairs", [
                ("Super", {"tr": "Başlat menüsünü açar (Ctrl+Esc de çalışır).",
                           "en": "Opens the Start menu (Ctrl+Esc works too)."}),
                ("Super+Space", {"tr": "Carot Merkezi'ni açar.",
                                 "en": "Opens Carot Center."}),
                ("Super+E", {"tr": "Dosyalar'ı açar.", "en": "Opens Files."}),
                ("Super+T", {"tr": "Terminal açar.", "en": "Opens a terminal."}),
                ("Super+L", {"tr": "Ekranı kilitler.", "en": "Locks the screen."}),
                ("Super+D", {"tr": "Masaüstünü gösterir.", "en": "Shows the desktop."}),
                ("Super+1 … 4", {"tr": "Çalışma alanına geçer.",
                                 "en": "Switches to that workspace."}),
                ("PrintScreen", {"tr": "Ekran görüntüsünü Resimler klasörüne kaydeder.",
                                 "en": "Saves a screenshot to the Pictures folder."}),
                ("Alt+Tab", {"tr": "Açık pencereler arasında geçiş yapar.",
                             "en": "Switches between open windows."}),
                ("Alt+F4", {"tr": "Etkin pencereyi kapatır.",
                            "en": "Closes the active window."}),
                ("Alt+F10", {"tr": "Etkin pencereyi büyütür.",
                             "en": "Maximizes the active window."}),
            ]),
        ],
    },
    {
        "id": "files",
        "title": {"tr": "Dosya sistemi", "en": "The file system"},
        "subtitle": {
            "tr": "Linux'ta sürücü harfi yoktur; her şey tek bir ağaçtadır",
            "en": "Linux has no drive letters; everything lives in one tree",
        },
        "image": "filesystem.png",
        "body": [
            ("p", {
                "tr": "Windows'taki C: ve D: sürücülerinin yerine Linux'ta tek bir "
                      "kök dizin vardır: /  Diğer her şey onun altındadır.",
                "en": "Instead of C: and D: drives, Linux has a single root "
                      "directory: /  Everything else sits underneath it.",
            }),
            ("pairs", [
                ("/home", {"tr": "Kullanıcı dosyaları. Sizin alanınız burasıdır.",
                           "en": "User files. This is your space."}),
                ("/etc", {"tr": "Sistem ayarları. Metin dosyalarından oluşur.",
                          "en": "System settings, stored as plain text files."}),
                ("/usr", {"tr": "Kurulu programlar ve paylaşılan dosyalar.",
                          "en": "Installed programs and shared files."}),
                ("/var", {"tr": "Değişen veriler: günlük kayıtları, önbellek.",
                          "en": "Changing data: logs and caches."}),
                ("/opt", {"tr": "Ek yazılımlar. CarotOS uygulamaları buradadır.",
                          "en": "Extra software. The CarotOS apps live here."}),
                ("/boot", {"tr": "Açılış dosyaları (çekirdek, U-Boot ayarları). "
                                 "Elle değiştirmeyin.",
                           "en": "Boot files (kernel, U-Boot settings). Do not edit "
                                 "these by hand."}),
            ]),
            ("note", {
                "tr": "Dosyalarınızı Dosyalar (PCManFM) uygulamasıyla gezersiniz: "
                      "Super+E ya da görev çubuğundaki Dosyalar düğmesi. Takılan USB "
                      "bellekler masaüstünde ve Dosyalar'ın kenar çubuğunda görünür.",
                "en": "Browse your files with Files (PCManFM): Super+E or the Files "
                      "button on the taskbar. Inserted USB drives show up on the "
                      "desktop and in the sidebar of Files.",
            }),
        ],
    },
    {
        "id": "home",
        "title": {"tr": "Ev klasörünüz", "en": "Your home folder"},
        "subtitle": {
            "tr": "Kişisel dosyalarınızın bulunduğu yer",
            "en": "Where your personal files live",
        },
        "image": "home.png",
        "body": [
            ("p", {
                "tr": "Ev klasörünüz /home altında, kullanıcı adınızla açılır. "
                      "İçindeki klasörler Windows'takilerle aynı işi görür.",
                "en": "Your home folder sits under /home, named after your user "
                      "account. The folders inside serve the same purpose as their "
                      "Windows counterparts.",
            }),
            ("note", {
                "tr": "Adı nokta ile başlayan dosyalar gizlidir; ayar dosyalarıdır. "
                      "Terminalde ls -a ile, Dosyalar'da ise Ctrl+H ile görünür "
                      "hâle gelirler.",
                "en": "Files whose names start with a dot are hidden; they hold "
                      "settings. Run ls -a in the terminal to reveal them, or press "
                      "Ctrl+H in Files.",
            }),
        ],
    },
    {
        "id": "software",
        "title": {"tr": "Yazılım kurmak", "en": "Installing software"},
        "subtitle": {
            "tr": "Depolar: güvenli ve merkezî kurulum",
            "en": "Repositories: safe, centralised installation",
        },
        "body": [
            ("p", {
                "tr": "Linux'ta yazılım internetten .exe indirilerek kurulmaz. "
                      "Depolar adı verilen, imzalanmış ve denetlenmiş kaynaklardan "
                      "gelir. Bu, kurduğunuz yazılımın değiştirilmediğini garanti eder.",
                "en": "On Linux you do not install software by downloading .exe files. "
                      "It comes from repositories: signed, reviewed sources. This "
                      "guarantees that what you install has not been tampered with.",
            }),
            ("p", {
                "tr": "Terminalden kurmak için:",
                "en": "To install from the terminal:",
            }),
            ("code", "sudo apt update"),
            ("code", "sudo apt install PAKET_ADI"),
            ("note", {
                "tr": "sudo, bir komutu yönetici yetkisiyle çalıştırır ve kendi "
                      "parolanızı sorar. Yönetici işlemleri bu sistemde sudo "
                      "üzerinden yapılır.",
                "en": "sudo runs a command with administrator rights and asks for "
                      "your own password. Administrative work on this system goes "
                      "through sudo.",
            }),
            ("note", {
                "tr": "Bu sistem ARM64 (aarch64) olduğu için depolardan yalnızca "
                      "arm64 paketleri kurulur; PC'ler için derlenmiş (amd64) bir "
                      "program burada çalışmaz. Web tarayıcısı Firefox ESR'dir. "
                      "Okul (MEB) ağındaki sitelerde sertifika uyarısı alırsanız "
                      "Başlat menüsündeki “Sertifika Ekle (MEB)” yardımcısı ile "
                      "sertifikayı Firefox'a ekleyebilirsiniz.",
                "en": "This system is ARM64 (aarch64), so the repositories provide "
                      "arm64 packages only; a program built for PCs (amd64) will not "
                      "run here. The web browser is Firefox ESR. If sites on the "
                      "school (MEB) network show a certificate warning, use the "
                      "“Add Certificate (MEB)” helper in the Start menu to add the "
                      "certificate to Firefox.",
            }),
        ],
    },
    {
        "id": "magaza",
        "title": {"tr": "CarotOS Mağaza", "en": "CarotOS Store"},
        "subtitle": {
            "tr": "Uygulamaları tek tıkla, terminale gerek kalmadan kurun",
            "en": "Install applications with a single click, without the terminal",
        },
        "image": "magaza.png",
        "body": [
            ("p", {
                "tr": "CarotOS Mağaza, seçilmiş uygulamaları apt üzerinden kuran "
                      "grafik bir mağazadır. Kategorilere ayrılmış uygulamaları "
                      "gezebilir, arama yapabilir ve her birini tek bir düğmeyle "
                      "kurabilir ya da kaldırabilirsiniz.",
                "en": "CarotOS Store is a graphical store that installs curated "
                      "applications through apt. You can browse apps by category, "
                      "search, and install or remove each one with a single button.",
            }),
            ("bullets", [
                {"tr": "Grafik, Ofis, İnternet, Medya, Geliştirme, Sistem ve "
                       "Güvenlik kategorileri bulunur.",
                 "en": "Categories for Graphics, Office, Internet, Media, "
                       "Development, System and Security."},
                {"tr": "Kurulum ve kaldırma, yönetici parolası sorularak güvenli "
                       "biçimde yapılır.",
                 "en": "Installing and removing is done securely, prompting for "
                       "the administrator password."},
                {"tr": "Kurulu uygulamalar bir rozetle işaretlenir; depo listesi "
                       "tek düğmeyle yenilenir.",
                 "en": "Installed apps are marked with a badge; the repository "
                       "list refreshes with a single button."},
                {"tr": "Arayüz, sistemin diline ve temasına uyum sağlar.",
                 "en": "The interface follows the system language and theme."},
            ]),
        ],
    },
    {
        "id": "panel",
        "title": {"tr": "CarotOS Güvenlik Paneli", "en": "CarotOS Security Panel"},
        "subtitle": {
            "tr": "Komut satırı bilmeden güvenlik araçlarını kullanın",
            "en": "Use security tools without knowing the command line",
        },
        "image": "panel.png",
        "body": [
            ("p", {
                "tr": "Güvenlik araçları güçlüdür ama komut satırı sözdizimi yeni "
                      "başlayanlar için zordur. Panel, her aracı bir forma dönüştürür: "
                      "alanları doldurursunuz, komut sizin için oluşturulur.",
                "en": "Security tools are powerful, but their command-line syntax is "
                      "hard for beginners. The panel turns each tool into a form: you "
                      "fill in the fields and the command is built for you.",
            }),
            ("bullets", [
                {"tr": "Her araç için ne işe yaradığı, ne zaman kullanıldığı ve "
                       "örnek bir kullanım açıklanır.",
                 "en": "Each tool explains what it does, when to use it, and shows "
                       "an example."},
                {"tr": "Çıktı canlı olarak akar; uzun taramalarda arayüz donmaz.",
                 "en": "Output streams live; the interface stays responsive during "
                       "long scans."},
                {"tr": "Yetki gerektiren araçlar için \u201cRoot ile çalıştır\u201d seçeneği "
                       "vardır.",
                 "en": "A \u201cRun as root\u201d option is available for tools that need "
                       "elevated rights."},
                {"tr": "Dil, tema ve güvenlik duvarı ayarları Ayarlar sekmesindedir.",
                 "en": "Language, theme and firewall settings are in the Settings tab."},
            ]),
        ],
    },
    {
        "id": "tools",
        "title": {"tr": "Güvenlik araçları", "en": "Security tools"},
        "subtitle": {
            "tr": "On araç, hepsi panel üzerinden kullanılabilir",
            "en": "Ten tools, all usable through the panel",
        },
        "body": [
            ("note", {
                "tr": "Bu hafif sürümde nmap, tcpdump, nikto ve ufw hazır gelir; "
                      "diğerlerini Mağaza'nın Güvenlik kategorisinden ya da "
                      "terminalden “sudo apt install” ile kurun. Kurduktan sonra "
                      "panelden kullanabilirsiniz.",
                "en": "This light edition ships with nmap, tcpdump, nikto and ufw "
                      "preinstalled; install the others from the Store's Security "
                      "category or from the terminal with “sudo apt install”. "
                      "Then use them through the panel.",
            }),
            ("grid", [
                ("nmap", {"tr": "Ağdaki cihazları ve açık portları keşfeder.",
                          "en": "Discovers devices and open ports on a network."}),
                ("tcpdump", {"tr": "Ağ trafiğini komut satırından yakalar.",
                             "en": "Captures network traffic from the command line."}),
                ("tshark", {"tr": "Yakalanan trafiği çözümler ve okunur hâle getirir.",
                            "en": "Analyses captured traffic and makes it readable."}),
                ("aircrack-ng", {"tr": "Kablosuz ağ güvenliğini sınar.",
                                 "en": "Tests wireless network security."}),
                ("nikto", {"tr": "Web sunucularında bilinen zafiyetleri tarar.",
                           "en": "Scans web servers for known weaknesses."}),
                ("sqlmap", {"tr": "SQL enjeksiyonu açıklarını tespit eder.",
                            "en": "Detects SQL injection vulnerabilities."}),
                ("john", {"tr": "Parola karmalarının gücünü sınar.",
                          "en": "Tests the strength of password hashes."}),
                ("hydra", {"tr": "Oturum açma servislerinin dayanıklılığını ölçer.",
                           "en": "Measures how well login services resist guessing."}),
                ("ufw", {"tr": "Güvenlik duvarını yönetir.",
                         "en": "Manages the firewall."}),
                ("fail2ban", {"tr": "Tekrarlayan başarısız girişleri engeller.",
                              "en": "Blocks repeated failed login attempts."}),
            ]),
            ("note", {
                "tr": "Bu araçlar yalnızca kendi sisteminizde veya izin aldığınız "
                      "sistemlerde kullanılmalıdır. İzinsiz tarama ve test yapmak "
                      "birçok ülkede suçtur.",
                "en": "These tools must only be used on your own systems or on "
                      "systems you have permission to test. Unauthorised scanning "
                      "is a criminal offence in many countries.",
            }),
        ],
    },
    {
        "id": "usb",
        "title": {"tr": "CarotOS USB Denetimi", "en": "CarotOS USB Check"},
        "subtitle": {
            "tr": "Takılan USB belleklerini otomatik güvenlik taraması",
            "en": "Automatic security scan of inserted USB drives",
        },
        "image": "usb.png",
        "body": [
            ("p", {
                "tr": "CarotOS USB Denetimi, bir USB bellek takıldığında arka "
                      "planda çalışır ve belleği şüpheli dosyalara karşı tarar. "
                      "Dosyaların içeriğini okumaz; yalnızca ad, uzantı ve biçim "
                      "gibi ipuçlarına bakarak USB solucanı belirtilerini tespit "
                      "eder.",
                "en": "CarotOS USB Check runs in the background when a USB drive "
                      "is inserted and scans it for suspicious files. It does not "
                      "read file contents; it detects signs of USB worms using "
                      "only clues such as names, extensions and format.",
            }),
            ("bullets", [
                {"tr": "Otomatik çalıştırma dosyaları, çift uzantılar ve sahte "
                       "kısayollar gibi bilinen bulaşma yöntemlerini yakalar.",
                 "en": "Catches known infection methods such as autorun files, "
                       "double extensions and fake shortcuts."},
                {"tr": "Bulgular düşük, orta ve yüksek olarak derecelendirilir; "
                       "her biri sade bir dille açıklanır.",
                 "en": "Findings are rated low, medium and high, each explained "
                       "in plain language."},
                {"tr": "Bellek takılınca otomatik bağlanır, ancak programların "
                       "doğrudan oradan çalıştırılmasına izin verilmez. Tarama "
                       "bitince bildirim gelir; bellek masaüstünde ve Dosyalar'da "
                       "görünür.",
                 "en": "The drive is mounted automatically, but running programs "
                       "straight from it is not allowed. A notification appears when "
                       "the scan finishes; the drive shows up on the desktop and in "
                       "Files."},
                {"tr": "Tarama tamamen yereldir; hiçbir veri dışarı gönderilmez.",
                 "en": "The scan is entirely local; no data is sent anywhere."},
            ]),
        ],
    },
    {
        "id": "poligon",
        "title": {"tr": "CarotOS Poligon", "en": "CarotOS Poligon"},
        "subtitle": {
            "tr": "Öğrendiğiniz araçları güvenli bir ortamda pratik edin",
            "en": "Practice what you've learned in a safe environment",
        },
        "image": "poligon.png",
        "body": [
            ("p", {
                "tr": "Poligon, izole bir ortamda gerçek görevlerle pratik yapmanızı "
                      "sağlayan bir öğrenci ve öğretmen uygulaması çiftidir. Hiçbir "
                      "görev internete ya da başka bir sisteme erişim gerektirmez; "
                      "her şey kendi bilgisayarınızda kalır.",
                "en": "Poligon is a student/teacher application pair for practicing "
                      "with real tasks in an isolated environment. No task requires "
                      "access to the internet or another system; everything stays "
                      "on your own machine.",
            }),
            ("bullets", [
                {"tr": "Bireysel pratik: öğretmene gerek yok, rastgele bir görevle "
                       "hemen başlayıp kendi hızınızda ilerlersiniz.",
                 "en": "Individual practice: no teacher needed, start with a "
                       "random task right away and go at your own pace."},
                {"tr": "Sınıf modu: öğretmenin verdiği oda kodu ve şifreyle "
                       "katılırsınız, sınıfla birlikte ilerlersiniz.",
                 "en": "Class mode: join with the room code and password your "
                       "teacher gives you, and progress along with the class."},
                {"tr": "hydra, nmap, john, sqlmap ve tshark ile saldırı; ufw ve "
                       "fail2ban ile savunma görevleri bulunur.",
                 "en": "Offense tasks with hydra, nmap, john, sqlmap and tshark; "
                       "defense tasks with ufw and fail2ban."},
                {"tr": "CTF yarışması: öğretmen yarışmayı başlatır, herkes aynı görevleri kendi dosyasıyla "
                       "çözer ve CAROT{...} biçimindeki bayrağı gönderir. Bayrağı doğrulayan ve puanı "
                       "hesaplayan öğretmenin bilgisayarıdır; bayrağın başkasına yaramaz.",
                 "en": "CTF contest: the teacher starts the contest, everyone solves the same challenges with "
                       "their own file and submits the flag in the CAROT{...} format. The teacher's computer "
                       "checks the flag and works out the score; your flag is no use to anyone else."},
                {"tr": "Savunmacı görünümü: saldırının sahte servislerde bıraktığı izleri (olay günlüğü) görürsün; "
                       "uygulama kalıpları bulgu olarak gösterir ve ufw ile fail2ban'ın nasıl koruduğunu anlatır. "
                       "Günlüğe yalnızca meta veri yazılır, parolalar yazılmaz.",
                 "en": "Defender view: you see the traces your attack left on the fake services (the event log); "
                       "the app shows patterns as findings and explains how ufw and fail2ban protect. Only "
                       "metadata is logged, never passwords."},
            ]),
            ("note", {
                "tr": "Poligon sınıf içi kullanım için tasarlandı; güvendiğin bir ağda kullan. "
                      "Sınıf modundaki bağlantı henüz şifreli değil; şifreleme CarotOS 1.5'te gelecek.",
                "en": "Poligon is designed for use inside a classroom; use it on a network you trust. "
                      "The class-mode connection is not encrypted yet; encryption is planned for CarotOS 1.5.",
            }),
        ],
    },
    {
        "id": "carotpot",
        "title": {"tr": "CarotPot", "en": "CarotPot"},
        "subtitle": {
            "tr": "Ağınızı tarayan ya da saldıran cihazları yakalayın",
            "en": "Catch devices that scan or attack your network",
        },
        "image": "carotpot.png",
        "body": [
            ("p", {
                "tr": "CarotPot, yerel ağınızda sahte bir hedef gibi davranan bir "
                      "bal küpü (honeypot) uygulamasıdır. Gerçek sistemlerinize "
                      "dokunmadan, ağınızı tarayan ya da ona saldırmaya çalışan "
                      "cihazları tespit eder.",
                "en": "CarotPot is a honeypot that behaves like a fake target on "
                      "your local network. Without touching your real systems, it "
                      "detects devices that scan or try to attack your network.",
            }),
            ("bullets", [
                {"tr": "Port tarama, kaba kuvvet denemesi gibi şüpheli davranışları "
                       "canlı olarak yakalar.",
                 "en": "Catches suspicious behaviour such as port scans and "
                       "brute-force attempts live."},
                {"tr": "Saldıran cihazın IP adresini, zamanını ve ne yaptığını "
                       "kaydeder.",
                 "en": "Logs the attacking device's IP address, time and what it "
                       "did."},
                {"tr": "Tamamen yereldir; hiçbir veri dışarı gönderilmez.",
                 "en": "Entirely local; no data is sent anywhere."},
            ]),
            ("note", {
                "tr": "CarotPot varsayılan olarak yalnızca yerel ağdan bağlantı kabul eder; güvenlik "
                      "duvarında yalnızca gerçekten açılan tuzak portlarına, yalnızca yerel ağa izin verir "
                      "ve bu izinler tuzak kapanınca kendiliğinden silinir. İstersen Ayarlar'dan "
                      "internetten gelen bağlantıları da açabilirsin; makinen internete açıksa gerçek "
                      "saldırı denemelerini kaydedersin, bu yüzden yalnızca bilerek aç.",
                "en": "By default CarotPot accepts connections from the local network only; in the "
                      "firewall it allows only the trap ports that are really opened, only for the local "
                      "network, and these permissions are removed automatically when the trap closes. If "
                      "you like, you can also allow connections from the internet in Settings; if your "
                      "machine is exposed to the internet you will record real attack attempts, so turn it "
                      "on only on purpose.",
            }),
        ],
    },
    {
        "id": "carotene",
        "title": {"tr": "Carotene", "en": "Carotene"},
        "subtitle": {
            "tr": "ClamAV ile dosyalarınızı bilinen zararlı yazılımlara karşı tarayın",
            "en": "Scan your files for known malware with ClamAV",
        },
        "image": "carotene.png",
        "body": [
            ("p", {
                "tr": "Carotene, ClamAV motorunu kullanan basit bir antivirüs "
                      "uygulamasıdır. Seçtiğiniz dosya ya da klasörleri bilinen "
                      "zararlı yazılım imzalarına karşı tarar.",
                "en": "Carotene is a simple antivirus application built on the "
                      "ClamAV engine. It scans the files or folders you choose "
                      "against known malware signatures.",
            }),
            ("bullets", [
                {"tr": "Tek dosya, bir klasör ya da tüm ev dizininizi "
                       "tarayabilirsiniz.",
                 "en": "Scan a single file, a folder, or your entire home "
                       "directory."},
                {"tr": "Bulunan tehditler karantinaya alınabilir ya da silinebilir.",
                 "en": "Detected threats can be quarantined or deleted."},
                {"tr": "İmza veritabanı tek düğmeyle güncellenir.",
                 "en": "The signature database updates with a single button."},
            ]),
        ],
    },
    {
        "id": "guvenlik_duvari",
        "title": {"tr": "Güvenlik duvarı", "en": "Firewall"},
        "subtitle": {
            "tr": "Ağdan gelen bağlantıları süzen koruma; ne zaman açmalı?",
            "en": "The shield that filters incoming connections; when to turn it on",
        },
        "body": [
            ("p", {
                "tr": "Güvenlik duvarı, bilgisayarına ağdan gelmek isteyen bağlantıları kurallara "
                      "göre kabul eden ya da geri çeviren bir kapıcı gibidir. CarotOS'ta bu iş ufw ile "
                      "yapılır.",
                "en": "A firewall works like a doorkeeper: it accepts or turns away connections that "
                      "try to reach your computer from the network, following rules. In CarotOS this is "
                      "done with ufw.",
            }),
            ("p", {
                "tr": "CarotOS'ta güvenlik duvarı bilerek kapalı gelir; böylece nmap, CarotPot ve "
                      "Poligon gibi ağ araçlarını ilk günden rahatça deneyebilirsin. Evde ve kendi "
                      "ağında bu sakin bir başlangıçtır.",
                "en": "In CarotOS the firewall comes turned off on purpose, so you can try network tools "
                      "such as nmap, CarotPot and Poligon comfortably from day one. At home and on your "
                      "own network this is a calm starting point.",
            }),
            ("ufw_anahtar", {
                "baslik": {"tr": "Güvenlik duvarı (ufw)", "en": "Firewall (ufw)"},
                "alt": {"tr": "Açıkken dışarıdan gelen bağlantılar engellenir. CarotPot başlarken kendi portlarına "
                              "izin verir; Poligon sınıf modu için izin vermen gerekebilir.",
                        "en": "While it is on, incoming connections from outside are blocked. CarotPot allows its "
                              "own ports when it starts; Poligon class mode may need to be allowed."},
                "acik": {"tr": "Açık: dışarıdan gelen bağlantılar engelleniyor.",
                         "en": "On: incoming connections from outside are blocked."},
                "kapali": {"tr": "Kapalı: gelen bağlantılar süzülmüyor.",
                           "en": "Off: incoming connections are not filtered."},
                "bilinmiyor": {"tr": "Durum bilinmiyor (ufw ayarı okunamadı).",
                               "en": "State unknown (the ufw setting could not be read)."},
                "hata": {"tr": "Ayar değiştirilemedi (yetki verilmedi, ufw kurulu değil ya da bir hata oldu).",
                         "en": "The setting could not be changed (permission was not granted, ufw is not "
                               "installed or an error occurred)."},
            }),
            ("bullets", [
                {"tr": "Ne zaman açmalı: kafe, okul, yurt ya da herhangi bir ortak ağdayken; "
                       "tanımadığın kişilerle aynı ağı paylaştığında.",
                 "en": "When to turn it on: in a café, school, dorm or any shared network; whenever you "
                       "share the network with people you do not know."},
                {"tr": "CarotOS Güvenlik Paneli'nde: ufw aracını seç, eylem olarak “Etkinleştir”i seçip "
                       "çalıştır.",
                 "en": "In the CarotOS Security Panel: pick the ufw tool, choose “Enable” as the action "
                       "and run it."},
                {"tr": "Terminalde aşağıdaki komutu kullanabilirsin. Kapatmak için "
                       "sudo ufw disable yazman yeter.",
                 "en": "In the terminal you can use the command below. To turn it off again, "
                       "just type sudo ufw disable."},
            ]),
            ("code", "sudo ufw enable"),
            ("note", {
                "tr": "Durumu istediğin zaman sudo ufw status ile ya da CarotOS Sistem Sağlığı'ndan "
                      "görebilirsin. Güvenlik duvarını açınca, ağdan bağlanmasını beklediğin bir "
                      "hizmet varsa (örneğin Poligon sınıf modu) önce ona izin vermen gerekebilir.",
                "en": "You can check the state any time with sudo ufw status or in CarotOS System Health. "
                      "Once the firewall is on, a service you expect to be reachable from the network "
                      "(for example Poligon class mode) may need to be allowed first.",
            }),
        ],
    },
    {
        "id": "health",
        "title": {"tr": "CarotOS Sistem Sağlığı", "en": "CarotOS System Health"},
        "subtitle": {
            "tr": "Sisteminizin güvenlik ve bakım durumunu tek bakışta görün",
            "en": "See your system's security and maintenance status at a glance",
        },
        "image": "health.png",
        "body": [
            ("p", {
                "tr": "CarotOS Sistem Sağlığı, sisteminizi düzenli olarak "
                      "denetleyerek güvenlik duvarı, güncellemeler, parola "
                      "politikası gibi önemli ayarların durumunu kontrol eder ve "
                      "basit bir dille özetler.",
                "en": "CarotOS System Health audits your system regularly, "
                      "checking important settings such as the firewall, updates "
                      "and password policy, and summarises the results in plain "
                      "language.",
            }),
            ("bullets", [
                {"tr": "Her bulgu, ne anlama geldiği ve nasıl düzeltileceğiyle "
                       "birlikte açıklanır.",
                 "en": "Every finding is explained, along with what it means and "
                       "how to fix it."},
                {"tr": "Denetimler düşük, orta ve yüksek önem derecesine göre "
                       "sıralanır.",
                 "en": "Checks are ranked by low, medium and high severity."},
                {"tr": "Tek düğmeyle yeniden tarama yapılabilir.",
                 "en": "A single button re-runs the scan."},
            ]),
        ],
    },
    {
        "id": "kurtarma",
        "title": {"tr": "CarotOS Kurtarma", "en": "CarotOS Recovery"},
        "subtitle": {
            "tr": "Bir güncelleme ya da yanlış ayar sistemi bozarsa son kararlı duruma dönün",
            "en": "Go back to the last stable state when an update or a wrong setting breaks the system",
        },
        "image": "kurtarma.png",
        "body": [
            ("p", {
                "tr": "CarotOS Kurtarma, sisteminizin belirli anlardaki kopyalarını "
                      "(kurtarma noktalarını) saklar. Bir güncelleme ya da yanlış bir ayar "
                      "sistemi bozduğunda, ilgili noktayı seçip o ana geri dönebilirsiniz. "
                      "Windows'un Sistem Geri Yükleme'siyle aynı fikirdir.",
                "en": "CarotOS Recovery keeps copies of your system at chosen moments "
                      "(recovery points). When an update or a wrong setting breaks the system, "
                      "you can pick a point and go back to that moment. It is the same idea as "
                      "Windows System Restore.",
            }),
            ("bullets", [
                {"tr": "“Şimdi nokta oluştur” ile büyük bir değişiklikten önce elle nokta alabilirsiniz.",
                 "en": "Use “Create a point now” to take a point by hand before a big change."},
                {"tr": "apt ile paket kurup güncellerken, değişiklikten hemen önce kendiliğinden bir "
                       "nokta açılır (ayarlardan kapatılabilir).",
                 "en": "When you install or update packages with apt, a point is opened "
                       "automatically right before the change (you can turn this off in settings)."},
                {"tr": "Her nokta /etc, /root ve kurulu paket listesini içerir. Sabit bağlar "
                       "sayesinde yalnızca değişen dosyalar yer kaplar.",
                 "en": "Each point holds /etc, /root and the installed package list. Thanks to "
                       "hard links, only changed files take up space."},
                {"tr": "Noktaları geri yükleyebilir ya da silebilirsiniz.",
                 "en": "You can restore or delete any point."},
                {"tr": "Ayarlar: otomatik nokta açık/kapalı, kaç nokta saklanacağı (varsayılan 5), "
                       "otomatik noktalar arası en az süre (10 dakika) ve gereken en az boş alan "
                       "(512 MB).",
                 "en": "Settings: automatic point on/off, how many points to keep (default 5), "
                       "the minimum time between automatic points (10 minutes) and the minimum "
                       "free space required (512 MB)."},
            ]),
            ("note", {
                "tr": "Bu bir yedekleme aracı değildir: kişisel dosyalarınıza (Belgeler, "
                      "Masaüstü, fotoğraflar, /home) dokunmaz ve onları korumaz; onlar için ayrıca "
                      "yedek alın. Noktalar aynı diskte durur, disk bozulursa onlar da gider.",
                "en": "This is not a backup tool: it does not touch or protect your personal "
                      "files (Documents, Desktop, photos, /home), so back those up separately. "
                      "Points live on the same disk, so if the disk fails they go with it.",
            }),
        ],
    },
    {
        "id": "filenor",
        "title": {"tr": "Filenor", "en": "Filenor"},
        "subtitle": {
            "tr": "Görsel, ses, video ve belgeleri terminale gerek kalmadan "
                  "dönüştürün",
            "en": "Convert images, audio, video and documents without the "
                  "terminal",
        },
        "image": "filenor.png",
        "body": [
            ("p", {
                "tr": "Filenor, günlük dosya işlerini tek bir pencerede toplayan "
                      "bir dönüştürücüdür. Görsel, ses, video, belge ve yazı tipi "
                      "biçimleri arasında dönüştürme yapar.",
                "en": "Filenor brings everyday file tasks into a single window. "
                      "It converts between image, audio, video, document and "
                      "font formats.",
            }),
            ("bullets", [
                {"tr": "PDF'leri birleştirir, böler ve parola ile kilitler.",
                 "en": "Merges, splits and password-locks PDFs."},
                {"tr": "Taranmış belgelerden OCR ile metin çıkarır.",
                 "en": "Extracts text from scanned documents with OCR."},
                {"tr": "Birden fazla dosyayı aynı anda, toplu olarak dönüştürür.",
                 "en": "Converts many files at once, in batch."},
            ]),
        ],
    },
    {
        "id": "former",
        "title": {"tr": "CarotOS Former", "en": "CarotOS Former"},
        "subtitle": {
            "tr": "Güvenlik araçlarını canlandırmalı, adım adım bir rehberle "
                  "öğrenin",
            "en": "Learn the security tools with an animated, step-by-step "
                  "guide",
        },
        "image": "former.png",
        "body": [
            ("p", {
                "tr": "Former, Güvenlik Paneli'ndeki her aracı, CarotPot'u ve "
                      "Carotene'i canlandırmalı ekranlarla adım adım anlatan bir "
                      "rehberdir. Kendi hızınızda, dokunmadan önce ne olacağını "
                      "görerek ilerlersiniz.",
                "en": "Former is a guide that walks through every Security Panel "
                      "tool, plus CarotPot and Carotene, with animated, "
                      "step-by-step screens. You move at your own pace, seeing "
                      "what happens before you try it yourself.",
            }),
            ("bullets", [
                {"tr": "Her araç için ne işe yaradığı, ne zaman kullanılacağı ve "
                       "örnek bir çalıştırma gösterilir.",
                 "en": "For each tool it shows what it does, when to use it, and "
                       "an example run."},
                {"tr": "Adımlar arasında istediğiniz zaman ileri geri "
                       "gidebilirsiniz.",
                 "en": "You can move back and forth between steps at any time."},
                {"tr": "Yeni başlayanlar için gerçek araçları çalıştırmadan "
                       "önceki en güvenli durak.",
                 "en": "The safest stop for beginners before running the real "
                       "tools."},
            ]),
        ],
    },
    {
        "id": "gsd",
        "title": {"tr": "CarotOS GSD", "en": "CarotOS GSD"},
        "subtitle": {
            "tr": "Linux, ağ, güvenlik ve kriptografi terimleri için aranabilir "
                  "bir sözlük",
            "en": "A searchable dictionary of Linux, networking, security and "
                  "cryptography terms",
        },
        "image": "gsd.png",
        "body": [
            ("p", {
                "tr": "GSD (Genel Sistem Sözlüğü), bu turda ve Güvenlik "
                      "Paneli'nde karşınıza çıkan terimleri açıklayan, iki dilli "
                      "bir başvuru kaynağıdır. 150'den fazla terim; kategoriye "
                      "göre süzebilir ya da arayabilirsiniz.",
                "en": "GSD (General System Dictionary) is a bilingual reference "
                      "that explains the terms you encounter in this tour and in "
                      "the Security Panel. Over 150 terms, filterable by "
                      "category or searchable directly.",
            }),
            ("bullets", [
                {"tr": "Linux, ağ, güvenlik, kriptografi ve algoritma "
                       "kategorilerine ayrılmıştır.",
                 "en": "Organised into Linux, networking, security, "
                       "cryptography and algorithms categories."},
                {"tr": "Her terim kısa bir tanım, ayrıntılı açıklama ve çoğu "
                       "zaman bir örnekle anlatılır.",
                 "en": "Each term comes with a short definition, a detailed "
                       "explanation and often an example."},
                {"tr": "İlgili terimler birbirine bağlıdır; biri okurken "
                       "diğerine tek tıkla geçebilirsiniz.",
                 "en": "Related terms are cross-linked; jump from one to another "
                       "with a single click."},
            ]),
        ],
    },
    {
        "id": "anten",
        "title": {"tr": "Carot Anten", "en": "Carot Antenna"},
        "subtitle": {
            "tr": "Wi-Fi denemeleri için ayrılan kartı parolayla aç, işin bitince kapat",
            "en": "Turn on the card set aside for Wi-Fi testing with a password, turn it off when you are done",
        },
        "image": "anten.png",
        "body": [
            ("p", {
                "tr": "Carot Anten, USB'ye takılı Ralink RT3070 Wi-Fi kartını yönetir. Bu kart internet için "
                      "kullanılmaz; ethernet ve diğer Wi-Fi bağlantıların da bundan etkilenmez.",
                "en": "Carot Antenna controls the Ralink RT3070 Wi-Fi card plugged into USB. This card is not used "
                      "for the internet, and your Ethernet and other Wi-Fi connections are not affected.",
            }),
            ("bullets", [
                {"tr": "Standart Mod: kart kapalı durur. Bilgisayar her açıldığında bu mod gelir.",
                 "en": "Standard Mode: the card stays off. This is always the mode after the computer starts."},
                {"tr": "Saldırı Modu: kart monitör kipine geçer ve paket enjeksiyonu açılır. Yönetici parolası ister.",
                 "en": "Attack Mode: the card enters monitor mode and packet injection is enabled. It needs the "
                       "administrator password."},
                {"tr": "Saldırı Modu'nu yalnızca kendi ağında ya da yazılı izin aldığın ağlarda kullan.",
                 "en": "Use Attack Mode only on your own network or on networks you have written permission for."},
            ]),
        ],
    },
    {
        "id": "terminal",
        "title": {"tr": "Terminale ilk adım", "en": "First steps in the terminal"},
        "subtitle": {
            "tr": "Bilmeniz yeterli olan birkaç komut",
            "en": "A handful of commands is enough to start",
        },
        "body": [
            ("pairs", [
                ("pwd", {"tr": "Hangi klasörde olduğunuzu yazar.",
                         "en": "Prints the folder you are currently in."}),
                ("ls", {"tr": "Bulunduğunuz klasörün içeriğini listeler.",
                        "en": "Lists the contents of the current folder."}),
                ("cd klasor", {"tr": "Başka bir klasöre geçer.",
                               "en": "Moves into another folder."}),
                ("cat dosya", {"tr": "Bir metin dosyasının içeriğini gösterir.",
                               "en": "Shows the contents of a text file."}),
                ("man komut", {"tr": "Bir komutun kılavuz sayfasını açar. Çıkmak için q.",
                               "en": "Opens a command's manual page. Press q to exit."}),
                ("ip a", {"tr": "Ağ arayüzlerinizi ve IP adresinizi gösterir.",
                          "en": "Shows your network interfaces and IP address."}),
            ]),
            ("note", {
                "tr": "Tab tuşu dosya ve komut adlarını tamamlar. Yazım hatalarını "
                      "önlemenin en kolay yolu budur. Terminali görev çubuğundaki "
                      "Terminal düğmesiyle ya da Super+T ile açabilirsiniz.",
                "en": "The Tab key completes file and command names. It is the "
                      "easiest way to avoid typing mistakes. Open the terminal "
                      "with the Terminal button on the taskbar or with Super+T.",
            }),
        ],
    },
    {
        "id": "acikla",
        "title": {"tr": "Komut Açıklayıcı", "en": "Command Explainer"},
        "subtitle": {
            "tr": "Bir komutu çalıştırmadan önce ne yapacağını öğren",
            "en": "Find out what a command does before you run it",
        },
        "body": [
            ("p", {
                "tr": "Terminalde bir komut yazarken ne yapacağından emin değil misin? Satırı yazıp "
                      "Alt+E tuşlarına bas: CarotOS komutu ÇALIŞTIRMADAN açıklar. Hiçbir şey çalışmaz, "
                      "hiçbir şey ağa gönderilmez; her şey bilgisayarında kalır.",
                "en": "Not sure what a command will do while you type it in the terminal? Write the line "
                      "and press Alt+E: CarotOS explains it WITHOUT running it. Nothing is executed and "
                      "nothing is sent over the network; it all stays on your computer.",
            }),
            ("bullets", [
                {"tr": "Komutun her parçasının (boru, &&, ;) kısa bir özetini verir.",
                 "en": "It gives a short summary of every part of the command (pipe, &&, ;)."},
                {"tr": "Bayrakların ne işe yaradığını tek tek anlatır (ör. -l, -r, --no-install-recommends).",
                 "en": "It explains what each flag does (e.g. -l, -r, --no-install-recommends)."},
                {"tr": "Ağda ne kadar dikkat çekeceğini (gürültü) ve root yetkisi gerekip gerekmediğini söyler.",
                 "en": "It tells you how much attention it draws on a network (noise) and whether root privileges are needed."},
                {"tr": "Tehlikeli kalıpları uyarır: bir klasörü topluca silmek, internetten indirip doğrudan "
                       "çalıştırmak (curl … | sh), bir disk aygıtına yazmak gibi.",
                 "en": "It warns about dangerous patterns: deleting a whole folder, running something downloaded "
                       "from the internet directly (curl … | sh), writing to a disk device, and so on."},
                {"tr": "Veri tabanında olmayan bir komutu ya da bayrağı bilmiyormuş gibi yapmaz: açıkça \"tanımıyorum\" der.",
                 "en": "It doesn't pretend to know a command or flag it doesn't have: it plainly says \"I don't know this\"."},
            ]),
            ("code", "sudo ufw status verbose"),
            ("p", {
                "tr": "Yukarıdaki satırı terminale yaz ama Enter'a basma; onun yerine Alt+E'ye bas. "
                      "Komut satırından da kullanabilirsin:",
                "en": "Type the line above in the terminal but don't press Enter; press Alt+E instead. "
                      "You can also use it from the command line:",
            }),
            ("code", "carotos-acikla tar xzf arsiv.tar.gz"),
            ("note", {
                "tr": "Yapay zekâ değildir: hazır bir veri tabanıyla çalışır; temel Linux komutlarını, savunma "
                      "araçlarını ve Güvenlik Paneli'ndeki test araçlarını (nmap, hydra, sqlmap…) tanır. Panel'deki "
                      "\"Açıkla\" düğmesi de aynı açıklamayı gösterir. Değişkenleri ($ADI) ve takma adları çözmez, "
                      "yalnızca bash'te çalışır. $(...), ters tırnak, sudo, sh -c gibi sarmalayıcıların "
                      "içindeki komut ayrı parça olarak açıklanır; ama komutun çıktısı çözülmez (hiçbir şey "
                      "çalıştırılmadığı için). Bir komutu anlamadan çalıştırma.",
                "en": "It is not an AI: it works from a ready-made database and knows the basic Linux commands, "
                      "defensive tools and the testing tools in the Security Panel (nmap, hydra, sqlmap…). The "
                      "Panel's \"Explain\" button shows the same explanation. It doesn't resolve variables ($NAME) or "
                      "aliases and works only in bash. A command inside $(...), backticks, "
                      "sudo or sh -c is explained as a separate part; its output is not resolved (nothing "
                      "is run, so there is no output). Never run a command you don't understand.",
            }),
        ],
    },
    {
        "id": "etik",
        "title": {"tr": "Etik ve sorumluluk", "en": "Ethics and responsibility"},
        "subtitle": {
            "tr": "Güvenlik araçlarını yalnızca izinli yerlerde kullan",
            "en": "Use security tools only where you have permission",
        },
        "body": [
            ("p", {
                "tr": "Bu araçlar öğrenmek ve kendi sistemini savunmak içindir. Başkasının ağında ya da "
                      "sisteminde izinsiz tarama veya deneme yapmak birçok ülkede suçtur; geçerli kuralları kendin "
                      "kontrol et. Bu metin hukuki tavsiye değildir.",
                "en": "These tools are for learning and for defending your own systems. Scanning or trying things "
                      "on someone else's network or system without permission is a criminal offence in many "
                      "countries; check the rules that apply to you. This text is not legal advice.",
            }),
            ("p", {
                "tr": "Bu yüzden Güvenlik Paneli, nmap, nikto, sqlmap ve hydra gibi araçlarda hedef olarak bir adres "
                      "yazdığında önce hedefin kime ait olabileceğine bakar (adres sorgulaması yapmadan, yalnızca "
                      "adrese bakarak):",
                "en": "That is why, when you type a target address into tools like nmap, nikto, sqlmap and hydra, "
                      "the Security Panel first checks who the target could belong to (just by looking at the "
                      "address, without any lookup):",
            }),
            ("bullets", [
                {"tr": "Kendi bilgisayarın (127.0.0.1, localhost): hiçbir şey sorulmaz.",
                 "en": "Your own computer (127.0.0.1, localhost): nothing is asked."},
                {"tr": "Özel ağ (ev, okul, kafe gibi): \"Bu ağ sana mı ait?\" bir kez sorulur; evet dersen o ağ hatırlanır.",
                 "en": "A private network (home, school, café…): you are asked \"Is this your network?\" once; if you say yes, "
                       "that network is remembered."},
                {"tr": "Başka bir yer (açık internet adresi ya da geniş adres bloğu): hedefi aynen elle yazman "
                       "istenir; yazmazsan araç çalışmaz.",
                 "en": "Anywhere else (a public internet address or a wide address block): you must type the target "
                       "exactly; if you don't, the tool does not run."},
                {"tr": "Verdiğin her onay bilgisayarında bir günlüğe yazılır (~/.config/carotos-panel/etik-gunlugu.log); "
                       "hiçbir yere gönderilmez.",
                 "en": "Every confirmation you give is written to a log on your computer "
                       "(~/.config/carotos-panel/etik-gunlugu.log); nothing is sent anywhere."},
            ]),
            ("note", {
                "tr": "Güvenle alıştırma yapabileceğin yerler: kendi bilgisayarın (127.0.0.1) ve CarotOS Poligon.",
                "en": "Safe places to practise: your own computer (127.0.0.1) and CarotOS Poligon.",
            }),
        ],
    },
    {
        "id": "resources",
        "title": {"tr": "Daha fazlası", "en": "Going further"},
        "subtitle": {
            "tr": "Öğrenmeye devam etmek için kaynaklar",
            "en": "Where to keep learning",
        },
        "body": [
            ("links", [
                ("carotos.org", "https://www.carotos.org/",
                 {"tr": "Belgeler, indirmeler ve sürüm notları.",
                  "en": "Documentation, downloads and release notes."}),
                ("debian.org/doc", "https://www.debian.org/doc/",
                 {"tr": "Debian kullanıcı el kitabı.",
                  "en": "The Debian user handbook."}),
                ("nmap.org/book", "https://nmap.org/book/",
                 {"tr": "Ağ taramanın kaynak kitabı, ücretsiz okunabilir.",
                  "en": "The reference book on network scanning, free to read."}),
            ]),
            ("action", (
                {"tr": "CarotOS Former'ı aç", "en": "Open CarotOS Former"},
                {"tr": "Güvenlik Paneli'ndeki her araç, CarotPot ve Carotene için "
                       "canlandırmalı, adım adım bir rehber. Burada gördüklerinizi "
                       "biraz daha ayrıntılı, kendi hızınızda öğrenmek isterseniz "
                       "başlamak için en iyi yer.",
                 "en": "A live, step-by-step walkthrough for every Security Panel "
                       "tool, CarotPot and Carotene. The best place to start if you "
                       "want to go a little deeper, at your own pace."},
                ["python3", "/opt/carotos/former/carotos-former.py"],
            )),
            ("action", (
                {"tr": "Sözlüğü (GSD) aç", "en": "Open the Glossary (GSD)"},
                {"tr": "Linux, ağ, siber güvenlik ve kriptografi terimlerinin kısa "
                       "açıklamaları. Duyduğunuz bir kelimeyi hızlıca aramak için.",
                 "en": "Short explanations of Linux, networking, cybersecurity and "
                       "cryptography terms. For looking up a word you just heard."},
                ["python3", "/opt/carotos/gsd/carotos-gsd.py"],
            )),
            ("p", {
                "tr": "CarotOS açık kaynaklıdır. Hata bildirebilir, öneride "
                      "bulunabilir veya katkı verebilirsiniz.",
                "en": "CarotOS is open source. You are welcome to report bugs, "
                      "suggest improvements or contribute.",
            }),
            ("note", {
                "tr": "Bu tanıtımı istediğiniz zaman Başlat menüsünde CarotOS "
                      "Uygulamaları > Karşılama Sihirbazı yolundan yeniden "
                      "açabilirsiniz.",
                "en": "You can reopen this tour at any time from Start menu > CarotOS "
                      "Applications > Welcome Wizard.",
            }),
        ],
    },
]



# ---------------------------------------------------------------------------
# Ayarlar
# ---------------------------------------------------------------------------

def _varsayilan_dil():
    """Ilk acilis dili: sistem dili etkin (cevirisi hazir) bir dilse o, degilse
    'en'. Kayitli bir ayar varsa o yine onceliklidir (bkz. ortak/dil.py)."""
    return dil.varsayilan_dil()


DEFAULTS = {"lang": _varsayilan_dil(), "theme": "dark", "show_on_startup": True,
            "wallpaper": "", "wm_theme": "", "biten_konular": []}

# Sihirbaz ust bandindaki secicilerin yaninda gosterilen aciklama
PICK_TEXTS = {
    "lang_heading": {"tr": "Sistem dili", "en": "System language"},
    "theme_light": {"tr": "Açık Tema", "en": "Light Theme"},
    "theme_dark": {"tr": "Koyu Tema", "en": "Dark Theme"},
    "apply_note": {
        "tr": "Tema hemen değişir. Dil, bu pencere kapanırken kaydedilir ve "
              "oturumu kapatıp yeniden açtığınızda geçerli olur.",
        "en": "The theme changes right away. The language is saved when this window "
              "closes and takes effect after you log out and back in.",
    },
}

# IceWM (AUL) sayfalari ve baglanti metinleri
AUL_TEXTS = {
    "wm_none": {
        "tr": "Kurulu pencere teması bulunamadı.",
        "en": "No window themes are installed.",
    },
    "wm_note": {
        "tr": "Seçtiğiniz tema, “Bitir” düğmesine bastığınızda uygulanır; "
              "görev çubuğu ve pencere çerçeveleri bir an için yenilenir.",
        "en": "The theme you pick is applied when you press “Finish”; the "
              "taskbar and window frames refresh for a moment.",
    },
    "wp_colors_heading": {"tr": "Düz renkler", "en": "Solid colours"},
    "wp_note": {
        "tr": "Seçtiğiniz arka plan, “Bitir” düğmesine bastığınızda masaüstüne "
              "uygulanır. Düz renkler, resimlere göre daha az bellek kullanır.",
        "en": "The wallpaper you pick is applied to the desktop when you press "
              "“Finish”. Solid colours use less memory than pictures.",
    },
    "link_nobrowser": {
        "tr": "Bu sistemde web tarayıcısı kurulu değil. Adres panoya kopyalandı:",
        "en": "No web browser is installed. The address was copied to the clipboard:",
    },
    "link_nobrowser2": {
        "tr": "Mağaza'nın İnternet kategorisinden bir tarayıcı kurabilirsiniz.",
        "en": "You can install a browser from the Store's Internet category.",
    },
}


# Kisisellestirme sayfasi metinleri
# Hafif Mod / Konfor Modu (tanimlar ve islemler: ortak/carotos_servisler.py; Magaza > Servisler ayni modulu kullanir)
MOD_TEXTS = {
    "mod_baslik": {"tr": "Konfor Modu", "en": "Comfort Mode"},
    "mod_gerekce": {"tr": "CarotOS AUL, düşük bellekli kartlarda da çalışsın diye Hafif Mod'da gelir. Kartınızda "
                          "4 GB ya da daha fazla RAM varsa Konfor Modu'nu öneririz.",
                    "en": "CarotOS AUL ships in Light Mode so it also runs on boards with little memory. If your "
                          "board has 4 GB of RAM or more, we recommend Comfort Mode."},
    "mod_icerik": {"tr": "Masaüstü simgeleri, duvar kâğıdı ve widget'lar açılır: yaklaşık +{n} MB bellek. "
                         "Bu kartta {ram} RAM var.",
                   "en": "Turns on desktop icons, the wallpaper and widgets: about +{n} MB of memory. "
                         "This board has {ram} of RAM."},
    "mod_ac": {"tr": "Konfor Modu'nu aç (önerilen)", "en": "Turn on Comfort Mode (recommended)"},
    "mod_ac_kisa": {"tr": "Konfor Modu'nu aç", "en": "Turn on Comfort Mode"},
    "mod_hafif_don": {"tr": "Hafif Mod'a dön", "en": "Back to Light Mode"},
    "mod_su_an_hafif": {"tr": "Şu an: Hafif Mod (en az bellek)", "en": "Now: Light Mode (least memory)"},
    "mod_su_an_konfor": {"tr": "Şu an: Konfor Modu ✓", "en": "Now: Comfort Mode ✓"},
    "mod_servisler": {"tr": "Tek tek yönet (Mağaza › Servisler)", "en": "Manage one by one (Store › Services)"},
    "mod_not": {"tr": "Kompozitör (akıcı pencere hareketi) ve tepsi simgeleri iki modda da açıktır.",
                "en": "The compositor (smooth window movement) and tray icons are on in both modes."},
    "ks_grup_mod": {"tr": "Çalışma modu", "en": "Working mode"},
    "ks_mod": {"tr": "Hafif Mod / Konfor Modu", "en": "Light Mode / Comfort Mode"},
}

KISISEL_TEXTS = {
    "window_title_ayarlar": {"tr": "Görünüm ve Kişiselleştirme", "en": "Appearance and Personalisation"},
    "ks_grup_panel": {"tr": "Görev çubuğu", "en": "Taskbar"},
    "ks_panel_konum": {"tr": "Panel konumu", "en": "Panel position"},
    "ks_panel_konum_alt": {"tr": "Görev çubuğu ekranın altında ya da üstünde durur.",
                           "en": "The taskbar sits at the bottom or at the top of the screen."},
    "ks_alt": {"tr": "Alt", "en": "Bottom"},
    "ks_ust": {"tr": "Üst", "en": "Top"},
    "ks_saat": {"tr": "Saat biçimi", "en": "Clock format"},
    "ks_saat_alt": {"tr": "Görev çubuğunun sağındaki saat.", "en": "The clock at the right of the taskbar."},
    "ks_saat_gun": {"tr": "Gün ve saat", "en": "Day and time"},
    "ks_saat_24": {"tr": "Yalnız saat", "en": "Time only"},
    "ks_saat_sn": {"tr": "Saniyeli", "en": "With seconds"},
    "ks_saat_tarih": {"tr": "Tarihli", "en": "With date"},
    "window_title_panel": {"tr": "Panel Ayarları", "en": "Panel Settings"},
    "ks_gizle": {"tr": "Otomatik gizle", "en": "Auto-hide"},
    "ks_gizle_alt": {"tr": "Görev çubuğu fare ekranın kenarına gelince görünür.",
                     "en": "The taskbar appears when the pointer reaches the screen edge."},
    "ks_panel_yazi": {"tr": "Panel yazı tipi", "en": "Panel font"},
    "ks_panel_yazi_alt": {"tr": "Görev düğmeleri, saat ve göstergelerin yazısı.",
                          "en": "Text of task buttons, clock and monitors."},
    "ks_panel_boyut": {"tr": "Panel yazı boyutu", "en": "Panel text size"},
    "ks_masaustu_dugme": {"tr": "Masaüstünü göster düğmesi", "en": "Show desktop button"},
    "ks_masaustu_dugme_alt": {"tr": "Tüm pencereleri simge durumuna küçültür (Super+D ile aynı).",
                              "en": "Minimises all windows (same as Super+D)."},
    "ks_pencere_listesi": {"tr": "Pencere listesi düğmesi", "en": "Window list button"},
    "ks_pencere_listesi_alt": {"tr": "Açık pencereleri çalışma alanlarına göre listeler.",
                               "en": "Lists open windows by workspace."},
    "ks_grup_gosterge": {"tr": "Panel göstergeleri", "en": "Panel monitors"},
    "ks_cpu": {"tr": "İşlemci grafiği", "en": "CPU graph"},
    "ks_cpu_alt": {"tr": "Mavi: uygulamalar, turuncu: çekirdek. Üzerine gelince yüzde ve sıcaklık.",
                   "en": "Blue: applications, orange: kernel. Hover for percentage and temperature."},
    "ks_bellek": {"tr": "Bellek grafiği", "en": "Memory graph"},
    "ks_ag_grafik": {"tr": "Ağ trafiği grafiği", "en": "Network traffic graph"},
    "ks_ag_grafik_alt": {"tr": "Mavi: gelen, turuncu: giden (kablolu ve Wi‑Fi).",
                         "en": "Blue: received, orange: sent (wired and Wi‑Fi)."},
    "ks_pil": {"tr": "Pil göstergesi", "en": "Battery indicator"},
    "ks_pil_alt": {"tr": "Yalnızca pil (ör. UPS/pil kartı) algılanırsa görünür.",
                   "en": "Shown only when a battery (e.g. a UPS/battery board) is detected."},
    "ks_gosterge_not": {"tr": "Göstergeler pencere yöneticisinin içinde çalışır; ayrı program başlatmaz.",
                        "en": "Monitors run inside the window manager; no separate program is started."},
    "ks_grup_tepsi": {"tr": "Tepsi simgeleri", "en": "Tray icons"},
    "ks_ses": {"tr": "Ses düzeyi", "en": "Volume"},
    "ks_ses_alt": {"tr": "Tık: ses düzeyi ve çıkış aygıtı, tekerlek: ses düzeyi, orta tık: sessiz.",
                   "en": "Click: volume and output device, scroll: volume, middle-click: mute."},
    "ks_bt": {"tr": "Bluetooth", "en": "Bluetooth"},
    "ks_bt_alt": {"tr": "Aç/kapat, eşleştirme ve bağlanma. USB Bluetooth bağdaştırıcısı takılı değilken simge görünmez.",
                  "en": "On/off, pairing and connecting. The icon is hidden while no USB Bluetooth adapter is plugged in."},
    "ks_bt_yok": {"tr": "Bağdaştırıcı yokken de göster", "en": "Show even without an adapter"},
    "ks_bt_yok_alt": {"tr": "Bluetooth simgesi, bağdaştırıcı takılı değilken de panelde durur.",
                      "en": "Keeps the Bluetooth icon on the panel even when no adapter is plugged in."},
    "ks_tepsi_not": {"tr": "Ağ, ses ve Bluetooth simgeleri tek bir küçük programdır (yaklaşık 20 MB bellek); üçü de kapalıysa hiç çalışmaz.",
                     "en": "The volume and Bluetooth icons are one small program (about 25 MB of memory); it does not run when both are off."},
    "ks_ag": {"tr": "Ağ ve Wi‑Fi", "en": "Network and Wi‑Fi"},
    "ks_ag_alt": {"tr": "Wi‑Fi seçimi ve bağlantı durumu.", "en": "Wi‑Fi selection and connection status."},
    "ks_kurulu_degil": {"tr": "(kurulu değil)", "en": "(not installed)"},
    "ks_grup_performans": {"tr": "Performans", "en": "Performance"},
    "ks_kompozitor": {"tr": "Akıcı pencere hareketi", "en": "Smooth window movement"},
    "ks_kompozitor_alt": {"tr": "Kompozitör (picom): pencere sürüklerken takılmayı ve iz kalmasını önler. "
                                "Yaklaşık 30 MB bellek. Hemen uygulanır.",
                          "en": "Compositor (picom): prevents stutter and trails while dragging windows. "
                                "About 30 MB of memory. Applied immediately."},
    "ks_grafik": {"tr": "Ekran çizimi", "en": "Screen rendering"},
    "ks_grafik_alt": {"tr": "Otomatik: GPU (Mali-G610) hazırsa GPU, değilse işlemci. GPU oturumu açılamazsa "
                            "sistem kendiliğinden işlemciye döner. Yönetici parolası ister; sonraki girişte geçerli olur.",
                      "en": "Automatic: GPU (Mali-G610) when ready, otherwise CPU. If a GPU session fails, the "
                            "system falls back to CPU by itself. Asks for the admin password; applies at next login."},
    "ks_grafik_oto": {"tr": "Otomatik", "en": "Automatic"},
    "ks_grafik_gpu": {"tr": "GPU", "en": "GPU"},
    "ks_grafik_cpu": {"tr": "İşlemci", "en": "CPU"},
    "ks_calisma": {"tr": "Çalışma alanı düğmeleri", "en": "Workspace buttons"},
    "ks_calisma_alt": {"tr": "Görev çubuğunda 1-4 numaralı düğmeler. Super+1…4 her zaman çalışır.",
                       "en": "Numbered 1-4 buttons on the taskbar. Super+1…4 always works."},
    "ks_grup_masaustu": {"tr": "Masaüstü", "en": "Desktop"},
    "ks_masaustu": {"tr": "Masaüstü simgeleri (PCManFM)", "en": "Desktop icons (PCManFM)"},
    "ks_masaustu_alt": {"tr": "Kapalıyken masaüstünü çizen PCManFM hiç başlamaz; yaklaşık 25 MB bellek "
                              "kazanılır. Duvar kâğıdı yine görünür.",
                        "en": "When off, the PCManFM desktop process never starts, saving about 25 MB of "
                              "memory. The wallpaper still shows."},
    "ks_dosyalar": {"tr": "Masaüstündeki dosyaları göster", "en": "Show files on the desktop"},
    "ks_dosyalar_alt": {"tr": "Kapatınca Masaüstü klasörünüzdeki dosyalar görünmez (silinmez).",
                        "en": "When off, files in your Desktop folder are hidden (not deleted)."},
    "ks_cop": {"tr": "Çöp kutusu simgesi", "en": "Trash icon"},
    "ks_surucu": {"tr": "Takılı sürücüler", "en": "Mounted drives"},
    "ks_surucu_alt": {"tr": "USB bellekler masaüstünde simge olarak görünür.",
                      "en": "USB drives appear as icons on the desktop."},
    "ks_grup_widget": {"tr": "Widget'lar", "en": "Widgets"},
    "ks_widget": {"tr": "Masaüstü widget'ları", "en": "Desktop widgets"},
    "ks_widget_alt": {"tr": "Sistem, bellek, sıcaklık, ağ trafiği, ağdaki cihazlar, disk, açık portlar ve saat kartları. "
                            "Mağaza › Widget'lar'dan ekle; ⋯ menüsünden taşı, boyutlandır, sabitle ya da kaldır.",
                      "en": "System, memory, temperature, network traffic, network devices, disk, open ports and clock "
                            "cards. Add them from Store › Widgets; move, resize, lock or remove from the ⋯ menu."},
    "ks_widget_ac": {"tr": "Widget'ları aç", "en": "Open widgets"},
    "ks_grup_yazi": {"tr": "Yazı", "en": "Text"},
    "ks_yazi": {"tr": "Yazı boyutu", "en": "Text size"},
    "ks_yazi_alt": {"tr": "Uygulamaların ve masaüstü simgelerinin yazısı. Açık uygulamalar yeniden "
                          "başlatılınca değişir.",
                    "en": "Text in applications and desktop icons. Open applications change after they "
                          "are restarted."},
    "ks_yazi_normal": {"tr": "Normal", "en": "Normal"},
    "ks_yazi_buyuk": {"tr": "Büyük", "en": "Large"},
    "ks_simdi_uygula": {"tr": "Şimdi uygula", "en": "Apply now"},
    "ks_bekliyor": {"tr": "Uygulanmamış değişiklik var", "en": "There are changes not applied yet"},
    "ks_uygulandi": {"tr": "Tüm değişiklikler uygulandı", "en": "All changes are applied"},
    "ks_not": {"tr": "Seçimleriniz “Şimdi uygula” ile, “Bitir” düğmesiyle ya da pencere kapanırken "
                     "yalnızca kendi kullanıcı ayarlarınıza yazılır. Görev çubuğu değişince bir an yenilenir.",
               "en": "Your choices are written to your own user settings only, when you press “Apply now”, "
                     "“Finish”, or close the window. The taskbar refreshes for a moment when it changes."},
}

OTURUM_TEXTS = {
    "oturum_baslik": {"tr": "Dil kaydedildi", "en": "Language saved"},
    "oturum_soru": {
        "tr": "Masaüstünün yeni dilde açılması için oturumun kapatılıp açılması gerekir. Önce açık "
              "çalışmalarınızı kaydedin. Yeniden başlatmanız gerekmez.",
        "en": "The desktop switches to the new language after you log out and back in. Save your open work "
              "first. You do not need to restart the computer."},
    "oturum_kapat": {"tr": "Oturumu kapat", "en": "Log out"},
    "oturum_sonra": {"tr": "Daha sonra", "en": "Later"},
}
HUB_TEXTS = {
    "finish_topic": {"tr": "Konuyu bitir", "en": "Finish topic"},
    "skip_topics": {"tr": "Konuları atla", "en": "Skip topics"},
    "to_end": {"tr": "Sona geç", "en": "Go to the end"},
    "topic_pages": {"tr": "{n} sayfa", "en": "{n} pages"},
}
UI.update(HUB_TEXTS)
UI.update(OTURUM_TEXTS)
UI.update(PICK_TEXTS)
UI.update(AUL_TEXTS)
UI.update(KISISEL_TEXTS)
UI.update(MOD_TEXTS)

# tr/en sozlukleri her dil icin yedekli olur (eksik ceviri Ingilizceye duser)
UI = dil.zenginlestir(UI)
KONULAR = dil.zenginlestir(gezinme.KONULAR)
PAGES = dil.zenginlestir(PAGES)

# Dil kartlarinin alt yazisi (kartin dilinin Ingilizce adi; tr/en eskisi gibi)
DIL_ALT_ADI = {"tr": "Turkish", "en": "İngilizce", "de": "German", "ru": "Russian",
               "es": "Spanish", "pt": "Portuguese", "ja": "Japanese", "zh": "Chinese",
               "fr": "French", "ar": "Arabic", "hi": "Hindi"}


def kullanilabilir_diller():
    """Dil seciciye girecek diller: [(kod, ad, taslak_mi)]. Yazisini cizen yazi tipi olmayan diller
    (AUL'da yalniz DejaVu var: ja/zh/hi gibi) cikarilir, yoksa arayuz kutucuk (tofu) dolu cikar.
    fc-list yalnizca gerektiginde ve TEK kez calisir."""
    diller = dil.etkin_diller()
    gerekli = [k for k, _, _ in diller if k in dil.LATIN_ADLAR]
    if not gerekli:
        return diller
    etiketler = None
    try:
        import subprocess
        r = subprocess.run(["fc-list", "--format", "%{lang}\\n"], capture_output=True, text=True,
                           timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            etiketler = set()
            for satir in r.stdout.splitlines():
                etiketler.update(t.strip().lower() for t in satir.split("|") if t.strip())
    except Exception:                       # fc-list yok/bozuk: belirlenemedi, dilleri olduğu gibi birak
        etiketler = None
    if etiketler is None:
        return diller
    return [(k, ad, taslak) for k, ad, taslak in diller
            if k not in gerekli or any(t == k or t.startswith(k + "-") for t in etiketler)]


def atomik_yaz(path, metin, izin=0o600):
    """Dosyayi gecici dosya + os.replace ile yazar (yarida kesilirse eski dosya bozulmaz).

    Basarisizsa OSError firlatir; cagiran karar verir."""
    klasor = os.path.dirname(path) or "."
    gecici = os.path.join(klasor, ".carotos-tmp-%d" % os.getpid())
    try:
        os.unlink(gecici)                # onceki cokusten artik kalmis olabilir
    except OSError:
        pass
    fd = os.open(gecici, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), izin)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as fh:
            fh.write(metin)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(gecici, izin)
        os.replace(gecici, path)
    except BaseException:
        try:
            os.unlink(gecici)
        except OSError:
            pass
        raise


def _bozugu_kenara_al(path):
    """Bozuk/beklenmedik biciminde bir dosyayi silmeden '.bozuk' adiyla kenara alir (K-05)."""
    try:
        os.replace(path, path + ".bozuk")
    except OSError:
        pass


def ayarlari_dogrula(stored):
    """Ayar dosyasindan okunan degerleri tur ve deger kumesiyle dogrular (K-05).
    Sorunlu anahtar varsayilana doner; uygulama acilista cokmez."""
    data = dict(DEFAULTS)
    data["biten_konular"] = []
    if not isinstance(stored, dict):
        return data
    if stored.get("theme") in ("dark", "light"):
        data["theme"] = stored["theme"]
    if isinstance(stored.get("lang"), str):
        data["lang"] = stored["lang"]
    if isinstance(stored.get("show_on_startup"), bool):
        data["show_on_startup"] = stored["show_on_startup"]
    for anahtar in ("wallpaper", "wm_theme"):
        deger = stored.get(anahtar)
        if isinstance(deger, str) and "\x00" not in deger:
            data[anahtar] = deger
    bk = stored.get("biten_konular")
    if isinstance(bk, list):
        data["biten_konular"] = [b for b in bk if isinstance(b, str)]
    return data


def load_settings():
    stored = None
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as fh:
            stored = json.load(fh)
        if not isinstance(stored, dict):
            _bozugu_kenara_al(CONFIG_FILE)      # liste vb. kokluyse silmeden kenara al
            stored = None
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        _bozugu_kenara_al(CONFIG_FILE)          # bozuk JSON/UTF-8: sessizce ezme, .bozuk olarak sakla
    data = ayarlari_dogrula(stored)
    data["lang"] = dil.gecerli(data.get("lang"))     # bozuk/bilinmeyen kayitli dil -> en
    return data


def save_settings(data):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        atomik_yaz(CONFIG_FILE, json.dumps(data, indent=2))
    except (OSError, ValueError, TypeError):
        pass


# ---------------------------------------------------------------------------
# Sistem geneli tercih uygulama
#
# Sihirbazdaki dil ve tema secimi yalnizca bu uygulamayi degil, masaustunu
# ve diger CarotOS uygulamalarini da etkiler.
# ---------------------------------------------------------------------------

# Diger CarotOS uygulamalarinin ayar dosyalari. Sihirbazda yapilan secim
# bunlara da yazilir; boylece dort uygulama ayni gorunumu paylasir ve
# uygulamalarin kodunda degisiklik gerekmez.
SIBLING_CONFIGS = [
    ("carotos-panel", "settings.json"),
    ("carotos-health", "settings.json"),
    ("carotos-usb", "settings.json"),
    ("carotos-former", "settings.json"),
    ("carotos-gsd", "settings.json"),
    ("carotene", "settings.json"),
    ("carotos-kurtarma", "arayuz.json"),  # Kurtarma: anahtarlar "lang" ve "theme"
    ("carotos-magaza", "ayarlar.json"),
    ("carotpot", "settings.json"),
    ("carotos-poligon", "ayar.json"),     # Poligon: anahtarlar "dil" ve "gorunum"
    ("filenor", "filenor.json"),          # Filenor: anahtarlar "dil" ve "tema"
]


# --- IceWM (CarotOS AUL) ---------------------------------------------------
# IceWM yapilandirma dizini: oturum ICEWM_PRIVCFG ile baslatildiysa o, degilse
# ~/.config/icewm. IceWM ayni adli dosyalari BIRLESTIRMEZ; ilk bulunani okur
# (ozel dizin -> /etc/X11/icewm -> /usr/share/icewm). Bu yuzden kullanici
# dosyasi yazilirken sistem dosyasinin icerigi temel alinir.
ICEWM_SYS_DIR = "/etc/X11/icewm"
ICEWM_THEME_ROOT = "/usr/share/icewm/themes"
ICEWM_DEFAULT_THEME = "CarotOS/default.theme"

# (tema dosyasi, gorunen ad, aciklama). Yalnizca diskte GERCEKTEN bulunanlar
# sihirbazda kart olarak gosterilir; boylece islevsiz secenek cikmaz.
_IW_TEMA = {"tr": "IceWM teması", "en": "IceWM theme"}
WM_THEMES = [
    ("CarotOS/default.theme", "CarotOS",
     {"tr": "CarotOS varsayılanı", "en": "CarotOS default"}),
    ("CrystalBlue/default.theme", "CrystalBlue", _IW_TEMA),
    ("default/default.theme", "IceWM",
     {"tr": "IceWM'in kendi varsayılan teması", "en": "IceWM's own default theme"}),
    ("NanoBlue/default.theme", "NanoBlue", _IW_TEMA),
    ("Helix/default.theme", "Helix", _IW_TEMA),
    ("icedesert/default.theme", "icedesert", _IW_TEMA),
    ("metal2/default.theme", "metal2", _IW_TEMA),
    ("Infadel2/default.theme", "Infadel2", _IW_TEMA),
    ("motif/default.theme", "Motif",
     {"tr": "Klasik Motif görünümü", "en": "Classic Motif look"}),
    ("win95/default.theme", "Win95",
     {"tr": "Windows 95 görünümü", "en": "Windows 95 look"}),
]

# Duvar kagitlari: CAROTOS_WP_DIR ile test/ozel dizin one alinabilir.
WALLPAPER_DIRS = [
    os.environ.get("CAROTOS_WP_DIR", ""),
    "/usr/share/carotos-aul/wallpaper",
]
WALLPAPER_EXTS = (".jpg", ".jpeg", ".png", ".webp")
# Varsayilan secili gelecek dosya (ad on eki).
DEFAULT_WALLPAPER = "carotos-aul"
# Duz renk secenekleri (resimsiz arka plan; X sunucusunda resim belegi tutmaz).
# Secim degeri "renk:RRGGBB" bicimindedir.
WP_COLOR_PREFIX = "renk:"
WP_COLORS = [
    ("1E3A5F", {"tr": "CarotOS mavisi", "en": "CarotOS blue"}),
    ("11161C", {"tr": "Gece", "en": "Night"}),
    ("2B2F31", {"tr": "Grafit", "en": "Graphite"}),
    ("0F4C5C", {"tr": "Petrol", "en": "Petrol"}),
    ("1F4D3A", {"tr": "Orman", "en": "Forest"}),
    ("4A2545", {"tr": "Erik", "en": "Plum"}),
    ("6B1F2A", {"tr": "Bordo", "en": "Burgundy"}),
    ("D5DADE", {"tr": "Açık gri", "en": "Light grey"}),
    ("B9D8F0", {"tr": "Gökyüzü", "en": "Sky"}),
]


def wp_is_color(choice):
    return isinstance(choice, str) and choice.startswith(WP_COLOR_PREFIX)


def _rgb_pref(hexv):
    return f"rgb:{hexv[0:2]}/{hexv[2:4]}/{hexv[4:6]}"


def list_wallpapers():
    """(ad, tam_yol) listesi dondurur; varsayilan olan basa alinir."""
    bulunan = {}
    for d in WALLPAPER_DIRS:
        if d and os.path.isdir(d):
            for ad in os.listdir(d):
                if ad.lower().endswith(WALLPAPER_EXTS):
                    bulunan.setdefault(ad, os.path.join(d, ad))
            if bulunan:
                break
    ogeler = list(bulunan.items())
    ogeler.sort(key=lambda kv: (
        not kv[0].lower().startswith(DEFAULT_WALLPAPER), kv[0].lower()))
    return ogeler


def icewm_cfg_dir():
    """Kullanici duzeyi IceWM ayar dizini (oturumun gercekten okudugu)."""
    ozel = os.environ.get("ICEWM_PRIVCFG")
    if ozel:
        return ozel
    return os.path.join(GLib.get_user_config_dir(), "icewm")


def installed_wm_themes():
    return [t for t in WM_THEMES
            if os.path.isfile(os.path.join(ICEWM_THEME_ROOT, t[0]))]


def read_theme_file():
    """Gecerli IceWM temasini (klasor/dosya.theme) dondurur, yoksa None."""
    for d in (icewm_cfg_dir(), ICEWM_SYS_DIR):
        try:
            with open(os.path.join(d, "theme"), "r", encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        m = re.search(r'^\s*Theme\s*=\s*"([^"]+)"', text, re.M)
        if m:
            return m.group(1)
    return None


def set_pref_lines(text, values):
    """IceWM tercih metninde 'Anahtar=Deger' satirlarini gunceller; yoksa
    sona ekler. Yorum satirlarina ve baska anahtarlara dokunmaz."""
    cikti = []
    yapilan = set()
    for ln in text.splitlines():
        m = re.match(r"\s*([A-Za-z0-9_]+)\s*=", ln)
        if m and m.group(1) in values:
            anahtar = m.group(1)
            if anahtar in yapilan:
                continue
            cikti.append(f"{anahtar}={values[anahtar]}")
            yapilan.add(anahtar)
        else:
            cikti.append(ln)
    for anahtar, deger in values.items():
        if anahtar not in yapilan:
            cikti.append(f"{anahtar}={deger}")
    return "\n".join(cikti).rstrip("\n") + "\n"


def _write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomik_yaz(path, text, 0o644)


def apply_icewm_theme(rel):
    """Pencere temasini kullanici dosyasina yazar. Degisti ise True."""
    if not rel or rel == read_theme_file():
        return False
    try:
        _write_text(os.path.join(icewm_cfg_dir(), "theme"), f'Theme="{rel}"\n')
    except OSError:
        return False
    return True


PCMANFM_PROFIL = "default"


def _pcmanfm_masaustu_conf():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME")
                        or os.path.expanduser("~/.config"),
                        "pcmanfm", PCMANFM_PROFIL, "desktop-items-0.conf")


def _pcmanfm_masaustu_calisiyor():
    import subprocess
    try:
        return subprocess.run(["pgrep", "-u", str(os.getuid()), "-f",
                               "pcmanfm --desktop"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def apply_pcmanfm_wallpaper(choice):
    """Masaustunu PCManFM (--desktop) cizer; IceWM arka plani onun altinda kalir.
    Bu yuzden secim PCManFM'in masaustu ayarina yazilir ve calisan masaustune
    hemen uygulanir. Degisti ise True."""
    import configparser
    import io
    import subprocess
    if not choice:
        return False
    yol = _pcmanfm_masaustu_conf()
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    for kaynak in (yol, os.path.join("/etc/xdg/pcmanfm", PCMANFM_PROFIL,
                                     "desktop-items-0.conf")):
        if os.path.isfile(kaynak):
            try:
                cp.read(kaynak, encoding="utf-8")
                break
            except (OSError, configparser.Error):
                cp = configparser.ConfigParser(interpolation=None, strict=False)
                cp.optionxform = str
    if not cp.has_section("*"):
        cp.add_section("*")
    eski = dict(cp.items("*"))
    if wp_is_color(choice):
        hexv = choice[len(WP_COLOR_PREFIX):].upper()
        if not re.fullmatch(r"[0-9A-F]{6}", hexv):
            return False
        cp.set("*", "wallpaper_mode", "color")
        cp.set("*", "desktop_bg", "#" + hexv)
    else:
        if not os.path.isfile(choice):
            return False
        cp.set("*", "wallpaper_mode", "crop")
        cp.set("*", "wallpaper_common", "1")
        cp.set("*", "wallpaper", choice)
    if dict(cp.items("*")) == eski:
        return False
    try:
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        tampon = io.StringIO()
        cp.write(tampon, space_around_delimiters=False)
        atomik_yaz(yol, tampon.getvalue(), 0o644)
    except OSError:
        return False
    if _pcmanfm_masaustu_calisiyor():
        # Calisan masaustu ayar dosyasini kendiliginden okumaz: kapatip ayni
        # profille yeniden baslat (yarim saniyelik bir yanip sonme olur).
        try:
            subprocess.run(["pcmanfm", "--desktop-off"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=8)
            subprocess.Popen(["pcmanfm", "--desktop", "--profile", PCMANFM_PROFIL],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except (OSError, subprocess.SubprocessError):
            pass
    return True


def read_pcmanfm_wallpaper():
    """PCManFM masaustu ayarindaki gecerli secim; bulunamazsa ''."""
    import configparser
    for kaynak in (_pcmanfm_masaustu_conf(),
                   os.path.join("/etc/xdg/pcmanfm", PCMANFM_PROFIL,
                                "desktop-items-0.conf")):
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
                return WP_COLOR_PREFIX + bg
        wp = s.get("wallpaper", "")
        if wp and os.path.isfile(wp):
            return wp
    return ""


def apply_icewm_wallpaper(choice):
    """Duvar kagidini (yol ya da "renk:RRGGBB") hem PCManFM masaustune hem IceWM
    kullanici prefoverride dosyasina (masaustu kapaliyken gecerli) yazar.
    Degisti ise True."""
    if not choice:
        return False
    pcm = apply_pcmanfm_wallpaper(choice)
    return _apply_icewm_wallpaper_pref(choice) or pcm


def _apply_icewm_wallpaper_pref(choice):
    if not choice:
        return False
    hedef = os.path.join(icewm_cfg_dir(), "prefoverride")
    kaynak = hedef if os.path.isfile(hedef) else os.path.join(
        ICEWM_SYS_DIR, "prefoverride")
    try:
        with open(kaynak, "r", encoding="utf-8") as fh:
            eski = fh.read()
    except OSError:
        eski = ""
    if wp_is_color(choice):
        hexv = choice[len(WP_COLOR_PREFIX):].upper()
        if not re.fullmatch(r"[0-9A-F]{6}", hexv):
            return False
        degerler = {"DesktopBackgroundImage": '""',
                    "DesktopBackgroundColor": f'"{_rgb_pref(hexv)}"'}
    else:
        if not os.path.isfile(choice):
            return False
        degerler = {"DesktopBackgroundImage": f'"{choice}"'}
    degerler["DesktopBackgroundScaled"] = "1"
    yeni = set_pref_lines(eski, degerler)
    if yeni == eski:
        return False
    try:
        _write_text(hedef, yeni)
    except OSError:
        return False
    return True


def apply_gtk_prefs(theme):
    """Acik/koyu tercihini ~/.config/gtk-3.0/settings.ini dosyasina yazar.

    IceWM altinda xsettings yoktur; GTK uygulamalari (Magaza, Poligon...)
    karanlik/acik karari buradan okur. Degisen bir sey yoksa dosyaya dokunmaz."""
    import configparser
    import io
    yol = os.path.join(GLib.get_user_config_dir(), "gtk-3.0", "settings.ini")
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    try:
        cp.read(yol, encoding="utf-8")
    except (OSError, configparser.Error):
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
    if not cp.has_section("Settings"):
        cp.add_section("Settings")
    istenen = "1" if theme == "dark" else "0"
    if cp.get("Settings", "gtk-application-prefer-dark-theme", fallback=None) == istenen:
        return True
    cp.set("Settings", "gtk-application-prefer-dark-theme", istenen)
    try:
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        tampon = io.StringIO()
        cp.write(tampon, space_around_delimiters=False)
        atomik_yaz(yol, tampon.getvalue(), 0o644)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Kisisellestirme: panel, saat, calisma alani dugmeleri, masaustu ogeleri, yazi boyutu
#
# Hepsi yalniz KULLANICI dosyalarina yazilir (sistem dosyalarina dokunulmaz):
#   ~/.config/icewm/preferences                      TaskBarAtTop, TimeFormat, TaskBarShowWorkspaces
#   ~/.config/pcmanfm/default/desktop-items-0.conf   show_trash, show_mounts, folder, desktop_font
#   ~/.config/gtk-3.0/settings.ini                   gtk-font-name
#   ~/.config/carotos/masaustu-kapali                bayrak dosyasi (var = PCManFM masaustu hic baslatilmaz)
#   ~/.config/icewm/preferences                      TaskBarShow{CPU,MEM,Net}Status, TaskBarShowAPMAuto,
#                                                    TaskBarShowShowDesktopButton, TaskBarShowWindowListMenu,
#                                                    TaskBarAutoHide
#   ~/.config/icewm/prefoverride                     panel yazi tipleri (tema dosyasini ezmek icin prefoverride)
#   ~/.config/carotos/panel.conf                     tepsi uygulamalari: ses=1 bluetooth=1 bluetooth_yok_goster=0 ag=1
#                                                    (okuyan: /usr/local/bin/carotos-panel-tepsi, startup)
#   ~/.config/carotos/kompozitor-kapali              bayrak dosyasi (var = picom baslatilmaz)
# Dosya islemleri saf islevlerdir (pencere gerekmez, sahte HOME ile denenebilir); surec islemleri
# (pcmanfm/icewmbg/tepsi/picom) yalniz surecler=True iken yapilir.
# ---------------------------------------------------------------------------

KISISEL_VARSAYILAN = {
    "panel_ust": False,          # TaskBarAtTop (False: altta)
    "saat": "gun",               # SAAT_BICIMLERI anahtari (panel varsayilani)
    "calisma_alanlari": False,   # TaskBarShowWorkspaces
    "panel_gizle": False,        # TaskBarAutoHide
    "panel_masaustu_dugme": False,   # TaskBarShowShowDesktopButton
    "panel_pencere_listesi": False,  # TaskBarShowWindowListMenu
    "panel_cpu": False,          # TaskBarShowCPUStatus
    "panel_bellek": False,       # TaskBarShowMEMStatus
    "panel_ag_grafik": False,    # TaskBarShowNetStatus
    "panel_pil": True,           # TaskBarShowAPMAuto (yalniz pil varsa gorunur)
    "panel_yazi": "Inter",       # PANEL_YAZILARI anahtari
    "panel_boyut": 10,           # PANEL_BOYUTLARI
    "tepsi_ses": True,           # panel.conf ses=  (carotos-tepsi)
    "tepsi_bt": True,            # panel.conf bluetooth=  (carotos-tepsi; bagdastirici yoksa simge gizli)
    "tepsi_bt_yok": False,       # panel.conf bluetooth_yok_goster=  (bagdastirici yokken de goster)
    "tepsi_ag": True,            # panel.conf ag=  (nm-applet)
    "kompozitor": True,          # False: bayrak dosyasi var, picom baslamaz
    "masaustu_acik": True,       # False: bayrak dosyasi var, PCManFM masaustu baslamaz
    "masaustu_dosyalar": True,   # False: PCManFM bos bir klasoru masaustu olarak gosterir
    "masaustu_cop": True,        # show_trash
    "masaustu_surucu": True,     # show_mounts
    "yazi_buyuk": False,         # GTK yazi boyutu 10 -> 12
}
# IceWM preferences'a yazilan acik/kapali anahtarlar: kisisel ad -> IceWM tercih adi
ICEWM_BOOL = {
    "calisma_alanlari": "TaskBarShowWorkspaces",
    "panel_gizle": "TaskBarAutoHide",
    "panel_masaustu_dugme": "TaskBarShowShowDesktopButton",
    "panel_pencere_listesi": "TaskBarShowWindowListMenu",
    "panel_cpu": "TaskBarShowCPUStatus",
    "panel_bellek": "TaskBarShowMEMStatus",
    "panel_ag_grafik": "TaskBarShowNetStatus",
    "panel_pil": "TaskBarShowAPMAuto",
}
ICEWM_ANAHTARLAR = ("panel_ust", "saat") + tuple(ICEWM_BOOL)
PANEL_YAZI_ANAHTARLARI = ("panel_yazi", "panel_boyut")
TEPSI_ANAHTARLARI = {"tepsi_ses": "ses", "tepsi_bt": "bluetooth", "tepsi_bt_yok": "bluetooth_yok_goster",
                     "tepsi_ag": "ag"}
# Ses ve Bluetooth tek surec (/usr/local/bin/carotos-tepsi); panel.conf degisince kendisi gunceller.
TEPSI_PROGRAMLARI = {"tepsi_ses": "carotos-tepsi", "tepsi_bt": "carotos-tepsi", "tepsi_bt_yok": "carotos-tepsi",
                     "tepsi_ag": "carotos-tepsi"}
MASAUSTU_OGELERI = ("masaustu_dosyalar", "masaustu_cop", "masaustu_surucu", "yazi_buyuk")
# Bastaki/sondaki bosluk saatin iki yanina pay birakir (sag kenara yapisik saat bazi ekranlarda
# tasma/overscan ile kesiliyordu; IceWM'in kendi saat menusundeki bicimler de " %c " gibi boslukludur).
SAAT_BICIMLERI = {"gun": " %a %d %b   %H:%M ", "24": " %H:%M ", "saniye": " %H:%M:%S ",
                  "tarih": " %d.%m.%Y %H:%M "}
# Panel yazi tipleri: imajda kurulu aileler (fonts-inter, fonts-dejavu-*, fonts-urw-base35); kurulu
# olmayan listede gosterilmez (fc-list). Deger: (gorunen ad, fontconfig ailesi)
PANEL_YAZILARI = (("Inter", "Inter"), ("Inter Display", "Inter Display"), ("DejaVu Sans", "DejaVu Sans"),
                  ("DejaVu Sans Mono", "DejaVu Sans Mono"), ("Nimbus Sans", "Nimbus Sans"),
                  ("URW Gothic", "URW Gothic"), ("Nimbus Mono PS", "Nimbus Mono PS"))
PANEL_BOYUTLARI = (9, 10, 11, 12)
# Tema (default.theme) panel yazilari; varsayilan secimde (Inter 10) prefoverride'dan silinir, tema gecerli olur.
PANEL_YAZI_TERCIHLERI = ("NormalTaskBarFontNameXft", "ActiveTaskBarFontNameXft", "ClockFontNameXft",
                         "ToolButtonFontNameXft", "NormalWorkspaceFontNameXft", "ActiveWorkspaceFontNameXft",
                         "ApmFontNameXft")
GTK_YAZI_AILESI = "Inter"
GTK_YAZI_BOYUTU = {False: 10, True: 12}
MASAUSTU_KAPALI_BAYRAGI = "masaustu-kapali"
KOMPOZITOR_KAPALI_BAYRAGI = "kompozitor-kapali"
KOMPOZITOR_AYARI = "/etc/xdg/picom/carotos.conf"
TEPSI_YARDIMCISI = "/usr/local/bin/carotos-panel-tepsi"


def _cfg_kok():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


def masaustu_bayrak_yolu():
    """Bayrak dosyasi: ~/.config/carotos/masaustu-kapali (icewm startup bunu denetler)."""
    return os.path.join(_cfg_kok(), "carotos", MASAUSTU_KAPALI_BAYRAGI)


def bos_masaustu_dizini():
    """"Masaustu dosyalarini gizle" icin PCManFM'e masaustu klasoru olarak verilen bos dizin."""
    kok = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(kok, "carotos", "bos-masaustu")


def _pref_degeri(metin, anahtar):
    """IceWM tercih metninde 'Anahtar=Deger' satirinin (son gecen) degeri; tirnaklar atilir. Yoksa None."""
    son = None
    for ln in metin.splitlines():
        m = re.match(r"\s*([A-Za-z0-9_]+)\s*=\s*(.*?)\s*$", ln)
        if m and m.group(1) == anahtar:
            son = m.group(2)
    if son is None:
        return None
    if son.startswith('"'):
        k = son.find('"', 1)
        return son[1:k] if k > 0 else son[1:]
    return son


def _pref_bool(deger, varsayilan):
    if deger is None:
        return varsayilan
    return deger.strip().lower() in ("1", "true", "yes", "on")


def _dosya_oku(yol):
    try:
        with open(yol, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def _icewm_pref_metinleri():
    """(preferences, prefoverride) metinleri. IceWM her dosyayi ozel dizin -> sistem sirasiyla arar ve
    ilk bulunani okur; ayni sirayla okunur."""
    sonuc = []
    for ad in ("preferences", "prefoverride"):
        metin = ""
        for d in (icewm_cfg_dir(), ICEWM_SYS_DIR):
            t = _dosya_oku(os.path.join(d, ad))
            if t is not None:
                metin = t
                break
        sonuc.append(metin)
    return sonuc


def read_icewm_gorunum():
    """Gecerli panel konumu, saat bicimi ve calisma alani dugmeleri. prefoverride, preferences'i ezer."""
    pref, over = _icewm_pref_metinleri()

    def etkin(anahtar):
        v = _pref_degeri(over, anahtar)
        return v if v is not None else _pref_degeri(pref, anahtar)

    bicim = (etkin("TimeFormat") or "").strip()     # eski (bosluksuz) kayitlar da taninir
    saat = next((k for k, v in SAAT_BICIMLERI.items() if v.strip() == bicim), None)
    sonuc = {
        "panel_ust": _pref_bool(etkin("TaskBarAtTop"), False),
        "saat": saat or KISISEL_VARSAYILAN["saat"],
    }
    # Dosyada yoksa IceWM'in kendi varsayilani gecerlidir (TaskBarAutoHide disinda hepsi 1).
    for ad, tercih in ICEWM_BOOL.items():
        sonuc[ad] = _pref_bool(etkin(tercih), tercih != "TaskBarAutoHide")
    return sonuc


def apply_icewm_gorunum(degerler):
    """Verilen ('panel_ust', 'saat' ve ICEWM_BOOL) degerlerini ~/.config/icewm/preferences dosyasina
    yazar. IceWM ayni adli dosyalari birlestirmedigi icin temel olarak kullanici dosyasi, yoksa sistem
    dosyasi alinir (diger tercihler korunur). Degisti ise True; degisen yoksa dosya olusturulmaz."""
    yeni_deger = {}
    if "panel_ust" in degerler:
        yeni_deger["TaskBarAtTop"] = "1" if degerler["panel_ust"] else "0"
    if degerler.get("saat") in SAAT_BICIMLERI:
        yeni_deger["TimeFormat"] = '"%s"' % SAAT_BICIMLERI[degerler["saat"]]
    for ad, tercih in ICEWM_BOOL.items():
        if ad in degerler:
            yeni_deger[tercih] = "1" if degerler[ad] else "0"
    if degerler.get("panel_pil") is False:
        yeni_deger["TaskBarShowAPMStatus"] = "0"     # otomatik kapaliyken elle acik kalmasin
    if not yeni_deger:
        return False
    hedef = os.path.join(icewm_cfg_dir(), "preferences")
    eski = _dosya_oku(hedef)
    if eski is None:
        eski = _dosya_oku(os.path.join(ICEWM_SYS_DIR, "preferences")) or ""
    yeni = set_pref_lines(eski, yeni_deger)
    degisti = False
    if yeni != eski:
        try:
            _write_text(hedef, yeni)
            degisti = True
        except OSError:
            return False
    # Kullanicinin prefoverride dosyasi bu anahtarlardan birini tasiyorsa o kazanir: onu da esle.
    ov = os.path.join(icewm_cfg_dir(), "prefoverride")
    ov_metin = _dosya_oku(ov)
    if ov_metin is not None:
        var = {a: d for a, d in yeni_deger.items() if _pref_degeri(ov_metin, a) is not None}
        if var:
            ov_yeni = set_pref_lines(ov_metin, var)
            if ov_yeni != ov_metin:
                try:
                    _write_text(ov, ov_yeni)
                    degisti = True
                except OSError:
                    pass
    return degisti


def remove_pref_lines(text, anahtarlar):
    """IceWM tercih metninden verilen anahtarlarin satirlarini siler (yorumlara dokunmaz)."""
    cikti = [ln for ln in text.splitlines()
             if not ((m := re.match(r"\s*([A-Za-z0-9_]+)\s*=", ln)) and m.group(1) in anahtarlar)]
    return "\n".join(cikti).rstrip("\n") + "\n"


def kurulu_panel_yazilari():
    """PANEL_YAZILARI'ndan sistemde kurulu olanlar (fc-list). fc-list yoksa/bozuksa hepsi."""
    import subprocess
    try:
        cikti = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True,
                               timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return list(PANEL_YAZILARI)
    aileler = set()
    for ln in cikti.splitlines():
        for parca in ln.split(","):
            aileler.add(parca.strip())
    kurulu = [y for y in PANEL_YAZILARI if y[1] in aileler]
    return kurulu or list(PANEL_YAZILARI)


def _prefoverride_yolu():
    return os.path.join(icewm_cfg_dir(), "prefoverride")


def _prefoverride_metni():
    """Kullanici prefoverride'i; yoksa sistemdeki (IceWM kullanici dosyasi varken sistemdekini okumaz,
    bu yuzden ilk yazimda sistem dosyasi temel alinir: duvar kagidi rengi vb. kaybolmasin)."""
    metin = _dosya_oku(_prefoverride_yolu())
    if metin is None:
        metin = _dosya_oku(os.path.join(ICEWM_SYS_DIR, "prefoverride")) or ""
    return metin


def read_panel_yazi():
    """prefoverride'daki NormalTaskBarFontNameXft'ten (aile, boyut). Yoksa tema varsayilani (Inter, 10)."""
    deger = _pref_degeri(_prefoverride_metni(), "NormalTaskBarFontNameXft")
    aile, boyut = KISISEL_VARSAYILAN["panel_yazi"], KISISEL_VARSAYILAN["panel_boyut"]
    if deger:
        ilk = deger.split(",")[0]
        m = re.match(r"\s*([^:]+?)\s*:.*?size=(\d+)", ilk)
        if m:
            if any(m.group(1) == y[1] for y in PANEL_YAZILARI):
                aile = m.group(1)
            if int(m.group(2)) in PANEL_BOYUTLARI:
                boyut = int(m.group(2))
    return {"panel_yazi": aile, "panel_boyut": boyut}


def panel_yazi_tercihleri(aile, boyut):
    """Secilen aile/boyut icin IceWM yazi tercihleri (Xft desenleri; kurulu degilse DejaVu Sans'a duser)."""
    s, b = int(boyut), int(boyut) + 2
    yedek = "DejaVu Sans:size=%d,Sans:size=%d"
    return {
        "NormalTaskBarFontNameXft": '"%s:size=%d,%s"' % (aile, s, yedek % (s, s)),
        "ActiveTaskBarFontNameXft": '"%s:size=%d:weight=600,DejaVu Sans:size=%d:bold"' % (aile, s, s),
        "ClockFontNameXft": '"%s:size=%d:weight=600,DejaVu Sans:size=%d:bold"' % (aile, b, b),
        "ToolButtonFontNameXft": '"%s:size=%d,%s"' % (aile, s, yedek % (s, s)),
        "NormalWorkspaceFontNameXft": '"%s:size=%d,%s"' % (aile, s, yedek % (s, s)),
        "ActiveWorkspaceFontNameXft": '"%s:size=%d:bold,DejaVu Sans:size=%d:bold"' % (aile, s, s),
        "ApmFontNameXft": '"%s:size=%d:weight=600,DejaVu Sans:size=%d:bold"' % (aile, s, s),
    }


def apply_panel_yazi(aile, boyut):
    """Panel yazi tipini ~/.config/icewm/prefoverride'a yazar (tema yazilarini ancak prefoverride ezer).
    Varsayilan secimde (Inter 10) anahtarlar silinir, tema gecerli olur. Degisti ise True."""
    eski = _prefoverride_metni()
    if (aile, int(boyut)) == (KISISEL_VARSAYILAN["panel_yazi"], KISISEL_VARSAYILAN["panel_boyut"]):
        yeni = remove_pref_lines(eski, PANEL_YAZI_TERCIHLERI)
    else:
        yeni = set_pref_lines(eski, panel_yazi_tercihleri(aile, boyut))
    if yeni == eski and os.path.isfile(_prefoverride_yolu()):
        return False
    try:
        _write_text(_prefoverride_yolu(), yeni)
    except OSError:
        return False
    return True


def panel_conf_yolu():
    """Tepsi uygulamalari ayari: ~/.config/carotos/panel.conf (carotos-panel-tepsi okur)."""
    return os.path.join(_cfg_kok(), "carotos", "panel.conf")


def read_tepsi():
    metin = _dosya_oku(panel_conf_yolu()) or ""
    sonuc = {}
    for ad, anahtar in TEPSI_ANAHTARLARI.items():
        m = re.findall(r"^\s*%s\s*=\s*([01])\s*$" % anahtar, metin, re.M)
        sonuc[ad] = (m[-1] == "1") if m else KISISEL_VARSAYILAN[ad]
    return sonuc


def apply_tepsi(degerler):
    """Tepsi secimlerini panel.conf'a yazar (diger satirlar korunur). Degisti ise True."""
    yol = panel_conf_yolu()
    eski = _dosya_oku(yol)
    metin = eski if eski is not None else (
        "# CarotOS panel tepsi uygulamalari (1 acik, 0 kapali). Okuyan: carotos-panel-tepsi\n")
    satirlar = metin.splitlines()
    for ad, anahtar in TEPSI_ANAHTARLARI.items():
        if ad not in degerler:
            continue
        yeni = "%s=%d" % (anahtar, 1 if degerler[ad] else 0)
        idx = [i for i, ln in enumerate(satirlar) if re.match(r"\s*%s\s*=" % anahtar, ln)]
        if idx:
            satirlar[idx[-1]] = yeni
            for i in reversed(idx[:-1]):
                del satirlar[i]
        else:
            satirlar.append(yeni)
    yeni_metin = "\n".join(satirlar).rstrip("\n") + "\n"
    if yeni_metin == eski:
        return False
    try:
        _write_text(yol, yeni_metin)
    except OSError:
        return False
    return True


def tepsiyi_esle():
    """carotos-panel-tepsi: panel.conf'a gore tepsi uygulamalarini baslatir/durdurur (beklemez)."""
    import subprocess
    if not os.access(TEPSI_YARDIMCISI, os.X_OK):
        return False
    try:
        subprocess.Popen([TEPSI_YARDIMCISI], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True


def program_var(ad):
    import shutil
    return shutil.which(ad) is not None


def kompozitor_bayrak_yolu():
    """Bayrak dosyasi: ~/.config/carotos/kompozitor-kapali (icewm startup bunu denetler)."""
    return os.path.join(_cfg_kok(), "carotos", KOMPOZITOR_KAPALI_BAYRAGI)


def apply_kompozitor_bayragi(acik):
    """Bayrak dosyasini olusturur/siler. Degisti ise True."""
    yol = kompozitor_bayrak_yolu()
    var = os.path.exists(yol)
    try:
        if acik and var:
            os.unlink(yol)
            return True
        if not acik and not var:
            os.makedirs(os.path.dirname(yol), exist_ok=True)
            atomik_yaz(yol, "", 0o644)
            return True
    except OSError:
        pass
    return False


GRAFIK_SECIMI = "/etc/carotos/grafik"


def grafik_secimi_oku():
    """otomatik | gpu | cpu (carotos-grafik yazar; carotos-oturum okur)."""
    try:
        with open(GRAFIK_SECIMI, encoding="utf-8") as f:
            deger = f.read().strip()
    except OSError:
        deger = ""
    return deger if deger in ("otomatik", "gpu", "cpu") else "otomatik"


def grafik_secimini_yaz(deger):
    """pkexec ile carotos-grafik calistirir (arka planda; parola penceresi lxpolkit'ten gelir)."""
    import subprocess
    if deger not in ("otomatik", "gpu", "cpu") or not os.access("/usr/local/bin/carotos-grafik", os.X_OK):
        return False
    try:
        subprocess.Popen(["pkexec", "/usr/local/bin/carotos-grafik", deger], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def kompozitoru_esle(acik):
    """picom'u hemen acar/kapatir. Kapatma: pkill -x -u $USER picom; acma (calismiyorsa):
    picom --config /etc/xdg/picom/carotos.conf -b."""
    import subprocess
    kullanici = str(os.getuid())
    try:
        if not acik:
            subprocess.run(["pkill", "-x", "-u", kullanici, "picom"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=5)
            return True
        if not program_var("picom"):
            return False
        calisiyor = subprocess.run(["pgrep", "-x", "-u", kullanici, "picom"], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=5).returncode == 0
        if not calisiyor:
            # carotos-kompozitor: GPU modunda picom glx, degilse xrender; buyuk cekirdeklerde calistirir.
            if os.access("/usr/local/bin/carotos-kompozitor", os.X_OK):
                komut = ["/usr/local/bin/carotos-kompozitor", "baslat"]
            else:
                komut = ["picom", "-b"]
                if os.path.isfile(KOMPOZITOR_AYARI):
                    komut[1:1] = ["--config", KOMPOZITOR_AYARI]
            subprocess.run(komut, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15, start_new_session=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def _pcmanfm_cp_oku():
    """PCManFM masaustu ayarini okur (kullanici dosyasi, yoksa sistem/skel ornegi). Her zaman '*' bolumu olur."""
    import configparser
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    for kaynak in (_pcmanfm_masaustu_conf(),
                   os.path.join("/etc/xdg/pcmanfm", PCMANFM_PROFIL, "desktop-items-0.conf"),
                   os.path.join("/etc/skel/.config/pcmanfm", PCMANFM_PROFIL, "desktop-items-0.conf")):
        if os.path.isfile(kaynak):
            try:
                cp.read(kaynak, encoding="utf-8")
                break
            except (OSError, configparser.Error):
                cp = configparser.ConfigParser(interpolation=None, strict=False)
                cp.optionxform = str
    if not cp.has_section("*"):
        cp.add_section("*")
    return cp


def _cp_bool(bolum, anahtar, varsayilan):
    deger = bolum.get(anahtar)
    if deger is None:
        return varsayilan
    return deger.strip().lower() in ("1", "true", "yes", "on")


def read_masaustu_ogeleri():
    """PCManFM masaustu simge tercihleri + masaustu dosyalarinin gorunurlugu + masaustunun acik olup olmadigi."""
    s = _pcmanfm_cp_oku()["*"]
    klasor = s.get("folder", "")
    gizli = bos_masaustu_dizini()
    return {
        "masaustu_acik": not os.path.exists(masaustu_bayrak_yolu()),
        "masaustu_dosyalar": os.path.normpath(klasor) != os.path.normpath(gizli) if klasor else True,
        "masaustu_cop": _cp_bool(s, "show_trash", True),
        "masaustu_surucu": _cp_bool(s, "show_mounts", True),
    }


def apply_masaustu_ogeleri(degerler):
    """PCManFM ayarina 'masaustu_dosyalar', 'masaustu_cop', 'masaustu_surucu' ve 'yazi_buyuk'
    (desktop_font) degerlerini yazar. pcmanfm 1.4'te masaustu dosyalarini gizlemenin tek yolu, masaustu
    klasorunu (folder=) bos bir dizine yonlendirmektir; gosterirken anahtar silinir (varsayilan klasor).
    Degisti ise True."""
    import io
    cp = _pcmanfm_cp_oku()
    eski = dict(cp.items("*"))
    if "masaustu_cop" in degerler:
        cp.set("*", "show_trash", "1" if degerler["masaustu_cop"] else "0")
    if "masaustu_surucu" in degerler:
        cp.set("*", "show_mounts", "1" if degerler["masaustu_surucu"] else "0")
    if "masaustu_dosyalar" in degerler:
        if degerler["masaustu_dosyalar"]:
            gizli = os.path.normpath(bos_masaustu_dizini())
            if os.path.normpath(cp.get("*", "folder", fallback="")) == gizli:
                cp.remove_option("*", "folder")
        else:
            try:
                os.makedirs(bos_masaustu_dizini(), exist_ok=True)
            except OSError:
                return False
            cp.set("*", "folder", bos_masaustu_dizini())
    if "yazi_buyuk" in degerler:
        cp.set("*", "desktop_font", "%s %d" % (GTK_YAZI_AILESI, GTK_YAZI_BOYUTU[bool(degerler["yazi_buyuk"])]))
    if dict(cp.items("*")) == eski:
        return False
    yol = _pcmanfm_masaustu_conf()
    try:
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        tampon = io.StringIO()
        cp.write(tampon, space_around_delimiters=False)
        atomik_yaz(yol, tampon.getvalue(), 0o644)
    except OSError:
        return False
    return True


def _gtk_ayar_yolu():
    return os.path.join(_cfg_kok(), "gtk-3.0", "settings.ini")


def read_gtk_yazi_buyuk():
    """gtk-font-name boyutu >= 12 ise True (yoksa/okunamazsa False)."""
    import configparser
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    try:
        cp.read(_gtk_ayar_yolu(), encoding="utf-8")
    except (OSError, configparser.Error):
        return False
    ad = cp.get("Settings", "gtk-font-name", fallback="")
    m = re.search(r"(\d+(?:\.\d+)?)\s*$", ad)
    return bool(m) and float(m.group(1)) >= GTK_YAZI_BOYUTU[True]


def apply_gtk_yazi(buyuk):
    """gtk-font-name degerini ~/.config/gtk-3.0/settings.ini dosyasina yazar (baska anahtarlar korunur)."""
    import configparser
    import io
    yol = _gtk_ayar_yolu()
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    try:
        cp.read(yol, encoding="utf-8")
    except (OSError, configparser.Error):
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
    if not cp.has_section("Settings"):
        cp.add_section("Settings")
    istenen = "%s %d" % (GTK_YAZI_AILESI, GTK_YAZI_BOYUTU[bool(buyuk)])
    if cp.get("Settings", "gtk-font-name", fallback=None) == istenen:
        return False
    cp.set("Settings", "gtk-font-name", istenen)
    try:
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        tampon = io.StringIO()
        cp.write(tampon, space_around_delimiters=False)
        atomik_yaz(yol, tampon.getvalue(), 0o644)
    except OSError:
        return False
    return True


def apply_masaustu_bayragi(acik):
    """Bayrak dosyasini olusturur/siler: ~/.config/carotos/masaustu-kapali. Degisti ise True."""
    yol = masaustu_bayrak_yolu()
    var = os.path.exists(yol)
    try:
        if acik and var:
            os.unlink(yol)
            return True
        if not acik and not var:
            os.makedirs(os.path.dirname(yol), exist_ok=True)
            atomik_yaz(yol, "", 0o644)
            return True
    except OSError:
        pass
    return False


def read_kisisellestirme():
    """Tum kisisellestirme secimlerinin gecerli durumu (sozluk, KISISEL_VARSAYILAN anahtarlariyla)."""
    d = dict(KISISEL_VARSAYILAN)
    d.update(read_icewm_gorunum())
    d.update(read_panel_yazi())
    d.update(read_tepsi())
    d["kompozitor"] = not os.path.exists(kompozitor_bayrak_yolu())
    d.update(read_masaustu_ogeleri())
    d["yazi_buyuk"] = read_gtk_yazi_buyuk()
    return d


def _masaustunu_yeniden_baslat():
    import subprocess
    try:
        subprocess.run(["pcmanfm", "--desktop-off"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=8)
        subprocess.Popen(["pcmanfm", "--desktop", "--profile", PCMANFM_PROFIL],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except (OSError, subprocess.SubprocessError):
        pass


def _masaustunu_kapat():
    import subprocess
    try:
        subprocess.run(["pcmanfm", "--desktop-off"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=8)
    except (OSError, subprocess.SubprocessError):
        pass


def _masaustunu_ac():
    import subprocess
    try:
        subprocess.Popen(["pcmanfm", "--desktop", "--profile", PCMANFM_PROFIL],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass


def apply_kisisellestirme(yeni, eski=None, surecler=True):
    """'yeni' sozlugundeki (eski'den farkli) secimleri kullanici dosyalarina yazar.

    Donus: {"icewm": bool, "masaustu": bool, "gtk": bool, "bayrak": bool, "arka_yenile": bool}
    - "icewm" True ise cagiran IceWM'i yeniden baslatmalidir (reload_icewm(True)); bu islev baslatmaz,
      boylece pencere temasiyla birlikte tek yeniden baslatma yapilir.
    - "arka_yenile" True ise IceWM arka plani yenilenmelidir (reload_icewm(False): icewmbg -r).
    - surecler=True: PCManFM masaustu sureci acilir/kapanir/yeniden baslatilir. False: yalniz dosyalar."""
    eski = eski if eski is not None else KISISEL_VARSAYILAN
    d = {k: v for k, v in yeni.items() if k in KISISEL_VARSAYILAN and eski.get(k) != v}
    sonuc = {"icewm": False, "masaustu": False, "gtk": False, "bayrak": False, "arka_yenile": False,
             "tepsi": False, "kompozitor": False}
    if not d:
        return sonuc
    if any(k in d for k in ICEWM_ANAHTARLAR):
        sonuc["icewm"] = apply_icewm_gorunum({k: d[k] for k in ICEWM_ANAHTARLAR if k in d})
    if any(k in d for k in PANEL_YAZI_ANAHTARLARI):
        aile = yeni.get("panel_yazi", KISISEL_VARSAYILAN["panel_yazi"])
        boyut = yeni.get("panel_boyut", KISISEL_VARSAYILAN["panel_boyut"])
        sonuc["icewm"] = apply_panel_yazi(aile, boyut) or sonuc["icewm"]
    if any(k in d for k in TEPSI_ANAHTARLARI):
        sonuc["tepsi"] = apply_tepsi({k: d[k] for k in TEPSI_ANAHTARLARI if k in d})
        if surecler:
            tepsiyi_esle()
    if "kompozitor" in d:
        sonuc["kompozitor"] = apply_kompozitor_bayragi(d["kompozitor"])
        if surecler:
            kompozitoru_esle(d["kompozitor"])
    if "yazi_buyuk" in d:
        sonuc["gtk"] = apply_gtk_yazi(d["yazi_buyuk"])
    if any(k in d for k in MASAUSTU_OGELERI):
        sonuc["masaustu"] = apply_masaustu_ogeleri({k: d[k] for k in MASAUSTU_OGELERI if k in d})
    if "masaustu_acik" in d:
        sonuc["bayrak"] = apply_masaustu_bayragi(d["masaustu_acik"])
    acik_istek = yeni.get("masaustu_acik", eski.get("masaustu_acik", True))
    if "masaustu_acik" in d and not d["masaustu_acik"]:
        # Masaustu kapaniyor: IceWM arka plani PCManFM'in gosterdigiyle ayni olsun (icewmbg devralir).
        mevcut = read_pcmanfm_wallpaper()
        if mevcut:
            _apply_icewm_wallpaper_pref(mevcut)
        sonuc["arka_yenile"] = True
        if surecler:
            _masaustunu_kapat()
    elif "masaustu_acik" in d and d["masaustu_acik"]:
        if surecler and not _pcmanfm_masaustu_calisiyor():
            _masaustunu_ac()
    elif sonuc["masaustu"] and acik_istek and surecler and _pcmanfm_masaustu_calisiyor():
        _masaustunu_yeniden_baslat()          # ayar dosyasini calisan masaustu kendiliginden okumaz
    return sonuc


def reload_icewm(tema_degisti=True):
    """Tema degistiyse IceWM'i yeniden baslatir (icesh restart); sonra arka plani yeniler (icewmbg -r).
    Yalniz arka plan degistiyse pencere yoneticisi yeniden baslatilmaz. IceWM disinda (icesh yoksa)
    sessizce gecer."""
    import shutil
    import subprocess
    import time
    if tema_degisti:
        if not shutil.which("icesh"):
            return False
        try:
            subprocess.run(["icesh", "restart"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=8)
        except (OSError, subprocess.SubprocessError):
            return False
        time.sleep(1.5)
    if shutil.which("icewmbg"):
        try:
            subprocess.run(["icewmbg", "-r"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=8)
        except (OSError, subprocess.SubprocessError):
            pass
    return True


def find_browser():
    """Kurulu bir web tarayicisi varsa yolunu dondurur (yoksa None).
    x-www-browser bir 'alternatives' baglantisidir; tarayici yoksa kirik kalir."""
    import shutil
    yol = shutil.which("x-www-browser")
    if yol and os.path.exists(yol):
        return yol
    return None


def open_url(url):
    tarayici = find_browser()
    if not tarayici:
        return False
    import subprocess
    try:
        subprocess.Popen([tarayici, url], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def read_current_wallpaper():
    """Gecerli duvar kagidi: resim yolu, resimsizse "renk:RRGGBB", bilinmiyorsa ''.
    Masaustunu PCManFM cizdigi icin once onun ayari okunur."""
    pcm = read_pcmanfm_wallpaper()
    if pcm:
        return pcm
    for d in (icewm_cfg_dir(), ICEWM_SYS_DIR):
        try:
            with open(os.path.join(d, "prefoverride"), "r",
                      encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        m = re.search(r'^\s*DesktopBackgroundImage\s*=\s*"([^"]*)"', text, re.M)
        if not m:
            continue
        if m.group(1):
            return m.group(1)
        c = re.search(r'^\s*DesktopBackgroundColor\s*=\s*"rgb:([0-9A-Fa-f]{2})/'
                      r'([0-9A-Fa-f]{2})/([0-9A-Fa-f]{2})"', text, re.M)
        if c:
            return WP_COLOR_PREFIX + "".join(c.groups()).upper()
        return ""
    return ""


def apply_sibling_settings(lang, theme):
    """Diger CarotOS uygulamalarinin tercihlerini gunceller.

    Var olan dosyanin diger alanlari korunur; yalnizca dil ve tema yazilir.
    """
    base = GLib.get_user_config_dir()
    for folder, filename in SIBLING_CONFIGS:
        path = os.path.join(base, folder, filename)
        data = {}
        try:
            with open(path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data = loaded
            else:
                _bozugu_kenara_al(path)         # K-05: liste vb. kokluyse silmeden kenara al
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            _bozugu_kenara_al(path)             # bozuk JSON/UTF-8: sessizce ezme, .bozuk olarak sakla
        data["lang"] = lang
        data["theme"] = theme
        if folder == "carotos-panel":
            # Guvenlik Paneli dil anahtarini "language" diye okur; "lang"
            # yazmak onu hic etkilemiyordu.
            data["language"] = lang
        elif folder == "carotos-former":
            # Former dil/tema anahtarlarini "dil"/"tema" diye okur.
            data["dil"] = lang
            data["tema"] = theme
        elif folder == "carotos-gsd":
            # GSD de Former ile ayni "dil"/"tema" anahtarlarini kullanir.
            data["dil"] = lang
            data["tema"] = theme
        elif folder == "carotos-poligon":
            # Poligon "dil" ve "gorunum" (dark/light) anahtarlarini okur
            data.pop("lang", None)
            data.pop("theme", None)
            data["dil"] = lang
            data["gorunum"] = theme
        elif folder == "filenor":
            # Filenor "dil" ve "tema" (dark/light) anahtarlarini okur
            data.pop("lang", None)
            data.pop("theme", None)
            data["dil"] = lang
            data["tema"] = theme
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            atomik_yaz(path, json.dumps(data, indent=2))
        except (OSError, ValueError, TypeError):
            continue


XSESSION_START = "# >>> CarotOS dil ayari >>>"
XSESSION_END = "# <<< CarotOS dil ayari <<<"


def _write_xsessionrc(locale):
    """~/.xsessionrc icine dil degiskenlerini yazar.

    Debian'da X oturumu (startx dahil) /etc/X11/Xsession uzerinden baslar ve bu
    betik ~/.xsessionrc dosyasini okur; AUL'da giris yoneticisi
    yoktur, bu yuzden tek yol budur.
    """
    path = os.path.join(GLib.get_home_dir(), ".xsessionrc")
    language = locale.split(".")[0]
    block = "\n".join([
        XSESSION_START,
        f"export LANG={locale}",
        f"export LANGUAGE={language}",
        f"export LC_MESSAGES={locale}",
        XSESSION_END,
    ])

    existing = ""
    try:
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as fh:
            existing = fh.read()
    except OSError:
        pass

    # Isaretciler yalnizca tam birer kez ve dogru sirada ise yerinde degistirilir (K-04)
    if (existing.count(XSESSION_START) == 1 and existing.count(XSESSION_END) == 1
            and existing.index(XSESSION_START) < existing.index(XSESSION_END)):
        before = existing.split(XSESSION_START)[0]
        after = existing.split(XSESSION_END, 1)[1]
        content = before + block + after
    else:
        content = (existing.rstrip("\n") + "\n\n" if existing.strip()
                   else "") + block + "\n"

    try:
        atomik_yaz(path, content, 0o644)
        return True
    except (OSError, ValueError):
        return False




def apply_session_language(lang):
    """Oturum dilini kullanici duzeyinde ayarlar (~/.xsessionrc).

    startx -> /etc/X11/xinit/xinitrc -> /etc/X11/Xsession bu dosyayi okur;
    dil bir sonraki oturum acilisinda gecerli olur. Sistem geneli
    /etc/default/locale DEGISTIRILMEZ: root ister ve makinedeki TUM
    kullanicilari etkiler.

    Uretilmemis bir locale'i oturuma yazmak terminali/yazi tiplerini bozar (sessizce C'ye duser):
    AUL'da yalnizca en_US ve tr_TR uretilir; diger diller icin CarotOS uygulamalari yine secilen dilde
    acilir (kendi cevirileri var) ama oturum dili degismez."""
    import sistem_dili as sd
    locale = sd.locale_adi(lang)
    if not locale:
        return False
    if not sd.locale_var_mi(lang, sd.locale_a()):
        return False
    return _write_xsessionrc(locale)


def find_logo():
    for path in LOGO_CANDIDATES:
        if os.path.isfile(path):
            return path
    return None


def _bellegi_birak():
    """Atilan sayfalarin bellegini isletim sistemine geri verir (glibc malloc_trim)."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Pencere
# ---------------------------------------------------------------------------

class WelcomeWindow(Gtk.Window):

    @staticmethod
    def _baslik_anahtari(ayarlar, panel):
        return "window_title_panel" if panel else "window_title_ayarlar" if ayarlar else "window_title"

    def __init__(self, settings, ayarlar=False, panel=False):
        # ayarlar=True (--ayarlar): tanitim turu yok; yalniz Kisisellestir + gorunum sayfalari, "Bitir" uygular.
        # panel=True (--panel): ayarlar kipi, yalniz Kisisellestir sayfasi (Menu > Ayarlar > Panel Ayarlari).
        ayarlar = ayarlar or panel
        self.panel_kipi = panel
        super().__init__(title=UI[self._baslik_anahtari(ayarlar, panel)][settings["lang"]])

        self.ayarlar = ayarlar
        self.settings = settings
        self.lang = settings["lang"]
        self.theme = settings["theme"]
        self.wallpaper = (read_current_wallpaper()
                          or settings.get("wallpaper", "") or "")
        self.wp_cards = {}
        self.wm_cards = {}
        _kurulu = [t[0] for t in installed_wm_themes()]
        _gecerli = read_theme_file()
        _tercih = settings.get("wm_theme") or ""
        self.wm_theme = (_gecerli if _gecerli in _kurulu
                         else _tercih if _tercih in _kurulu
                         else _kurulu[0] if _kurulu
                         else ICEWM_DEFAULT_THEME)
        self._wm_ilk = self.wm_theme            # kullanici degistirmedikce temaya dokunulmaz
        self._wp_ilk = self.wallpaper
        self.kisisel = read_kisisellestirme()    # Kisisellestir sayfasinin gecerli durumu (dosyalardan)
        self._kisisel_ilk = dict(self.kisisel)
        self.kisisel_widgetlar = {}
        self.kisisel_durum = None
        self.diller = kullanilabilir_diller()
        if self.lang not in {k for k, _, _ in self.diller}:
            self.lang = "en"                    # yazisi cizilemeyen dil (yazi tipi yok) -> Ingilizce
        # Kurulu pencere temasi yoksa o sayfa hic gosterilmez (islevsiz secim cikmasin)
        if panel:
            baslangic = ["personalize"]
        elif ayarlar:
            baslangic = ["personalize", "appearance"] + (["wmtheme"] if _kurulu else []) + ["wallpaper"]
        else:
            baslangic = [s for s in gezinme.BASLANGIC if s != "wmtheme" or _kurulu]
        self.gezinme = gezinme.Gezinme(settings.get("biten_konular", []), baslangic=baslangic, solo=ayarlar)
        self.hub_kartlari = {}
        self._sayfalar = {}
        self._hazir = set()
        self._birak_id = 0

        self.set_default_size(940, 660)
        self.set_size_request(820, 580)
        self.set_position(Gtk.WindowPosition.CENTER)
        # Gorev cubugu simgesi: once tema simgesi (hicolor/carotos-welcome), yoksa logo dosyasi.
        self.set_icon_name("carotos-welcome")
        logo = find_logo()
        if logo and not Gtk.IconTheme.get_default().has_icon("carotos-welcome"):
            try:
                self.set_icon_from_file(logo)
            except GLib.Error:
                pass
        self._uygulanan = self._secimler()
        self._oturum_dili = dil.varsayilan_dil()
        self._dil_yazildi = False
        self.connect("delete-event", self.on_delete)
        self.connect("destroy", self.on_destroy)

        # Ortak grafit tema (tema.uygula); asagidaki saglayici yalnizca
        # sihirbaza ozgu siniflari boyar ve ortak temanin ustunde durur.
        tema.uygula(self.theme, VURGU)
        self.css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            self.css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1,
        )

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(root)

        root.pack_start(self.build_header(), False, False, 0)
        root.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL),
                        False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(180)
        root.pack_start(self.stack, True, True, 0)

        root.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL),
                        False, False, 0)
        root.pack_start(self.build_footer(), False, False, 0)

        self.build_pages()
        self.apply_theme()
        self.refresh()

    # -- ust bant ----------------------------------------------------------

    def build_header(self):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.get_style_context().add_class("header")
        box.get_style_context().add_class("pad-header")

        # Ust bantta logo yok: pencere kenarindaki simgeyle tekrar oluyordu.
        wordmark = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        for parca, sinif in (("Carot", "wordmark"), ("OS", "wordmark-os")):
            etiket = Gtk.Label(label=parca, xalign=0.0)
            etiket.get_style_context().add_class("wordmark")
            if sinif != "wordmark":
                etiket.get_style_context().add_class(sinif)
            wordmark.pack_start(etiket, False, False, 0)
        box.pack_start(wordmark, False, False, 0)

        version = Gtk.Label(label=f"{APP_VERSION} \u00b7 {APP_CODENAME}", xalign=0.0)
        version.get_style_context().add_class("version-tag")
        version.set_valign(Gtk.Align.CENTER)
        box.pack_start(version, False, False, 0)

        # Sag taraf: dil ve tema secicileri
        self.lang_combo = tema.AcilirSecim()
        for kod, ad, taslak in self.diller:               # yalniz cevirisi hazir ve yazisi cizilebilen diller
            self.lang_combo.append(kod, f"{ad} (beta)" if taslak else ad)
        self.lang_combo.set_active_id(self.lang)
        self._lang_combo_id = self.lang_combo.connect("changed", self.on_lang_changed)
        box.pack_end(self.lang_combo, False, False, 0)

        self.theme_btn = Gtk.Button()
        self.theme_btn.connect("clicked", self.on_theme_toggled)
        box.pack_end(self.theme_btn, False, False, 0)

        return box

    # -- alt bant ----------------------------------------------------------

    def build_footer(self):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.set_border_width(14)

        self.check = Gtk.CheckButton()
        self.check.set_active(not self.settings["show_on_startup"])
        self.check.connect("toggled", self.on_check_toggled)
        if self.ayarlar:
            self.check.set_no_show_all(True)         # ayar penceresinde "bir daha gosterme" anlamsiz
        box.pack_start(self.check, False, False, 0)


        self.dots = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.dots.set_halign(Gtk.Align.CENTER)
        self.dots.set_valign(Gtk.Align.CENTER)
        box.set_center_widget(self.dots)          # noktalar bolume gore _noktalari_kur() ile dolar

        self.next_btn = Gtk.Button()
        self.next_btn.get_style_context().add_class("suggested-action")
        self.next_btn.connect("clicked", self.on_next)
        box.pack_end(self.next_btn, False, False, 0)

        self.back_btn = Gtk.Button()
        self.back_btn.connect("clicked", self.on_back)
        box.pack_end(self.back_btn, False, False, 0)

        # Hub'da ve konularda her zaman gorunur; baslangicta (zorunlu bolum) gizli
        self.skip_btn = Gtk.Button()
        self.skip_btn.set_no_show_all(True)
        self.skip_btn.connect("clicked", self.on_skip)
        box.pack_end(self.skip_btn, False, False, 0)

        return box

    # -- sayfalar ----------------------------------------------------------

    def build_pages(self):
        """Sayfalar ilk gosterilecekleri an kurulur (_sayfa_hazirla): acilista 27 sayfanin
        hepsi bellekte durmaz."""
        self._sayfalar = {p["id"]: p for p in PAGES}
        self._hazir = set()
        self.wp_cards = {}
        self.wm_cards = {}

    def build_page(self, page):
        if page.get("custom") == "appearance":
            return self.build_appearance_page(page)
        if page.get("custom") == "wallpaper":
            return self.build_wallpaper_page(page)
        if page.get("custom") == "wmtheme":
            return self.build_wmtheme_page(page)
        if page.get("custom") == "personalize":
            return self.build_personalize_page(page)
        return self.build_standard_page(page)

    def _secimler(self):
        """Sisteme uygulanacak secimlerin ozeti (degisti mi diye karsilastirmak icin)."""
        return (self.lang, self.theme, self.wallpaper, self.wm_theme,
                tuple(sorted(self.kisisel.items())))

    def _sayfa_hazirla(self, kimlik):
        if kimlik in self._hazir:
            return
        page = self._sayfalar.get(kimlik)
        if page is None:
            return
        widget = self.build_page(page)
        widget.show_all()
        self.stack.add_named(widget, kimlik)
        self._hazir.add(kimlik)

    def _agir_sayfalari_planla(self):
        """Gorunmeyen sayfalar bellekten atilir; ziyaret edilince yeniden kurulur (tek seferlik zamanlayici;
        bosta calisan zamanlayici yoktur). Gecis animasyonu (180 ms) bitsin diye biraz beklenir."""
        if self._birak_id:
            return
        gorunen = self.stack.get_visible_child_name()
        if any(k != gorunen for k in self._hazir):
            self._birak_id = GLib.timeout_add(600, self._agir_sayfalari_birak)

    def _agir_sayfalari_birak(self):
        self._birak_id = 0
        gorunen = self.stack.get_visible_child_name()
        birakildi = False
        for kimlik in list(self._hazir):
            if kimlik == gorunen:
                continue
            widget = self.stack.get_child_by_name(kimlik)
            if widget is not None:
                self.stack.remove(widget)
                widget.destroy()
            self._hazir.discard(kimlik)
            # Atilan sayfanin parcalarina isaret eden kayitlari da birak
            if kimlik == "wallpaper":
                self.wp_cards = {}
            elif kimlik == "wmtheme":
                self.wm_cards = {}
            elif kimlik == "personalize":
                self.kisisel_widgetlar = {}
                self.kisisel_durum = None
            elif kimlik == "hub":
                self.hub_kartlari = {}
            elif kimlik == "appearance":
                self.theme_cards = {}
                self.lang_cards = {}
            birakildi = True
        if birakildi:
            _bellegi_birak()
        return False

    # -- gorunum ve dil sayfasi --------------------------------------------

    def build_appearance_page(self, page):
        """Tema ve dil secimi. Secimler ANINDA sisteme uygulanmaz;
        sihirbazin sonundaki 'Bitir' dugmesine basildiginda uygulanir."""
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_shadow_type(Gtk.ShadowType.NONE)

        centerer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        centerer.set_halign(Gtk.Align.CENTER)
        scroller.add(centerer)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.set_border_width(32)
        outer.set_size_request(718, -1)
        centerer.pack_start(outer, False, False, 0)

        title = Gtk.Label(label=page["title"][self.lang])
        title.get_style_context().add_class("page-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_line_wrap(True)
        outer.pack_start(title, False, False, 0)

        rule = Gtk.Box()
        rule.get_style_context().add_class("title-rule")
        rule.set_size_request(54, 3)
        rule.set_halign(Gtk.Align.CENTER)
        rule.set_margin_top(11)
        outer.pack_start(rule, False, False, 0)

        subtitle = Gtk.Label(label=page["subtitle"][self.lang])
        subtitle.get_style_context().add_class("page-subtitle")
        subtitle.set_justify(Gtk.Justification.CENTER)
        subtitle.set_line_wrap(True)
        subtitle.set_margin_top(13)
        outer.pack_start(subtitle, False, False, 0)

        # --- tema kartlari ---
        theme_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        theme_row.set_homogeneous(True)
        theme_row.set_margin_top(30)
        outer.pack_start(theme_row, False, False, 0)

        self.theme_cards = {}
        for key in ("light", "dark"):
            card = self._theme_card(key)
            self.theme_cards[key] = card
            theme_row.pack_start(card["event"], True, True, 0)

        # --- dil secimi ---
        lang_title = Gtk.Label(label=UI["lang_heading"][self.lang], xalign=0.0)
        lang_title.get_style_context().add_class("section-title")
        lang_title.set_margin_top(34)
        outer.pack_start(lang_title, False, False, 0)

        # Cevirisi hazir her dil icin bir kart; uc sutunlu izgara (2 dilde eskisi gibi
        # iki kart, daha cok dilde alt satirlara iner).
        lang_row = Gtk.Grid(column_spacing=14, row_spacing=14)
        lang_row.set_column_homogeneous(True)
        lang_row.set_margin_top(14)
        outer.pack_start(lang_row, False, False, 0)

        self.lang_cards = {}
        etkin = self.diller
        sutun = 2 if len(etkin) <= 2 else 3             # iki dilde eski gorunum
        for sira, (code, name, taslak) in enumerate(etkin):
            card = self._lang_card(code, name, DIL_ALT_ADI.get(code, ""))
            self.lang_cards[code] = card
            lang_row.attach(card["event"], sira % sutun, sira // sutun, 1, 1)

        # --- aciklama ---
        note = Gtk.Label(label=UI["apply_note"][self.lang], xalign=0.0)
        note.get_style_context().add_class("body-text")
        note.set_line_wrap(True)
        note.set_justify(Gtk.Justification.CENTER)
        note.set_halign(Gtk.Align.CENTER)
        inner = Gtk.Box()
        inner.set_margin_top(14); inner.set_margin_bottom(14)
        inner.set_margin_start(20); inner.set_margin_end(20)
        inner.pack_start(note, True, True, 0)
        note_box = Gtk.Box()
        note_box.get_style_context().add_class("note")
        note_box.set_margin_top(30)
        note_box.pack_start(inner, True, True, 0)
        outer.pack_start(note_box, False, False, 0)

        self._sync_selection()
        return scroller

    def _theme_card(self, key):
        """Kucuk bir pencere onizlemesi tasiyan secilebilir kart."""
        dark = key == "dark"
        event = Gtk.EventBox()
        event.connect("button-press-event", self._on_theme_pick, key)
        event.set_above_child(False)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        frame.get_style_context().add_class("pick-card")
        event.add(frame)

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        head.set_margin_top(14); head.set_margin_bottom(12)
        name = Gtk.Label(label=UI["theme_dark" if dark else "theme_light"][self.lang])
        name.get_style_context().add_class("pick-title")
        head.pack_start(name, False, False, 0)
        sub = Gtk.Label(label="Dark Theme" if dark else "Light Theme")
        sub.get_style_context().add_class("pick-sub")
        head.pack_start(sub, False, False, 0)
        frame.pack_start(head, False, False, 0)

        # Onizleme: sahte bir pencere
        preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        preview.get_style_context().add_class(
            "preview-dark" if dark else "preview-light")
        preview.set_size_request(-1, 132)
        preview.set_margin_start(16); preview.set_margin_end(16)
        preview.set_margin_bottom(16)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        bar.get_style_context().add_class(
            "preview-bar-dark" if dark else "preview-bar-light")
        bar.set_size_request(-1, 22)
        for _ in range(3):
            dot = Gtk.Box()
            dot.get_style_context().add_class("preview-dot")
            dot.set_size_request(7, 7)
            dot.set_valign(Gtk.Align.CENTER)
            bar.pack_start(dot, False, False, 0)
        bar.set_margin_bottom(10)
        preview.pack_start(bar, False, False, 0)

        for width in (150, 110, 132):
            line = Gtk.Box()
            line.get_style_context().add_class(
                "preview-line-dark" if dark else "preview-line-light")
            line.set_size_request(width, 8)
            line.set_margin_start(12)
            line.set_margin_bottom(9)
            preview.pack_start(line, False, False, 0)

        chip = Gtk.Box()
        chip.get_style_context().add_class("preview-chip")
        chip.set_size_request(64, 14)
        chip.set_margin_start(12)
        preview.pack_start(chip, False, False, 0)

        frame.pack_start(preview, False, False, 0)
        return {"event": event, "frame": frame}

    def _lang_card(self, code, name, sub_text):
        event = Gtk.EventBox()
        event.connect("button-press-event", self._on_lang_pick, code)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        frame.get_style_context().add_class("pick-card")
        event.add(frame)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        inner.set_margin_top(16); inner.set_margin_bottom(16)
        label = Gtk.Label(label=name)
        label.get_style_context().add_class("pick-title")
        inner.pack_start(label, False, False, 0)
        sub = Gtk.Label(label=sub_text)
        sub.get_style_context().add_class("pick-sub")
        inner.pack_start(sub, False, False, 0)
        frame.pack_start(inner, True, True, 0)
        return {"event": event, "frame": frame}

    def _sync_selection(self):
        """Secili karta cerceve verir."""
        for key, card in getattr(self, "theme_cards", {}).items():
            ctx = card["frame"].get_style_context()
            if key == self.theme:
                ctx.add_class("pick-selected")
            else:
                ctx.remove_class("pick-selected")
        for code, card in getattr(self, "lang_cards", {}).items():
            ctx = card["frame"].get_style_context()
            if code == self.lang:
                ctx.add_class("pick-selected")
            else:
                ctx.remove_class("pick-selected")

    def _on_theme_pick(self, _widget, _event, key):
        if key == self.theme:
            self._masaustu_temasi()     # gtk tercihi baska yoldan degismis olabilir
            return True
        self.theme = key
        self.settings["theme"] = key
        save_settings(self.settings)
        self.apply_theme()
        self._masaustu_temasi()
        self.refresh()
        return True

    def _on_lang_pick(self, _widget, _event, code):
        if code == self.lang:
            return True
        self.lang = code
        self.settings["lang"] = code
        save_settings(self.settings)
        self.rebuild()
        return True

    # -- ortak sayfa iskeleti ve alt not -----------------------------------

    def _sayfa_iskeleti(self, page):
        """Ozel (appearance disindaki) secim sayfalari icin kaydirmali, ortalanmis iskelet + baslik blogu.
        (kaydirici, dikey_kutu) dondurur."""
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_shadow_type(Gtk.ShadowType.NONE)

        centerer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        centerer.set_halign(Gtk.Align.CENTER)
        scroller.add(centerer)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.set_border_width(32)
        outer.set_size_request(718, -1)
        centerer.pack_start(outer, False, False, 0)

        title = Gtk.Label(label=page["title"][self.lang])
        title.get_style_context().add_class("page-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_line_wrap(True)
        outer.pack_start(title, False, False, 0)

        rule = Gtk.Box()
        rule.get_style_context().add_class("title-rule")
        rule.set_size_request(54, 3)
        rule.set_halign(Gtk.Align.CENTER)
        rule.set_margin_top(11)
        outer.pack_start(rule, False, False, 0)

        subtitle = Gtk.Label(label=page["subtitle"][self.lang])
        subtitle.get_style_context().add_class("page-subtitle")
        subtitle.set_justify(Gtk.Justification.CENTER)
        subtitle.set_line_wrap(True)
        subtitle.set_margin_top(13)
        outer.pack_start(subtitle, False, False, 0)
        return scroller, outer

    def _alt_not(self, outer, metin):
        note = Gtk.Label(label=metin, xalign=0.0)
        note.get_style_context().add_class("body-text")
        note.set_line_wrap(True)
        note.set_justify(Gtk.Justification.CENTER)
        note.set_halign(Gtk.Align.CENTER)
        inner = Gtk.Box()
        inner.set_margin_top(14); inner.set_margin_bottom(14)
        inner.set_margin_start(20); inner.set_margin_end(20)
        inner.pack_start(note, True, True, 0)
        note_box = Gtk.Box()
        note_box.get_style_context().add_class("note-box")
        note_box.set_margin_top(28)
        note_box.set_halign(Gtk.Align.CENTER)
        note_box.set_size_request(self.CARD_WIDTH, -1)
        note_box.pack_start(inner, True, True, 0)
        outer.pack_start(note_box, False, False, 0)

    # -- kisisellestirme sayfasi (Kisisellestir / --ayarlar) ----------------

    def _segment(self, secenekler, secili, degisti):
        """Yan yana, birbirini dislayan secim dugmeleri. secenekler: [(deger, metin)]."""
        kutu = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        dugmeler = {}
        kilit = {"acik": False}

        def tikla(dugme, deger):
            if kilit["acik"]:
                return
            kilit["acik"] = True
            for v, b in dugmeler.items():
                b.set_active(v == deger)
            kilit["acik"] = False
            degisti(deger)

        def acildi(dugme, deger):
            if kilit["acik"]:
                return
            if dugme.get_active():
                tikla(dugme, deger)
            else:                           # etkin dugmeye yeniden tiklandi: secim kalkmasin
                kilit["acik"] = True
                dugme.set_active(True)
                kilit["acik"] = False

        for deger, metin in secenekler:
            b = Gtk.ToggleButton(label=metin)
            b.get_style_context().add_class("secim")
            b.set_active(deger == secili)
            b.connect("toggled", acildi, deger)
            b.connect("realize", self._el_isaretci_yap)
            dugmeler[deger] = b
            kutu.pack_start(b, False, False, 0)
        return kutu

    def _ayar_satiri(self, baslik, alt, kontrol):
        kutu = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        kutu.set_margin_top(11)
        kutu.set_margin_bottom(11)
        sol = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t = Gtk.Label(label=baslik, xalign=0.0)
        t.get_style_context().add_class("pick-title")
        t.set_line_wrap(True)
        sol.pack_start(t, False, False, 0)
        if alt:
            a = Gtk.Label(label=alt, xalign=0.0)
            a.get_style_context().add_class("pick-sub")
            a.set_line_wrap(True)
            a.set_max_width_chars(40)
            sol.pack_start(a, False, False, 0)
        kutu.pack_start(sol, True, True, 0)
        kontrol.set_valign(Gtk.Align.CENTER)
        kutu.pack_end(kontrol, False, False, 0)
        return kutu

    def _ayar_grubu(self, outer, baslik, satirlar):
        """Baslik + kart (satirlar arasi ince ayirac) ekler."""
        b = Gtk.Label(label=baslik, xalign=0.0)
        b.get_style_context().add_class("settings-heading")
        b.set_margin_bottom(8)
        b.set_margin_start(4)
        baslik_kutusu = Gtk.Box()
        baslik_kutusu.set_margin_top(26)
        baslik_kutusu.set_size_request(self.CARD_WIDTH, -1)      # kartla ayni sol kenara hizali
        baslik_kutusu.set_halign(Gtk.Align.CENTER)
        baslik_kutusu.pack_start(b, True, True, 0)
        outer.pack_start(baslik_kutusu, False, False, 0)
        ic = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for i, satir in enumerate(satirlar):
            if i:
                ayirac = Gtk.Box()
                ayirac.get_style_context().add_class("row-sep")
                ayirac.set_size_request(-1, 1)
                ic.pack_start(ayirac, False, False, 0)
            ic.pack_start(satir, False, False, 0)
        kart = self.card(ic)
        kart.set_halign(Gtk.Align.CENTER)
        outer.pack_start(kart, False, False, 0)

    def build_personalize_page(self, page):
        """Panel, saat, masaustu ve yazi boyutu secenekleri. Secimler 'Simdi uygula'da, 'Bitir'de ya da
        pencere kapanirken kullanici dosyalarina yazilir; yazi boyutu bu pencerede hemen onizlenir."""
        scroller, outer = self._sayfa_iskeleti(page)
        L = self.lang
        self.kisisel_widgetlar = {}
        k = self.kisisel

        def anahtarli_segment(ad, secenekler):
            return self._segment([(v, UI[m][L]) for v, m in secenekler], k.get(ad),
                                 lambda deger, ad=ad: self._kisisel_degis(ad, deger))

        def anahtarli_anahtar(ad, program=None):
            sw = Gtk.Switch()
            sw.set_active(bool(k.get(ad)))
            sw.connect("notify::active", lambda w, _p, ad=ad: self._kisisel_degis(ad, w.get_active()))
            self.kisisel_widgetlar[ad] = sw
            if program and not program_var(program):
                sw.set_sensitive(False)          # program kurulu degil: secim islevsiz olurdu
            return sw

        def tepsi_satiri(ad, baslik, alt):
            program = TEPSI_PROGRAMLARI[ad]
            if not program_var(program):
                alt = "%s %s" % (UI[alt][L], UI["ks_kurulu_degil"][L])
            else:
                alt = UI[alt][L]
            return self._ayar_satiri(UI[baslik][L], alt, anahtarli_anahtar(ad, program))

        def tepsi_notu():
            lb = Gtk.Label(label=UI["ks_tepsi_not"][L], xalign=0.0)
            lb.get_style_context().add_class("pick-sub")
            lb.set_line_wrap(True)
            lb.set_margin_top(11)
            lb.set_margin_bottom(11)
            return lb

        # Panel yazi tipi: acilir liste (kurulu aileler) + boyut
        yazi_kutu = Gtk.ComboBoxText()
        for _gorunen, aile in kurulu_panel_yazilari():
            yazi_kutu.append(aile, _gorunen)
        if not yazi_kutu.set_active_id(k.get("panel_yazi")):
            yazi_kutu.set_active_id(KISISEL_VARSAYILAN["panel_yazi"])
        yazi_kutu.connect("changed", lambda w: w.get_active_id() and
                          self._kisisel_degis("panel_yazi", w.get_active_id()))
        self.kisisel_widgetlar["panel_yazi"] = yazi_kutu
        boyut_secim = self._segment([(b, str(b)) for b in PANEL_BOYUTLARI], k.get("panel_boyut"),
                                    lambda deger: self._kisisel_degis("panel_boyut", deger))

        # --- Calisma modu (Hafif / Konfor): hemen uygulanir, "uygula" beklemez ---
        mod_blogu = self.build_mod_blogu(kart=False)
        if mod_blogu is not None:
            self._ayar_grubu(outer, UI["ks_grup_mod"][L], [mod_blogu])
        # --- Gorev cubugu ---
        self._ayar_grubu(outer, UI["ks_grup_panel"][L], [
            self._ayar_satiri(UI["ks_panel_konum"][L], UI["ks_panel_konum_alt"][L],
                              anahtarli_segment("panel_ust", [(False, "ks_alt"), (True, "ks_ust")])),
            self._ayar_satiri(UI["ks_gizle"][L], UI["ks_gizle_alt"][L], anahtarli_anahtar("panel_gizle")),
            self._ayar_satiri(UI["ks_saat"][L], UI["ks_saat_alt"][L],
                              anahtarli_segment("saat", [("gun", "ks_saat_gun"), ("24", "ks_saat_24"), ("saniye", "ks_saat_sn"),
                                                         ("tarih", "ks_saat_tarih")])),
            self._ayar_satiri(UI["ks_panel_yazi"][L], UI["ks_panel_yazi_alt"][L], yazi_kutu),
            self._ayar_satiri(UI["ks_panel_boyut"][L], None, boyut_secim),
            self._ayar_satiri(UI["ks_calisma"][L], UI["ks_calisma_alt"][L],
                              anahtarli_anahtar("calisma_alanlari")),
            self._ayar_satiri(UI["ks_masaustu_dugme"][L], UI["ks_masaustu_dugme_alt"][L],
                              anahtarli_anahtar("panel_masaustu_dugme")),
            self._ayar_satiri(UI["ks_pencere_listesi"][L], UI["ks_pencere_listesi_alt"][L],
                              anahtarli_anahtar("panel_pencere_listesi")),
        ])
        # --- Panel gostergeleri (IceWM yerlesik; ayri surec yok) ---
        self._ayar_grubu(outer, UI["ks_grup_gosterge"][L], [
            self._ayar_satiri(UI["ks_cpu"][L], UI["ks_cpu_alt"][L], anahtarli_anahtar("panel_cpu")),
            self._ayar_satiri(UI["ks_bellek"][L], None, anahtarli_anahtar("panel_bellek")),
            self._ayar_satiri(UI["ks_ag_grafik"][L], UI["ks_ag_grafik_alt"][L], anahtarli_anahtar("panel_ag_grafik")),
            self._ayar_satiri(UI["ks_pil"][L], UI["ks_pil_alt"][L], anahtarli_anahtar("panel_pil")),
        ])
        # --- Tepsi simgeleri (ayri programlar; bellek bedeli alt yazida) ---
        self._ayar_grubu(outer, UI["ks_grup_tepsi"][L], [
            tepsi_satiri("tepsi_ses", "ks_ses", "ks_ses_alt"),
            tepsi_satiri("tepsi_bt", "ks_bt", "ks_bt_alt"),
            tepsi_satiri("tepsi_bt_yok", "ks_bt_yok", "ks_bt_yok_alt"),
            tepsi_satiri("tepsi_ag", "ks_ag", "ks_ag_alt"),
            tepsi_notu(),
        ])
        # --- Performans: kompozitor (picom) ---
        kompozitor_alt = UI["ks_kompozitor_alt"][L]
        if not program_var("picom"):
            kompozitor_alt += " " + UI["ks_kurulu_degil"][L]
        grafik_secim = self._segment([("otomatik", UI["ks_grafik_oto"][L]), ("gpu", UI["ks_grafik_gpu"][L]),
                                      ("cpu", UI["ks_grafik_cpu"][L])], grafik_secimi_oku(),
                                     lambda deger: grafik_secimini_yaz(deger))
        self._ayar_grubu(outer, UI["ks_grup_performans"][L], [
            self._ayar_satiri(UI["ks_kompozitor"][L], kompozitor_alt, anahtarli_anahtar("kompozitor", "picom")),
            self._ayar_satiri(UI["ks_grafik"][L], UI["ks_grafik_alt"][L], grafik_secim),
        ])
        # --- Masaustu ---
        self._ayar_grubu(outer, UI["ks_grup_masaustu"][L], [
            self._ayar_satiri(UI["ks_masaustu"][L], UI["ks_masaustu_alt"][L],
                              anahtarli_anahtar("masaustu_acik")),
            self._ayar_satiri(UI["ks_dosyalar"][L], UI["ks_dosyalar_alt"][L],
                              anahtarli_anahtar("masaustu_dosyalar")),
            self._ayar_satiri(UI["ks_cop"][L], None, anahtarli_anahtar("masaustu_cop")),
            self._ayar_satiri(UI["ks_surucu"][L], UI["ks_surucu_alt"][L],
                              anahtarli_anahtar("masaustu_surucu")),
        ])
        # --- Widget'lar ---
        wbtn = Gtk.Button(label=UI["ks_widget_ac"][L])
        wbtn.set_valign(Gtk.Align.CENTER)
        wbtn.connect("clicked", lambda *_: self._widget_magazasi())
        self._ayar_grubu(outer, UI["ks_grup_widget"][L], [
            self._ayar_satiri(UI["ks_widget"][L], UI["ks_widget_alt"][L], wbtn),
        ])
        # --- Yazi ---
        self._ayar_grubu(outer, UI["ks_grup_yazi"][L], [
            self._ayar_satiri(UI["ks_yazi"][L], UI["ks_yazi_alt"][L],
                              anahtarli_segment("yazi_buyuk", [(False, "ks_yazi_normal"),
                                                               (True, "ks_yazi_buyuk")])),
        ])

        # --- uygula dugmesi + durum ---
        alt = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        alt.set_halign(Gtk.Align.CENTER)
        alt.set_margin_top(22)
        self.kisisel_uygula_btn = Gtk.Button(label=UI["ks_simdi_uygula"][L])
        self.kisisel_uygula_btn.get_style_context().add_class("suggested-action")
        self.kisisel_uygula_btn.connect("clicked", self._on_kisisel_uygula)
        alt.pack_start(self.kisisel_uygula_btn, False, False, 0)
        self.kisisel_durum = Gtk.Label(label="", xalign=0.0)
        self.kisisel_durum.get_style_context().add_class("pick-sub")
        alt.pack_start(self.kisisel_durum, False, False, 0)
        outer.pack_start(alt, False, False, 0)

        self._alt_not(outer, UI["ks_not"][L])
        self._kisisel_duyarlilik()
        self._kisisel_durum_yaz()
        return scroller

    # -- Hafif Mod / Konfor Modu -----------------------------------------
    @staticmethod
    def _servisler():
        """ortak/carotos_servisler.py (yoksa None: mod blogu gosterilmez)."""
        try:
            import carotos_servisler as servisler
            return servisler
        except Exception as exc:  # noqa: BLE001
            print("carotos-welcome: servisler yuklenemedi:", exc, file=sys.stderr)
            return None

    @staticmethod
    def _toplam_ram():
        try:
            with open("/proc/meminfo", encoding="ascii") as f:
                kb = int(f.readline().split()[1])
            return "%.0f GB" % (kb / 1048576.0) if kb > 3 * 1048576 else "%d MB" % (kb // 1024)
        except (OSError, ValueError, IndexError):
            return "?"

    def build_mod_blogu(self, kart=True):
        """Konfor Modu karti: gerekce, yaklasik RAM bedeli, buyuk 'Konfor Modu'nu ac' dugmesi; Konfor'dayken
        'Hafif Mod'a don'. Secim HEMEN uygulanir (oturum yeniden baslamaz). kart=False: Kisisellestir
        sayfasindaki ayar grubunun icine konan cercevesiz surum."""
        sv = self._servisler()
        if sv is None:
            return None
        L = self.lang
        ic = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        if kart:
            ic.get_style_context().add_class("action-card")
            ic.set_halign(Gtk.Align.CENTER)
            ic.set_size_request(self.CARD_WIDTH, -1)
        else:
            ic.set_margin_top(11)
            ic.set_margin_bottom(11)
        ust = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        baslik = Gtk.Label(label=UI["mod_baslik"][L], xalign=0.0)
        baslik.get_style_context().add_class("action-title" if kart else "pick-title")
        ust.pack_start(baslik, False, False, 0)
        durum = Gtk.Label(xalign=1.0)
        durum.get_style_context().add_class("pick-sub")
        ust.pack_end(durum, False, False, 0)
        ic.pack_start(ust, False, False, 0)
        for anahtar in ("mod_gerekce", "mod_icerik", "mod_not"):
            m = UI[anahtar][L]
            if anahtar == "mod_icerik":
                m = m.format(n=sv.konfor_ram(), ram=self._toplam_ram())
            e = Gtk.Label(label=m, xalign=0.0)
            e.set_line_wrap(True)
            e.set_max_width_chars(62)
            e.get_style_context().add_class("action-sub" if (kart and anahtar == "mod_gerekce") else "pick-sub")
            ic.pack_start(e, False, False, 0)
        satir = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        satir.set_margin_top(4)
        dugme = Gtk.Button()
        dugme.connect("realize", self._el_isaretci_yap)
        satir.pack_start(dugme, False, False, 0)
        servis = Gtk.LinkButton(uri="", label=UI["mod_servisler"][L])
        servis.connect("activate-link", lambda *_: self._servis_magazasi() or True)
        satir.pack_end(servis, False, False, 0)
        ic.pack_start(satir, False, False, 0)

        def guncelle():
            konfor = sv.mod_oku() == "konfor"
            durum.set_text(UI["mod_su_an_konfor" if konfor else "mod_su_an_hafif"][self.lang])
            dugme.set_label(UI["mod_hafif_don" if konfor else ("mod_ac" if kart else "mod_ac_kisa")][self.lang])
            ctx = dugme.get_style_context()
            if konfor:
                ctx.remove_class("suggested-action")
                ctx.remove_class("mod-dugme")
            else:
                ctx.add_class("suggested-action")
                ctx.add_class("mod-dugme")
            dugme._mod = "hafif" if konfor else "konfor"
        dugme.connect("clicked", lambda d: self._mod_sec(d._mod))
        if not hasattr(self, "_mod_guncelleyiciler"):
            self._mod_guncelleyiciler = []
        self._mod_guncelleyiciler.append(guncelle)
        ic.connect("destroy", lambda *_: guncelle in self._mod_guncelleyiciler and
                   self._mod_guncelleyiciler.remove(guncelle))
        guncelle()
        return ic

    def _mod_sec(self, mod):
        """Modu hemen uygular; Kisisellestir sayfasinin bekleyen durumunu da esler (Bitir geri almasin)."""
        sv = self._servisler()
        if sv is None:
            return
        try:
            sv.mod_uygula(mod)
        except Exception as exc:  # noqa: BLE001
            print("carotos-welcome: mod uygulanamadi:", exc, file=sys.stderr)
        try:
            gercek = read_kisisellestirme()
        except Exception:  # noqa: BLE001
            gercek = {}
        for ad in ("masaustu_acik", "kompozitor", "tepsi_ses", "tepsi_bt", "tepsi_ag"):
            if ad in gercek:
                self.kisisel[ad] = gercek[ad]
                self._kisisel_ilk[ad] = gercek[ad]
                w = self.kisisel_widgetlar.get(ad)
                if isinstance(w, Gtk.Switch) and w.get_active() != gercek[ad]:
                    w.set_active(gercek[ad])         # _kisisel_degis esit degerde hicbir sey yapmaz
        self._kisisel_duyarlilik()
        for g in list(getattr(self, "_mod_guncelleyiciler", [])):
            g()

    def _servis_magazasi(self):
        """Magaza'yi Servisler sekmesinde acar."""
        import subprocess
        try:
            subprocess.Popen([sys.executable, "-I", "/opt/carotos/magaza/carotos-magaza.py", "--servis"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            pass

    def _widget_magazasi(self):
        """Magaza'yi Widget'lar sekmesinde acar."""
        import subprocess
        try:
            subprocess.Popen([sys.executable, "-I", "/opt/carotos/magaza/carotos-magaza.py", "--widget"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            pass

    def _kisisel_degis(self, ad, deger):
        if self.kisisel.get(ad) == deger:
            return
        self.kisisel[ad] = deger
        if ad == "kompozitor":
            # Hemen uygulanir (bayrak + picom ac/kapat); "uygulanmamis degisiklik" sayilmaz.
            apply_kompozitor_bayragi(deger)
            kompozitoru_esle(deger)
            self._kisisel_ilk["kompozitor"] = deger
        if ad == "yazi_buyuk":
            self._yazi_onizle(deger)
        if ad == "masaustu_acik":
            self._kisisel_duyarlilik()
        self._kisisel_durum_yaz()

    def _yazi_onizle(self, buyuk):
        """Yazi boyutunu bu pencerede hemen gosterir (sisteme yazma 'uygula'da)."""
        ayar = Gtk.Settings.get_default()
        if ayar is not None:
            ayar.set_property("gtk-font-name", "%s %d" % (GTK_YAZI_AILESI, GTK_YAZI_BOYUTU[bool(buyuk)]))

    def _kisisel_duyarlilik(self):
        """Masaustu kapaliysa simge secenekleri anlamsizdir: pasif yapilir."""
        acik = bool(self.kisisel.get("masaustu_acik"))
        for ad in ("masaustu_dosyalar", "masaustu_cop", "masaustu_surucu"):
            w = self.kisisel_widgetlar.get(ad)
            if w is not None:
                w.set_sensitive(acik)

    def _kisisel_durum_yaz(self):
        etiket = getattr(self, "kisisel_durum", None)
        if etiket is None:
            return
        bekliyor = self.kisisel != self._kisisel_ilk
        etiket.set_text(UI["ks_bekliyor" if bekliyor else "ks_uygulandi"][self.lang])

    def _on_kisisel_uygula(self, _btn):
        try:
            self.apply_choices()
        except Exception as exc:
            print("carotos-welcome: secimler uygulanirken hata:", exc, file=sys.stderr)
        self._kisisel_durum_yaz()

    # -- pencere temasi sayfasi (IceWM) ------------------------------------

    def build_wmtheme_page(self, page):
        """Kurulu IceWM temalarini kartlar olarak listeler. Secim ANINDA
        uygulanmaz; sihirbazin sonundaki 'Bitir' dugmesinde uygulanir."""
        scroller, outer = self._sayfa_iskeleti(page)
        self.wm_cards = {}
        temalar = installed_wm_themes()

        if not temalar:                    # normalde sayfa hic gosterilmez (bkz. main/WelcomeWindow.__init__)
            bos = Gtk.Label(label=UI["wm_none"][self.lang])
            bos.get_style_context().add_class("page-subtitle")
            bos.set_line_wrap(True)
            bos.set_justify(Gtk.Justification.CENTER)
            bos.set_margin_top(40)
            outer.pack_start(bos, False, False, 0)
            return scroller

        grid = Gtk.Grid()
        grid.set_column_spacing(16)
        grid.set_row_spacing(16)
        grid.set_column_homogeneous(True)
        grid.set_halign(Gtk.Align.CENTER)
        grid.set_margin_top(26)
        outer.pack_start(grid, False, False, 0)

        for i, (rel, ad, aciklama) in enumerate(temalar):
            card = self._wm_card(rel, ad, aciklama[self.lang])
            self.wm_cards[rel] = card
            grid.attach(card["event"], i % 3, i // 3, 1, 1)

        self._alt_not(outer, UI["wm_note"][self.lang])
        self._sync_wm_selection()
        return scroller

    def _wm_card(self, rel, name, sub_text):
        event = Gtk.EventBox()
        event.connect("button-press-event", self._on_wm_pick, rel)
        event.connect("realize", self._el_isaretci_yap)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        frame.get_style_context().add_class("pick-card")
        event.add(frame)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        inner.set_margin_top(18); inner.set_margin_bottom(18)
        inner.set_margin_start(8); inner.set_margin_end(8)
        label = Gtk.Label(label=name)
        label.get_style_context().add_class("pick-title")
        inner.pack_start(label, False, False, 0)
        sub = Gtk.Label(label=sub_text)
        sub.set_line_wrap(True)
        sub.set_justify(Gtk.Justification.CENTER)
        sub.get_style_context().add_class("pick-sub")
        inner.pack_start(sub, False, False, 0)
        frame.pack_start(inner, True, True, 0)
        return {"event": event, "frame": frame}

    def _sync_wm_selection(self):
        for rel, card in self.wm_cards.items():
            ctx = card["frame"].get_style_context()
            if rel == self.wm_theme:
                ctx.add_class("pick-selected")
            else:
                ctx.remove_class("pick-selected")

    def _on_wm_pick(self, _widget, _event, rel):
        if rel == self.wm_theme:
            return True
        self.wm_theme = rel
        self.settings["wm_theme"] = rel
        save_settings(self.settings)
        self._sync_wm_selection()
        return True

    # -- masaustu arka plani sayfasi ---------------------------------------

    def build_wallpaper_page(self, page):
        """Kurulu duvar kagitlarini kucuk onizlemelerle ve duz renkleri listeler. Secim
        ANINDA uygulanmaz; sihirbazin sonundaki 'Bitir' dugmesinde uygulanir.
        Onizlemeler yalnizca bu sayfa gosterilirken bellekte tutulur."""
        scroller, outer = self._sayfa_iskeleti(page)
        wallpapers = list_wallpapers()

        # Varsayilan secim: kayitli/gecerli secim yoksa DEFAULT_WALLPAPER, o da yoksa
        # listedeki ilk arka plan, o da yoksa ilk duz renk.
        if not self.wallpaper or (not wp_is_color(self.wallpaper)
                                  and not os.path.isfile(self.wallpaper)):
            if wallpapers:
                self.wallpaper = next(
                    (p for ad, p in wallpapers
                     if ad.lower().startswith(DEFAULT_WALLPAPER)),
                    wallpapers[0][1])
            else:
                self.wallpaper = WP_COLOR_PREFIX + WP_COLORS[0][0]

        self.wp_cards = {}

        if wallpapers:
            grid = Gtk.Grid()
            grid.set_column_spacing(16)
            grid.set_row_spacing(16)
            grid.set_column_homogeneous(True)
            grid.set_halign(Gtk.Align.CENTER)
            grid.set_margin_top(26)
            outer.pack_start(grid, False, False, 0)
            for i, (ad, path) in enumerate(wallpapers):
                card = self._wallpaper_card(ad, path)
                self.wp_cards[path] = card
                grid.attach(card["event"], i % 3, i // 3, 1, 1)

        renk_baslik = Gtk.Label(label=UI["wp_colors_heading"][self.lang], xalign=0.0)
        renk_baslik.get_style_context().add_class("section-title")
        renk_baslik.set_margin_top(32 if wallpapers else 26)
        outer.pack_start(renk_baslik, False, False, 0)

        cgrid = Gtk.Grid()
        cgrid.set_column_spacing(16)
        cgrid.set_row_spacing(14)
        cgrid.set_column_homogeneous(True)
        cgrid.set_halign(Gtk.Align.CENTER)
        cgrid.set_margin_top(14)
        outer.pack_start(cgrid, False, False, 0)
        for i, (hexv, adlar) in enumerate(WP_COLORS):
            secim = WP_COLOR_PREFIX + hexv
            kart = self._wallpaper_card(adlar[self.lang], secim)
            self.wp_cards[secim] = kart
            cgrid.attach(kart["event"], i % 3, i // 3, 1, 1)

        self._alt_not(outer, UI["wp_note"][self.lang])
        self._sync_wallpaper_selection()
        return scroller

    def _wallpaper_card(self, name, path):
        event = Gtk.EventBox()
        event.connect("button-press-event", self._on_wallpaper_pick, path)
        event.connect("realize", self._el_isaretci_yap)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        frame.get_style_context().add_class("pick-card")
        # Ic bosluk: onizleme gorseli kartin yuvarlak kenarina yapismasin,
        # kosesinden tasmasin.
        frame.get_style_context().add_class("pad-xs")
        event.add(frame)

        if wp_is_color(path):
            img = Gtk.Box()                       # resim yok: yalnizca renkli kutu (bellek yemez)
            img.set_size_request(188, 64)
            img.get_style_context().add_class("wp-color-" + path[len(WP_COLOR_PREFIX):])
        else:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 188, 106, False)
                img = Gtk.Image.new_from_pixbuf(pb)
            except GLib.Error:
                img = Gtk.Image.new_from_icon_name("image-x-generic",
                                                   Gtk.IconSize.DIALOG)
                img.set_pixel_size(88)
        img.get_style_context().add_class("wp-thumb")
        img.set_halign(Gtk.Align.CENTER)
        img.set_valign(Gtk.Align.CENTER)
        frame.pack_start(img, False, False, 0)

        if wp_is_color(path):
            etiket = Gtk.Label(label=name)
            etiket.get_style_context().add_class("pick-sub")
            etiket.set_margin_top(6)
            frame.pack_start(etiket, False, False, 0)

        return {"event": event, "frame": frame}

    def _sync_wallpaper_selection(self):
        for path, card in self.wp_cards.items():
            ctx = card["frame"].get_style_context()
            if path == self.wallpaper:
                ctx.add_class("pick-selected")
            else:
                ctx.remove_class("pick-selected")

    def _on_wallpaper_pick(self, _widget, _event, path):
        if path == self.wallpaper:
            return True
        self.wallpaper = path
        self.settings["wallpaper"] = path
        save_settings(self.settings)
        self._sync_wallpaper_selection()
        return True

    def _on_link(self, _label, uri):
        """Baglantiyi tarayicida acar; tarayici yoksa adresi panoya kopyalar
        ve bunu kullaniciya soyler (sessizce hicbir sey yapmayan baglanti
        birakilmaz)."""
        if open_url(uri):
            return True
        try:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(uri, -1)
        except Exception:
            pass
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text=UI["link_nobrowser"][self.lang])
        dialog.format_secondary_text(uri + "\n\n" + UI["link_nobrowser2"][self.lang])
        dialog.run()
        dialog.destroy()
        return True

    def build_standard_page(self, page):
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_shadow_type(Gtk.ShadowType.NONE)

        # Icerik sabit genislikte ortalanir; genis ekranda satirlar
        # okunamayacak kadar uzamaz.
        centerer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        centerer.set_halign(Gtk.Align.CENTER)
        scroller.add(centerer)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.set_border_width(32)
        outer.set_size_request(718, -1)
        if page.get("hero"):
            outer.set_valign(Gtk.Align.CENTER)
        centerer.pack_start(outer, False, False, 0)

        # --- baslik blogu (her sayfada ortali) ---
        if page.get("hero"):
            logo = find_logo()
            if logo:
                try:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(logo, 104, 104, True)
                    img = Gtk.Image.new_from_pixbuf(pb)
                    img.set_halign(Gtk.Align.CENTER)
                    outer.pack_start(img, False, False, 10)
                except GLib.Error:
                    pass

        title = Gtk.Label(label=page["title"][self.lang])
        title.get_style_context().add_class("page-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_line_wrap(True)
        title.set_halign(Gtk.Align.CENTER)
        outer.pack_start(title, False, False, 0)

        rule = Gtk.Box()
        rule.get_style_context().add_class("title-rule")
        rule.set_size_request(46, 3)
        rule.set_halign(Gtk.Align.CENTER)
        outer.pack_start(rule, False, False, 12)

        subtitle = Gtk.Label(label=page["subtitle"][self.lang])
        subtitle.get_style_context().add_class("page-subtitle")
        subtitle.set_justify(Gtk.Justification.CENTER)
        subtitle.set_line_wrap(True)
        subtitle.set_max_width_chars(64)
        subtitle.set_halign(Gtk.Align.CENTER)
        outer.pack_start(subtitle, False, False, 0)

        # --- govde ---
        # Metin kartlari, baslik hizasindan biraz iceride dursun diye govdeye
        # yan bosluk verilir (adalarin sag/sol gap'i).
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        body.set_margin_top(24)
        outer.pack_start(body, False, False, 0)

        if page.get("image"):
            body.pack_start(self.build_image(page["image"]), False, False, 0)

        for kind, payload in page["body"]:
            widget = self.build_block(kind, payload)
            if widget is not None:
                body.pack_start(widget, False, False, 0)

        return scroller

    # Metin kartlarinin sabit genisligi. Sutundan dar olmasi, kartlarin iki
    # yaninda belirgin bir bosluk (ada gap'i) birakir.
    CARD_WIDTH = 600

    @classmethod
    def card(cls, child, style="card"):
        """Icerigi hafif acik zeminli, sabit genislikte ortalanmis bir kutuya
        yerlestirir (iki yaninda bosluk kalir)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.get_style_context().add_class(style)
        box.get_style_context().add_class("pad")
        box.set_halign(Gtk.Align.CENTER)
        box.set_size_request(cls.CARD_WIDTH, -1)
        box.pack_start(child, True, True, 0)
        return box

    def build_image(self, filename):
        path = os.path.join(IMG_DIR, filename)
        frame = Gtk.Frame()
        frame.get_style_context().add_class("shot-frame")
        frame.set_halign(Gtk.Align.CENTER)
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 678, 440, True)
            frame.add(Gtk.Image.new_from_pixbuf(pb))
        except GLib.Error:
            placeholder = Gtk.Label(label=UI["image_missing"][self.lang])
            placeholder.get_style_context().add_class("page-subtitle")
            placeholder.set_size_request(678, 175)
            frame.add(placeholder)
        return frame

    def build_hub_block(self):
        """Konu kartlari (iki sutun). Karta tiklayinca konu acilir; bitirilen konunun karti ✓ alir."""
        self.hub_kartlari = {}
        izgara = Gtk.Grid()
        izgara.set_column_spacing(14)
        izgara.set_row_spacing(14)
        izgara.set_halign(Gtk.Align.CENTER)
        for n, konu in enumerate(KONULAR):
            kart = Gtk.EventBox()
            kart.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            kart.connect("button-press-event", self._on_konu_tikla, konu["id"])
            kart.connect("realize", self._el_isaretci_yap)
            ic = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            ic.get_style_context().add_class("konu-kart")
            ic.get_style_context().add_class("pad")
            ic.set_size_request(292, 124)
            baslik = Gtk.Label(xalign=0.0)
            baslik.set_markup("<b>%s</b>" % GLib.markup_escape_text(dil.metin(konu["baslik"], self.lang)))
            baslik.set_line_wrap(True)
            ic.pack_start(baslik, False, False, 0)
            aciklama = Gtk.Label(label=dil.metin(konu["aciklama"], self.lang), xalign=0.0)
            aciklama.set_line_wrap(True)
            aciklama.set_max_width_chars(36)
            aciklama.get_style_context().add_class("body-text")
            ic.pack_start(aciklama, True, True, 0)
            alt = Gtk.Label(xalign=0.0)
            alt.get_style_context().add_class("page-subtitle")
            ic.pack_end(alt, False, False, 0)
            kart.add(ic)
            izgara.attach(kart, n % 2, n // 2, 1, 1)
            self.hub_kartlari[konu["id"]] = (alt, len(konu["sayfalar"]), ic)
        self._hub_guncelle()
        return izgara

    def _hub_guncelle(self):
        for kimlik, (alt, sayfa_sayisi, kart) in self.hub_kartlari.items():
            metin = dil.T(UI["topic_pages"], self.lang, n=sayfa_sayisi)
            ctx = alt.get_style_context()
            if kimlik in self.gezinme.bitenler:
                alt.set_text("\u2713 " + metin)
                ctx.add_class("konu-bitti")
                kart.get_style_context().add_class("konu-kart-bitti")
            else:
                alt.set_text(metin)
                ctx.remove_class("konu-bitti")
                kart.get_style_context().remove_class("konu-kart-bitti")

    def _on_konu_tikla(self, _widget, _event, kimlik):
        if self.gezinme.konuyu_ac(kimlik):
            self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
            self.refresh()
        return True

    def build_block(self, kind, payload):
        if kind == "hub":
            return self.build_hub_block()
        if kind == "konfor":
            return self.build_mod_blogu()
        if kind == "p":
            label = Gtk.Label(label=payload[self.lang], xalign=0.0)
            label.set_line_wrap(True)
            label.set_max_width_chars(58)
            label.get_style_context().add_class("body-text")
            return self.card(label)

        if kind == "note":
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            mark = Gtk.Label(label="!", xalign=0.5)
            mark.get_style_context().add_class("note-mark")
            mark.set_valign(Gtk.Align.START)
            inner.pack_start(mark, False, False, 0)
            label = Gtk.Label(label=payload[self.lang], xalign=0.0)
            label.set_line_wrap(True)
            label.set_max_width_chars(54)
            label.get_style_context().add_class("note-text")
            inner.pack_start(label, True, True, 0)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            box.get_style_context().add_class("note-box")
            box.get_style_context().add_class("pad-sm")
            box.set_halign(Gtk.Align.CENTER)
            box.set_size_request(self.CARD_WIDTH, -1)
            box.pack_start(inner, True, True, 0)
            return box

        if kind == "code":
            label = Gtk.Label(label=payload, xalign=0.0)
            label.set_selectable(True)
            label.set_line_wrap(True)                 # uzun komutlar kutudan tasmasin
            label.set_line_wrap_mode(Pango.WrapMode.CHAR)
            label.set_max_width_chars(64)             # yoksa dogal genislik tum satir olur, kaydirma calismaz
            label.get_style_context().add_class("code-text")
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            box.get_style_context().add_class("code-box")
            box.get_style_context().add_class("pad-sm")
            box.set_halign(Gtk.Align.CENTER)
            box.set_size_request(self.CARD_WIDTH, -1)
            box.pack_start(label, True, True, 0)
            return box

        if kind == "bullets":
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
            for item in payload:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
                marker = Gtk.Label(label="\u25b8", xalign=0.5)
                marker.get_style_context().add_class("bullet-marker")
                marker.set_valign(Gtk.Align.START)
                row.pack_start(marker, False, False, 0)
                text = Gtk.Label(label=item[self.lang], xalign=0.0)
                text.set_line_wrap(True)
                text.set_max_width_chars(54)
                text.get_style_context().add_class("body-text")
                row.pack_start(text, True, True, 0)
                inner.pack_start(row, False, False, 0)
            return self.card(inner)

        if kind == "pairs":
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            for row_index, (key, value) in enumerate(payload):
                if row_index:
                    sep = Gtk.Box()
                    sep.get_style_context().add_class("row-sep")
                    sep.set_size_request(-1, 1)
                    inner.pack_start(sep, False, False, 10)

                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
                key_label = Gtk.Label(label=key, xalign=0.0)
                key_label.get_style_context().add_class("pair-key")
                key_label.set_valign(Gtk.Align.START)
                key_label.set_size_request(132, -1)
                row.pack_start(key_label, False, False, 0)

                value_label = Gtk.Label(label=value[self.lang], xalign=0.0)
                value_label.set_line_wrap(True)
                value_label.set_max_width_chars(46)
                value_label.get_style_context().add_class("body-text")
                row.pack_start(value_label, True, True, 0)
                inner.pack_start(row, False, False, 0)
            return self.card(inner)

        if kind == "links":
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            for row_index, (text, url, value) in enumerate(payload):
                if row_index:
                    sep = Gtk.Box()
                    sep.get_style_context().add_class("row-sep")
                    sep.set_size_request(-1, 1)
                    inner.pack_start(sep, False, False, 10)

                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)

                link = Gtk.Label(xalign=0.0)
                link.set_markup(
                    f'<a href="{GLib.markup_escape_text(url)}">'
                    f'{GLib.markup_escape_text(text)}</a>')
                link.set_track_visited_links(False)
                link.connect("activate-link", self._on_link)   # tarayici yoksa adres panoya kopyalanir
                link.get_style_context().add_class("link-key")
                link.set_valign(Gtk.Align.START)
                link.set_size_request(140, -1)
                row.pack_start(link, False, False, 0)

                value_label = Gtk.Label(label=value[self.lang], xalign=0.0)
                value_label.set_line_wrap(True)
                value_label.set_max_width_chars(46)
                value_label.get_style_context().add_class("body-text")
                row.pack_start(value_label, True, True, 0)
                inner.pack_start(row, False, False, 0)
            return self.card(inner)

        if kind == "grid":
            # Iki sutunlu kart izgarasi (araclar sayfasi)
            grid = Gtk.Grid()
            grid.set_column_spacing(12)
            grid.set_row_spacing(12)
            grid.set_column_homogeneous(True)
            grid.set_halign(Gtk.Align.CENTER)
            grid.set_size_request(self.CARD_WIDTH, -1)
            for i, (key, value) in enumerate(payload):
                cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                cell.get_style_context().add_class("tile")
                cell.get_style_context().add_class("pad-sm")

                name = Gtk.Label(label=key, xalign=0.0)
                name.get_style_context().add_class("tile-title")
                cell.pack_start(name, False, False, 0)

                desc = Gtk.Label(label=value[self.lang], xalign=0.0)
                desc.set_line_wrap(True)
                desc.set_max_width_chars(32)
                desc.set_valign(Gtk.Align.START)
                desc.get_style_context().add_class("tile-text")
                cell.pack_start(desc, True, True, 0)

                grid.attach(cell, i % 2, i // 2, 1, 1)
            return grid

        if kind == "ufw_anahtar":
            return self.build_ufw_anahtar(payload)

        if kind == "action":
            baslik, alt_metin, komut = payload
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            title = Gtk.Label(label=baslik[self.lang], xalign=0.0)
            title.get_style_context().add_class("action-title")
            inner.pack_start(title, False, False, 0)
            sub = Gtk.Label(label=alt_metin[self.lang], xalign=0.0)
            sub.set_line_wrap(True)
            sub.set_max_width_chars(58)
            sub.get_style_context().add_class("action-sub")
            inner.pack_start(sub, False, False, 0)

            btn = Gtk.Button()
            btn.get_style_context().add_class("action-card")
            btn.add(inner)
            btn.set_halign(Gtk.Align.CENTER)
            btn.set_size_request(self.CARD_WIDTH, -1)
            btn.connect("clicked", self.on_action_clicked, komut)
            return btn

        return None

    UFW_AYAR = "/usr/sbin/carotos-ufw-ayar"
    UFW_CONF = "/etc/ufw/ufw.conf"

    def ufw_acik_mi(self):
        """True/False; okunamazsa None ("durum bilinmiyor"). Root gerekmez."""
        return ufw_durumu(self.UFW_CONF)

    def ufw_komutu(self, acik):
        """Yetkili betigin komutu (pkexec ile); testte yerine kopya konur."""
        return ["pkexec", self.UFW_AYAR, "ac" if acik else "kapat"]

    def ufw_yetkili_calistir(self, komut):
        import subprocess
        try:
            return subprocess.run(komut, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=120).returncode
        except (OSError, subprocess.SubprocessError):
            return 1

    def build_ufw_anahtar(self, p):
        """Guvenlik duvari anahtari (pkexec carotos-ufw-ayar). AUL: kok yetkili yardimci betik
        imajda yoksa anahtar hic gosterilmez (islevsiz dugme cikmasin); sayfadaki komutlar yine gecerlidir."""
        if not os.access(self.UFW_AYAR, os.X_OK):
            return None
        kart, anahtar = self._yetkili_anahtar(
            p, self.ufw_acik_mi(),
            lambda istenen: self.ufw_yetkili_calistir(self.ufw_komutu(istenen)))
        self.ufw_anahtari = anahtar                        # testler icin
        return kart

    def _yetkili_anahtar(self, p, baslangic, calistir):
        """Ortak anahtar karti. baslangic True/False/None (None: durum bilinmiyor, anahtar kapali gorunur).
        calistir(istenen) arka planda cagrilir ve cikis kodunu dondurur; basarisizsa anahtar eski haline doner."""
        import threading
        satir = Gtk.Box(spacing=14)
        metin = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        baslik = Gtk.Label(label=p["baslik"][self.lang], xalign=0.0)
        baslik.set_line_wrap(True)
        baslik.set_max_width_chars(42)
        baslik.get_style_context().add_class("action-title")
        metin.pack_start(baslik, False, False, 0)
        alt = Gtk.Label(label=p["alt"][self.lang], xalign=0.0)
        alt.set_line_wrap(True)
        alt.set_max_width_chars(42)
        alt.get_style_context().add_class("body-text")
        metin.pack_start(alt, False, False, 0)
        durum = Gtk.Label(xalign=0.0)
        durum.set_line_wrap(True)
        durum.set_max_width_chars(42)
        durum.get_style_context().add_class("action-sub")
        metin.pack_start(durum, False, False, 0)
        satir.pack_start(metin, True, True, 0)
        anahtar = Gtk.Switch()
        anahtar.set_valign(Gtk.Align.CENTER)
        satir.pack_end(anahtar, False, False, 0)

        def yaz(acik):
            durum.set_text((p["acik"] if acik else p["kapali"])[self.lang])

        anahtar.set_active(bool(baslangic))
        if baslangic is None and "bilinmiyor" in p:
            durum.set_text(p["bilinmiyor"][self.lang])
        else:
            yaz(bool(baslangic))

        def degisti(sw, istenen):
            sw.set_sensitive(False)

            def calis():
                tamam = calistir(istenen) == 0
                GLib.idle_add(bitti, tamam, istenen)
            threading.Thread(target=calis, daemon=True).start()
            return True                                    # durumu biz ayarliyoruz (basarisizsa eski haline doner)

        def bitti(tamam, istenen):
            anahtar.set_sensitive(True)
            if tamam:
                anahtar.set_state(istenen)
                yaz(istenen)
            else:
                # set_active "state-set" sinyalini yeniden tetikler (betik tekrar calisirdi): sinyal gecici bloklanir
                anahtar.handler_block(kimlik)
                anahtar.set_active(not istenen)
                anahtar.handler_unblock(kimlik)
                anahtar.set_state(not istenen)
                durum.set_text(p["hata"][self.lang])
            return False

        kimlik = anahtar.connect("state-set", degisti)
        return self.card(satir), anahtar                   # diger bloklarla ayni kutu

    def on_action_clicked(self, _button, komut):
        """'action' turundeki bir kutuya tiklandiginda ilgili uygulamayi acar."""
        import subprocess
        try:
            subprocess.Popen(komut, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass

    # -- durum yenileme ----------------------------------------------------

    def refresh(self):
        g = self.gezinme
        self._sayfa_hazirla(g.sayfa_id())
        self.stack.set_visible_child_name(g.sayfa_id())
        self._agir_sayfalari_planla()

        self.back_btn.set_label(UI["back"][self.lang])
        self.back_btn.set_sensitive(g.geri_var())

        etiket = {"ileri": "next", "konuyu_bitir": "finish_topic",
                  "sona_gec": "to_end", "bitir": "finish"}[g.ileri_etiketi()]
        self.next_btn.set_label(UI[etiket][self.lang])
        self.skip_btn.set_label(UI["skip_topics"][self.lang])
        if g.atla_gorunur():
            self.skip_btn.show()
        else:
            self.skip_btn.hide()

        if self.lang_combo.get_active_id() != self.lang:     # K-07: kartla secilen dil ust bantta da gorunsun
            self.lang_combo.handler_block(self._lang_combo_id)
            self.lang_combo.set_active_id(self.lang)
            self.lang_combo.handler_unblock(self._lang_combo_id)

        self.check.set_label(UI["dont_show"][self.lang])
        self.theme_btn.set_label(
            UI["theme_light"][self.lang] if self.theme == "dark"
            else UI["theme_dark"][self.lang])
        self.set_title(UI[self._baslik_anahtari(self.ayarlar, self.panel_kipi)][self.lang])

        self._sync_selection()
        self._noktalari_kur()
        self._hub_guncelle()

    def _noktalari_kur(self):
        """Alt banttaki noktalar yalnizca icinde bulunulan bolumu (baslangic ya da konu) gosterir."""
        for cocuk in self.dots.get_children():
            self.dots.remove(cocuk)
        aktif = self.gezinme.bolum_indeksi()
        for i in range(len(self.gezinme.bolum_sayfalari())):
            dot = Gtk.Label(label="")
            dot.get_style_context().add_class("dot")
            if i == aktif:
                dot.get_style_context().add_class("dot-active")
            dot_box = Gtk.EventBox()
            dot_box.add(dot)
            dot_box.connect("button-press-event", self.on_dot_clicked, i)
            dot_box.connect("realize", self._el_isaretci_yap)
            self.dots.pack_start(dot_box, False, False, 0)
        self.dots.show_all()

    def sayfaya_git(self, sayfa_id):
        """Bir sayfa kimligine dogrudan git (arayuzu yeniler)."""
        if self.gezinme.sayfaya_git(sayfa_id):
            self.refresh()

    def _konulari_kaydet(self):
        self.settings["biten_konular"] = self.gezinme.biten_konular()
        save_settings(self.settings)

    def rebuild(self):
        """Dil degistiginde sayfalar yeniden olusturulur.

        Yigin gecisi sirasinda kapatilir: sayfalar silinip yeniden
        eklendiginde GTK bunu bir sayfa gecisi sanip kaydirma animasyonu
        oynatiyor, oysa kullanici ayni sayfada duruyor.
        """
        previous = self.stack.get_transition_type()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)

        for child in self.stack.get_children():
            self.stack.remove(child)
        self.build_pages()
        self.stack.show_all()
        self.refresh()

        # Gecis tipini, arayuz yerlestikten sonra geri al; hemen geri
        # alinirsa animasyon yine tetikleniyor.
        def restore():
            self.stack.set_transition_type(previous)
            return False
        GLib.idle_add(restore)

    # -- olaylar -----------------------------------------------------------

    def on_next(self, _button):
        if self.gezinme.ileri() == "bitir":
            if not self.ayarlar:
                self._konulari_kaydet()
            try:
                self.apply_choices()
            except Exception as exc:                  # K-04: tek hata sihirbazi acik birakmasin
                print("carotos-welcome: secimler uygulanirken hata:", exc, file=sys.stderr)
            finally:
                # K-06: sihirbaz sonuna kadar gezilip Bitir'e basildi -> bir daha kendiliginden
                # acilmaz (yaridan kapatilirsa ayar degismez, sonraki oturumda yine gelir;
                # menuden her zaman acilabilir).
                try:
                    if not self.ayarlar:             # --ayarlar turu tamamlamak degildir
                        self.settings["show_on_startup"] = False
                    save_settings(self.settings)
                except Exception as exc:
                    print("carotos-welcome: ayar yazilamadi:", exc, file=sys.stderr)
                self.close()
            return
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
        self._konulari_kaydet()
        self.refresh()

    def on_skip(self, _button):
        """'Konulari atla': hub'dan ya da bir konudan son sayfaya."""
        if self.gezinme.atla():
            self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
            self.refresh()

    def apply_choices(self):
        """Sihirbaz kapanirken secimleri sisteme uygular.

        Dosya yazma, icesh/icewmbg gibi bloklayabilen adimlar ayri is parcacigindadir ve bu sirada GTK
        dongusu donmadan islenir (K-03). Her adim ayri korunur (K-04)."""
        import threading
        self.set_sensitive(False)
        t = threading.Thread(target=self._sistemi_uygula, daemon=True)
        t.start()
        while t.is_alive():
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            t.join(0.03)
        self.set_sensitive(True)
        self._uygulanan = self._secimler()
        if self._dil_yazildi and self.lang != self._oturum_dili:
            self._oturum_kapat_sor()

    def _oturum_kapat_sor(self):
        soru = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                 buttons=Gtk.ButtonsType.NONE, text=UI["oturum_baslik"][self.lang])
        soru.format_secondary_text(UI["oturum_soru"][self.lang])
        soru.add_button(UI["oturum_sonra"][self.lang], Gtk.ResponseType.CANCEL)
        soru.add_button(UI["oturum_kapat"][self.lang], Gtk.ResponseType.OK)
        yanit = soru.run()
        soru.destroy()
        if yanit == Gtk.ResponseType.OK:
            import shutil
            import subprocess
            if shutil.which("icesh"):
                try:
                    subprocess.Popen(["icesh", "logout"], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
                except OSError:
                    pass

    def _sistemi_uygula(self):
        durum = {"tema": False, "arka": False}

        def oturum_dili():
            # Yalnizca locale uretilmisse yazilir (bkz. apply_session_language)
            self._dil_yazildi = apply_session_language(self.lang)

        def menu_dili():
            import menu_dili as md
            if md.uygula(self.lang):                   # IceWM menu dosyasini acilista secer: yeniden baslar
                durum["tema"] = True

        def pencere_temasi():
            if self.wm_theme != self._wm_ilk:          # kullanici degistirmediyse tema dosyasina dokunma
                durum["tema"] = apply_icewm_theme(self.wm_theme)

        def duvar_kagidi():
            if self.wallpaper and self.wallpaper != self._wp_ilk:
                durum["arka"] = apply_icewm_wallpaper(self.wallpaper)

        def kisisel():
            sonuc = apply_kisisellestirme(self.kisisel, self._kisisel_ilk)
            durum["tema"] = durum["tema"] or sonuc["icewm"]       # panel/saat degisti: IceWM yeniden baslar
            durum["arka"] = durum["arka"] or sonuc["arka_yenile"]  # masaustu kapandi: icewmbg devralir

        adimlar = [lambda: apply_gtk_prefs(self.theme),
                   lambda: apply_sibling_settings(self.lang, self.theme),
                   oturum_dili, pencere_temasi, duvar_kagidi, kisisel, menu_dili]
        for adim in adimlar:
            try:
                adim()
            except Exception as exc:
                print("carotos-welcome: adim hatasi:", exc, file=sys.stderr)
        if durum["tema"] or durum["arka"]:
            try:
                reload_icewm(durum["tema"])
            except Exception as exc:
                print("carotos-welcome: IceWM yenilenemedi:", exc, file=sys.stderr)
        self._wm_ilk = self.wm_theme
        self._wp_ilk = self.wallpaper
        self._kisisel_ilk = dict(self.kisisel)

    def on_back(self, _button):
        if self.gezinme.geri_var():
            self.gezinme.geri()
            self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_RIGHT)
            self.refresh()

    def _el_isaretci_yap(self, widget):
        pencere = widget.get_window()
        if pencere:
            pencere.set_cursor(
                Gdk.Cursor.new_from_name(widget.get_display(), "pointer"))

    def on_dot_clicked(self, _widget, _event, index):
        onceki = self.gezinme.bolum_indeksi()
        if index == onceki:
            return
        self.stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_LEFT if index > onceki else Gtk.StackTransitionType.SLIDE_RIGHT)
        if self.gezinme.bolumde_sec(index):
            self.refresh()

    def on_lang_changed(self, combo):
        chosen = combo.get_active_id()
        if not chosen or chosen == self.lang:
            return
        self.lang = chosen
        self.settings["lang"] = chosen
        save_settings(self.settings)

        # Sisteme uygulama "Bitir"de ya da pencere kapanirken yapilir.
        self.rebuild()

    def _masaustu_temasi(self):
        """Acik/koyu tercihi secilir secilmez GTK ayarina yazilir (kucuk bir dosya; bloklamaz)."""
        try:
            apply_gtk_prefs(self.theme)
        except Exception as exc:
            print("carotos-welcome: GTK tercihi yazilamadi:", exc, file=sys.stderr)

    def on_theme_toggled(self, _button):
        self.theme = "light" if self.theme == "dark" else "dark"
        self.settings["theme"] = self.theme
        save_settings(self.settings)

        self.apply_theme()
        self._masaustu_temasi()
        self.refresh()

    def on_check_toggled(self, check):
        self.settings["show_on_startup"] = not check.get_active()
        save_settings(self.settings)

    def on_delete(self, *_a):
        """Bitir'e basilmadan kapatilirsa da secimler kaybolmaz."""
        if not self.get_sensitive():
            return True                 # uygulama suruyor
        if self._secimler() != self._uygulanan:
            try:
                self.apply_choices()
            except Exception as exc:
                print("carotos-welcome: secimler uygulanirken hata:", exc, file=sys.stderr)
        return False

    def on_destroy(self, _widget):
        save_settings(self.settings)
        Gtk.main_quit()

    # -- tema --------------------------------------------------------------

    def apply_theme(self):
        p = tema.uygula(self.theme, VURGU)
        vz = tema.rgba_metni(p["vurgu"], 0.14)
        renk_css = "\n".join(
            f".wp-color-{h} {{ background-color: #{h}; border-radius: 5px; }}" for h, _ in WP_COLORS)

        css = f"""
        .header {{ background-color: {p['yan']}; }}
        .wordmark-os {{ color: {p['vurgu_yazi']}; }}
        .pad {{ padding: 18px 22px; }}
        .pad-sm {{ padding: 14px 16px; }}
        .pad-xs {{ padding: 10px; }}
        .pad-header {{ padding: 12px 16px; }}
        .wordmark {{ font-size: 132%; font-weight: 800; letter-spacing: 1px; }}
        .version-tag {{ color: {p['soluk']}; font-size: 85%;
                        background-color: {p['kart2']}; border-radius: 999px;
                        padding: 2px 10px; }}

        .page-title {{ font-size: 182%; font-weight: 800; }}
        .title-rule {{ background-color: {p['vurgu']};
                       background-image: linear-gradient(to right, {p['vurgu']}, {MARKA_TURUNCU});
                       border-radius: 2px; }}
        .settings-heading {{ color: {p['soluk']}; font-size: 86%; font-weight: 800; letter-spacing: 1px; }}
        .page-subtitle {{ color: {p['soluk']}; font-size: 106%; }}
        .body-text {{ font-size: 100%; }}

        .card {{ background-color: {p['kart']}; border: 1px solid {p['cizgi']};
                 border-radius: 14px; }}
        .row-sep {{ background-color: {tema.rgba_metni(p['cizgi'], 0.7)}; }}
        .pair-key {{ font-weight: bold; color: {p['vurgu_yazi']}; }}
        .link-key {{ font-weight: bold; }}
        .link-key a {{ color: {p['vurgu_yazi']}; text-decoration: none; }}
        .link-key a:hover {{ text-decoration: underline; }}
        .bullet-marker {{ color: {p['vurgu_yazi']}; font-size: 100%; }}

        .tile {{ background-color: {p['kart']}; border: 1px solid {p['cizgi']};
                 border-radius: 12px; }}
        .tile-title {{ font-weight: bold; color: {p['vurgu_yazi']}; font-size: 103%; }}
        .tile-text {{ color: {p['soluk']}; font-size: 92%; }}

        .note-box {{ background-color: {tema.rgba_metni(p['vurgu'], 0.10)};
                     border: 1px solid {tema.rgba_metni(p['vurgu'], 0.35)};
                     border-radius: 10px; }}
        .note-mark {{ color: {p['ana_yazi']}; background-color: {p['vurgu']};
                      font-weight: bold; font-size: 88%; border-radius: 999px;
                      min-width: 19px; min-height: 19px; }}
        .note-text {{ color: {p['yazi']}; font-size: 95%; }}

        .code-box {{ background-color: {p['kart2']}; border: 1px solid {p['cizgi']};
                     border-radius: 8px; }}
        .code-text {{ font-family: monospace; color: {p['vurgu_yazi']}; }}

        .shot-frame {{ border: 1px solid {p['cizgi']}; border-radius: 12px;
                       background-color: {p['kart']}; }}

        .scope-note {{ color: {p['soluk']}; font-size: 84%; }}
        .pick-card {{ background-color: {p['kart']};
                      border: 2px solid {p['cizgi']}; border-radius: 12px; }}
        .pick-card:hover {{ border-color: {p['silik']}; }}
        .konu-kart {{ background-color: {p['kart']}; border: 1px solid {p['cizgi']};
                      border-left: 4px solid {tema.rgba_metni(p['vurgu'], 0.55)}; border-radius: 14px; }}
        .konu-kart:hover {{ border-color: {p['vurgu']}; background-color: {p['kart2']}; }}
        .konu-kart-bitti {{ border-left-color: {p['yesil']}; }}
        .konu-bitti {{ color: {p['yesil']}; font-weight: 700; }}
        .pick-selected, .pick-selected:hover {{ border-color: {p['vurgu']};
                                                background-color: {vz}; }}
        .pick-title {{ font-size: 108%; font-weight: bold; }}
        .pick-sub {{ color: {p['soluk']}; font-size: 85%; }}
        .section-title {{ font-size: 106%; font-weight: bold; }}
        .wp-thumb {{ border-radius: 6px; }}

        .preview-light {{ background-color: #f4f5f6; border: 1px solid #d4d9db;
                          border-radius: 6px; }}
        .preview-dark {{ background-color: {MARKA_LACIVERT}; border: 1px solid #1d376a;
                         border-radius: 6px; }}
        .preview-bar-light {{ background-color: #e2e6e8; }}
        .preview-bar-dark {{ background-color: #000c2b; }}
        .preview-dot {{ background-color: {p['vurgu']}; border-radius: 999px; }}
        .preview-line-light {{ background-color: #ccd2d4; border-radius: 3px; }}
        .preview-line-dark {{ background-color: #1d376a; border-radius: 3px; }}
        .preview-chip {{ background-color: {p['vurgu']}; border-radius: 4px; }}

        .dot {{ min-width: 8px; min-height: 8px; border-radius: 999px;
                background-color: {p['cizgi']}; }}
        .dot-active {{ background-color: {p['vurgu']}; min-width: 22px; }}

        .action-card {{ background-color: {vz}; border: 2px solid {p['vurgu']};
                        border-radius: 12px; padding: 16px 20px; }}
        .action-card:hover {{ background-color: {tema.rgba_metni(p['vurgu'], 0.22)}; }}
        .action-title {{ font-size: 110%; font-weight: 800; color: {p['vurgu_yazi']}; }}
        .action-sub {{ color: {p['yazi']}; font-size: 94%; }}

        {renk_css}

        button {{ padding: 7px 22px; }}
        button.secim {{ padding: 5px 16px; }}
        button.mod-dugme {{ padding: 11px 28px; font-size: 108%; }}
        switch slider {{ background-image: none; background-color: #ffffff; min-width: 20px; min-height: 20px; }}
        checkbutton label {{ color: {p['soluk']}; font-size: 94%; }}
        """
        self.css_provider.load_from_data(css.encode())


# ---------------------------------------------------------------------------

def main():
    settings = load_settings()

    # Oturum acilisinda cagrildiysa ve kullanici kapatmissa sessizce cik
    if "--autostart" in sys.argv and not settings["show_on_startup"]:
        return 0

    window = WelcomeWindow(settings, ayarlar="--ayarlar" in sys.argv, panel="--panel" in sys.argv)
    window.show_all()
    window.refresh()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
