# Geniş ekran istemcisi: SocialEmpires1.4.07sec_wide.swf

Kaynak: `assets/flash/SocialEmpires1.4.07sec_fixed.swf` (dokunulmadı).
Çıktı: `assets/flash/SocialEmpires1.4.07sec_wide.swf`.

Yeniden üretmek için Python 3, Java ve JPEXS FFDec (https://github.com/jindrapetrik/jpexs-decompiler) gerekir:

```bash
FFDEC_JAR=/yol/ffdec-cli.jar tools/widescreen/build.sh
```

1. `build_pcode.py` özgün yöntem p-code'larını (`pcode/methods_orig/`) okur ve yeni gövdeleri (`pcode/methods_new/`) yazar.
2. JPEXS `-replace`, `methods.txt`'te listelenen her yöntemi gövde indeksiyle yerine koyar.

Fark dosyaları:
- `diffs/pcode_methods.diff`: yöntem p-code'u.
- `diffs/as_decompiled.diff`: decompile edilmiş AS.

## Değişen yöntemler (22 gövde, 10 sınıf; ilk 17'si aşağıdaki tabloda)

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
| GUI.GuiManager.onClickOptions (567) | Önce `ExternalInterface.call("SE_APP.gameOptions", bOptionsHidden, x, y, w, h)` (try/catch içinde), sonra özgün aç/kapa | Dişli, uygulamanın "Uygulama" kartını açıp kapatsın. |
| GUI.GuiManager.toggleFullscreen (643) | Koruma ve bf/bfo ikon değişimi aynı. `ExternalInterface.available` ise `ExternalInterface.call("SE_APP.toggleFullScreen")`, değilse ya da çağrı hata atarsa özgün displayState kodu çalışır. | Oyunun tam ekran düğmesi gerçek macOS tam ekranını açıp kapatsın. |
| GUI.states.StateNormal.onFullScreenChange (3553) | Gelen durumdan bağımsız olarak her zaman `setFullScreen()` | Tek yerleşim var. setNormalScreen artık hiç çağrılmıyor (ölü kod). |
| GUI.states.StateNormal.enter (3549) | Sonda `gm.onFullScreenChange()` | Normal duruma her girişte (açılış, savaştan dönüş) mevcut boya göre yerleşim kurulur; seçenek paneli sağ kenara alınır. |
| GUI.states.StateNormal.setFullScreen (3555) | Oyunun kendi tam ekran yerleşimi, ama idempotent (ayrıntı aşağıda) | Her RESIZE'da çalışabilsin, kaymalar birikmesin. |
| GUI.states.StateSpy.adjustScreen (3638) | `600` ve `fullScreenHeight` → `stageHeight` | PvP keşif düğmeleri (Attack, Find Next, My Town) sahnenin altına otursun. |
| popups.MissionPopup.adjustToScreen (3465) | `y = max(825, H-125) - parent.y`. Eskiden normalde H/2, tam ekranda 0 idi. | Tam ekran formülü H < ~830 iken hedef düğmelerini sahnenin üstüne itiyordu. Yeni formül: geniş yerleşimde `max(0, 950-H)`, klasik yerleşimde özgün 300. |

## Hızlandırma kancaları (22 gövdeye çıktı)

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
