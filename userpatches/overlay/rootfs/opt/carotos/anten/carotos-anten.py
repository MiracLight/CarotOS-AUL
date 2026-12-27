#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Carot Anten: ayrilmis USB Wi-Fi kartinin (Ralink RT3070) kipini yoneten uygulama. CarotOS AUL'a ozeldir.

Uygulama kilitli acilir. Kilit, yonetici parolasiyla (pkexec, org.carotos.anten.ac) acilir; Saldiri Modu'na
gecis parolayi yeniden ister. Asil koruma arayuzdeki kilit degil polkit'tir: karti degistiren tek sey
carotos-anten-yonet'tir ve o da root ister. Standart Mod'a donus parola istemez (guvenli yon).

Kart durumu /sys'ten okunur (yetki gerekmez) ve pencere acikken 2 saniyede bir yenilenir; kart cikarilip
takilinca ya da baska bir arac kipi degistirince ekran kendini duzeltir.
"""
import json
import math
import os
import re
import shlex
import subprocess
import sys
import syslog
import threading

sys.dont_write_bytecode = True

BURASI = os.path.dirname(os.path.abspath(__file__))
ORTAK = os.path.join(os.path.dirname(BURASI), "ortak")
for yol in (ORTAK, BURASI):
    if yol not in sys.path:
        sys.path.insert(0, yol)

import anten_motor as M  # noqa: E402
import arac_motor as AM  # noqa: E402

import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import dil  # noqa: E402
import tema  # noqa: E402
import yetkili  # noqa: E402

APP_VERSION = "1.0"
VURGU = "anten"
YONET = os.path.join(BURASI, "carotos-anten-yonet")
SAYFALAR = (("mod", "wifi"), ("kart", "bilgi"), ("ayarlar", "ayar"))
SALDIRI_SAYFALAR = (("arac", "hedef"),)
MAGAZA = os.path.join(os.path.dirname(BURASI), "magaza", "carotos-magaza.py")

METIN = dil.zenginlestir({
    "baslik": {"tr": "Carot Anten", "en": "Carot Antenna"},
    "marka_alt": {"tr": "Kablosuz kart denetimi", "en": "Wireless card control"},
    "men_mod": {"tr": "Mod seçimi", "en": "Mode"},
    "men_kart": {"tr": "Kart bilgisi", "en": "Card details"},
    "men_ayarlar": {"tr": "Ayarlar", "en": "Settings"},
    "theme_light": {"tr": "Açık tema", "en": "Light theme"},
    "theme_dark": {"tr": "Koyu tema", "en": "Dark theme"},
    # kilit
    "kilitli": {"tr": "Kilitli", "en": "Locked"},
    "kilit_baslik": {"tr": "Carot Anten kilitli", "en": "Carot Antenna is locked"},
    "kilit_metin": {
        "tr": "Bu uygulama, Wi-Fi denemeleri için ayrılan USB kartı yönetir. Devam etmek için yönetici "
              "parolanı gir.",
        "en": "This app controls the USB card set aside for Wi-Fi testing. Enter your administrator password "
              "to continue."},
    "kilit_ac": {"tr": "Kilidi aç", "en": "Unlock"},
    "kilitle": {"tr": "Kilitle", "en": "Lock"},
    "bekleniyor": {"tr": "Parola bekleniyor…", "en": "Waiting for the password…"},
    # mod sayfasi
    "ust_mod": {"tr": "Ayrılmış kartın nasıl çalışacağını seç", "en": "Choose how the dedicated card works"},
    "su_anki": {"tr": "Şu anki mod", "en": "Current mode"},
    "standart": {"tr": "Standart Mod", "en": "Standard Mode"},
    "saldiri": {"tr": "Saldırı Modu", "en": "Attack Mode"},
    "diger": {"tr": "Yarım kalmış ayar", "en": "Unfinished setup"},
    "simdi_standart": {
        "tr": "Kart takılı ama kapalı. İnternet bağlantısı olmasa bile kullanılmaz.",
        "en": "The card is plugged in but switched off. It is not used even when there is no internet connection."},
    "simdi_saldiri": {
        "tr": "Kart monitör kipinde ve açık. Paket enjeksiyonu kullanılabilir.",
        "en": "The card is on and in monitor mode. Packet injection is available."},
    "simdi_diger": {
        "tr": "Başka bir araç kartı farklı bir durumda bırakmış. Düzeltmek için bir mod seç.",
        "en": "Another tool left the card in a different state. Choose a mode to fix it."},
    "st_1": {"tr": "Kart kapalı durur, hiçbir ağa bağlanmaz", "en": "The card stays off and joins no network"},
    "st_2": {"tr": "Yayın yapmaz, güç tüketimi azdır", "en": "No transmission and low power use"},
    "st_3": {"tr": "Bilgisayar her açıldığında bu mod gelir", "en": "Always active after the computer starts"},
    "sa_1": {"tr": "Monitör kipi: çevredeki Wi-Fi trafiği dinlenebilir",
             "en": "Monitor mode: nearby Wi-Fi traffic can be captured"},
    "sa_2": {"tr": "Paket enjeksiyonu açıktır", "en": "Packet injection is enabled"},
    "sa_3": {"tr": "Yönetici parolası ister", "en": "Requires the administrator password"},
    "gec_standart": {"tr": "Standart Mod'a dön", "en": "Return to Standard Mode"},
    "gec_saldiri": {"tr": "Saldırı Modu'na geç", "en": "Switch to Attack Mode"},
    "etkin": {"tr": "Etkin", "en": "Active"},
    "geciliyor": {"tr": "Mod değiştiriliyor…", "en": "Switching mode…"},
    "digerleri_not": {
        "tr": "Ethernet ve diğer Wi-Fi bağlantıların bu ayardan etkilenmez.",
        "en": "Your Ethernet and other Wi-Fi connections are not affected by this setting."},
    "acik_kalir": {
        "tr": "Bu pencereyi kapatsan da kart Saldırı Modu'nda kalır. İşin bitince Standart Mod'a dön.",
        "en": "The card stays in Attack Mode even if you close this window. Return to Standard Mode when you are "
              "done."},
    "kart_yok": {"tr": "Kart takılı değil", "en": "The card is not plugged in"},
    "kart_yok_metin": {
        "tr": "Ralink RT3070 (148f:3070) USB kartını tak. Takılınca bu ekran kendiliğinden yenilenir.",
        "en": "Plug in the Ralink RT3070 (148f:3070) USB card. This screen updates by itself once it is connected."},
    # uyari
    "uyari_baslik": {"tr": "Saldırı Modu'na geçiliyor", "en": "Switching to Attack Mode"},
    "uyari_metin": {
        "tr": "Bu modda kart çevredeki Wi-Fi trafiğini dinleyebilir ve ağa paket gönderebilir.\n\n"
              "Yalnızca kendi ağında ya da sahibinden yazılı izin aldığın ağlarda kullan. İzinsiz kullanım "
              "birçok ülkede suçtur.",
        "en": "In this mode the card can capture nearby Wi-Fi traffic and send packets to networks.\n\n"
              "Use it only on your own network or on networks whose owner has given you written permission. "
              "Unauthorised use is a crime in many countries."},
    "uyari_gosterme": {"tr": "Bu uyarıyı bir daha gösterme", "en": "Don't show this warning again"},
    "vazgec": {"tr": "Vazgeç", "en": "Cancel"},
    # sonuc
    "oldu_standart": {"tr": "Kart kapatıldı, Standart Mod etkin.", "en": "The card is off. Standard Mode is active."},
    "oldu_saldiri": {"tr": "Saldırı Modu etkin.", "en": "Attack Mode is active."},
    "hata_yetki": {"tr": "Parola girilmedi ya da kabul edilmedi. Hiçbir şey değişmedi.",
                   "en": "The password was not entered or not accepted. Nothing changed."},
    "hata_kart": {"tr": "Kart bulunamadı. USB bağlantısını kontrol et.",
                  "en": "The card was not found. Check the USB connection."},
    "hata_genel": {"tr": "Kartın modu değiştirilemedi: {ayrinti}", "en": "The card mode could not be changed: {ayrinti}"},
    # kart sayfasi
    "ust_kart": {"tr": "Ayrılmış kart ve dokunulmayan bağlantılar", "en": "The dedicated card and untouched connections"},
    "ayrilmis": {"tr": "Ayrılmış kart", "en": "Dedicated card"},
    "b_arayuz": {"tr": "Arayüz adı", "en": "Interface name"},
    "b_usb": {"tr": "USB kimliği", "en": "USB ID"},
    "b_surucu": {"tr": "Sürücü", "en": "Driver"},
    "b_mac": {"tr": "MAC adresi", "en": "MAC address"},
    "b_kip": {"tr": "Çalışma kipi", "en": "Operating mode"},
    "b_radyo": {"tr": "Radyo", "en": "Radio"},
    "b_enjeksiyon": {"tr": "Paket enjeksiyonu", "en": "Packet injection"},
    "kip_monitor": {"tr": "Monitör", "en": "Monitor"},
    "kip_yonetilen": {"tr": "Yönetilen", "en": "Managed"},
    "acik": {"tr": "Açık", "en": "On"},
    "kapali": {"tr": "Kapalı", "en": "Off"},
    "bilinmiyor": {"tr": "Bilinmiyor", "en": "Unknown"},
    "diger_baglantilar": {"tr": "Diğer bağlantılar", "en": "Other connections"},
    "diger_alt": {"tr": "Carot Anten bunlara hiçbir komut göndermez.", "en": "Carot Antenna sends no commands to these."},
    "diger_yok": {"tr": "Başka ağ kartı bulunamadı.", "en": "No other network card was found."},
    "kablolu": {"tr": "Kablolu", "en": "Wired"},
    "kablosuz": {"tr": "Kablosuz", "en": "Wireless"},
    "bagli": {"tr": "Bağlı", "en": "Connected"},
    "bagli_degil": {"tr": "Bağlı değil", "en": "Not connected"},
    # ayarlar
    "ust_ayarlar": {"tr": "Uyarı ve parola davranışı", "en": "Warning and password behaviour"},
    "ay_uyari": {"tr": "Saldırı Modu uyarısını göster", "en": "Show the Attack Mode warning"},
    "ay_uyari_alt": {"tr": "Saldırı Modu'na her geçişte, paroladan önce gösterilir.",
                     "en": "Shown before the password each time you switch to Attack Mode."},
    "ay_parola": {"tr": "Parola ne zaman sorulur?", "en": "When is the password required?"},
    "ay_parola_alt": {
        "tr": "Uygulamanın kilidini açarken ve Saldırı Modu'na geçerken. Standart Mod'a dönmek parola istemez. "
              "Bu kural kapatılamaz.",
        "en": "When you unlock the app and when you switch to Attack Mode. Returning to Standard Mode does not need "
              "a password. This rule cannot be turned off."},
    # saldiri araclari (kilitli bolum: uygulama zaten yonetici parolasiyla acilir; araclar Saldiri Modu'nda calisir)
    "saldiri_bolum": {"tr": "Saldırı Araçları", "en": "Attack Tools"},
    "men_arac": {"tr": "Araçlar", "en": "Tools"},
    "ust_arac": {"tr": "Monitör kartıyla kullanılan kablosuz güvenlik araçları",
                 "en": "Wireless security tools used with the monitor card"},
    "arac_mod_baslik": {"tr": "Önce Saldırı Modu'na geç", "en": "Switch to Attack Mode first"},
    "arac_mod_metin": {
        "tr": "Bu araçlar yalnızca kart Saldırı Modu'ndayken (monitör kipi) çalışır. Geçiş yönetici parolası ister.",
        "en": "These tools work only when the card is in Attack Mode (monitor). Switching requires the administrator "
              "password."},
    "arac_onay_baslik": {"tr": "Sorumluluk senin", "en": "You are responsible"},
    "arac_onay_metin": {
        "tr": "Buradaki araçlar çevredeki Wi-Fi ağlarını test etmek içindir. Yalnızca kendi ağında ya da sahibinden "
              "yazılı izin aldığın ağlarda kullan. İzinsiz kullanım birçok ülkede suçtur. Her açılış kayda geçer.",
        "en": "These tools test nearby Wi-Fi networks. Use them only on your own network or on networks whose owner "
              "has given you written permission. Unauthorised use is a crime in many countries. Every launch is "
              "logged."},
    "arac_onay_kabul": {"tr": "Anladım, kabul ediyorum", "en": "I understand and accept"},
    "arac_rozet_kurulu": {"tr": "Kurulu", "en": "Installed"},
    "arac_rozet_yok": {"tr": "Kurulu değil", "en": "Not installed"},
    "arac_rozet_gomulu": {"tr": "CarotOS aracı", "en": "CarotOS tool"},
    "arac_kur": {"tr": "Mağaza'da kur", "en": "Install from Store"},
    "arac_github": {"tr": "GitHub'dan elle kurulur", "en": "Installed manually from GitHub"},
    "arac_kur_github": {"tr": "Carot Anten'den kur", "en": "Install from Carot Antenna"},
    "arac_kuruluyor": {"tr": "Kuruluyor…", "en": "Installing…"},
    "arac_kuruldu": {"tr": "{ad} kuruldu.", "en": "{ad} installed."},
    "arac_saldiri_kur": {"tr": "Saldırı araçlarını da indir", "en": "Also download attack tools"},
    "arac_saldiri_kurulu": {"tr": "Tüm araçlar kurulu", "en": "All tools installed"},
    "arac_saldiri_onay_baslik": {"tr": "Saldırı araçları", "en": "Attack tools"},
    "arac_saldiri_onay_metin": {"tr": "Bu araçlar bağlantı kesme, WPS ve sahte erişim noktası testleri içindir. Yalnızca kendi ağında ya da yazılı izinli bir test ortamında kullan. İnternet gerekir; araçlar Debian’dan kurulur.", "en": "These tools are for disconnect, WPS and rogue access point testing. Use them only on your own network or a test environment you have written permission for. Internet is required; the tools are installed from Debian."},
    "arac_saldiri_onay_kabul": {"tr": "Anladım, indir", "en": "I understand, download"},
    "arac_saldiri_bitti": {"tr": "Saldırı araçları kuruldu", "en": "Attack tools installed"},
    "arac_kaldir": {"tr": "Kaldır", "en": "Remove"},
    "arac_kaldirildi": {"tr": "{ad} kaldırıldı.", "en": "{ad} removed."},
    "arac_kaynak": {"tr": "Kaynak", "en": "Source"},
    "arac_kaynak_resmi": {"tr": "Resmi depo · {surum}", "en": "Official repo · {surum}"},
    "arac_ac": {"tr": "Terminalde aç", "en": "Open in terminal"},
    "arac_gomulu_not": {"tr": "Carot Merkezi'nden açılır.", "en": "Opens from Carot Hub."},
    "arac_ne": {"tr": "Ne işe yarar", "en": "What it does"},
    "arac_nezaman": {"tr": "Ne zaman", "en": "When"},
    "arac_yasal": {"tr": "Yasal not", "en": "Legal note"},
    "arac_terminal_yok": {"tr": "Araç ya da terminal bulunamadı.", "en": "The tool or a terminal was not found."},
    "arac_acildi": {"tr": "{ad} terminalde açılıyor.", "en": "{ad} is opening in a terminal."},
    # araclarin egitim metinleri
    "arac_wifite_ne": {"tr": "Çevredeki Wi-Fi ağlarını tarar ve test adımlarını tek ekrandan yürüten bir araçtır.",
                       "en": "Scans nearby Wi-Fi networks and runs the testing steps from one screen."},
    "arac_wifite_nezaman": {"tr": "Kendi ağının parolasının ne kadar dayanıklı olduğunu denemek istediğinde.",
                            "en": "When you want to test how resilient your own network's password is."},
    "arac_wifite_yasal": {"tr": "Yalnızca kendi ağında ya da yazılı izinli test ortamında.",
                          "en": "Only on your own network or an authorised test environment."},
    "arac_aircrack_ne": {
        "tr": "Wi-Fi trafiğini yakalayan (airodump) ve yakalanan el sıkışmayı sözlükle çözmeyi deneyen (aircrack) "
              "araç takımı.",
        "en": "A toolkit that captures Wi-Fi traffic (airodump) and tries to crack a captured handshake with a "
              "wordlist (aircrack)."},
    "arac_aircrack_nezaman": {"tr": "Kendi ağının el sıkışmasını yakalayıp parolasını çevrimdışı denemek için.",
                              "en": "To capture your own network's handshake and test its password offline."},
    "arac_aircrack_yasal": {"tr": "Yalnızca kendi ağında ya da yazılı izinli test ortamında.",
                            "en": "Only on your own network or an authorised test environment."},
    "arac_bettercap_ne": {"tr": "Ağ trafiğini izleyen ve çeşitli ağ testleri yapan modüler bir araç.",
                          "en": "A modular tool that monitors network traffic and runs various network tests."},
    "arac_bettercap_nezaman": {"tr": "Kendi ağındaki cihazları ve trafiği incelemek için.",
                               "en": "To inspect the devices and traffic on your own network."},
    "arac_bettercap_yasal": {"tr": "Yalnızca kendi ağında ya da yazılı izinli test ortamında.",
                             "en": "Only on your own network or an authorised test environment."},
    "arac_airgeddon_ne": {"tr": "Birçok kablosuz test aracını tek, rehberli bir menüde toplayan betik.",
                          "en": "A script that gathers many wireless testing tools into one guided menu."},
    "arac_airgeddon_nezaman": {"tr": "Araçları tek tek öğrenmek yerine menüden kullanmak istediğinde.",
                               "en": "When you want to use the tools from a menu instead of learning each one."},
    "arac_airgeddon_yasal": {"tr": "Yalnızca kendi ağında ya da yazılı izinli test ortamında.",
                             "en": "Only on your own network or an authorised test environment."},
    "arac_fluxion_ne": {"tr": "Kablosuz güvenlik senaryolarını menüyle yürüten bir betik.",
                        "en": "A script that runs wireless security scenarios from a menu."},
    "arac_fluxion_nezaman": {"tr": "İleri senaryoları denetimli bir ortamda denemek için.",
                             "en": "To try advanced scenarios in a controlled environment."},
    "arac_fluxion_yasal": {"tr": "Yalnızca kendi ağında ya da yazılı izinli test ortamında.",
                           "en": "Only on your own network or an authorised test environment."},
    "arac_gsd_ne": {"tr": "Linux, ağ, güvenlik ve kriptografi terimlerinin iki dilli sözlüğü.",
                    "en": "A bilingual dictionary of Linux, networking, security and cryptography terms."},
    "arac_gsd_nezaman": {"tr": "Bir terimi ya da kısaltmayı hızlıca öğrenmek istediğinde.",
                         "en": "When you want to quickly learn a term or abbreviation."},
    "arac_gsd_yasal": {"tr": "Öğrenme aracı; hiçbir ağa dokunmaz.", "en": "A learning tool; it touches no network."},
    "arac_former_ne": {"tr": "CarotOS'un güvenlik araçlarını adım adım anlatan görsel rehber.",
                       "en": "A visual, step-by-step guide to CarotOS's security tools."},
    "arac_former_nezaman": {"tr": "Bir aracı kullanmadan önce nasıl çalıştığını öğrenmek için.",
                            "en": "To learn how a tool works before you use it."},
    "arac_former_yasal": {"tr": "Öğrenme aracı; hiçbir ağa dokunmaz.", "en": "A learning tool; it touches no network."},
    # aircrack-ng alan->komut formu (yakalama pasif, kirma cevrimdisi)
    "arac_form_yakala": {"tr": "El sıkışmayı yakala", "en": "Capture the handshake"},
    "arac_yakala_aciklama": {
        "tr": "Kartı pasif dinlemeye alır; kendi ağının el sıkışmasını bir dosyaya kaydeder.",
        "en": "Puts the card into passive listening; saves your own network's handshake to a file."},
    "arac_form_dene": {"tr": "Parolayı dene", "en": "Test the password"},
    "arac_dene_aciklama": {
        "tr": "Yakalanan dosyayı bir sözlükle çevrimdışı dener. Ağa hiç bağlanmaz.",
        "en": "Tests the captured file against a wordlist offline. It never connects to any network."},
    "alan_kanal": {"tr": "Kanal (opsiyonel)", "en": "Channel (optional)"},
    "alan_bssid": {"tr": "BSSID (opsiyonel)", "en": "BSSID (optional)"},
    "alan_cikti": {"tr": "Çıktı adı", "en": "Output name"},
    "alan_capfile": {"tr": "Yakalama dosyası", "en": "Capture file"},
    "alan_sozluk": {"tr": "Sözlük dosyası", "en": "Wordlist file"},
    "ipucu_kanal": {"tr": "örn. 6", "en": "e.g. 6"},
    "ipucu_capfile": {"tr": "örn. yakalama-01.cap", "en": "e.g. capture-01.cap"},
    "ipucu_sozluk": {"tr": "örn. /usr/share/wordlists/rockyou.txt", "en": "e.g. /usr/share/wordlists/rockyou.txt"},
    "btn_calistir": {"tr": "Terminalde çalıştır", "en": "Run in terminal"},
    "arac_eksik_alan": {"tr": "Gerekli alanları doldur.", "en": "Fill in the required fields."},
})

CONFIG_DIR = os.path.join(GLib.get_user_config_dir(), "carotos-anten")
CONFIG_FILE = os.path.join(CONFIG_DIR, "ayarlar.json")


def ayar_oku():
    ayar = {"lang": dil.varsayilan_dil(), "theme": "dark", "uyari": True}
    try:
        with open(CONFIG_FILE, encoding="utf-8") as fh:
            veri = json.load(fh)
    except (OSError, ValueError):
        return ayar
    if isinstance(veri, dict):
        if isinstance(veri.get("lang"), str):
            ayar["lang"] = dil.gecerli(veri["lang"])
        if veri.get("theme") in ("dark", "light"):
            ayar["theme"] = veri["theme"]
        if isinstance(veri.get("uyari"), bool):
            ayar["uyari"] = veri["uyari"]
    return ayar


def ayar_yaz(ayar):
    gecici = CONFIG_FILE + ".yeni"
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(gecici, "w", encoding="utf-8") as fh:
            json.dump(ayar, fh)
        os.replace(gecici, CONFIG_FILE)
    except OSError:
        pass


def yonet_cagir(komut, *ek, zaman=300):
    """carotos-anten-yonet'i pkexec ile calistirir -> {"kod": ...}. Parola reddi/iptali: "yetki"."""
    pkexec = yetkili.sistem_yolu("pkexec")
    if pkexec is None:
        return {"kod": "hata", "ayrinti": "pkexec"}
    try:
        p = subprocess.run([pkexec, YONET, komut, *ek], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True, errors="replace", timeout=zaman)
    except (OSError, subprocess.SubprocessError) as h:
        return {"kod": "hata", "ayrinti": str(h)}
    if p.returncode in (126, 127):
        return {"kod": "yetki"}
    try:
        sonuc = json.loads(p.stdout.strip().splitlines()[-1])
        if isinstance(sonuc, dict) and "kod" in sonuc:
            return sonuc
    except (IndexError, ValueError):
        pass
    return {"kod": "hata", "ayrinti": (p.stderr.strip() or "cikis %d" % p.returncode)[-200:]}


class AntenCizimi(Gtk.DrawingArea):
    """Havuc bicimli anten. Saldiri Modu'nda halkalar disari dogru yayilir, diger durumlarda durur.
    Zamanlayici yalnizca halkalar hareket ederken ve cizim ekrandayken calisir."""

    def __init__(self, boyut=190):
        super().__init__()
        self.set_size_request(boyut, boyut)
        self.set_valign(Gtk.Align.CENTER)
        self.mod, self.faz, self._zaman = "standart", 0.0, 0
        self.connect("draw", self._ciz)
        self.connect("map", lambda *_: self._ayarla())
        self.connect("unmap", lambda *_: self._durdur())

    def mod_ayarla(self, mod):
        self.mod = mod
        self._ayarla()
        self.queue_draw()

    def _ayarla(self):
        if self.mod == "saldiri" and self.get_mapped():
            if not self._zaman:
                self._zaman = GLib.timeout_add(80, self._ilerle)
        else:
            self._durdur()

    def _durdur(self):
        if self._zaman:
            GLib.source_remove(self._zaman)
            self._zaman = 0

    def _ilerle(self):
        self.faz = (self.faz + 0.025) % 1.0
        self.queue_draw()
        return True

    def _ciz(self, _w, cr):
        g, y = self.get_allocated_width(), self.get_allocated_height()
        s = min(g, y) / 200.0
        cr.translate(g / 2, y / 2)
        cr.scale(s, s)
        acik = self.mod == "saldiri"
        # arka plan daire
        cr.set_source_rgba(*tema.rgb("vurgu" if acik else "silik", 0.10))
        cr.arc(0, 0, 98, 0, 2 * math.pi)
        cr.fill()
        # Wi-Fi yayin sembolu: alt noktadan yukari acilan uc yay
        taban_y = 46.0
        yon = -math.pi / 2          # yukari
        yay = 0.82                  # yarim aci (radyan)
        cr.set_line_cap(1)
        for i, r in enumerate((34, 60, 86)):
            if acik:
                t = (self.faz - i / 3.0) % 1.0
                alfa = 0.90 * (1 - t) + 0.12
                lw = 10 - 3 * t
            else:
                alfa = 0.42 - 0.11 * i
                lw = 9
            cr.set_source_rgba(*tema.rgb("vurgu" if acik else "silik", alfa))
            cr.set_line_width(lw)
            cr.new_sub_path()
            cr.arc(0, taban_y, r, yon - yay, yon + yay)
            cr.stroke()
        # taban nokta
        cr.set_source_rgba(*tema.rgb("vurgu" if acik else "silik", 0.95 if acik else 0.58))
        cr.arc(0, taban_y, 12, 0, 2 * math.pi)
        cr.fill()
        return False


class AntenPenceresi(Gtk.Window):
    def __init__(self):
        self.ayar = ayar_oku()
        self.lang, self.theme = self.ayar["lang"], self.ayar["theme"]
        self.kilitli, self.mesgul, self.sayfa = True, None, "mod"
        self.arac_onayli = False
        self.kurulan = None
        self.durum, self.digerleri = M.durum(), M.digerleri()

        super().__init__(title=self.t("baslik"))
        self.set_default_size(980, 720)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_icon_name("carotos-anten")
        self.connect("destroy", lambda *_: Gtk.main_quit())
        tema.uygula(self.theme, VURGU)

        self.kabuk = tema.Kabuk(self._logo(), [("anten", list(SAYFALAR)),
                                               ("saldiri", list(SALDIRI_SAYFALAR))], self._sayfa_secildi)
        self.add(self.kabuk)
        self.hap = tema.DurumHapi()
        self.kabuk.ust_sag.pack_start(self.hap, False, False, 0)
        self.kilitle_btn = tema.dugme("", None, self._kilitle)
        self.kilitle_btn.show()
        self.kilitle_btn.set_no_show_all(True)
        self.kabuk.ust_sag.pack_start(self.kilitle_btn, False, False, 0)

        alt = Gtk.Box(spacing=8)
        self.lang_combo = tema.AcilirSecim()
        for kod, ad, taslak in dil.etkin_diller():
            self.lang_combo.append(kod, dil.secici_adi(kod, ad, taslak))
        self.lang_combo.set_active_id(self.lang)
        self.lang_combo.connect("changed", self._dil_degisti)
        alt.pack_start(self.lang_combo, True, True, 0)
        self.theme_btn = tema.dugme("", None, self._tema_degistir)
        alt.pack_start(self.theme_btn, False, False, 0)
        self.kabuk.yan_alt.pack_start(alt, False, False, 0)

        self._metinler()
        self.kabuk.sec("mod")
        GLib.timeout_add_seconds(2, self._yokla)

    def t(self, anahtar, **kw):
        return dil.T(METIN[anahtar], self.lang, anahtar, **kw)

    @staticmethod
    def _logo():
        for kok in (os.path.abspath(os.path.join(BURASI, "..", "..", "..")), "/"):
            yol = os.path.join(kok, "usr/share/icons/hicolor/256x256/apps/carotos-anten.png")
            if os.path.isfile(yol):
                return yol
        return None

    # -- dil, tema, gezinme --------------------------------------------------
    def _metinler(self):
        self.set_title(self.t("baslik"))
        self.kabuk.marka_ayarla(self.t("baslik"), self.t("marka_alt"))
        self.kabuk.bolum_metni("anten", self.t("ayrilmis"))
        self.kabuk.bolum_metni("saldiri", self.t("saldiri_bolum"))
        for anahtar, _ikon in SAYFALAR + SALDIRI_SAYFALAR:
            self.kabuk.menu_metni(anahtar, self.t("men_" + anahtar))
        self.kilitle_btn.set_label(self.t("kilitle"))
        koyu = self.theme == "dark"
        self.theme_btn.set_label("☀" if koyu else "☾")
        self.theme_btn.set_tooltip_text(self.t("theme_light" if koyu else "theme_dark"))

    def _dil_degisti(self, combo):
        kod = combo.get_active_id()
        if kod and kod != self.lang:
            self.lang = self.ayar["lang"] = kod
            ayar_yaz(self.ayar)
            self._metinler()
            self._ciz()

    def _tema_degistir(self, *_a):
        self.theme = self.ayar["theme"] = "light" if self.theme == "dark" else "dark"
        ayar_yaz(self.ayar)
        tema.uygula(self.theme, VURGU)
        self._metinler()
        self._ciz()

    def _sayfa_secildi(self, anahtar):
        self.sayfa = anahtar
        self._ciz()

    def _yokla(self):
        yeni, digerleri = M.durum(), M.digerleri()
        if (yeni, digerleri) != (self.durum, self.digerleri):
            self.durum, self.digerleri = yeni, digerleri
            if not self.kilitli and not self.mesgul:
                self._ciz()
        return True

    # -- cizim ----------------------------------------------------------------
    def _ciz(self):
        """Gorunen sayfayi durumdan yeniden kurar (sayfalar kucuk; ayri guncelleme yolu tutulmaz)."""
        self.kilitle_btn.set_visible(not self.kilitli)
        self.kilitle_btn.set_sensitive(not self.mesgul)
        self._hap_ayarla()
        if self.kilitli:
            self.kabuk.baslik_ayarla(self.t("men_" + self.sayfa), "")
            self.kabuk.icerik(self._kilit_sayfasi())
            return
        self.kabuk.baslik_ayarla(self.t("men_" + self.sayfa), self.t("ust_" + self.sayfa))
        self.kabuk.icerik({"mod": self._mod_sayfasi, "kart": self._kart_sayfasi,
                           "ayarlar": self._ayar_sayfasi, "arac": self._arac_sayfasi}[self.sayfa]())

    def _hap_ayarla(self):
        if self.kilitli:
            self.hap.ayarla(self.t("kilitli"), "kapali")
        elif not self.durum["takili"]:
            self.hap.ayarla(self.t("kart_yok"), "hata")
        else:
            mod = self.durum["mod"]
            self.hap.ayarla(self.t(mod), "kapali" if mod == "standart" else "uyari")

    def _kilit_sayfasi(self):
        dis, ic = tema.kart(40, 14)
        dis.set_valign(Gtk.Align.CENTER)
        simge = tema.ikon_kutusu("kilit", "vurgu", 72)
        simge.set_halign(Gtk.Align.CENTER)
        ic.pack_start(simge, False, False, 0)
        ic.pack_start(tema.etiket(self.t("kilit_baslik"), "buyuk-baslik", sar=True, x=0.5), False, False, 0)
        metin = tema.etiket(self.t("kilit_metin"), "soluk", sar=True, x=0.5, genislik=60)
        metin.set_justify(Gtk.Justification.CENTER)
        ic.pack_start(metin, False, False, 0)
        d = tema.dugme(self.t("bekleniyor" if self.mesgul else "kilit_ac"), "ana", self._kilidi_ac)
        d.set_halign(Gtk.Align.CENTER)
        d.set_margin_top(8)
        d.set_sensitive(not self.mesgul)
        ic.pack_start(d, False, False, 0)
        return dis

    def _kart_yok(self):
        dis, ic = tema.kart()
        dis.set_valign(Gtk.Align.START)
        ic.pack_start(tema.bos_durum("usb", self.t("kart_yok"), self.t("kart_yok_metin")), True, True, 0)
        return dis

    def _mod_sayfasi(self):
        if not self.durum["takili"]:
            return self._kart_yok()
        mod = self.durum["mod"]
        kutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        dis, ic = tema.kart(18, 0)
        satir = Gtk.Box(spacing=26)
        cizim = AntenCizimi()
        cizim.mod_ayarla(mod)
        satir.pack_start(cizim, False, False, 0)
        yazi = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        yazi.set_valign(Gtk.Align.CENTER)
        yazi.pack_start(tema.etiket(self.t("su_anki"), "kpi-ad"), False, False, 0)
        yazi.pack_start(tema.etiket(self.t("geciliyor") if self.mesgul else self.t(mod), "kpi-deger orta", sar=True,
                                    genislik=30), False, False, 0)
        yazi.pack_start(tema.etiket(self.t("simdi_" + mod), "soluk", sar=True, genislik=56), False, False, 0)
        satir.pack_start(yazi, True, True, 0)
        ic.pack_start(satir, False, False, 0)
        kutu.pack_start(dis, False, False, 0)

        ikili = Gtk.Box(spacing=16, homogeneous=True)
        ikili.pack_start(self._mod_karti("standart", "kalkan", "yesil", ("st_1", "st_2", "st_3")), True, True, 0)
        ikili.pack_start(self._mod_karti("saldiri", "hedef", "vurgu", ("sa_1", "sa_2", "sa_3")), True, True, 0)
        kutu.pack_start(ikili, False, False, 0)

        if mod == "saldiri":
            kutu.pack_start(tema.not_kutusu(self.t("acik_kalir"), "uyari")[0], False, False, 0)
        kutu.pack_start(tema.not_kutusu(self.t("digerleri_not"), "basari")[0], False, False, 0)
        return kutu

    def _mod_karti(self, mod, ikon, renk, maddeler):
        etkin = self.durum["mod"] == mod
        dis, ic = tema.kart(18, 10)
        ust = Gtk.Box(spacing=12)
        ust.pack_start(tema.ikon_kutusu(ikon, renk, 38), False, False, 0)
        ust.pack_start(tema.etiket(self.t(mod), "kart-baslik", sar=True), True, True, 0)
        if etkin:
            ust.pack_end(tema.rozet(self.t("etkin"), "yesil" if mod == "standart" else "vurgu"), False, False, 0)
        ic.pack_start(ust, False, False, 0)
        for m in maddeler:
            s = Gtk.Box(spacing=9)
            i = tema.Ikon("onay", 14, renk)
            i.set_valign(Gtk.Align.START)
            i.set_margin_top(3)
            s.pack_start(i, False, False, 0)
            s.pack_start(tema.etiket(self.t(m), "soluk", sar=True, genislik=36), True, True, 0)
            ic.pack_start(s, False, False, 0)
        d = tema.dugme(self.t("gec_" + mod), "ana" if mod == "saldiri" else None, self._mod_iste, mod)
        d.set_halign(Gtk.Align.START)
        d.set_margin_top(6)
        d.set_sensitive(not etkin and not self.mesgul)
        ic.pack_end(d, False, False, 0)
        return dis

    def _satir(self, ic, ad, deger):
        s = Gtk.Box(spacing=16)
        s.pack_start(tema.etiket(ad, "soluk"), False, False, 0)
        s.pack_end(tema.etiket(deger or self.t("bilinmiyor"), sec=True, x=1.0), False, False, 0)
        ic.pack_start(s, False, False, 0)

    def _kart_sayfasi(self):
        kutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        d = self.durum
        if d["takili"]:
            dis, ic = tema.kart(18, 12)
            tema.kart_basligi(ic, self.t("ayrilmis"), "Ralink RT3070")
            for ad, deger in (("b_arayuz", d["ad"]), ("b_usb", d["usb"]), ("b_surucu", d["surucu"]),
                              ("b_mac", d["mac"]),
                              ("b_kip", self.t("kip_monitor" if d["monitor"] else "kip_yonetilen")),
                              ("b_radyo", self.t("acik" if d["acik"] else "kapali")),
                              ("b_enjeksiyon", self.t("acik" if d["mod"] == "saldiri" else "kapali"))):
                self._satir(ic, self.t(ad), deger)
            kutu.pack_start(dis, False, False, 0)
        else:
            kutu.pack_start(self._kart_yok(), False, False, 0)
        dis, ic = tema.kart(18, 12)
        tema.kart_basligi(ic, self.t("diger_baglantilar"), self.t("diger_alt"))
        for a in self.digerleri:
            self._satir(ic, "%s  ·  %s" % (a["ad"], self.t("kablosuz" if a["kablosuz"] else "kablolu")),
                        self.t("bagli" if a["bagli"] else "bagli_degil"))
        if not self.digerleri:
            ic.pack_start(tema.etiket(self.t("diger_yok"), "soluk", sar=True), False, False, 0)
        kutu.pack_start(dis, False, False, 0)
        return kutu

    def _ayar_sayfasi(self):
        kutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        anahtar = Gtk.Switch(active=self.ayar["uyari"])
        anahtar.connect("notify::active", self._uyari_ayari)
        dis, ic = tema.kart()
        tema.kart_basligi(ic, self.t("ay_uyari"), self.t("ay_uyari_alt"), anahtar)
        kutu.pack_start(dis, False, False, 0)
        dis, ic = tema.kart()
        tema.kart_basligi(ic, self.t("ay_parola"), self.t("ay_parola_alt"))
        kutu.pack_start(dis, False, False, 0)
        return kutu

    def _uyari_ayari(self, anahtar, _p):
        self.ayar["uyari"] = anahtar.get_active()
        ayar_yaz(self.ayar)

    # -- saldiri araclari -----------------------------------------------------
    def _arac_sayfasi(self):
        if not self.durum["takili"]:
            return self._kart_yok()
        if self.durum["mod"] != "saldiri":
            return self._arac_mod_gerek()
        if not self.arac_onayli:
            return self._arac_onay_sayfasi()
        kutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for arac in AM.durum():
            kutu.pack_start(self._arac_karti(arac), False, False, 0)
        return kutu

    def _arac_mod_gerek(self):
        dis, ic = tema.kart(24, 12)
        dis.set_valign(Gtk.Align.START)
        ust = Gtk.Box(spacing=12)
        ust.pack_start(tema.ikon_kutusu("hedef", "vurgu", 40), False, False, 0)
        ust.pack_start(tema.etiket(self.t("arac_mod_baslik"), "kart-baslik", sar=True), True, True, 0)
        ic.pack_start(ust, False, False, 0)
        ic.pack_start(tema.etiket(self.t("arac_mod_metin"), "soluk", sar=True, genislik=58), False, False, 0)
        d = tema.dugme(self.t("gec_saldiri"), "ana", self._mod_iste, "saldiri")
        d.set_halign(Gtk.Align.START)
        d.set_margin_top(8)
        d.set_sensitive(not self.mesgul)
        ic.pack_start(d, False, False, 0)
        return dis

    def _arac_onay_sayfasi(self):
        dis, ic = tema.kart(24, 12)
        dis.set_valign(Gtk.Align.START)
        ust = Gtk.Box(spacing=12)
        ust.pack_start(tema.ikon_kutusu("uyari", "vurgu", 40), False, False, 0)
        ust.pack_start(tema.etiket(self.t("arac_onay_baslik"), "kart-baslik", sar=True), True, True, 0)
        ic.pack_start(ust, False, False, 0)
        ic.pack_start(tema.etiket(self.t("arac_onay_metin"), "soluk", sar=True, genislik=62), False, False, 0)
        d = tema.dugme(self.t("arac_onay_kabul"), "ana", self._arac_onayla)
        d.set_halign(Gtk.Align.START)
        d.set_margin_top(8)
        ic.pack_start(d, False, False, 0)
        return dis

    def _arac_onayla(self):
        self.arac_onayli = True
        self._gunlukle("arac-onay: kabul")
        self._ciz()

    def _arac_karti(self, arac):
        dis, ic = tema.kart(18, 10)
        ust = Gtk.Box(spacing=12)
        ikon = "kitap" if arac["kaynak"] == "gomulu" else "hedef"
        ust.pack_start(tema.ikon_kutusu(ikon, "vurgu", 36), False, False, 0)
        ust.pack_start(tema.etiket(arac["ad"], "kart-baslik", sar=True), True, True, 0)
        if arac["kaynak"] == "gomulu":
            ust.pack_end(tema.rozet(self.t("arac_rozet_gomulu"), "mavi"), False, False, 0)
        elif arac["kurulu"]:
            ust.pack_end(tema.rozet(self.t("arac_rozet_kurulu"), "yesil"), False, False, 0)
        else:
            ust.pack_end(tema.rozet(self.t("arac_rozet_yok"), "gri"), False, False, 0)
        ic.pack_start(ust, False, False, 0)
        for etiket_anahtar, alan in (("arac_ne", "ne"), ("arac_nezaman", "nezaman"), ("arac_yasal", "yasal")):
            self._arac_satir(ic, self.t(etiket_anahtar), self.t("arac_%s_%s" % (arac["anahtar"], alan)))
        if arac.get("depo"):
            self._arac_satir(ic, self.t("arac_kaynak"), self.t("arac_kaynak_resmi", surum=arac.get("surum", "")))
        if arac["kurulu"] and arac["anahtar"] == "aircrack":
            self._arac_form_aircrack(ic)
            return dis
        alt = Gtk.Box(spacing=8)
        alt.set_margin_top(6)
        if arac["kaynak"] == "gomulu":
            alt.pack_start(tema.etiket(self.t("arac_gomulu_not"), "soluk"), False, False, 0)
        elif arac["kurulu"]:
            alt.pack_start(tema.dugme(self.t("arac_ac"), "ana", self._arac_calistir, arac), False, False, 0)
            if arac.get("kaynak") == "github":
                kaldir_dugme = tema.dugme(self.t("arac_kaldir"), None, self._arac_kaldir, arac)
                kaldir_dugme.set_sensitive(not self.mesgul)
                alt.pack_start(kaldir_dugme, False, False, 0)
                if arac.get("saldiri_ikili"):
                    if arac.get("saldiri_kurulu"):
                        alt.pack_start(tema.rozet(self.t("arac_saldiri_kurulu"), "yesil"), False, False, 0)
                    elif self.mesgul == "kur" and self.kurulan == arac["anahtar"]:
                        alt.pack_start(tema.etiket(self.t("arac_kuruluyor"), "soluk"), False, False, 0)
                    else:
                        sd = tema.dugme(self.t("arac_saldiri_kur"), None, self._arac_saldiri_kur, arac)
                        sd.set_sensitive(not self.mesgul)
                        alt.pack_start(sd, False, False, 0)
        elif arac["kaynak"] == "magaza":
            alt.pack_start(tema.dugme(self.t("arac_kur"), None, self._magaza_ac, arac["paket"]), False, False, 0)
        elif self.mesgul == "kur" and self.kurulan == arac["anahtar"]:
            alt.pack_start(tema.etiket(self.t("arac_kuruluyor"), "soluk"), False, False, 0)
        elif arac.get("depo"):
            kur_dugme = tema.dugme(self.t("arac_kur_github"), "ana", self._arac_kur, arac)
            kur_dugme.set_sensitive(not self.mesgul)
            alt.pack_start(kur_dugme, False, False, 0)
        else:
            alt.pack_start(tema.etiket(self.t("arac_github"), "soluk"), False, False, 0)
        ic.pack_end(alt, False, False, 0)
        return dis

    def _arac_satir(self, ic, etiket, deger):
        s = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        s.pack_start(tema.etiket(etiket, "kpi-ad"), False, False, 0)
        s.pack_start(tema.etiket(deger, "soluk", sar=True, genislik=66), False, False, 0)
        ic.pack_start(s, False, False, 0)

    def _magaza_ac(self, paket):
        for komut in ([sys.executable, MAGAZA, "--paket", paket], [MAGAZA, "--paket", paket]):
            try:
                subprocess.Popen(komut, stdin=subprocess.DEVNULL)
                return
            except OSError:
                continue
        self.kabuk.bildir(self.t("arac_terminal_yok"), "hata", 6)

    def _terminalde(self, argv):
        """argv'yi bir terminalde calistirir (liste olarak; kabuk yorumu yok). Basari -> True."""
        term = AM.terminal_yolu()
        if term is None:
            return False
        ic_komut = shlex.join(argv) + "; echo; printf '%s' '[Enter]'; read _"
        try:
            subprocess.Popen([term, "-e", "sh", "-c", ic_komut], stdin=subprocess.DEVNULL)
        except OSError:
            return False
        return True

    def _terminalde_komut(self, komut):
        """Verilen kabuk komutunu bir terminalde calistirir (kabuk yorumu VAR). Basari -> True."""
        term = AM.terminal_yolu()
        if term is None:
            return False
        ic_komut = komut + "; echo; printf '%s' '[Enter]'; read _"
        try:
            subprocess.Popen([term, "-e", "sh", "-c", ic_komut], stdin=subprocess.DEVNULL)
        except OSError:
            return False
        return True

    def _arac_calistir(self, arac):
        argv = AM.calistirma_argv(arac)
        if argv is None:
            self.kabuk.bildir(self.t("arac_terminal_yok"), "hata", 6)
            return
        pkexec = yetkili.sistem_yolu("pkexec")
        if arac.get("kaynak") == "github":
            # GitHub araclari (airgeddon/fluxion) kendi yardimci pencerelerini X'te acar.
            # pkexec ortami sifirladigi icin root'un DISPLAY/XAUTHORITY'si bos kalir ve arac
            # "grafik yok" deyip cikar. DISPLAY/XAUTHORITY aktarilir ve root'a gecici X erisimi
            # verilir (cikista geri alinir). xterm araclarin pencere emulatorudur.
            if pkexec:
                ic = (shlex.quote(pkexec)
                      + ' env DISPLAY="$DISPLAY" XAUTHORITY="$XAUTHORITY" '
                      + shlex.join(argv))
            else:
                ic = shlex.join(argv)
            komut = ("xhost +SI:localuser:root >/dev/null 2>&1; "
                     + ic
                     + "; xhost -SI:localuser:root >/dev/null 2>&1")
            ok = self._terminalde_komut(komut)
        else:
            tam = [pkexec] + argv if pkexec else argv
            ok = self._terminalde(tam)
        if not ok:
            self.kabuk.bildir(self.t("arac_terminal_yok"), "hata", 6)
            return
        self._gunlukle("arac-baslat: %s (%s)" % (arac["anahtar"], self.durum.get("ad", AM.ARAYUZ)))
        self.kabuk.bildir(self.t("arac_acildi", ad=arac["ad"]), "basari")

    def _arac_kur(self, arac):
        if self.mesgul:
            return
        self.kurulan = arac["anahtar"]
        self._gunlukle("arac-kur-iste: %s (%s)" % (arac["anahtar"], arac.get("surum", "?")))

        def bitince(sonuc):
            self.kurulan = None
            if sonuc.get("kod") == "tamam":
                self.kabuk.bildir(self.t("arac_kuruldu", ad=arac["ad"]), "basari")
            else:
                self._hata(sonuc)
        self._baslat("kur", bitince, arac["anahtar"], zaman=1500)

    def _arac_saldiri_kur(self, arac):
        if self.mesgul:
            return
        if not tema.onay_sor(self, self.t("arac_saldiri_onay_baslik"),
                             self.t("arac_saldiri_onay_metin"),
                             self.t("arac_saldiri_onay_kabul"), self.t("vazgec"), tehlike=True):
            return
        self.kurulan = arac["anahtar"]
        self._gunlukle("arac-saldiri-kur-iste: %s" % arac["anahtar"])

        def bitince(sonuc):
            self.kurulan = None
            if sonuc.get("kod") == "tamam":
                self.kabuk.bildir(self.t("arac_saldiri_bitti"), "basari")
            else:
                self._hata(sonuc)
        self._baslat("kur", bitince, arac["anahtar"], "saldiri", zaman=2400)

    def _arac_kaldir(self, arac):
        if self.mesgul:
            return
        self.kurulan = arac["anahtar"]
        self._gunlukle("arac-kaldir-iste: %s" % arac["anahtar"])

        def bitince(sonuc):
            self.kurulan = None
            if sonuc.get("kod") == "tamam":
                self.kabuk.bildir(self.t("arac_kaldirildi", ad=arac["ad"]), "basari")
            else:
                self._hata(sonuc)
        self._baslat("kaldir", bitince, arac["anahtar"])

    # aircrack-ng alan->komut formu: yakalama (airodump, pasif) + kirma (aircrack, cevrimdisi)
    def _alan(self, ic, etiket, varsayilan="", ipucu=""):
        s = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        s.set_margin_top(4)
        s.pack_start(tema.etiket(etiket, "soluk"), False, False, 0)
        e = Gtk.Entry()
        if varsayilan:
            e.set_text(varsayilan)
        if ipucu:
            e.set_placeholder_text(ipucu)
        s.pack_start(e, False, False, 0)
        ic.pack_start(s, False, False, 0)
        return e

    def _arac_form_aircrack(self, ic):
        # Yakala (airodump-ng) -- pasif dinleme, root + monitor ister
        ic.pack_start(tema.etiket(self.t("arac_form_yakala"), "kpi-ad"), False, False, 0)
        ic.pack_start(tema.etiket(self.t("arac_yakala_aciklama"), "soluk", sar=True, genislik=66), False, False, 0)
        self._f_kanal = self._alan(ic, self.t("alan_kanal"), "", self.t("ipucu_kanal"))
        self._f_bssid = self._alan(ic, self.t("alan_bssid"), "", "AA:BB:CC:DD:EE:FF")
        self._f_cikti = self._alan(ic, self.t("alan_cikti"), "yakalama", "")
        by = tema.dugme(self.t("btn_calistir"), "ana", self._arac_capture_calistir)
        by.set_halign(Gtk.Align.START)
        by.set_margin_top(4)
        ic.pack_start(by, False, False, 0)
        ic.pack_start(Gtk.Separator(), False, False, 6)
        # Dene (aircrack-ng) -- cevrimdisi, ag yok
        ic.pack_start(tema.etiket(self.t("arac_form_dene"), "kpi-ad"), False, False, 0)
        ic.pack_start(tema.etiket(self.t("arac_dene_aciklama"), "soluk", sar=True, genislik=66), False, False, 0)
        rock = "/usr/share/wordlists/rockyou.txt"
        self._f_capfile = self._alan(ic, self.t("alan_capfile"), "", self.t("ipucu_capfile"))
        self._f_sozluk = self._alan(ic, self.t("alan_sozluk"), rock if os.path.isfile(rock) else "",
                                    self.t("ipucu_sozluk"))
        bd = tema.dugme(self.t("btn_calistir"), "ana", self._arac_crack_calistir)
        bd.set_halign(Gtk.Align.START)
        bd.set_margin_top(4)
        ic.pack_start(bd, False, False, 0)

    def _arac_capture_calistir(self):
        airodump = AM._sistemde("airodump-ng")
        if airodump is None or AM.terminal_yolu() is None:
            self.kabuk.bildir(self.t("arac_terminal_yok"), "hata", 6)
            return
        kanal = self._f_kanal.get_text().strip()
        bssid = self._f_bssid.get_text().strip()
        cikti = re.sub(r"[^\w.-]", "", self._f_cikti.get_text().strip()) or "yakalama"
        argv = [airodump]
        if re.fullmatch(r"\d{1,3}", kanal):
            argv += ["-c", kanal]
        if re.fullmatch(r"[0-9A-Fa-f:]{17}", bssid):
            argv += ["--bssid", bssid]
        argv += ["-w", cikti, self.durum.get("ad", AM.ARAYUZ)]
        pkexec = yetkili.sistem_yolu("pkexec")
        if pkexec:
            argv = [pkexec] + argv
        if not self._terminalde(argv):
            self.kabuk.bildir(self.t("arac_terminal_yok"), "hata", 6)
            return
        self._gunlukle("arac-airodump: %s (%s)" % (cikti, self.durum.get("ad", AM.ARAYUZ)))
        self.kabuk.bildir(self.t("arac_acildi", ad="airodump-ng"), "basari")

    def _arac_crack_calistir(self):
        aircrack = AM._sistemde("aircrack-ng")
        if aircrack is None or AM.terminal_yolu() is None:
            self.kabuk.bildir(self.t("arac_terminal_yok"), "hata", 6)
            return
        capfile = self._f_capfile.get_text().strip()
        sozluk = self._f_sozluk.get_text().strip()
        if not capfile or not sozluk or capfile.startswith("-") or sozluk.startswith("-"):
            self.kabuk.bildir(self.t("arac_eksik_alan"), "hata", 6)
            return
        if not self._terminalde([aircrack, capfile, "-w", sozluk]):   # cevrimdisi: root gerekmez
            self.kabuk.bildir(self.t("arac_terminal_yok"), "hata", 6)
            return
        self._gunlukle("arac-aircrack: dosya denendi")
        self.kabuk.bildir(self.t("arac_acildi", ad="aircrack-ng"), "basari")

    @staticmethod
    def _gunlukle(mesaj):
        try:
            syslog.openlog("carotos-anten")
            syslog.syslog(mesaj)
        except OSError:
            pass

    # -- islemler ---------------------------------------------------------------
    def _baslat(self, komut, bitince, *ek, zaman=300):
        """Yetkili komutu arka planda calistirir (parola penceresi arayuzu dondurmaz)."""
        self.mesgul = komut
        self._ciz()

        def bitti(sonuc):
            self.mesgul = None
            self.durum, self.digerleri = M.durum(), M.digerleri()
            bitince(sonuc)
            self._ciz()
            return False
        threading.Thread(target=lambda: GLib.idle_add(bitti, yonet_cagir(komut, *ek, zaman=zaman)), daemon=True).start()

    def _hata(self, sonuc):
        anahtar = {"yetki": "hata_yetki", "kart_yok": "hata_kart"}.get(sonuc["kod"], "hata_genel")
        ayrinti = sonuc.get("ayrinti") or sonuc["kod"]
        self.kabuk.bildir(self.t(anahtar, ayrinti=ayrinti) if anahtar == "hata_genel" else self.t(anahtar), "hata", 7)

    def _kilidi_ac(self):
        if self.mesgul:
            return

        def bitince(sonuc):
            if sonuc["kod"] == "tamam":
                self.kilitli = False
            else:
                self._hata(sonuc)
        self._baslat("ac", bitince)

    def _kilitle(self):
        if not self.mesgul:
            self.kilitli = True
            self._ciz()

    def _mod_iste(self, mod):
        if self.mesgul:
            return
        if mod == "saldiri" and self.ayar["uyari"]:
            kutucuk = Gtk.CheckButton(label=self.t("uyari_gosterme"))
            if not tema.onay_sor(self, self.t("uyari_baslik"), self.t("uyari_metin"), self.t("gec_saldiri"),
                                 self.t("vazgec"), tehlike=True, ek=kutucuk):
                return
            if kutucuk.get_active():
                self.ayar["uyari"] = False
                ayar_yaz(self.ayar)

        def bitince(sonuc):
            if sonuc["kod"] == "tamam":
                self.kabuk.bildir(self.t("oldu_" + mod), "basari")
            else:
                self._hata(sonuc)
        self._baslat(mod, bitince)


def main():
    pencere = AntenPenceresi()
    pencere.show_all()
    pencere._ciz()                 # show_all gizli parcalari acmis olabilir; durumdan yeniden kur
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
