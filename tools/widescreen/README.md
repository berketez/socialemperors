# Geniş ekran istemcisi: SocialEmpires1.4.07sec_wide.swf

Kaynak: `assets/flash/SocialEmpires1.4.07sec_fixed.swf` (dokunulmadı).
Çıktı: `assets/flash/SocialEmpires1.4.07sec_wide.swf`.

Yeniden üretmek için Python 3, Java ve JPEXS FFDec (https://github.com/jindrapetrik/jpexs-decompiler) gerekir:

```bash
FFDEC_JAR=/yol/ffdec-cli.jar tools/widescreen/build.sh
```

1. `build_pcode.py` özgün yöntem p-code'larını (`pcode/methods_orig/`) okur ve geniş ekran gövdelerini (`pcode/methods_new/`) yazar.
2. JPEXS `-replace`, `methods.txt`'te listelenen her yöntemi gövde indeksiyle yerine koyar.

Fark dosyaları:
- `diffs/pcode_methods.diff`: yöntem p-code'u.
- `diffs/as_decompiled.diff`: decompile edilmiş AS.

## Değişen yöntemler (31 gövde, 13 sınıf; ilk 17'si aşağıdaki tabloda)

| Sınıf.yöntem (gövde) | Ne değişti | Neden |
|---|---|---|
| core.Base.testStageCheck (9) | `EXACT_FIT` → `NO_SCALE` | Sahne pencere boyunda olsun, gerilmesin. SELoader zaten NO_SCALE başlıyor. |
| core.Base.init (15) | `EXACT_FIT` → `NO_SCALE` | Aynı neden. |
| core.Base.getStageDimensions (237) | Her durumda `{stageWidth, stageHeight}` döner. Eskiden tam ekranda fullScreenWidth/Height, değilse sabit 760×600 dönüyordu. | Bütün yerleşim gerçek sahne boyunu kullanmalı. Ruffle'da fullScreenWidth/Height, ekran ölçeklemesiyle stageWidth/Height'tan farklı. |
| core.Base.changeBGColor (220) | Arka plan dikdörtgeni fullScreen* → stage* | Arka plan rengi sahnenin tamamını örtsün. |
| core.Base.resizeBGColor (221) | Çizmeden önce `graphics.clear()` | Artık her boyut değişiminde çağrılıyor; temizlenmezse dolgular üst üste birikirdi. |
| core.Base.tutorialCheck (116) | Öğretici başlayınca `Base.Gui.onFullScreenChange()` | Öğretici için klasik yerleşime geçilir (aşağıya bakın). |
| core.Base.onTutorialCompleted (113) | Başta `Base.Gui.onFullScreenChange()` | Öğretici bitince geniş yerleşime dönülür. |
| GUI.GuiManager.ctor (550) | `stage.addEventListener(Event.RESIZE, onFullScreenChange)` | Pencere boyutu ya da macOS tam ekranı değişince yerleşim yenilensin. |
| GUI.GuiManager.destroy (602) | RESIZE dinleyicisi de kaldırılır | Simetri. |
| GUI.GuiManager.onFullScreenChange (628) | Parametre tipi `FullScreenEvent` → `Event`. Sinyal ve onRollOptions'tan sonra `resizeBGColor()` çağrılır; açık bir modal örtü (buttonCover) varsa adjustCover'ın boyut/konum hesabıyla sahneye yeniden oturtulur. | RESIZE olayı da bu yöntemi çağırıyor; açık popup'ın karartması yeni boyutu da örtmeli. |
| GUI.GuiManager.onClickOptions (567) | Önce `ExternalInterface.call("SE_APP.gameOptions", bOptionsHidden, x, y, w, h)` (try/catch içinde), sonra özgün aç/kapa | Lider isteği: dişli, uygulama kartını açıp kapatsın. |
| GUI.GuiManager.toggleFullscreen (643) | Koruma ve bf/bfo ikon değişimi aynı. `ExternalInterface.available` ise `ExternalInterface.call("SE_APP.toggleFullScreen")`, değilse ya da çağrı hata atarsa özgün displayState kodu çalışır. | Lider isteği: oyunun tam ekran düğmesi gerçek macOS tam ekranını açıp kapatsın. |
| GUI.states.StateNormal.onFullScreenChange (3553) | Gelen durumdan bağımsız olarak her zaman `setFullScreen()` | Tek yerleşim var. setNormalScreen artık hiç çağrılmıyor (ölü kod). |
| GUI.states.StateNormal.enter (3549) | Sonda `gm.onFullScreenChange()` | Normal duruma her girişte (açılış, savaştan dönüş) mevcut boya göre yerleşim kurulur; seçenek paneli sağ kenara alınır. |
| GUI.states.StateNormal.setFullScreen (3555) | Oyunun kendi tam ekran yerleşimi, ama idempotent (ayrıntı aşağıda) | Her RESIZE'da çalışabilsin, kaymalar birikmesin. |
| GUI.states.StateSpy.adjustScreen (3638) | `600` ve `fullScreenHeight` → `stageHeight` | PvP keşif düğmeleri (Attack, Find Next, My Town) sahnenin altına otursun. |
| popups.MissionPopup.adjustToScreen (3465) | `y = max(825, H-125) - parent.y`. Eskiden normalde H/2, tam ekranda 0 idi. | Tam ekran formülü H < ~830 iken hedef düğmelerini sahnenin üstüne itiyordu. Yeni formül: geniş yerleşimde `max(0, 950-H)`, klasik yerleşimde özgün 300. |

## Hızlandırma kancaları (lider isteği, 22 gövdeye çıktı)

Her "hemen bitir / şimdi al" tıklama işleyicisinin başına şu eklendi:

`handled = ExternalInterface.call("SE_APP.speedUp", kind, ref, x, y, w, h, price) === true`

- `x, y, w, h`: `event.currentTarget.getBounds(stage)`.
- `price`: özgün düğmenin çekeceği nakit.
- Çağrı try/catch içinde. Yalnız tam `true` dönerse özgün gövde atlanır; aksi hâlde özgün gövde aynen çalışır.

| Sınıf.yöntem (gövde) | kind | ref | price |
|---|---|---|---|
| popups.PopupSoulMixer.onBtnSpeedUp (16064) | queue | Soul Mixer binasının `attrs["bq"]` değeri | `Math.ceil(getData(bina).processingUnitTimeRemaining / 3600)` (etiketteki sayı) |
| GUI.extendedPortraits.EP_SelfBarracksBuilding.speedUp (10625) | queue | `this.building` üzerinden `attrs["bq"]` | `int(Math.ceil(getData(bina).remainingSeconds / 3600)) * Config.COST_SPEED_UP_UNIT_QUEUE` |
| popups.PopupDragons.clickGetnow (6051) | dragonNest | "" | `getCash()` |
| popups.PopupMonstersNest.clickGetnow (5315) | monsterNest | "" | `getCash()` |
| popups.PopupDragonRiderTraining.clickGetNow (4935) | rider | "" | `cashRider` |

- `onFastTrainClick` değişmedi.
- Bahamut tapınağına kanca eklenmedi: oyunda nakitle hızlandırma düğmesi yok. Statik `clickGetnow` yalnız yönetici panelindeki "FF Timer Bahamut" düğmesine bağlı.

## Görev zinciri ve birlik zekâsı (6 gövde)

Bu gövdeler `pcode/methods_new` içinde hazır p-code olarak duruyor; özgünleri `pcode/methods_orig` altında. `build_pcode.py` bunlara dokunmuyor, `build.sh` onları olduğu gibi yerine koyuyor. Onları üreten betikler ayrı çalışma klasörlerindeydi; depoda yalnız sonuçları var.

| Sınıf.yöntem | Gövde | Ne değişti |
|---|---|---|
| core.MapInitializer.Init | 2825 | Görev zinciri: 4 saatlik bekleme bitince bölüm kurulur, kayıttaki kamp korunur (0.9.26b davranışı; 1.0.1–1.4.07 hiçbir bölümü başlatmıyor, kampı her yüklemede satıyordu). Eksik `countdownTimerOgres` yaratılır. |
| core.MapInitializer.spawnInit | 2867 | 0.9.26b'deki `spawnQuestInMap(currentQuestId)` çağrısı geri geldi. |
| battle.IA.Update | 16687 | D1: hareketi bittiği hâlde kalan `FORCE_MOVE` durumu çözülür (eve dönen savunmacı sağır kalıyordu). D4: okçu önce kendi menzilinde hedef arar; yolu olmayan hedefte yakındaki birimler denenir. |
| battle.IA.TargetDead | 16691 | D5: öldürdükten sonra yeni hedef birimin kendi yerinden aranır (önce menzili, sonra 10 kare), yoksa eski davranış. |
| battle.IA.BeingAttacked | 16694 | D3: saldırılan birim saldırana döner (silahlı binaya vururken onu döven askere de); 8 kare içindeki en çok 8 müttefike haber verir. |
| battle.IA.NearbyAllyAttacked | 16695 | D2: boştaki müttefik yardıma gelir; meşgul birim yalnız menzilindeki bir saldırgan için işini bırakır. |

Ruffle notu: geriye dallanan bir döngünün başında `label` opcode'u yoksa Ruffle VerifyError #1021 verir.

## Döndürme düzeltmesi (Barracks I)

- **Neden:** `infanteria1.swf`'in dışa aktarılan sınıfı tek kareli. Ayna görüntü yalnız ana zaman çizelgesinin 2. karesinde duruyor (PlaceObject2, scaleX -1, tx +324), oyun ise o ana zaman çizelgesini hiç örneklemiyor. Bu yüzden `gotoAndStop(2)` hiçbir şey yapmıyor. Bu bir Ruffle hatası değil; Flash'ta da aynı sonuç çıkar.
- **Kapsam:** max_frame = 2 olan ve dosyası yerelde bulunan 891 bina sprite'ı tarandı (`harness/swfscan2.py`):
  - 882'si 2 kareli sınıf, yani sorunsuz;
  - 1'i bozuk: yalnız `infanteria1`;
  - 7'si hiç ikinci yönü olmayan tek kareli sınıf: `aliados`, `esfingecabra`, `esfingere`, `perrodorado`, `perronegro`, `pharaoh`, `tajMahal`.
- **Düzeltme:**
  - `IsoElement.setGraphic` (gövde 1213) ve `IsoElement.changeDirection` (gövde 1236) değişti.
  - Koşul: sheet tek kareli (`totalFrames == 1`), öğe IsoUnit değil ve `max_frame > 1`.
  - Bu koşulda yön tekse `scaleX = -1` yapılır ve x, `2*bounds.x + bounds.width` kadar kaydırılır; varlığın kendi 2. karesiyle aynı ayna.
  - `changeDirection` önce `scaleX = 1` ve özgün x ile sıfırlar, sonra aynalar.
  - Sonuç olarak `pharaoh` ve benzeri 7 bina da artık aynalanarak döner.

## seSpeedUp geri çağrısı

- **Kayıt:** `ExternalInterface.addCallback("seSpeedUp", fn)`. GuiManager yapıcısında, try/catch içinde yapılıyor.
- **İmza:** `fn(kind:String, ref:String, seconds:int, cost:int):String`.
- **Gövde:** oyunda hiç çağrılmayan boş `GuiManager.setToFullScreen(...rest)` metoduna (gövde 629) taşındı.
- **Kaynak:** `speedup_src/GameMode.as`. JPEXS ile bir kez karalama olarak derlendi; `SEP_*` adları gerçek özel alanlarla değiştirilerek aktarıldı.
- **Dönüş değerleri:** "ok", "nocash", "notfound", "badkind", "bad" ya da "error:<mesaj>".
- **SE_APP.speedUp imzası:** `(kind, ref, x, y, w, h, price, remaining, cash)`.
- Kaynak dosyalar depoda: `speedup_src/GameMode.as` ve `speedup_src/seSpeedUp.compiled.pcode`. `build_pcode.py` bunları okur; 1.4.1'den önce depoda yoktular ve betik o noktada duruyordu.

## seSetVolume ve seFlush geri çağrıları (1.4.1)

İkisi de aynı gövdeye (`setToFullScreen`, gövde 629) kayıtlı ve GuiManager yapıcısında `seSpeedUp`'ın yanında kaydediliyor. Gövde ilk argümana bakıp yönleniyor. Bu iki dal elle yazılmış p-code; `build_pcode.py` içinde AS karşılıklarıyla birlikte duruyor.

- **`seSetVolume("volume", müzik, efekt)`**
  - Neden: oyun müziği ve efektleri yalnız açıp kapatıyor; seviyeler sabit `SoundManager.MUSIC_VOLUME = SFX_VOLUME = 0.25`.
  - Değerler SoundTransform düzeyi, 0..1 arası.
  - İki statiği ayarlar. Efektler yeni seviyeyi bir sonraki çalışta alır.
  - O an çalan müzik kanalının sesini de değiştirir: `Base.Sound._bgmChannels[currentBGM]`; SoundManager'ın özel alanları `PrivateNamespace("*","17")`.
  - Dönüş: oyundan geri okunan değerler, `"ok:<müzik>,<efekt>,<çalan müziğin sesi ya da -1>"`. 0..1 dışı ya da sayı olmayan değerde `"bad"`.
  - Sayfa (`app_play.html`, `SE_APP.volume`): kaydırıcılar %0–200, %100 = 0.25.
- **`seFlush("flush")`**
  - Çağırdıkları: `Base.Commands.onTimerSendUnitMoveCommands(null)` ve `Base.Commands.sendCommands()`.
  - Dönüş: `"ok:<kuyrukta kalan>,<yolda paket var mı>"`.
  - Neden: istemci birlik hareketlerini 6 sn'de bir kuyruğa koyuyor (`Config.TIMER_UNITMOVE_COMMANDS`), kuyruğu da `push_time`'da bir gönderiyor. Eski sabit 6 sn bekleme, çıkıştan hemen önceki hareketi kaçırabiliyordu.
  - Sayfa bunu çağırıp kuyruk boşalana kadar bekliyor: yeniden yükleme, imparatorluk listesi ve çıkışta (`flushThen`, `beginSaving`).

## setFullScreen: idempotent yerleşim

- Kenar boşlukları: `gm.x = W/2 - 380`, `gm.y = H - 125`.
- Üst çubuklar (experienceBar, topLeft, topRight, barraAttackArriba, cash, addCashButton) yalnız fark kadar kaydırılır:
  - `yeniKayma = 525 - gm.y`
  - `fark = yeniKayma - fullscreenYShift`
  - Sonra `fullscreenYShift = yeniKayma`.
- Diğer öğeler:
  - zoomSlider sağ kenara;
  - bgBar.y = 0;
  - missionBox.adjustToScreen;
  - viralButtonPanel;
  - storeWindow.y = -H/2 - 150;
  - centerBuildings.
- try/catch içinde: confirm/alert pencereleri, duraklatma perdesi ve `centerPopups`.

Öğretici sırasında (`Base.Main.tutorialMode`):
- **Sorun:** TutorialMain diyalog, ok ve karartmayı sabit 760×600 koordinatlara koyar. Oyunun kendisi de öğreticide tam ekrana izin vermez.
- **Çözüm:**
  - Sahne `SHOW_ALL` olur ve ortalanır (`align = ""`). Ruffle 760×600'ü en-boy oranını koruyarak sığdırır, kenarlara letterbox koyar (klasik kutu görünümü).
  - setNormalScreen değerleri (gm 0/525, zoomSlider 736, bgBar -49, viral 760, mağaza -500) uygulanır. Çubuklar mevcut kayma kadar geri alınır.
- Öğretici bitince `NO_SCALE` ve `TOP_LEFT` ile geniş yerleşime dönülür.

## Test aracı

Bu araç geliştirme sırasında kullanıldı ve bu depoya konmadı; aşağıdaki satırlar nasıl sınandığını anlatır.

- `harness/ctl.py` + `harness/cmd.py`: kendi başlattığımız başsız Chromium. Uzaktan tıklama, boyut değiştirme ve ekran görüntüsü alır.
- `harness/wk/`: perf'teki WKWebView aracının kopyası. Pencere yeniden boyutlanabilir; `resize` ve `fullscreen` adımları ve SWF seçimi eklendi.
- `srv/`: src'ye sembolik bağlar. Tek fark, yamalı `templates/app_play.html` kopyası (patches/01 uygulanmış).
- `data/`: testdata kopyası.
- Ekran görüntüleri: `shots/`.
