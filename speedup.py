"""Paid speed-up of the game's timers: training / Soul Mixer queues, dragon and monster nest, dragon rider.

Berke 2026-12-10: "4 saat hızlandır para, 8 saat 2 katı para"; the choice belongs in the screen that waits, and the
time must drop at once, several times in a row, without the game being saved and reloaded. So the widescreen client
applies a speed-up itself (in memory: timer, cash, open popup) and sends

	speed_up_timer [kind, ref, seconds, cost, town_id]

which makes the same change to the save (cmd_speed_up_timer below). The page offers the choices (1/4/8/24 hours or
the rest) at the game's rate (engine.SPEEDUP_COST_PER_HOUR = client Config.COST_SPEED_UP_UNIT_QUEUE, 1 cash per
started hour); "finish now" never costs more than the game's own button asked. cheats.py /cheat/api/speedup lists
the timers (and can apply a speed-up itself for an older client) with the same rules.
"""

import logging

from constants import Constant
from engine import timestamp_now, player_get_item_with_bq, get_nest, get_rider, get_sb_temple, SPEEDUP_COST_PER_HOUR
from get_game_config import get_item_from_id

log = logging.getLogger('__main__')

SPEEDUP_STEPS_HOURS = (1, 4, 8, 24)
SPEEDUP_MAX_PRICE = 100_000					# a price sent by the game's button is kept within this

# Timers with a cash "get now" button besides the training queues: kind -> (privateState key, step seconds, title).
# ts = when the wait started, 0 = ready (op._cmd_buy_step_nest & co. set 0 when the step is bought with cash).
# Step times are the client's constants: PopupDragons / PopupMonstersNest / PopupBahamutSupremeInvocationTemple
# _stepTime = 21600, PopupDragonRiderTraining STEP_TIME = 15 * 3600. (The temple has no cash button in the game;
# it is listed for completeness only.)
SPEEDUP_TIMERS = {
	"dragonNest":  (get_nest("dragon")["ts"], 6 * 3600, "Ejderha yuvası"),
	"monsterNest": (get_nest("monster")["ts"], 6 * 3600, "Canavar yuvası"),
	"rider":       (get_rider()["ts"], 15 * 3600, "Ejderha binicisi"),
	"temple":      (get_sb_temple()["ts"], 6 * 3600, "Bahamut tapınağı"),
}


def hours_cost(seconds):
	"Cash for this many seconds at the game's rate: every started hour counts."
	return -(-int(seconds) // 3600) * SPEEDUP_COST_PER_HOUR


def speedup_rows(player, now):
	"Every running timer: kind 'queue' (ref = bq) and the SPEEDUP_TIMERS kinds (ref '')."
	rows = []
	privateState = player["privateState"]
	for bq, q in (privateState.get("barracksQueues") or {}).items():
		amount = int(q.get("amount", 0) or 0)
		if amount <= 0:
			continue
		found = player_get_item_with_bq(player, str(bq))
		if not found:
			continue
		soulmixer = int(found[0][0]) == Constant.ID_BUILDING_SOUL_MIXER
		building = get_item_from_id(found[0][0]) or {}
		unit = get_item_from_id(q.get("unit")) or {}
		per_unit = int(float(unit.get("sm_training_time" if soulmixer else "training_time") or 0))
		ts = int(q.get("ts", 0) or 0)
		# Soul Mixer: the unit in the mixer (what its SPEED UP button prices); barracks: the whole line of units
		# (BuildingQueueData.remainingSeconds). The client rebuilds a queue from ts on load: next unit at ts + T.
		end = ts + per_unit * (1 if soulmixer else amount)
		remaining = max(0, end - now) if ts > 0 else 0
		if remaining <= 0:
			continue	# done (ts 0) or due: the game hands the units out on its own, nothing to speed up
		rows.append({
			"kind": "queue",
			"ref": str(bq),
			"title": "Soul Mixer" if soulmixer else building.get("name", "?"),
			"detail": unit.get("name", "?") + ("" if soulmixer or amount == 1 else f" ×{amount}"),
			"soulmixer": soulmixer,
			"remaining": remaining,
			"finish_cost": hours_cost(remaining),
		})
	for kind, (key, step, title) in SPEEDUP_TIMERS.items():
		ts = int(privateState.get(key, 0) or 0)
		remaining = max(0, ts + step - now) if ts > 0 else 0
		if remaining > 0:
			rows.append({"kind": kind, "ref": "", "title": title, "detail": "", "soulmixer": False,
				"remaining": remaining, "finish_cost": hours_cost(remaining)})
	rows.sort(key=lambda r: (not r["soulmixer"], -r["remaining"]))
	return rows


def find_row(player, kind, ref, now):
	return next((r for r in speedup_rows(player, now) if r["kind"] == kind and r["ref"] == ref), None)


def timer_ts(player, kind, ref):
	privateState = player["privateState"]
	return int(privateState["barracksQueues"][ref]["ts"]) if kind == "queue" else int(privateState[SPEEDUP_TIMERS[kind][0]])


def set_timer_ts(player, kind, ref, ts):
	privateState = player["privateState"]
	if kind == "queue":
		privateState["barracksQueues"][ref]["ts"] = ts
	else:
		privateState[SPEEDUP_TIMERS[kind][0]] = ts


def _int(value):
	"An int, also from an ActionScript Number (15.0) or a numeric string; None if it is not a whole number."
	if isinstance(value, bool):
		return None
	if isinstance(value, int):
		return value
	if isinstance(value, float) and value.is_integer():
		return int(value)
	if isinstance(value, str) and value.strip().lstrip("-").isdigit():
		return int(value.strip())
	return None


def cmd_speed_up_timer(player, cmd, args, gameversion, last_town_id):
	"""speed_up_timer [kind, ref, seconds, cost, town_id]: the client already moved its timer by `seconds` and took
	`cost` cash (it does that only when the player can afford it); the save follows. Refused (and logged) if the
	timer does not exist or is done, or the cost is more than the game's rate for that time."""
	if len(args) < 5:
		return False
	kind = str(args[0])
	ref = "" if args[1] is None else str(args[1])
	seconds = _int(args[2])
	cost = _int(args[3])
	town_id = _int(args[4])

	if town_id != last_town_id:		# AVOID CLIENT BUGS, like the other commands
		return False
	if kind != "queue" and kind not in SPEEDUP_TIMERS:
		return False
	if seconds is None or seconds <= 0 or cost is None or not 0 <= cost <= SPEEDUP_MAX_PRICE:
		return False

	now = timestamp_now()
	row = find_row(player, kind, ref, now)
	if row is None or row["remaining"] <= 0:
		log.warning(f"[SPEEDUP] {kind} {ref!r}: no running timer, nothing changed")
		return False
	# Never more than the game's rate for the seconds the client asked for. Not min(seconds, remaining): the client
	# priced "finish now" from the time it showed when its window opened, and the server's remaining may be a little
	# smaller by now; a refusal here makes the game reload (CMDERR), so only a real overcharge is refused.
	if cost > hours_cost(seconds):
		log.warning(f"[SPEEDUP] {kind} {ref!r}: cost {cost} is more than {hours_cost(seconds)} for {seconds} s")
		return False
	cash = int(player["playerInfo"].get("cash", 0) or 0)
	if cash < cost:
		return False

	player["playerInfo"]["cash"] = cash - cost
	if seconds >= row["remaining"]:
		set_timer_ts(player, kind, ref, 0)		# done: like the game's own "finish now" (speed_up_queue, buy step)
	else:
		set_timer_ts(player, kind, ref, timer_ts(player, kind, ref) - seconds)
	return True
