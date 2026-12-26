# @description CarotOS-AUL: IceWM masaustu paketlerini imaja ekler. Paketler rootfs onbellegine girmez (add_packages_to_image).

function extension_prepare_config__carotos_aul_icewm() {
	display_alert "Extension: ${EXTENSION}: IceWM paketleri ekleniyor" "CarotOS-AUL" "info"
	add_packages_to_image icewm icewm-common
	add_packages_to_image xserver-xorg-core xserver-xorg-input-libinput xinit x11-xserver-utils xterm
	add_packages_to_image fonts-dejavu-core python3-gi gir1.2-gtk-3.0 lxterminal
	# Istek uzerine baslayan yardimcilar: dunst (bildirim, D-Bus ile), lxpolkit (yetki ajani, pkexec sarmalayicisi ile)
	add_packages_to_image dunst lxpolkit pkexec polkitd libnotify-bin gir1.2-notify-0.7 procps dbus-bin
	# --- Masaustu yenileme (PCManFM, greetd, tarayicilar, araclar) ---
	# Armbian imajinda apt "Install-Recommends 0" (71-armbian-no-recommends); asagidaki hicbir paket onerilenleriyle gelmez.
	# Gerekli onerilenler elle listelendi. Giris: greetd + tuigreet (~5 MB disk). Autologin yok.
	add_packages_to_image greetd tuigreet
	# Dosya yoneticisi + masaustu: pcmanfm (libfm), gvfs (yalnizca temel: gvfs-daemons udisks2'yi ceker; kenar cubugunda
	# birimler ve cop kutusu icin gerekli). gvfs-backends (smb, mtp, afc, avahi ...) BILEREK yok: RAM ve disk agir.
	# udisks2: USB baglama/cikarma (polkit kurali 50-carotos-udisks.rules). xdg-user-dirs: Turkce Masaustu dizini.
	add_packages_to_image pcmanfm gvfs udisks2 xdg-user-dirs
	# Tarayicilar. firefox-esr-l10n-tr: Turkce arayuz. Yalnizca Firefox (Falkon bilerek yok: Qt6 WebEngine ~350 MB).
	add_packages_to_image firefox-esr firefox-esr-l10n-tr
	# Wi-Fi/ag simgesi (nm-applet). NetworkManager'in kendisini NETWORKING_STACK=network-manager getirir.
	add_packages_to_image network-manager-gnome
	# Sertifika yardimcisi (certutil) ve pencereleri (yad: GTK3, ek bagimlilik yok; zenity ~46 MB GTK4/libadwaita ceker)
	add_packages_to_image libnss3-tools yad openssl ca-certificates
	# p11-kit-trust.so: Firefox sistem sertifika deposunu (update-ca-certificates) PKCS#11 modulu olarak okur
	add_packages_to_image p11-kit-modules
	# picom: GPU'suz (xrender) kompozitor; pencere surukleme kasmasini giderir (etc/xdg/picom/carotos.conf)
	add_packages_to_image picom
	# Ses ve Bluetooth tepsi simgeleri: /usr/local/bin/carotos-tepsi (Python+GTK, alsa-utils + bluez D-Bus).
	# volumeicon-alsa ve blueman BILEREK yok (carotos-tepsi ikisinin yerine gecer).
	# librsvg2-common: GTK'nin SVG simge yukleyicisi. Yoksa Papirus'un SVG simgeleri GTK uygulamalarinda
	# "eksik simge" kutusu olarak gorunur (librsvg2-2 tek basina yukleyici kaydetmez).
	add_packages_to_image librsvg2-common
	# Bluetooth kulaklik/hoparlor sesi (BlueALSA, ~11 MB disk). Hizmet yalniz Bluetooth bagdastiricisi takilinca
	# baslar (bluetooth.target); PipeWire BILEREK yok (RAM). Cikis gecisini carotos-tepsi yapar.
	add_packages_to_image bluez-alsa-utils libasound2-plugin-bluez
	# Hafif araclar: fastfetch, scrot (ekran goruntusu), slock (suckless-tools icinde, ~0 MB; Win+L ile kilit),
	# alsa-utils (amixer), xarchiver, l3afpad (GTK3 metin duzenleyici, ek bagimlilik yok; mousepad xfce kutuphaneleri
	# ~16 MB, featherpad Qt6 ~37 MB ceker), viewnior (GTK resim gosterici), fontlar ve simge temasi (papirus ~200 MB disk).
	add_packages_to_image fastfetch scrot suckless-tools alsa-utils xarchiver l3afpad viewnior
	# gtk-launch (Poligon), GLib/GTK Turkce cevirileri (dosya secici vb.), ghostscript (Filenor PDF kucultme).
	add_packages_to_image libgtk-3-bin libglib2.0-data ghostscript
	add_packages_to_image fonts-inter papirus-icon-theme
	# 11 dilin tamami okunsun: Cince/Japonca (droid-fallback ~7 MB; noto-cjk 91 MB oldugu icin degil) ve Hintce.
	# Arapca, Kiril ve Latin DejaVu/Inter ile gelir.
	add_packages_to_image fonts-droid-fallback fonts-lohit-deva
	# Guvenlik cekirdek seti: Guvenlik Paneli ve Poligon ilk acilista calissin. nikto overlay'de (/opt/nikto, /usr/local/bin/nikto).
	# Perl'in kendisi taban imajda var; nikto icin yalnizca su iki modul paketi eksikti (XML::Writer, HTTPS icin Net::SSLeay).
	add_packages_to_image nmap tcpdump ufw libxml-writer-perl libnet-ssleay-perl
	# CarotOS 1.4.4.1 uygulamalari (sync-apps.sh dosyalari getirir; AUL-uygulama-yapistirici.md).
	# python3-gi-cairo: ortak tema ve animasyonlar. rsync: Kurtarma'nin motoru.
	add_packages_to_image python3-gi-cairo rsync
	# Carotene (ClamAV). Virus tanimlari imaja KONMAZ; kullanici Carotene'den indirir.
	add_packages_to_image clamav clamav-freshclam
	# CarotPot (SSH tuzagi).
	add_packages_to_image python3-asyncssh
	# Cyberdeck donanimi: avahi-daemon (orangepi5.local), lm-sensors ve stress-ng (fan/isi testi), wireless-tools (iwconfig).
	# firmware-realtek/-ralink/-misc-nonfree KURULMAZ: armbian-firmware ile cakisir, Mali GPU firmware'i silinir.
	# Gereken dosyalar (rt2870, rtw8821a, rtl8761bu) zaten imajda; 3y adimi dogrular. aircrack-ng Magaza'da.
	add_packages_to_image avahi-daemon lm-sensors stress-ng wireless-tools
	# Carot Anten: github araclarini (airgeddon/fluxion) resmi depodan kurmak icin git gerekir.
	add_packages_to_image git
	# Filenor (kurulu ~280 MB). Istenmezse yalnizca su iki satir ve customize-image.sh'taki filenor baglantilari silinir.
	add_packages_to_image ffmpeg poppler-utils qpdf python3-pil python3-reportlab python3-fonttools python3-brotli python3-cairosvg
	add_packages_to_image tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng
}

# Armbian kok dosya sistemini commit=120 ile baglar: guc aniden kesilirse son 2 dakikanin dosyalari kaybolabilir.
# Pille calisan kart icin 30 sn (2026-12-20). fstab customize-image.sh'tan SONRA yazildigi icin burada degistirilir.
function pre_umount_final_image__carotos_fstab_commit() {
	sed -i 's/commit=120/commit=30/' "${MOUNT}/etc/fstab"
	grep -qE '^[^#]+ / ext4 .*commit=30' "${MOUNT}/etc/fstab" || exit_with_error "CarotOS-AUL: fstab commit=30 yazilamadi" "$(cat "${MOUNT}/etc/fstab")"
	display_alert "CarotOS-AUL: kok dosya sistemi commit=30" "fstab" "info"
}

# Kernel kilidi (6.18 -> 6.18.56). linux-6.18.y dalinin ucu 6.18.57'ye ilerleyince Armbian'in
# rockchip vsi-iommu yamasi derlenmedi (drivers/iommu/vsi-iommu.c: attach_dev imzasi uyusmuyor).
# Framework'un kendi onerdigi yontem: mainline_kernel_decide_version__600 veya ustu kanca.
# Armbian yamayi uyarlayinca (framework guncellenince) bu kilit kaldirilip yeniden denenmeli.
function mainline_kernel_decide_version__600_carotos_aul_kernel_kilidi() {
	[[ "${KERNEL_MAJOR_MINOR}" != "6.18" ]] && return 0 # yalnizca 6.18 icin
	declare -g KERNELBRANCH="tag:v6.18.56"
	display_alert "CarotOS-AUL: kernel sabitlendi" "KERNELBRANCH='${KERNELBRANCH}' (6.18.57 vsi-iommu derleme hatasi)" "info"
}

# Orange Pi 5 U-Boot: tabani kartin SPI'sinda calisan Armbian U-Boot 2026.10 ile ayni tutulur
# (2026-12-19: kart sorunu sirasinda SPI'ya Armbian 2026.10 geri yazildi; 2026.04'e dusurulmez).
# Yamalar: userpatches/u-boot/v2026.10 = armbian/build patch/u-boot/v2026.10 (armbian-pr 70f1386,
# board_* klasorleri haric) + carotos-mavi-port-usb2.patch (mavi port U-Boot'ta yalniz USB 2.0).
# Kart ayarindaki kanca 500_ sirasinda calisir; bu 900_ ile ondan sonra calisir.
function post_family_config__900_carotos_uboot_2026_10() {
	[[ "${BOARD}" == "orangepi5" ]] || return 0
	declare -g BOOTBRANCH="tag:v2026.10"
	declare -g BOOTPATCHDIR="v2026.10"
	display_alert "CarotOS" "U-Boot ${BOOTBRANCH} (mavi port USB 2.0 yamasi)" "info"
}
