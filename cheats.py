"""Hile paneli (cheat panel) for the local single-player server.

Every action changes the logged-in player's save the same way the matching game command in op.py
does (only without paying), writes it with save_session() and answers with the new state.

The Flash client loads the whole save once (get_player_info) and afterwards only sends commands,
so the page has to reload the game after a cheat (templates/cheat_panel.html does it by default).

Routes (JSON in / JSON out, all under /cheat/api):
	GET  state                 player status shown in the panel
	POST resources             {"mode": "set"|"add"|"fill", "values": {"coins": 1000, ...}}
	POST level                 {"level": 30} or {"delta": 1}, optional "rewards": true
	GET  items?q=&type=u|b     search the live game config (max 60 results)
	POST add_item              {"item_id": 649, "count": 5}  -> map["store"] (in-game inventory)
	POST unlock_quests         every island of ISLE_ORDER unlocked
	POST reset_quest_timers    quest entry limit and island cooldowns cleared
	POST unlock_land           every land square the client can sell (inner 3x3)
	POST survival              every survival arena + full lives
	POST fast_forward          {"seconds": 3600|21600|86400} (in-game Time Machine)
	POST finish_queues         every training queue (and Soul Mixer) done
	POST nests                 dragon / monster nest, dragon rider and Bahamut temple timers ready
	POST shield                {"action": "remove"|"give"}
	POST pvp_reset             shield cooldown and attack counters cleared
	GET  speedup               running timers (training / Soul Mixer queues, nests, rider, temple), time left, prices
	POST speedup               {"kind": "queue", "ref": "3", "hours": 4} or {..., "hours": "finish", "price": 15}:
	                           PAID with the player's cash (kind: queue|dragonNest|monsterNest|rider|temple)
"""

import copy
import logging
import math
import re

from flask import Blueprint, jsonify, request
from flask import session as flasksession

import sessions
from engine import (
	timestamp_now, add_store_item, register_bought_unit, give_levelup_reward,
	player_fast_forward, get_nest, get_rider, get_sb_temple, survival_arenas,
	player_get_item_with_bq, SPEEDUP_COST_PER_HOUR,
)
from constants import Constant
from get_game_config import get_game_config, get_item_from_id
from server_config import get_server_config

log = logging.getLogger('__main__')

cheats_bp = Blueprint("cheats", __name__, url_prefix="/cheat/api")

# --- limits and preset values (the only place they are defined) ---------------------------------------
# Flash ints are 32-bit (Utils.limitMaxInt clamps to int.MAX_VALUE = 2 147 483 647): stay well below.
MAX_AMOUNT = 999_999_999

# resource key -> (part of the save, field, Turkish label)
RESOURCES = {
	"coins":  ("map", "coins", "Altın"),
	"wood":   ("map", "wood", "Odun"),
	"food":   ("map", "food", "Yiyecek"),
	"stone":  ("map", "stone", "Taş"),
	"cash":   ("playerInfo", "cash", "Nakit"),
	"mana":   ("privateState", "mana", "Mana"),
	"potion": ("privateState", "potion", "İksir"),
}

# "Hepsini doldur": raise every resource to at least this value (never lowers a resource)
FILL_VALUES = {
	"coins":  10_000_000,
	"wood":   10_000_000,
	"food":   10_000_000,
	"stone":  10_000_000,
	"cash":   100_000,
	"mana":   100_000,
	"potion": 10_000,
}

ADD_ITEM_MAX = 100							# items added per request
ITEM_SEARCH_LIMIT = 60						# search results per request
FAST_FORWARD_SECONDS = (3600, 6 * 3600, 24 * 3600)	# 1 hour, 6 hours, 1 day
SHIELD_GIVE_SECONDS = 24 * 3600
SHIELD_MAX_SECONDS = 365 * 24 * 3600		# never push shieldEndTime further than a year

# Land squares the client can own: Base.as prepareAvailableGrid -> [7,8,9,12,14,17,18,19] + start 13.
# The outer ring has negative ids in Base.arLargeTiles and can never be bought.
START_LAND = 13
BUYABLE_LAND = (7, 8, 9, 12, 14, 17, 18, 19)

SURVIVAL_LIVES = 3							# lives = 3 - len(survivalVidaTimeStamp) + survivalVidasExtra

# Paid speed-up of the game's timers (Berke 2026-12-10: "4 saat hızlandır para, 2 katı para"; the choice belongs in
# the screen that waits, so the game's own "finish now" buttons open it: SE_APP.speedUp in the widescreen client).
# Price = hours skipped x the game's own rate (engine.SPEEDUP_COST_PER_HOUR = client Config.COST_SPEED_UP_UNIT_QUEUE,
# 1 cash per started hour), so 8 hours cost twice 4 hours. "Finish now" never costs more than the game's button asks.
SPEEDUP_STEPS_HOURS = (1, 4, 8, 24)
SPEEDUP_MAX_PRICE = 100_000					# a price sent by the game's button is kept within this
# Timers with a cash "get now" button besides the training queues: kind -> (privateState key, step seconds, title).
# ts = when the wait started, 0 = ready (op._cmd_buy_step_nest & co. set 0 when the step is bought with cash).
# Step times are the client's constants: PopupDragons / PopupMonstersNest / PopupBahamutSupremeInvocationTemple
# _stepTime = 21600, PopupDragonRiderTraining STEP_TIME = 15 * 3600.
SPEEDUP_TIMERS = {
	"dragonNest":  (get_nest("dragon")["ts"], 6 * 3600, "Ejderha yuvası"),
	"monsterNest": (get_nest("monster")["ts"], 6 * 3600, "Canavar yuvası"),
	"rider":       (get_rider()["ts"], 15 * 3600, "Ejderha binicisi"),
	"temple":      (get_sb_temple()["ts"], 6 * 3600, "Bahamut tapınağı"),
}

ITEM_TYPES = {"u": "Birim", "b": "Bina"}

_TR_FOLD = str.maketrans({
	"ı": "i", "İ": "i", "I": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
	"ç": "c", "Ç": "c", "ö": "o", "Ö": "o", "ü": "u", "Ü": "u", "â": "a", "î": "i", "û": "u",
})


_INT_TEXT = re.compile(r"^-?(\d+|\d{1,3}([.,\s]\d{3})+)$")


class CheatError(Exception):
	"Invalid request: answered with HTTP 400 and the (Turkish) message, the save is not changed."


# --- helpers ---------------------------------------------------------------------------------------------

def _fold(text):
	return str(text).translate(_TR_FOLD).casefold()


def _fmt(n):
	"1234567 -> '1.234.567' (Turkish thousands separator)"
	return f"{int(n):,}".replace(",", ".")


def _int_arg(data, key, low, high, label):
	value = data.get(key)
	if isinstance(value, bool) or value is None:
		raise CheatError(f"{label} eksik.")
	if isinstance(value, float):
		if not value.is_integer():
			raise CheatError(f"{label} tam sayı olmalı.")
		value = int(value)
	if isinstance(value, str):
		text = value.strip()
		if not _INT_TEXT.match(text):	# "1500", "1.500.000", "-25"
			raise CheatError(f"{label} tam sayı olmalı.")
		value = int(re.sub(r"[.,\s]", "", text))
	if not isinstance(value, int):
		raise CheatError(f"{label} tam sayı olmalı.")
	if value < low or value > high:
		raise CheatError(f"{label} {_fmt(low)} ile {_fmt(high)} arasında olmalı.")
	return value


def _clamp(value):
	return int(max(0, min(MAX_AMOUNT, int(value))))


def _res_container(player, _map, part):
	if part == "map":
		return _map
	return player[part]


def _clamp_all_resources(player, _map):
	for key, (part, field, _label) in RESOURCES.items():
		box = _res_container(player, _map, part)
		box[field] = _clamp(box.get(field, 0) or 0)


def _levels():
	return get_game_config()["levels"]


def _max_level():
	# PlayerStatus.Init clamps iLevel to arLevelList.length - 1 and reads arLevelList[iLevel] as the next
	# threshold, so the last row of the table is only the "next level" of the highest playable level.
	return len(_levels()) - 1


def _isle_order():
	return list(get_game_config()["globals"]["ISLE_ORDER"])


def _banned_items():
	return set(int(i) for i in get_server_config().get("misc", {}).get("banned_items", []) or [])


def _survival_lives(privateState, now):
	"Same count as the client (PopupSurvival.refreshLifes)."
	hours = int(get_game_config()["globals"]["SURVIVAL_HOURS_LIVE_REGENERATE"])
	stamps = privateState.get("survivalVidaTimeStamp") or []
	lives = SURVIVAL_LIVES - len(stamps)
	for ts in stamps:
		try:
			if int(ts) + hours * 3600 <= now:
				lives += 1
		except (TypeError, ValueError):
			pass
	return max(0, lives) + int(privateState.get("survivalVidasExtra") or 0)


def _town_id(save):
	try:
		town_id = int(flasksession.get("TOWNID", 0) or 0)
	except (TypeError, ValueError):
		town_id = 0
	if town_id < 0 or town_id >= len(save["maps"]):
		town_id = 0
	return town_id


def _state(save, town_id):
	now = timestamp_now()
	playerInfo = save["playerInfo"]
	privateState = save["privateState"]
	_map = save["maps"][town_id]
	levels = _levels()
	level = int(_map["level"])

	xp_now_level = int(levels[level - 1]["exp_required"]) if 1 <= level <= len(levels) else None
	xp_next_level = int(levels[level]["exp_required"]) if 0 <= level < len(levels) else None

	isles = _isle_order()
	unlocked_index = privateState.get("unlockedQuestIndex") or 0
	owned = set(int(e) for e in _map.get("expansions", []) if str(e).lstrip("-").isdigit())
	queues = privateState.get("barracksQueues") or {}
	survival_maps = privateState.get("survivalMaps") or {}
	shield_end = int(privateState.get("shieldEndTime") or 0)
	shield_cd = int(privateState.get("shieldCooldown") or 0)
	quest_min_levels = get_game_config()["globals"].get("QUESTS_MIN_LEVELS") or {}

	return {
		"userid": playerInfo["pid"],
		"name": playerInfo["name"],
		"town_id": town_id,
		"level": level,
		"max_level": _max_level(),
		"xp": _map["xp"],
		"xp_level": xp_now_level,
		"xp_next": xp_next_level,
		"coins": _map["coins"],
		"wood": _map["wood"],
		"food": _map["food"],
		"stone": _map["stone"],
		"cash": playerInfo["cash"],
		"mana": privateState.get("mana", 0),
		"potion": privateState.get("potion", 0),
		"limits": {
			"max_amount": MAX_AMOUNT,
			"fill": dict(FILL_VALUES),
			"add_item_max": ADD_ITEM_MAX,
			"fast_forward": list(FAST_FORWARD_SECONDS),
			"shield_give_hours": SHIELD_GIVE_SECONDS // 3600,
		},
		"quests": {
			"unlocked": min(len(isles), int(unlocked_index) + 1),
			"total": len(isles),
			"entries_used": len(_map.get("lastQuestTimes") or []),
			"cooldowns": len(_map.get("questTimes") or {}),
			"level_gates": [{"id": str(q), "level": int(l)} for q, l in quest_min_levels.items()],
		},
		"land": {
			"owned": len(owned & set((START_LAND,) + BUYABLE_LAND)),
			"total": 1 + len(BUYABLE_LAND),
		},
		"queues": {
			"count": sum(1 for q in queues.values() if int(q.get("amount", 0) or 0) > 0),
			"units": sum(int(q.get("amount", 0) or 0) for q in queues.values()),
			"waiting": sum(1 for q in queues.values() if int(q.get("ts", 0) or 0) != 0),
		},
		"survival": {
			"open": sum(1 for a in survival_arenas if a in survival_maps),
			"total": len(survival_arenas),
			"lives": _survival_lives(privateState, now),
		},
		"shield": {
			"end": shield_end,
			"remaining": max(0, shield_end - now),
			"cooldown_remaining": max(0, shield_cd - now),
			"purchased": len(privateState.get("purchasedShields") or []),
		},
	}


def _kind(value):
	if value is None:
		return "null"
	if isinstance(value, bool):
		return "bool"
	for py_type, name in ((int, "int"), (float, "float"), (str, "str"), (list, "list"), (dict, "dict")):
		if isinstance(value, py_type):
			return name
	return type(value).__name__


def _sig(value, depth):
	if isinstance(value, dict) and depth > 0:
		return {k: _sig(v, depth - 1) for k, v in value.items()}
	return _kind(value)


def _save_signature(save):
	"JSON types of the save fields the client reads (e.g. barracksQueues[q]['ts'], survivalMaps[a]['tp'])."
	return {
		"playerInfo": _sig(save["playerInfo"], 2),
		"privateState": _sig(save["privateState"], 3),
		"maps": [_sig(m, 2) for m in save["maps"]],
	}


def _check_types(before, after, path="save"):
	"""Every field of playerInfo / privateState / maps[i] is still there with the same JSON type (ints stay
	ints, lists stay lists). Inside those fields entries may go away (e.g. questTimes, store) but the ones
	left keep their type."""
	if isinstance(before, list):
		if not isinstance(after, list) or len(before) != len(after):
			raise CheatError(f"İç hata: {path} değişti, değişiklik geri alındı.")
		for i, (b, a) in enumerate(zip(before, after)):
			_check_types(b, a, f"{path}[{i}]")
		return
	if isinstance(before, dict):
		if not isinstance(after, dict):
			raise CheatError(f"İç hata: {path} türü değişti, değişiklik geri alındı.")
		# the save itself, its sections and every map: fixed structure; deeper dicts: free keys
		section = path in ("save", "save.playerInfo", "save.privateState") or re.fullmatch(r"save\.maps\[\d+\]", path) is not None
		for key, sig in before.items():
			if key not in after:
				if section:
					raise CheatError(f"İç hata: {path}.{key} kayboldu, değişiklik geri alındı.")
				continue
			_check_types(sig, after[key], f"{path}.{key}")
		return
	after_kind = after if isinstance(after, str) else ("dict" if isinstance(after, dict) else "list")
	if before == "null" or before == after_kind:
		return	# null -> value is fine (the game does it too: quest ranks, modify_ts)
	raise CheatError(f"İç hata: {path} türü {before} → {after_kind} oldu, değişiklik geri alındı.")


def _current_player():
	userid = flasksession.get("USERID")
	if not userid or not isinstance(userid, str):
		return None, None
	return userid, sessions.session(userid)


def _unauthorized():
	return jsonify({"ok": False, "error": "Giriş yapılmamış: önce bir imparatorlukla oyuna gir."}), 401


def _restore(player, backup):
	"Puts the save back in place (sessions keeps a reference to this dict) and the PvP pool data with it."
	player.clear()
	player.update(backup)
	sessions.pvp_pool_modify(player)


def _apply(label, change):
	"""Runs change(player, _map, town_id, data) -> message under save_lock, saves, answers with the state.
	On any error the save is put back exactly as it was and nothing is written."""
	if not request.is_json:
		# only JSON: a cross-site form post can't send it without a CORS preflight we never answer
		return jsonify({"ok": False, "error": "İstek JSON olmalı."}), 415
	data = request.get_json(silent=True)
	if data is None:
		data = {}
	if not isinstance(data, dict):
		return jsonify({"ok": False, "error": "Geçersiz istek."}), 400

	userid, player = _current_player()
	if player is None:
		return _unauthorized()

	with sessions.save_lock:
		player = sessions.session(userid)
		if player is None:
			return _unauthorized()
		town_id = _town_id(player)
		backup = copy.deepcopy(player)
		before = _save_signature(player)
		try:
			message = change(player, player["maps"][town_id], town_id, data)
			_check_types(before, _save_signature(player))
		except CheatError as e:
			if player != backup:	# validation errors come before any change: nothing to put back
				_restore(player, backup)
			return jsonify({"ok": False, "error": str(e)}), 400
		except Exception:
			if player != backup:
				_restore(player, backup)
			log.exception(f"[CHEAT] {label} failed for {userid}, save restored")
			return jsonify({"ok": False, "error": "Sunucu hatası: değişiklik geri alındı (ayrıntı sunucu günlüğünde)."}), 500

		sessions.save_session(userid)
		state = _state(player, town_id)

	log.info(f"[CHEAT] {player['playerInfo']['name']} ({userid}) town {town_id}: {label} -> {message}")
	return jsonify({"ok": True, "message": message, "state": state})


# --- cheats (each one validates first, then changes the save) ----------------------------------------------

def _cheat_resources(player, _map, town_id, data):
	mode = data.get("mode")
	if mode == "fill":
		for key, target in FILL_VALUES.items():
			part, field, _label = RESOURCES[key]
			box = _res_container(player, _map, part)
			box[field] = _clamp(max(int(box.get(field, 0) or 0), target))
		return "Bütün kaynaklar dolduruldu."

	if mode not in ("set", "add"):
		raise CheatError("Geçersiz işlem (set, add ya da fill olmalı).")
	values = data.get("values")
	if not isinstance(values, dict) or not values:
		raise CheatError("Değiştirilecek kaynak yok.")

	parsed = {}
	for key in values:
		if key not in RESOURCES:
			raise CheatError(f"Bilinmeyen kaynak: {key}")
		label = RESOURCES[key][2]
		if mode == "set":
			parsed[key] = _int_arg(values, key, 0, MAX_AMOUNT, label)
		else:
			parsed[key] = _int_arg(values, key, -MAX_AMOUNT, MAX_AMOUNT, label)

	parts = []
	for key, amount in parsed.items():
		part, field, label = RESOURCES[key]
		box = _res_container(player, _map, part)
		old = int(box.get(field, 0) or 0)
		box[field] = _clamp(amount if mode == "set" else old + amount)
		parts.append(f"{label} {_fmt(box[field])}")
	return ", ".join(parts)


def _cheat_level(player, _map, town_id, data):
	levels = _levels()
	max_level = _max_level()
	old = int(_map["level"])
	if "level" in data:
		target = _int_arg(data, "level", 1, max_level, "Seviye")
	elif "delta" in data:
		delta = _int_arg(data, "delta", -max_level, max_level, "Seviye farkı")
		target = old + delta
		if target < 1 or target > max_level:
			raise CheatError(f"Seviye 1 ile {max_level} arasında olmalı (şu an {old}).")
	else:
		raise CheatError("Seviye eksik.")
	rewards = data.get("rewards", True) is not False

	cfg_globals = get_game_config()["globals"]
	if rewards and target > old:
		# what op.cmd_rt_level_up does for every level the game would have reached one by one
		for lvl in range(old + 1, target + 1):
			give_levelup_reward(player, _map, levels[lvl - 1])
			if lvl >= cfg_globals["START_LEVEL_MANA_REWARD"]:
				player["privateState"]["mana"] += int(cfg_globals["MANA_REWARD_PER_LEVEL"])
		_clamp_all_resources(player, _map)

	_map["level"] = target
	# keep the progress inside the level when it already fits, else start the level at 0 progress
	xp_low = int(levels[target - 1]["exp_required"])
	xp_high = int(levels[target]["exp_required"])
	if not (xp_low <= int(_map["xp"]) < xp_high):
		_map["xp"] = xp_low

	if town_id == 0:
		sessions.pvp_pool_modify(player)

	text = f"Seviye {old} → {target}"
	if rewards and target > old:
		text += " (seviye ödülleri verildi)"
	return text


def _cheat_add_item(player, _map, town_id, data):
	item_id = _int_arg(data, "item_id", 1, 2**31 - 1, "Eşya numarası")
	count = _int_arg(data, "count", 1, ADD_ITEM_MAX, "Adet")
	item = get_item_from_id(item_id)
	if not item or item.get("type") not in ITEM_TYPES:
		raise CheatError(f"#{item_id} numaralı birim ya da bina yok.")
	if item_id in _banned_items():
		raise CheatError(f"#{item_id} sunucu ayarlarında yasaklı (banned_items).")

	# map["store"] is the in-game inventory (Base.setGifts shows map.store + privateState.gifts);
	# place_stored_item takes items from it, units and buildings alike (op.cmd_place_stored_item).
	add_store_item(_map, item_id, count)
	register_bought_unit(player, item_id, town_id)
	kind = ITEM_TYPES[item["type"]].lower()
	return f"{count} × {item['name']} ({kind}, #{item_id}) envantere eklendi. Oyunda Envanter'den yerleştir."


def _cheat_unlock_quests(player, _map, town_id, data):
	isles = _isle_order()
	privateState = player["privateState"]
	old = privateState.get("unlockedQuestIndex")
	old = int(old) if isinstance(old, int) else 0
	# last island index; the client's own admin button does Base.Player.unlockedQuestIndex = 27 (28 isles)
	privateState["unlockedQuestIndex"] = max(old, len(isles) - 1)
	# questsRank stays as it is: ranks are only won stars (and lower the gold of later wins, QuestBase)
	return f"Bütün adalar açıldı ({len(isles)}/{len(isles)})."


def _cheat_reset_quest_timers(player, _map, town_id, data):
	entries = 0
	cooldowns = 0
	for m in player["maps"]:
		entries += len(m.get("lastQuestTimes") or [])
		cooldowns += len(m.get("questTimes") or {})
		m["lastQuestTimes"] = []	# Quest.getNumQuestsAvailable: 6-hour entry limit
		m["questTimes"] = {}		# per-island start times (op.cmd_start_quest)
	return f"Görev bekleme süreleri sıfırlandı ({entries} giriş, {cooldowns} ada süresi silindi)."


def _cheat_unlock_land(player, _map, town_id, data):
	expansions = _map["expansions"]
	owned = set()
	for e in expansions:
		try:
			owned.add(int(e))
		except (TypeError, ValueError):
			pass
	added = 0
	for square in (START_LAND,) + BUYABLE_LAND:
		if square not in owned:
			expansions.append(square)	# what op.cmd_expand appends (an int)
			added += 1
	return f"Bütün arazi açıldı ({added} yeni kare, toplam {1 + len(BUYABLE_LAND)})."


def _cheat_survival(player, _map, town_id, data):
	privateState = player["privateState"]
	maps = privateState["survivalMaps"]
	opened = 0
	for arena in survival_arenas:
		if arena not in maps:
			maps[arena] = {"ts": 0, "tp": 0}	# same entry as op.cmd_survival_buy_map
			opened += 1
	privateState["survivalVidaTimeStamp"] = []	# no used life -> 3 lives (+ survivalVidasExtra)
	return f"Survival: {opened} harita açıldı, canlar dolduruldu."


def _cheat_fast_forward(player, _map, town_id, data):
	seconds = _int_arg(data, "seconds", 1, max(FAST_FORWARD_SECONDS), "Süre")
	if seconds not in FAST_FORWARD_SECONDS:
		raise CheatError("Süre 1 saat, 6 saat ya da 1 gün olmalı.")
	player_fast_forward(player, seconds, True)	# exactly op.cmd_tm_use_packet (Time Machine)
	hours = seconds // 3600
	return f"Zaman {hours} saat ileri sarıldı." if hours < 24 else f"Zaman {hours // 24} gün ileri sarıldı."


def _cheat_finish_queues(player, _map, town_id, data):
	queues = player["privateState"]["barracksQueues"]
	done = 0
	units = 0
	for q in queues.values():
		if int(q.get("amount", 0) or 0) > 0:
			q["ts"] = 0	# engine.player_speed_up_queue sets ts to 0; the client then trains them all on load
			done += 1
			units += int(q["amount"])
	if done == 0:
		return "Bekleyen eğitim kuyruğu yok."
	return f"{done} kuyruk bitirildi ({units} birim hazır; binaya tıklayıp al)."


def _cheat_nests(player, _map, town_id, data):
	privateState = player["privateState"]
	keys = [get_nest("dragon")["ts"], get_nest("monster")["ts"], get_rider()["ts"], get_sb_temple()["ts"]]
	for key in keys:
		privateState[key] = 0	# what the cash "buy step" commands do (op._cmd_buy_step_nest, rider, temple)
	return "Ejderha / canavar yuvası, ejderha binicisi ve Bahamut tapınağı bekleme süreleri bitirildi."


def _cheat_shield(player, _map, town_id, data):
	action = data.get("action")
	privateState = player["privateState"]
	now = timestamp_now()
	if action == "remove":
		privateState["shieldEndTime"] = 0	# op.cmd_reset_shield
		text = "Kalkan kaldırıldı."
	elif action == "give":
		end = int(privateState.get("shieldEndTime") or 0)
		end = (now if end <= now else end) + SHIELD_GIVE_SECONDS	# stacks like op.cmd_buy_shield
		privateState["shieldEndTime"] = int(min(end, now + SHIELD_MAX_SECONDS))
		hours = (privateState["shieldEndTime"] - now) // 3600
		text = f"Kalkan verildi ({hours} saat kaldı)."
	else:
		raise CheatError("Geçersiz işlem (remove ya da give olmalı).")
	sessions.pvp_pool_modify(player)
	return text


def _cheat_pvp_reset(player, _map, town_id, data):
	privateState = player["privateState"]
	privateState["shieldCooldown"] = 0		# version.check_shield_times after the cooldown ends
	privateState["purchasedShields"] = []
	if isinstance(privateState.get("attacksSent"), list):
		privateState["attacksSent"] = []	# Base.processAttacks: attack limit per period / same player
	sessions.pvp_pool_modify(player)
	return "Kalkan satın alma beklemesi ve saldırı sayaçları sıfırlandı."


# --- routes --------------------------------------------------------------------------------------------------

@cheats_bp.route("/state", methods=["GET"])
def cheat_state():
	userid, player = _current_player()
	if player is None:
		return _unauthorized()
	with sessions.save_lock:
		state = _state(player, _town_id(player))
	return jsonify({"ok": True, "state": state})


@cheats_bp.route("/items", methods=["GET"])
def cheat_items():
	userid, player = _current_player()
	if player is None:
		return _unauthorized()

	query = (request.args.get("q") or "").strip()
	item_type = (request.args.get("type") or "").strip().lower()
	if item_type not in ("", "u", "b"):
		return jsonify({"ok": False, "error": "Tür u (birim) ya da b (bina) olmalı."}), 400

	needle = _fold(query)
	banned = _banned_items()
	found = []
	for item in get_game_config()["items"]:
		kind = item.get("type")
		if kind not in ITEM_TYPES or (item_type and kind != item_type):
			continue
		try:
			item_id = int(item["id"])
		except (TypeError, ValueError):
			continue
		if item_id in banned:
			continue
		name = str(item.get("name") or "")
		folded = _fold(name)
		if needle:
			if needle.isdigit() and str(item_id) == needle:
				rank = 0
			elif folded == needle:
				rank = 0
			elif folded.startswith(needle):
				rank = 1
			elif any(word.startswith(needle) for word in folded.split()):
				rank = 2
			elif needle in folded:
				rank = 3
			else:
				continue
		else:
			rank = 0
		try:
			min_level = int(item.get("min_level") or 0)
		except (TypeError, ValueError):
			min_level = 0
		found.append((rank, folded, item_id, {
			"id": item_id,
			"name": name,
			"type": kind,
			"type_label": ITEM_TYPES[kind],
			"min_level": min_level,
			"race": item.get("race") or "",
		}))

	if needle:
		found.sort(key=lambda f: (f[0], f[1], f[2]))
	else:
		found.sort(key=lambda f: (f[3]["min_level"], f[1], f[2]))
	return jsonify({
		"ok": True,
		"total": len(found),
		"items": [f[3] for f in found[:ITEM_SEARCH_LIMIT]],
		"limit": ITEM_SEARCH_LIMIT,
	})


def _post_route(path, label, change):
	def view():
		return _apply(label, change)
	view.__name__ = "cheat_" + path.strip("/").replace("/", "_")
	cheats_bp.add_url_rule(path, view.__name__, view, methods=["POST"])


# --- paid speed-up (not a cheat: it costs cash) ---------------------------------------------------------------
# A queue is privateState.barracksQueues[bq] = {ts, amount, unit, r}: ts = when the unit in progress started
# (engine.push_queued_unit; it is not moved on when a unit pops). The client rebuilds it on load
# (BuildingQueueData.setData): next unit at ts + T, barracks catch up ts + 2T, ...; ts = 0 -> all done at once.
# So moving ts back by H hours = H hours of training done, and the game shows it after the reload.

def _hours_cost(seconds):
	return -(-int(seconds) // 3600) * SPEEDUP_COST_PER_HOUR


def _speedup_rows(player, now):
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
		end = ts + per_unit * (1 if soulmixer else amount)
		remaining = max(0, end - now) if ts > 0 else 0
		rows.append({
			"kind": "queue",
			"ref": str(bq),
			"title": "Soul Mixer" if soulmixer else building.get("name", "?"),
			"detail": unit.get("name", "?") + ("" if soulmixer or amount == 1 else f" ×{amount}"),
			"soulmixer": soulmixer,
			"remaining": remaining,
			"finish_cost": _hours_cost(remaining),
		})
	for kind, (key, step, title) in SPEEDUP_TIMERS.items():
		ts = int(privateState.get(key, 0) or 0)
		remaining = max(0, ts + step - now) if ts > 0 else 0
		if remaining > 0:
			rows.append({"kind": kind, "ref": "", "title": title, "detail": "", "soulmixer": False,
				"remaining": remaining, "finish_cost": _hours_cost(remaining)})
	rows.sort(key=lambda r: (not r["soulmixer"], -r["remaining"]))
	return rows


@cheats_bp.route("/speedup", methods=["GET"])
def speedup_state():
	userid, player = _current_player()
	if player is None:
		return _unauthorized()
	with sessions.save_lock:
		rows = _speedup_rows(player, timestamp_now())
		cash = int(player["playerInfo"].get("cash", 0) or 0)
	return jsonify({"ok": True, "timers": rows, "cash": cash, "rate": SPEEDUP_COST_PER_HOUR,
		"steps": list(SPEEDUP_STEPS_HOURS)})


def _cheat_speedup(player, _map, town_id, data):
	kind = str(data.get("kind") or "queue")
	ref = str(data.get("ref", data.get("bq", "")) or "")
	hours = data.get("hours")
	finish = hours == "finish"
	if not finish and (isinstance(hours, bool) or hours not in SPEEDUP_STEPS_HOURS):
		raise CheatError("Geçersiz süre: " + ", ".join(f"{h} saat" for h in SPEEDUP_STEPS_HOURS) + " ya da hemen bitir.")
	price = data.get("price")	# what the game's own button would charge (the widescreen client sends it)
	if price is not None:
		if isinstance(price, bool) or not isinstance(price, (int, float)) or not 0 <= price <= SPEEDUP_MAX_PRICE:
			raise CheatError("Geçersiz fiyat.")
		price = math.ceil(price)		# an ActionScript Number may arrive as 15.0
	if kind != "queue" and kind not in SPEEDUP_TIMERS:
		raise CheatError("Bilinmeyen bekleme türü.")
	row = next((r for r in _speedup_rows(player, timestamp_now()) if r["kind"] == kind and r["ref"] == ref), None)
	if row is None or row["remaining"] <= 0:
		raise CheatError("Bu bekleme zaten bitmiş ya da bulunamadı.")
	finish_cost = row["finish_cost"] if price is None else min(row["finish_cost"], price)
	privateState = player["privateState"]
	ts = int(privateState["barracksQueues"][ref]["ts"]) if kind == "queue" else int(privateState[SPEEDUP_TIMERS[kind][0]])
	if finish or hours * 3600 >= row["remaining"] or hours * SPEEDUP_COST_PER_HOUR >= finish_cost:
		cost = finish_cost					# never more than finishing it
		new_ts = 0							# like the game's own "finish now" (engine.player_speed_up_queue, buy step)
		what = "hemen bitirildi"
	else:
		cost = hours * SPEEDUP_COST_PER_HOUR
		new_ts = ts - hours * 3600
		what = f"{hours} saat hızlandırıldı"
	cash = int(player["playerInfo"].get("cash", 0) or 0)
	if cash < cost:
		raise CheatError(f"Yeterli nakit yok: {_fmt(cost)} gerekli, {_fmt(cash)} var. "
			"Nakit eklemek için Hile Paneli → Kaynaklar → Nakit.")
	player["playerInfo"]["cash"] = cash - cost
	if kind == "queue":
		privateState["barracksQueues"][ref]["ts"] = new_ts
	else:
		privateState[SPEEDUP_TIMERS[kind][0]] = new_ts
	label = row["title"] + (f" ({row['detail']})" if row["detail"] else "")
	return f"{label} {what}: {_fmt(cost)} nakit harcandı."


_post_route("/speedup", "speedup", _cheat_speedup)
_post_route("/resources", "resources", _cheat_resources)
_post_route("/level", "level", _cheat_level)
_post_route("/add_item", "add_item", _cheat_add_item)
_post_route("/unlock_quests", "unlock_quests", _cheat_unlock_quests)
_post_route("/reset_quest_timers", "reset_quest_timers", _cheat_reset_quest_timers)
_post_route("/unlock_land", "unlock_land", _cheat_unlock_land)
_post_route("/survival", "survival", _cheat_survival)
_post_route("/fast_forward", "fast_forward", _cheat_fast_forward)
_post_route("/finish_queues", "finish_queues", _cheat_finish_queues)
_post_route("/nests", "nests", _cheat_nests)
_post_route("/shield", "shield", _cheat_shield)
_post_route("/pvp_reset", "pvp_reset", _cheat_pvp_reset)
