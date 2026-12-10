# Social Empires.app — macOS uygulama paketi

Bu klasör, bu depodaki Social Empires koruma sunucusunu çift tıkla açılan bir macOS uygulamasına çevirir. Uygulamanın kendi penceresi var, tarayıcı gerekmez.

Uygulama açılınca şunlar olur:

1. Swift ile yazılmış başlatıcı (`Contents/MacOS/SocialEmpires`) bir pencere açar ve "Yükleniyor…" yazar.
2. Başlatıcı, PyInstaller ile dondurulmuş Python sunucusunu (`Contents/Resources/server/se-server`) alt süreç olarak başlatır. Kullandığı port, 5050'den başlayarak 5070'e kadar ilk boş olanıdır.
3. `GET /healthz` her 200 ms'de bir yoklanır; süre sınırı 60 sn. Sunucu `ok` dediğinde `http://127.0.0.1:<port>/` sistemin WKWebView'ında açılır.
4. Oyun Ruffle'da (WebAssembly Flash emülatörü) çalışır.

## Derleme

```bash
macos/build.sh
```

- İlk çalıştırma `macos/venv-build` sanal ortamını kurar: Homebrew Python 3.14, `flask[async]`, `jsonpatch`, `pyinstaller`. Sonraki çalıştırmalar bu adımı atlar.
- Sonraki adımlar sırasıyla:
  - PyInstaller ile sunucu dondurulur.
  - Swift başlatıcı derlenir.
  - Simge üretilir.
  - Paket birleştirilir ve ad-hoc imzalanır.
  - Paketlenmiş sunucuyla kısa bir duman testi yapılır: `/healthz` yanıtı ve giriş sayfası kontrol edilir. `cheats.py` varsa hile panelinin yüklendiği de denetlenir.
- Çıktı: `macos/dist/Social Empires.app` (~1,3 GB; büyük kısmı oyun varlıkları).
- Sunucu kaynakları değiştiğinde aynı komutu tekrar çalıştırmanız yeterli. Betik yalnız `macos/venv-build`, `macos/build` ve `macos/dist` klasörlerine yazar; üçü de git dışında kalır.
- `cheats.py` varsa pakete otomatik eklenir, yoksa paket onsuz kurulur.
- Duman testini atlamak için: `SE_SKIP_SMOKE=1 ./build.sh`
- Başka bir Python kullanmak için: `SE_BUILD_PYTHON=/yol/python3.x ./build.sh` (önce `venv-build` klasörünü çöpe atın).
- Uygulama açıkken derleme yapılamaz; betik bu durumda uyarır.

Ara dosyalar `macos/build/` altında durur (`pyi-work`, `pyi-dist`, `launcher`, `icon`). Silinebilirler; bir sonraki derleme hepsini yeniden üretir.

## Kurulum

```bash
macos/install.sh
```

- `dist/` içindeki uygulamayı `/Applications/Social Empires.app` olarak kopyalar. Aynı diskte APFS klonu kullanıldığı için ek yer kaplamaz.
- Eski bir kopya varsa önce çöp kutusuna (`~/.Trash`) taşınır, silinmez.
- Uygulama açıksa kurulum durur; önce ⌘Q ile çıkın.

## Kayıtlar ve günlükler nerede?

Bütün yazılabilir veriler uygulama paketinin dışında durur. Uygulamayı silmek ya da güncellemek kayıtlara dokunmaz:

```
~/Library/Application Support/SocialEmpires/
  saves/                 imparatorluk kayıtları (+ saves/backups)
  saves/deleted/         listeden silinen imparatorluklar (kayıt + yedekler; elle geri taşınabilir)
  friend/  enemy/        arkadaş ve düşman köyleri
  cache/                 profil resmi önbelleği
  logs/server-YYYYMMDD.log   sunucunun günlük çıktısı (stdout + stderr)
  mods/mods.txt          (isteğe bağlı) mod listesi
  server_config.json     (isteğe bağlı) kullanıcı ayarları; paketteki ayarların üstüne yazılır
  download_assets/       (gerekirse) eksik varlıklar
  .launcher.lock         tek kopya kilidi
```

Menüden de açılabilir: **Oyun → Kayıt Klasörünü Aç** ve **Oyun → Sunucu Günlüğünü Aç**.

## Menüler ve kısayollar

| Menü | Öğe | Kısayol |
|---|---|---|
| Social Empires | Hakkında, Gizle (⌘H), Çık | ⌘Q |
| Social Empires | Ayarlar… ("Uygulama" kartı) | ⌘, |
| Düzen | Geri Al, Kes, Kopyala, Yapıştır, Tümünü Seç (hile panelindeki kutular için) | ⌘Z ⌘X ⌘C ⌘V ⌘A |
| Oyun | Hile Paneli | ⌘K |
| Oyun | Oyunu Yeniden Yükle | ⌘R |
| Oyun | İmparatorluk Seçimi, Kayıt Klasörünü Aç, Sunucu Günlüğünü Aç | — |
| Görünüm | Tam Ekran | ⌃⌘F |
| Pencere | Küçült, Kapat | ⌘M ⌘W |

Menü kısayolları oyundan önce işlenir. Ruffle bir tuşu yakalasa bile ⌘K ve ⌘R çalışır.

## Oyunun içinde

- **Geniş ekran:** varsayılan istemci `SocialEmpires1.4.07sec_wide.swf`. Oyun pencerenin tamamını kullanır ve oyunun kendi tam ekran yerleşimine geçer. Öğretici sırasında klasik 760×600 düzen kullanılır. Klasik istemci giriş sayfasında "Gelişmiş" altından seçilebilir.
- **Mavi dişli:** oyunun ayar sırası açılırken "Uygulama" kartı da açılır: Yeniden yükle, İmparatorluklar, Hile paneli, Görüntü (Akıcı/Keskin), Tam ekran. Aynı kart ⌘, ile de açılır.
- **Tam ekran düğmesi** (dişli sırasında): Mac penceresini tam ekrana alır. Ruffle'ın sağ tık menüsündeki tam ekran ve klasik istemcinin tam ekran düğmesi de aynı şeyi yapar; böylece hile paneli, kartlar ve pencereler tam ekranda da görünür.
- **Ses:** "Uygulama" kartında Müzik ve Efektler kaydırıcıları var (%0–200; %100 oyunun kendi seviyesi). Aç/kapa için oyunun kendi müzik ve ses düğmeleri durur. Seviyeler hemen uygulanır ve saklanır; açılışta müzik ilk saniyeden kayıtlı seviyede çalar. Klasik ve 0.9.26b istemcilerinde müzik ile efektler ayrılamadığı için tek "Ses" kaydırıcısı çıkar.
- **İmparatorluk listesi:** her imparatorluğun yanında bir Sil düğmesi var. Onaydan sonra kayıt ve yedekleri `saves/deleted/` altına taşınır; listede çıkan "Geri al" hemen geri getirir. Aynı isimle ikinci bir imparatorluk kurulamaz (büyük/küçük harf ve fazla boşluk fark sayılmaz); isim yazılırken uyarı çıkar.
- **Hızlandırma:** oyunun kendi "hemen bitir" düğmeleri o beklemeyi 1/4/8/24 saat ya da tamamen kısaltmayı önerir. Bu düğmeler Soul Mixer, kışla ve Town Hall kuyrukları, ejderha ve canavar yuvası ile ejderha binicisinde var (Bahamut tapınağında oyunun nakitle hızlandırma düğmesi yok). Ödeme oyuncunun kendi nakdiyle yapılır, saati 1 nakit. "Hemen bitir" oyunun düğmesinde yazan fiyatı geçmez.
- **Görüntü: Akıcı** (varsayılan) çizim çözünürlüğünü 1,5x'te tutar. Retina ekranda tam ekran akıcı kalır.
- **Kaydetme:** Yeniden yükle, İmparatorluklar ve çıkış önce oyunun bekleyen komutlarını (son birlik hareketleri dahil) hemen gönderir, sunucuya ulaşınca devam eder. "Kaydediliyor…" ekranı genelde bir saniyeden kısa sürer. Geniş ekran istemcisi dışında oyunun bir sonraki gönderimi beklenir (6 sn).
- **Önbellek:** uygulama her açılışta WebKit'in HTTP önbelleğini temizler; ayarlar (`localStorage`) kalır. Sunucu oyun dosyalarını bir gün önbellekte tutulacak şekilde gönderdiği için, yeni sürümde değişen bir dosya böylece eskisiyle karışmaz.

## Nasıl çalışıyor? (kısa teknik not)

- **Başlatıcı:** `launcher/*.swift`. AppKit ve WebKit kullanır; storyboard ya da Xcode projesi yoktur ve `swiftc` ile derlenir.
  - `Support.swift`: yollar, boş port bulma, tek kopya kilidi.
  - `ServerController.swift`: sunucu sürecini başlatır, `/healthz` yoklamasını yapar ve sunucuyu durdurur.
  - `MainWindowController.swift`: pencere, WKWebView, bağlantı kuralları, JS alert/confirm/prompt pencereleri.
  - `StatusView.swift`: yükleniyor ve hata ekranı.
  - `AppDelegate.swift`: menüler ve yaşam döngüsü.
- **Bağlantı kuralı:** `http://127.0.0.1:<port>/…` ve `about:blank` uygulamanın içinde açılır. Başka her http(s) bağlantısı (Discord, GitHub …) varsayılan tarayıcıda açılır.
- **Çıkış:** Önce sunucuya SIGTERM gönderilir. Sunucu devam eden bir kaydın bitmesini en çok 3 sn bekler. 5 sn içinde kapanmazsa SIGKILL gönderilir.
- **Başlatıcı çökerse:** Sunucuya `SE_PARENT_PID` ortam değişkeni verilir. Paketlenmiş sunucudaki PyInstaller çalışma kancası (`pyi_rth_se_app.py`) yarım saniyede bir `getppid()` değerine bakar. Başlatıcı ölmüşse (SIGKILL dahil) sunucu kendini kapatır. Kanca yalnız paketlenmiş sunucuda çalışır, `src/` koduna dokunmaz.
- **Tek kopya:** Aynı paket kimliğiyle açık bir kopya varsa yeni kopya onu öne getirir ve kapanır. Ek olarak kayıt klasöründeki `.launcher.lock` üzerinde `flock` tutulur, böylece iki sunucu aynı kayıtlara asla aynı anda yazmaz.
- **Hata ayıklama:** WKWebView incelenebilir (`isInspectable`). Safari → Geliştir menüsü → bu Mac → Social Empires.

## Dosyalar

```
app/
  build.sh               derleme betiği (bütün ayarlar en üstte: ad, sürüm, paket kimliği)
  install.sh             /Applications'a kurulum
  server.spec            PyInstaller tarifi (one-folder)
  pyi_rth_se_app.py      paketlenmiş sunucuya eklenen çalışma kancası (SIGTERM + ebeveyn bekçisi)
  launcher/*.swift       başlatıcı kaynakları
  icon/make_icon.swift   simge çizici (oyundaki kalkan görseli + yuvarlatılmış kare zemin)
```

## Bilinen sınırlamalar

- Paket yalnız **arm64** (Apple Silicon) için derlenir ve **ad-hoc** imzalıdır. Bu Mac'te sorunsuz açılır. Başka bir Mac'e internetten indirilerek taşınırsa Gatekeeper engelleyebilir.
- Varlıklar pakete gömülüdür; uygulama ~1,3 GB tutar.
- Port 5050 doluysa 5051… kullanılır. Bu durumda tarayıcı tarafındaki küçük ayarlar (ör. hile panelinin açık kalması, ses seviyeleri, `localStorage`) port başına ayrı tutulur. Oyun kayıtları etkilenmez.
- Pencere küçültülür ya da tamamen örtülürse WebKit sayfayı yavaşlatabilir ve oyun duraklayabilir (Safari'deki gibi). Bu durum ölçülmedi.
- Pencereyi kapatmak (⌘W ya da kırmızı düğme) uygulamadan da çıkar ve sunucuyu durdurur.
- Eksik bir varlık CDN'den indirilmek istenirse HTTPS sertifikaları için Homebrew'un OpenSSL sertifika dosyası kullanılır. Bu Mac'te var; Homebrew olmayan bir Mac'te bu indirme başarısız olur. Varlıklar zaten pakette olduğu için normal oyunda bu durum yaşanmaz.
- Sunucu Flask/Werkzeug geliştirme sunucusudur ve yalnız 127.0.0.1'i dinler; dışarıya açık değildir.
