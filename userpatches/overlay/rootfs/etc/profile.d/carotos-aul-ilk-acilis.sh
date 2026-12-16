# CarotOS-AUL: root'un etkilesimli giris kabugunda, Armbian ilk kurulum sihirbazi bittiyse
# greetd giris ekranini devreye alir (/usr/local/bin/carotos-ilk-acilis, tek seferlik).
# Sira onemli: armbian-check-first-login.sh (sihirbaz) bu dosyadan ONCE calisir (alfabetik).
# Eski surumdeki tty1 otomatik startx KALDIRILDI: giris artik greetd'den yapilir.
case $- in
    *i*)
        if [ "$(id -u)" = "0" ] && [ -x /usr/local/bin/carotos-ilk-acilis ]; then
            /usr/local/bin/carotos-ilk-acilis
        fi
        ;;
esac
