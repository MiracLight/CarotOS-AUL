#!/bin/bash

# arguments: $RELEASE $LINUXFAMILY $BOARD $BUILD_DESKTOP $ARCH
# CarotOS-AUL imaj ozellestirme betigi. Imajin icinde, chroot ortaminda calisir.
# userpatches/overlay ana makinede /tmp/overlay olarak (salt okunur) baglanir.

set -e

RELEASE=$1
LINUXFAMILY=$2
BOARD=$3
BUILD_DESKTOP=$4
ARCH=$5

# Overlay'i root:root sahipligiyle kurar.
# "cp -a" KULLANILMAZ: ana makinedeki sahipligi (uid 1000) ve dizin izinlerini
# imajin / /etc /usr dizinlerine tasir (guvenlik hatasi, build 4'te yakalandi).
# HEDEF yalnizca testler icindir; imaj build'inde bos kalir.
overlay_kur() {
	local kok=/tmp/overlay/rootfs f d m
	( cd "$kok" && find . -mindepth 1 -type d -print0 ) | while IFS= read -r -d '' d; do
		[ -d "${HEDEF:-}/$d" ] || install -d -o root -g root -m 755 "${HEDEF:-}/$d"
	done
	( cd "$kok" && find . -type f -print0 ) | while IFS= read -r -d '' f; do
		if [ -x "$kok/$f" ]; then m=755; else m=644; fi
		install -D -o root -g root -m "$m" "$kok/$f" "${HEDEF:-}/$f"
	done
	( cd "$kok" && find . -type l -print0 ) | while IFS= read -r -d '' f; do
		cp -P --no-preserve=ownership "$kok/$f" "${HEDEF:-}/$f"
	done
	# Dogrulama: temel dizinler ve overlay dosyalari root:root olmali, yoksa build basarisiz olur
	for d in / /etc /usr /usr/share; do
		[ "$(stat -c %U:%G "${HEDEF:-}$d")" = "root:root" ] || { echo "HATA: $d root:root degil" >&2; exit 1; }
	done
	( cd "$kok" && find . -type f -print0 ) | while IFS= read -r -d '' f; do
		[ "$(stat -c %U:%G "${HEDEF:-}/$f")" = "root:root" ] || { echo "HATA: /$f root:root degil" >&2; exit 1; }
	done
}

# Armbian build'i bazi dosyalari "cp -p" ile kopyalar (/boot/boot.cmd, /boot/armbianEnv.txt)
# ve build ana makinesindeki sahipligi (uid 1000) tasir. Imajda build sirasinda bu uid'e ait
# bir kullanici yoktur; ilk acilista olusan ilk kullanici uid 1000 alacagi icin bu dosyalar
# o kullaniciya ait olurdu. Burada root:root yapilir ve kalan olmadigi dogrulanir.
sahiplik_temizle() {
	local d n dizinler=()
	for d in /boot /etc /usr /var /opt /root; do
		if [ -d "${HEDEF:-}$d" ]; then dizinler+=("${HEDEF:-}$d"); fi
	done
	n=$(find "${dizinler[@]}" -xdev \( -uid 1000 -o -gid 1000 \) -print | wc -l)
	echo "sahiplik_temizle: uid/gid 1000 olan $n oge root:root yapiliyor"
	find "${dizinler[@]}" -xdev \( -uid 1000 -o -gid 1000 \) -exec chown -h root:root {} +
	n=$(find "${dizinler[@]}" -xdev \( -uid 1000 -o -gid 1000 \) -print | wc -l)
	[ "$n" = "0" ] || { echo "HATA: uid/gid 1000 olan $n oge kaldi" >&2; exit 1; }
}

# CarotOS 1.4.4.1 uygulamalari: CarotOS'un chroot kancalarinin (config/hooks/live/99xx-*.hook.chroot) AUL karsiligi.
# Dosyalar overlay'den gelir (sync-apps.sh). Burada yalnizca dosya OLMAYAN isler yapilir:
# baglantilar, sistem kullanicisi, systemd birimleri. HEDEF doluysa (test) sistem komutlari atlanir.
uygulama_kur() {
	local r="${HEDEF:-}"

	# /usr/local/bin baglantilari (CarotOS kancalarinda ln -sf ile yapiliyordu)
	install -d -o root -g root -m 755 "$r/usr/local/bin"
	ln -sf /opt/carotos/filenor/filenor_uygulama.py "$r/usr/local/bin/filenor"
	ln -sf /opt/carotos/filenor/filenor-cli "$r/usr/local/bin/filenor-cli"
	ln -sf /opt/carotos/former/carotos-former.py "$r/usr/local/bin/carotos-former"
	ln -sf /opt/carotos/gsd/carotos-gsd.py "$r/usr/local/bin/carotos-gsd"

	# Komut Aciklayici (terminalde Alt+E): /etc/bash.bashrc acikla.bash'i okur
	if ! grep -q 'carotos/acikla.bash' "$r/etc/bash.bashrc"; then
		printf '\n# CarotOS Komut Aciklayici (Alt+E)\n[ -r /usr/share/carotos/acikla.bash ] && . /usr/share/carotos/acikla.bash\n' >> "$r/etc/bash.bashrc"
	fi
	grep -q 'carotos/acikla.bash' "$r/etc/bash.bashrc" || { echo "HATA: /etc/bash.bashrc Komut Aciklayici baglantisini icermiyor" >&2; exit 1; }

	if [ -z "${HEDEF:-}" ]; then
		# CarotPot: yetkisiz sistem kullanicisi. Tuzak hizmeti (carotpot.service) ETKINLESTIRILMEZ; kullanici uygulamadan acar.
		getent passwd carotpot >/dev/null || adduser --system --group --no-create-home --home /var/lib/carotpot --shell /usr/sbin/nologin carotpot
		getent passwd carotpot >/dev/null || { echo "HATA: carotpot kullanicisi olusturulamadi" >&2; exit 1; }
		systemctl enable carotpot-engel-temizle.service
		systemctl is-enabled --quiet carotpot-engel-temizle.service || { echo "HATA: carotpot-engel-temizle.service etkinlestirilemedi" >&2; exit 1; }
		! systemctl is-enabled --quiet carotpot.service 2>/dev/null || { echo "HATA: carotpot.service etkin (acilista baslamamali)" >&2; exit 1; }
		# Carotene: arka planda virus tanimi guncelleme hizmeti kapali kalir
		systemctl disable clamav-freshclam.service 2>/dev/null || true
		! systemctl is-enabled --quiet clamav-freshclam.service 2>/dev/null || { echo "HATA: clamav-freshclam.service hala etkin" >&2; exit 1; }
		# Debian trixie'nin clamav-freshclam paketi ayrica her acilista (once.service) ve her gun (once.timer)
		# tanim indirir; ikisi de kapatilir (2026-12-09 imaj denetiminde yakalandi). Carotene kendi indirir.
		for b in clamav-freshclam-once.service clamav-freshclam-once.timer; do
			systemctl disable "$b" 2>/dev/null || true
			! systemctl is-enabled --quiet "$b" 2>/dev/null || { echo "HATA: $b hala etkin" >&2; exit 1; }
		done
		# Acilis sonrasi arka plan bakim zamanlayicilari maskelenir: dusuk bellek hedefi ve ani
		# IO/CPU yuklenmesini onler. Yalniz zamanlayicilar; 'apt'/'man' elle, Magaza guncelleme calisir.
		for z in apt-daily.timer apt-daily-upgrade.timer man-db.timer; do
			systemctl mask "$z" 2>/dev/null || true
			[ "$(readlink /etc/systemd/system/$z 2>/dev/null)" = /dev/null ] || { echo "HATA: $z maskelenemedi" >&2; exit 1; }
		done
		# Simge onbellegi (arac varsa)
		if command -v gtk-update-icon-cache >/dev/null 2>&1; then
			gtk-update-icon-cache -f -t /usr/share/icons/hicolor || { echo "HATA: hicolor simge onbellegi guncellenemedi" >&2; exit 1; }
		fi
	fi

	# Kurtarma: imaj derlemesi sirasinda kurtarma noktasi olusmamis olmali
	if [ -d "$r/var/lib/carotos-kurtarma/noktalar" ] && [ -n "$(ls -A "$r/var/lib/carotos-kurtarma/noktalar")" ]; then
		echo "HATA: imajin icinde kurtarma noktasi olusmus (apt kancasi chroot'ta calismis)" >&2
		exit 1
	fi
}

Main() {
	# 1) Surum isaretcisi
	printf 'CarotOS-AUL\nrelease=%s\nboard=%s\nfamily=%s\narch=%s\ndesktop=%s\n' \
		"$RELEASE" "$BOARD" "$LINUXFAMILY" "$ARCH" "$BUILD_DESKTOP" > /etc/carotos-aul-release
	chmod 644 /etc/carotos-aul-release

	# 1b) Kimlik: userpatches/overlay/surum.json TEK kaynaktir. Armbian'in base-files paketi /etc/os-release'i
	# onbellekteki eski markayla birakabiliyor (2026-10-16'da yakalandi), bu yuzden kimlik burada yazilir
	# ve dogrulanir. ID=debian ve VERSION_ID bilerek degistirilmez (kurulum betikleri Debian 13 bekler);
	# NAME/VERSION/PRETTY_NAME ve /etc/lsb-release CarotOS'u gosterir (fastfetch, hardinfo, lsb_release).
	SURUM_JSON="${OVERLAY_KOK:-/tmp/overlay}/surum.json"
	[ -f "$SURUM_JSON" ] || { echo "HATA: surum.json yok: $SURUM_JSON" >&2; exit 1; }
	surum_oku() { python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1],encoding="utf-8"))[sys.argv[2]])' "$SURUM_JSON" "$1"; }
	K_AD=$(surum_oku ad); K_SURUM=$(surum_oku surum); K_URL=$(surum_oku url)
	K_DESTEK=$(surum_oku destek_url); K_HATA=$(surum_oku hata_url)
	for v in K_AD K_SURUM K_URL K_DESTEK K_HATA; do
		[ -n "${!v}" ] || { echo "HATA: surum.json: $v bos" >&2; exit 1; }
	done
	K_PRETTY="$K_AD $K_SURUM"
	OSR="${HEDEF:-}/etc/os-release"
	sed -i -e "s|^PRETTY_NAME=.*|PRETTY_NAME=\"$K_PRETTY\"|" \
		-e "s|^ARMBIAN_PRETTY_NAME=.*|ARMBIAN_PRETTY_NAME=\"$K_PRETTY\"|" \
		-e "s|^HOME_URL=.*|HOME_URL=\"$K_URL\"|" \
		-e "s|^SUPPORT_URL=.*|SUPPORT_URL=\"$K_DESTEK\"|" \
		-e "s|^BUG_REPORT_URL=.*|BUG_REPORT_URL=\"$K_HATA\"|" \
		-e "s|^NAME=.*|NAME=\"$K_AD\"|" \
		-e "s|^VERSION=.*|VERSION=\"$K_SURUM (Debian 13 $RELEASE)\"|" \
		-e "s|^CAROTOS_AUL_VERSION=.*|CAROTOS_AUL_VERSION=\"$K_SURUM\"|" "$OSR"
	grep -q '^CAROTOS_AUL_VERSION=' "$OSR" || printf 'CAROTOS_AUL_VERSION="%s"\n' "$K_SURUM" >> "$OSR"
	printf '%s %s \\l\n\n' "$K_AD" "$K_SURUM" > "${HEDEF:-}/etc/issue"
	printf '%s %s\n' "$K_AD" "$K_SURUM" > "${HEDEF:-}/etc/issue.net"
	printf 'version=%s\n' "$K_SURUM" >> "${HEDEF:-}/etc/carotos-aul-release"
	install -D -m 644 "$SURUM_JSON" "${HEDEF:-}/usr/share/carotos-aul/surum.json"
	grep -qx "PRETTY_NAME=\"$K_PRETTY\"" "$OSR" || { echo "HATA: os-release PRETTY_NAME yazilamadi" >&2; exit 1; }
	grep -qx "CAROTOS_AUL_VERSION=\"$K_SURUM\"" "$OSR" || { echo "HATA: os-release CAROTOS_AUL_VERSION yazilamadi" >&2; exit 1; }
	grep -qx "HOME_URL=\"$K_URL\"" "$OSR" || { echo "HATA: os-release HOME_URL yazilamadi" >&2; exit 1; }
	grep -qx "NAME=\"$K_AD\"" "$OSR" || { echo "HATA: os-release NAME yazilamadi" >&2; exit 1; }
	grep -qx "ID=debian" "$OSR" || { echo "HATA: os-release ID debian olmali (uyumluluk)" >&2; exit 1; }
	printf 'DISTRIB_ID="CarotOS"\nDISTRIB_RELEASE="%s"\nDISTRIB_CODENAME=%s\nDISTRIB_DESCRIPTION="%s"\n' "$K_SURUM" "$RELEASE" "$K_PRETTY" > "${HEDEF:-}/etc/lsb-release"
	grep -qx "DISTRIB_DESCRIPTION=\"$K_PRETTY\"" "${HEDEF:-}/etc/lsb-release" || { echo "HATA: lsb-release yazilamadi" >&2; exit 1; }
	# fastfetch: ID=debian oldugu icin logo sistem ayarindan gelir (overlay: etc/xdg/fastfetch)
	if [ -d "${OVERLAY_KOK:-/tmp/overlay}/rootfs" ]; then
		grep -q kaplumbaga.txt "${OVERLAY_KOK:-/tmp/overlay}/rootfs/etc/xdg/fastfetch/config.jsonc" || { echo "HATA: fastfetch logo ayari yok" >&2; exit 1; }
	fi

	# 2) overlay/rootfs altindaki her sey imajin kokune kopyalanir
	if [ -d /tmp/overlay/rootfs ]; then
		overlay_kur
	fi

	# 2a) CarotOS 1.4.4.1 uygulamalarinin dosya disindaki kurulumu (baglanti, kullanici, birim)
	uygulama_kur

	# 2b) Python bayt kodu onbellegi imaja girmez (userpatches VM'de calistirilinca olusabiliyor).
	# Kalirsa build basarisiz olur.
	find "${HEDEF:-}/opt" \( -name '__pycache__' -o -name '*.pyc' \) -prune -exec rm -rf {} + 2>/dev/null || true
	n=$(find "${HEDEF:-}/opt" \( -name '__pycache__' -o -name '*.pyc' \) 2>/dev/null | wc -l)
	[ "$n" = "0" ] || { echo "HATA: /opt altinda $n bayt kodu kalintisi kaldi" >&2; exit 1; }

	# 3) Turkce locale (Karsilama Sihirbazi Turkce secimi icin). Varsayilan dil
	# en_US kalir; tr_TR yalnizca kullanici secerse ~/.xsessionrc ile devreye girer.
	# Uretilemezse build basarisiz olur (sessizce calismayan bir secenek olmasin).
	sed -i 's/^# *\(tr_TR\.UTF-8 UTF-8\)/\1/' /etc/locale.gen
	locale-gen
	locale -a | grep -qi '^tr_TR\.utf-\?8$' || { echo "HATA: tr_TR.UTF-8 uretilemedi" >&2; exit 1; }

	# 3b) Klavye: Turkce Q (konsol ve X). /etc/default/keyboard konsolu ve Debian'in udev kuralini
	# (64-xorg-xkb.rules) besler; xorg.conf.d dosyasi X'in udev'den bagimsiz da Turkce acmasini saglar.
	# Neden: 2026-12-09 donanim testinde X oturumunda klavye US geldi. Degistirmek: setxkbmap / bu dosyalar.
	KB="${HEDEF:-}/etc/default/keyboard"
	if [ -f "$KB" ]; then
		sed -i -e 's/^XKBLAYOUT=.*/XKBLAYOUT="tr"/' -e 's/^XKBVARIANT=.*/XKBVARIANT=""/' "$KB"
	else
		printf 'XKBMODEL="pc105"
XKBLAYOUT="tr"
XKBVARIANT=""
XKBOPTIONS=""
BACKSPACE="guess"
' > "$KB"
	fi
	grep -qx 'XKBLAYOUT="tr"' "$KB" || { echo "HATA: klavye duzeni tr yapilamadi" >&2; exit 1; }
	install -d "${HEDEF:-}/etc/X11/xorg.conf.d"
	printf 'Section "InputClass"
	Identifier "carotos-klavye"
	MatchIsKeyboard "on"
	Option "XkbLayout" "tr"
EndSection
' \
		> "${HEDEF:-}/etc/X11/xorg.conf.d/00-keyboard.conf"

	# 3c) Bellek (hedef: masaustunde <=250 MB). 2026-12-09 donanim olcumu 456 MB idi.
	# - rsyslog kapatilir: journald zaten tutuyor; ikisi ayni kayitlari ramlog'a (RAM) cift yaziyordu.
	# - journald boyutu sinirlanir. - zram swap 8 GB'in %50'si yerine %25 (tablo yuku RAM'de).
	if [ -z "${HEDEF:-}" ]; then
		systemctl disable rsyslog.service 2>/dev/null || true
		! systemctl is-enabled --quiet rsyslog.service 2>/dev/null || { echo "HATA: rsyslog hala etkin" >&2; exit 1; }
	fi
	install -d "${HEDEF:-}/etc/systemd/journald.conf.d"
	printf '[Journal]
SystemMaxUse=16M
RuntimeMaxUse=16M
ForwardToSyslog=no
' > "${HEDEF:-}/etc/systemd/journald.conf.d/carotos-bellek.conf"
	ZC="${HEDEF:-}/etc/default/armbian-zram-config"
	if [ -f "$ZC" ]; then
		# Armbian'in dosyasi satir sonu olmadan biter; eklenen satir son satira yapismasin.
		sed -i '/^ZRAM_PERCENTAGE=/d' "$ZC"; [ -z "$(tail -c1 "$ZC")" ] || echo >> "$ZC"
		echo 'ZRAM_PERCENTAGE=12' >> "$ZC"
		grep -qx 'ZRAM_PERCENTAGE=12' "$ZC" || { echo "HATA: zram ayari yazilamadi" >&2; exit 1; }
	fi
	# Ekran: cizim modu oturumda secilir (carotos-oturum -> startx -- -config carotos-ekran-{gpu,cpu}.conf).
	# otomatik: panthor (Mali-G610) hazirsa GPU/glamor, degilse islemci; GPU oturumu cokerse islemciye doner.
	grep -q 'Option "AccelMethod" "glamor"' "${HEDEF:-}/etc/X11/carotos-ekran-gpu.conf" || { echo "HATA: Xorg GPU ayari yok" >&2; exit 1; }
	grep -q 'Option "AccelMethod" "none"' "${HEDEF:-}/etc/X11/carotos-ekran-cpu.conf" || { echo "HATA: Xorg islemci ayari yok" >&2; exit 1; }
	[ ! -e "${HEDEF:-}/etc/X11/xorg.conf.d/20-carotos-ekran.conf" ] || { echo "HATA: eski xorg.conf.d/20-carotos-ekran.conf duruyor (oturum secimini ezer)" >&2; exit 1; }
	grep -qx 'otomatik' "${HEDEF:-}/etc/carotos/grafik" || { echo "HATA: /etc/carotos/grafik varsayilani yok" >&2; exit 1; }
	grep -q 'carotos-ekran-\$1.conf' "${HEDEF:-}/usr/local/bin/carotos-oturum" || { echo "HATA: carotos-oturum cizim modunu secmiyor" >&2; exit 1; }
	for f in carotos-grafik carotos-kompozitor; do
		[ -x "${HEDEF:-}/usr/local/bin/$f" ] || { echo "HATA: /usr/local/bin/$f yok" >&2; exit 1; }
	done
	grep -q '^vsync = true;' "${HEDEF:-}/etc/xdg/picom/carotos.conf" || { echo "HATA: picom vsync acik degil" >&2; exit 1; }
	grep -q 'GPU_MIN=600000000' "${HEDEF:-}/usr/local/bin/carotos-performans" && grep -q 'CPU_MIN=1008000' "${HEDEF:-}/usr/local/bin/carotos-performans" || { echo "HATA: carotos-performans frekans tabanlari yok" >&2; exit 1; }
	# Widget'lar: program calistirilabilir, IceWM katman kurali var
	[ -x "${HEDEF:-}/opt/carotos/widget/carotos-widget.py" ] || { echo "HATA: carotos-widget.py calistirilabilir degil" >&2; exit 1; }
	grep -q '^carotos-widget-kart.ignoreTaskBar: 1' "${HEDEF:-}/etc/X11/icewm/winoptions" && grep -q '^carotos-widget-kart.layer: Below' "${HEDEF:-}/etc/X11/icewm/winoptions" || { echo "HATA: widget winoptions yok" >&2; exit 1; }
	# Islemci yoneticisi: schedutil (overlay: tmpfiles.d/carotos-cpu.conf).
	grep -q 'scaling_governor - - - - schedutil' "${HEDEF:-}/etc/tmpfiles.d/carotos-cpu.conf" || { echo "HATA: cpu yonetici ayari yok" >&2; exit 1; }
	# min_free_kbytes: THP'nin 44 MB'lik rezervi `free` used'a eklenmesin (overlay: sysctl.d/99-carotos-bellek.conf).
	grep -qx 'vm.min_free_kbytes = 16384' "${HEDEF:-}/etc/sysctl.d/99-carotos-bellek.conf" || { echo "HATA: bellek sysctl ayari yok" >&2; exit 1; }
	# USB izleyici: kalici Python yerine kabuk dongusu.
	[ -x "${HEDEF:-}/usr/local/bin/carotos-usb-izle" ] || { echo "HATA: carotos-usb-izle yok/calistirilamaz" >&2; exit 1; }
	if grep -q 'carotos-usb-check.py --monitor' "${HEDEF:-}/etc/X11/icewm/startup"; then echo "HATA: startup hala kalici USB izleyiciyi baslatiyor" >&2; exit 1; fi

	# 3c2) Donma onlemi: kirli sayfa siniri (overlay: sysctl.d/99-carotos-disk.conf). Tani araci: carotos-rapor.
	grep -qx 'vm.dirty_bytes = 50331648' "${HEDEF:-}/etc/sysctl.d/99-carotos-disk.conf" || { echo "HATA: disk sysctl ayari yok" >&2; exit 1; }
	[ -x "${HEDEF:-}/usr/local/sbin/carotos-rapor" ] || { echo "HATA: carotos-rapor yok ya da calistirilabilir degil" >&2; exit 1; }
	# Saat dilimi: Europe/Istanbul. 2026-12-16 kart testinde imaj UTC geliyordu (saat 3 saat geri).
	# firstlogin PRESET_TIMEZONE'u uygulamasa da dogru olsun. Saat esitleme: chrony (NetworkManager yigini).
	if [ -z "${HEDEF:-}" ]; then
		[ -f /usr/share/zoneinfo/Europe/Istanbul ] || { echo "HATA: tzdata Europe/Istanbul yok" >&2; exit 1; }
	fi
	ln -sf /usr/share/zoneinfo/Europe/Istanbul "${HEDEF:-}/etc/localtime"
	echo "Europe/Istanbul" > "${HEDEF:-}/etc/timezone"
	[ "$(readlink "${HEDEF:-}/etc/localtime")" = /usr/share/zoneinfo/Europe/Istanbul ] && grep -qx 'Europe/Istanbul' "${HEDEF:-}/etc/timezone" \
		|| { echo "HATA: saat dilimi ayarlanamadi" >&2; exit 1; }
	if [ -z "${HEDEF:-}" ]; then
		systemctl is-enabled chrony >/dev/null 2>&1 || { echo "HATA: chrony etkin degil (saat esitleme)" >&2; exit 1; }
	fi

	# 3c3) Panel, fastfetch ve kompozitor (2026-12-16): panel 44 px (start.png 39 px), tepsi yardimcisi, fastfetch sarmalayicisi.
	[ -x "${HEDEF:-}/usr/local/bin/fastfetch" ] || { echo "HATA: fastfetch sarmalayicisi yok" >&2; exit 1; }
	[ -x "${HEDEF:-}/usr/local/bin/carotos-panel-tepsi" ] || { echo "HATA: carotos-panel-tepsi yok ya da calistirilamaz" >&2; exit 1; }
	! grep -v '^[[:space:]]*//' "${HEDEF:-}/etc/xdg/fastfetch/config.jsonc" | grep -q '"cputemp"' || { echo "HATA: fastfetch ayarinda gecersiz cputemp modulu" >&2; exit 1; }
	[ -f "${HEDEF:-}/etc/skel/.config/lxterminal/lxterminal.conf" ] || { echo "HATA: lxterminal varsayilan boyut ayari yok" >&2; exit 1; }
	# xterm paketi lxterm'i oncelik 30 ile kaydeder, lxterminal 20'de kalir: varsayilan terminal beyaz xterm olur (imaj 26-29).
	if [ -z "${HEDEF:-}" ]; then
		update-alternatives --set x-terminal-emulator /usr/bin/lxterminal || { echo "HATA: varsayilan terminal lxterminal yapilamadi" >&2; exit 1; }
		[ "$(readlink /etc/alternatives/x-terminal-emulator)" = /usr/bin/lxterminal ] || { echo "HATA: varsayilan terminal lxterminal degil" >&2; exit 1; }
	fi
	# Komut satirinda kullanici@makine ve klasor yolu acik mavi (256 renk, 75); standart mavi siyah zeminde cok koyu.
	if [ -z "${HEDEF:-}" ]; then
		sed -i '/PS1=/s/01;3[24]m/01;38;5;75m/g' /etc/skel/.bashrc
		grep -qF '\[\033[01;38;5;75m\]\u@\h' /etc/skel/.bashrc || { echo "HATA: komut satiri rengi acik mavi yapilamadi" >&2; exit 1; }
	fi
	grep -q -- '--panel' "${HEDEF:-}/etc/X11/icewm/menu" || { echo "HATA: Panel Ayarlari menu girdisi yok" >&2; exit 1; }
	grep -q carotos-panel-tepsi "${HEDEF:-}/etc/X11/icewm/startup" || { echo "HATA: startup tepsi yardimcisini cagirmiyor" >&2; exit 1; }
	[ -x "${HEDEF:-}/usr/local/bin/carotos-tepsi" ] || { echo "HATA: carotos-tepsi yok ya da calistirilamaz" >&2; exit 1; }
	python3 -I -c 'import ast,sys; ast.parse(open(sys.argv[1],encoding="utf-8").read())' "${HEDEF:-}/usr/local/bin/carotos-tepsi" || { echo "HATA: carotos-tepsi sozdizimi bozuk" >&2; exit 1; }
	grep -q 'carotos-tepsi --tepsi' "${HEDEF:-}/usr/local/bin/carotos-panel-tepsi" || { echo "HATA: carotos-panel-tepsi carotos-tepsi'yi baslatmiyor" >&2; exit 1; }
	grep -q 'carotos-tepsi --ses-penceresi' "${HEDEF:-}/etc/X11/icewm/menu" || { echo "HATA: menude Ses Duzeyi girdisi yok" >&2; exit 1; }
	grep -q 'carotos-tepsi --bluetooth' "${HEDEF:-}/etc/X11/icewm/menu" || { echo "HATA: menude Bluetooth girdisi yok" >&2; exit 1; }
	grep -q 'XF86AudioRaiseVolume.*carotos-tepsi --ses' "${HEDEF:-}/etc/X11/icewm/keys" || { echo "HATA: ses tuslari carotos-tepsi'ye bagli degil" >&2; exit 1; }
	for s in 16 22 24; do for a in ses-sessiz ses-dusuk ses-orta ses-yuksek ses-yok bt-acik bt-kapali bt-bagli bt-yok; do
		[ -f "${HEDEF:-}/usr/share/icons/hicolor/${s}x${s}/status/carotos-tepsi-$a.png" ] || { echo "HATA: tepsi simgesi yok: ${s}px $a" >&2; exit 1; }
	done; done
	# Ag simgesi (nm-applet yerine carotos-tepsi; geri donus panel.conf ag_nmapplet=1)
	[ -f "${HEDEF:-}/usr/local/lib/carotos-tepsi/carotos_tepsi.py" ] || { echo "HATA: carotos-tepsi modulu yok" >&2; exit 1; }
	python3 -I -c 'import ast,sys; ast.parse(open(sys.argv[1],encoding="utf-8").read())' "${HEDEF:-}/usr/local/lib/carotos-tepsi/carotos_tepsi.py" || { echo "HATA: carotos_tepsi.py sozdizimi bozuk" >&2; exit 1; }
	grep -q 'ag_nmapplet' "${HEDEF:-}/usr/local/bin/carotos-panel-tepsi" || { echo "HATA: panel-tepsi eski (ag secenegi yok)" >&2; exit 1; }
	grep -q 'carotos-tepsi --ag' "${HEDEF:-}/etc/X11/icewm/menu" || { echo "HATA: menude Ag Baglantilari girdisi yok" >&2; exit 1; }
	for s in 16 22 24; do for a in kablolu kablo-yok baglaniyor baglaniyor-wifi wifi-yok wifi-kapali kapali yok wifi-1 wifi-2 wifi-3 wifi-4 wifi-1-kilit wifi-2-kilit wifi-3-kilit wifi-4-kilit; do
		[ -f "${HEDEF:-}/usr/share/icons/hicolor/${s}x${s}/status/carotos-tepsi-ag-$a.png" ] || { echo "HATA: ag simgesi yok: ${s}px $a" >&2; exit 1; }
	done; done
	# Hafif Mod / Konfor Modu + Magaza Servisler
	[ -f "${HEDEF:-}/opt/carotos/ortak/carotos_servisler.py" ] || { echo "HATA: /opt/carotos/ortak/carotos_servisler.py yok" >&2; exit 1; }
	[ -x "${HEDEF:-}/usr/local/bin/carotos-mod" ] || { echo "HATA: carotos-mod yok ya da calistirilabilir degil" >&2; exit 1; }
	[ -f "${HEDEF:-}/etc/skel/.config/carotos/masaustu-kapali" ] || { echo "HATA: varsayilan Hafif Mod bayragi (skel masaustu-kapali) yok" >&2; exit 1; }
	grep -qx 'hafif' "${HEDEF:-}/etc/skel/.config/carotos/mod" || { echo "HATA: skel mod dosyasi 'hafif' degil" >&2; exit 1; }
	WPH=$(sed -n 's/^DesktopBackgroundImage="\(.*\)"$/\1/p' "${HEDEF:-}/etc/skel/.config/icewm/prefoverride")
	[ -n "$WPH" ] && [ -f "${HEDEF:-}$WPH" ] || { echo "HATA: Hafif Mod duvar kagidi (skel icewm prefoverride) yok: $WPH" >&2; exit 1; }
	python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import carotos_servisler as servisler; assert servisler.PAKET_IZINLI and servisler.mod_oku' "${HEDEF:-}/opt/carotos/ortak" || { echo "HATA: servisler.py yuklenemiyor" >&2; exit 1; }
	# Performans (kart olcumu 2026-12-17): carotos-performans.service armbian-hardware-optimize'dan sonra
	[ -x "${HEDEF:-}/usr/local/bin/carotos-performans" ] || { echo "HATA: carotos-performans yok" >&2; exit 1; }
	[ "$(readlink "${HEDEF:-}/etc/systemd/system/multi-user.target.wants/carotos-performans.service")" = "../carotos-performans.service" ] || { echo "HATA: carotos-performans.service etkin degil" >&2; exit 1; }
	grep -q 'Pin-Priority: -1' "${HEDEF:-}/etc/apt/preferences.d/carotos-firmware" && grep -q 'firmware-realtek' "${HEDEF:-}/etc/apt/preferences.d/carotos-firmware" || { echo "HATA: firmware apt kilidi yok" >&2; exit 1; }
	grep -q 'carotos-kompozitor baslat' "${HEDEF:-}/etc/X11/icewm/startup" || { echo "HATA: startup kompozitoru baslatmiyor" >&2; exit 1; }
	grep -q 'taskset -a -p -c 4-7' "${HEDEF:-}/etc/X11/icewm/startup" || { echo "HATA: startup X'i buyuk cekirdeklere sabitlemiyor" >&2; exit 1; }
	[ -f "${HEDEF:-}/etc/xdg/picom/carotos.conf" ] && grep -q 'backend = "glx"' "${HEDEF:-}/etc/xdg/picom/carotos-gpu.conf" || { echo "HATA: picom ayarlari eksik" >&2; exit 1; }
	python3 -I -c 'import struct,sys;d=open(sys.argv[1],"rb").read(24);sys.exit(0 if struct.unpack(">II",d[16:24])[1]==39 else 1)' "${HEDEF:-}/usr/share/icewm/themes/CarotOS/taskbar/start.png" \
		|| { echo "HATA: start.png yuksekligi 39 degil (panel 44 px olmaz, cizgiler kayar)" >&2; exit 1; }
	# Bluetooth kulaklik (BlueALSA): hizmet yalniz a2dp-source ile calisir, cikis gecisi carotos-tepsi'de
	# baslat menusu 11 dilde: her adin cevirisi tanimli olmali, IceWM temasinda Cince/Japonca ve Hintce tipler olmali
	python3 -IB - "${HEDEF:-}" <<-'MENU' || { echo "HATA: baslat menusu cevirisi eksik (/opt/carotos/ortak/menu_dili.py)" >&2; exit 1; }
	import sys
	kok = sys.argv[1]
	sys.path.insert(0, kok + "/opt/carotos/ortak")
	import dil, menu_dili
	kotu = [ad for d in menu_dili.DOSYALAR for ad in menu_dili.bilinmeyenler(open(kok + "/etc/X11/icewm/" + d, encoding="utf-8").read())]
	kotu += [k + ": " + m["en"] for m in menu_dili.ADLAR.values() for k in ("de", "ru", "es", "pt", "fr", "ar", "ja", "zh", "hi") if dil.ceviri(m["en"], k) is None]
	if kotu:
	    print("cevrilmemis:", kotu, file=sys.stderr)
	sys.exit(1 if kotu else 0)
	MENU
	grep -q '^MenuFontNameXft=.*Droid Sans Fallback.*Lohit Devanagari' "${HEDEF:-}/usr/share/icewm/themes/CarotOS/default.theme" || { echo "HATA: IceWM temasinda Cince/Japonca/Hintce yazi tipi yok" >&2; exit 1; }
	grep -q 'ortak/menu_dili.py' "${HEDEF:-}/usr/local/bin/carotos-oturum" || { echo "HATA: carotos-oturum menu dilini uygulamiyor" >&2; exit 1; }
	grep -qx 'ExecStart=/usr/bin/bluealsa -S -p a2dp-source --keep-alive=5' "${HEDEF:-}/etc/systemd/system/bluealsa.service.d/carotos.conf" || { echo "HATA: bluealsa.service.d/carotos.conf yok ya da eski" >&2; exit 1; }
	grep -q 'class BtSesIzleyici' "${HEDEF:-}/usr/local/lib/carotos-tepsi/carotos_tepsi.py" || { echo "HATA: carotos-tepsi eski (Bluetooth ses cikisi yok)" >&2; exit 1; }
	if [ -z "${HEDEF:-}" ]; then
		[ -x /usr/bin/fastfetch ] || { echo "HATA: /usr/bin/fastfetch yok" >&2; exit 1; }
		for k in bluealsa bluealsa-cli; do command -v "$k" >/dev/null 2>&1 || { echo "HATA: $k yok (bluez-alsa-utils)" >&2; exit 1; }; done
		ls /usr/lib/aarch64-linux-gnu/alsa-lib/libasound_module_{pcm,ctl}_bluealsa.so >/dev/null 2>&1 || { echo "HATA: ALSA BlueALSA eklentisi yok (libasound2-plugin-bluez)" >&2; exit 1; }
		# bluealsa-aplay: telefondan gelen sesi calar; kullanilmiyor
		systemctl disable bluealsa-aplay.service >/dev/null 2>&1 || true
		systemctl enable bluealsa.service >/dev/null 2>&1 || { echo "HATA: bluealsa.service etkinlestirilemedi" >&2; exit 1; }
		[ -L /etc/systemd/system/bluetooth.target.wants/bluealsa.service ] || { echo "HATA: bluealsa.service bluetooth.target'a bagli degil" >&2; exit 1; }
		[ ! -e /etc/systemd/system/bluetooth.target.wants/bluealsa-aplay.service ] || { echo "HATA: bluealsa-aplay hala etkin" >&2; exit 1; }
		for k in amixer aplay alsamixer rfkill bluetoothctl lxterminal; do command -v "$k" >/dev/null 2>&1 || { echo "HATA: $k yok (carotos-tepsi gerektirir)" >&2; exit 1; }; done
		! dpkg -s volumeicon-alsa >/dev/null 2>&1 || { echo "HATA: volumeicon-alsa hala kurulu" >&2; exit 1; }
		ls /usr/lib/aarch64-linux-gnu/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader*svg* >/dev/null 2>&1 || { echo "HATA: GTK SVG yukleyicisi (librsvg2-common) yok" >&2; exit 1; }
		command -v nm-connection-editor >/dev/null 2>&1 || { echo "HATA: nm-connection-editor yok (network-manager-gnome)" >&2; exit 1; }
		rm -rf /usr/local/lib/carotos-tepsi/__pycache__
		python3 -m compileall -q --invalidation-mode checked-hash /usr/local/lib/carotos-tepsi || { echo "HATA: carotos-tepsi .pyc uretilemedi" >&2; exit 1; }
		ls /usr/local/lib/carotos-tepsi/__pycache__/carotos_tepsi.cpython-*.pyc >/dev/null 2>&1 || { echo "HATA: carotos-tepsi .pyc yok" >&2; exit 1; }
		# CPU: armbian-hardware-optimize bu dosyayi okur (ENABLE'a bakmaz). ondemand+408 MHz -> schedutil+1008 MHz
		[ -f /etc/default/cpufrequtils ] || { echo "HATA: /etc/default/cpufrequtils yok" >&2; exit 1; }
		sed -i 's/^GOVERNOR=.*/GOVERNOR=schedutil/; s/^MIN_SPEED=.*/MIN_SPEED=1008000/' /etc/default/cpufrequtils
		grep -qx 'GOVERNOR=schedutil' /etc/default/cpufrequtils && grep -qx 'MIN_SPEED=1008000' /etc/default/cpufrequtils || { echo "HATA: cpufrequtils ayari yazilamadi" >&2; exit 1; }
		# GPU firmware (armbian-firmware) yerinde olmali; firmware-realtek KURULMAZ (cakisir, bkz. preferences.d)
		[ -f /usr/lib/firmware/arm/mali/arch10.8/mali_csffw.bin ] || { echo "HATA: Mali GPU firmware yok" >&2; exit 1; }
		! dpkg -s firmware-realtek >/dev/null 2>&1 || { echo "HATA: firmware-realtek kurulu (armbian-firmware ile cakisir)" >&2; exit 1; }
		# Realtek USB Bluetooth: armbian-firmware'de olmayan rtl_bt dosyalari overlay'den gelir
		# (Debian firmware-realtek 20250410-2'den; paket KURULMAZ, cakisir). Bkz. /usr/share/doc/carotos-rtl-bt
		for f in rtl8761bu_fw.bin rtl8761b_fw.bin rtl8821a_fw.bin rtl8852btu_fw.bin; do
			[ -s "/usr/lib/firmware/rtl_bt/$f" ] || { echo "HATA: Realtek BT firmware yok: $f" >&2; exit 1; }
		done
		[ -f /usr/lib/firmware/arm/mali/arch10.8/mali_csffw.bin ] || { echo "HATA: Mali GPU firmware rtl_bt adiminda kayboldu" >&2; exit 1; }
		command -v picom >/dev/null 2>&1 || { echo "HATA: picom kurulu degil" >&2; exit 1; }
	fi

	# 3d) Yan USB 2.0 portu: OTG denetleyicisini host'a alan overlay (kaynak: userpatches/dts/carotos-otg-host.dts,
	# derlenmis hali overlay/rootfs/boot/overlay-user/). armbianEnv.txt bu asamada var; Armbian sonra yalnizca
	# rootdev/rootfstype satirlarini ekler.
	AE="${HEDEF:-}/boot/armbianEnv.txt"
	[ -f "${HEDEF:-}/boot/overlay-user/carotos-otg-host.dtbo" ] || { echo "HATA: carotos-otg-host.dtbo yok" >&2; exit 1; }
	[ -f "$AE" ] || { echo "HATA: armbianEnv.txt yok: $AE" >&2; exit 1; }
	if grep -q '^user_overlays=' "$AE"; then
		grep -q '^user_overlays=.*carotos-otg-host' "$AE" || sed -i 's/^user_overlays=.*/& carotos-otg-host/' "$AE"
	else
		echo 'user_overlays=carotos-otg-host' >> "$AE"
	fi
	grep -q '^user_overlays=.*carotos-otg-host' "$AE" || { echo "HATA: user_overlays yazilamadi" >&2; exit 1; }

	# 3e) Giris: greetd + tuigreet, OTOMATIK GIRIS YOK. Eski tty1 otomatik startx kaldirildi.
	# Ilk acilista greetd KAPALI kalir: tty1'i Armbian'in ilk kurulum sihirbazi (root/1234 girisi) kullanir.
	# Sihirbaz bitince /etc/profile.d/carotos-aul-ilk-acilis.sh -> carotos-ilk-acilis greetd'i etkinlestirir
	# (tek seferlik), sonraki acilislar dogrudan giris ekraniyla gelir. Neden "enable"i calisma zamanina biraktik:
	# systemd'de Conflicts=getty@tty1, greetd'in ConditionPathExists'i basarisiz olsa bile getty'yi durdurabilir
	# (islem kuyrugunda Conflicts kosuldan once uygulanir); ilk acilista etkin birim olmamasi en guvenli yol. (Debian greetd paketi kendini kurulumda etkinlestirir; asagida kapatilir.)
	GC="${HEDEF:-}/etc/greetd/config.toml"
	[ -f "$GC" ] || { echo "HATA: greetd config.toml yok: $GC" >&2; exit 1; }
	python3 -I -c '
import sys, tomllib
d = tomllib.load(open(sys.argv[1], "rb"))
assert d["terminal"]["vt"] == 1
assert d["default_session"]["user"] == "_greetd"
c = d["default_session"]["command"]
assert "tuigreet" in c and "carotos-oturum" in c
' "$GC" || { echo "HATA: greetd config.toml gecersiz (vt=1, _greetd, tuigreet, carotos-oturum bekleniyor)" >&2; exit 1; }
	for f in /usr/local/bin/carotos-oturum /usr/local/bin/carotos-ilk-acilis; do
		[ -x "${HEDEF:-}$f" ] || { echo "HATA: $f yok ya da calistirilabilir degil" >&2; exit 1; }
	done
	[ -f "${HEDEF:-}/etc/profile.d/carotos-aul-ilk-acilis.sh" ] || { echo "HATA: carotos-aul-ilk-acilis.sh yok" >&2; exit 1; }
	rm -f "${HEDEF:-}/etc/profile.d/carotos-aul-startx.sh"
	[ ! -e "${HEDEF:-}/etc/profile.d/carotos-aul-startx.sh" ] || { echo "HATA: eski tty1 otomatik startx kaldirilamadi" >&2; exit 1; }
	install -d -m 755 "${HEDEF:-}/etc/systemd/system/greetd.service.d" "${HEDEF:-}/var/lib/carotos-aul"
	printf '[Unit]\nAfter=getty@tty1.service\nConflicts=getty@tty1.service\n' \
		> "${HEDEF:-}/etc/systemd/system/greetd.service.d/carotos-vt1.conf"
	grep -qx 'Conflicts=getty@tty1.service' "${HEDEF:-}/etc/systemd/system/greetd.service.d/carotos-vt1.conf" || { echo "HATA: greetd vt1 birim ayari yazilamadi" >&2; exit 1; }
	if [ -z "${HEDEF:-}" ]; then
		getent passwd _greetd >/dev/null || { echo "HATA: _greetd kullanicisi yok (greetd paketi kurulmamis?)" >&2; exit 1; }
		systemctl disable greetd.service 2>/dev/null || true
		! systemctl is-enabled --quiet greetd.service 2>/dev/null || { echo "HATA: greetd.service etkin (ilk acilista kapali olmali)" >&2; exit 1; }
		[ ! -e /etc/systemd/system/display-manager.service ] || { echo "HATA: display-manager.service baglantisi kaldi" >&2; exit 1; }
		# Ilk acilis konsolu: tty1 getty'si durmaksizin etkin kalmali (sihirbaza giris)
		[ -L /etc/systemd/system/getty.target.wants/getty@tty1.service ] || { echo "HATA: getty@tty1 etkin degil (ilk kurulum sihirbazina ulasilamaz)" >&2; exit 1; }
		# Etkinlestirme sirasinda greetd'in graphical.target'ten cekilmesi icin varsayilan hedef graphical olmali
		[ "$(systemctl get-default)" = "graphical.target" ] || systemctl set-default graphical.target
		[ "$(systemctl get-default)" = "graphical.target" ] || { echo "HATA: varsayilan hedef graphical.target degil" >&2; exit 1; }
	fi

	# 3f) Masaustu (PCManFM), USB (udisks2+polkit), tarayici ve sertifika yardimcisi dosyalari.
	# Dosyalar overlay'den gelir; burada yalnizca varliklari ve icerikleri dogrulanir, Firefox ilkeleri yazilir.
	for f in /etc/xdg/pcmanfm/default/pcmanfm.conf /etc/xdg/libfm/libfm.conf \
		/etc/skel/.config/pcmanfm/default/desktop-items-0.conf /etc/skel/.config/user-dirs.dirs \
		/etc/polkit-1/rules.d/50-carotos-udisks.rules /etc/polkit-1/rules.d/51-carotos-guc.rules \
		/etc/xdg/dunst/dunstrc /usr/share/applications/carotos-sertifika-ekle.desktop \
		/etc/udev/rules.d/98-carotos-aul-sistem-diski.rules; do
		[ -f "${HEDEF:-}$f" ] || { echo "HATA: $f yok" >&2; exit 1; }
	done
	[ -x "${HEDEF:-}/usr/local/bin/carotos-sertifika-ekle" ] || { echo "HATA: carotos-sertifika-ekle yok ya da calistirilabilir degil" >&2; exit 1; }
	# Duvar kagidi dosyasi (masaustu ayari ona isaret ediyor) gercekten var mi?
	WP=$(sed -n 's/^wallpaper=//p' "${HEDEF:-}/etc/skel/.config/pcmanfm/default/desktop-items-0.conf")
	[ -n "$WP" ] && [ -f "${HEDEF:-}$WP" ] || { echo "HATA: duvar kagidi yok: $WP" >&2; exit 1; }
	grep -qx 'terminal=lxterminal' "${HEDEF:-}/etc/xdg/libfm/libfm.conf" || { echo "HATA: libfm.conf terminal ayari yok" >&2; exit 1; }
	# USB'yi udev kurali (noexec) baglar; pcmanfm ikinci kez baglamasin.
	grep -qx 'mount_removable=0' "${HEDEF:-}/etc/xdg/pcmanfm/default/pcmanfm.conf" || { echo "HATA: pcmanfm.conf mount_removable=0 degil" >&2; exit 1; }
	grep -q 'org.freedesktop.udisks2.filesystem-mount' "${HEDEF:-}/etc/polkit-1/rules.d/50-carotos-udisks.rules" || { echo "HATA: udisks polkit kurali eksik" >&2; exit 1; }
	if [ -z "${HEDEF:-}" ]; then
		for b in pcmanfm firefox-esr certutil yad slock fastfetch scrot xarchiver l3afpad viewnior dunst gtk-launch gs; do
			command -v "$b" >/dev/null 2>&1 || { echo "HATA: $b kurulu degil" >&2; exit 1; }
		done
		# Ag: NetworkManager etkin ve netplan tum aygitlari ona devretmis olmali (networkd Armbian geregi acik ama bostadir).
		systemctl is-enabled --quiet NetworkManager.service || { echo "HATA: NetworkManager etkin degil" >&2; exit 1; }
		grep -rqs 'renderer: NetworkManager' /etc/netplan/ || { echo "HATA: netplan NetworkManager'a devredilmemis" >&2; exit 1; }
		command -v nm-applet >/dev/null 2>&1 || { echo "HATA: nm-applet kurulu degil" >&2; exit 1; }
		# Varsayilan tarayici: tek tarayici Firefox (Falkon bilerek yok).
		update-alternatives --set x-www-browser /usr/bin/firefox-esr >/dev/null
		[ "$(readlink -f /etc/alternatives/x-www-browser)" = "$(readlink -f /usr/bin/firefox-esr)" ] || { echo "HATA: x-www-browser firefox-esr degil" >&2; exit 1; }
		if dpkg-query -W -f='${Status}' falkon 2>/dev/null | grep -q installed; then echo "HATA: falkon imajda kurulu" >&2; exit 1; fi
		[ -x /usr/libexec/udisks2/udisksd ] || [ -x /usr/lib/udisks2/udisksd ] || { echo "HATA: udisksd kurulu degil" >&2; exit 1; }
		getent group plugdev >/dev/null || { echo "HATA: plugdev grubu yok (polkit kurali ona dayanir)" >&2; exit 1; }
	fi
	# Firefox ESR kurumsal ilkeleri: telemetri/ilk calistirma sayfalari kapali, Turkce arayuz (kullanici degistirebilir),
	# sistem koklerini ice al. Yol: <firefox-esr>/distribution/policies.json (upstream yolu). Dizin bir baglanti olabilir;
	# cozulerek yazilir. Dogrulama: Firefox'ta about:policies "Active" gostermeli.
	FFD=$(readlink -m "${HEDEF:-}/usr/lib/firefox-esr/distribution")
	[ -n "${HEDEF:-}" ] || [ -d /usr/lib/firefox-esr ] || { echo "HATA: firefox-esr kurulu degil" >&2; exit 1; }
	install -d -m 755 "$FFD"
	printf '%s\n' '{
  "policies": {
    "DisableTelemetry": true,
    "DisableFirefoxStudies": true,
    "DisablePocket": true,
    "DisableAppUpdate": true,
    "DontCheckDefaultBrowser": true,
    "OverrideFirstRunPage": "",
    "OverridePostUpdatePage": "",
    "UserMessaging": {
      "WhatsNew": false,
      "ExtensionRecommendations": false,
      "FeatureRecommendations": false,
      "UrlbarInterventions": false,
      "SkipOnboarding": true,
      "MoreFromMozilla": false
    },
    "Certificates": { "ImportEnterpriseRoots": true },
    "SecurityDevices": { "Add": { "CarotOS sistem sertifikalari": "/usr/lib/aarch64-linux-gnu/pkcs11/p11-kit-trust.so" } },
    "Preferences": {
      "intl.locale.requested": { "Value": "tr,en-US", "Status": "default" }
    }
  }
}' > "$FFD/policies.json"
	chmod 644 "$FFD/policies.json"
	python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1],encoding="utf-8")); assert d["policies"]["DisableTelemetry"] is True' "$FFD/policies.json" \
		|| { echo "HATA: Firefox policies.json gecersiz" >&2; exit 1; }
	# Firefox sistem deposunu p11-kit ile okur: 'carotos-sertifika-ekle --sistem' ile eklenen kok sertifika
	# henuz acilmamis profiller dahil tum Firefox profillerinde gecerli olur (ImportEnterpriseRoots Linux'ta yetmiyor).
	python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1],encoding="utf-8")); assert "p11-kit-trust.so" in json.dumps(d["policies"]["SecurityDevices"])' "$FFD/policies.json" \
		|| { echo "HATA: Firefox SecurityDevices (p11-kit) ilkesi yok" >&2; exit 1; }
	if [ -z "${HEDEF:-}" ]; then
		[ -f /usr/lib/aarch64-linux-gnu/pkcs11/p11-kit-trust.so ] || { echo "HATA: p11-kit-trust.so yok (p11-kit-modules)" >&2; exit 1; }
	fi

	# 3e) U-Boot: Armbian 2026.10 (kartin SPI'sinda calisan surumle ayni taban) + mavi port USB 2.0 yamasi
	# (userpatches/u-boot/v2026.10/carotos-mavi-port-usb2.patch) ve SPI araci. Kart U-Boot'u SPI NOR'dan okur;
	# yamali U-Boot ancak 'sudo carotos-spi-guncelle' ile SPI'ya yazilinca etkili olur.
	# Test kokunde (HEDEF) dosya varsa o da denetlenir.
	[ -x "${HEDEF:-}/usr/local/sbin/carotos-spi-guncelle" ] || { echo "HATA: carotos-spi-guncelle yok ya da calistirilabilir degil" >&2; exit 1; }
	UB="${HEDEF:-}/usr/lib/linux-u-boot-current-orangepi5/u-boot-rockchip-spi.bin"
	if [ -z "${HEDEF:-}" ] || [ -f "$UB" ]; then
		[ -f "$UB" ] || { echo "HATA: $UB yok" >&2; exit 1; }
		grep -qa "CarotOS: mavi port USB 2.0" "$UB" || { echo "HATA: U-Boot SPI imaji CarotOS mavi port yamasini icermiyor" >&2; exit 1; }
		grep -qa "U-Boot 2026\.10" "$UB" || { echo "HATA: U-Boot SPI imaji 2026.10 degil (kartin SPI'sindaki surum)" >&2; exit 1; }
		if grep -qa "U-Boot 2026\.04" "$UB"; then echo "HATA: U-Boot SPI imajinda 2026.04 izi var (eski surume dusurulmez)" >&2; exit 1; fi
		grep -q 'IMZA="CarotOS: mavi port USB 2.0"' "${HEDEF:-}/usr/local/sbin/carotos-spi-guncelle" || { echo "HATA: carotos-spi-guncelle eski imzayi bekliyor" >&2; exit 1; }
		if [ -z "${HEDEF:-}" ]; then command -v flashcp >/dev/null || { echo "HATA: flashcp yok (mtd-utils)" >&2; exit 1; }; fi
	fi

	# 3y) Cyberdeck donanimi: fan (pin 11 PWM14), guc dugmesi, Wi-Fi adlari, mDNS, firmware (2026-12-19).
	[ -f "${HEDEF:-}/boot/overlay-user/carotos-fan-pwm.dtbo" ] || { echo "HATA: carotos-fan-pwm.dtbo yok" >&2; exit 1; }
	grep -q '^user_overlays=.*carotos-fan-pwm' "$AE" || sed -i 's/^user_overlays=.*/& carotos-fan-pwm/' "$AE"
	grep -qx 'user_overlays=.*carotos-otg-host.*carotos-fan-pwm.*' "$AE" || { echo "HATA: user_overlays'e fan overlay'i yazilamadi" >&2; exit 1; }
	[ -x "${HEDEF:-}/usr/local/bin/fan-control" ] && sh -n "${HEDEF:-}/usr/local/bin/fan-control" || { echo "HATA: fan-control yok ya da bozuk" >&2; exit 1; }
	[ -f "${HEDEF:-}/etc/fan-control.conf" ] || { echo "HATA: fan-control.conf yok" >&2; exit 1; }
	[ "$(readlink "${HEDEF:-}/etc/systemd/system/multi-user.target.wants/fan-control.service")" = "../fan-control.service" ] || { echo "HATA: fan-control.service etkin degil" >&2; exit 1; }
	grep -qx 'HandlePowerKey=poweroff' "${HEDEF:-}/etc/systemd/logind.conf.d/carotos-guc-dugmesi.conf" || { echo "HATA: guc dugmesi ayari yok" >&2; exit 1; }
	[ "$(grep -c '^ACTION.*NAME="wlan_' "${HEDEF:-}/etc/udev/rules.d/70-carotos-wifi-ad.rules")" = 2 ] || { echo "HATA: Wi-Fi ad kurallari eksik" >&2; exit 1; }
	if [ -z "${HEDEF:-}" ]; then
		for k in sensors stress-ng iwconfig iw gpioinfo avahi-daemon; do command -v "$k" >/dev/null 2>&1 || { echo "HATA: $k yok" >&2; exit 1; }; done
		for s in ssh avahi-daemon fan-control; do systemctl is-enabled --quiet "$s.service" || { echo "HATA: $s.service etkin degil" >&2; exit 1; }; done
		for f in rt2870.bin rtw88/rtw8821a_fw.bin rtl_bt/rtl8761bu_fw.bin rtl_bt/rtl8761bu_config.bin; do
			[ -s "/usr/lib/firmware/$f" ] || { echo "HATA: firmware yok: $f" >&2; exit 1; }
		done
	fi

	[ -x "${HEDEF:-}/usr/local/lib/carotos-aul/kok-diski" ] && grep -q 'kok-diski %M:%m' "${HEDEF:-}/etc/udev/rules.d/98-carotos-aul-sistem-diski.rules" || { echo "HATA: sistem diski kurali eksik" >&2; exit 1; }
	# Poligon: ortak/ icindeki bir modul Poligon'un kendi modulunu golgelememeli (18-19 imajlarinda ogrenci uygulamasi acilmiyordu)
	for m in "${HEDEF:-}"/opt/carotos/ortak/*.py; do m=$(basename "$m" .py)
		for d in "${HEDEF:-}"/opt/carotos/*/; do case "$d" in */ortak/) continue;; esac
			[ ! -e "$d$m.py" ] && [ ! -d "$d$m" ] || { echo "HATA: ad cakismasi: ortak/$m.py ile $d$m" >&2; exit 1; }
		done
	done

	# 3z) Ani guc kesintisine dayanikli acilis (2026-12-19: kart armbianEnv.txt okunamadigi icin acilmadi).
	# a) boot.cmd yedek kok disk: kaynak userpatches/bootscripts/boot-rockchip64.cmd
	BC="${HEDEF:-}/boot/boot.cmd"
	grep -q 'setenv rootdev "PARTUUID=\${kok_partuuid}"' "$BC" || { echo "HATA: boot.cmd yedek kok disk ayarini icermiyor: $BC" >&2; exit 1; }
	# b) Armbian'in armbianEnv.txt'yi her acilista yeniden yazan islevi bizimkiyle degistirilir
	HO="${HEDEF:-}/usr/lib/armbian/armbian-hardware-optimization"
	[ -f "${HEDEF:-}/usr/local/lib/carotos-aul/usb-quirks.sh" ] || { echo "HATA: usb-quirks.sh yok" >&2; exit 1; }
	if [ -z "${HEDEF:-}" ]; then
		# BSP paketi guncellenirse ozgun surum .dagitim dosyasina gider, bizimki kalir
		dpkg-divert --local --rename --divert "$HO.dagitim" --add "$HO" >/dev/null || { echo "HATA: dpkg-divert basarisiz" >&2; exit 1; }
		cp -p "$HO.dagitim" "$HO"
	fi
	python3 -I - "$HO" <<-'PYQ' || { echo "HATA: armbian-hardware-optimization yamalanamadi" >&2; exit 1; }
	import re, sys
	p = sys.argv[1]; s = open(p, encoding="utf-8").read()
	s, n = re.subn(r"(?ms)^add_usb_storage_quirks\(\) \{\n.*?^\} # add_usb_storage_quirks\n",
	               "# CarotOS: armbianEnv.txt yalnizca degisince ve guvenli yazilir\n. /usr/local/lib/carotos-aul/usb-quirks.sh\n", s)
	assert n == 1, n
	assert "armbianEnv.txt" not in s.replace("# CarotOS: armbianEnv.txt", ""), "baska armbianEnv yazimi kaldi"
	open(p, "w", encoding="utf-8", newline="\n").write(s)
	PYQ
	bash -n "$HO" && bash -n "${HEDEF:-}/usr/local/lib/carotos-aul/usb-quirks.sh" || { echo "HATA: armbian-hardware-optimization sozdizimi bozuk" >&2; exit 1; }
	[ -x "$HO" ] || { echo "HATA: $HO calistirilabilir degil" >&2; exit 1; }
	# c) deger imajda hazir gelsin, ilk acilista da yazma gerekmesin
	# 0bda:9201 = Realtek RTL9201 SATA cevirici: UAS acikken mavi porttan 4 acilistan 1'i, kapaliyken 4'u basarili (2026-12-27, kart)
	USBQ='0x2537:0x1066:u,0x2537:0x1068:u,0x0bda:0x9201:u'
	grep -q '^usbstoragequirks=' "$AE" || echo "usbstoragequirks=$USBQ" >> "$AE"
	grep -qxF "usbstoragequirks=$USBQ" "$AE" || { echo "HATA: usbstoragequirks yazilamadi" >&2; exit 1; }
	grep -qxF "setenv usbstoragequirks \"$USBQ\"" "$BC" || { echo "HATA: boot.cmd usbstoragequirks yedegini icermiyor" >&2; exit 1; }
	grep -qF "$USBQ" "${HEDEF:-}/usr/local/lib/carotos-aul/usb-quirks.sh" || { echo "HATA: usb-quirks.sh varsayilani eski" >&2; exit 1; }
	# d) /boot degisince ext4 gunlugunu bosaltan birim
	[ -x "${HEDEF:-}/usr/local/sbin/carotos-acilis-muhurle" ] && [ -f "${HEDEF:-}/etc/systemd/system/carotos-acilis-muhurle.service" ] \
		|| { echo "HATA: carotos-acilis-muhurle yok" >&2; exit 1; }
	[ "$(readlink "${HEDEF:-}/etc/systemd/system/multi-user.target.wants/carotos-acilis-muhurle.path")" = "../carotos-acilis-muhurle.path" ] \
		|| { echo "HATA: carotos-acilis-muhurle.path etkin degil" >&2; exit 1; }

	# 3aa) Carot Anten: ayrilmis USB Wi-Fi karti (Ralink RT3070 -> wlan_monitor) (2026-12-22).
	AN="${HEDEF:-}/opt/carotos/anten"
	[ -x "$AN/carotos-anten.py" ] && [ -x "$AN/carotos-anten-yonet" ] && [ -f "$AN/anten_motor.py" ] || { echo "HATA: Carot Anten dosyalari eksik ya da calistirilabilir degil" >&2; exit 1; }
	grep -qx 'unmanaged-devices=interface-name:wlan_monitor' "${HEDEF:-}/etc/NetworkManager/conf.d/carotos-anten.conf" || { echo "HATA: NetworkManager wlan_monitor'u disarida birakmiyor" >&2; exit 1; }
	python3 -I - "${HEDEF:-}/usr/share/polkit-1/actions/org.carotos.anten.policy" <<-'PYA' || { echo "HATA: Carot Anten parola ilkesi gecersiz" >&2; exit 1; }
	import sys, xml.etree.ElementTree as E
	e = {a.get("id").rsplit(".", 1)[1]: a.findtext("defaults/allow_active") for a in E.parse(sys.argv[1]).getroot().findall("action")}
	assert e == {"ac": "auth_admin", "saldiri": "auth_admin", "standart": "yes", "kur": "auth_admin", "kaldir": "auth_admin"}, e
	PYA

	# 3aa-2) Carot Anten > Saldiri Araclari bolumu + guvenlik degismezi (2026-12-23).
	[ -f "$AN/arac_motor.py" ] || { echo "HATA: arac_motor.py eksik" >&2; exit 1; }
	grep -q 'SALDIRI_SAYFALAR' "$AN/carotos-anten.py" && grep -q '_arac_sayfasi' "$AN/carotos-anten.py" && grep -q '_arac_form_aircrack' "$AN/carotos-anten.py" || { echo "HATA: carotos-anten.py Saldiri Araclari bolumunu icermiyor" >&2; exit 1; }
	# Tek alan->komut sarmalayici aircrack (pasif yakalama + cevrimdisi kirma). Deauth/sahte-AP komut ureticisi olmamali.
	! grep -qE 'aireplay|--deauth|fakeap|fake-ap' "$AN/carotos-anten.py" || { echo "HATA: carotos-anten.py istenmeyen saldiri komutu iceriyor (aireplay/deauth/sahte-AP)" >&2; exit 1; }
	python3 -IB - "$AN" <<-'PYB' || { echo "HATA: arac_motor.py gecersiz ya da arac listesi beklenenden farkli" >&2; exit 1; }
	import sys, importlib.util
	sp = importlib.util.spec_from_file_location("arac_motor", sys.argv[1] + "/arac_motor.py")
	m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
	assert {a["anahtar"] for a in m.ARACLAR} == {"wifite", "aircrack", "bettercap", "airgeddon", "fluxion", "gsd", "former"}, [a["anahtar"] for a in m.ARACLAR]
	assert all(k in a for a in m.ARACLAR for k in ("ad", "paket", "ikili", "kaynak", "monitor")), "eksik alan"
	PYB

	# 4) Armbian'in tasidigi build ana makinesi sahipligini temizle
	sahiplik_temizle

	# 5) Cekirdek, cihaz agaci ve U-Boot paketleri sabitlenir (apt-mark hold). Neden: Armbian'in 6.18.65
	# cekirdegi Orange Pi 5'te HDMI'yi bozdu (2026-12-09 donanim testinde yakalandi; armbian/build#11676).
	# AUL cekirdegi 6.18.56'ya kilitli derlenir; bir 'apt upgrade' denenmemis cekirdek getirmesin.
	# Kaldirmak icin: apt-mark unhold <paket>. Paket bulunamaz ya da sabitlenemezse build basarisiz olur.
	if [ -z "${HEDEF:-}" ]; then
		TUT=$(dpkg-query -W -f='${Package} ${Status}\n' 'linux-image-*' 'linux-dtb-*' 'linux-u-boot-*' 2>/dev/null | awk '$4=="installed"{print $1}')
		[ -n "$TUT" ] || { echo "HATA: sabitlenecek cekirdek/dtb/u-boot paketi bulunamadi" >&2; exit 1; }
		# shellcheck disable=SC2086
		apt-mark hold $TUT
		for p in $TUT; do
			apt-mark showhold | grep -qx "$p" || { echo "HATA: $p sabitlenemedi" >&2; exit 1; }
		done
	fi
} # Main

Main "$@"
