# CarotOS-AUL

**CarotOS-AUL** (ARM Ultra Light), CarotOS'un ARM tek kart bilgisayarlar için hazırlanmış hafif
sürümüdür. Armbian build sistemiyle üretilir, tabanı Debian 13 "trixie" arm64'tür, masaüstü olarak
IceWM kullanır. İlk ve şu anki hedef kart **Orange Pi 5** (RK3588S, 8 GB RAM). Amaç, ana CarotOS'taki
siber güvenlik eğitimi araçlarının ARM ve IceWM'e uyarlanmış hâlini düşük bellekli kartlarda
çalıştırmaktır.

Ana CarotOS, x86/amd64 için Debian tabanlı canlı bir ISO'dur ve XFCE masaüstü kullanır. AUL onun
kardeş projesidir; aynı uygulama ailesini paylaşır ama ARM kartların sınırlarına göre yeniden
yazılmıştır. CarotDeck (cyberdeck donanımı) ayrı ve daha sonraki bir iştir; AUL o cihaza bağlı değildir.

Sürüm adı: **CarotOS AUL 1.1**. Kimlik tek kaynaktan gelir (`userpatches/overlay/surum.json`);
`os-release` içindeki `NAME` ve `PRETTY_NAME` CarotOS'u gösterir, `ID=debian` ise araçların Debian
beklediği durumlar için korunur.

## Durum

| Konu | Durum |
|---|---|
| Derleme hattı | Çalışıyor. Tam derleme yaklaşık 15-17 dk, çekirdek önbellekten gelirse daha kısa |
| Özelleştirme (`customize-image.sh` + overlay) | Doğrulandı: imaj içi denetim (debugfs) ve qemu chroot ile |
| Çekirdek | 6.18.56'ya kilitli, HDMI bu sürümde kartta çalışıyor |
| İlk önyükleme | Kartta açıldı (2026-12-19). HDMI, Türkçe klavye ve masaüstü geldi |
| En yeni imaj | 31. imaj derlendi ve denetimden geçti (0 hata); gerçek kartta henüz açılmadı. Kartta açıldığı bilinen son imajlardan biri 27 |
| Yayınlanmış imaj | 1.1 **deneme sürümü** (31. imaj, 27 Aralık 2026): https://carotos.org/aul. Kartta baştan sona denenince kararlı sürüm olarak işaretlenecek |

Yeni eklenen özelliklerin çoğu önce sanal ortamda ve imaj denetimiyle sınanır, ardından gerçek kartta
denenir. Bu belgedeki "kartta denenmedi" ifadeleri bilerek bırakılmıştır: bir şey donanımda
çalıştığını göstermeden "çalışıyor" diye yazılmaz.

## Donanım: Orange Pi 5

### Güç
Karta güç sağdaki USB-C'den verilir. En az **5V 4A** adaptör gerekir. 3A adaptörle kart kararsız
kaldı, hatta maskrom moduna bile düzgün giremedi. Ortadaki USB-C yalnızca veri (OTG) içindir, güç
vermez.

### Portlar
- **Mavi USB 3.0 Type-A** (`usb_host2_xhci`, 5000M): sistem belleği ya da SSD buraya takılır.
- **Mavinin altındaki USB 2.0** (`usb_host0_ehci/ohci`): sorunsuz çalışır.
- **Yan taraftaki tekli USB 2.0**: USB-C OTG denetleyicisine bağlıdır. Mainline çekirdek bu
  denetleyiciyi cihaz (gadget) kipinde açtığı için porta takılan klavye/fare görünmüyordu.
  `carotos-otg-host` overlay'i `dr_mode="host"` yaparak bunu çözer; karşılığında ortadaki USB-C
  veri portu gadget olarak kullanılamaz.
- **HDMI0**: monitöre doğrudan bağlanır. HDMI'den VGA'ya dönüştürücü de çalıştı.
- **1 Gbps ethernet**: çalışıyor.

### LED'ler
- Kırmızı sabit: karta güç geliyor (donanım göstergesi).
- Yeşil yanıp sönüyor: çekirdek çalışıyor. Yeşil hiç yanmıyorsa önyükleme çekirdeğe ulaşmamıştır.

### Önyükleme zinciri
RK3588 BootROM sırası SPI NOR, eMMC, SD şeklindedir. SPI'da bir önyükleyici yoksa karttan USB ile
açılamaz. SPI NOR'a Armbian'ın mainline U-Boot'u yazıldı. 22. imajla U-Boot 2026.10'a geçildi; tek
CarotOS yaması mavi portu önyükleme sırasında USB 2.0 olarak açar (`carotos-mavi-port-usb2`), böylece
oradaki SSD görülür, Linux tarafında yine 5000M çalışır. SPI güncellemesi için imajda
`sudo carotos-spi-guncelle` vardır ve sürüm imzasıyla kendini korur.

### SPI'ya yazma (maskrom, Windows)
- Araç: RKDevTool v2.96. Yalnızca ASCII bir yolda çalışır (`C:\RKDevTool\`). Türkçe karakterli yolda
  "LoadConfig failed" verir.
- Loader: `rk3588_spl_loader_v1.15.113.bin`.
- Yöntem: maskrom tuşuna basılı tut, USB-C veri kablosunu tak, güç ver. "Found One MASKROM Device"
  görünmeli. "Write by Address" ile SPINOR'a adres 0x0.
- Kurtarma önyükleyicisi: `u-boot-rockchip-spi.bin`.

### Depolama
Sistem bir USB bellekte ya da SSD'de çalışır (mavi port, Etcher ile `.img` yazılır). Arızalı bir USB
bellek yoğun yazmada G/Ç hatası verip sistemi düşürebilir; böyle bir belirtide önce belleği
değiştirmek gerekir. `/var/log` zram üzerindedir; fiş çekilirse son günlükler kaybolur.

## Çekirdek

Çekirdek **6.18.56**'ya kilitlidir. Armbian'ın 6.18.65 çekirdeği Orange Pi 5'te HDMI'yi bozuyor
(belirti: `Cannot find any crtc or sizes`), sebebi rockchip dw-hdmi-qp sürücüsünden bir çağrının
kaldırılmış olması. 6.18.56'da HDMI kartta doğrulandı. Çekirdek, cihaz ağacı ve U-Boot paketleri
imajda `apt-mark hold` ile sabitlenir; bir `apt upgrade` denenmemiş çekirdek getiremez. Yeni bir
çekirdek ancak donanımda denendikten sonra açılabilir.

## Önyükleme dayanıklılığı

Güç ani kesilince kart bir süre açılmıyordu: yeşil LED yanmıyor, ekranda `/dev/mmcblk0p1 does not
exist` ve `(initramfs)` görülüyordu. Sebep, U-Boot'un güç kesilmesiyle bozulan `armbianEnv.txt`'yi
okuyamaması ve yedek `rootdev` değerine düşmesiydi (Armbian bu dosyayı her açılışta yeniden yazar,
U-Boot ise ext4 günlüğünü işlemez). 19. imajda kalıcı çözüm eklendi:

- `boot-rockchip64.cmd`: `armbianEnv.txt` okunamazsa `rootdev` açılan bölümün PARTUUID'sine düşer.
- `usb-quirks.sh`: dosya yalnızca içeriği değiştiğinde yeniden yazılır.
- `carotos-acilis-muhurle`: `/boot` değişince ext4 günlüğünü boşaltıp yazmayı atomik yapar.

Bu düzeltmeyle kart, ayar dosyası bozulduğunda bile SSD'deki veriyi kaybetmeden açıldı.

## Masaüstü ve görüntü

Masaüstü IceWM'dir. Giriş yöneticisi yoktur; tty1'de otomatik giriş ve `startx` ile açılır, çünkü
düşük bellekte en hafif yol budur. Bir giriş yöneticisi eklemek belleği artırır.

- **Grafik modu**: `carotos-oturum` X'i `carotos-ekran-gpu.conf` ya da `-cpu.conf` ile başlatır. Seçim
  `/etc/carotos/grafik` dosyasındadır (otomatik, gpu ya da cpu; `carotos-grafik` aracıyla değişir).
  GPU oturumu 30 saniye içinde çökerse işaret dosyası bırakılır ve bir sonraki açılış işlemciyle gelir.
- **Kompozitör**: `carotos-kompozitor`, glamor GPU'daysa picom'u glx ile, değilse xrender ile çalıştırır.
  picom glx Mali-G610 üzerinde (GL 3.1, GLSL 3.30 yok) açılmadığı için kartta xrender kullanılır.
- **Kasma düzeltmesi**: Sürüklerken Xorg zamanının büyük kısmını vblank beklemede geçiriyordu. Sebep,
  modesetting sürücüsünün rockchip çatısında her hasarlı karede bloklayıcı bir DirtyFB çağrısı
  yapmasıydı. Bir çekirdek yaması (`carotos-rockchip-dirtyfb-kaldir`) bu `.dirty` kancasını kaldırır.
  Yama bu hâliyle upstream'e uygun değildir (rk3399 eDP PSR'i bozar), AUL için ayrı tutulur.

Xorg ve IceWM, A76 çekirdeklerine (4-7) sabitlenir; küçük çekirdekler yüksek frekansta tutulur.

## Uygulamalar

Uygulamalar `/opt/carotos/` altındadır ve menüden, Carot Merkezi'nden ya da uygulama simgelerinden
açılır.

- **Carot Merkezi** (`merkez`): tüm CarotOS uygulamalarını gruplu ve aranabilir tek pencerede toplar,
  seçileni başlatır. Kalıcı süreç değildir.
- **Karşılama Sihirbazı** (`welcome`): ilk açılışta çalışır; 27 sayfa ve konu merkezi, dil ve mod
  seçimi, panel ayarları. Upstream'in yeni sürümünden IceWM'e uyarlandı.
- **Mağaza** (`magaza`): uygulama ve araç kataloğu, AUL için budanmıştır. İmajda kurulu olmayan
  güvenlik araçları buradan kurulur.
- **Güvenlik Paneli** (`security-panel`): on güvenlik aracını listeler. İmajda yalnız nmap, tcpdump,
  ufw ve nikto kuruludur; kalanlar için "Mağaza'da aç" kutusu çıkar. Arayüz adını `/sys/class/net`'ten
  seçer (bağlı kablolu, sonra kablosuz, sonra ilk arayüz).
- **Carot Anten** (`anten`): ayrılmış kablosuz kart için yeni araç; aşağıda ayrı anlatıldı.
- **Poligon** (`poligon`): öğrenci uygulaması, varyant soruları çok dillidir.
- **CarotPot** (`carotpot`): honeypot. Servisi açılışta kapalıdır.
- **Sistem Sağlığı** (`health`), **USB Denetimi** (`usb`), **Kurtarma** (`kurtarma`),
  **FileNor** (`filenor`), **Former** (`former`), **GSD** (`gsd`), **Carotene** (`carotene`),
  **Paket** (`paket`), **Açıkla** (`acikla`, Alt+E ile komut açıklayıcı).
- **Masaüstü widget'ları** (`widget`): tek süreç, ızgara sistemi; Mağaza'nın Widget'lar sekmesinden
  yönetilir.
- **Ortak** (`ortak`): uygulamaların paylaştığı modüller (dil, yetki, servisler). Modül adları hiçbir
  uygulamanın modül ya da klasör adıyla çakışamaz; özelleştirme bunu denetler.

x86/XFCE'ye özgü parçalar (Calamares kurucu, picom tabanlı Sleek, XFCE panel eşleştiricileri,
GRUB/Plymouth teması, LightDM) bilerek alınmaz.

## Carot Anten

Carot Anten, NetworkManager'ın yönetmediği, ayrılmış bir Ralink RT3070 kart (`wlan_monitor`) için GTK
uygulamasıdır. İki kipi vardır:

- **Standart Mod**: kart kapalı, işlem parolasızdır.
- **Saldırı Modu**: kart monitör kipine alınır; açma ve saldırı her seferinde yönetici parolası ister.

Yetkiler `org.carotos.anten` polkit ilkesindedir, işi `carotos-anten-yonet` yardımcısı yapar, günlük
`journalctl -t carotos-anten`'e düşer. Araçlar kendi menülerinden çalışır; deauth ya da sahte erişim
noktası üreten bir otomasyon yoktur ve özelleştirme bu değişmezi denetler. Kullanım yalnızca kendi
ağında ya da yazılı izinli test ortamında anlatılır.

Araç kataloğu `arac_motor.py` içindedir:

- Gömülü araçlar (wifite, aircrack, bettercap, gsd, former) imajla gelir.
- airgeddon ve fluxion ağır oldukları için GitHub'dan, sürümü sabitlenmiş resmi depodan kurulur
  (airgeddon v12.10, fluxion v6.39). Carot Anten içinden "Carot Anten'den kur" düğmesiyle kurulur,
  kurulduğu sürüm ve kaynak gösterilir, "Kaldır" ile silinir. Kurulum için kartta internet gerekir ve
  `git` paketi imajda bulunur.

Saldırı araçlarının kendi grafik arayüzlerini AUL içine gömme işi ertelendi; önce kullanımı
konuşulacak.

## Donanım sürücüleri ve servisler

- **Fan denetimi** (`fan-control`): PWM14 (pin 11) üzerinden; 60 °C'de açılır, 50 °C'de durur, en az
  45 saniye çalışır. `fan-control ayarla` en düşük çalışır hızı bulur. Servis durur ya da sensör
  okunamazsa fan %100'e çıkar.
- **Sistem tepsisi** (`carotos-tepsi`): ses kaydırıcısı, Bluetooth (D-Bus) ve ağ simgesini tek süreçte
  toplar; volumeicon, blueman ve nm-applet yerine geçer. Ses tuşları buna bağlıdır.
- **Wi-Fi kartları**: USB kimliğine göre adlandırılır. `wlan_normal` normal kullanım kartı,
  `wlan_monitor` Carot Anten'in ayrılmış kartıdır.
- **Firmware çakışması**: `firmware-realtek` ve `firmware-ralink` paketleri kurulunca Mali GPU
  firmware'ini siliyor. Bu yüzden kurulmazlar; gereken dosyalar overlay'de taşınır ve bir apt kilidiyle
  korunur.
- **Bluetooth kulaklık** (BlueALSA, 24. imajda hazır): yalnız a2dp-source, birim udev ile yalnızca
  Bluetooth bağdaştırıcısı takılıyken çalışır. Kulaklık bağlanınca ses ona geçer, koptuğunda geri
  alınır; çalan program yeniden başlatılmaz. Mağaza'nın Servisler bölümünden kapatılır.

## Bellek ve performans

Bellek hedefi, masaüstünde gerçek kullanımın düşük tutulmasıdır. `free -m`'in "used" değeri bu kartta
gerçekte kullanılmayan bir payı da sayar (çekirdeğin düşük su rezervi ve önbellek hesabı), bu yüzden
ölçüm hep iki rakamla verilir: `free`'nin "used" değeri ve gerçek kullanım
(MemTotal − MemFree − Cached − Buffers − SReclaimable).

- **Hafif Mod / Konfor Modu** (`carotos-mod`): varsayılan Hafif Mod'dur, Konfor Modu ek servisleri
  açar. Mağaza'nın Servisler bölümünden ve Karşılama Sihirbazı'ndan seçilir.
- **Frekans**: `cpufrequtils` schedutil yöneticisiyle, A76 çekirdeklerinde en az 1008 MHz.
  `carotos-performans` servisi GPU devfreq alt sınırını yükseltir.
- Sıradaki adaylar ölçümle ele alınır: kalıcı USB izleyici sürecini udev tetiğine çevirmek, Xorg
  glamor'u kapatmak, Bluetooth ve wpa_supplicant'ı isteğe bağlı yapmak.

## Çok dillilik

Arayüz 11 dili destekler. Metinler `ortak/diller/` altındaki JSON dosyalarındadır; bir doğrulama
betiği her İngilizce metnin her dilde karşılığı olduğunu denetler ve eksik varsa derleme durur.
Poligon varyant soruları, başlat menüsü ve CarotPot bildirimleri de çevrildi. İmajda Çince, Japonca
ve Hintçe yazı tipi yoktu; `fonts-droid-fallback` ve `fonts-lohit-deva` eklendi. Başlat düğmesi her
dilde "MENU" yazan bir görseldir.

## Derleme

Derleme bir sanal makinede (Debian, Docker) yapılır. Depo, Armbian build ağacının `userpatches/`
klasörüne ayrı bir kopya olarak eşitlenir (symlink değil), sonra:

```
cd /srv/aul/build && ./compile.sh aul-opi5 build
```

- Derleme bir pty altında (örneğin `script`) çalıştırılırsa "Extracting" aşamasında imleç sorgusunu
  bekleyip takılır; arka planda, stdin kapalı başlatılır.
- Çıktı `output/images/` altındadır: `CarotOS-AUL_*_Orangepi5_trixie_current_6.18.56_minimal.img` ve
  `.sha`. Başarı satırı `Docker run finished ... successful`.
- `customize-image.sh` içindeki `HATA:` satırları, bir denetim tutmazsa derlemeyi bilerek durdurur.
- `compile.sh build` sudo ile çalıştırılmaz. Derleme çıktısı `tail` ile süzülmez: rootfs önbelleğini
  açan `pv` imleç konumu sorar, `tail` cevabı tuttuğu için derleme takılır. Yalnızca `tee` kullanılır.

### Denetim
`denetle.sh` en yeni imajı salt okunur çıkarır (debugfs) ve qemu-aarch64 ile imajın kendi python3'ünü
çalıştırarak kimlik, çekirdek, paket, servis, menü komutu ve simgesi, sözdizimi, izin ve çeviri
denetimi yapar. Geçiş ölçütü "0 hata"dır. İmaj bayt ofsetinden elle de bağlanabilir.

## Depo yapısı

- `sync-apps.sh`: CarotOS uygulamalarını upstream'den, commit'i sabitlenmiş olarak overlay'e kopyalar.
  AUL'a özel dosyalar ayrıştığı için, bir fark görürse hiçbir şey kopyalamadan durur; upstream
  güncellemesi elle birleştirilir.
- `userpatches/config-aul-opi5.conf`: kart, dal, sürüm ve çekirdek kilidi.
- `userpatches/extensions/carotos-aul-icewm.sh`: paket listesi (IceWM, X, Python GTK, güvenlik
  araçları).
- `userpatches/customize-image.sh`: imaj içinde chroot olarak çalışan son adım; kimlik yazımı, overlay
  ve uygulama kurulumu, locale ve klavye, bellek ayarları, yan USB overlay'i, çekirdek sabitleme.
  Eklenen her adım doğrulamalıdır; sessizce geçen bir hata bırakılmaz.
- `userpatches/overlay/rootfs/`: imaja birebir giren dosyalar (uygulamalar, IceWM yapılandırması,
  tty1 otomatik startx).
- `userpatches/overlay/surum.json`: sürüm, ad ve adreslerin tek kaynağı.

## Bilinen sorunlar ve çözümleri

| Sorun | Sebep | Çözüm |
|---|---|---|
| HDMI görüntü yok | 6.18.65 çekirdek regresyonu | 6.18.56'ya kilit, paketler hold |
| Yan USB 2.0 ölü | OTG denetleyicisi gadget kipinde | `carotos-otg-host` overlay (dr_mode=host) |
| İlk kurulum çok uzun | Konum yok, tüm locale'ler üretiliyor | `firstboot.conf` ile dil/saat dilimi önayarı |
| Disk G/Ç hatası, donma | Arızalı USB bellek | Belleği değiştir |
| Derleme "Extracting"te takılı | pty altında imleç sorgusu | Arka planda, stdin kapalı başlat |
| Güç kesilince kart açılmıyor | U-Boot bozulan `armbianEnv.txt`'yi okuyamıyor | boot.cmd yedek rootdev + atomik yazma |
| Klavye İngilizce | Varsayılan XKB | `/etc/default/keyboard` ve xorg Türkçe |
| RKDevTool "Static" | Türkçe karakterli yol | `C:\RKDevTool\` |

## Doğrulama durumu

- **Derleme**: başarılı (Orange Pi 5, trixie, current 6.18.56, minimal); denetimden 0 hata ile geçiyor.
- **Özelleştirme ve kimlik**: imajda doğrulandı (dosya içi ve qemu chroot).
- **Önyükleme**: kartta açıldı (2026-12-19); HDMI, Türkçe klavye ve masaüstü geldi.
- **Kartta kapsamlı test**: sürüyor. Yeni imajlardaki birçok özellik (U-Boot 2026.10, SSD mavi porttan
  açılış, fan denetimi, Carot Anten, BlueALSA) henüz tüm yönleriyle kartta sınanmadı; bu belgede
  nerede sınanmadıysa öyle yazıldı.
- **USB diskler ve güç**: batarya bitmek üzereyken USB diskler düşebiliyor; USB açılış testleri
  adaptörle yapılıyor.

## Sürüm geçmişi

Geliştirme imaj imaj ilerliyor. Başlıca adımlar:

- **Kimlik ve masaüstü temeli**: `surum.json` tek kaynak, IceWM teması, tr_TR locale, Türkçe klavye,
  Karşılama Sihirbazı'nın IceWM sürümü.
- **Çekirdek kilidi**: 6.18.56 (6.18.57 derleme hatası, 6.18.65 HDMI regresyonu).
- **Masaüstü iyileştirmeleri**: picom kompozitör, widget ızgara sistemi, panel ayarları, saat dilimi
  Europe/Istanbul, sertifika aracı.
- **Grafik modu**: GPU/CPU oturumu seçimi ve çökmeye karşı geri düşme, `carotos-kompozitor`,
  `carotos-tepsi`.
- **Kart ölçümüne dayalı düzeltmeler**: frekans yöneticisi ve alt sınırlar, firmware çakışmasının
  çözümü, Hafif/Konfor Modu, ağ simgesinin tepsiye taşınması.
- **Kasma kökü**: DirtyFB çekirdek yaması.
- **Güç kesintisine dayanıklı açılış**: boot.cmd yedek rootdev, atomik `/boot` yazımı.
- **Cyberdeck donanımı**: fan denetimi (PWM14), Wi-Fi kart adlandırma.
- **Hata taraması**: modül gölgeleme düzeltmesi, fstab hızlandırma, USB izleyici tekilleştirme,
  ikinci diskin dosya yöneticisinde gizlenmesi, root'un parolayla SSH girişinin kapatılması.
- **Güvenlik Paneli ve simgeler**: araç listesi ve Mağaza bağlantısı, yetki uyarısı düzeltmesi,
  güncel uygulama simgeleri, `sync-apps.sh` koruması.
- **SSD mavi porttan açılış**: U-Boot 2026.10 ve mavi port USB 2.0 yaması.
- **Carot Anten ve 11 dil**: ayrılmış kart için araç, eksik çevirilerin tamamlanması, widget'ların dile
  bağlanması, CJK ve Hintçe yazı tipleri.
- **Bluetooth kulaklık**: BlueALSA ile a2dp-source.
- **Carot Anten kurulum/kaldırma**: GitHub araçlarını (airgeddon, fluxion) uygulama içinden kurma,
  kaldırma, kaynak ve sürüm gösterimi; Kurtarma'da aynı saniye çakışması düzeltmesi.

## Lisans

Özgün kod (`/opt/carotos` uygulamaları, betikler, overlay yapılandırması) GPL-3.0-or-later ile
dağıtılır; ana CarotOS ile aynı lisans. Tam metin `LICENSE` dosyasındadır.

Dağıtılan imaj birçok paketin bir araya gelmiş hâlidir (Armbian, Debian ve üçüncü taraf araçlar) ve
bu paketlerin her biri kendi lisansında kalır; GPL-3.0 yalnızca projenin özgün kodunu kapsar.

"CarotOS" adı ve havuç logosu bu lisansa dahil değildir. Kod GPL-3.0 olsa da bu ad ve logoyla
değiştirilmiş bir sürüm dağıtmak için ayrıca izin gerekir.
