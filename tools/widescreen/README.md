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

## Değişen yöntemler (65 gövde; ilk 17'si aşağıdaki tabloda, 1.5.1'in 25 ve 1.5.2'nin 5 gövdesi ayrı bölümlerde)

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

## 1.5.1 gövdeleri (25 gövde: 21 yeni, 4 değişen)

Kaynaklar `~/SocialEmpires/work-1.5/<hat>/deliver/` (depo dışında; her hattın üretici betiği ve test kanıtı orada). Depodaki `pcode/methods_new` dosyaları esastır. Hepsi `methods.txt`'te; derleme `build.sh`, birleştirme/denetim `work-1.5/integrate.py` (aynı yöntemin iki teslimde olması, gövde indeksi uyuşmazlığı ve build_pcode.py'nin ürettiği bir yönteme dokunma durdurulur; derlenen SWF'teki her gövde methods_new ile karşılaştırılır).

| Sınıf.yöntem (gövde) | Ne değişti | Neden |
|---|---|---|
| battle.IA.Update (16687) | D1–D5 + D6 (duvarlı kuleye ulaşamayan yakın dövüşçü aradaki duvarı yıkar) + D7 (hedefsiz birim 14 kare içinde dövüşen müttefikinin hedefine katılır, yalnız oyuncu tarafı) | "Yanda savaş dönerken asker kenarda boş duruyor": boş duran birim-saniye 18,4 → 0 |
| battle.IA.BeingAttacked (16694) | D3 + D3b: menzilindeki hedefi döverken menzil dışı bir bina vurursa hedefini bırakmaz | Kule her atışta birimi ulaşamadığı kuleye çekiyordu |
| core.isoengine.IsoUnit.updateAttack (1986) | S1: kadro (Squad) üyeleri kendi hedefini kovalar | Hedef yürüyünce bütün kadro FORCE_MOVE ile sürükleniyordu |
| core.isoengine.IsoFightingElement.calculateDamage (1854) | Sapma max(±4, saldırının ±%20'si), kritik/kalkan/en az 1 aynı | Hasar her vuruşta neredeyse aynıydı |
| core.isoengine.delegates.FireTRexDelegate.onAttack (13714) | Kuyruk ateşi yalnız hedef IsoUnit ise | Binaya vurunca `IsoUnit(...)` TypeError, isIncinerating hep true, T-Rex normal vuruşu bırakıyordu |
| core.isoengine.delegates.NecroScorpionDelegate.onAttack (14169) | `IsoUnit(...)` → `IsoFightingElement(...)` | Binaya vuruşta TypeError bütün simülasyonu durduruyordu |
| core.isoengine.delegates.MedusaDelegate._applyStoneAttack (14018) | Hedef birim değilse çık | Binada TypeError #1034 |
| core.isoengine.IsoUnit.attackSpecialMerlinRed (2002) | null `onAttackFunction` büyünün onAttack'ını ezmiyor | Her özelde Error #1006, büyü hasarsız |
| core.isoengine.delegates.AmazonDelegate.tTick (13129) | Kasırga bitince animasyon ATTACKING'e döner | Binaya 5–9 sn hasarsız aralar |
| core.isoengine.IsoElement.tick (1209) | Tükenen kaynaktaki köylüye yeni seçim döngüsü (kuyruk, otomatik liste, yol sonu ≤ 1 kare, ilk kaynağın 6 kare yakını, en çok 6 deneme); ortak StaticData'nın `elevation`'ına dokunulmuyor | Köylü 2–3 ağaçta duruyordu: bütün o türden ağaçlar "boş kare" sayılıyordu |
| core.isoengine.IsoEngine.findElementsOf (2807) | 8 komşu taşkın doldurma yerine 12 karelik yarıçap | Kesildikçe bölünen ormanın öbür parçası kaçıyordu |
| core.isoengine.IsoUnit.updateMove (2025) | Orman içine tıklanınca yanındaki, tıklanana en yakın ağaçtan başlar | Köylü 2 kare öteye gidip boş duruyordu |
| managers.SoundManager.getBGMChannel (489), loopMusic (491) | Yeni kanala düzey 0 açıkça; döngü MUSIC_VOLUME ile başlar, kısılan eski parça döngüye girmez | Ruffle 0.8.0'da yüklenen kanalın sesi 1 okunuyor: döngüde müzik %20'den 20 kat yükseliyordu |
| core.isoengine.IsoEngine.Update (2696) | Ödül, kamp alanındaki (sandık ±7 ∪ yakın düşman binaları ±3) düşmanlar ölünce açılır; `!Quest.currentQuest is CustomQuest` düzeltildi; 30+ bölümler hiç CustomQuest sayılmaz; sayaç güncellenir | Kenar grupları prensesi kilitliyordu |
| GUI.GuiManager.setVisibleTimerOgres (625) | Trol yüzlü sayaç: "Enemy Camp / N enemies alive (+M)", tıklayınca kamera sıradaki düşmana | 1.4.07 sayacı gizlemişti |
| core.MapInitializer.getEnemyIds (2848), cinit (2824), spawnRemainingIdleTrolls (2834), loadNextQuest (2899) | Kenar: eşikler yarıya + Trol Okçusu 6'dan, gruplar 4–6 (trol oyuncu 8–12). Kamp: bütün türler 10/2/1 ağırlıklı (bayrak `arEnemyTile`) | Kamplar zor, kenar seviyeli |
| core.MapInitializer.spawnInit (2867), Init (2825) | Görev zinciri gövdelerinin üstüne: kamp havuzu bayrağı, `Quest.currentQuest = null`, 30+ bölümleri kamp olarak sürdürme | |
| core.MapInitializer.spawnQuestInMap (2900) | 30–35 → TrollCamp01, TrollCamp02, Kaspar8, DoubleWall, Kaspar9, Kaspar7 | Gizli SP kampları bölüm oldu |
| quest.QuestsInMap.finalizeQuest (4390) | Sonraki bölüm tablodan (insan: 0→30→1, 2→31→3, 4→32→5, 6→33→7, 10→34→11, 12→35→13; trol: (id+1)%30) | |
| quest.QuestsInMap.spawnSavedQuest (4387) | 20'den geniş yerleşim yalnız üst/alt kenar, x ≤ 100−genişlik; kamp hayvanları nötr; kamp kuleleri 10 kule sınırına takılmaz | Satır taşması, eksik kuleler |
| core.isoengine.IsoElement.collect (1218) | 30+ bölümde ödül binası bölüm numarasını ezmez | |
| popups.PopupQuestInfo2.ctor (5795) | Bitiş penceresi biten bölümü zincirden bulur, mevcut metin/görseli kullanır; numara zincirdeki sıra | |
| quest.QuestBase.difficulty (4331), quest.QuestIslaCivilizacion.difficulty (7462) | 2★ can/saldırı ×1,2, 3★ ×1,4 (kopyalar dahil, can çubuğu dolu) | Berke'nin isteği; boss görevleri kendi ölçeğini kullanır |

## 1.5.2 gövdeleri (5 yeni gövde)

Kaynaklar `~/SocialEmpires/work-1.6/<hat>/deliver/` (depo dışında; ölçüm notları orada). Birleştirme/denetim `work-1.6/integrate.py` (61 gövde, 0 sorun).

| Sınıf.yöntem (gövde) | Ne değişti | Neden (ölçüm) |
|---|---|---|
| core.Base.mouseUsed (73) | `overItem` null, mState INQUIRE ve CLICK'in hedefi bir IsoUnit ise birim hâlâ fare altındaymış gibi davranır: imleç karesine yürü emri, seçimi bırakma ve `clickItem(null)` yok | Saldırı emri MOUSE_DOWN'da veriliyor. Bırakışta Ruffle düşmana rollOut gönderiyor (seçim karesi Sprite'ı ya da yürüyen trol), sonra CLICK'i yine de o birime iletiyor (Flash göndermez). `mouseUsed` boş kareye FORCE_MOVE veriyordu. Ezilme 2/16 → 0/10; Berke'nin belirtisi 8/16 → 2/10 |
| core.isoengine.IsoInteractiveElement.clickItem (1280) | Saldırı dalında `startMovements` süresince `tileArray[düşman karesi]` tıklanan düşmana yazılır, sonra eski değer geri konur | Yürüyen birim kareye ancak kare boşsa kaydoluyor; kayıtsız trole tıklama yürü emrine ya da başka trole saldırıya dönüyordu (1/16 → 0/10) |
| core.isoengine.IsoUnit.Update (1984) | AI/GC bayrağı `(kare + iIsoID) % 61 == 0`; `iaIA.Update`'e son tur karesi (`kare - kare % 61`) verilir | Bütün birimler aynı karede IA çalıştırıyordu: o kare 103–406 ms. Sonra en yavaş kare ev 13–15 ms, savaş dönüşü 11–19 ms; her birim yine 61 karede bir |
| core.Base.onTimerProgressiveAdd (51) | `widgetStats` zaten varsa yeni `Stats` yaratılmaz | Her harita yüklemesi gizli bir Stats ekliyordu (gidiş-dönüş başına +2, her biri her kare ENTER_FRAME) |
| core.isoengine.isounits.IsoSnakeDragonElec.doProjectileDamage (9775) | Mermi `Beam` ise `super.doProjectileDamage` | Geçersiz kılan gövdede temel yöntemin "ışın her zaman vurur" koşulu yoktu; ışın uzunluğu vuruş yarıçapını aşıyor, hasar 0. 2016: 92 ışında 2 hasar → 51 ışında 43 (75'er) |

Açık kalanlar: kılıç görünürken basışın düşmanın yanındaki zemine düşmesi (2/10, Ruffle fare altını yalnız fare olayında yeniliyor); `doDragMapQuadrat` seçim karesi Sprite'ı fare olaylarını yutuyor (`mouseEnabled=false` önerisi); savaş dönüşünde görünür öğe sayısı 1874 → 4832 (ekran dışı gizleme yapılmıyor) ve Projectiles katmanında adadan kalan 31 mermi; Electric Dynasty Dragon ışınlanınca saldırı emri düşüyor (`IsoSpecialUnit.setMove`); ateş kulesinde ara sıra `ReferenceError #1065 fireBall`; kalabalık savaşta kare süresi ölçülmedi.

## 1.5.4 gövdesi

| Sınıf.yöntem (gövde) | Ne değişti | Neden (ölçüm) |
|---|---|---|
| core.isoengine.IsoElement.controlAnimation (1210) | 24 `gotoAndStop(N)` yalnız `currentFrame != N` ise, 3 `gotoAndPlay(N)` yalnız `!isPlaying` ise çağrılır | `Base.harvestTimer` (1000 ms) → `onTimerHouseTick` → her binanın `tick()` → `controlAnimation`: kare değişmese de goto. Zamanlayıcıdan gelen her goto Ruffle'da `run_inner_goto_frame` ile bütün sahneyi kuruyor. Berke'nin köyünde 60 sn'de ≥100 ms duruş 51 → 4, tipik 250 → 90 ms; profilde goto payı 2,3 sn → 3 ms (15 sn'de) |

## 1.6.1 gövdeleri

| Sınıf.yöntem (gövde) | Ne değişti | Neden |
|---|---|---|
| core.Base.canBuildTower (150) | her zaman `true` | Berke: kule sınırı kalksın (toplam: arazi parçası × 10) |
| core.Base.towerPerBigTileLimitReached (152) | her zaman `false` | bölge (büyük kare) başına 10 kule sınırı kalksın; duvarların arkası kuleyle doldurulabilsin |
| core.isoengine.IsoBuilding.Update (1937) | saldırı/iyileştirme aralığı `(kare + iIsoID) % iAttackInterval` | ~45 kule hedefi aynı karede arıyordu; her kule yine aynı aralıkla ateş eder |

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
