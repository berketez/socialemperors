package core.constants
{
   import core.Base;
   import core.BuildingReference;
   import core.isoengine.IsoBuilding;
   import core.statics.CostType;
   import flash.utils.getTimer;
   import managers.BuildingQueueManager;
   import managers.BuildingQueue.BuildingQueueData;
   import popups.PopupMonstersNest;

   // SCRATCH ONLY: compiled to obtain p-code for GuiManager.setToFullScreen (the seSpeedUp callback).
   // "SEP_*" dynamic names are replaced by the real private fields in harness/build_pcode.py.
   public class GameMode
   {
      public static const TUTORIAL:int = 0;
      public static const NORMAL:int = 1;
      public static const NEIGHBOUR:int = 2;
      public static const ASSAULT:int = 3;
      public static const CAMPAIGN:int = 4;
      public static const EDITOR:int = 10;
      public static const SURVIVAL:int = 5;
      public static const TOURNAMENT:int = 6;
      public static const SPY:int = 7;

      public function GameMode()
      {
         super();
      }

      public static function seSpeedUp(... rest) : String
      {
         var kind:String = null;
         var ref:String = null;
         var sec:int = 0;
         var cost:int = 0;
         var now:int = 0;
         var left:int = 0;
         var next:int = 0;
         var n:int = 0;
         var auto:Boolean = false;
         var d:BuildingQueueData = null;
         var b:IsoBuilding = null;
         var br:BuildingReference = null;
         var pop:Object = null;
         try
         {
            kind = String(rest[0]);
            ref = rest.length > 1 && rest[1] != null ? String(rest[1]) : "";
            sec = int(rest[2]);
            cost = int(rest[3]);
            if(sec <= 0 || cost < 0)
            {
               return "bad";
            }
            if(!Base.Player.canAfford(cost,CostType.CASH))
            {
               return "nocash";
            }
            now = Base.Main.lastServerTimestamp + Math.round(getTimer() / 1000);
            if(kind == "queue")
            {
               for each(br in Base.Main.buildingArray)
               {
                  if(br != null && br.loaded != null && br.loaded.attrs != null && String(br.loaded.attrs.bq) == ref)
                  {
                     b = br.mc as IsoBuilding;
                     break;
                  }
               }
               if(b != null)
               {
                  d = BuildingQueueManager.me.getData(b);
               }
               if(d == null || d.remainingUnits <= 0 || int(d["SEP_nextSpawnTimestamp"]) == 0)
               {
                  return "notfound";
               }
               left = d.remainingSeconds;
               if(left <= 0)
               {
                  return "notfound";
               }
            }
            else if(kind == "dragonNest")
            {
               if(Base.Player.timeStampTakeCare == 0 || 21600 - (now - Base.Player.timeStampTakeCare) <= 0)
               {
                  return "notfound";
               }
            }
            else if(kind == "monsterNest")
            {
               if(Base.Player.timeStampTakeCareMonster == 0 || 21600 - (now - Base.Player.timeStampTakeCareMonster) <= 0)
               {
                  return "notfound";
               }
            }
            else if(kind == "rider")
            {
               if(Base.Player.dragonRiderTrainingTimestamp == 0 || 54000 - (now - Base.Player.dragonRiderTrainingTimestamp) <= 0)
               {
                  return "notfound";
               }
            }
            else
            {
               return "badkind";
            }
            Base.Commands.addCommand({
               "cmd":"speed_up_timer",
               "args":[kind,ref,sec,cost,Base.Main.townID]
            },true);
            Base.Player.adjustStatByType(-cost,CostType.CASH);
            if(kind == "queue")
            {
               auto = Boolean(d["SEP_autoAddUnit"]);
               if(sec >= left)
               {
                  n = d.remainingUnits;
                  while(n > 0 && d.remainingUnits > 0)
                  {
                     if(auto)
                     {
                        b.OnTrainingTimer(false);
                        n--;
                     }
                     else
                     {
                        d.timerFinished();
                        n = 0;
                     }
                  }
                  d["SEP_nextSpawnTimestamp"] = 0;
                  b.removeProgressBar();
               }
               else
               {
                  now = int(Base.Main.clientTimestamp());
                  next = int(d["SEP_nextSpawnTimestamp"]);
                  if(next == 0)
                  {
                     next = now + d.buildTime;
                  }
                  next -= sec;
                  n = d.remainingUnits;
                  while(auto && next <= now && n > 0 && d.remainingUnits > 0)
                  {
                     b.OnTrainingTimer(false);
                     next += d.buildTime;
                     n--;
                  }
                  b.removeProgressBar();
                  if(d.remainingUnits > 0)
                  {
                     d.startBuildingUnit(next);
                  }
                  else
                  {
                     d["SEP_nextSpawnTimestamp"] = 0;
                  }
               }
               if(b.pPortrait != null)
               {
                  Base.Gui.recuadroInfo.refreshRecuadro();
               }
            }
            else if(kind == "dragonNest")
            {
               Base.Player.timeStampTakeCare = Base.Player.timeStampTakeCare - sec;
            }
            else if(kind == "monsterNest")
            {
               Base.Player.timeStampTakeCareMonster = Base.Player.timeStampTakeCareMonster - sec;
               pop = Base.PopUp.confirmWindow;
               if(pop is PopupMonstersNest)
               {
                  pop["SEP_mnTime"] = int(pop["SEP_mnTime"]) - sec;
               }
            }
            else if(kind == "rider")
            {
               Base.Player.dragonRiderTrainingTimestamp = Base.Player.dragonRiderTrainingTimestamp - sec;
            }
            Base.Commands.sendCommands();
            return "ok";
         }
         catch(e:Error)
         {
            return "error:" + e.message;
         }
         return "error";
      }
   }
}
