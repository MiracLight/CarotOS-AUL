# Armbian'in add_usb_storage_quirks islevinin CarotOS surumu (armbian-hardware-optimization buradan okur).
# Ozgun islev /boot/armbianEnv.txt'yi HER acilista 5 kez yerinde yeniden yazar; o sirada guc kesilirse U-Boot
# dosyayi okuyamaz ve kart acilmaz (2026-12-19, kartta goruldu). Bu surum yalnizca deger degisince, yeni dosyaya
# yazip adini degistirerek yazar. Test icin: CAROTOS_ENV, CAROTOS_QUIRKS_SYS.
add_usb_storage_quirks() {
	local env="${CAROTOS_ENV:-/boot/armbianEnv.txt}" sys="${CAROTOS_QUIRKS_SYS:-/sys/module/usb_storage/parameters/quirks}"
	local eski yeni kimlik gecici
	[ -s "$env" ] || return 0
	eski=$(sed -n 's/^usbstoragequirks=//p' "$env" | tail -n 1 | tr -d -c '[:graph:]')
	yeni="${eski:-0x2537:0x1066:u,0x2537:0x1068:u,0x0bda:0x9201:u}"
	# Seagate ve WD disk kutulari UAS kara listesine (ozgun davranis)
	while read -r kimlik; do
		case "$kimlik" in
			0x0bc2:* | 0x1058:*) case ",$yeni," in *",$kimlik:"*) ;; *) yeni="$yeni,$kimlik:u" ;; esac ;;
		esac
	done < <(lsusb 2>/dev/null | awk '{print "0x"$6}' | sed 's/:/:0x/' | sort -u)
	[ -f "$sys" ] && echo "$yeni" > "$sys"
	[ "$yeni" = "$eski" ] && return 0
	gecici=$(mktemp "${env}.XXXXXX") || return 1
	if { grep -v -e '^usbstoragequirks=' -e '^[[:space:]]*$' "$env"; echo "usbstoragequirks=$yeni"; } > "$gecici" \
		&& chmod --reference="$env" "$gecici" && sync "$gecici" && mv -f "$gecici" "$env"; then
		[ -x /usr/local/sbin/carotos-acilis-muhurle ] && /usr/local/sbin/carotos-acilis-muhurle
		return 0
	fi
	rm -f "$gecici"; return 1
} # add_usb_storage_quirks
