#!/usr/bin/env python3
"""
make_bots.py - AI-owned empires for the PvP ("Battle") mode.

The local server is single player, so the PvP matchmaking pool would be empty. This tool builds
believable empires for levels 8-99 and writes one save per bot to villages/enemy_static/<pid>.save.json.
At start-up the server copies them into <data dir>/enemy/ (sessions.copy_static_enemies) and loads
them as SESSION_ENEMY saves.

Everything comes from the real game config (config/main.json + config/patch/*.json, the same files
the server loads) and only items that have both a sprite (assets/buildingsprites/<img_name>.swf) and
a thumbnail (assets/buildingthumbs/<img_name>.jpg) are used.

Deterministic: the same --seed and --count give byte-identical files.

Usage (from src/):
	../venv/bin/python tools/make_bots.py [--count 60] [--seed 1453] [--out villages/enemy_static]
"""

import argparse
import copy
import json
import math
import os
import random
import shutil
import sys
import tempfile

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(SRC_DIR, "villages", "enemy_static")
DEFAULT_COUNT = 60
DEFAULT_SEED = 1453
# Every timestamp in the bot saves is derived from this fixed moment (2025-12-01 00:00 UTC),
# so the output does not depend on when the tool runs.
BASE_TS = 1764547200

MAP_SIZE = 100          # the map is 100x100 cells
TILE = 20               # land squares are 20x20, 5x5 of them, ids row*5 + col + 1
START_TILE = 13         # x 40-59, y 40-59

PVP_MIN_LEVEL = 8       # sessions._PVP_MIN_LEVEL: PvP unlocks at level 8
MAX_BOT_LEVEL = 99      # level 100 needs 2,016,089,205 XP in the config: nobody really reached it

TOWN_HALL = 26          # 4x4; destroying it wins the battle
TOWN_HALL_TIERS = [26, 139, 140, 141]   # only with --upgraded-townhalls

# Bots per level band (8-10, 11-20, ..., 91-99). Denser where most players are.
LEVEL_BANDS = [
	((8, 10), 5), ((11, 20), 10), ((21, 30), 10), ((31, 40), 8), ((41, 50), 8),
	((51, 60), 7), ((61, 70), 3), ((71, 80), 3), ((81, 90), 3), ((91, MAX_BOT_LEVEL), 3),
]

# Base-game upgrade chains (lowest tier first). Checked against the config at run time.
CHAIN = {
	"house":    [1, 2, 3, 4, 194],
	"mill":     [5, 6, 7, 202],
	"farm":     [10, 8, 9, 200, 201],
	"sheep":    [11, 190, 191],
	"cow":      [12, 192, 193],
	"gold":     [13, 14, 15, 203],
	"stone":    [16, 17, 18, 204],
	"lumber":   [77, 78, 79, 205],
	"market":   [23, 188, 189],
	"church":   [24, 212],
	"eagles":   [185, 186, 187],
	"barracks": [38, 39, 40, 136, 390],
	"archery":  [41, 42, 43, 137, 391],
	"stables":  [44, 45, 46, 138, 392],
	"workshop": [48, 49, 50, 51],
	"tower":    [29, 30, 31, 32, 33, 1361],
	"wall":     [34, 35, 36, 195, 196],
	"castle":   [27, 28, 198],
}

# One-off buildings: (id, min bot level, chance). units_limit in the config is respected too.
FEATURES = [
	(389, 7, 0.30),    # Round Table
	(224, 8, 0.40),    # Harbor
	(486, 8, 0.30),    # Graveyard
	(151, 8, 0.20),    # Small Refuge
	(234, 10, 0.50),   # Allies Building
	(387, 11, 0.40),   # Recruitment Prize
	(227, 11, 0.30),   # Training Stables
	(266, 12, 0.40),   # Allies Market
	(218, 13, 0.30),   # Treasure Mine
	(470, 15, 0.15),   # Great Church
	(366, 16, 0.20),   # Odin Statue
	(229, 18, 0.40),   # Temple
	(221, 21, 0.40),   # Academy
	(225, 22, 0.25),   # Sacrifice Altar
	(226, 23, 0.30),   # Nursery
	(299, 25, 0.30),   # Zeppelin Tower
	(223, 28, 0.30),   # Forestry Academy
	(222, 31, 0.30),   # Minery Academy
	(22, 33, 0.60),    # Blacksmith
	(416, 35, 0.30),   # Wizardry Academy
	(25, 39, 0.60),    # University
	(233, 40, 0.40),   # Bakery
	(232, 45, 0.30),   # Restaurant
	(1284, 30, 0.15),  # Unit Warehouse
	(1463, 55, 0.20),  # Time Machine
]
HEALING_SPRING = 197
PROTECTION_DOME = 1358
TOWER_ENHANCER = 1359
ALTAR_OF_HEROES = 150
HEROES_GRAVE = 239
DRAGON_NEST = 1233          # not in the shop (quest reward), allowed explicitly when the bot owns dragons
MONSTER_NEST = 1255
RIDER_ACADEMY = 1345
DRAGON_RIDING = 1346
BIG_CASTLES = [(1231, 20), (469, 32), (1230, 35)]   # Magnificent Castle 5x5, Fortress 6x6, Legendary Castle 5x5
SPECIAL_CASTLES = [(472, 27), (181, 25)]            # Black Castle, Wizard's Castle
EXTRA_ALLOWED = {DRAGON_NEST}

VILLAGERS = [500, 501]
NATURE_TREES = [19, 20, 21]
NATURE_STONE = [69, 70, 71, 72]
NATURE_GOLD = [73, 74, 75]

HERO_IDS = [534, 533, 535, 554, 555, 556, 557]      # Arthur, Warrior Princess, Ranger, Valkyrie, Wallace, Thor, High Elf
MONSTER_IDS = [716, 744, 745, 746, 775, 776, 778, 805, 856, 2042, 641, 642, 630]

# Special units: (first level they show up, level at which the strongest of the kind is allowed)
SPECIAL_GATES = {
	"hero":    (12, 40),
	"draggy":  (14, 80),
	"dragon":  (30, 95),
	"monster": (36, 95),
	"rider":   (62, 99),
}

# Unit subcats: 71 villager, 72 healer/monk/engineer, 81 siege, 89 kamikaze
SUBCAT_VILLAGER = 71
SUBCAT_SUPPORT = 72
SUBCAT_SIEGE = 81
SUBCAT_KAMIKAZE = 89

# Player names: letters, digits and spaces only, 3-16 chars (sessions.check_player_name).
NAMES = [
	("Bozkurt", "Turkey"), ("KaraKartal", "Turkey"), ("Fatih1453", "Turkey"), ("AslanBey", "Turkey"),
	("Deli Osman", "Turkey"), ("Ertugrul Gazi", "Turkey"), ("Kral Mehmet", "Turkey"), ("Selcuklu", "Turkey"),
	("Akinci 06", "Turkey"), ("Yeniceri", "Turkey"), ("Timur Han", "Turkey"), ("Alparslan", "Turkey"),
	("Kaan34", "Turkey"), ("Emre Usta", "Turkey"), ("Mert Pasa", "Turkey"), ("Burak Reis", "Turkey"),
	("Tolga Han", "Turkey"), ("Murat Gazi", "Turkey"), ("Kilic Arslan", "Turkey"), ("Demir Yumruk", "Turkey"),
	("Yildirim", "Turkey"), ("Ates Ejder", "Turkey"), ("Zeynep Sultan", "Turkey"), ("Asena", "Turkey"),
	("Kuzey Kurdu", "Turkey"), ("Gokturk", "Turkey"), ("Oguz Kagan", "Turkey"), ("Simsek35", "Turkey"),
	("Efe Bey", "Turkey"), ("Selin K", "Germany"),
	("DragonSlayer", "United States"), ("xKnightx", "United States"), ("LadyMorgana", "United Kingdom"),
	("IronFist77", "Canada"), ("Valkyrja", "Sweden"), ("El Cid", "Spain"), ("Sir Lancelot", "United Kingdom"),
	("ShadowMage", "Australia"), ("Brutus", "Italy"), ("NightHawk", "United States"), ("DarkPaladin", "Germany"),
	("StormBringer", "Netherlands"), ("Lionheart", "United Kingdom"), ("Ragnar", "Sweden"), ("Maximus", "Italy"),
	("KingArthur99", "United Kingdom"), ("Bloodaxe", "Canada"), ("Frostbite", "Canada"),
	("TheConqueror", "France"), ("WarChief", "Mexico"), ("Excalibur", "Belgium"), ("Spartan300", "Bulgaria"),
	("Odinson", "Sweden"), ("Pixel Knight", "Netherlands"), ("Imperator", "Italy"), ("Kaiser Lukas", "Germany"),
	("Shogun", "Philippines"), ("Lady Rowena", "Australia"), ("Pedro Garcia", "Mexico"), ("Marco Polo", "Italy"),
	("Joana", "Portugal"), ("Mateus BR", "Brazil"), ("Kasia", "Poland"), ("Jan de Vries", "Netherlands"),
	("Nikos", "Greece"), ("Andrei", "Bulgaria"), ("Juan Carlos", "Argentina"), ("Sofia", "Chile"),
	("Chloe", "France"), ("Bjorn", "Sweden"), ("Erik the Red", "Sweden"), ("Wolfgang", "Switzerland"),
	("Pierre", "France"), ("Luca", "Italy"), ("Diego M", "Colombia"), ("Raul", "Spain"), ("Mia", "Germany"),
	("Emma", "Belgium"), ("Hugo", "Spain"), ("Gustav", "Switzerland"), ("Liam", "United States"),
	("Noah", "Canada"), ("Mehdi", "France"), ("Tiago", "Portugal"), ("Ezio", "Italy"), ("Dimitri", "Greece"),
	("Lord Vexar", "United States"), ("Thorgal", "Belgium"), ("Arya", "United Kingdom"), ("Leonidas", "Greece"),
]
# Country -> flag decoration (only countries that have one in the config)
COUNTRY_FLAG = {
	"Argentina": 153, "Australia": 154, "Belgium": 155, "Bulgaria": 156, "Canada": 157, "Switzerland": 159,
	"Chile": 160, "Colombia": 161, "Germany": 162, "Spain": 163, "France": 165, "United Kingdom": 166,
	"Italy": 168, "Mexico": 169, "Netherlands": 170, "Philippines": 171, "Portugal": 172, "Sweden": 173,
	"Turkey": 174, "United States": 175,
}
EMPIRE_NAME_PATTERNS = ["{n} Empire", "Kingdom of {n}", "{n} Realm", "Fortress {n}", "{n} Lands", "Castle {n}"]


# ---------------------------------------------------------------------------------------------------
# Server modules (migration has to be exactly the server's) and the game config
# ---------------------------------------------------------------------------------------------------

def import_server_modules(data_dir):
	"Imports the server modules the way server.py does (cwd = src/, SE_DATA_DIR = a throwaway dir)."
	os.environ["SE_DATA_DIR"] = data_dir
	os.chdir(SRC_DIR)
	if SRC_DIR not in sys.path:
		sys.path.insert(0, SRC_DIR)
	import get_game_config
	import engine
	import version
	return get_game_config, engine, version


def load_raw_config(patch_ignore):
	"""main.json + config/patch/*.json, applied exactly like get_game_config.apply_patches, but without
	the shop rotation / events, which depend on the current date. Mods are ignored on purpose."""
	import jsonpatch
	cfg_dir = os.path.join(SRC_DIR, "config")
	with open(os.path.join(cfg_dir, "main.json"), encoding="utf-8") as f:
		cfg = json.load(f)
	patch_dir = os.path.join(cfg_dir, "patch")
	for name in sorted(os.listdir(patch_dir)):
		if not name.endswith(".json") or name.split(".")[0].lower() in patch_ignore:
			continue
		with open(os.path.join(patch_dir, name), encoding="utf-8") as f:
			jsonpatch.apply_patch(cfg, json.load(f), in_place=True)
	with open(os.path.join(cfg_dir, "shop_rotation.json"), encoding="utf-8") as f:
		rotation = json.load(f)["factions"]
	return cfg, rotation


def as_int(value, default = 0):
	try:
		return int(str(value).strip())
	except (TypeError, ValueError):
		return default


class Catalog:
	"Game items with the few derived facts the generator needs."

	def __init__(self, cfg, rotation, social_items):
		self.items = {}
		for item in cfg["items"]:		# later duplicates win, like get_game_config.remove_duplicate_items
			self.items[as_int(item["id"])] = item
		self.levels = [as_int(l["exp_required"]) for l in cfg["levels"]]
		self.faction_of = {}
		for name, ids in rotation.items():
			for iid in ids:
				self.faction_of[int(iid)] = name
		self.factions = sorted(n for n in rotation if n != "None")
		self.social_ids = {as_int(s["id"]) for s in social_items}
		sprites = set(os.listdir(os.path.join(SRC_DIR, "assets", "buildingsprites")))
		thumbs = set(os.listdir(os.path.join(SRC_DIR, "assets", "buildingthumbs")))
		self._assets = {iid for iid, it in self.items.items()
			if f"{it['img_name']}.swf" in sprites and f"{it['img_name']}.jpg" in thumbs}
		self._build_units()
		self._build_faction_sets()

	# --- item facts ---
	def get(self, iid):
		return self.items.get(int(iid))

	def f(self, iid, key):
		return as_int(self.items[int(iid)][key])

	def size(self, iid):
		return self.f(iid, "width"), self.f(iid, "height")

	def has_assets(self, iid):
		return int(iid) in self._assets

	def buyable(self, iid):
		iid = int(iid)
		if iid in EXTRA_ALLOWED:
			return True
		it = self.items.get(iid)
		return it is not None and (str(it["in_store"]) == "1" or iid in self.faction_of)

	def usable(self, iid, level, need_buyable = True):
		it = self.items.get(int(iid))
		if it is None or not self.has_assets(iid):
			return False
		if need_buyable and not self.buyable(iid):
			return False
		return self.f(iid, "min_level") <= level

	def power(self, iid):
		return self.f(iid, "attack") * self.f(iid, "life")

	def best_tier(self, chain, level, rng, downgrade = 0.0):
		"Highest tier of a base chain the bot can have; with chance `downgrade` one tier lower."
		ok = [i for i in CHAIN[chain] if self.usable(i, level)]
		if not ok:
			return None
		if len(ok) > 1 and rng.random() < downgrade:
			return ok[-2]
		return ok[-1]

	# --- units ---
	def _build_units(self):
		"Trainable units (with the buildings that train them) and special units (heroes, dragons, ...)."
		self.trainers = {}
		for bid, b in self.items.items():
			if b["type"] != "b" or not self.buyable(bid) or not self.has_assets(bid):
				continue
			for t in str(b["trains"]).split(","):
				uid = as_int(t)
				u = self.items.get(uid)
				if not uid or u is None or u["type"] != "u":
					continue
				if u["race"] != "h" or not self.has_assets(uid) or self.f(uid, "attack") <= 0:
					continue
				if self.f(uid, "subcat_functional") in (SUBCAT_VILLAGER, SUBCAT_KAMIKAZE):
					continue
				self.trainers.setdefault(uid, []).append(bid)
		self.unit_min_level = {}
		self.unit_faction = {}
		for uid, bids in self.trainers.items():
			bids.sort(key = lambda b: (self.f(b, "min_level"), b))
			self.unit_min_level[uid] = max(self.f(uid, "min_level"), self.f(bids[0], "min_level"))
			factions = [self.faction_of.get(b, "") for b in bids]
			self.unit_faction[uid] = "" if "" in factions else factions[0]

		self.specials = {k: [] for k in SPECIAL_GATES}
		for uid, u in self.items.items():
			if u["type"] != "u" or uid in self.trainers or u["race"] != "h" or not self.has_assets(uid):
				continue
			name = u["name"]
			if "Boss" in name or "Egg" in name or "Hunter" in name or self.f(uid, "attack") <= 0:
				continue
			if self.power(uid) > 1000000:	# Supreme Bahamut & co.
				continue
			kind = None
			if uid in HERO_IDS:
				kind = "hero"
			elif uid in MONSTER_IDS:
				kind = "monster"
			elif "Dragg" in name:
				kind = "draggy"
			elif "Rider" in name and ("Dragon" in name or "Bahamut" in name):
				kind = "rider"
			elif "Dragon" in name and self.f(uid, "subcat_functional") in (79, 80):
				kind = "dragon"
			if kind:
				self.specials[kind].append(uid)
		for kind in self.specials:
			self.specials[kind].sort(key = lambda i: (self.power(i), i))

	def _build_faction_sets(self):
		"Per shop faction: its houses, mills, fields, towers, walls, decorations."
		self.faction_parts = {}
		for name in self.factions:
			parts = {"house": [], "mill": [], "farm": [], "tower": [], "wall": [], "deco": [], "castle": []}
			for iid, fac in sorted(self.faction_of.items()):
				if fac != name or iid not in self.items or not self.has_assets(iid):
					continue
				it = self.items[iid]
				if it["type"] != "b":
					continue
				sub = self.f(iid, "subcat_functional")
				w, h = self.size(iid)
				if sub == 111:
					parts["house"].append(iid)
				elif sub == 121:
					parts["mill"].append(iid)
				elif sub == 122 and (w, h) == (2, 2):
					parts["farm"].append(iid)
				elif sub == 211 and (w, h) == (1, 1):
					parts["tower"].append(iid)
				elif sub == 221:
					parts["wall"].append(iid)
				elif sub == 231:
					parts["castle"].append(iid)
				elif sub == 411 and w <= 3:
					parts["deco"].append(iid)
			self.faction_parts[name] = parts

	def special_pool(self, kind, level):
		"Special units a bot of this level may own: the weakest ones first, the whole list near the top."
		start, full = SPECIAL_GATES[kind]
		pool = [u for u in self.specials[kind] if self.f(u, "min_level") <= level]
		if level < start or not pool:
			return []
		frac = min(1.0, max(0.0, (level - start) / float(full - start)))
		n = max(1, int(math.ceil(len(pool) * (0.12 + 0.88 * frac))))
		return pool[:n]


# ---------------------------------------------------------------------------------------------------
# Land and placement
# ---------------------------------------------------------------------------------------------------

def land_square(x, y):
	"Same formula as engine.land_square / IsoEngine.getLargeTile."
	return (int(y) // TILE) * 5 + (int(x) // TILE) + 1


def tile_neighbours(t):
	row, col = (t - 1) // 5, (t - 1) % 5
	out = []
	for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
		r, c = row + dr, col + dc
		if 0 <= r < 5 and 0 <= c < 5:
			out.append(r * 5 + c + 1)
	return out


INNER_TILES = {7, 8, 9, 12, 14, 17, 18, 19}


def grow_land(n_tiles, rng):
	"Buys n_tiles adjacent land squares starting from 13; the 3x3 block around it first, like players did."
	owned = [START_TILE]
	while len(owned) < n_tiles:
		frontier = sorted({n for t in owned for n in tile_neighbours(t)} - set(owned))
		inner = [t for t in frontier if t in INNER_TILES]
		owned.append(rng.choice(inner if inner else frontier))
	return owned


class Land:
	"""Occupancy grid. Footprints follow the save format: an item at (x, y) with size w x h covers
	x-w+1 .. x and y-h+1 .. y (checked against the real saves in villages/)."""

	def __init__(self, tiles):
		self.tiles = set(tiles)
		n = MAP_SIZE
		self.own = bytearray(n * n)
		for y in range(n):
			for x in range(n):
				if land_square(x, y) in self.tiles:
					self.own[y * n + x] = 1
		self.occ = [None] * (n * n)		# tag of the item occupying the cell
		self.zone = bytearray(n * n)	# 0 open land, 1 inside the keep walls, 2 kept clear (gates)
		self.owned_cells = [(x, y) for y in range(n) for x in range(n) if self.own[y * n + x]]

	def inside(self, x, y):
		return 0 <= x < MAP_SIZE and 0 <= y < MAP_SIZE

	def cell_free(self, x, y, zone = 0):
		if not self.inside(x, y):
			return False
		i = y * MAP_SIZE + x
		return self.own[i] and self.occ[i] is None and self.zone[i] == zone

	def fits(self, x0, y0, w, h, zone = 0, margin = 1, group = None):
		"Top-left (x0, y0). The margin ring may only touch items of the same group (or units)."
		if x0 < 0 or y0 < 0 or x0 + w > MAP_SIZE or y0 + h > MAP_SIZE:
			return False
		n = MAP_SIZE
		for y in range(y0, y0 + h):
			row = y * n
			for x in range(x0, x0 + w):
				i = row + x
				if not self.own[i] or self.occ[i] is not None or self.zone[i] != zone:
					return False
		if margin:
			for y in range(max(0, y0 - margin), min(n, y0 + h + margin)):
				row = y * n
				for x in range(max(0, x0 - margin), min(n, x0 + w + margin)):
					if y0 <= y < y0 + h and x0 <= x < x0 + w:
						continue
					tag = self.occ[row + x]
					if tag is not None and tag != "unit" and (group is None or tag != group):
						return False
		return True

	def mark(self, x0, y0, w, h, tag):
		for y in range(y0, y0 + h):
			for x in range(x0, x0 + w):
				self.occ[y * MAP_SIZE + x] = tag

	def sorted_cells(self, sx, sy, rng, zone = 0, jitter = 1.5):
		"Owned cells of a zone, nearest to (sx, sy) first, with a little noise so rows are not too regular."
		cells = [(x, y) for (x, y) in self.owned_cells if self.zone[y * MAP_SIZE + x] == zone]
		keyed = [(math.hypot(x - sx, y - sy) + rng.random() * jitter, x, y) for (x, y) in cells]
		keyed.sort()
		return [(x, y) for (_, x, y) in keyed]


class Builder:
	"Places the items of one bot on its land and keeps the map item list."

	def __init__(self, cat, engine, land, rng, level):
		self.cat = cat
		self.engine = engine
		self.land = land
		self.rng = rng
		self.level = level
		self.map = {"items": []}
		self.count = {}		# item id -> how many placed (for units_limit)
		self.skipped = []

	def _limit_ok(self, iid):
		limit = self.cat.f(iid, "units_limit")
		return limit <= 0 or self.count.get(iid, 0) < limit

	def _add(self, iid, x0, y0, w, h, tag, orientation = 0):
		self.land.mark(x0, y0, w, h, tag)
		# engine.map_add_item is how the server itself adds items (it also sets the "si" worker list)
		self.engine.map_add_item(self.map, int(iid), x0 + w - 1, y0 + h - 1, orientation, BASE_TS)
		self.count[iid] = self.count.get(iid, 0) + 1

	def place_at(self, iid, x0, y0, tag, zone = 0, margin = 0):
		w, h = self.cat.size(iid)
		if not self._limit_ok(iid) or not self.land.fits(x0, y0, w, h, zone, margin, tag):
			return False
		self._add(iid, x0, y0, w, h, tag)
		return True

	def place_near(self, iid, cells, tag, zone = 0, margin = 1, orient = False):
		"First spot in `cells` (already sorted by preference) where the item fits."
		if iid is None or not self._limit_ok(iid):
			return None
		w, h = self.cat.size(iid)
		ox, oy = w // 2, h // 2
		for (cx, cy) in cells:
			x0, y0 = cx - ox, cy - oy
			if self.land.fits(x0, y0, w, h, zone, margin, tag):
				o = 1 if (orient and w == h and self.rng.random() < 0.15) else 0
				self._add(iid, x0, y0, w, h, tag, o)
				return (x0, y0)
		return None

	def place_unit(self, uid, cells, zone = 0):
		for (x, y) in cells:
			if self.land.cell_free(x, y, zone):
				self.land.occ[y * MAP_SIZE + x] = "unit"
				o = 1 if self.rng.random() < 0.05 else 0
				self.engine.map_add_item(self.map, int(uid), x, y, o, BASE_TS)
				return True
		return False


# ---------------------------------------------------------------------------------------------------
# One bot
# ---------------------------------------------------------------------------------------------------

def unit_power_cap(level):
	"Strongest trainable unit (attack x life) a bot of this level fields. L8 ~1.5k, L30 ~10k, L50 ~46k, L70 ~235k."
	return 1500.0 * (1.085 ** (level - PVP_MIN_LEVEL))


def weighted_sample(rng, items, weights, k):
	items, weights = list(items), list(weights)
	out = []
	while items and len(out) < k:
		total = sum(weights)
		r = rng.random() * total
		acc = 0.0
		for i, w in enumerate(weights):
			acc += w
			if r <= acc:
				break
		out.append(items.pop(i))
		weights.pop(i)
	return out


def plan_army(cat, level, themes, rng):
	"Returns (specials, roster) as lists of (unit_id, count)."
	# population the army uses: L8 ~26, L20 ~56, L40 ~111, L60 ~171, L99 ~268
	pop_budget = int((6 + 2.5 * level + 0.5 * max(0, level - 30)) * rng.uniform(0.85, 1.15))

	specials = []
	def pick_special(kind, n):
		pool = cat.special_pool(kind, level)
		if not pool or n <= 0:
			return
		# prefer the stronger end of what is allowed
		weights = [0.3 + i for i in range(len(pool))]
		for uid in weighted_sample(rng, pool, weights, n):
			specials.append((uid, 1))

	n_hero = 0
	if level >= 45:
		n_hero = rng.randint(2, 3)
	elif level >= 25:
		n_hero = rng.randint(1, 2)
	elif level >= 12:
		n_hero = 1 if rng.random() < 0.6 else 0
	n_draggy = 0 if level < 14 else rng.randint(0, 1) if level < 25 else rng.randint(1, 2) if level < 50 else rng.randint(1, 3)
	n_dragon = 0 if level < 30 else 1 if level < 45 else rng.randint(1, 2) if level < 60 else rng.randint(2, 3) if level < 80 else rng.randint(3, 5)
	n_monster = 0 if level < 36 else (1 if rng.random() < 0.5 else 0) if level < 60 else rng.randint(1, 2)
	n_rider = 0 if level < 62 else rng.randint(0, 1) if level < 80 else rng.randint(1, 2)
	pick_special("hero", n_hero)
	pick_special("draggy", n_draggy)
	pick_special("dragon", n_dragon)
	pick_special("monster", n_monster)
	pick_special("rider", n_rider)

	pop_left = pop_budget - sum(cat.f(u, "population") * c for u, c in specials)

	cap = unit_power_cap(level)
	cands = [u for u in sorted(cat.trainers)
		if cat.unit_min_level[u] <= level and cat.power(u) <= cap]
	weights = []
	for u in cands:
		w = (cat.power(u) / cap) ** 0.6 + 0.1
		fac = cat.unit_faction[u]
		if fac and fac in themes:
			w *= 4.0
		elif fac:
			w *= 0.15 if level < 30 else 0.3
		sub = cat.f(u, "subcat_functional")
		if sub == SUBCAT_SUPPORT:
			w *= 0.3
		elif sub == SUBCAT_SIEGE:
			w *= 0.6
		weights.append(w)
	k = max(3, min(9, 3 + level // 15 + rng.randint(-1, 1)))
	roster_ids = weighted_sample(rng, cands, weights, k)
	# at least one ranged unit (archers, mages, siege) if the bot can have one
	if roster_ids and not any(cat.f(u, "attack_range") >= 5 for u in roster_ids):
		ranged = [u for u in cands if cat.f(u, "attack_range") >= 5 and u not in roster_ids]
		if ranged:
			roster_ids[-1] = weighted_sample(rng, ranged, [weights[cands.index(u)] for u in ranged], 1)[0]

	shares = [rng.uniform(0.6, 1.4) for _ in roster_ids]
	total = sum(shares) or 1.0
	roster = []
	for u, s in zip(roster_ids, shares):
		pop = max(1, cat.f(u, "population"))
		n = max(2, int(round(max(0, pop_left) * s / total / pop)))
		roster.append((u, n))

	# keep the battlefield sane for the client: at most ~120 units
	max_units = 120 - sum(c for _, c in specials)
	total_units = sum(c for _, c in roster)
	if total_units > max_units:
		scale = max_units / float(total_units)
		roster = [(u, max(1, int(c * scale))) for u, c in roster]
	return specials, roster


def make_bot(cat, engine, version, initial, avatars, pid, level, name, country, rng, args):
	# --- land ---
	# owned land squares: L8 1-2, L20 2-3, L40 3-5, L60 5-7, L99 8-10 (Arthur's level 53 village has 2)
	n_tiles = 1 + int((level - 4) / 11) + rng.choice([-1, 0, 0, 1])
	n_tiles = max(1 + (level >= 18) + (level >= 32), min(12, n_tiles))
	tiles = grow_land(n_tiles, rng)
	land = Land(tiles)
	b = Builder(cat, engine, land, rng, level)

	# --- themes (shop factions) ---
	if level < 15:
		n_themes = 1 if rng.random() < 0.3 else 0
	elif level < 40:
		n_themes = rng.choice([0, 1, 1, 1, 1, 2])
	else:
		n_themes = rng.choice([1, 2])
	themes = rng.sample(cat.factions, n_themes) if n_themes else []

	specials, roster = plan_army(cat, level, themes, rng)
	n_villagers = rng.randint(2, 4 + level // 25)
	army_pop = sum(cat.f(u, "population") * c for u, c in specials + roster) + n_villagers

	# --- centre: middle of the owned land ---
	centers = [(((t - 1) % 5) * TILE + TILE // 2, ((t - 1) // 5) * TILE + TILE // 2) for t in tiles]
	cx = int(round(sum(c[0] for c in centers) / len(centers)))
	cy = int(round(sum(c[1] for c in centers) / len(centers)))

	# --- keep: Town Hall inside a ring of walls with towers ---
	# free rows between Town Hall and keep wall: 3 at L8, up to 7 at L50+
	d = (3 if level < 14 else 4) + min(3, max(0, (level - 14) // 12))
	if n_tiles == 1:
		d = min(d, 4)

	def keep_rect(cx, cy, d):
		x0, y0 = cx - 2 - d, cy - 2 - d
		return x0, y0, x0 + 3 + 2 * d + 1, y0 + 3 + 2 * d + 1		# inclusive ring corners

	def ring_ok(cx, cy, d):
		x0, y0, x1, y1 = keep_rect(cx, cy, d)
		for x in range(x0, x1 + 1):
			for y in range(y0, y1 + 1):
				if not land.inside(x, y) or not land.own[y * MAP_SIZE + x]:
					return False
		return True

	while d > 2 and not ring_ok(cx, cy, d):
		d -= 1
	if not ring_ok(cx, cy, d):
		cx, cy, d = 50, 50, 3
	kx0, ky0, kx1, ky1 = keep_rect(cx, cy, d)
	for y in range(ky0 + 1, ky1):
		for x in range(kx0 + 1, kx1):
			land.zone[y * MAP_SIZE + x] = 1
	keep_half = (kx1 - kx0) // 2

	wall_id = cat.best_tier("wall", level, rng, 0.25)
	tower_id = cat.best_tier("tower", level, rng, 0.3)
	theme_walls = [w for t in themes for w in cat.faction_parts[t]["wall"] if cat.usable(w, level)]
	theme_towers = [w for t in themes for w in cat.faction_parts[t]["tower"] if cat.usable(w, level)]
	if theme_walls and level >= 30 and rng.random() < 0.5:
		wall_id = rng.choice(theme_walls)
	alt_tower = cat.best_tier("tower", level, rng, 1.0)
	def pick_tower():
		r = rng.random()
		if theme_towers and level >= 25 and r < 0.35:
			return rng.choice(theme_towers)
		if r < 0.55:
			return alt_tower
		return tower_id

	th_id = TOWN_HALL
	if args.upgraded_townhalls:
		th_id = [t for t in TOWN_HALL_TIERS if cat.usable(t, level, need_buyable = False)][-1]
	if not b.place_at(th_id, cx - 2, cy - 2, "th", zone = 1):
		raise RuntimeError(f"{pid}: Town Hall does not fit")

	tower_budget = max(4, 3 + level // 3 + rng.randint(-1, 2))

	def perimeter(x0, y0, x1, y1):
		cells = [(x, y0) for x in range(x0, x1 + 1)]
		cells += [(x1, y) for y in range(y0 + 1, y1 + 1)]
		cells += [(x, y1) for x in range(x1 - 1, x0 - 1, -1)]
		cells += [(x0, y) for y in range(y1 - 1, y0, -1)]
		return cells

	def build_ring(cells, corners, n_towers, gates):
		"Walls on `cells` (perimeter order); `gates` lists of cells left open; towers spread evenly."
		gate_cells = {c for g in gates for c in g}
		for (x, y) in gate_cells:
			land.zone[y * MAP_SIZE + x] = 2
		usable = [c for c in cells if c not in gate_cells]
		towers = set(c for c in corners if c in usable)
		extra = max(0, n_towers - len(towers))
		if extra and usable:
			step = len(usable) / float(extra + 1)
			for k in range(1, extra + 1):
				towers.add(usable[int(k * step) % len(usable)])
		towers = set(list(sorted(towers))[:n_towers]) if len(towers) > n_towers else towers
		walls = 0
		placed_towers = 0
		for (x, y) in usable:
			if (x, y) in towers and b.place_at(pick_tower(), x, y, "wall"):
				placed_towers += 1
			elif b.place_at(wall_id, x, y, "wall"):
				walls += 1
		return walls, placed_towers

	ring = perimeter(kx0, ky0, kx1, ky1)
	side = rng.randint(0, 3)
	mid_x, mid_y = (kx0 + kx1) // 2, (ky0 + ky1) // 2
	gate = [[(mid_x, ky0), (mid_x + 1, ky0)], [(kx1, mid_y), (kx1, mid_y + 1)],
		[(mid_x, ky1), (mid_x + 1, ky1)], [(kx0, mid_y), (kx0, mid_y + 1)]][side]
	outside_dir = [(0, -1), (1, 0), (0, 1), (-1, 0)][side]
	gate_path = [(x + outside_dir[0], y + outside_dir[1]) for (x, y) in gate]
	for (x, y) in gate_path:
		if land.cell_free(x, y):
			land.zone[y * MAP_SIZE + x] = 2
	n_ring_towers = min(tower_budget, max(4, len(ring) // 6))
	_, used = build_ring(ring, [(kx0, ky0), (kx1, ky0), (kx1, ky1), (kx0, ky1)], n_ring_towers, [gate])
	tower_budget -= used

	keep_cells = land.sorted_cells(cx, cy, rng, zone = 1)

	# --- castle: inside the keep if it fits, otherwise next to it ---
	castle = None
	if level >= 10 and rng.random() < min(0.9, 0.3 + level / 80.0):
		r = rng.random()
		bigs = [c for c, ml in BIG_CASTLES if ml <= level and cat.usable(c, level)]
		specs = [c for c, ml in SPECIAL_CASTLES if ml <= level and cat.usable(c, level)]
		theme_castles = [c for t in themes for c in cat.faction_parts[t]["castle"] if cat.usable(c, level)]
		if theme_castles and r < 0.25:
			castle = rng.choice(theme_castles)
		elif bigs and r < 0.45:
			castle = rng.choice(bigs)
		elif specs and r < 0.55:
			castle = rng.choice(specs)
		else:
			castle = cat.best_tier("castle", level, rng, 0.3)
	inner_extras = []
	if castle:
		inner_extras.append(castle)
	if level >= 26 and rng.random() < 0.5 and cat.usable(HEALING_SPRING, level):
		inner_extras.append(HEALING_SPRING)
	if level >= 50 and rng.random() < 0.3 and cat.usable(PROTECTION_DOME, level):
		inner_extras.append(PROTECTION_DOME)
	if level >= 55 and rng.random() < 0.2 and cat.usable(TOWER_ENHANCER, level):
		inner_extras.append(TOWER_ENHANCER)
	deferred = []
	for iid in inner_extras:
		if not b.place_near(iid, keep_cells, "bld", zone = 1, margin = 1):
			deferred.append(iid)

	# --- outer wall for big empires ---
	if level >= 38 and n_tiles >= 3:
		d2 = d + 7 + rng.randint(0, 3)
		ox0, oy0, ox1, oy1 = keep_rect(cx, cy, d2)
		cells = perimeter(ox0, oy0, ox1, oy1)
		runs, cur = [], []
		for (x, y) in cells:
			if land.cell_free(x, y):
				cur.append((x, y))
			else:
				if cur:
					runs.append(cur)
				cur = []
		if cur:
			runs.append(cur)
		if len(runs) > 1 and cells and runs[0][0] == cells[0] and runs[-1][-1] == cells[-1]:
			runs[0] = runs.pop() + runs[0]		# the perimeter is a loop
		runs = [r for r in runs if len(r) >= 5]
		if sum(len(r) for r in runs) < 0.6 * len(cells):
			runs = []		# the land is too ragged for a second wall: a few stray wall pieces would look odd
		outer_towers = min(tower_budget // 2 + 2, sum(len(r) for r in runs) // 8)
		for r in runs:
			gates = []
			if len(r) >= 20:
				m = len(r) // 2
				gates.append(r[m:m + 2])
			share = int(round(outer_towers * len(r) / float(max(1, sum(len(q) for q in runs)))))
			_, used = build_ring(r, [], share, gates)
			tower_budget -= used

	# --- districts around the keep ---
	total_cells = len(land.owned_cells)
	reach = keep_half + 4 + max(0.0, 0.25 * (math.sqrt(total_cells) - TILE))
	a0 = rng.uniform(0, 2 * math.pi)
	seeds = {}
	for k, name_ in enumerate(["military", "village", "farms", "industry"]):
		a = a0 + k * math.pi / 2 + rng.uniform(-0.3, 0.3)
		seeds[name_] = (cx + reach * math.cos(a), cy + reach * math.sin(a))
	district_cells = {k: land.sorted_cells(sx, sy, rng) for k, (sx, sy) in seeds.items()}
	near_keep = land.sorted_cells(cx, cy, rng)

	def place(iid, district, tag = "bld", margin = 1, orient = False):
		"In its district, else anywhere near the keep; with a free row around it if possible."
		if iid is None or not b._limit_ok(iid):
			return False
		for mg in sorted({margin, 0}, reverse = True):
			for cells in (district_cells[district], near_keep):
				if b.place_near(iid, cells, tag, margin = mg, orient = orient):
					return True
		b.skipped.append(iid)
		return False

	def tier(chain, downgrade = 0.3):
		"Best tier of a chain that still has room (upgraded mills/mines are limited to one per map)."
		ok = [i for i in CHAIN[chain] if cat.usable(i, level) and b._limit_ok(i)]
		if not ok:
			return None
		if len(ok) > 1 and rng.random() < downgrade:
			return ok[-2]
		return ok[-1]

	# Order = priority when land is tight: what a player builds first comes first.
	# 1. base training buildings
	for chain, ml in (("barracks", 1), ("archery", 3), ("stables", 5), ("workshop", 7)):
		if level >= ml:
			place(tier(chain, 0.2), "military")

	# 2. houses: enough population for the army
	house_best = cat.best_tier("house", level, rng)
	house_old = cat.best_tier("house", level, rng, 1.0)
	theme_houses = [h for t in themes for h in cat.faction_parts[t]["house"] if cat.usable(h, level)]
	capacity = cat.f(th_id, "population")
	if level >= 20 and rng.random() < 0.35 and cat.usable(230, level) and place(230, "village"):	# Baths
		capacity += cat.f(230, "population")
	if level >= 42 and rng.random() < 0.5 and cat.usable(228, level):	# Noble Mansion
		for _ in range(rng.randint(1, 2)):
			if place(228, "village", "house"):
				capacity += cat.f(228, "population")
	if level >= 35 and rng.random() < 0.3 and cat.usable(231, level) and place(231, "village", "house"):	# Tavern
		capacity += cat.f(231, "population")
	extra_houses = rng.randint(0, 3)
	tries = 0
	while (capacity < army_pop or extra_houses > 0) and tries < 120:
		tries += 1
		if capacity >= army_pop:
			extra_houses -= 1
		r = rng.random()
		hid = rng.choice(theme_houses) if (theme_houses and level >= 12 and r < 0.15) else (house_old if r < 0.4 else house_best)
		if place(hid, "village", "house", orient = True):
			capacity += cat.f(hid, "population")
		else:
			break

	# 3. food and gold: fields, a mill, the mines
	n_farms = 2 + level // 7 + rng.randint(0, 2)
	farm_types = [f for f in CHAIN["farm"] if cat.usable(f, level)][-2:]
	theme_farms = [f for t in themes for f in cat.faction_parts[t]["farm"] if cat.usable(f, level)]
	for _ in range(n_farms):
		fid = rng.choice(theme_farms) if (theme_farms and rng.random() < 0.3) else rng.choice(farm_types)
		place(fid, "farms", "farm")
	theme_mills = [m for t in themes for m in cat.faction_parts[t]["mill"] if cat.usable(m, level)]
	for _ in range(1 + level // 30):
		theme_room = [t for t in theme_mills if b._limit_ok(t)]
		mid = rng.choice(theme_room) if (theme_room and rng.random() < 0.4) else tier("mill")
		place(mid, "farms")
	for chain in ("gold", "stone", "lumber"):
		for _ in range(2 if level >= 45 else 1):
			place(tier(chain), "industry")
	if level >= 5:
		place(tier("market"), "village")

	# 4. the buildings that train this army (faction barracks, castles' units, ...)
	for uid, _ in roster:
		trainer = next((t for t in cat.trainers[uid] if cat.usable(t, level)), None)
		if trainer and b.count.get(trainer, 0) == 0:
			place(trainer, "military")

	# 5. the rest of the village
	for chain, ml in (("sheep", 2), ("cow", 5)):
		if level >= ml:
			for _ in range(2 if level >= 40 else 1):
				place(tier(chain), "farms")
	if level >= 19:
		place(tier("church", 0.4), "village")
	if level >= 7 and rng.random() < 0.5:
		place(tier("eagles"), "village")
	have_heroes = any(u in HERO_IDS for u, _ in specials)
	have_dragons = any(u in cat.specials["dragon"] or u in cat.specials["draggy"] for u, _ in specials)
	if have_heroes and cat.usable(ALTAR_OF_HEROES, level) and rng.random() < 0.8:
		place(ALTAR_OF_HEROES, "military")
	if have_heroes and cat.usable(HEROES_GRAVE, level) and rng.random() < 0.4:
		place(HEROES_GRAVE, "military")
	if have_dragons and cat.usable(DRAGON_NEST, level) and rng.random() < 0.8:
		place(DRAGON_NEST, "military")
	if any(u in cat.specials["monster"] for u, _ in specials) and cat.usable(MONSTER_NEST, level):
		place(MONSTER_NEST, "military")
	if any(u in cat.specials["rider"] for u, _ in specials):
		for iid in (RIDER_ACADEMY, DRAGON_RIDING):
			if cat.usable(iid, level) and rng.random() < 0.6:
				place(iid, "military")

	for iid in deferred:		# castle / spring that did not fit inside the keep
		place(iid, "military")

	# one-off buildings
	districts = ["village", "industry", "military", "farms"]
	for iid, ml, chance in FEATURES:
		if level >= ml and cat.usable(iid, level) and rng.random() < chance:
			place(iid, rng.choice(districts))

	# remaining towers: some guard the Town Hall from inside the keep, the rest stand among the districts
	for k in range(max(0, tower_budget)):
		tid = pick_tower()
		if k % 4 == 0 and b.place_near(tid, keep_cells[len(keep_cells) // 3:], "tower", zone = 1, margin = 1):
			continue
		place(tid, rng.choice(districts), "tower", margin = 0)

	# decorations: a small palette repeated, flags of the country, some theme pieces
	base_decos = [i for i, it in sorted(cat.items.items())
		if it["type"] == "b" and as_int(it["category_id"]) == 4 and i not in cat.faction_of
		and cat.f(i, "subcat_functional") == 411 and cat.usable(i, level) and max(cat.size(i)) <= 2]
	cheap = [i for i in base_decos if cat.get(i)["cost_type"] != "c"]
	palette = rng.sample(cheap, min(len(cheap), rng.randint(2, 4)))
	pricey = [i for i in base_decos if cat.get(i)["cost_type"] == "c" and i not in COUNTRY_FLAG.values()]
	if pricey and level >= 15:
		palette += rng.sample(pricey, min(len(pricey), rng.randint(0, 2)))
	theme_decos = [dd for t in themes for dd in cat.faction_parts[t]["deco"] if cat.usable(dd, level)]
	n_deco = 8 + int(0.7 * level) + rng.randint(-3, 3)
	flag = COUNTRY_FLAG.get(country)
	if flag and cat.usable(flag, level):
		for _ in range(rng.randint(1, 2)):
			b.place_near(flag, keep_cells, "deco", zone = 1, margin = 0) or place(flag, "village", "deco", margin = 0)
	for k in range(n_deco):
		if theme_decos and rng.random() < 0.2:
			did = rng.choice(theme_decos)
		elif palette:
			did = rng.choice(palette)
		else:
			break
		if k < 3 and max(cat.size(did)) == 1 and b.place_near(did, keep_cells, "deco", zone = 1, margin = 0):
			continue
		place(did, rng.choice(["village", "village", "farms", "military"]), "deco", margin = 0)

	# --- army: trimmed to the population the houses really give ---
	unit_list = [u for u, c in specials for _ in range(c)]
	roster_units = [u for u, c in roster for _ in range(c)]
	rng.shuffle(roster_units)
	unit_list += roster_units
	pop_room = capacity - n_villagers
	kept = []
	for u in unit_list:
		p = cat.f(u, "population")
		if p <= pop_room:
			kept.append(u)
			pop_room -= p
	n_inside = int(len(kept) * rng.uniform(0.25, 0.4))
	n_special = sum(c for _, c in specials)
	inside = kept[:max(n_special, n_inside)]		# heroes and dragons guard the Town Hall
	outside = kept[len(inside):]
	placed_units = 0
	for u in inside:
		if b.place_unit(u, keep_cells, zone = 1) or b.place_unit(u, near_keep):
			placed_units += 1
	# outside: squads in front of the gate, by the barracks, and around the walls
	gx, gy = gate_path[0]
	squad_anchors = [(gx + outside_dir[0] * 2, gy + outside_dir[1] * 2), seeds["military"]]
	for _ in range(2):
		a = rng.uniform(0, 2 * math.pi)
		squad_anchors.append((cx + (keep_half + 2) * math.cos(a), cy + (keep_half + 2) * math.sin(a)))
	squad_cells = [land.sorted_cells(sx, sy, rng, jitter = 3.0) for (sx, sy) in squad_anchors]
	for k, u in enumerate(outside):
		if b.place_unit(u, squad_cells[k % len(squad_cells)]):
			placed_units += 1
	for k in range(n_villagers):
		if b.place_unit(VILLAGERS[k % 2], district_cells["farms" if k % 2 else "village"]):
			placed_units += 1

	# --- nature: trees, stone and gold grow on the land around the empire (never on owned land) ---
	rects = [(((t - 1) % 5) * TILE, ((t - 1) // 5) * TILE) for t in tiles]
	ring_out = []
	for y in range(MAP_SIZE):
		for x in range(MAP_SIZE):
			if land.own[y * MAP_SIZE + x]:
				continue
			# Chebyshev distance to the nearest owned land square
			dist = min(max(max(tx - x, 0, x - (tx + TILE - 1)), max(ty - y, 0, y - (ty + TILE - 1))) for (tx, ty) in rects)
			if 1 <= dist <= 9:
				ring_out.append((x, y))
	rng.shuffle(ring_out)
	n_nature = 25 + 6 * n_tiles + rng.randint(0, 15)
	natures = 0
	for (x, y) in ring_out:
		if natures >= n_nature:
			break
		r = rng.random()
		nid = rng.choice(NATURE_TREES if r < 0.7 else NATURE_STONE if r < 0.85 else NATURE_GOLD)
		i = y * MAP_SIZE + x
		if land.occ[i] is None and cat.has_assets(nid):
			land.occ[i] = "nature"
			engine.map_add_item(b.map, nid, x, y, 0, BASE_TS)
			natures += 1

	# --- the save ---
	lv = cat.levels
	lo = lv[level - 1]
	hi = lv[level] if level < len(lv) else lo + 1000000
	hi = min(hi, lo + 1500000)
	xp = lo + rng.randint(0, max(0, int((hi - lo) * 0.9) - 1))

	save = {"playerInfo": copy.deepcopy(initial["playerInfo"]), "maps": [copy.deepcopy(initial["maps"][0])],
		"privateState": copy.deepcopy(initial["privateState"])}
	won = int(level * rng.uniform(0.8, 4.0))
	lost = int(won * rng.uniform(0.15, 0.6))
	honor = won * 15 + int(lost * rng.uniform(0, 25)) + int(level * rng.uniform(5, 25))
	pi = save["playerInfo"]
	pi.update({
		"pid": pid,
		"name": name,
		"pic": args.avatar_base + avatars[rng.randrange(len(avatars))],
		"cash": rng.randint(5, 40 + 2 * level),
		"completed_tutorial": 1,
		"default_map": 0,
		"map_names": [rng.choice(EMPIRE_NAME_PATTERNS).format(n = name)],
		"map_sizes": [0],
		"last_logged_in": BASE_TS - rng.randint(0, 20) * 86400 - rng.randint(0, 86399),
		"country": country,
		"attacks_won": won,
		"attacks_lost": lost,
		"honor_points": honor,
	})
	m = save["maps"][0]
	m.update({
		"id": 0,
		"expansions": list(tiles),
		"timestamp": BASE_TS,
		"coins": int(55 * level ** 2 * rng.uniform(0.6, 1.5)) + 500,
		"xp": xp,
		"level": level,
		"stone": int(45 * level ** 2 * rng.uniform(0.5, 1.5)) + 250,
		"wood": int(70 * level ** 2 * rng.uniform(0.5, 1.5)) + 800,
		"food": int(70 * level ** 2 * rng.uniform(0.5, 1.5)) + 700,
		"race": "h",
		"items": b.map["items"],
	})
	ps = save["privateState"]
	ps.update({
		"strategy": rng.choice([7, 8, 9, 10]),	# Mid Aggressive / Defensive / Mid Defensive / Aggressive
		"shieldEndTime": 0,
		"shieldCooldown": 0,
		"purchasedShields": [],
		"attacksWon": won,
		"attacksLost": lost,
		"PVPattacksReceived": {},
	})

	# the server's own migration (adds the troll empire, bought units, goals, ...), then pin its timestamps
	version.migrate_loaded_save(save)
	for mm in save["maps"]:
		mm["timestamp"] = BASE_TS
		for it in mm["items"]:
			it[4] = BASE_TS
	check = copy.deepcopy(save)
	version.migrate_loaded_save(check)
	if json.dumps(check, sort_keys = True) != json.dumps(save, sort_keys = True):
		raise RuntimeError(f"{pid}: migration is not idempotent")

	summary = {
		"pid": pid, "name": name, "level": level, "tiles": len(tiles), "themes": themes,
		"items": len(m["items"]), "units": placed_units, "natures": natures,
		"skipped": [cat.get(i)["name"] for i in b.skipped],
		"specials": [cat.get(u)["name"] for u, _ in specials],
		"roster": [(cat.get(u)["name"], c) for u, c in roster],
	}
	return save, summary


# ---------------------------------------------------------------------------------------------------

def bot_levels(count, rng):
	"Spreads `count` levels over the bands (largest remainder), evenly inside each band."
	total_w = sum(n for _, n in LEVEL_BANDS)
	raw = [count * n / float(total_w) for _, n in LEVEL_BANDS]
	alloc = [int(r) for r in raw]
	order = sorted(range(len(raw)), key = lambda i: (-(raw[i] - alloc[i]), i))
	for i in order[:count - sum(alloc)]:
		alloc[i] += 1
	levels = []
	for ((lo, hi), _), n in zip(LEVEL_BANDS, alloc):
		for k in range(n):
			pos = lo + (k + 0.5) * (hi - lo + 1) / float(n) - 0.5
			lvl = int(round(pos + rng.uniform(-0.8, 0.8)))
			levels.append(max(lo, min(hi, lvl)))
	if levels:
		levels[0] = PVP_MIN_LEVEL	# someone to fight right after PvP unlocks
	return sorted(levels)


def default_avatar_base():
	try:
		with open(os.path.join(SRC_DIR, "server_config.json"), encoding="utf-8") as f:
			srv = json.load(f)["server"]
		return f"http://{srv['ip']}:{srv['port']}/"
	except (OSError, KeyError, ValueError):
		return "http://127.0.0.1:5050/"


def main():
	ap = argparse.ArgumentParser(description = "Generate PvP bot empires (villages/enemy_static/<pid>.save.json).")
	ap.add_argument("--count", type = int, default = DEFAULT_COUNT, help = "number of bots (default 60)")
	ap.add_argument("--seed", type = int, default = DEFAULT_SEED, help = "random seed (default 1453)")
	ap.add_argument("--out", default = DEFAULT_OUT, help = "output directory (default villages/enemy_static)")
	ap.add_argument("--avatar-base", default = None,
		help = "URL prefix of avatar pictures, like avatars.py builds it (default http://<server ip>:<port>/ from server_config.json)")
	ap.add_argument("--upgraded-townhalls", action = "store_true",
		help = "use Town Hall II-IV by level instead of Town Hall I (id 26) everywhere")
	ap.add_argument("--quiet", action = "store_true")
	args = ap.parse_args()
	out_dir = os.path.abspath(args.out)
	if args.avatar_base is None:
		args.avatar_base = default_avatar_base()
	if args.count < 1 or args.count > 999:
		ap.error("--count must be 1..999")

	tmp = tempfile.mkdtemp(prefix = "se-makebots-")
	try:
		ggc, engine, version = import_server_modules(tmp)
		cfg, rotation = load_raw_config(ggc.patch_ignore)
		cat = Catalog(cfg, rotation, ggc.get_game_config()["social_items"])
		with open(os.path.join(SRC_DIR, "villages", "initial.json"), encoding="utf-8") as f:
			initial = json.load(f)
		with open(os.path.join(SRC_DIR, "config", "avatars.json"), encoding="utf-8") as f:
			avatars = sorted(json.load(f).keys())

		rng = random.Random(args.seed)
		levels = bot_levels(args.count, rng)
		names = list(NAMES)
		rng.shuffle(names)
		while len(names) < args.count:	# more bots than names: numbered variants
			base, country = NAMES[len(names) % len(NAMES)]
			names.append((f"{base[:12]} {len(names)}", country))

		os.makedirs(out_dir, exist_ok = True)
		for old in os.listdir(out_dir):		# drop stale bots from a previous run with a larger --count
			if old.startswith("bot_") and old.endswith(".save.json"):
				os.remove(os.path.join(out_dir, old))

		summaries = []
		for idx, level in enumerate(levels):
			pid = f"bot_{idx + 1:04d}"
			name, country = names[idx]
			bot_rng = random.Random(args.seed * 1000003 + idx)
			save, summary = make_bot(cat, engine, version, initial, avatars, pid, level, name, country, bot_rng, args)
			with open(os.path.join(out_dir, f"{pid}.save.json"), "w", encoding="utf-8") as f:
				json.dump(save, f, indent = "\t")
			summaries.append(summary)
			if not args.quiet:
				specials = ", ".join(summary["specials"]) or "-"
				skipped = f" | skipped: {', '.join(summary['skipped'])}" if summary["skipped"] else ""
				print(f"{pid} L{level:>2} {name:<16} tiles {summary['tiles']:>2} items {summary['items']:>4} "
					f"units {summary['units']:>3} themes {'/'.join(summary['themes']) or '-'} | specials: {specials}{skipped}")
		print(f"{len(summaries)} bots written to {out_dir}")
	finally:
		shutil.rmtree(tmp, ignore_errors = True)


if __name__ == "__main__":
	main()
