#!/bin/bash
# CarotOS-AUL: CarotOS uygulamalarini, commit'i sabitlenmis kaynaktan overlay'e kopyalar.
# Kullanim: ./sync-apps.sh        (depo kokunden)
# Kaynak ve surum asagida TEK yerde tutulur. Surum degistirmek icin yalnizca KAYNAK_COMMIT degisir.
# Not: CarotOS 1.4.x icin git etiketi YOK (en yeni etiket v1.4). Kaynak 1.4 dalidir; bu yuzden
#      etiket yerine dal + tam commit hash kullanilir. 141817e = "apt yayin kaydi: 1.4.4.1 (26 Kasim)".
# Not: Poligon'un asil kaynagi CarotOS-Poligon deposu degil, CarotOS icindeki kopya kabul edilir
#      (kullanici karari, 2026-12-03).
set -euo pipefail

KAYNAK_DEPO="${SYNC_KAYNAK_DEPO:-https://github.com/MiracLight/carotos.git}"
KAYNAK_DAL="1.4"
KAYNAK_COMMIT="141817ebdc47936632e3f3d58547b003bc28f338"
# Karsilama Sihirbazi (welcome) bilerek yok: AUL'a ozel (IceWM) surumu
# userpatches/overlay/rootfs/opt/carotos/welcome/ altinda elle tutulur, senkronlanmaz.
# sleek-ayar ve yanpanel bilerek yok: XFCE paneline ozel.
# ortak/ ve acikla/ KARDES KLASOR olarak aranir (uygulamalar import dil / ../acikla yapar): sart.
UYGULAMALAR="ortak acikla health security-panel usb magaza poligon kurtarma paket gsd former carotene carotpot filenor"
# AUL'a ozel, senkronda EZILMEYEN dosyalar (overlay/rootfs'e gore yol). Senkron oncesi saklanir, sonra geri konur.
# Magaza katalogu: AUL'da nikto ve tshark/ufw/fail2ban farkli oldugu icin burada elle tutulur.
KORUNAN="opt/carotos/magaza/katalog.json"
# config/includes.chroot'a gore, opt/carotos disindaki dosyalar:
DOSYALAR="
usr/share/applications/carotos-health.desktop
usr/share/applications/carotos-security-panel.desktop
usr/share/applications/carotos-usb-check.desktop
usr/share/applications/carotos-magaza.desktop
usr/share/applications/carotos-poligon-ogrenci.desktop
usr/share/applications/carotos-poligon-ogretmen.desktop
usr/share/applications/carotos-kurtarma.desktop
usr/share/applications/carotos-paket.desktop
usr/share/applications/carotos-gsd.desktop
usr/share/applications/carotos-former.desktop
usr/share/applications/carotos-carotene.desktop
usr/share/applications/carotos-carotpot.desktop
usr/share/applications/carotos-filenor.desktop
usr/share/icons/carotos/security-panel-icon.png
usr/share/icons/hicolor/256x256/apps/carotos-security-panel.png
usr/share/icons/hicolor/256x256/apps/carotos-poligon-ogrenci.png
usr/share/icons/hicolor/256x256/apps/carotos-poligon-ogretmen.png
usr/share/icons/hicolor/256x256/apps/carotos-magaza.png
usr/share/icons/hicolor/scalable/apps/carotos-magaza.svg
usr/share/icons/hicolor/256x256/apps/carotos-health.png
usr/share/icons/hicolor/scalable/apps/carotos-health.svg
usr/share/icons/hicolor/256x256/apps/carotos-usb-check.png
usr/share/icons/hicolor/scalable/apps/carotos-usb-check.svg
usr/share/icons/hicolor/48x48/apps/carotos-kurtarma.png
usr/share/icons/hicolor/256x256/apps/carotos-kurtarma.png
usr/share/icons/hicolor/48x48/apps/carotene.png
usr/share/icons/hicolor/256x256/apps/carotene.png
usr/share/icons/hicolor/48x48/apps/carotpot.png
usr/share/icons/hicolor/256x256/apps/carotpot.png
usr/share/icons/hicolor/scalable/apps/filenor.svg
usr/share/icons/hicolor/scalable/apps/carotos-former.svg
usr/share/icons/hicolor/scalable/apps/carotos-gsd.svg
usr/share/icons/hicolor/scalable/apps/carotos-paket.svg
etc/apt/apt.conf.d/50carotos-kurtarma
usr/bin/carotos-acikla
usr/share/carotos/acikla.bash
etc/systemd/system/carotpot.service
etc/systemd/system/carotpot-engel-temizle.service
etc/carotpot/ayarlar.json
"
# NOT (2026-12-20): yukari akimdaki usr/share/pixmaps/carotos-magaza.png ESKI havuc logosudur;
# kopyalanmaz. Yeni magaza/health/usb-check simgeleri hicolor'dan gelir; AUL'daki diger boyutlar
# (16-128) ve pixmaps kopyasi bu svg'lerden uretildi (cairosvg) ve senkrondan etkilenmez.
# ikonlar.b64 tasiyan uygulamalar -> simge adi. CarotOS'ta chroot kancasi acar; burada senkronda acilir.
# Satir bicimi: "<boyut> <base64>". PNG'ler overlay'e yazilir, .b64 dosyasi overlay'den silinir.
IKONLAR_B64="filenor:filenor former:carotos-former gsd:carotos-gsd paket:carotos-paket"
# BILEREK KOPYALANMAYANLAR (karar bekliyor, bkz. AUL-uygulama-yapistirici.md):
#   etc/xdg/autostart/carotpot-bildirim.desktop   (oturum acilisinda calisir: RAM)
#   etc/fail2ban/*carotpot*                       (fail2ban cekirdek sette yok)
#   etc/skel/.config/{Thunar,xfce4}/*             (XFCE)
#   usr/sbin/carotos-dil-hazirla                  (canli/kurulum dil hazirligi; AUL'da gerekirse ayri bakilir)

KOK="$(cd "$(dirname "$0")" && pwd)"
HEDEF="$KOK/userpatches/overlay/rootfs"
[ -d "$HEDEF" ] || { echo "HATA: $HEDEF yok - betik depo kokunde mi?"; exit 1; }

T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
git init --quiet "$T/src"
git -C "$T/src" remote add origin "$KAYNAK_DEPO"
git -C "$T/src" -c advice.detachedHead=false fetch --quiet --depth 1 origin "$KAYNAK_COMMIT"
git -C "$T/src" -c advice.detachedHead=false checkout --quiet FETCH_HEAD
SHA="$(git -C "$T/src" rev-parse HEAD)"
[ "$SHA" = "$KAYNAK_COMMIT" ] || { echo "HATA: alinan commit '$SHA', beklenen '$KAYNAK_COMMIT'"; exit 1; }
SRC="$T/src/config/includes.chroot"
[ -d "$SRC/opt/carotos" ] || { echo "HATA: kaynakta config/includes.chroot/opt/carotos yok"; exit 1; }

# --- Koruma: AUL uygulamalari yukari akimdan ayristi ---
# Magaza (Servisler, Widget'lar, gomulu guvenlik simgeleri), Guvenlik Paneli (kurulum kutusu,
# arayuz secimi) gibi uygulamalarda AUL'a ozel degisiklik var. Asagidaki kopya klasorleri silip
# yeniden yazar; yalnizca KORUNAN dosyalar geri konur. Fark varsa hicbir sey degistirmeden dur:
# yeni bir yukari akim surumu elle birlestirilmeli.
if [ "${SYNC_YEREL_DEGISIKLIKLERI_SIL:-0}" != 1 ]; then
	fark=$(for a in $UYGULAMALAR; do
		[ -d "$HEDEF/opt/carotos/$a" ] || continue
		diff -rq -x __pycache__ -x ikonlar.b64 "$SRC/opt/carotos/$a" "$HEDEF/opt/carotos/$a" 2>/dev/null
	done | grep -v -F -f <(printf '%s\n' $KORUNAN) || true)
	if [ -n "$fark" ]; then
		echo "HATA: AUL uygulamalarinda yukari akim kopyasinin silecegi degisiklikler var:"
		echo "$fark" | sed "s#$SRC/##g; s#$HEDEF/##g" | head -40
		echo "Hicbir dosya degistirilmedi. Farklari elle birlestir; bilerek silmek icin:"
		echo "  SYNC_YEREL_DEGISIKLIKLERI_SIL=1 $0"
		exit 1
	fi
fi

# --- AUL'a ozel dosyalari sakla (uygulama klasorleri silinip yeniden kopyalanacak) ---
for k in $KORUNAN; do
	[ -f "$HEDEF/$k" ] || { echo "HATA: korunan dosya yok: $k"; exit 1; }
	install -D -m 644 "$HEDEF/$k" "$T/korunan/$k"
done

# --- once hepsini dogrula, sonra kopyala ---
for a in $UYGULAMALAR; do
	[ -d "$SRC/opt/carotos/$a" ] || { echo "HATA: kaynakta uygulama yok: $a"; exit 1; }
done
for f in $DOSYALAR; do
	[ -f "$SRC/$f" ] || { echo "HATA: kaynakta dosya yok: $f"; exit 1; }
done

for a in $UYGULAMALAR; do
	rm -rf "${HEDEF:?}/opt/carotos/$a"
	install -d "$HEDEF/opt/carotos"
	cp -a --no-preserve=ownership "$SRC/opt/carotos/$a" "$HEDEF/opt/carotos/$a"
	# imaja girmemesi gerekenler
	find "$HEDEF/opt/carotos/$a" \( -name '__pycache__' -o -name '*.pyc' -o -name 'test_*.py' -o -name '.gitignore' \) -prune -exec rm -rf {} +
done
for f in $DOSYALAR; do
	install -d "$HEDEF/$(dirname "$f")"
	cp -a --no-preserve=ownership "$SRC/$f" "$HEDEF/$f"
done

# --- ikonlar.b64 -> PNG ---
for e in $IKONLAR_B64; do
	a="${e%%:*}"; ad="${e#*:}"
	b="$HEDEF/opt/carotos/$a/ikonlar.b64"
	if [ ! -f "$b" ]; then echo "bilgi: $a icinde ikonlar.b64 yok (yalnizca scalable simge)"; continue; fi
	while read -r boyut veri; do
		[ -n "$boyut" ] || continue
		case "$boyut" in *[!0-9]*) echo "HATA: $a/ikonlar.b64 gecersiz boyut satiri: $boyut"; exit 1;; esac
		d="$HEDEF/usr/share/icons/hicolor/${boyut}x${boyut}/apps"
		install -d "$d"
		printf '%s' "$veri" | base64 -d > "$d/$ad.png"
		chmod 644 "$d/$ad.png"
	done < "$b"
	rm -f "$b"
done

# AUL'a ozel dosyalari geri koy (upstream surumunun yerine)
cp "$HEDEF/opt/carotos/magaza/katalog.json" "$T/yukari-katalog.json"
for k in $KORUNAN; do
	install -D -m 644 "$T/korunan/$k" "$HEDEF/$k"
done
python3 -I -c 'import json,sys; json.load(open(sys.argv[1],encoding="utf-8"))' "$HEDEF/opt/carotos/magaza/katalog.json" || { echo "HATA: magaza katalog.json gecerli JSON degil"; exit 1; }

# Imajda ikon temasi yok: tema ikonu yerine kendi ikonlarimiz (userpatches/overlay/.../hicolor/) kullanilir.
# (1.4.4.1 kaynaginda bu satirlar zaten carotos-* adini tasiyor; asagidaki sed'ler eski surumler icin korundu.)
sed -i 's/^Icon=utilities-system-monitor$/Icon=carotos-health/' "$HEDEF/usr/share/applications/carotos-health.desktop"
sed -i 's/^Icon=drive-removable-media$/Icon=carotos-usb-check/' "$HEDEF/usr/share/applications/carotos-usb-check.desktop"
grep -q '^Icon=carotos-health$' "$HEDEF/usr/share/applications/carotos-health.desktop" || { echo "HATA: health ikon satiri degistirilemedi"; exit 1; }
grep -q '^Icon=carotos-usb-check$' "$HEDEF/usr/share/applications/carotos-usb-check.desktop" || { echo "HATA: usb ikon satiri degistirilemedi"; exit 1; }
# "Reference" kayitli bir kategori degil (desktop-file-validate hatasi); X- onekiyle gecerli olur.
sed -i 's/^Categories=Education;System;Reference;$/Categories=Education;System;X-Reference;/' "$HEDEF/usr/share/applications/carotos-gsd.desktop"
grep -q '^Categories=Education;System;X-Reference;$' "$HEDEF/usr/share/applications/carotos-gsd.desktop" || { echo "HATA: gsd kategori satiri degistirilemedi"; exit 1; }

# AUL'a ozel yama: Kurtarma'nin apt kancasi imaj DERLEMESINDE (chroot) calismamali, yoksa Armbian'in
# customize sonrasi apt/dpkg cagrilari imajin icine bir kurtarma noktasi (rsync) yazar.
# ischroot 1 donerse (chroot degil) kanca calisir; 0 (chroot) ya da 2 (belirsiz) donerse atlanir.
KANCA="$HEDEF/etc/apt/apt.conf.d/50carotos-kurtarma"
sed -i 's#^DPkg::Pre-Invoke {"/opt/carotos/kurtarma/carotos-kurtarma-yonet oto-guncelleme-oncesi >/dev/null 2>&1 || true";};$#DPkg::Pre-Invoke {"/usr/bin/ischroot; [ $? -eq 1 ] \&\& /opt/carotos/kurtarma/carotos-kurtarma-yonet oto-guncelleme-oncesi >/dev/null 2>\&1 || true";};#' "$KANCA"
grep -q 'ischroot; \[ \$? -eq 1 \]' "$KANCA" || { echo "HATA: apt kancasina chroot korumasi eklenemedi (yukari akim satiri degismis olabilir)"; exit 1; }

# kaynak kaydi (hangi surumden geldigi imajda gorunsun)
install -d "$HEDEF/usr/share/carotos-aul"
{
	echo "kaynak: $KAYNAK_DEPO"
	echo "dal: $KAYNAK_DAL"
	echo "commit: $SHA"
	echo "uygulamalar: $UYGULAMALAR"
} > "$HEDEF/usr/share/carotos-aul/uygulamalar-kaynak.txt"

# --- kontrol ---
hata=0
for a in $UYGULAMALAR; do
	n=$(find "$HEDEF/opt/carotos/$a" -name '*.py' | wc -l)
	echo "$a: $n .py dosyasi"
	while IFS= read -r p; do
		python3 -I -c 'import ast,sys; ast.parse(open(sys.argv[1],encoding="utf-8").read())' "$p" || { echo "SOZDIZIMI HATASI: $p"; hata=1; }
	done < <(find "$HEDEF/opt/carotos/$a" -name '*.py')
done
kalan=$(find "$HEDEF/opt/carotos" \( -name '__pycache__' -o -name '*.pyc' -o -name 'test_*' -o -name 'ikonlar.b64' \) | wc -l)
[ "$kalan" -eq 0 ] || { echo "HATA: test/pyc/b64 kalintisi var: $kalan"; hata=1; }
# .desktop dosyalarinin Exec hedefi imajda olacak mi
for d in "$HEDEF"/usr/share/applications/carotos-*.desktop; do
	e=$(sed -n 's/^Exec=//p' "$d" | head -1)
	yol=$(echo "$e" | tr ' ' '\n' | grep '^/opt/' | head -1)
	if [ -z "$yol" ]; then
		case "$e" in /usr/bin/*) [ -f "$HEDEF${e%% *}" ] || echo "UYARI: $(basename "$d") Exec hedefi overlay'de yok (paketten gelebilir): ${e%% *}" ;; *) echo "UYARI: $(basename "$d") Exec /opt altinda degil: $e" ;; esac
		continue
	fi
	[ -f "$HEDEF$yol" ] || { echo "HATA: $(basename "$d") Exec hedefi yok: $yol"; hata=1; }
	case "$e" in /opt/*) [ -x "$HEDEF$yol" ] || { echo "HATA: $(basename "$d") dogrudan calistirilir ama +x degil: $yol"; hata=1; } ;; esac
done
# her .desktop'un Icon= degeri overlay'de bir dosyaya karsilik geliyor mu
ikon_var() {
	local ic="$1" y
	for y in "$HEDEF/usr/share/icons/hicolor/256x256/apps/$ic.png" \
	         "$HEDEF/usr/share/icons/hicolor/48x48/apps/$ic.png" \
	         "$HEDEF/usr/share/pixmaps/$ic.png" \
	         "$HEDEF/usr/share/icons/hicolor/scalable/apps/$ic.svg"; do
		[ -f "$y" ] && return 0
	done
	return 1
}
for d in "$HEDEF"/usr/share/applications/carotos-*.desktop; do
	ic=$(sed -n 's/^Icon=//p' "$d" | head -1)
	ikon_var "$ic" || { echo "HATA: $(basename "$d") ikon dosyasi yok: $ic"; hata=1; }
	# IceWM menusu OnlyShowIn=XFCE olan girdiyi gostermeyebilir
	grep -q '^OnlyShowIn=' "$d" && echo "UYARI: $(basename "$d") OnlyShowIn tasiyor: $(grep '^OnlyShowIn=' "$d")"
done
# uretilen PNG'ler gercekten PNG mi
while IFS= read -r p; do
	[ "$(head -c 4 "$p" | od -An -tx1 | tr -d ' \n')" = "89504e47" ] || { echo "HATA: PNG degil: $p"; hata=1; }
done < <(find "$HEDEF/usr/share/icons/hicolor" -name '*.png')
# yonetim betikleri ve kanca hedefi calistirilabilir olmali
for y in opt/carotos/kurtarma/carotos-kurtarma-yonet opt/carotos/carotpot/carotpot-yonet opt/carotos/filenor/filenor-cli usr/bin/carotos-acikla; do
	[ -x "$HEDEF/$y" ] || { echo "HATA: +x degil ya da yok: $y"; hata=1; }
done
grep -q 'carotos-kurtarma-yonet oto-guncelleme-oncesi' "$HEDEF/etc/apt/apt.conf.d/50carotos-kurtarma" || { echo "HATA: apt kancasi beklenen komutu icermiyor"; hata=1; }
[ "$hata" -eq 0 ] || { echo "SENKRON BASARISIZ"; exit 1; }

# --- bilgi: Magaza katalogu yukari akimla karsilastirmasi (AUL'unki korundu, degistirilmedi) ---
python3 -I - "$T/yukari-katalog.json" "$HEDEF/opt/carotos/magaza/katalog.json" <<'PY'
import json, sys
y = json.load(open(sys.argv[1], encoding="utf-8"))
a = json.load(open(sys.argv[2], encoding="utf-8"))
py = {u["paket"] for u in y["uygulamalar"]}
pa = {u["paket"] for u in a["uygulamalar"]}
print("katalog: yukari akim surum %s (%d uygulama), AUL surum %s (%d uygulama)" % (y.get("surum"), len(py), a.get("surum"), len(pa)))
print("katalog: yalnizca yukari akimda: %s" % (", ".join(sorted(py - pa)) or "-"))
print("katalog: yalnizca AUL'da: %s" % (", ".join(sorted(pa - py)) or "-"))
PY
echo "tamam: dal $KAYNAK_DAL, commit $SHA"
echo "HATIRLATMA: paketler, carotpot kullanicisi, systemd, /usr/local/bin baglantilari ve IceWM menusu bu betikle YAPILMAZ (AUL-uygulama-yapistirici.md)."
