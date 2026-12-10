"""Home-map quest chain ("quests in map", Config.NUM_QUESTS = 30): the server side of its commands.

Who places a chapter camp (checked 2026-12-10 against the decompiled clients and in the game):
- 0.9.26b: MapInitializer.Init (NORMAL) calls spawnInit() -> cleanBorderTiles(); spawnQuestInMap(currentQuestId)
  when the 4 h timer is over and no treasure/prisoner is on the map. The client spawns the camp itself and sends
  one free "buy" per element; the server only stores them.
- 1.0.1 ... 1.4.07: that call is gone. spawnInit() still wipes the outer ring of land tiles on every load
  (every building/enemy there is sold with reason CLEAN_<chapter>) and nothing spawns a chapter. A camp the
  server writes into the save (all spawn functions put it on that ring) is sold back on the first load.
  The quest-chain client patch (questchain/ next to src) brings the 0.9.26b start back.

These tests pin the commands of that flow, all real 1.4.07/0.9.26b client commands: the free buys of a camp
(no xp: the client adds none for them), the CLEAN sells, the TREASURE sell of the prisoner, collect_treasure
with its 4 h timer and the setCorrectQuest skip. The camp is the chapter-0 princess camp of
villages/initial1407.json.

Run from the src folder:  ../venv/bin/python -m pytest tests/test_map_quests.py -q
"""

import json
import os
import uuid

import pytest

import server	# noqa: F401  (conftest.py sets SE_DATA_DIR / SE_APP_MODE first)
import sessions
from bundle import VILLAGES_DIR
from command import do_command, CMD_STATUS_OK, CMD_STATUS_FAIL
from engine import timestamp_now, TIMER_OGRES_VILLAGE
from get_game_config import get_item_from_id
from get_player_info import get_player_info

CLIENT_SWF = "SocialEmpires1.4.07sec_fixed.swf"
TOWN = 0
CAMP_TILE = 21					# land tile of the princess camp in initial1407.json
CAMP_IDS = {305, 291, 83, 135, 525}	# Troll Wall II, Troll Tower I, Prisoner Princess, Troll Cave, Small Troll
PRINCESS = 83
RESOURCE_KEYS = ("coins", "wood", "stone", "food")


def _land_tile(x, y):
	"Base.as / IsoEngine.getLargeTile: 5x5 land tiles of 20x20."
	return (y // 20) * 5 + (x // 20) + 1


def _princess_camp():
	with open(os.path.join(VILLAGES_DIR, "initial1407.json"), encoding="utf-8") as f:
		village = json.load(f)
	return [it for it in village["maps"][0]["items"] if it[0] in CAMP_IDS and _land_tile(it[1], it[2]) == CAMP_TILE]


def _cmd(userid, cmd, args):
	return do_command(userid, cmd, args, CLIENT_SWF, TOWN)


def _camp_counts(_map):
	counts = {}
	for it in _map["items"]:
		if it[0] in CAMP_IDS and _land_tile(it[1], it[2]) == CAMP_TILE:
			counts[it[0]] = counts.get(it[0], 0) + 1
	return counts


def _buy_free(userid, item):
	"MapInitializer.buyElementNoResources: [id, tx, ty, frame, townID, PARAM_DONT_MODIFY_RESOURCES, 1, type]"
	item_id, x, y = item[0], item[1], item[2]
	return _cmd(userid, "buy", [item_id, x, y, 0, TOWN, 1, 1, get_item_from_id(item_id)["type"]])


@pytest.fixture()
def client():
	server.app.config["TESTING"] = True
	with server.app.test_client() as c:
		yield c


@pytest.fixture()
def player(client):
	"A new empire on the tutorial path (villages/initial.json, no camp)."
	resp = client.post("/reg/new", data={
		"playername": "Quest" + uuid.uuid4().hex[:8], "AVATAR": "", "GAMEVERSION": CLIENT_SWF, "RUNNER": "RUFFLE",
	})
	assert resp.status_code == 302
	with client.session_transaction() as sess:
		return sess["USERID"]


def test_princess_camp_of_initial1407_is_the_client_layout():
	"""spawnPrincessVillage (QuestsInMap.as:254) at level 1, centre (12, 90): 15x15 Troll Wall II ring without the
	bottom row, one Troll Tower I in the middle of the bottom row, the princess, 2 caves and 3 units inside."""
	camp = _princess_camp()
	counts = {}
	for it in camp:
		counts[it[0]] = counts.get(it[0], 0) + 1
	assert counts == {305: 41, 291: 1, PRINCESS: 1, 135: 2, 525: 3}
	walls = {(it[1], it[2]) for it in camp if it[0] == 305}
	top = {(x, 83) for x in range(5, 20)}
	sides = {(x, y) for x in (5, 19) for y in range(84, 97)}
	assert walls == top | sides
	assert [(it[1], it[2]) for it in camp if it[0] == 291] == [(12, 97)]
	inside = [it for it in camp if it[0] in (PRINCESS, 135, 525)]
	assert all(5 <= it[1] <= 19 and 83 <= it[2] <= 97 for it in inside)
	# the ring is on the border: the 1.4.07 client's cleanBorderTiles() covers it
	assert all(it[1] < 20 or it[1] >= 80 or it[2] < 20 or it[2] >= 80 for it in camp)


def test_free_camp_buys_are_stored_and_clean_sells_remove_them(player):
	save = sessions.session(player)
	_map = save["maps"][TOWN]
	before = {r: _map[r] for r in RESOURCE_KEYS}
	camp = _princess_camp()

	for item in camp:
		assert _buy_free(player, item) == CMD_STATUS_OK
	assert _camp_counts(_map) == {305: 41, 291: 1, PRINCESS: 1, 135: 2, 525: 3}
	assert {r: _map[r] for r in RESOURCE_KEYS} == before

	# what the 1.4.07 client sends for every element on the outer ring on each home-map load
	for item in camp:
		assert _cmd(player, "sell", [item[1], item[2], item[0], TOWN, 1, "CLEAN_0"]) == CMD_STATUS_OK
	assert _camp_counts(_map) == {}
	assert {r: _map[r] for r in RESOURCE_KEYS} == before


def test_free_camp_buys_do_not_add_xp(player):
	"""MapInitializer.buyElementNoResources sends is_free = PARAM_DONT_MODIFY_RESOURCES (1) and the client adds no
	xp for it. The server used to add the item's xp anyway: +2 per Troll Wall II, +13 per Troll Tower I (seen in the
	game with 0.9.26b: server xp 125 -> 220 after the princess camp, the client still showed 125)."""
	_map = sessions.session(player)["maps"][TOWN]
	xp = _map["xp"]
	for item in _princess_camp():
		assert _buy_free(player, item) == CMD_STATUS_OK
	assert _map["xp"] == xp
	assert _cmd(player, "buy", [601, 2, 2, 0, TOWN, 1, 1, "u"]) == CMD_STATUS_OK	# Rhino Rider (xp 80), idle trolls
	assert _map["xp"] == xp


def test_paid_purchase_still_adds_xp(player):
	"CommandManager.buy (the player's own purchase, is_free 0) takes the cost and adds the item's xp in the client."
	_map = sessions.session(player)["maps"][TOWN]
	xp, wood = _map["xp"], _map["wood"]
	item = get_item_from_id(35)		# Wall II: 15 wood, xp 2
	assert _cmd(player, "buy", [35, 60, 60, 0, TOWN, 0, 1, "b"]) == CMD_STATUS_OK
	assert _map["xp"] == xp + int(item["xp"]) == xp + 2
	assert _map["wood"] == wood - int(item["cost"]) == wood - 15


def test_freeing_the_princess_and_collect_treasure(player):
	_map = sessions.session(player)["maps"][TOWN]
	assert _map["idCurrentTreasure"] == 0 and _map["timestampLastTreasure"] == 0
	assert _buy_free(player, [PRINCESS, 15, 87]) == CMD_STATUS_OK
	coins, xp = _map["coins"], _map["xp"]

	# IsoElement.collect on the prisoner: sell [tx, ty, id, townID, 0, SELL_REASON_TREASURE], then finalizeQuest
	assert _cmd(player, "sell", [15, 87, PRINCESS, TOWN, 0, "TREASURE"]) == CMD_STATUS_OK
	assert not [it for it in _map["items"] if it[0] == PRINCESS]
	assert _map["coins"] == coins		# Prisoner Princess costs 0: no sell refund

	_map["currentQuestVars"] = {"spawned": True}
	now = timestamp_now()
	assert _cmd(player, "collect_treasure", [250, 50, 1, 0, 0, TOWN]) == CMD_STATUS_OK	# level <= 5 reward
	assert _map["idCurrentTreasure"] == 1
	assert abs(_map["timestampLastTreasure"] - now) <= 5
	assert _map["currentQuestVars"] == {}
	assert (_map["coins"], _map["xp"]) == (coins + 250, xp + 50)

	# the next chapter only after Config.TIMER_OGRES_VILLAGE (4 h)
	assert TIMER_OGRES_VILLAGE == 4 * 3600
	assert _cmd(player, "collect_treasure", [250, 50, 2, 0, 0, TOWN]) == CMD_STATUS_FAIL
	assert _map["idCurrentTreasure"] == 1 and _map["coins"] == coins + 250
	_map["timestampLastTreasure"] -= TIMER_OGRES_VILLAGE
	assert _cmd(player, "collect_treasure", [250, 50, 2, 0, 0, TOWN]) == CMD_STATUS_OK
	assert _map["idCurrentTreasure"] == 2


def test_collect_treasure_for_another_town_is_refused(player):
	_map = sessions.session(player)["maps"][TOWN]
	assert do_command(player, "collect_treasure", [250, 50, 1, 0, 0, 1], CLIENT_SWF, TOWN) == CMD_STATUS_FAIL
	assert _map["idCurrentTreasure"] == 0


def test_set_correct_quest_skip_only_moves_the_chapter(player):
	"MapInitializer.setCorrectQuest(9, true) on a human map sends collect_treasure [0, 0, 10, 0, 0, town]."
	_map = sessions.session(player)["maps"][TOWN]
	assert _map["race"] == "h"
	ts = timestamp_now() - 100
	_map.update(idCurrentTreasure=9, timestampLastTreasure=ts, currentQuestVars={"k": 1})
	coins = _map["coins"]
	assert _cmd(player, "collect_treasure", [0, 0, 10, 0, 0, TOWN]) == CMD_STATUS_OK
	assert _map["idCurrentTreasure"] == 10
	assert _map["timestampLastTreasure"] == ts and _map["currentQuestVars"] == {"k": 1} and _map["coins"] == coins


@pytest.mark.xfail(strict=True, reason="QuestsInMap.finalizeQuest gives 0 gold / 0 xp at exactly level 26 "
	"(<= 25 and > 26 branches); cmd_collect_treasure takes that for a setCorrectQuest skip and neither starts "
	"the 4 h timer nor clears currentQuestVars")
def test_zero_reward_finish_at_level_26_starts_the_timer(player):
	_map = sessions.session(player)["maps"][TOWN]
	_map.update(level=26, idCurrentTreasure=4, timestampLastTreasure=0, currentQuestVars={"spawned": True})
	assert _cmd(player, "collect_treasure", [0, 0, 5, 0, 0, TOWN]) == CMD_STATUS_OK
	assert _map["idCurrentTreasure"] == 5
	assert _map["timestampLastTreasure"] > 0 and _map["currentQuestVars"] == {}


def test_save_loads_with_the_chapter_fields_the_client_reads(player):
	_map = sessions.session(player)["maps"][TOWN]
	for item in _princess_camp():
		_buy_free(player, item)
	_map["timestampLastTreasure"] = 0
	assert _cmd(player, "collect_treasure", [250, 50, 1, 0, 0, TOWN]) == CMD_STATUS_OK

	resp = get_player_info(player, player, TOWN)
	json.dumps(resp)
	m = resp["map"]
	# Base.as:1777 / PlayerStatus.as:612
	assert type(m["idCurrentTreasure"]) is int and m["idCurrentTreasure"] == 1
	assert type(m["timestampLastTreasure"]) is int
	assert isinstance(m["currentQuestVars"], dict)
	assert _camp_counts(m)[305] == 41
