#!/usr/bin/env python3
"""
check_bots.py - validates the PvP bot empires made by tools/make_bots.py.

It runs the real server code on a throwaway data dir (SE_DATA_DIR) whose enemy/ holds the bots:
  1. every save on its own: is_valid_village, migrate_loaded_save on a deep copy (must change nothing),
     items exist in the live game config and have sprite + thumbnail, footprints inside 0..99, no
     overlaps, units not inside buildings, empire on owned land, min_level, units_limit, population,
     XP consistent with the level, name/avatar/strategy fields;
  2. sessions.load_saved_villages(): every bot must load into the PvP pool (no "Invalid/Corrupt enemy");
  3. get_player_info.get_target_info / get_pvp_search_result responses for every bot (+ HMAC payload);
  4. matchmaking: a test player at every level 8..100 calls the server's real sessions.pvp_enemy;
     the hit rate must be 100 %; also with all bots of the player's own range shielded;
  5. one attack (pvp_begin_attack + pvp_modify_victim): the bot gets a shield, keeps its resources,
     is skipped by the search and its rewritten file is still valid.

Usage (from src/):
	../venv/bin/python tools/check_bots.py [--bots villages/enemy_static] [--trials 30]
Exit code 0 = all good.
"""

import argparse
import copy
import json
import logging
import os
import random
import shutil
import sys
import tempfile
from collections import Counter, defaultdict

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BOTS = os.path.join(SRC_DIR, "villages", "enemy_static")
MAP_SIZE = 100
NATURE_SUBCATS = (125, 126, 127)		# trees, stone, gold: the game grows them outside owned land
TOWNHALL_SUBCAT = 135
HOUSE_SUBCAT = 111
WALL_SUBCAT = 221
TOWER_SUBCAT = 211
PVP_MIN_LEVEL = 8
PVP_MAX_LEVEL = 100


class LogCapture(logging.Handler):
	def __init__(self):
		super().__init__(logging.INFO)
		self.lines = []

	def emit(self, record):
		try:
			self.lines.append(record.getMessage())
		except Exception:
			self.lines.append(str(record.msg))


def as_int(v, default = 0):
	try:
		return int(str(v).strip())
	except (TypeError, ValueError):
		return default


def land_square(x, y):
	return (int(y) // 20) * 5 + (int(x) // 20) + 1


def main():
	ap = argparse.ArgumentParser(description = "Validate PvP bot empires against the real server code.")
	ap.add_argument("--bots", default = DEFAULT_BOTS, help = "directory with <pid>.save.json bots")
	ap.add_argument("--trials", type = int, default = 30, help = "pvp_enemy searches per player level")
	ap.add_argument("--seed", type = int, default = 7, help = "seed for the matchmaking simulation")
	ap.add_argument("--keep-tmp", action = "store_true", help = "keep the temporary data dir")
	args = ap.parse_args()
	bots_dir = os.path.abspath(args.bots)

	tmp = tempfile.mkdtemp(prefix = "se-checkbots-")
	errors = []
	warnings = []

	def err(msg):
		errors.append(msg)

	try:
		# --- data dir with the bots in enemy/ ---
		enemy_dir = os.path.join(tmp, "enemy")
		os.makedirs(enemy_dir)
		bot_files = sorted(f for f in os.listdir(bots_dir) if f.endswith(".save.json"))
		if not bot_files:
			print(f"No bots in {bots_dir}")
			return 1
		for f in bot_files:
			shutil.copy(os.path.join(bots_dir, f), os.path.join(enemy_dir, f))

		# --- the server modules, exactly as server.py imports them ---
		os.environ["SE_DATA_DIR"] = tmp
		os.chdir(SRC_DIR)
		sys.path.insert(0, SRC_DIR)
		cap = LogCapture()
		logger = logging.getLogger("__main__")
		logger.setLevel(logging.INFO)
		logger.addHandler(cap)
		logger.propagate = False

		import get_game_config
		import engine
		import version
		import sessions
		import get_player_info
		from server_hmac import construct_hash_and_payload, check_hmac
		from bundle import ASSETS_DIR

		cfg = get_game_config.get_game_config()
		levels = [as_int(l["exp_required"]) for l in cfg["levels"]]
		sprites = set(os.listdir(os.path.join(ASSETS_DIR, "buildingsprites")))
		thumbs = set(os.listdir(os.path.join(ASSETS_DIR, "buildingthumbs")))
		with open(os.path.join(SRC_DIR, "config", "avatars.json"), encoding = "utf-8") as f:
			avatar_keys = set(json.load(f).keys())

		def item(iid):
			return get_game_config.get_item_from_id(int(iid))

		# ------------------------------------------------------------------------------------------
		# 1. each save on its own
		# ------------------------------------------------------------------------------------------
		bots = {}
		stats = []
		seen_names = set()
		for fname in bot_files:
			with open(os.path.join(bots_dir, fname), encoding = "utf-8") as f:
				save = json.load(f)
			pi = save.get("playerInfo", {})
			pid = pi.get("pid")
			tag = f"{fname}"
			if not sessions.is_valid_village(save):
				err(f"{tag}: is_valid_village failed")
				continue
			if fname != f"{pid}.save.json":
				err(f"{tag}: file name does not match pid {pid!r}")
			if not isinstance(pid, str) or pid in bots:
				err(f"{tag}: bad or duplicated pid {pid!r}")
			bots[pid] = save

			# migration must not change anything
			migrated = copy.deepcopy(save)
			version.migrate_loaded_save(migrated)
			if json.dumps(migrated, sort_keys = True) != json.dumps(save, sort_keys = True):
				err(f"{tag}: migrate_loaded_save changes the save")
			version.save_reset_stuff(copy.deepcopy(save), False)

			# player info
			name = pi.get("name", "")
			if not sessions.check_player_name(name)["ok"]:
				err(f"{tag}: invalid player name {name!r}")
			if name in seen_names:
				err(f"{tag}: duplicated name {name!r}")
			seen_names.add(name)
			if pi.get("completed_tutorial") != 1:
				err(f"{tag}: completed_tutorial != 1")
			pic = pi.get("pic", "")
			if not any(pic.endswith(k) for k in avatar_keys):
				err(f"{tag}: avatar {pic!r} not from config/avatars.json")
			if not pi.get("country") or not pi.get("map_names"):
				err(f"{tag}: country/map_names missing")
			ps = save["privateState"]
			if ps.get("strategy") not in (7, 8, 9, 10):
				err(f"{tag}: strategy {ps.get('strategy')!r} not 7..10")
			if ps.get("shieldEndTime") != 0:
				err(f"{tag}: shieldEndTime is not 0")
			if "teams" not in ps or "tournament" not in ps["teams"]:
				err(f"{tag}: privateState.teams missing")
			if ps.get("attacksWon") != pi.get("attacks_won") or ps.get("attacksLost") != pi.get("attacks_lost"):
				err(f"{tag}: attack counters differ between playerInfo and privateState")

			m = save["maps"][0]
			lvl = m["level"]
			if not (PVP_MIN_LEVEL <= lvl <= PVP_MAX_LEVEL):
				err(f"{tag}: level {lvl} outside {PVP_MIN_LEVEL}..{PVP_MAX_LEVEL}")
			hi = levels[lvl] if lvl < len(levels) else float("inf")
			if not (levels[lvl - 1] <= m["xp"] < hi):
				err(f"{tag}: xp {m['xp']} does not match level {lvl}")
			if len(save["maps"]) < 2:
				err(f"{tag}: troll empire map missing (migration not applied)")
			for res in ("coins", "wood", "food", "stone"):
				if not isinstance(m[res], int) or m[res] < 0:
					err(f"{tag}: bad {res}")
			owned = set(m["expansions"]) | {13}
			if 13 not in m["expansions"]:
				err(f"{tag}: expansions do not contain the start land 13")

			# items
			occupied = {}		# cell -> index of building
			unit_cells = Counter()
			count = Counter()
			th = 0
			walls = towers = houses = units = buildings = natures = 0
			pop_cap = 0
			pop_used = 0
			specials = []
			for idx, it in enumerate(m["items"]):
				if not (isinstance(it, list) and len(it) == 8):
					err(f"{tag}: item #{idx} is not [id, x, y, orientation, ts, level, units, attrs]")
					continue
				iid, x, y = it[0], it[1], it[2]
				data = item(iid)
				if data is None:
					err(f"{tag}: item {iid} not in the game config")
					continue
				img = data["img_name"]
				if f"{img}.swf" not in sprites or f"{img}.jpg" not in thumbs:
					err(f"{tag}: item {iid} {data['name']} has no sprite/thumbnail ({img})")
				w, h = as_int(data["width"]), as_int(data["height"])
				sub = as_int(data["subcat_functional"])
				count[iid] += 1
				if as_int(data["min_level"]) > lvl:
					err(f"{tag}: {data['name']} needs level {data['min_level']} (bot is {lvl})")
				cells = [(cx, cy) for cx in range(x - w + 1, x + 1) for cy in range(y - h + 1, y + 1)]
				if any(not (0 <= cx < MAP_SIZE and 0 <= cy < MAP_SIZE) for cx, cy in cells):
					err(f"{tag}: {data['name']} at ({x},{y}) outside the map")
					continue
				if sub not in NATURE_SUBCATS and any(land_square(cx, cy) not in owned for cx, cy in cells):
					err(f"{tag}: {data['name']} at ({x},{y}) not on owned land")
				if data["type"] == "u":
					units += 1
					unit_cells[(x, y)] += 1
					pop_used += as_int(data["population"])
					if (x, y) in occupied:
						err(f"{tag}: unit {data['name']} at ({x},{y}) inside a building")
					if data["name"] and ("Dragon" in data["name"] or "Dragg" in data["name"]
						or as_int(iid) in (533, 534, 535, 554, 555, 556, 557)):
						specials.append(data["name"])
					continue
				for c in cells:
					if c in occupied:
						err(f"{tag}: {data['name']} at ({x},{y}) overlaps another building")
						break
					occupied[c] = idx
				if sub == TOWNHALL_SUBCAT:
					th += 1
					pop_cap += as_int(data["population"])
				elif sub == HOUSE_SUBCAT:
					houses += 1
					pop_cap += as_int(data["population"])
				elif sub == WALL_SUBCAT:
					walls += 1
				elif sub == TOWER_SUBCAT:
					towers += 1
				elif sub in NATURE_SUBCATS:
					natures += 1
				else:
					buildings += 1
			for (x, y), n in unit_cells.items():
				if (x, y) in occupied:
					pass	# already reported
				if n > 1:
					err(f"{tag}: {n} units stacked on ({x},{y})")
			if th != 1:
				err(f"{tag}: {th} town halls on the map (need exactly 1)")
			for iid, n in count.items():
				limit = as_int(item(iid)["units_limit"])
				if item(iid)["type"] == "b" and limit > 0 and n > limit:
					err(f"{tag}: {n}x {item(iid)['name']} (units_limit {limit})")
			if pop_used > pop_cap:
				err(f"{tag}: army population {pop_used} > house capacity {pop_cap}")
			stats.append({
				"pid": pid, "name": name, "level": lvl, "tiles": len(owned), "items": len(m["items"]),
				"walls": walls, "towers": towers, "houses": houses, "buildings": buildings, "units": units,
				"natures": natures, "pop": pop_used, "cap": pop_cap, "specials": specials,
				"strategy": engine.get_strategy_type(ps["strategy"]), "coins": m["coins"],
			})

		# ------------------------------------------------------------------------------------------
		# 2. the server loads them into the PvP pool
		# ------------------------------------------------------------------------------------------
		sessions.load_saved_villages()
		load_problems = [l for l in cap.lines if "Invalid enemy" in l or "Corrupt enemy" in l
			or "duplicated enemy" in l or "migrating enemy" in l]
		for l in load_problems:
			err(f"server load: {l.strip()}")
		pool_line = next((l for l in cap.lines if "PVP pool size" in l), "")
		in_pool = [pid for pid in bots if (sessions.get_pvp_data(pid) or {}).get("type") == sessions.SESSION_ENEMY]
		missing = sorted(set(bots) - set(in_pool))
		for pid in missing:
			err(f"{pid}: not in the PvP pool as an enemy save")
		for fname in bot_files:		# loading must not rewrite the files
			with open(os.path.join(enemy_dir, fname), "rb") as a, open(os.path.join(bots_dir, fname), "rb") as b:
				if a.read() != b.read():
					err(f"{fname}: the server rewrote the file while loading")

		# ------------------------------------------------------------------------------------------
		# 3. responses the client gets
		# ------------------------------------------------------------------------------------------
		tester = sessions.new_village("BotChecker")
		resp_sizes = []
		for pid in sorted(bots):
			try:
				r = get_player_info.get_target_info(pid, 0)
				payload = construct_hash_and_payload(r)
				data, ok = check_hmac(payload)
				if not ok or data["playerInfo"]["pid"] != pid:
					err(f"{pid}: get_target_info payload does not round-trip")
				if not any(as_int(item(it[0])["subcat_functional"]) == TOWNHALL_SUBCAT for it in data["map"]["items"]):
					err(f"{pid}: no Town Hall in get_target_info map")
				resp_sizes.append(len(payload))
				sessions.set_pvp_enemy_for(tester, pid)
				r2 = get_player_info.get_pvp_search_result(tester, 0)
				if r2 is None or r2["playerInfo"]["pid"] != pid or r2["result"] != "ok":
					err(f"{pid}: get_pvp_search_result failed")
				construct_hash_and_payload(r2)
			except Exception as e:		# noqa: BLE001 - report any crash in the response path
				err(f"{pid}: response building crashed: {e!r}")

		# ------------------------------------------------------------------------------------------
		# 4. matchmaking with the server's own pvp_enemy
		# ------------------------------------------------------------------------------------------
		srv_pvp = sessions.get_server_config()["pvp"]["search"]
		base_range = srv_pvp["level_range"]
		me = sessions.session(tester)
		bot_levels = {pid: bots[pid]["maps"][0]["level"] for pid in bots}
		mm = {}

		def search(level, trials, seed):
			me["maps"][0]["level"] = level
			sessions.pvp_pool_modify(me)
			random.seed(seed)
			hits = in_range = bot_hits = 0
			retries = []
			for _ in range(trials):
				cap.lines.clear()
				enemy = sessions.pvp_enemy(tester, 0)
				if enemy is None:
					continue
				hits += 1
				if enemy in bots:
					bot_hits += 1
				el = (sessions.get_pvp_data(enemy) or {}).get("level", -1)
				if max(PVP_MIN_LEVEL, level - base_range) <= el <= level + base_range:
					in_range += 1
				for l in cap.lines:
					if "PVP enemy found after" in l:
						retries.append(int(l.split("after")[1].split()[0]))
			return hits, in_range, bot_hits, retries

		for level in range(PVP_MIN_LEVEL, PVP_MAX_LEVEL + 1):
			mm[level] = search(level, args.trials, args.seed * 1000 + level)
		total_trials = args.trials * len(mm)
		total_hits = sum(v[0] for v in mm.values())
		total_in_range = sum(v[1] for v in mm.values())
		all_retries = [r for v in mm.values() for r in v[3]]
		worst = min(mm.items(), key = lambda kv: (kv[1][0], kv[1][1]))
		for level, (hits, _, _, _) in mm.items():
			if hits < args.trials:
				err(f"matchmaking: player level {level} found an opponent in {hits}/{args.trials} searches")
		candidates = {lv: sum(1 for b in bot_levels.values() if max(PVP_MIN_LEVEL, lv - base_range) <= b <= lv + base_range)
			for lv in range(PVP_MIN_LEVEL, PVP_MAX_LEVEL + 1)}

		# all bots of the player's own range shielded: the search must widen and still find someone
		stress = {}
		far_future = engine.timestamp_now() + 10 * 86400
		for level in (8, 20, 35, 50, 65, 80, 100):
			shielded = [p for p, b in bot_levels.items() if max(PVP_MIN_LEVEL, level - base_range) <= b <= level + base_range]
			saved = {p: sessions.get_pvp_data(p)["shield"] for p in shielded}
			for p in shielded:
				sessions.get_pvp_data(p)["shield"] = far_future
			stress[level] = (len(shielded),) + search(level, max(5, args.trials // 3), args.seed * 7 + level)
			for p, s in saved.items():
				sessions.get_pvp_data(p)["shield"] = s
			if stress[level][1] < max(5, args.trials // 3):
				err(f"stress: player level {level} with {len(shielded)} shielded bots found nobody in some searches")

		# ------------------------------------------------------------------------------------------
		# 5. one real attack against a bot
		# ------------------------------------------------------------------------------------------
		target = min(bots, key = lambda p: abs(bot_levels[p] - 20))
		before = copy.deepcopy(bots[target]["maps"][0])
		me["maps"][0]["level"] = 20
		req = {"user_id": tester, "attacked_id": target, "winnerId": tester, "percentage": 1.0,
			"resources": {"g": 100, "w": 50, "f": 50, "s": 20}, "name": "BotChecker", "level": 20,
			"rival_name": bots[target]["playerInfo"]["name"], "attacked_level_id": bot_levels[target]}
		sessions.pvp_begin_attack(req)
		sessions.pvp_modify_victim(req, 0)
		with open(os.path.join(enemy_dir, f"{target}.save.json"), encoding = "utf-8") as f:
			after = json.load(f)
		attack_ok = True
		if after["privateState"]["shieldEndTime"] <= engine.timestamp_now():
			err(f"attack test: {target} got no shield")
			attack_ok = False
		if len(after["privateState"]["PVPattacksReceived"]) != 1:
			err(f"attack test: {target} has no attack log entry")
			attack_ok = False
		if any(after["maps"][0][r] != before[r] for r in ("coins", "wood", "food", "stone")):
			err(f"attack test: resources of {target} changed (bots should not lose resources)")
			attack_ok = False
		if not sessions.is_valid_village(after):
			err(f"attack test: rewritten {target} is not a valid village")
			attack_ok = False
		random.seed(args.seed)
		hits_target = sum(1 for _ in range(50) if sessions.pvp_enemy(tester, 0) == target)
		if hits_target:
			err(f"attack test: shielded {target} was still offered {hits_target} times")
			attack_ok = False

		# ------------------------------------------------------------------------------------------
		# report
		# ------------------------------------------------------------------------------------------
		print(f"Bots: {len(bots)} from {bots_dir}")
		print(f"Server: {pool_line.strip()}  (bots in pool as enemy saves: {len(in_pool)}/{len(bots)})")
		print()
		print("Level histogram (bots per band):")
		bands = defaultdict(list)
		for s in stats:
			lo = 8 if s["level"] <= 10 else ((s["level"] - 1) // 10) * 10 + 1
			bands[lo].append(s["level"])
		for lo in sorted(bands):
			hi = 10 if lo == 8 else lo + 9
			lv = sorted(bands[lo])
			print(f"  {lo:>3}-{hi:<3} {len(lv):>2} {'#' * len(lv):<12} {lv}")
		print()
		print(f"{'pid':<9} {'name':<16} {'lvl':>3} {'land':>4} {'items':>5} {'walls':>5} {'towers':>6} "
			f"{'houses':>6} {'other':>5} {'units':>5} {'pop/cap':>9} {'coins':>8}  strategy")
		for s in sorted(stats, key = lambda s: (s["level"], s["pid"])):
			print(f"{s['pid']:<9} {s['name']:<16} {s['level']:>3} {s['tiles']:>4} {s['items']:>5} {s['walls']:>5} "
				f"{s['towers']:>6} {s['houses']:>6} {s['buildings']:>5} {s['units']:>5} "
				f"{str(s['pop']) + '/' + str(s['cap']):>9} {s['coins']:>8}  {s['strategy']}")
		print()
		print(f"Responses: get_target_info + get_pvp_search_result OK for {len(resp_sizes)} bots, "
			f"payload {min(resp_sizes) // 1024}-{max(resp_sizes) // 1024} KB" if resp_sizes else "Responses: none")
		print(f"Matchmaking (server pvp_enemy, level_range {base_range}, {args.trials} searches per level 8..100):")
		print(f"  hit rate {total_hits}/{total_trials} = {100.0 * total_hits / total_trials:.1f} %, "
			f"inside +-{base_range}: {100.0 * total_in_range / max(1, total_hits):.1f} %, "
			f"retries mean {sum(all_retries) / max(1, len(all_retries)):.1f} max {max(all_retries) if all_retries else 0}")
		print(f"  bots inside +-{base_range} of the player: min {min(candidates.values())} "
			f"(level {min(candidates, key = candidates.get)}), max {max(candidates.values())}")
		print(f"  worst level: {worst[0]} -> {worst[1][0]}/{args.trials} found")
		print("  with every bot of the player's range shielded (search widens):")
		for level, (n_sh, hits, in_r, _, retr) in stress.items():
			print(f"    player L{level:<3} {n_sh:>2} bots shielded -> found {hits}/{max(5, args.trials // 3)}, "
				f"retries mean {sum(retr) / max(1, len(retr)):.0f}")
		print(f"Attack test on {target} (L{bot_levels[target]}): "
			f"{'shield set, log written, resources kept, skipped by search' if attack_ok else 'FAILED'}")
		print()
		if warnings:
			print(f"Warnings ({len(warnings)}):")
			for w in warnings[:50]:
				print(f"  - {w}")
		if errors:
			print(f"ERRORS ({len(errors)}):")
			for e in errors[:200]:
				print(f"  - {e}")
			return 1
		print("All checks passed.")
		return 0
	finally:
		if args.keep_tmp:
			print(f"(temp data dir kept: {tmp})")
		else:
			shutil.rmtree(tmp, ignore_errors = True)


if __name__ == "__main__":
	sys.exit(main())
