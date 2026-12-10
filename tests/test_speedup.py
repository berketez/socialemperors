"""Paid speed-up (cheats.py /cheat/api/speedup), opened by the game's own "finish now / get now" buttons:
Soul Mixer and training queues, dragon / monster nest, dragon rider, Bahamut temple. Paid with the player's own cash
at the game's rate (1 cash per hour): 4 hours cost 4, 8 hours twice that; "finish now" never costs more than the
game's button asked. The save keeps the types the client reads and loads again.

Run from the src folder:  ../venv/bin/python -m pytest tests/test_speedup.py -q
"""

import uuid

import pytest

import server	# noqa: E402  (conftest.py sets SE_DATA_DIR / SE_APP_MODE first)
import sessions
import cheats
from constants import Constant
from engine import timestamp_now, push_queued_unit, get_nest, get_rider, get_sb_temple
from get_game_config import get_item_from_id
from get_player_info import get_player_info

CLIENT_SWF = "SocialEmpires1.4.07sec_fixed.swf"
SOUL_UNIT = 641			# Golden Golem: sm_training_time 83000 s (about 23 hours) in the Soul Mixer
BARRACKS = 38			# Barracks I
BARRACKS_UNIT = 500		# Villager I: training_time 5 s


@pytest.fixture()
def client():
	server.app.config["TESTING"] = True
	with server.app.test_client() as c:
		yield c


@pytest.fixture()
def player(client):
	resp = client.post("/reg/new", data={
		"playername": "Speed" + uuid.uuid4().hex[:8], "AVATAR": "", "GAMEVERSION": CLIENT_SWF, "RUNNER": "RUFFLE",
	})
	assert resp.status_code == 302
	with client.session_transaction() as sess:
		return sess["USERID"]


def _add_queue(save, building_id, bq, unit_id, count=1, started=None):
	_map = save["maps"][0]
	_map["items"].append([building_id, 30 + int(bq), 30, 0, timestamp_now(), 0, [], {"bq": str(bq)}])
	for _ in range(count):
		push_queued_unit(save, str(bq), unit_id)
	if started is not None:
		save["privateState"]["barracksQueues"][str(bq)]["ts"] = started
	return save["privateState"]["barracksQueues"][str(bq)]


def _speed(client, kind, ref, hours, price=None):
	body = {"kind": kind, "ref": str(ref), "hours": hours}
	if price is not None:
		body["price"] = price
	return client.post("/cheat/api/speedup", json=body)


def test_lists_every_timer_soul_mixer_first(client, player):
	save = sessions.session(player)
	now = timestamp_now()
	_add_queue(save, BARRACKS, 4, BARRACKS_UNIT, count=3, started=now)
	_add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT, started=now)
	save["privateState"][get_nest("dragon")["ts"]] = now - 3600		# 6 h step, 1 h gone
	save["privateState"][get_rider()["ts"]] = 0						# ready: not listed

	data = client.get("/cheat/api/speedup").get_json()
	assert data["ok"] and data["rate"] == cheats.SPEEDUP_COST_PER_HOUR == 1
	assert data["steps"] == [1, 4, 8, 24] and data["cash"] == save["playerInfo"]["cash"]
	kinds = [(t["kind"], t["ref"]) for t in data["timers"]]
	assert kinds[0] == ("queue", "5") and ("queue", "4") in kinds and ("dragonNest", "") in kinds
	assert ("rider", "") not in kinds
	soul = data["timers"][0]
	sm_time = int(get_item_from_id(SOUL_UNIT)["sm_training_time"])
	assert soul["soulmixer"] and soul["title"] == "Soul Mixer" and soul["detail"] == "Golden Golem"
	assert sm_time - 2 <= soul["remaining"] <= sm_time
	assert soul["finish_cost"] == -(-soul["remaining"] // 3600)		# started hours, like the game's SPEED UP
	nest = next(t for t in data["timers"] if t["kind"] == "dragonNest")
	assert nest["title"] == "Ejderha yuvası" and 5 * 3600 - 2 <= nest["remaining"] <= 5 * 3600


def test_steps_cost_hours_and_move_the_timer(client, player):
	save = sessions.session(player)
	save["playerInfo"]["cash"] = 100
	start = timestamp_now()
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT, started=start)

	data = _speed(client, "queue", 5, 4).get_json()
	assert data["ok"], data
	assert save["playerInfo"]["cash"] == 96 and queue["ts"] == start - 4 * 3600
	assert "4 nakit" in data["message"] and "Golden Golem" in data["message"]

	data = _speed(client, "queue", 5, 8).get_json()		# 8 hours = twice the price of 4
	assert data["ok"], data
	assert save["playerInfo"]["cash"] == 88 and queue["ts"] == start - 12 * 3600

	remaining = int(get_item_from_id(SOUL_UNIT)["sm_training_time"]) - 12 * 3600
	data = _speed(client, "queue", 5, "finish").get_json()
	assert data["ok"], data
	assert queue["ts"] == 0 and 88 - save["playerInfo"]["cash"] in (-(-remaining // 3600), -(-remaining // 3600) + 1)

	# written to disk and the game route still loads it, queue done (ts 0 -> the client finishes it on load)
	info = get_player_info(player, player, 0)
	assert info["result"] == "ok"
	assert info["privateState"]["barracksQueues"]["5"]["ts"] == 0
	resp = _speed(client, "queue", 5, 1)		# nothing left to speed up
	assert resp.status_code == 400 and "bitmiş" in resp.get_json()["error"]


def test_old_bq_field_still_works(client, player):
	save = sessions.session(player)
	save["playerInfo"]["cash"] = 50
	start = timestamp_now()
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT, started=start)
	assert client.post("/cheat/api/speedup", json={"bq": "5", "hours": 1}).get_json()["ok"]
	assert queue["ts"] == start - 3600 and save["playerInfo"]["cash"] == 49


@pytest.mark.parametrize("kind,key,step", [
	("dragonNest", get_nest("dragon")["ts"], 6 * 3600),
	("monsterNest", get_nest("monster")["ts"], 6 * 3600),
	("rider", get_rider()["ts"], 15 * 3600),
	("temple", get_sb_temple()["ts"], 6 * 3600),
])
def test_nest_rider_temple_timers(client, player, kind, key, step):
	save = sessions.session(player)
	ps = save["privateState"]
	save["playerInfo"]["cash"] = 100
	start = timestamp_now() - 3600			# one hour of the step gone
	ps[key] = start

	data = _speed(client, kind, "", 1, price=15).get_json()
	assert data["ok"], data
	assert ps[key] == start - 3600 and save["playerInfo"]["cash"] == 99

	# "finish now": the game's button asked 15 -> never more than that (and not more than the hours left)
	left_hours = -(-(step - 2 * 3600) // 3600)
	data = _speed(client, kind, "", "finish", price=15).get_json()
	assert data["ok"], data
	assert ps[key] == 0 and save["playerInfo"]["cash"] == 99 - min(15, left_hours)
	assert get_player_info(player, player, 0)["result"] == "ok"


def test_finish_price_from_the_game_button_caps_steps(client, player):
	"Dragon nest 'get now' for 3 cash: a 4 hour step (4 cash) would cost more, so it is charged as finishing (3)."
	save = sessions.session(player)
	ps = save["privateState"]
	save["playerInfo"]["cash"] = 20
	ps[get_nest("dragon")["ts"]] = timestamp_now() - 600
	data = _speed(client, "dragonNest", "", 4, price=3).get_json()
	assert data["ok"], data
	assert ps[get_nest("dragon")["ts"]] == 0 and save["playerInfo"]["cash"] == 17 and "hemen bitirildi" in data["message"]


def test_step_longer_than_remaining_costs_only_finish(client, player):
	save = sessions.session(player)
	save["playerInfo"]["cash"] = 100
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT,
		started=timestamp_now() - int(get_item_from_id(SOUL_UNIT)["sm_training_time"]) + 2 * 3600 - 60)
	data = _speed(client, "queue", 5, 24).get_json()		# 24 h asked, 2 h left -> priced as finish (2 cash)
	assert data["ok"], data
	assert queue["ts"] == 0 and save["playerInfo"]["cash"] == 98


def test_refusals_change_nothing(client, player):
	save = sessions.session(player)
	save["playerInfo"]["cash"] = 3
	start = timestamp_now()
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT, started=start)

	for hours in (5, "4", True, None, 0):
		resp = _speed(client, "queue", 5, hours)
		assert resp.status_code == 400 and not resp.get_json()["ok"], hours
	for price in (-1, "15", True, cheats.SPEEDUP_MAX_PRICE + 1):
		resp = _speed(client, "queue", 5, 1, price=price)
		assert resp.status_code == 400 and "fiyat" in resp.get_json()["error"], price
	assert _speed(client, "volcano", "", 1).status_code == 400
	resp = _speed(client, "queue", 99, 4)
	assert resp.status_code == 400 and "bulunamadı" in resp.get_json()["error"]
	resp = _speed(client, "rider", "", 1)		# rider not training
	assert resp.status_code == 400
	resp = _speed(client, "queue", 5, 4)		# 4 cash needed, 3 there
	assert resp.status_code == 400 and "Yeterli nakit yok" in resp.get_json()["error"]
	assert save["playerInfo"]["cash"] == 3 and queue["ts"] == start


def test_needs_login_and_json(client):
	assert client.get("/cheat/api/speedup").status_code == 401
	assert client.post("/cheat/api/speedup", data="bq=5").status_code == 415


def test_game_page_wiring(client, player):
	page = client.get("/play/ruffle").get_data(as_text=True)
	assert 'id="se-speed"' in page and "openFor" in page and "speedUp:" in page
	# the "Uygulama" card (game's gear / ⌘,) replaced the HTML top bar; no separate speed-up button any more
	assert 'id="se-settings"' in page and 'id="se-bar"' not in page and 'data-act="speedup"' not in page
	assert "gameOptions" in page and "toggleFullScreen" in page and "openSettings" in page


# --- the game's own command: the widescreen client applies the speed-up itself, no reload --------------------------

import command
from speedup import cmd_speed_up_timer


def _cmd(save, *args):
	return cmd_speed_up_timer(save, "speed_up_timer", list(args), CLIENT_SWF, 0)


def test_command_moves_the_timer_five_times_in_a_row(client, player):
	save = sessions.session(player)
	save["playerInfo"]["cash"] = 100
	start = timestamp_now()
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT, started=start)
	for i in range(1, 6):
		assert _cmd(save, "queue", "5", 3600, 1, 0)
		assert queue["ts"] == start - i * 3600 and save["playerInfo"]["cash"] == 100 - i
	# ActionScript numbers arrive as floats
	assert _cmd(save, "queue", "5", 4 * 3600.0, 4.0, 0)
	assert queue["ts"] == start - 9 * 3600 and save["playerInfo"]["cash"] == 91


def test_command_finish_and_nest_price(client, player):
	save = sessions.session(player)
	ps = save["privateState"]
	save["playerInfo"]["cash"] = 50
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT, started=timestamp_now())
	remaining = int(get_item_from_id(SOUL_UNIT)["sm_training_time"])
	assert _cmd(save, "queue", "5", remaining, -(-remaining // 3600), 0)		# finish = the rest, at the hourly price
	assert queue["ts"] == 0 and save["playerInfo"]["cash"] == 50 - (-(-remaining // 3600))

	key = get_nest("dragon")["ts"]
	ps[key] = timestamp_now() - 3600			# 5 h left in a 6 h step
	cash = save["playerInfo"]["cash"]
	assert _cmd(save, "dragonNest", "", 5 * 3600, 3, 0)	# the game's "get now 3": cheaper than 5 hours, accepted
	assert ps[key] == 0 and save["playerInfo"]["cash"] == cash - 3


def test_command_refusals_change_nothing(client, player):
	save = sessions.session(player)
	save["playerInfo"]["cash"] = 2
	start = timestamp_now()
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT, started=start)
	assert not _cmd(save, "queue", "5", 3600, 5, 0)			# dearer than the game's rate
	assert not _cmd(save, "queue", "5", 3 * 3600, 3, 0)		# not enough cash
	assert not _cmd(save, "queue", "9", 3600, 1, 0)			# no such queue
	assert not _cmd(save, "volcano", "", 3600, 1, 0)
	assert not _cmd(save, "queue", "5", 0, 0, 0)
	assert not _cmd(save, "queue", "5", "abc", 1, 0)
	assert not cmd_speed_up_timer(save, "speed_up_timer", ["queue", "5", 3600, 1, 1], CLIENT_SWF, 0)	# other town
	assert not _cmd(save, "rider", "", 3600, 1, 0)			# rider not training
	assert queue["ts"] == start and save["playerInfo"]["cash"] == 2


def test_command_is_in_the_game_command_table(client, player):
	save = sessions.session(player)
	save["playerInfo"]["cash"] = 10
	start = timestamp_now()
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT, started=start)
	assert command.commands["speed_up_timer"] is cmd_speed_up_timer
	assert command.do_command(player, "speed_up_timer", ["queue", "5", 3600, 1, 0], CLIENT_SWF, 0) == command.CMD_STATUS_OK
	assert queue["ts"] == start - 3600 and save["playerInfo"]["cash"] == 9


def test_command_finish_priced_a_moment_ago_is_accepted(client, player):
	"""The window priced 'finish now' from the time shown when it opened (3601 s = 2 cash); a second later the server
	has 3599 s left. The client already took the cash, so the server must not refuse (a refusal reloads the game)."""
	save = sessions.session(player)
	save["playerInfo"]["cash"] = 10
	per_unit = int(get_item_from_id(SOUL_UNIT)["sm_training_time"])
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 5, SOUL_UNIT, started=timestamp_now() - per_unit + 3599)
	assert _cmd(save, "queue", "5", 3601, 2, 0)
	assert queue["ts"] == 0 and save["playerInfo"]["cash"] == 8


# ---- a unit coming out moves the queue on (bug scan 2026-12-10) ----
import speedup

LONG_UNIT = 720			# Chock Nurris: training_time 15000 s


def _pop(player, bq, building):
	return command.do_command(player, "pop_queue_unit", [str(bq), 40, 40, building], CLIENT_SWF, 0)


def test_speed_up_after_a_barracks_unit_came_out(client, player):
	"""Barracks: the client makes the units one after another from ts (unit k ready at ts + k*T, BuildingQueueData.setData)
	and starts the next one when a unit comes out. pop_queue_unit left ts where it was, so the save ended the line a unit
	early: the next speed-up was refused as "already done" (CMDERR, the game reloads), and after a reload a unit was
	ready for free."""
	save = sessions.session(player)
	save["playerInfo"]["cash"] = 100
	T = int(get_item_from_id(LONG_UNIT)["training_time"])
	now = timestamp_now()
	queue = _add_queue(save, BARRACKS, 7, LONG_UNIT, count=2, started=now - T - 60)	# the first one was due a minute ago
	assert _pop(player, 7, BARRACKS) == command.CMD_STATUS_OK
	assert queue["amount"] == 1 and queue["ts"] == now - 60		# the second one started when the first was due
	assert speedup.find_row(save, "queue", "7", now)["remaining"] == T - 60
	assert _cmd(save, "queue", "7", 3600, 1, 0)						# 1 hour: accepted, the unit is not done yet
	assert queue["ts"] == now - 60 - 3600 and save["playerInfo"]["cash"] == 99


def test_soul_mixer_next_unit_starts_when_collected(client, player):
	"Soul Mixer: the client starts the next unit when the finished one is collected (buildingUnitComplete)."
	save = sessions.session(player)
	per_unit = int(get_item_from_id(SOUL_UNIT)["sm_training_time"])
	queue = _add_queue(save, Constant.ID_BUILDING_SOUL_MIXER, 8, SOUL_UNIT, count=2, started=timestamp_now() - per_unit - 5000)
	before = timestamp_now()
	assert _pop(player, 8, Constant.ID_BUILDING_SOUL_MIXER) == command.CMD_STATUS_OK
	assert queue["amount"] == 1 and before <= queue["ts"] <= timestamp_now()


def test_finished_queue_is_not_listed(client, player):
	"ts 0 (finished with 'finish now', units not out yet): nothing to speed up, not offered as '1 dk · 0 nakit'."
	save = sessions.session(player)
	_add_queue(save, BARRACKS, 9, LONG_UNIT, count=2, started=0)
	assert speedup.find_row(save, "queue", "9", timestamp_now()) is None
