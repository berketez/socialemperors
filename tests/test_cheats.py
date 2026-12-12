"""Cheat panel (cheats.py) tests: every endpoint changes the save like the game would, writes it, and the
save still loads (get_player_info, migrate_loaded_save) with the same JSON types.

Run from the src folder:  ../venv/bin/python -m pytest tests/test_cheats.py -q
"""

import copy
import json
import os
import uuid

import pytest

import server	# noqa: E402  (conftest.py sets SE_DATA_DIR / SE_APP_MODE first)
import sessions
import cheats
import command
from bundle import SAVES_DIR
from engine import timestamp_now, push_queued_unit, survival_arenas
from get_game_config import get_game_config
from get_player_info import get_player_info
from version import migrate_loaded_save

CLIENT_SWF = "SocialEmpires1.4.07sec_fixed.swf"	# the client the macOS app runs
INT32_MAX = 2**31 - 1


# --- fixtures -------------------------------------------------------------------------------------------------

@pytest.fixture()
def client():
	server.app.config["TESTING"] = True
	with server.app.test_client() as c:
		yield c


@pytest.fixture()
def player(client):
	"Registers a new empire through the real route; the test client keeps the Flask session cookie."
	name = "Test" + uuid.uuid4().hex[:8]
	resp = client.post("/reg/new", data={
		"playername": name, "AVATAR": "", "GAMEVERSION": CLIENT_SWF, "RUNNER": "RUFFLE",
	})
	assert resp.status_code == 302 and resp.headers["Location"].endswith("/play/ruffle")
	with client.session_transaction() as sess:
		userid = sess["USERID"]
	save = sessions.session(userid)
	assert save is not None and save["playerInfo"]["name"] == name
	return userid


def post(client, path, body=None):
	return client.post("/cheat/api/" + path, json=body if body is not None else {})


def ok(resp):
	assert resp.status_code == 200, resp.get_data(as_text=True)
	data = resp.get_json()
	assert data["ok"] is True and isinstance(data["message"], str) and data["message"]
	return data


def save_of(userid):
	return sessions.session(userid)


def disk_save(userid):
	with open(os.path.join(SAVES_DIR, f"{userid}.save.json"), encoding="utf-8") as f:
		return json.load(f)


def _is_int(v):
	return isinstance(v, int) and not isinstance(v, bool)


def assert_save_ok(userid):
	"Written to disk, loadable by the game route and by the migration, field types the client expects."
	save = save_of(userid)
	assert disk_save(userid) == json.loads(json.dumps(save))

	playerInfo, privateState = save["playerInfo"], save["privateState"]
	for m in save["maps"]:
		for key in ("coins", "wood", "food", "stone", "xp", "level"):
			assert _is_int(m[key]) and 0 <= m[key] <= INT32_MAX, key
		assert isinstance(m["expansions"], list) and all(_is_int(e) for e in m["expansions"])
		assert isinstance(m["store"], dict) and all(isinstance(k, str) and _is_int(v) for k, v in m["store"].items())
		assert isinstance(m["questTimes"], dict) and isinstance(m["lastQuestTimes"], list)
	assert _is_int(playerInfo["cash"]) and 0 <= playerInfo["cash"] <= INT32_MAX
	for key in ("mana", "potion", "unlockedQuestIndex", "shieldEndTime", "shieldCooldown",
				"timeStampTakeCare", "timeStampTakeCareMonster", "riderTimeStamp", "timeStampTemple"):
		assert _is_int(privateState[key]) and 0 <= privateState[key] <= INT32_MAX, key
	assert isinstance(privateState["purchasedShields"], list)
	assert isinstance(privateState["survivalVidaTimeStamp"], list)
	for arena in privateState["survivalMaps"].values():
		assert _is_int(arena["ts"]) and _is_int(arena["tp"])
	for q in privateState["barracksQueues"].values():
		assert _is_int(q["ts"]) and _is_int(q["amount"])

	migrate_loaded_save(copy.deepcopy(save))
	info = get_player_info(userid, userid, 0)
	assert info["result"] == "ok" and info["map"] is save["maps"][0]
	json.dumps(info)


# --- access ---------------------------------------------------------------------------------------------------

def test_not_logged_in_is_401(client):
	assert client.get("/cheat/api/state").status_code == 401
	assert client.get("/cheat/api/items?q=dragon").status_code == 401
	resp = post(client, "resources", {"mode": "fill"})
	assert resp.status_code == 401 and resp.get_json()["ok"] is False


def test_post_must_be_json(client, player):
	before = disk_save(player)
	resp = client.post("/cheat/api/resources", data={"mode": "fill"})
	assert resp.status_code == 415
	assert disk_save(player) == before


def test_state_matches_save(client, player):
	data = client.get("/cheat/api/state").get_json()
	assert data["ok"] is True
	s, save = data["state"], save_of(player)
	m = save["maps"][0]
	assert s["name"] == save["playerInfo"]["name"]
	assert (s["level"], s["xp"], s["coins"], s["wood"], s["food"], s["stone"]) == \
		(m["level"], m["xp"], m["coins"], m["wood"], m["food"], m["stone"])
	assert s["cash"] == save["playerInfo"]["cash"]
	assert (s["mana"], s["potion"]) == (save["privateState"]["mana"], save["privateState"]["potion"])
	assert s["max_level"] == len(get_game_config()["levels"]) - 1
	assert s["quests"]["total"] == len(get_game_config()["globals"]["ISLE_ORDER"])
	assert s["land"] == {"owned": 1, "total": 9}


# --- resources ------------------------------------------------------------------------------------------------

def test_resources_set_add_fill(client, player):
	data = ok(post(client, "resources", {"mode": "set", "values": {"coins": 12345, "cash": 777}}))
	m = save_of(player)["maps"][0]
	assert m["coins"] == 12345 and save_of(player)["playerInfo"]["cash"] == 777
	assert data["state"]["coins"] == 12345

	wood = m["wood"]
	ok(post(client, "resources", {"mode": "add", "values": {"wood": 1_000_000}}))
	assert m["wood"] == wood + 1_000_000

	ok(post(client, "resources", {"mode": "set", "values": {"stone": "1.500.000"}}))
	assert m["stone"] == 1_500_000

	ok(post(client, "resources", {"mode": "add", "values": {"food": -cheats.MAX_AMOUNT}}))
	assert m["food"] == 0

	ok(post(client, "resources", {"mode": "set", "values": {"mana": cheats.MAX_AMOUNT}}))
	ok(post(client, "resources", {"mode": "add", "values": {"mana": 1_000_000}}))
	assert save_of(player)["privateState"]["mana"] == cheats.MAX_AMOUNT		# capped, never above

	ok(post(client, "resources", {"mode": "fill"}))
	save = save_of(player)
	for key, target in cheats.FILL_VALUES.items():
		part, field, _ = cheats.RESOURCES[key]
		box = save["maps"][0] if part == "map" else save[part]
		assert box[field] >= target
	assert save["privateState"]["mana"] == cheats.MAX_AMOUNT	# fill never lowers
	assert_save_ok(player)


@pytest.mark.parametrize("body", [
	{"mode": "set", "values": {"coins": cheats.MAX_AMOUNT + 1}},
	{"mode": "set", "values": {"coins": -1}},
	{"mode": "set", "values": {"gems": 5}},
	{"mode": "set", "values": {"coins": 1.5}},
	{"mode": "set", "values": {"coins": "1.5"}},
	{"mode": "set", "values": {"coins": True}},
	{"mode": "set", "values": {}},
	{"mode": "steal"},
])
def test_resources_invalid(client, player, body):
	before = disk_save(player)
	resp = post(client, "resources", body)
	assert resp.status_code == 400 and resp.get_json()["ok"] is False
	assert disk_save(player) == before


# --- level ----------------------------------------------------------------------------------------------------

def test_level_set_with_rewards(client, player):
	cfg = get_game_config()
	levels, g = cfg["levels"], cfg["globals"]
	save = save_of(player)
	m, ps = save["maps"][0], save["privateState"]
	old = m["level"]
	target = 40
	expected = {"coins": m["coins"], "wood": m["wood"], "food": m["food"], "stone": m["stone"],
				"cash": save["playerInfo"]["cash"], "mana": ps["mana"], "potion": ps["potion"]}
	key_of = {"g": "coins", "w": "wood", "f": "food", "s": "stone", "c": "cash", "m": "mana", "p": "potion"}
	for lvl in range(old + 1, target + 1):
		row = levels[lvl - 1]
		if row["reward_type"] == "all":
			for k in ("coins", "wood", "food", "stone"):
				expected[k] += row["reward_amount"]
		else:
			expected[key_of[row["reward_type"]]] += row["reward_amount"]
		if lvl >= g["START_LEVEL_MANA_REWARD"]:
			expected["mana"] += g["MANA_REWARD_PER_LEVEL"]

	data = ok(post(client, "level", {"level": target}))
	assert m["level"] == target and data["state"]["level"] == target
	assert m["xp"] == levels[target - 1]["exp_required"]
	got = {"coins": m["coins"], "wood": m["wood"], "food": m["food"], "stone": m["stone"],
		   "cash": save["playerInfo"]["cash"], "mana": ps["mana"], "potion": ps["potion"]}
	assert got == expected
	assert sessions.get_pvp_data(player)["level"] == target
	assert_save_ok(player)


def test_level_up_one_and_limits(client, player):
	levels = get_game_config()["levels"]
	max_level = len(levels) - 1
	m = save_of(player)["maps"][0]
	coins = m["coins"]

	ok(post(client, "level", {"delta": 1, "rewards": False}))
	assert m["level"] == 2 and m["xp"] == levels[1]["exp_required"] and m["coins"] == coins

	ok(post(client, "level", {"level": max_level, "rewards": False}))
	assert m["level"] == max_level

	for body in ({"level": max_level + 1}, {"level": 0}, {"delta": 1}, {"level": "x"}, {}):
		before = disk_save(player)
		assert post(client, "level", body).status_code == 400
		assert disk_save(player) == before

	ok(post(client, "level", {"level": 5}))		# going down is allowed, xp follows the level
	assert m["level"] == 5 and m["xp"] == levels[4]["exp_required"]
	assert_save_ok(player)


# --- items ----------------------------------------------------------------------------------------------------

def test_item_search(client, player):
	data = client.get("/cheat/api/items?q=DRAGON&type=u").get_json()
	assert data["ok"] is True and 0 < len(data["items"]) <= cheats.ITEM_SEARCH_LIMIT
	for it in data["items"]:
		assert it["type"] == "u" and "dragon" in it["name"].lower()
		assert isinstance(it["id"], int) and isinstance(it["min_level"], int)

	data = client.get("/cheat/api/items?q=&type=b").get_json()
	assert len(data["items"]) == cheats.ITEM_SEARCH_LIMIT and data["total"] > cheats.ITEM_SEARCH_LIMIT
	assert all(it["type"] == "b" for it in data["items"])

	first_unit = next(i for i in get_game_config()["items"] if i["type"] == "u")
	data = client.get(f"/cheat/api/items?q={first_unit['id']}").get_json()
	assert data["items"][0]["id"] == int(first_unit["id"])

	data = client.get("/cheat/api/items?q=%C4%B0zzzzzz").get_json()	# "İzzzzzz": no crash, no result
	assert data["ok"] is True and data["items"] == []
	assert client.get("/cheat/api/items?type=x").status_code == 400


def test_add_item_to_store_and_place_it(client, player):
	items = get_game_config()["items"]
	unit = next(i for i in items if i["type"] == "u" and "dragon" in i["name"].lower())
	building = next(i for i in items if i["type"] == "b" and i["name"])
	uid, bid = int(unit["id"]), int(building["id"])
	save = save_of(player)
	store = save["maps"][0]["store"]

	ok(post(client, "add_item", {"item_id": uid, "count": 5}))
	ok(post(client, "add_item", {"item_id": uid, "count": 3}))
	ok(post(client, "add_item", {"item_id": bid, "count": 2}))
	assert store[str(uid)] == 8 and store[str(bid)] == 2
	assert uid in save["privateState"]["boughtUnits"]
	assert_save_ok(player)

	# the game command that places an item from the inventory accepts what the cheat added
	assert command.do_command(player, "place_stored_item", [uid, 50, 50, 0, 0], CLIENT_SWF, 0) == command.CMD_STATUS_OK
	assert command.do_command(player, "place_stored_item", [bid, 45, 45, 0, 0], CLIENT_SWF, 0) == command.CMD_STATUS_OK
	assert store[str(uid)] == 7 and str(bid) in store and store[str(bid)] == 1
	assert any(it[0] == uid and it[1] == 50 for it in save["maps"][0]["items"])

	for body in ({"item_id": 99999999, "count": 1}, {"item_id": uid, "count": 0},
				 {"item_id": uid, "count": cheats.ADD_ITEM_MAX + 1}, {"item_id": "abc", "count": 1}):
		assert post(client, "add_item", body).status_code == 400
	assert store[str(uid)] == 7


# --- locks ----------------------------------------------------------------------------------------------------

def test_unlock_quests_and_reset_timers(client, player):
	save = save_of(player)
	ps, m = save["privateState"], save["maps"][0]
	ranks = copy.deepcopy(ps["questsRank"])
	isles = get_game_config()["globals"]["ISLE_ORDER"]

	data = ok(post(client, "unlock_quests"))
	assert ps["unlockedQuestIndex"] == len(isles) - 1
	assert ps["questsRank"] == ranks				# no invented stars
	assert data["state"]["quests"]["unlocked"] == len(isles)

	now = timestamp_now()
	m["lastQuestTimes"] = [now, now - 10, now - 20]
	m["questTimes"] = {"100000006": now}
	ok(post(client, "reset_quest_timers"))
	assert m["lastQuestTimes"] == [] and m["questTimes"] == {}
	assert_save_ok(player)


def test_unlock_land(client, player):
	m = save_of(player)["maps"][0]
	data = ok(post(client, "unlock_land"))
	assert sorted(m["expansions"]) == [7, 8, 9, 12, 13, 14, 17, 18, 19]
	assert data["state"]["land"] == {"owned": 9, "total": 9}
	ok(post(client, "unlock_land"))		# idempotent
	assert len(m["expansions"]) == 9
	assert_save_ok(player)


def test_survival(client, player):
	ps = save_of(player)["privateState"]
	now = timestamp_now()
	ps["survivalVidaTimeStamp"] = [now, now - 5]
	data = ok(post(client, "survival"))
	assert ps["survivalVidaTimeStamp"] == []
	assert all(ps["survivalMaps"][a] is not None for a in survival_arenas)
	assert data["state"]["survival"]["open"] == len(survival_arenas)
	assert data["state"]["survival"]["lives"] == cheats.SURVIVAL_LIVES + ps["survivalVidasExtra"]
	assert_save_ok(player)


# --- time -----------------------------------------------------------------------------------------------------

def test_fast_forward_like_time_machine(client, player):
	save = save_of(player)
	m, ps = save["maps"][0], save["privateState"]
	now = timestamp_now()
	m["items"][0][4] = now
	m["questTimes"] = {"100000006": now}
	ps["timeStampTakeCare"] = now
	ps["shieldEndTime"] = now + 10_000

	ok(post(client, "fast_forward", {"seconds": 3600}))
	assert m["items"][0][4] == now - 3600
	assert m["questTimes"]["100000006"] == now - 3600
	assert ps["timeStampTakeCare"] == now - 3600
	assert ps["shieldEndTime"] == now + 10_000		# the Time Machine does not touch the shield

	before = disk_save(player)
	assert post(client, "fast_forward", {"seconds": 7200}).status_code == 400
	assert disk_save(player) == before
	assert_save_ok(player)


def test_finish_queues_and_nests(client, player):
	save = save_of(player)
	ps = save["privateState"]
	unit = next(i for i in get_game_config()["items"] if i["type"] == "u")
	push_queued_unit(save, "7", int(unit["id"]))
	push_queued_unit(save, "7", int(unit["id"]))
	push_queued_unit(save, "8", int(unit["id"]))
	now = timestamp_now()
	for key in ("timeStampTakeCare", "timeStampTakeCareMonster", "riderTimeStamp", "timeStampTemple"):
		ps[key] = now

	data = ok(post(client, "finish_queues"))
	queues = ps["barracksQueues"]
	assert queues["7"]["ts"] == 0 and queues["7"]["amount"] == 2 and queues["8"]["ts"] == 0
	assert data["state"]["queues"]["waiting"] == 0 and data["state"]["queues"]["units"] == 3

	ok(post(client, "nests"))
	for key in ("timeStampTakeCare", "timeStampTakeCareMonster", "riderTimeStamp", "timeStampTemple"):
		assert ps[key] == 0
	assert_save_ok(player)


# --- pvp ------------------------------------------------------------------------------------------------------

def test_shield_and_pvp_reset(client, player):
	ps = save_of(player)["privateState"]
	now = timestamp_now()

	ok(post(client, "shield", {"action": "give"}))
	assert abs(ps["shieldEndTime"] - (now + cheats.SHIELD_GIVE_SECONDS)) <= 5
	ok(post(client, "shield", {"action": "give"}))
	assert abs(ps["shieldEndTime"] - (now + 2 * cheats.SHIELD_GIVE_SECONDS)) <= 5
	assert sessions.get_pvp_data(player)["shield"] == ps["shieldEndTime"]

	ok(post(client, "shield", {"action": "remove"}))
	assert ps["shieldEndTime"] == 0 and sessions.get_pvp_data(player)["shield"] == 0
	assert post(client, "shield", {"action": "explode"}).status_code == 400

	ps["shieldCooldown"] = now + 999
	ps["purchasedShields"] = [1, 2]
	ps["attacksSent"] = [{"time": now, "victim_id": "x"}]
	ok(post(client, "pvp_reset"))
	assert ps["shieldCooldown"] == 0 and ps["purchasedShields"] == [] and ps["attacksSent"] == []
	assert_save_ok(player)


# --- safety net -----------------------------------------------------------------------------------------------

def test_failed_cheat_restores_save(client, player, monkeypatch):
	save = save_of(player)
	before_mem = copy.deepcopy(save)
	before_disk = disk_save(player)

	def broken(p, seconds, time_machine=False):
		p["maps"][0]["coins"] = 1
		raise RuntimeError("boom")
	monkeypatch.setattr(cheats, "player_fast_forward", broken)
	assert post(client, "fast_forward", {"seconds": 3600}).status_code == 500
	assert save_of(player) is save and save == before_mem
	assert disk_save(player) == before_disk


def test_type_change_is_refused(client, player, monkeypatch):
	save = save_of(player)
	before_mem = copy.deepcopy(save)

	def bad_nests(p, _map, town_id, data):
		p["privateState"]["timeStampTakeCare"] = "soon"
		return "x"
	monkeypatch.setattr(cheats, "_cheat_nests", bad_nests)
	# the route keeps the function it was registered with: call _apply directly inside a request
	with server.app.test_request_context("/cheat/api/nests", method="POST", json={}):
		from flask import session as flasksession
		flasksession["USERID"] = player
		resp, status = cheats._apply("nests", bad_nests)
	assert status == 400 and "türü" in resp.get_json()["error"]
	assert save == before_mem


# --- page -----------------------------------------------------------------------------------------------------

def test_app_page_contains_panel(client, player):
	resp = client.get("/play/ruffle")
	html = resp.get_data(as_text=True)
	assert resp.status_code == 200
	assert 'id="cheat-panel"' in html and 'id="cp-root"' in html and "window.SE_CHEATS" in html
	assert "Uygulayınca oyunu yeniden yükle" in html


# ---- a save that could not be written is written by the game's retry (bug scan 2026-12-10) ----
def test_retry_writes_a_save_that_failed(client, player):
	"""Disk full: the packet is applied, the save write raises (the game gets a 500 and sends the packet again). The
	retry must not answer "success" without writing: it writes now, or fails again while the disk is full."""
	import errno, json, os, time
	import command
	save = sessions.session(player)
	path = os.path.join(sessions.SAVES_DIR, f"{player}.save.json")
	real = sessions._write_json_atomic
	def full(*a, **k):
		raise OSError(errno.ENOSPC, "No space left on device")
	pkt = {"ts": int(time.time()), "first_number": 900, "accessToken": "x", "tries": 1, "publishActions": "0",
		"commands": [{"cmd": "set_help_map", "args": ["RETRY_TEST_KEY"]}]}
	sessions._write_json_atomic = full
	try:
		with pytest.raises(OSError):
			command.command(player, pkt, CLIENT_SWF, 0)
		assert "RETRY_TEST_KEY" in save["privateState"]["helpMap"]		# applied in memory
		with pytest.raises(OSError):										# still full: no false "success"
			command.command(player, dict(pkt, tries=2), CLIENT_SWF, 0)
	finally:
		sessions._write_json_atomic = real
	assert command.command(player, dict(pkt, tries=3), CLIENT_SWF, 0) == command.CMD_STATUS_OK
	with open(path, encoding="utf-8") as f:
		assert "RETRY_TEST_KEY" in json.load(f)["privateState"]["helpMap"]
	assert save["privateState"]["helpMap"].count("RETRY_TEST_KEY") == 1	# applied once, not per try


# --- upgrade all walls (Berke 2026-12-12) ------------------------------------------------------------------

def _walls(save):
	return [it[0] for it in save["maps"][0]["items"] if it[0] in (34, 35, 36, 195, 196, 37)]


def test_upgrade_walls_one_level_and_to_the_top(client, player):
	save = sessions.session(player)
	m = save["maps"][0]
	m["level"] = 40
	m["stone"] = 100000
	m["wood"] = 100000
	for x, wid in enumerate((34, 36, 195, 196, 37)):
		m["items"].append([wid, 60 + x, 60, 0, 0, 0, [], {}])
	stone0, xp0 = m["stone"], m["xp"]

	ok(post(client, "upgrade_walls", {"mode": "one"}))
	assert sorted(_walls(save)) == sorted([35, 195, 196, 196, 37])		# I->II, III->IV, IV->V, V stays, door stays
	assert m["stone"] < stone0 and m["xp"] > xp0

	data = ok(post(client, "upgrade_walls", {"mode": "max"}))
	assert sorted(_walls(save)) == sorted([196, 196, 196, 196, 37])
	assert "duvar" in data["message"]

	resp = post(client, "upgrade_walls", {"mode": "max"})
	assert resp.status_code == 400 or resp.get_json()["ok"] is False		# nothing left to upgrade


def test_upgrade_walls_stops_when_resources_run_out(client, player):
	save = sessions.session(player)
	m = save["maps"][0]
	m["level"] = 40
	m["stone"] = 150		# Wall IV costs 100 stone, Wall V 225
	m["items"].append([36, 70, 70, 0, 0, 0, [], {}])
	data = ok(post(client, "upgrade_walls", {"mode": "max"}))
	assert 195 in _walls(save) and "Kaynak bitti" in data["message"]
