"""Long timers must survive closing the game: start them with the real command handlers, "close" (reload the
save from disk exactly like a fresh server start), move the clock 14 hours forward, "reopen" (the same calls
the game makes on load) and check nothing was lost or restarted.

Berke's report (2026-12-10): in the old version a 14-hour egg/nest step was gone after closing and reopening.

Run from the src folder:  ../venv/bin/python -m pytest tests/test_offline_progress.py -q
"""

import copy
import json
import os
import time
import uuid

import pytest

import server	# noqa: F401  (conftest.py sets SE_DATA_DIR / SE_APP_MODE first)
import sessions
import command
from bundle import SAVES_DIR
from constants import Constant
from get_player_info import get_player_info

CLIENT_SWF = "SocialEmpires1.4.07sec_fixed.swf"
HOURS_CLOSED = 14
BARRACKS_I = 38			# trains units; 3x3
SPEARMAN = 509			# trained in Barracks I, also a Soul Mixer recipe input
MILL_I = 5				# production building (activation 21600 s)
FREE_SPOTS = [(30, 30), (34, 30), (38, 30), (30, 34), (34, 34)]	# outside the starting buildings


@pytest.fixture()
def player():
	name = "Off" + uuid.uuid4().hex[:8]
	userid = sessions.new_village(name, False, None, "")
	save = sessions.session(userid)
	_map = save["maps"][0]
	for res in ("coins", "wood", "food", "stone"):
		_map[res] = 5_000_000
	save["playerInfo"]["cash"] = 100_000
	_map["level"] = 40
	sessions.save_session(userid)
	return userid


def send(userid, *cmds):
	"One packet like the client sends it; every command must be accepted."
	packet = {
		"ts": int(time.time()), "first_number": uuid.uuid4().int % 10**9, "accessToken": "x", "tries": 1,
		"publishActions": 0, "commands": [{"cmd": c, "args": a} for c, a in cmds],
	}
	status = command.command(userid, packet, CLIENT_SWF, 0)
	assert status == command.CMD_STATUS_OK, f"commands refused: {cmds}"


def close_and_reopen(userid, monkeypatch, hours=HOURS_CLOSED):
	"Throw away memory, advance the clock, load saves from disk and do what the game does when it opens."
	before = json.load(open(os.path.join(SAVES_DIR, f"{userid}.save.json"), encoding="utf-8"))
	future = time.time() + hours * 3600
	monkeypatch.setattr(time, "time", lambda: future)
	sessions.load_saved_villages()		# fresh server start
	info = get_player_info(userid, userid, 0)	# the client's first request after opening
	after = sessions.session(userid)
	return before, after, info


def test_dragon_and_monster_nest_steps_survive(player, monkeypatch):
	send(player, ("activate_dragon", ["g"]), ("next_step", [0]),
		("activate_monster", ["g"]), ("next_monster_step", [0]))
	before, after, _ = close_and_reopen(player, monkeypatch)
	for key in ("dragonNestActive", "stepNumber", "timeStampTakeCare",
				"monsterNestActive", "stepMonsterNumber", "timeStampTakeCareMonster"):
		assert after["privateState"][key] == before["privateState"][key], key
	assert after["privateState"]["stepNumber"] == 1 and after["privateState"]["timeStampTakeCare"] > 0
	assert after["privateState"]["stepMonsterNumber"] == 1


def test_rider_step_survives(player, monkeypatch):
	send(player, ("rider_select", [1]), ("rider_next_step", [1]))
	before, after, _ = close_and_reopen(player, monkeypatch)
	for key in ("riderNumber", "riderStepNumber", "riderTimeStamp"):
		assert after["privateState"][key] == before["privateState"][key], key
	assert after["privateState"]["riderStepNumber"] == 1 and after["privateState"]["riderTimeStamp"] > 0


def test_training_queue_survives_and_can_be_collected(player, monkeypatch):
	(bx, by) = FREE_SPOTS[0]
	send(player, ("buy", [BARRACKS_I, bx, by, 0, 0, 1, 1, "Unitat"]))
	send(player, ("push_queue_unit", [bx, by, BARRACKS_I, SPEARMAN, "7001", 1]),
		("push_queue_unit", [bx, by, BARRACKS_I, SPEARMAN, "7001", 1]))
	before, after, _ = close_and_reopen(player, monkeypatch)
	q_before = before["privateState"]["barracksQueues"]["7001"]
	q_after = after["privateState"]["barracksQueues"]["7001"]
	assert q_after == q_before and q_after["amount"] == 2
	# training done while closed: the client pops the units on load; both must be accepted
	send(player, ("pop_queue_unit", ["7001", bx + 4, by, BARRACKS_I]),
		("pop_queue_unit", ["7001", bx + 5, by, BARRACKS_I]))
	assert "7001" not in sessions.session(player)["privateState"]["barracksQueues"]
	units = [it for it in sessions.session(player)["maps"][0]["items"] if it[0] == SPEARMAN]
	assert len(units) >= 2


def test_soul_mixer_queue_survives(player, monkeypatch):
	(bx, by) = FREE_SPOTS[1]
	send(player, ("buy", [Constant.ID_BUILDING_SOUL_MIXER, bx, by, 0, 0, 1, 1, "Unitat"]))
	send(player, ("push_queue_unit", [bx, by, Constant.ID_BUILDING_SOUL_MIXER, SPEARMAN, "7002", 0]))
	before, after, _ = close_and_reopen(player, monkeypatch)
	assert after["privateState"]["barracksQueues"]["7002"] == before["privateState"]["barracksQueues"]["7002"]
	mixer = [it for it in after["maps"][0]["items"] if it[0] == Constant.ID_BUILDING_SOUL_MIXER]
	assert mixer and mixer[0][7].get("bq") == "7002"


def test_production_and_buildings_keep_their_timestamps(player, monkeypatch):
	(bx, by) = FREE_SPOTS[2]
	send(player, ("buy", [MILL_I, bx, by, 0, 0, 1, 1, "Unitat"]))
	send(player, ("activate", [bx, by, 0, MILL_I, 1]))
	before, after, _ = close_and_reopen(player, monkeypatch)
	def mill(save):
		return [it for it in save["maps"][0]["items"] if it[0] == MILL_I and it[1] == bx and it[2] == by][0]
	assert mill(after)[4] == mill(before)[4] and mill(after)[7].get("cp") == mill(before)[7].get("cp")
	# every item keeps position and timestamp across the reopen
	key = lambda it: (it[0], it[1], it[2], it[4])
	assert sorted(map(key, after["maps"][0]["items"])) == sorted(map(key, before["maps"][0]["items"]))


def test_resources_and_inventory_survive(player, monkeypatch):
	send(player, ("buy", [MILL_I, FREE_SPOTS[3][0], FREE_SPOTS[3][1], 0, 0, 0, 1, "Unitat"]))
	before, after, _ = close_and_reopen(player, monkeypatch)
	for res in ("coins", "wood", "food", "stone", "xp", "level"):
		assert after["maps"][0][res] == before["maps"][0][res], res
	assert after["maps"][0]["store"] == before["maps"][0]["store"]
	assert after["playerInfo"]["cash"] == before["playerInfo"]["cash"]


def test_daily_bonus_popup_once_per_day(player, monkeypatch):
	"The login bonus popup shows once a day, not after every reload (reloads happen after each cheat too)."
	save = sessions.session(player)
	save["privateState"]["_tsNewDailyBonus"] = int(time.time()) - 86400	# last bonus: yesterday
	get_player_info(player, player, 0)	# opening the game on a new day
	assert save["privateState"]["showDailyBonus"] == 1
	send(player, ("game_status", ["MapLoaded", "INIT", "unknown"]))	# the client claims it on map load
	assert save["privateState"]["showDailyBonus"] == 0
	assert save["privateState"]["lastDayRewarded"] == save["privateState"]["numDayLogged"]
	get_player_info(player, player, 0)	# reload the same day: no popup again
	assert save["privateState"]["showDailyBonus"] == 0
	future = time.time() + 86400	# next day: the popup is back
	monkeypatch.setattr(time, "time", lambda: future)
	get_player_info(player, player, 0)
	assert save["privateState"]["showDailyBonus"] == 1


def test_days_change_at_local_midnight():
	"Days (login bonus streak) are counted from local midnight, not from UTC midnight."
	import datetime
	import daily_bonus
	today = datetime.datetime.now().replace(hour=0, minute=1, second=0, microsecond=0)
	just_after_midnight = int(today.timestamp())
	just_before_midnight = int((today - datetime.timedelta(minutes=2)).timestamp())
	evening = int(today.replace(hour=23, minute=50).timestamp())
	assert daily_bonus._check_login_ts(just_before_midnight, just_after_midnight) == 1
	assert daily_bonus._check_login_ts(just_after_midnight, evening) == 0
	assert daily_bonus._check_login_ts(just_before_midnight, evening) == 1
	assert daily_bonus._check_login_ts(just_after_midnight - 3 * 86400, just_after_midnight) == 3
