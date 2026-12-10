import json
import os
import copy
import shutil
import uuid
import random
import logging
import re
import threading
import time
from flask import session
# from flask_session import SqlAlchemySessionInterface, current_app

log = logging.getLogger('__main__')

# grab server settings
from server_config import get_server_config

from version import version_code
from engine import *
from version import migrate_loaded_save
from constants import Constant
from get_game_config import get_game_config
from avatars import assign_random_avatar
from bundle import VILLAGES_DIR, SAVES_DIR, ENEMIES_DIR, FRIENDS_DIR

# One lock for every change and write of the saves: Flask serves requests on several threads,
# two requests must never modify or write the same save at the same time.
save_lock = threading.RLock()

BACKUPS_DIR = os.path.join(SAVES_DIR, "backups")
BACKUP_EVERY_SECONDS = 10 * 60  # one dated backup per player at most every 10 minutes
BACKUPS_TO_KEEP = 30            # older dated backups are deleted...
BACKUP_DAYS_TO_KEEP = 14        # ...except the first backup of each of the last 14 days

__villages = {}  # ALL static neighbors (excluding friend/ and enemy/)
__saves = {}  # ALL saved villages

# friend info
__friend_info = {}
__friend_info_neighbor = {}

# PVP ---------------------------------------------------------------------------
# PVP SEARCH SETTINGS
_PVP_SEARCH_MAX_RETRIES = get_server_config()["pvp"]["search"]["max_attempts"]
_PVP_SEARCH_RETRIES_BEFORE_EXPAND = get_server_config()["pvp"]["search"]["attempts_before_expanding"]
_PVP_SEARCH_LEVEL_RANGE = get_server_config()["pvp"]["search"]["level_range"] # -that, +that

# Any saves under this are excluded from search
# This is because PVP unlocks at level 8 in the game client
_PVP_MIN_LEVEL = 8 

# How long the PVP Shield will be enabled on the player you attack
# after finishing the attack. Set to 0 to disable, default is 12h (0.5 days)
_PVP_SHIELD_AFTER_ATTACK_SAVES = int(get_server_config()["pvp"]["shield_hours_after_attack_pvp"] * 3600)
_PVP_SHIELD_AFTER_ATTACK_STATIC = int(get_server_config()["pvp"]["shield_hours_after_attack_pve"] * 3600)

# Resource stealing settings
_PVP_RESOURCE_STEALING = get_server_config()["pvp"]["resource_stealing_enabled"]
_PVP_RESOURCE_GENERATION_HOURS = get_server_config()["pvp"]["resource_regeneration_hours"]

# PVP pool data
__pvp_data = {}
__pvp_pool = []
__pvp_search_result = {}
__pvp_active_data = {}

# PVP blacklist - arthur maps
_pvp_pool_blacklist = []
# blacklist arthur IDs
for uid in arthur_ids:
	_pvp_pool_blacklist.append(uid)
# -------------------------------------------------------------------------------

# Unit Packs states
__unit_pack_state = {}

__initial_village = json.load(open(os.path.join(VILLAGES_DIR, "initial.json")))
# post-tutorial village of the 1.4.07 client ("Öğreticiyi atla" on the new empire page)
__initial_village1407 = json.load(open(os.path.join(VILLAGES_DIR, "initial1407.json")))

__assign_avatars = get_server_config()["misc"]["assign_random_avatars"]

SESSION_SAVE = 0		# player save
SESSION_VILLAGE = 1		# arthur
SESSION_ENEMY = 2		# enemy folder 
SESSION_FRIEND = 3		# friend folder

# Intially load saved villages
def load_saved_villages():
	global __villages
	global __saves
	global __friend_info
	global __friend_info_neighbor

	global __pvp_data
	global __pvp_pool
	global __pvp_search_result
	global __pvp_active_data
	global __unit_pack_state

	check_saves()
	load_saves(True)
	load_static_villages(True)
	copy_static_friends()
	load_friends(True)
	copy_static_enemies()
	load_enemies(True)

	pvp_pool_size = len(__pvp_pool)
	log.info(f" [*] PVP pool size: {pvp_pool_size}")

def copy_static_enemies():
	# Bot empires for PVP (villages/enemy_static, made by tools/make_bots.py) -> <data dir>/enemy.
	# Copied only once: after that the copy in enemy/ keeps its own PVP state (shields, stolen resources).
	src_dir = os.path.join(VILLAGES_DIR, "enemy_static")
	if not os.path.isdir(src_dir):
		return
	if not os.path.exists(ENEMIES_DIR):
		os.mkdir(ENEMIES_DIR)
	copied = 0
	for file in os.listdir(src_dir):
		if not file.endswith(".json"):
			continue
		dest = os.path.join(ENEMIES_DIR, file)
		if os.path.exists(dest):
			continue
		shutil.copy(os.path.join(src_dir, file), dest)
		copied += 1
	if copied:
		log.info(f" * Bot empires copied to enemy/: {copied}")

def check_saves():
	if not os.path.exists(SAVES_DIR):
		try:
			log.info(f"Creating '{SAVES_DIR}' folder...")
			os.mkdir(SAVES_DIR)
		except:
			log.info(f"Could not create '{SAVES_DIR}' folder.")
			exit(1)
	if not os.path.isdir(SAVES_DIR):
		log.info(f"'{SAVES_DIR}' is not a folder... Move the file somewhere else.")
		exit(1)

def reload_saves():
	global __saves
	__saves = {}

	load_saves()

	pvp_pool_size = len(__pvp_pool)
	log.info(f" [*] PVP pool size: {pvp_pool_size}")

def show_player_info(save, player_type):
	USERID = save["playerInfo"]["pid"]
	name = save["playerInfo"]["name"]
	try:
		map_name = save["playerInfo"]["map_names"][ int(save["playerInfo"]["default_map"]) ]
	except:
		map_name = '?'
	log.info(f" * {player_type} OK! -> {USERID} | {name} | {map_name}")

def load_static_villages(add_to_pvp = False):
	# Static neighbors in /villages
	for file in os.listdir(VILLAGES_DIR):
		if file == "initial.json" or file == "initial1407.json" or not file.endswith(".json"):
			continue
		#log.info(f" * Loading static {file}... ", end='')
		village = json.load(open(os.path.join(VILLAGES_DIR, file)))
		if not is_valid_village(village):
			#log.info("Invalid neighbour")
			continue
		USERID = village["playerInfo"]["pid"]
		if str(USERID) in __villages:
			#log.info(f"Ignored: duplicated PID '{USERID}'.")
			pass
		else:
			migrate_loaded_save(village)
			__villages[str(USERID)] = village
			if add_to_pvp:
				pvp_pool_add(USERID, village, SESSION_VILLAGE, 0)
			#log.info("Ok.")

def load_saves(add_to_pvp = False):
	# Saves in /saves
	for file in os.listdir(SAVES_DIR):
		if file.endswith(".save.json"):
			_load_save_file(file, add_to_pvp)

def _load_save_file(file, add_to_pvp = False):
	"Loads saves/<file> (or its newest good backup) into memory. Returns its USERID, or None if it can't be read."
	save = _read_save_file(os.path.join(SAVES_DIR, file))
	restored = False
	if save is None:
		log.info(f" * Player data corrupted or invalid -> {file}")
		save, source = _recover_save(file)
		if save is None:
			log.info(f"   No backup found for {file}, skipped.")
			return None
		log.info(f"   Restored from backup -> {source}")
		restored = True
	show_player_info(save, "Player")
	USERID = save["playerInfo"]["pid"]
	__saves[str(USERID)] = save
	# Migrate BEFORE the PVP pool: pvp_pool_add() reads shieldEndTime and the level and, if one is missing,
	# forces the "very old save" migration (every map item timestamp reset to now, graveyard wiped, level
	# mana given again), although the normal migration just adds the missing field.
	modified = migrate_loaded_save(save) # check save version for migration
	if add_to_pvp:
		pvp_pool_add(USERID, save, SESSION_SAVE, 0)
	if __assign_avatars:
		assign_random_avatar(save)
	if modified or restored:
		save_session(USERID, False)
	return str(USERID)

def copy_static_friends():
	# Copy from villages/friend_static to /friend if it's not there!
	if not os.path.exists(FRIENDS_DIR):
		os.mkdir(FRIENDS_DIR)

	path1 = VILLAGES_DIR + "/friend_static/"
	for file in os.listdir(path1):
		dest = os.path.join(FRIENDS_DIR, file)
		if os.path.exists(dest):
			continue

		shutil.copy(os.path.join(path1, file), dest)

def load_friends(add_to_pvp = False):
	# Friends in /friend
	log.info(" * Loading friends...")
	if not os.path.exists(FRIENDS_DIR):
		os.mkdir(FRIENDS_DIR)

	for file in os.listdir(FRIENDS_DIR):
		if file == "initial.json" or not file.endswith(".json"):
			continue
		# log.info(f" * Loading static enemy {file}... ", end='')
		try:
			village = json.load(open(os.path.join(FRIENDS_DIR, file)))
		except json.decoder.JSONDecodeError as e:
			log.info(f"Corrupt friends {file}")
			continue
		if not is_valid_village(village):
			log.info(f"Invalid friends {file}")
			continue
		#show_player_info(village, "Friend")
		USERID = village["playerInfo"]["pid"]
		if str(USERID) in __pvp_data:
			log.info(f"Ignored: duplicated friends PID '{USERID}'.")
		else:
			# migrate pvp save
			if "version" in village:
				log.info(f"migrating friends file for {USERID}...")
				migrate_loaded_save(village)
				if __assign_avatars:
					assign_random_avatar(village)
				with open(os.path.join(FRIENDS_DIR, file), 'w') as f:
					json.dump(village, f, indent='\t')

			__friend_info[USERID] = fb_friend_info(village["playerInfo"])
			__friend_info_neighbor[USERID] = neighbor_data(village, 0)
			if add_to_pvp:
				pvp_pool_add(USERID, village, SESSION_FRIEND, 0)

def load_enemies(add_to_pvp = False):
	# Enemies in /enemy
	log.info(" * Loading enemies...")
	if not os.path.exists(ENEMIES_DIR):
		os.mkdir(ENEMIES_DIR)

	for file in os.listdir(ENEMIES_DIR):
		if file == "initial.json" or not file.endswith(".json"):
			continue
		# log.info(f" * Loading static enemy {file}... ", end='')
		try:
			village = json.load(open(os.path.join(ENEMIES_DIR, file)))
		except json.decoder.JSONDecodeError as e:
			log.info(f"Corrupt enemy {file}")
			continue
		if not is_valid_village(village):
			log.info(f"Invalid enemy {file}")
			continue
		#show_player_info(village, "Enemy")
		USERID = village["playerInfo"]["pid"]
		if str(USERID) in __pvp_data:
			log.info(f"Ignored: duplicated enemy PID '{USERID}'.")
		else:
			# migrate pvp save
			if "version" in village:
				log.info(f"migrating enemy file for {USERID}...")
				migrate_loaded_save(village)
				with open(os.path.join(ENEMIES_DIR, file), 'w') as f:
					json.dump(village, f, indent='\t')

			if add_to_pvp:
				pvp_pool_add(USERID, village, SESSION_ENEMY, 0)

def get_friend_save(userid):
	path = os.path.join(FRIENDS_DIR, userid)
	data = None
	if os.path.exists(path + ".save.json"):
		data = json.load(open(path + ".save.json"))
	if os.path.exists(path + ".json"):
		data = json.load(open(path + ".json"))
	if data:
		migrate_loaded_save(data)
	return data

def get_enemy_save(userid):
	path = os.path.join(ENEMIES_DIR, userid)
	data = None
	if os.path.exists(path + ".save.json"):
		data = json.load(open(path + ".save.json"))
	if os.path.exists(path + ".json"):
		data = json.load(open(path + ".json"))
	if data:
		migrate_loaded_save(data)
	return data

# New village
def new_village(username, skip_tutorial = False, draggy = None, avatar = ""):
	# draggies = {
	# 	"GREEN": 698,
	# 	"BLUE": 651,
	# 	"GOLD": 710
	# }

	# Generate USERID
	USERID: str = str(uuid.uuid4())
	assert USERID not in all_userid()
	# Copy init
	village = None

	# "Öğreticiyi atla": the 1.4.07 post-tutorial village instead of the tutorial start
	village = copy.deepcopy(__initial_village1407 if skip_tutorial else __initial_village)

	# if skip_tutorial:
	# 	village = copy.deepcopy(__initial_village1407)
	# else:
	# 	village = copy.deepcopy(__initial_village)

	# Custom values
	village["version"] = "migrateme"
	village["playerInfo"]["pid"] = USERID
	village["playerInfo"]["pic"] = avatar
	village["playerInfo"]["name"] = username
	village["maps"][0]["timestamp"] = timestamp_now()
	#village["privateState"]["dartsRandomSeed"] = abs(int((2**16 - 1) * random.random()))

	# if skip_tutorial:
	# 	if draggy in draggies:
	# 		draggy = draggies[draggy]
	# 	if draggy:
	# 		map_add_item(village["maps"][0], draggy, 60, 60)

	# fix stuff
	migrate_loaded_save(village)
	# Memory saves
	__saves[USERID] = village
	pvp_pool_add(USERID, village, SESSION_SAVE, 0)
	# Generate save file
	save_session(USERID)
	log.info("Done.")
	return USERID

def check_player_name(playername):
	if len(playername) < 3 or len(playername) > 16:
		return { "ok": False, "msg": "Player Name be between 3 - 16 characters and contain only letters and numbers" }

	name = playername.strip()
	valid = re.match(r'^[A-Za-z0-9 ]+', name)
	if not valid:
		return { "ok": False, "msg": "Player Name be between 3 - 16 characters and contain only letters and numbers" }
	if valid.group() != name or len(name) < 3:
		return { "ok": False, "msg": "Player Name must be between 3 - 16 characters and contain only letters and numbers" }

	return { "ok": True }

def player_name_key(name):
	"A name as the player reads it: case and repeated spaces don't count (\"Berke  X\" == \"berke x\")."
	return " ".join(str(name).split()).casefold()

def player_name_taken(playername):
	"True if one of the saved empires already has this name (see player_name_key)."
	key = player_name_key(playername)
	return any(player_name_key(save["playerInfo"].get("name", "")) == key for save in __saves.values())

# Deleting an empire (the app's empire list). Nothing is erased: the save, its .bak and its dated backups are moved
# to saves/deleted/<USERID>__<time>/, and restore_save() moves them back. load_saves() only reads saves/*.save.json,
# so a deleted empire is not loaded again.
DELETED_DIR = os.path.join(SAVES_DIR, "deleted")

def _plain_id(userid):
	"A USERID that is safe to use in a file name (no folder parts)."
	return bool(userid) and os.path.basename(userid) == userid and userid not in (".", "..")

def _save_files_of(userid):
	"The files in saves/ that hold this player's save: <USERID>.save.json, and any renamed copy with the same pid."
	files = []
	for file in sorted(os.listdir(SAVES_DIR)):
		if not file.endswith(".save.json"):
			continue
		if file == f"{userid}.save.json":
			files.insert(0, file)
			continue
		save = _read_save_file(os.path.join(SAVES_DIR, file))
		if save is not None and str(save["playerInfo"]["pid"]) == userid:
			files.append(file)
	return files

def _forget_player(userid):
	"Takes a player out of the memory: saves, PvP pool, PvP searches and attacks that point at it."
	__saves.pop(userid, None)
	__pvp_data.pop(userid, None)
	if userid in __pvp_pool:
		__pvp_pool.remove(userid)
	__unit_pack_state.pop(userid, None)
	for table in (__pvp_search_result, __pvp_active_data):
		table.pop(userid, None)
	for key in [k for k, v in __pvp_search_result.items() if v == userid]:
		del __pvp_search_result[key]
	for key in [k for k, v in __pvp_active_data.items() if isinstance(v, dict) and v.get("target") == userid]:
		del __pvp_active_data[key]

def _drop_refs_to(userid):
	"""The other saved empires stop pointing at a deleted one. The game asks the server for an empire's village when
	the attack log's revenge / attack button is pressed; for an unknown one it answered 500 and the game stayed
	locked (bug scan 2026-12-10). Its attack log entries stay, without the button (reply 1, as after a revenge);
	assists from or to it are dropped."""
	for other, save in list(__saves.items()):
		changed = False
		for entry in (save["privateState"].get("PVPattacksReceived") or {}).values():
			if isinstance(entry, dict) and str(entry.get("id")) == userid and entry.get("reply") != 1:
				entry["reply"] = 1
				changed = True
		if userid in (save["privateState"].get("neighborAssists") or {}):
			del save["privateState"]["neighborAssists"][userid]
			changed = True
		for _map in save.get("maps", []):
			if userid in (_map.get("receivedAssists") or {}):
				del _map["receivedAssists"][userid]
				changed = True
		if changed:
			try:
				save_session(other, False)
			except OSError as e:	# in memory it is done; the next save of that empire writes it
				log.warning(f" * Could not save {other} after deleting {userid}: {e}")

def delete_save(userid):
	"""Takes an empire off the list (see DELETED_DIR). Returns the name of its folder in saves/deleted/, or None if
	there is no such empire or its save could not be moved (then nothing changes)."""
	userid = str(userid)
	with save_lock:
		if userid not in __saves or not _plain_id(userid):
			return None
		files = _save_files_of(userid)
		folder = f"{userid}__{time.strftime('%Y%m%d-%H%M%S')}"
		dest = os.path.join(DELETED_DIR, folder)
		moved = []
		try:
			os.makedirs(dest)
			for file in files:	# these make it show up in the list: all or nothing
				shutil.move(os.path.join(SAVES_DIR, file), os.path.join(dest, file))
				moved.append(file)
		except OSError as e:
			log.warning(f" * Could not delete {userid}: {e}")
			for file in moved:
				try:
					shutil.move(os.path.join(dest, file), os.path.join(SAVES_DIR, file))
				except OSError:
					pass
			return None
		# the rest goes along when it can; a leftover .bak or backup folder is never loaded on its own
		for file in files:
			for extra in (file + ".bak", file + ".tmp"):
				if os.path.exists(os.path.join(SAVES_DIR, extra)):
					try:
						shutil.move(os.path.join(SAVES_DIR, extra), os.path.join(dest, extra))
					except OSError:
						pass
		if os.path.isdir(os.path.join(BACKUPS_DIR, userid)):
			try:
				shutil.move(os.path.join(BACKUPS_DIR, userid), os.path.join(dest, "backups"))
			except OSError:
				pass
		if not os.listdir(dest):	# an empire that was never written to disk: nothing to keep
			os.rmdir(dest)
		_forget_player(userid)
		_drop_refs_to(userid)
		log.info(f" * Empire deleted: {userid} -> {dest}")
		return folder

def _deleted_folders(userid):
	"This player's folders in saves/deleted/, newest first."
	if not _plain_id(userid) or not os.path.isdir(DELETED_DIR):
		return []
	return sorted((d for d in os.listdir(DELETED_DIR)
		if d.startswith(f"{userid}__") and os.path.isdir(os.path.join(DELETED_DIR, d))), reverse=True)

def deleted_save_info(userid):
	"Name of this player's newest deleted empire (for the empire list's \"Geri al\"), or None."
	for folder in _deleted_folders(str(userid))[:1]:
		path = os.path.join(DELETED_DIR, folder)
		for file in sorted(os.listdir(path)):
			if file.endswith(".save.json"):
				save = _read_save_file(os.path.join(path, file))
				if save is not None:
					return { "userid": str(userid), "name": str(save["playerInfo"]["name"]) }
	return None

def restore_save(userid):
	"Undoes delete_save(): moves this player's newest deleted empire back and loads it. True if it is on the list."
	userid = str(userid)
	with save_lock:
		if userid in __saves:
			return True
		folders = _deleted_folders(userid)
		if not folders:
			return False
		src = os.path.join(DELETED_DIR, folders[0])
		files = [f for f in os.listdir(src) if f.endswith(".save.json")]
		if not files or any(os.path.exists(os.path.join(SAVES_DIR, f)) for f in files):
			return False
		try:
			for name in os.listdir(src):
				if name == "backups":
					if not os.path.exists(os.path.join(BACKUPS_DIR, userid)):
						os.makedirs(BACKUPS_DIR, exist_ok=True)
						shutil.move(os.path.join(src, name), os.path.join(BACKUPS_DIR, userid))
				elif not os.path.exists(os.path.join(SAVES_DIR, name)):
					shutil.move(os.path.join(src, name), os.path.join(SAVES_DIR, name))
		except OSError as e:
			log.warning(f" * Could not restore {userid}: {e}")
		for file in files:
			if os.path.exists(os.path.join(SAVES_DIR, file)):
				_load_save_file(file, True)
		try:
			os.rmdir(src)
		except OSError:
			pass
		log.info(f" * Empire restored: {userid}")
		return userid in __saves

# Access functions
def set_unit_pack_state(userid, randoms):
	__unit_pack_state[userid] = {
		"n": len(randoms),
		"r": randoms
	}

def get_unit_pack_state(userid):
	if userid in __unit_pack_state:
		return __unit_pack_state[userid]
	return None

def pop_unit_pack_state(userid):
	if userid in __unit_pack_state:
		state = __unit_pack_state.pop(userid)
		return state
	return None

def pvp_pool_add(userid, village, session_type, town_id = 0):
	if not pvp_pool_allowed(userid, village, town_id):
		return

	try:
		__pvp_data[userid] = pvp_data(village, session_type, town_id)
	except KeyError:
		# migration usually fails if a save is outdated, migration is forced by making sure the version key is in the save
		village["version"] = "fixme"
		migrate_loaded_save(village)
		save_target_session(userid, village, session_type)

		__pvp_data[userid] = pvp_data(village, session_type, town_id)

	if userid not in __pvp_pool:	# was the literal "userid": every call appended a duplicate
		__pvp_pool.append(userid)

# modifies stored PVP data for player
def pvp_pool_modify(player, town_id = 0):
	userid = player["playerInfo"]["pid"]
	if not pvp_pool_allowed(userid, player, town_id):
		return

	pvp_data_update(userid, player, town_id)

def pvp_pool_allowed(userid, village, town_id = 0):
	# pvp not allowed for these saves
	if userid in _pvp_pool_blacklist:
		return False

	return True

# set pvp attack begin/end state
def pvp_begin_attack(request, is_revenge = False):
	userid = request["user_id"]
	__pvp_active_data[userid] ={
		"revenge": is_revenge,
		"target": request["attacked_id"]
	}

def pvp_end_attack(userid):
	if userid not in __pvp_active_data:
		return None

	data = __pvp_active_data[userid]
	del __pvp_active_data[userid]
	return data

# set pvp enemy search result for this user
def set_pvp_enemy_for(userid, enemyid):
	if not enemyid:
		del __pvp_search_result[userid]
		return

	__pvp_search_result[userid] = enemyid

# get search result
def get_pvp_enemy_for(userid):
	if userid not in __pvp_search_result:
		return None

	enemyid = __pvp_search_result[userid]
	del __pvp_search_result[userid]
	return enemyid

# get random pvp enemy
def pvp_enemy(my_userid, town_id):
	me = session(my_userid)
	level = me["maps"][town_id]["level"]
	ts_now = timestamp_now()

	# search favors players around your level
	# if pvp shield is on, the enemy is skipped

	range_min = max(_PVP_MIN_LEVEL, level - _PVP_SEARCH_LEVEL_RANGE)
	range_max = level + _PVP_SEARCH_LEVEL_RANGE
	retries = 0
	retries_level = 0
	while retries < _PVP_SEARCH_MAX_RETRIES:
		if retries_level >= _PVP_SEARCH_RETRIES_BEFORE_EXPAND:
			retries_level = 0
			range_min = max(8, range_min - _PVP_SEARCH_LEVEL_RANGE)
			range_max += _PVP_SEARCH_LEVEL_RANGE

		retries += 1
		retries_level += 1

		user = random.choice(__pvp_pool)
		if user == my_userid:
			continue

		data = __pvp_data[user]

		# check if shield is on and level is in range
		if ts_now < data["shield"]:
			continue
		if data["level"] < range_min or data["level"] > range_max:
			continue

		# log.info(json.dumps(data, indent="\t"))

		log.info(f"PVP enemy found after {retries} retries: {user}")
		return user

	log.info("No enemy found! :(")
	return None

def pvp_simulate_resources(save, userid, town_id = 0):
	pool_data = get_pvp_data(userid)
	if not pool_data:
		return

	session_type = pool_data["type"]
	
	# if in friend/ or enemy/, simulate resources being lost and gained over time
	if session_type == SESSION_FRIEND or session_type == SESSION_ENEMY:
		hours = int((timestamp_now() - save["privateState"]["shieldEndTime"]) / 3600)
		#log.info(f"hours since last shield: {hours}")
		res_multiplier = min(1.0, max(0.125, float(hours) / _PVP_RESOURCE_GENERATION_HOURS))
		#log.info(f"res_multiplier = {res_multiplier}")
		_map = save["maps"][town_id]

		# this does not modify the save, it's just client side
		_map["coins"] = max(0, int(_map["coins"] * res_multiplier))
		_map["food"] = max(0, int(_map["food"] * res_multiplier))
		_map["wood"] = max(0, int(_map["wood"] * res_multiplier))
		_map["stone"] = max(0, int(_map["stone"] * res_multiplier))

def pvp_data(player, session_type, town_id = 0):
	data = {
		"level": player["maps"][town_id]["level"],
		"shield": player["privateState"]["shieldEndTime"],
		"type": session_type,
	}
	return data

def get_pvp_data(userid):
	if userid in __pvp_pool:
		return __pvp_data[userid]
	return None

def pvp_data_update(userid, player, town_id = 0):
	data = __pvp_data[userid]
	data["level"] = player["maps"][town_id]["level"]
	data["shield"] = player["privateState"]["shieldEndTime"]

def pvp_modify_victim(request, town_id = 0):
	with save_lock:
		_pvp_modify_victim(request, town_id)
		# the attacker's honor points and won/lost counters were only kept in memory
		if session(request["user_id"]) is not None:
			save_session(request["user_id"], False)

def _pvp_modify_victim(request, town_id = 0):
	userid = request["attacked_id"]
	resources = request["resources"]

	if userid not in __pvp_data:
		return
	data = __pvp_data[userid]
	session_type = data["type"]

	save = get_target_session(userid)
	if not save:
		return

	stealing_allowed = False

	if session_type == SESSION_VILLAGE:		# not allowed for static!
		return
	if session_type == SESSION_SAVE:
		stealing_allowed = True

	ts_now = timestamp_now()

	# grab some extra data
	extra = pvp_end_attack(request["user_id"])

	# calculate honor points
	is_winner = request["winnerId"] == request["user_id"]
	cfg_globals = get_game_config()["globals"]
	honor = cfg_globals["HONOR_POINT_PVP_WIN_ATTACK"]
	if not is_winner:
		honor = int(round(100 * (1.0 - request["percentage"]) / 10) * cfg_globals["HONOR_POINT_PVP_LOSE_ATTACK"])

	attacker = session(request["user_id"])
	attacker["playerInfo"]["honor_points"] += honor

	# modify wins / loses
	# not sure if this should sync up with goals but lets do it anyway
	if is_winner:
		attacker["playerInfo"]["attacks_won"] += 1
		attacker["privateState"]["attacksWon"] += 1
	else:
		attacker["playerInfo"]["attacks_lost"] += 1
		attacker["privateState"]["attacksLost"] += 1

	# give PVP shield to victim
	time_extend = _PVP_SHIELD_AFTER_ATTACK_STATIC
	if session_type == SESSION_SAVE:
		time_extend = _PVP_SHIELD_AFTER_ATTACK_SAVES

	save["privateState"]["shieldEndTime"] = int(max(save["privateState"]["shieldEndTime"], int(ts_now + time_extend)))

	# steal resources if allowed (saves only)
	if _PVP_RESOURCE_STEALING and stealing_allowed:
		pvp_steal_resources(save, town_id, resources, is_winner)

	# update pool data
	pvp_pool_modify(save, town_id)

	# update attack log
	pvp_push_attack_log(save, request, extra, get_target_session(request["user_id"]))

	save_target_session(userid, save, session_type)

def assist_neighbor(userid, town_id, assists, assistant_id):
	if userid not in __pvp_data:
		return True
	data = __pvp_data[userid]
	session_type = data["type"]

	save = get_target_session(userid)
	if not save:
		return True

	modify_allowed = False

	if session_type == SESSION_VILLAGE:		# not allowed for static!
		return True
	if session_type == SESSION_SAVE:
		modify_allowed = True

	# update neighbour assist data
	if modify_allowed:
		_map = save["maps"][town_id]
		receivedAssists = _map["receivedAssists"]
		receivedAssists[assistant_id] = assists
		event_recruit_friend(save, assistant_id) # also fill slot for any active events
		buildings_recruit_friend(save, assistant_id)
		player_receive_potions(save, assistant_id)

		save_target_session(userid, save, session_type)

	return True

def player_ask_potions(userid):
	save = session(userid)
	data = save["privateState"]["_potionReq"]

	ts_now = timestamp_now()
	if "ts" in data:
		ts_last = data["ts"]
		if abs(ts_last - ts_now) < 86400:
			return False

	data["ts"] = timestamp_now()
	data["f"] = []

	save_session(userid, False)

	return True

def player_can_receive_potions(save):
	ts_now = timestamp_now()
	data = save["privateState"]["_potionReq"]
	if "ts" not in data:
		return False
	ts_last = data["ts"]
	if abs(ts_last - ts_now) < 86400:
		return True

	return False

def player_receive_potions(save, assistant_id):
	ts_now = timestamp_now()
	data = save["privateState"]["_potionReq"]
	if "ts" not in data:
		return
	ts_last = data["ts"]
	if abs(ts_last - ts_now) >= 86400:
		return
	if assistant_id in data["f"]:
		return

	data["f"].append(assistant_id)
	save["privateState"]["potionsReceived"] += POTIONS_PER_FRIEND
	save["privateState"]["potion"] += POTIONS_PER_FRIEND

def get_pvp_session(userid):
	if userid in __pvp_data:
		data = __pvp_data[userid]
		session_type = data["type"]
		if session_type == SESSION_ENEMY:
			return get_enemy_save(userid)
		elif session_type == SESSION_FRIEND:
			return get_friend_save(userid)
		elif session_type == SESSION_VILLAGE:
			return __villages[userid]
		else:
			return __saves[userid]

	return None

def get_target_session(userid):
	result = get_pvp_session(userid)
	if not result:
		if userid in __villages:
			result = __villages[userid]
		elif userid in __saves:
			result = __saves[userid]
	return result

def get_target_path(session_type):
	if session_type == SESSION_SAVE:
		return SAVES_DIR
	if session_type == SESSION_ENEMY:
		return ENEMIES_DIR
	if session_type == SESSION_FRIEND:
		return FRIENDS_DIR

	# not allowed for static!
	return None	

def save_target_session(userid, save, session_type):
	path = get_target_path(session_type)
	if not path:
		return

	save_session_path(userid, save, path)

def all_saves_userid():
	"Returns a list of the USERID of every saved village."
	return list(__saves.keys())

def all_userid():
	"Returns a list of the USERID of every village."
	return list(__villages.keys()) + list(__saves.keys())

def save_info(USERID, is_login = False):
	with save_lock:	# migrate_loaded_save changes the live save: not at the same time as a command packet
		return _save_info(USERID, is_login)

def _save_info(USERID, is_login = False):
	save = __saves[USERID]
	migrate_loaded_save(save)
	default_map = int(save["playerInfo"]["default_map"])
	last_ts = save["playerInfo"]["last_logged_in"]

	# don't know why but alerts aren't sending otherwise
	if is_login:
		if "_pvp_alert" in save["playerInfo"]:
			del save["playerInfo"]["_pvp_alert"]
			last_ts = 0

	return {
		"userid": str(save["playerInfo"]["pid"]), 
		"name": str(save["playerInfo"]["name"]), 
		"xp": save["maps"][default_map]["xp"], 
		"level": save["maps"][default_map]["level"],
		"last_logged_in": last_ts
	}

def all_saves_info():
	saves_info = []
	for userid in __saves:
		saves_info.append(save_info(userid))
	return list(saves_info)

def pvp_get_ranks():
	ranks = []
	infos = [session(userid)["playerInfo"] for userid in all_saves_userid()]
	# bot empires in enemy/ (tools/make_bots.py) also show up, so the leaderboard isn't empty in single player
	for userid, data in list(__pvp_data.items()):
		if data["type"] != SESSION_ENEMY:
			continue
		enemy = get_enemy_save(userid)
		if enemy and "playerInfo" in enemy:
			infos.append(enemy["playerInfo"])
	for info in infos:
		ranks.append({
			"img": info.get("pic") or "/img/profile/default.jpg",
			"name": info.get("name", "?"),
			"honor": info.get("honor_points", 0),
			"w": info.get("attacks_won", 0),
			"l": info.get("attacks_lost", 0)
		})

	ranks.sort(key=lambda x: x["honor"], reverse=True)

	return ranks

def session(USERID: str):
	assert(isinstance(USERID, str))
	return __saves[USERID] if USERID in __saves else None

def neighbor_session(USERID: str):
	assert(isinstance(USERID, str))
	if USERID in __pvp_data:
		return __pvp_data[USERID]
	if USERID in __saves:
		return __saves[USERID]
	if USERID in __villages:
		return __villages[USERID]

def player_is_arthur(playerInfo):
	pid = playerInfo["pid"]
	if pid in arthur_ids:
		return True
	return False

def fb_friends_str(USERID: str):
	friends = []

	# static villages
	for key in __villages:
		playerInfo = __villages[key]["playerInfo"]
		if player_is_arthur(playerInfo):
			continue

		friends.append(fb_friend_info(playerInfo))

	# Friends
	for key in __friend_info:
		friends.append(__friend_info[key])

	# other players
	for key in __saves:
		playerInfo = __saves[key]["playerInfo"]
		if playerInfo["pid"] == USERID:
			continue

		friends.append(fb_friend_info(playerInfo))

	return friends

def fb_friend_info(playerInfo):
	pic = "/img/profile/default.jpg"
	if playerInfo["pic"]:
		pic = playerInfo["pic"]

	return {
		"uid": playerInfo["pid"],
		"first_name": playerInfo["name"],
		"pic_square": pic
	}

def neighbors(USERID):
	neighbors = []

	# static villages
	for key in __villages:
		vill = __villages[key]
		if player_is_arthur(vill["playerInfo"]):
			continue
		
		neighbors.append(neighbor_data(vill, 0))

	# friends
	for key in __friend_info_neighbor:
		neighbors.append(__friend_info_neighbor[key])

	# other players
	for key in __saves:
		vill = __saves[key]
		if vill["playerInfo"]["pid"] == USERID:
			continue

		neighbors.append(neighbor_data(vill, 0))

	return neighbors

def neighbor_data(player, town_id = 0):
	_map = player["maps"][town_id]
	playerInfo = player["playerInfo"]

	return {
		"pid": playerInfo["pid"],
		"name": playerInfo["name"],
		"level": _map["level"],
		"xp": _map["xp"],
		"world_id": playerInfo["world_id"]
	}

# Check for valid village
# The reason why this was implemented is to warn the user if a save game from Social Wars was used by accident

def is_valid_village(save: dict):
	if "playerInfo" not in save or "maps" not in save or "privateState" not in save:
		# These are obvious
		return False
	for map in save["maps"]:
		if "oil" in map or "steel" in map:
			return False
		if "stone" not in map or "food" not in map:
			return False
		if "items" not in map:
			return False
		if type(map["items"]) != list:
			return False

	return True

# Persistency

def _read_save_file(path: str):
	"The save stored in this file, or None if it can't be read or isn't a valid village."
	try:
		with open(path, encoding="utf-8") as f:
			save = json.load(f)
		return save if isinstance(save, dict) and is_valid_village(save) else None
	except Exception:
		return None

def _recover_save(file: str):
	"Tries <file>.bak, then the dated backups (newest first). Returns (save, path) or (None, None)."
	candidates = [os.path.join(SAVES_DIR, file + ".bak")]
	userid = file[:-len(".save.json")]
	backup_dir = os.path.join(BACKUPS_DIR, userid)
	if os.path.isdir(backup_dir):
		candidates += [os.path.join(backup_dir, b) for b in sorted(os.listdir(backup_dir), reverse=True) if b.endswith(".save.json")]
	for path in candidates:
		if os.path.exists(path):
			save = _read_save_file(path)
			if save is not None:
				return save, path
	return None, None

def _write_json_atomic(path: str, data: dict, keep_bak: bool):
	"""Writes the whole file next to the target, flushes it to disk, then swaps it in one step:
	the file is never left half-written, even if the server window is closed during a save."""
	tmp_path = path + ".tmp"
	with open(tmp_path, 'w', encoding="utf-8") as f:
		json.dump(data, f, indent='\t')
		f.flush()
		os.fsync(f.fileno())
	if keep_bak and os.path.exists(path):
		try:
			shutil.copy2(path, path + ".bak")
		except OSError:
			pass
	for attempt in range(10):
		try:
			os.replace(tmp_path, path)
			return
		except PermissionError:
			# Windows: an antivirus or file indexer may hold the file for a moment
			if attempt == 9:
				raise
			time.sleep(0.1)

def backup_session(USERID: str, force: bool = False):
	"Dated copies in saves/backups/<USERID>/ (at most one every 10 minutes, the newest 30 are kept)."
	with save_lock:
		source = os.path.join(SAVES_DIR, f"{USERID}.save.json")
		if not os.path.exists(source):
			return
		backup_dir = os.path.join(BACKUPS_DIR, str(USERID))
		os.makedirs(backup_dir, exist_ok=True)
		backups = sorted(b for b in os.listdir(backup_dir) if b.endswith(".save.json"))
		if backups and not force:
			last = os.path.getmtime(os.path.join(backup_dir, backups[-1]))
			if time.time() - last < BACKUP_EVERY_SECONDS:
				return
		name = time.strftime("%Y%m%d-%H%M%S") + ".save.json"
		shutil.copy2(source, os.path.join(backup_dir, name))
		backups.append(name)
		names = sorted(set(backups))
		# 30 backups x 10 minutes = only ~5 hours of play: also keep one per day, so a change noticed
		# the next day (a wrong cheat, a bug) can still be undone
		first_of_day = {}
		for b in names:
			first_of_day.setdefault(b[:8], b)	# names start with YYYYMMDD
		keep = set(names[-BACKUPS_TO_KEEP:]) | set(sorted(first_of_day.values())[-BACKUP_DAYS_TO_KEEP:])
		for old in [b for b in names if b not in keep]:
			try:
				os.remove(os.path.join(backup_dir, old))
			except OSError:
				pass

def save_session(USERID, write_ts = True):
	file = f"{USERID}.save.json"
	with save_lock:
		save = session(USERID)
		if save is None:
			log.warning(f" * Unknown player {USERID}, not saved.")
			return

		# update timestamp
		if write_ts:
			save["playerInfo"]["last_logged_in"] = timestamp_now()

		_write_json_atomic(os.path.join(SAVES_DIR, file), save, keep_bak=True)
		try:
			backup_session(USERID)
		except OSError as e:
			log.warning(f" * Backup failed for {USERID}: {e}")

def save_session_path(USERID: str, save: dict, path: str):
	file = f"{USERID}.save.json"
	with save_lock:
		_write_json_atomic(os.path.join(path, file), save, keep_bak=(path == SAVES_DIR))
