"""Builds the patched method bodies (pcode/methods_new/*.pcode) from the originals (pcode/methods_orig/).

Every edit is either a checked text substitution in the original method p-code or a full method body
written below. Run: python3 harness/build_pcode.py   (then ./build.sh to make the SWF)
"""
import os, re, sys

WS = os.path.dirname(os.path.abspath(__file__))	# tools/widescreen in the repo
ORIG = os.path.join(WS, "pcode/methods_orig")
NEW = os.path.join(WS, "pcode/methods_new")
os.makedirs(NEW, exist_ok=True)


def rd(name):
    return open(os.path.join(ORIG, name + ".pcode"), encoding="utf-8").read()


def wr(name, text):
    open(os.path.join(NEW, name + ".pcode"), "w", encoding="utf-8").write(text)


def sub1(text, old, new, count=1):
    n = text.count(old)
    assert n == count, f"expected {count}x {old!r}, found {n}"
    return text.replace(old, new)


# ---------------------------------------------------------------- core.Base
# testStageCheck / init: the client forced EXACT_FIT (760x600 stretched). Use NO_SCALE so the stage
# is the real window size (SELoader already starts in NO_SCALE).
for m in ("Base.testStageCheck", "Base.init"):
    wr(m, sub1(rd(m), 'getproperty QName(PackageNamespace(""),"EXACT_FIT")',
                      'getproperty QName(PackageNamespace(""),"NO_SCALE")'))

# getStageDimensions: always the real stage size (was fullScreenWidth/Height in full screen, else the
# constant 760x600). Ruffle's fullScreenWidth/Height differ from stageWidth/Height with display scaling.
wr("Base.getStageDimensions", """method
   name null
   returns QName(PackageNamespace(""),"Object")

   body
      maxstack 4
      localcount 2
      initscopedepth 10
      maxscopedepth 11

      code
         getlocal0
         pushscope
         getlocal0
         callproperty QName(PackageNamespace(""),"getStage"), 0
         coerce QName(PackageNamespace("flash.display"),"Stage")
         setlocal1
         pushstring "width"
         getlocal1
         getproperty QName(PackageNamespace(""),"stageWidth")
         pushstring "height"
         getlocal1
         getproperty QName(PackageNamespace(""),"stageHeight")
         newobject 2
         returnvalue
      end ; code
   end ; body
end ; method
""")

# changeBGColor: background colour rectangle sized to the stage (was fullScreenWidth/Height)
t = rd("Base.changeBGColor")
t = sub1(t, 'getproperty QName(PackageNamespace(""),"fullScreenWidth")', 'getproperty QName(PackageNamespace(""),"stageWidth")')
t = sub1(t, 'getproperty QName(PackageNamespace(""),"fullScreenHeight")', 'getproperty QName(PackageNamespace(""),"stageHeight")')
wr("Base.changeBGColor", t)

# resizeBGColor: (now called on every stage resize) clear the old rectangle before drawing the new one,
# otherwise every resize would add one more fill to the shape
t = rd("Base.resizeBGColor")
t = sub1(t, """ofs0010:
         getproperty QName(PackageNamespace(""),"backGroundColorShape")
         pushnull
         ifeq ofs0043
""", """ofs0010:
         getproperty QName(PackageNamespace(""),"backGroundColorShape")
         pushnull
         ifeq ofs0043
         getlocal0
         getproperty QName(PackageNamespace(""),"backGroundColorShape")
         getproperty QName(PackageNamespace(""),"graphics")
         callpropvoid QName(PackageNamespace(""),"clear"), 0
""")
wr("Base.resizeBGColor", t)

# ---------------------------------------------------------------- GUI.GuiManager
# constructor: also listen to Event.RESIZE (window resized / macOS full screen) with the same handler
t = rd("GuiManager.ctor")
t = sub1(t, """ofs01a5:
         getproperty QName(PackageNamespace(""),"FULL_SCREEN")
         getlocal0
         getproperty QName(PackageNamespace(""),"onFullScreenChange")
         callpropvoid QName(PackageNamespace(""),"addEventListener"), 2
""", """ofs01a5:
         getproperty QName(PackageNamespace(""),"FULL_SCREEN")
         getlocal0
         getproperty QName(PackageNamespace(""),"onFullScreenChange")
         callpropvoid QName(PackageNamespace(""),"addEventListener"), 2
         getlex QName(PackageNamespace("core"),"Base")
         getproperty QName(PackageNamespace(""),"Main")
         callproperty QName(PackageNamespace(""),"getStage"), 0
         getlex QName(PackageNamespace("flash.events"),"Event")
         getproperty QName(PackageNamespace(""),"RESIZE")
         getlocal0
         getproperty QName(PackageNamespace(""),"onFullScreenChange")
         callpropvoid QName(PackageNamespace(""),"addEventListener"), 2
""")
wr("GuiManager.ctor", t)

# destroy: remove the RESIZE listener too
t = rd("GuiManager.destroy")
t = sub1(t, """         getlex QName(PackageNamespace("flash.events"),"FullScreenEvent")
         getproperty QName(PackageNamespace(""),"FULL_SCREEN")
         getlocal0
         getproperty QName(PackageNamespace(""),"onFullScreenChange")
         callpropvoid QName(PackageNamespace(""),"removeEventListener"), 2
""", """         getlex QName(PackageNamespace("flash.events"),"FullScreenEvent")
         getproperty QName(PackageNamespace(""),"FULL_SCREEN")
         getlocal0
         getproperty QName(PackageNamespace(""),"onFullScreenChange")
         callpropvoid QName(PackageNamespace(""),"removeEventListener"), 2
         getlex QName(PackageNamespace("core"),"Base")
         getproperty QName(PackageNamespace(""),"Main")
         callproperty QName(PackageNamespace(""),"getStage"), 0
         getlex QName(PackageNamespace("flash.events"),"Event")
         getproperty QName(PackageNamespace(""),"RESIZE")
         getlocal0
         getproperty QName(PackageNamespace(""),"onFullScreenChange")
         callpropvoid QName(PackageNamespace(""),"removeEventListener"), 2
""")
wr("GuiManager.destroy", t)

# onFullScreenChange(e:Event = null): parameter widened from FullScreenEvent to Event (it now also gets
# Event.RESIZE). After the layout signal: background colour and an open modal cover follow the stage.
GM_OBJ = ('[PrivateNamespace("*","3"),PackageNamespace(""),PackageNamespace("GUI"),PrivateNamespace("*","13"),'
          'PackageInternalNs("GUI"),Namespace("http://adobe.com/AS3/2006/builtin"),ProtectedNamespace("_-FQ"),'
          'StaticProtectedNs("_-FQ"),StaticProtectedNs("GuiMC"),StaticProtectedNs("flash.display:MovieClip"),'
          'StaticProtectedNs("flash.display:Sprite"),StaticProtectedNs("flash.display:DisplayObjectContainer"),'
          'StaticProtectedNs("flash.display:InteractiveObject"),StaticProtectedNs("flash.display:DisplayObject"),'
          'StaticProtectedNs("flash.events:EventDispatcher"),StaticProtectedNs("Object")]')
COVER = 'QName(PrivateNamespace("*","3"),"buttonCover")'
wr("GuiManager.onFullScreenChange", f"""method
   name null
   flag HAS_OPTIONAL
   param QName(PackageNamespace("flash.events"),"Event")
   optional Null()
   returns QName(PackageNamespace(""),"void")

   body
      maxstack 5
      localcount 4
      initscopedepth 11
      maxscopedepth 12

      code
         getlocal0
         pushscope
         getlocal0
         getproperty QName(PackageNamespace(""),"sigFullScreenChange")
         getlex QName(PackageNamespace("core"),"Base")
         getproperty QName(PackageNamespace(""),"Main")
         callproperty QName(PackageNamespace(""),"getStage"), 0
         getproperty QName(PackageNamespace(""),"displayState")
         callpropvoid QName(PackageNamespace(""),"dispatch"), 1
         getlocal0
         callpropvoid QName(PackageNamespace(""),"onRollOptions"), 0
         getlex QName(PackageNamespace("core"),"Base")
         getproperty QName(PackageNamespace(""),"Main")
         callpropvoid QName(PackageNamespace(""),"resizeBGColor"), 0
         getlocal0
         getproperty {COVER}
         pushnull
         ifeq Lend
         getlocal0
         getproperty {COVER}
         getproperty QName(PackageNamespace(""),"parent")
         pushnull
         ifeq Lend
         getlex QName(PackageNamespace("core"),"Base")
         getproperty QName(PackageNamespace(""),"Main")
         callproperty QName(PackageNamespace(""),"getStageDimensions"), 0
         coerce QName(PackageNamespace(""),"Object")
         setlocal2
         getlocal0
         getproperty {COVER}
         getlocal2
         getproperty Multiname("width",{GM_OBJ})
         pushdouble 1.2
         multiply
         setproperty QName(PackageNamespace(""),"width")
         getlocal0
         getproperty {COVER}
         getlocal2
         getproperty Multiname("height",{GM_OBJ})
         pushdouble 1.2
         multiply
         setproperty QName(PackageNamespace(""),"height")
         getlocal0
         getproperty {COVER}
         getproperty QName(PackageNamespace(""),"parent")
         findpropstrict QName(PackageNamespace("flash.geom"),"Point")
         pushbyte 0
         dup
         constructprop QName(PackageNamespace("flash.geom"),"Point"), 2
         callproperty QName(PackageNamespace(""),"globalToLocal"), 1
         coerce QName(PackageNamespace("flash.geom"),"Point")
         setlocal3
         getlocal0
         getproperty {COVER}
         getlocal3
         getproperty QName(PackageNamespace(""),"x")
         pushbyte 5
         subtract
         setproperty QName(PackageNamespace(""),"x")
         getlocal0
         getproperty {COVER}
         getlocal3
         getproperty QName(PackageNamespace(""),"y")
         pushbyte 5
         subtract
         setproperty QName(PackageNamespace(""),"y")
Lend:
         returnvoid
      end ; code
   end ; body
end ; method
""")

# ---------------------------------------------------------------- GUI.states.StateNormal
SN = 'PrivateNamespace("*","448")'
GM = 'QName(ProtectedNamespace("_-6K"),"gm")'
NS448 = ('[PrivateNamespace("*","448"),PackageNamespace(""),PackageNamespace("GUI.states"),PrivateNamespace("*","952"),'
         'PackageInternalNs("GUI.states"),Namespace("http://adobe.com/AS3/2006/builtin"),ProtectedNamespace("_-E-"),'
         'StaticProtectedNs("_-E-"),StaticProtectedNs("_-6K"),StaticProtectedNs("Object")]')
MW, MH, MY = (f'Multiname("{n}",{NS448})' for n in ("width", "height", "y"))
P = lambda n: f'QName(PackageNamespace(""),"{n}")'
BASE = 'QName(PackageNamespace("core"),"Base")'

# onFullScreenChange(state:String): the wide client has a single layout -> always setFullScreen()
wr("StateNormal.onFullScreenChange", f"""method
   name null
   param QName(PackageNamespace(""),"String")
   returns QName(PackageNamespace(""),"void")

   body
      maxstack 2
      localcount 2
      initscopedepth 5
      maxscopedepth 6

      code
         getlocal0
         pushscope
         getlocal0
         callpropvoid QName({SN},"setFullScreen"), 0
         returnvoid
      end ; code
   end ; body
end ; method
""")

# enter(): lay everything out for the current stage size when the normal state is (re)entered, through
# the same entry point as a resize: gm.onFullScreenChange() (layout signal + options panel + background)
t = rd("StateNormal.enter")
t = sub1(t, """         getlocal0
         getproperty QName(PrivateNamespace("*","448"),"timer")
         callpropvoid QName(PackageNamespace(""),"start"), 0
         returnvoid
""", """         getlocal0
         getproperty QName(PrivateNamespace("*","448"),"timer")
         callpropvoid QName(PackageNamespace(""),"start"), 0
         getlex QName(ProtectedNamespace("_-6K"),"gm")
         callpropvoid QName(PackageNamespace(""),"onFullScreenChange"), 0
         returnvoid
""")
wr("StateNormal.enter", t)

# setFullScreen(): the game's own full-screen layout, made idempotent so it can run on every resize:
# the top bars are moved only by the difference between the new and the currently applied shift.
shift_bars = "".join(f"""         getlex {GM}
         getproperty {P(n)}
         dup
         getproperty {P("y")}
         getlocal3
         add
         setproperty {P("y")}
""" for n in ("experienceBar", "topLeft", "topRight", "barraAttackArriba", "cash", "addCashButton"))

# Tutorial (new empire): TutorialMain places its dialogs, arrows and 760x600 dark backdrop at fixed
# 760x600 coordinates (the original game refuses full screen during the tutorial for that reason).
# While Base.Main.tutorialMode is on, the game keeps its classic layout (the game's own normal-screen
# values from setNormalScreen) and Ruffle letterboxes the 760x600 stage (SHOW_ALL, centred: align "",
# aspect kept, like the classic 760:600 page). The wide branch restores NO_SCALE + TOP_LEFT. The bars are moved back by the currently applied shift, so switching between the
# two layouts stays idempotent. Base.tutorialCheck / Base.onTutorialCompleted re-run the layout.
tutorial_branch = f"""         getlocal1
         getlex QName(PackageNamespace("flash.display"),"StageScaleMode")
         getproperty {P("SHOW_ALL")}
         setproperty {P("scaleMode")}
         getlocal1
         pushstring ""
         setproperty {P("align")}
         getlex {GM}
         pushbyte 0
         setproperty {P("x")}
         getlex {GM}
         pushshort 525
         setproperty {P("y")}
         pushbyte 0
         getlocal0
         getproperty QName({SN},"fullscreenYShift")
         subtract
         convert_i
         setlocal3
         getlocal0
         pushbyte 0
         setproperty QName({SN},"fullscreenYShift")
         getlocal0
         pushbyte 0
         setproperty QName({SN},"fullscreenXShift")
{shift_bars}         getlex {GM}
         getproperty {P("zoomSlider")}
         pushshort 736
         setproperty {P("x")}
         getlex {GM}
         getproperty {P("bgBar")}
         pushbyte -49
         setproperty {P("y")}
         getlex {GM}
         getproperty {P("missionBox")}
         pushnull
         ifeq LmissionT
         getlex {GM}
         getproperty {P("missionBox")}
         callpropvoid {P("adjustToScreen")}, 0
LmissionT:
         getlex {GM}
         getproperty {P("viralButtonPanel")}
         pushnull
         ifeq LviralT
         getlex {GM}
         getproperty {P("viralButtonPanel")}
         pushshort 760
         setproperty {P("x")}
LviralT:
         getlex {GM}
         getproperty {P("storeWindow")}
         pushnull
         ifeq Lcenter
         getlex {GM}
         getproperty {P("storeWindow")}
         pushshort -500
         setproperty {MY}
         jump Lcenter
"""

wr("StateNormal.setFullScreen", f"""method
   name null
   returns QName(PackageNamespace(""),"void")

   body
      maxstack 6
      localcount 5
      initscopedepth 5
      maxscopedepth 6

      code
         getlocal0
         pushscope
         getlex {BASE}
         getproperty {P("Main")}
         callproperty {P("getStage")}, 0
         coerce QName(PackageNamespace("flash.display"),"Stage")
         setlocal1
         getlocal1
         iftrue Lstage
         getlex QName(PackageNamespace("utils"),"DebugErrors")
         pushstring "Stage is NULL when setting full screen mode"
         callpropvoid {P("throwError")}, 1
         returnvoid
Lstage:
         getlex {BASE}
         getproperty {P("Main")}
         getproperty {P("tutorialMode")}
         iffalse Lwide
{tutorial_branch}Lwide:
         getlocal1
         getlex QName(PackageNamespace("flash.display"),"StageScaleMode")
         getproperty {P("NO_SCALE")}
         setproperty {P("scaleMode")}
         getlocal1
         getlex QName(PackageNamespace("flash.display"),"StageAlign")
         getproperty {P("TOP_LEFT")}
         setproperty {P("align")}
         getlex {BASE}
         getproperty {P("Main")}
         callproperty {P("getStageDimensions")}, 0
         coerce QName(PackageNamespace(""),"Object")
         setlocal2
         getlex {GM}
         getlocal2
         getproperty {MH}
         pushbyte 125
         subtract
         setproperty {P("y")}
         getlex {GM}
         getlocal2
         getproperty {MW}
         pushbyte 2
         divide
         pushshort 380
         subtract
         setproperty {P("x")}
         getlocal0
         getlex {GM}
         getproperty {P("x")}
         setproperty QName({SN},"fullscreenXShift")
         pushshort 525
         getlex {GM}
         getproperty {P("y")}
         subtract
         convert_i
         setlocal 4
         getlocal 4
         getlocal0
         getproperty QName({SN},"fullscreenYShift")
         subtract
         convert_i
         setlocal3
         getlocal0
         getlocal 4
         setproperty QName({SN},"fullscreenYShift")
{shift_bars}         getlex {GM}
         getproperty {P("zoomSlider")}
         getlocal2
         getproperty {MW}
         pushbyte 24
         subtract
         getlex {GM}
         getproperty {P("x")}
         subtract
         setproperty {P("x")}
         getlex {GM}
         getproperty {P("bgBar")}
         pushbyte 0
         setproperty {P("y")}
         getlex {GM}
         getproperty {P("missionBox")}
         pushnull
         ifeq Lmission
         getlex {GM}
         getproperty {P("missionBox")}
         callpropvoid {P("adjustToScreen")}, 0
Lmission:
         getlex {GM}
         getproperty {P("viralButtonPanel")}
         pushnull
         ifeq Lviral
         getlex {GM}
         getproperty {P("viralButtonPanel")}
         pushshort 760
         getlocal2
         getproperty {MW}
         pushshort 760
         subtract
         pushbyte 2
         divide
         add
         setproperty {P("x")}
Lviral:
         getlex {GM}
         getproperty {P("storeWindow")}
         pushnull
         ifeq Lstore
         getlex {GM}
         getproperty {P("storeWindow")}
         getlocal2
         getproperty {MH}
         negate
         pushbyte 2
         divide
         pushshort 150
         subtract
         setproperty {MY}
Lstore:
Lcenter:
         getlex {BASE}
         getproperty {P("Main")}
         callpropvoid {P("centerBuildings")}, 0
Ltry:
         getlex {BASE}
         getproperty {P("PopUp")}
         getproperty {P("confirmWindow")}
         pushnull
         ifeq Lconfirm
         getlex {BASE}
         getproperty {P("PopUp")}
         callpropvoid {P("centerConfirmWindow")}, 0
Lconfirm:
         getlex {BASE}
         getproperty {P("PopUp")}
         getproperty {P("alertWindow")}
         pushnull
         ifeq Lalert
         getlex {BASE}
         getproperty {P("PopUp")}
         callpropvoid {P("centerAlertWindow")}, 0
Lalert:
         getlex {BASE}
         getproperty {P("Main")}
         getproperty {P("bGamePaused")}
         iffalse Lpause
         getlex {BASE}
         getproperty {P("Main")}
         getproperty {P("mcCortinaPaused")}
         pushnull
         ifeq Lpause
         getlex {BASE}
         getproperty {P("Main")}
         getproperty {P("mcGamePaused")}
         pushnull
         ifeq Lpause
         getlex {BASE}
         getproperty {P("Main")}
         getproperty {P("mcCortinaPaused")}
         getlocal1
         getproperty {P("stageWidth")}
         setproperty {P("scaleX")}
         getlex {BASE}
         getproperty {P("Main")}
         getproperty {P("mcCortinaPaused")}
         getlocal1
         getproperty {P("stageHeight")}
         setproperty {P("scaleY")}
         getlex {BASE}
         getproperty {P("Main")}
         getproperty {P("mcGamePaused")}
         getlocal1
         getproperty {P("stageWidth")}
         pushbyte 2
         divide
         setproperty {P("x")}
         getlex {BASE}
         getproperty {P("Main")}
         getproperty {P("mcGamePaused")}
         getlocal1
         getproperty {P("stageHeight")}
         pushbyte 2
         divide
         setproperty {P("y")}
Lpause:
         getlex {BASE}
         getproperty {P("PopUp")}
         callpropvoid {P("centerPopups")}, 0
Ltryend:
         jump Lret
Lcatch:
         getlocal0
         pushscope
         pop
Lret:
         returnvoid
      end ; code
      try from Ltry to Ltryend target Lcatch type QName(PackageNamespace(""),"Error") name QName(PackageNamespace(""),"e") end
   end ; body
end ; method
""")

# ---------------------------------------------------------------- GUI.states.StateSpy
# adjustScreen(): bottom buttons 50 px above the real stage bottom (was fullScreenHeight / constant 600)
t = rd("StateSpy.adjustScreen")
t = sub1(t, """         getlocal1
         getproperty QName(PackageNamespace(""),"fullScreenHeight")
         convert_d
         setlocal2""", """         getlocal1
         getproperty QName(PackageNamespace(""),"stageHeight")
         convert_d
         setlocal2""")
t = sub1(t, """ofs0052:
         pushshort 600
         convert_d
         setlocal2""", """ofs0052:
         getlocal1
         getproperty QName(PackageNamespace(""),"stageHeight")
         convert_d
         setlocal2""")
wr("StateSpy.adjustScreen", t)

# ---------------------------------------------------------------- popups.MissionPopup
# adjustToScreen(): y (inside the GUI) was stageHeight/2 in normal mode (absolute 525 + 300 = 825 in the
# 760x600 game) and 0 in full screen (just above the bottom bar, absolute stageHeight - 125). The
# full-screen placement puts the goal buttons above the top of the stage when the stage is lower than
# ~830 px. New: absolute y = max(825, stageHeight - 125), i.e. the full-screen placement but never higher
# than in the 760x600 game; written relative to the GUI (parent) so it is also right for the classic
# tutorial layout (GUI at y 525 -> y 300, the original value):
#     y = max(825, height - 125) - parent.y
# kept in the original's form "y = height/2 + _loc2_" with _loc2_ = max(825, height - 125) - parent.y - height/2.
MP_H = re.search(r'getproperty (Multiname\("height",\[[^\]]*\]\))', rd("MissionPopup.adjustToScreen")).group(1)
t = rd("MissionPopup.adjustToScreen")
t = sub1(t, f"""         getlex QName(PackageNamespace("core"),"Base")
         getproperty QName(PackageNamespace(""),"Main")
         callproperty QName(PackageNamespace(""),"getStage"), 0
         getproperty QName(PackageNamespace(""),"displayState")
         getlex QName(PackageNamespace("flash.display"),"StageDisplayState")
         getproperty QName(PackageNamespace(""),"FULL_SCREEN")
         ifne ofs003f
         getlocal1
         getproperty {MP_H}
         negate
         pushbyte 2
         divide
         convert_i
         setlocal2
ofs003f:
""", f"""         getlex QName(PackageNamespace(""),"Math")
         pushshort 825
         getlocal1
         getproperty {MP_H}
         pushbyte 125
         subtract
         callproperty QName(PackageNamespace(""),"max"), 2
         getlocal0
         getproperty QName(PackageNamespace(""),"parent")
         getproperty QName(PackageNamespace(""),"y")
         subtract
         getlocal1
         getproperty {MP_H}
         pushbyte 2
         divide
         subtract
         convert_i
         setlocal2
ofs003f:
""")
wr("MissionPopup.adjustToScreen", t)


# ---------------------------------------------------------------- core.Base (tutorial hooks)
# tutorialCheck(): right after the tutorial starts (tutorialMode = true), re-run the layout -> classic
# 760x600 layout for the tutorial (see StateNormal.setFullScreen)
RELAYOUT = """         getlex QName(PackageNamespace("core"),"Base")
         getproperty QName(PackageNamespace(""),"Gui")
         callpropvoid QName(PackageNamespace(""),"onFullScreenChange"), 0
"""
t = rd("Base.tutorialCheck")
a = """         getlex QName(PackageNamespace("core"),"Base")
         getproperty QName(PackageNamespace(""),"Gui")
         callpropvoid QName(PackageNamespace(""),"hideViralButtonForTutorial"), 0
"""
t = sub1(t, a, a + RELAYOUT)
wr("Base.tutorialCheck", t)
# onTutorialCompleted(): the tutorial has just ended (TutorialMain.chopTree set tutorialMode = false):
# back to the wide layout
t = rd("Base.onTutorialCompleted")
a = """         getproperty QName(PrivateNamespace("*"),"onTutorialCompleted")
         callpropvoid QName(PackageNamespace(""),"removeEventListener"), 2
"""
t = sub1(t, a, a + RELAYOUT)
wr("Base.onTutorialCompleted", t)


# ---------------------------------------------------------------- GUI.GuiManager: app hooks (lead request)
EI = 'QName(PackageNamespace("flash.external"),"ExternalInterface")'
# onClickOptions(e:Event = null): the blue gear. Before the game's own unroll/roll, tell the page:
#   ExternalInterface.call("SE_APP.gameOptions", bOptionsHidden, x, y, width, height)
# bOptionsHidden == true -> the row is about to unroll (page opens its card), false -> it closes.
# x, y, width, height = options_panel.bo.getBounds(stage) (stage pixels). The call sits in a try/catch,
# so a missing/failing page function can never stop the gear from working.
wr("GuiManager.onClickOptions", f"""method
   name null
   flag HAS_OPTIONAL
   param QName(PackageNamespace("flash.events"),"Event")
   optional Null()
   returns QName(PackageNamespace(""),"void")
   
   body
      maxstack 8
      localcount 3
      initscopedepth 11
      maxscopedepth 12
      
      code
         getlocal0
         pushscope
Ltry:
         getlex {EI}
         getproperty QName(PackageNamespace(""),"available")
         iffalse Ltryend
         getlocal0
         getproperty QName(PackageNamespace(""),"options_panel")
         getproperty Multiname("bo",{GM_OBJ})
         getlocal0
         getproperty QName(PackageNamespace(""),"stage")
         callproperty Multiname("getBounds",{GM_OBJ}), 1
         setlocal2
         getlex {EI}
         pushstring "SE_APP.gameOptions"
         getlocal0
         getproperty QName(PrivateNamespace("*","3"),"bOptionsHidden")
         getlocal2
         getproperty QName(PackageNamespace(""),"x")
         getlocal2
         getproperty QName(PackageNamespace(""),"y")
         getlocal2
         getproperty QName(PackageNamespace(""),"width")
         getlocal2
         getproperty QName(PackageNamespace(""),"height")
         callpropvoid QName(PackageNamespace(""),"call"), 6
Ltryend:
         jump Lgo
Lcatch:
         getlocal0
         pushscope
         pop
Lgo:
         getlocal0
         getproperty QName(PrivateNamespace("*","3"),"bOptionsHidden")
         iffalse Lroll
         getlocal0
         callpropvoid QName(PackageNamespace(""),"onUnrollOptions"), 0
         jump Lend
Lroll:
         getlocal0
         callpropvoid QName(PackageNamespace(""),"onRollOptions"), 0
Lend:
         returnvoid
      end ; code
      try from Ltry to Ltryend target Lcatch type QName(PackageNamespace(""),"Error") name QName(PackageNamespace(""),"e") end
   end ; body
end ; method
""")

# toggleFullscreen(e:MouseEvent = null): guard and bf/bfo icon swap unchanged. Then
#   if (ExternalInterface.available) ExternalInterface.call("SE_APP.toggleFullScreen");
#   else <original stage.displayState switch>
# (the page toggles the real macOS window full screen). If the call throws, the original switch runs.
t = rd("GuiManager.toggleFullscreen")
a = """         getlex QName(PackageNamespace("core"),"Base")
         getproperty QName(PackageNamespace(""),"Main")
         callproperty QName(PackageNamespace(""),"getStage"), 0
         getproperty QName(PackageNamespace(""),"displayState")
"""
t = sub1(t, a, f"""Ltry:
         getlex {EI}
         getproperty QName(PackageNamespace(""),"available")
         iffalse Lorig
         getlex {EI}
         pushstring "SE_APP.toggleFullScreen"
         callpropvoid QName(PackageNamespace(""),"call"), 1
Ltryend:
         jump ofs00da
Lcatch:
         getlocal0
         pushscope
         pop
Lorig:
""" + a)
t = sub1(t, """      end ; code
   end ; body""", """      end ; code
      try from Ltry to Ltryend target Lcatch type QName(PackageNamespace(""),"Error") name QName(PackageNamespace(""),"e") end
   end ; body""")
wr("GuiManager.toggleFullscreen", t)


# ---------------------------------------------------------------- speed-up hooks (lead request)
# Each "finish now / get now" click handler first asks the page:
#   handled = ExternalInterface.call("SE_APP.speedUp", kind, ref, x, y, w, h, price) === true
# (x, y, w, h = event.currentTarget.getBounds(stage); price = cash the original button would charge).
# Only a strict true skips the original body; a missing page function or an exception runs it as before.
def gl(n): return f"getlocal{n}" if n <= 3 else f"getlocal {n}"
def sl(n): return f"setlocal{n}" if n <= 3 else f"setlocal {n}"
P_ = lambda n: f'QName(PackageNamespace(""),"{n}")'
BQM = 'QName(PackageNamespace("managers"),"BuildingQueueManager")'

def speedup_hook(name, kind, ref_code, price_code, remaining_code):
    t = rd(name)
    n = int(re.search(r"localcount (\d+)", t).group(1))
    m = int(re.search(r"maxstack (\d+)", t).group(1))
    H, R = n, n + 1
    t = t.replace(f"localcount {n}", f"localcount {n + 2}", 1)
    t = t.replace(f"maxstack {m}", f"maxstack {max(m, 16)}", 1)
    block = f"""         pushfalse
         {sl(H)}
Lsu_try:
         getlex {EI}
         getproperty {P_("available")}
         iffalse Lsu_tryend
         getlocal1
         getproperty {P_("currentTarget")}
         dup
         getproperty {P_("stage")}
         callproperty {P_("getBounds")}, 1
         {sl(R)}
         getlex {EI}
         pushstring "SE_APP.speedUp"
         pushstring "{kind}"
{ref_code}         {gl(R)}
         getproperty {P_("x")}
         {gl(R)}
         getproperty {P_("y")}
         {gl(R)}
         getproperty {P_("width")}
         {gl(R)}
         getproperty {P_("height")}
{price_code}{remaining_code}         getlex QName(PackageNamespace("core"),"Base")
         getproperty {P_("Player")}
         getproperty {P_("iCash")}
         callproperty {P_("call")}, 10
         pushtrue
         strictequals
         {sl(H)}
Lsu_tryend:
         jump Lsu_after
Lsu_catch:
         getlocal0
         pushscope
         pop
Lsu_after:
         {gl(H)}
         iffalse Lsu_orig
         returnvoid
Lsu_orig:
"""
    head = """      code
         getlocal0
         pushscope
"""
    t = sub1(t, head, head + block)
    t = sub1(t, """      end ; code
""", """      end ; code
      try from Lsu_try to Lsu_tryend target Lsu_catch type QName(PackageNamespace(""),"Error") name QName(PackageNamespace(""),"e") end
""")
    wr(name, t)

def bq_of(building_prop):
    return f"""         getlocal0
         getproperty {building_prop}
         getproperty {P_("buildingReference")}
         getproperty {P_("loaded")}
         getproperty {P_("attrs")}
         getproperty {P_("bq")}
         coerce_s
"""
NOREF = """         pushstring ""
"""
SOUL = 'QName(PrivateNamespace("*","5"),"_soulMixerBuilding")'
BARR = 'QName(ProtectedNamespace("_-74"),"building")'

# 1) PopupSoulMixer.onBtnSpeedUp: price = the SPEED UP label, ceil(processingUnitTimeRemaining / 3600)
speedup_hook("PopupSoulMixer.onBtnSpeedUp", "queue", bq_of(SOUL), f"""         getlex QName(PackageNamespace(""),"Math")
         getlex {BQM}
         getproperty {P_("me")}
         getlocal0
         getproperty {SOUL}
         callproperty {P_("getData")}, 1
         getproperty {P_("processingUnitTimeRemaining")}
         pushshort 3600
         divide
         callproperty {P_("ceil")}, 1
""", f"""         getlex {BQM}
         getproperty {P_("me")}
         getlocal0
         getproperty {SOUL}
         callproperty {P_("getData")}, 1
         getproperty {P_("processingUnitTimeRemaining")}
""")
# 2) EP_SelfBarracksBuilding.speedUp: price = BuildingQueueData.speedUp's charge,
#    ceil(remainingSeconds / 3600) * Config.COST_SPEED_UP_UNIT_QUEUE
speedup_hook("EP_SelfBarracksBuilding.speedUp", "queue", bq_of(BARR), f"""         getlex QName(PackageNamespace(""),"Math")
         getlex {BQM}
         getproperty {P_("me")}
         getlocal0
         getproperty {BARR}
         callproperty {P_("getData")}, 1
         getproperty {P_("remainingSeconds")}
         pushshort 3600
         divide
         callproperty {P_("ceil")}, 1
         convert_i
         getlex QName(PackageNamespace("core"),"Config")
         getproperty {P_("COST_SPEED_UP_UNIT_QUEUE")}
         multiply
""", f"""         getlex {BQM}
         getproperty {P_("me")}
         getlocal0
         getproperty {BARR}
         callproperty {P_("getData")}, 1
         getproperty {P_("remainingSeconds")}
""")
# 3) PopupDragons.clickGetnow: price = getCash()
speedup_hook("PopupDragons.clickGetnow", "dragonNest", NOREF, """         getlocal0
         callproperty QName(PrivateNamespace("*","14"),"getCash"), 0
""", """         getlocal0
         callproperty QName(PrivateNamespace("*","14"),"getTimeLeft"), 0
""")
# 4) PopupMonstersNest.clickGetnow: price = getCash()
speedup_hook("PopupMonstersNest.clickGetnow", "monsterNest", NOREF, """         getlocal0
         callproperty QName(PrivateNamespace("*","31"),"getCash"), 0
""", """         getlocal0
         callproperty QName(PrivateNamespace("*","31"),"getTimeLeft"), 0
""")
# 5) PopupDragonRiderTraining.clickGetNow (timer.getnowButton; onFastTrainClick untouched): price = cashRider
speedup_hook("PopupDragonRiderTraining.clickGetNow", "rider", NOREF, """         getlocal0
         getproperty QName(PrivateNamespace("*","96"),"cashRider")
""", """         getlocal0
         callproperty QName(PrivateNamespace("*","96"),"getTimeLeft"), 0
""")
# 6) PopupBahamutSupremeInvocationTemple: no in-game cash speed-up button (its static clickGetnow is only
#    wired to the admin panel's "FF Timer Bahamut") -> not hooked.


# ---------------------------------------------------------------- rotate fix (lead request)
# Barracks I (infanteria1.swf): the exported class "infanteria1" has ONE frame; the mirrored orientation
# exists only on the SWF's main timeline (frame 2: scaleX -1, tx + bitmap width), which the game never
# instantiates. gotoAndStop(2) on the class is a no-op (in Flash too). Fix: when the building's sheet has a
# single frame but the item allows 2 orientations, mirror it in code exactly like the asset's own frame 2:
# scaleX = -1 and x moved by 2*bounds.x + bounds.width (same box). Buildings whose class has 2 frames
# (882 of 891 local max_frame-2 sprites) are untouched.
NSI = re.search(r'Multiname\("scaleX",(\[[^\]]*\])\)', rd("IsoElement.setGraphic")).group(1)
MI = lambda n: f'Multiname("{n}",{NSI})'
ISOUNIT = 'QName(PackageNamespace("core.isoengine"),"IsoUnit")'

def mirror_block(reg, label, reset):
    g = f"""         getlocal0
         getproperty {P_("ghostBuilding")}
"""
    reset_code = (g + f"""         pushbyte 1
         setproperty {MI("scaleX")}
""" + g + g + f"""         getproperty {MI("width")}
         pushbyte 2
         divide
         convert_i
         negate
         setproperty {MI("x")}
""") if reset else ""
    return f"""         getlocal0
         getlex {ISOUNIT}
         istypelate
         iftrue {label}
""" + g + f"""         getproperty {MI("totalFrames")}
         pushbyte 1
         ifne {label}
         getlocal0
         getproperty {P_("buildingReference")}
         getproperty {P_("building")}
         getproperty {P_("max_frame")}
         pushbyte 1
         ifngt {label}
""" + reset_code + f"""         getlocal0
         getproperty {P_("buildingReference")}
         getproperty {P_("frame")}
         pushbyte 2
         modulo
         pushbyte 1
         ifne {label}
""" + g + f"""         dup
         callproperty {MI("getBounds")}, 1
         {sl(reg)}
""" + g + f"""         pushbyte -1
         setproperty {MI("scaleX")}
""" + g + g + f"""         getproperty {MI("x")}
         {gl(reg)}
         getproperty {MI("x")}
         pushbyte 2
         multiply
         add
         {gl(reg)}
         getproperty {MI("width")}
         add
         setproperty {MI("x")}
{label}:
"""

# setGraphic (first draw, saved orientation): after "ghostBuilding.scaleX = 1; scaleY = 1"
t = rd("IsoElement.setGraphic")
lc = int(re.search(r"localcount (\d+)", t).group(1))
t = t.replace(f"localcount {lc}", f"localcount {lc + 1}", 1)
ms = int(re.search(r"maxstack (\d+)", t).group(1))
t = t.replace(f"maxstack {ms}", f"maxstack {max(ms, 8)}", 1)
a = f"""         getlocal0
         getproperty QName(PackageNamespace(""),"ghostBuilding")
         pushbyte 1
         setproperty {MI("scaleY")}
"""
t = sub1(t, a, a + mirror_block(lc, "Lmirror_sg", reset=False))
wr("IsoElement.setGraphic", t)

# changeDirection (rotate button): after the original gotoAndStop calls, reset then mirror when needed
t = rd("IsoElement.changeDirection")
lc = int(re.search(r"localcount (\d+)", t).group(1))
t = t.replace(f"localcount {lc}", f"localcount {lc + 1}", 1)
ms = int(re.search(r"maxstack (\d+)", t).group(1))
t = t.replace(f"maxstack {ms}", f"maxstack {max(ms, 8)}", 1)
t = sub1(t, """ofs00bd:
         returnvoid
""", """ofs00bd:
""" + mirror_block(lc, "Lmirror_cd", reset=True) + """         returnvoid
""")
wr("IsoElement.changeDirection", t)


# ---------------------------------------------------------------- seSpeedUp callback (lead request)
# ExternalInterface.addCallback("seSpeedUp", fn), fn(kind, ref, seconds, cost):String. Source:
# speedup_src/GameMode.as (scratch class, compiled once by JPEXS -> speedup_src/seSpeedUp.compiled.pcode).
# The body is transplanted into GuiManager.setToFullScreen(...rest) (empty, never called in the game);
# "SEP_*" dynamic accesses become the real private fields (same ABC, so the private namespaces resolve).
SEP = {
    "SEP_autoAddUnit": 'QName(PrivateNamespace("*","212"),"_autoAddUnit")',
    "SEP_nextSpawnTimestamp": 'QName(PrivateNamespace("*","212"),"_nextSpawnTimestamp")',
    "SEP_mnTime": 'QName(PrivateNamespace("*","31"),"_time")',
}
src = open(os.path.join(WS, "speedup_src/seSpeedUp.compiled.pcode"), encoding="utf-8").read()
out, pend = [], []
for line in src.split("\n"):
    m = re.match(r'\s*pushstring "(SEP_\w+)"\s*$', line)
    if m:
        pend.append(m.group(1)); continue
    m = re.match(r'(\s*)(get|set)property MultinameL\(\[.*\]\)\s*$', line)
    if m and pend:
        out.append(f"{m.group(1)}{m.group(2)}property {SEP[pend.pop()]}"); continue
    out.append(line)
assert not pend
t = "\n".join(out)
t = sub1(t, 'name "core.constants:GameMode/seSpeedUp"', "name null")
init = int(re.search(r"initscopedepth (\d+)", t).group(1)); mx = int(re.search(r"maxscopedepth (\d+)", t).group(1))
t = t.replace(f"initscopedepth {init}", "initscopedepth 11", 1).replace(f"maxscopedepth {mx}", f"maxscopedepth {11 + mx - init}", 1)
assert "SEP_" not in t
wr("GuiManager.setToFullScreen", t)

# GuiManager ctor: register the callback once (try/catch; failures are ignored)
t = rd("GuiManager.ctor") if False else open(os.path.join(NEW, "GuiManager.ctor.pcode"), encoding="utf-8").read()
a = """         getlex QName(PackageNamespace("flash.events"),"Event")
         getproperty QName(PackageNamespace(""),"RESIZE")
         getlocal0
         getproperty QName(PackageNamespace(""),"onFullScreenChange")
         callpropvoid QName(PackageNamespace(""),"addEventListener"), 2
"""
t = sub1(t, a, a + f"""Lcb_try:
         getlex {EI}
         getproperty QName(PackageNamespace(""),"available")
         iffalse Lcb_tryend
         getlex {EI}
         pushstring "seSpeedUp"
         getlocal0
         getproperty QName(PrivateNamespace("*","3"),"setToFullScreen")
         callpropvoid QName(PackageNamespace(""),"addCallback"), 2
Lcb_tryend:
         jump Lcb_after
Lcb_catch:
         getlocal0
         pushscope
         pop
Lcb_after:
""")
t = sub1(t, """      end ; code
""", """      end ; code
      try from Lcb_try to Lcb_tryend target Lcb_catch type QName(PackageNamespace(""),"Error") name QName(PackageNamespace(""),"e") end
""")
wr("GuiManager.ctor", t)

print("ok:", sorted(os.listdir(NEW)))
