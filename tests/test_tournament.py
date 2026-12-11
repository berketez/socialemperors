"""Tournament mode (tournament.py): the whole flow through the real routes, signed like the 1.4.07 client signs
(Crypto.constructHashAndPayload), commands through command.php, and the save reloaded from disk.

Run from the src folder:  ../venv/bin/python -m pytest tests/test_tournament.py -q
"""

import copy
import json
import os
import random
import time
import uuid
from collections import Counter

import pytest

import server	# noqa: F401  (conftest.py sets SE_DATA_DIR / SE_APP_MODE first)
import sessions
import tournament
from bundle import SAVES_DIR, VILLAGES_DIR
from get_game_config import get_game_config
from get_player_info import get_player_info
from server_hmac import construct_hash_and_payload, check_hmac
from version import migrate_loaded_save

CLIENT_SWF = "SocialEmpires1.4.07sec_fixed.swf"
SRV = "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/"
GOLD_TYPE = "3"		# BEGINNERS: gold entry, gold + unit prize
CASH_TYPE = "2"		# ADVANCED: cash entry
WEEKLY_TYPE = "8"	# WEEKLY GOLD
WEAK_UNIT = 509		# Spearman


# --- fixtures and helpers -------------------------------------------------------------------------------------

@pytest.fixture()
def client():
	server.app.config["TESTING"] = True
	with server.app.test_client() as c:
		yield c


@pytest.fixture()
def player(client):
	"A level 20 empire registered through the real route (the test client keeps the Flask session)."
	name = "Tour" + uuid.uuid4().hex[:8]
	resp = client.post("/reg/new", data={"playername": name, "AVATAR": "", "GAMEVERSION": CLIENT_SWF, "RUNNER": "RUFFLE"})
	assert resp.status_code == 302
	with client.session_transaction() as sess:
		userid = sess["USERID"]
	save = sessions.session(userid)
	save["maps"][0]["level"] = 20
	save["maps"][0]["coins"] = 1_000_000
	save["playerInfo"]["cash"] = 1_000
	sessions.save_session(userid)
	return userid


def cfg():
	return get_game_config()


def types():
	return cfg()["tournament_type"]


def strong_team():
	"The 20 strongest units the client allows (10 dragons/gods/colossi at most)."
	allowed = [int(i["id"]) for i in cfg()["items"] if i["type"] == "u" and tournament.unit_allowed(int(i["id"]))]
	return tournament.build_team(Counter({u: 20 for u in allowed}))


def weak_team():
	"One spearman."
	return [WEAK_UNIT] + [0] * 19


def svc(client, userid, name, body, status=200):
	"A tournaments/<name>.php call signed like the client; returns json['data'] of the signed answer."
	resp = client.post(SRV + f"tournaments/{name}.php", query_string={"USERID": userid, "user_key": "", "language": "en"},
		data={"data": construct_hash_and_payload(body)})
	assert resp.status_code == status, resp.get_data(as_text=True)
	if status != 200:
		return None
	payload, correct = check_hmac(resp.get_data(as_text=True))
	assert correct, "answer not signed with the client's key"
	assert set(payload) == {"data"}
	return payload["data"]


def send(client, userid, *cmds, ok=True):
	"One command.php packet like the client sends it."
	packet = {
		"ts": int(time.time()), "first_number": uuid.uuid4().int % 10**9, "accessToken": "x", "tries": 1,
		"publishActions": 0, "commands": [{"cmd": c, "args": a} for c, a in cmds],
	}
	resp = client.post(SRV + "command.php", query_string={"USERID": userid, "user_key": "", "language": "en", "client_id": "1"},
		data={"data": construct_hash_and_payload(packet)})
	assert (resp.status_code == 200) == ok, (cmds, resp.get_data(as_text=True))


def set_team(client, userid, team, formation=0):
	send(client, userid, ("set_attack_team", ["tournament", json.dumps(team), formation]))


def pay(client, userid, type_id, private=0):
	d = types()[type_id]
	send(client, userid, ("tournament_substract_resources", [d["resource_type"], d["cost"], type_id, private]))


def join(client, userid, type_id, team, formation=0):
	"What TournamentManager.joinTournament does: substract command, then the service."
	pay(client, userid, type_id)
	return svc(client, userid, "join_tournament", {"user_id": userid, "tournament_type_id": type_id, "category": 1,
		"team": team, "tournament_id": "", "flashSubResources": 1, "formation": formation})


def play(client, userid, t, victim_id, won, points):
	assert svc(client, userid, "start_tournament_match", {"user_id": userid, "victim_id": victim_id, "tournament_id": t["tournament_id"]})["result"] == "OK"
	assert svc(client, userid, "finish_tournament_match", {"user_id": userid, "victim_id": victim_id, "attacker_won": won,
		"attacker_points": f"{points:.2f}", "victim_points": 0, "tournament_id": t["tournament_id"]})["result"] == "OK"
	send(client, userid, ("end_tournament_match", [1 if won else 0]))


def info(client, userid):
	return svc(client, userid, "get_tournament_info", {"user_id": userid})


def client_scoreboard(t):
	"TournamentPlayerData + TournamentResultTabResults.getScoreBoard, as the client computes them."
	rows = []
	for p in t["players"]:
		score = round(sum(float(m["attacker_points"]) for m in p["matches"] if m["finished"]), 2)
		spent = sum(int(m["date_finished"]) - int(m["date_started"]) for m in p["matches"] if m["finished"])
		rows.append((p["user_id"], score, spent))
	rows.sort(key=lambda r: (-r[1], r[2]))
	return rows


def assert_client_shape(data, userid):
	"Every field the client reads, with the type it expects."
	assert data["result"] == "OK"
	for tid, d in types().items():
		idx = data["tournament_reward_id"][tid]
		assert isinstance(idx, str) and 0 <= int(idx) < len(d["prize"])
		if int(d["weekly_tournaments"]) >= 1:
			w = data["tournament_weekly"][tid]
			assert w["open"] in ("0", "1") and w["full"] in ("0", "1") and isinstance(w["timeLeft"], int)
	assert isinstance(data["tournament_friends"], list)
	t = data["tournament"]
	if t is None:
		return
	d = types()[t["tournament_type_id"]]
	assert t["private"] in ("0", "1") and t["point_type"] == "0" and isinstance(t["match_playing"], bool)
	assert isinstance(t["date_ready"], int) and len(t["players"]) >= d["num_players"]
	assert t["players"][0]["user_id"] == userid
	n_formations = len(cfg()["tournament_formations"])
	for p in t["players"]:
		assert isinstance(p["user_id"], str) and isinstance(p["user_name"], str) and isinstance(p["level"], int)
		assert len(p["team"]) == 20 and all(isinstance(u, int) for u in p["team"])
		assert tournament.validate_team(p["team"]) is not None or p["user_id"] in (d["weekly_opponent"] or {})
		assert isinstance(p["formation"], int) and 0 <= p["formation"] < n_formations
		assert p["abandonned"] == "0"
		if p["user_id"] in ("10000001", "10000002", "10000003"):
			assert int(d["weekly_tournaments"]) >= 1	# the client takes their picture from weekly_opponent
		for m in p["matches"]:
			assert m["attacker_id"] == p["user_id"] and isinstance(m["finished"], bool) and isinstance(m["attacker_won"], bool)
			float(m["attacker_points"])
			if m["finished"]:
				assert int(m["date_finished"]) >= int(m["date_started"])
	json.dumps(data)


def assert_save_ok(userid):
	save = sessions.session(userid)
	with open(os.path.join(SAVES_DIR, f"{userid}.save.json"), encoding="utf-8") as f:
		assert json.load(f) == json.loads(json.dumps(save))
	migrate_loaded_save(copy.deepcopy(save))
	assert get_player_info(userid, userid, 0)["result"] == "ok"


# --- config ---------------------------------------------------------------------------------------------------

def test_config_patch_turns_the_mode_on():
	g = cfg()["globals"]
	assert g["TOURNAMENT_ACTIVATED"] == 1
	images = cfg()["images"]
	for tid, d in types().items():
		picture = json.loads(d["picture"])
		assert picture["thumb"] in images and picture["icon"] in images
		assert d["goldmember"] == 0
		honor = json.loads(d["honor_points"])
		assert len(honor) >= d["num_players"] and all(isinstance(h, int) for h in honor)
	for f in cfg()["tournament_formations"]:
		grid = json.loads(f["formation"])
		assert sorted(i for row in grid for i in row) == list(range(20))
		assert max(len(row) for row in grid) <= 5		# enemy columns at x = 90 + 2c must stay inside the 100 tile map


def test_every_bot_team_is_one_the_client_accepts():
	bots = tournament.load_bots()
	assert len(bots) == len([f for f in os.listdir(os.path.join(VILLAGES_DIR, "enemy_static")) if f.endswith(".json")])
	for b in bots:
		assert tournament.validate_team(b["team"]) == b["team"], b["name"]


def test_simulation_is_reproducible_and_strength_based():
	bots = sorted(tournament.load_bots(), key=lambda b: b["level"])
	low, high = bots[0]["team"], bots[-1]["team"]
	a = tournament.simulate_battle(high, low, random.Random("seed"))
	assert a == tournament.simulate_battle(high, low, random.Random("seed"))
	assert a["attacker_won"] and 0 <= a["attacker_points"] <= 100 and a["duration"] > 0
	even = [tournament.simulate_battle(bots[20]["team"], bots[20]["team"], random.Random(i))["attacker_won"] for i in range(300)]
	assert 0.35 < sum(even) / len(even) < 0.65		# equal armies: a coin flip
	lost = tournament.simulate_battle(low, high, random.Random("seed"))
	assert not lost["attacker_won"] and lost["attacker_points"] < 50


# --- the flow -------------------------------------------------------------------------------------------------

def test_no_tournament_info(client, player):
	data = info(client, player)
	assert_client_shape(data, player)
	assert data["tournament"] is None


def test_win_flow_gives_the_config_prize_once(client, player):
	team = strong_team()
	set_team(client, player, team, 2)
	save = sessions.session(player)
	assert save["privateState"]["tournamentFormation"] == 2
	set_team(client, player, team, 0)	# formation 0 used to be ignored
	assert save["privateState"]["tournamentFormation"] == 0

	coins = save["maps"][0]["coins"]
	honor = save["playerInfo"]["honor_points"]
	data = join(client, player, GOLD_TYPE, team, 0)
	assert save["maps"][0]["coins"] == coins - types()[GOLD_TYPE]["cost"]
	assert_client_shape(data, player)
	t = data["tournament"]
	assert t["tournament_type_id"] == GOLD_TYPE and t["private"] == "0" and t["date_finished"] is None
	assert len(t["players"]) == 4 and t["players"][0]["team"] == team
	bot_ids = [p["user_id"] for p in t["players"][1:]]
	assert len(set(bot_ids)) == 3 and all(b.startswith("bot_") for b in bot_ids)	# generated rivals, bot empires' pictures
	bot_names = {b["name"] for b in tournament.load_bots()}
	assert not any(p["user_name"] in bot_names for p in t["players"][1:])
	assert all(len(p["matches"]) == 3 for p in t["players"])
	assert not any(m["finished"] for p in t["players"] for m in p["matches"])
	assert data["tournament"] == info(client, player)["tournament"]	# same tournament on the next call

	for k, victim in enumerate(bot_ids):
		play(client, player, t, victim, True, 100)
		t = info(client, player)["tournament"]
		resolved = sum(m["finished"] for p in t["players"][1:] for m in p["matches"])
		assert resolved == 3 * (k + 1)	# a third of the bot matches after each of the user's matches
	assert_client_shape(info(client, player), player)

	assert t["date_finished"] is not None and t["match_playing"] is False
	board = client_scoreboard(t)
	assert board[0][0] == player and board[0][1] == 300
	reward = types()[GOLD_TYPE]["prize"][int(t["reward_id"])]
	unit = next(iter(reward["u"]))
	assert save["maps"][0]["coins"] == coins - types()[GOLD_TYPE]["cost"] + reward["g"]
	assert save["maps"][0]["store"].get(unit) == reward["u"][unit]
	assert save["playerInfo"]["honor_points"] == honor + json.loads(types()[GOLD_TYPE]["honor_points"])[0]
	after = (save["maps"][0]["coins"], save["playerInfo"]["honor_points"], dict(save["maps"][0]["store"]))

	send(client, player, ("win_reward_tournament", []))
	assert info(client, player)["tournament"]["date_finished"] is not None
	assert (save["maps"][0]["coins"], save["playerInfo"]["honor_points"], dict(save["maps"][0]["store"])) == after

	assert svc(client, player, "clean_tournament", {"user_id": player})["result"] == "OK"
	assert info(client, player)["tournament"] is None
	assert (save["maps"][0]["coins"], save["playerInfo"]["honor_points"]) == after[:2]
	assert_save_ok(player)


def test_loss_flow_no_prize(client, player, monkeypatch):
	# rivals 8x the user's strength (beyond the drawn range, test only): the server's matches against him are sure losses
	monkeypatch.setattr(tournament, "draw_difficulty", lambda type_id, rng: 3.0)
	team = weak_team()
	set_team(client, player, team, 3)
	save = sessions.session(player)
	coins = save["maps"][0]["coins"]
	honor = save["playerInfo"]["honor_points"]
	t = join(client, player, GOLD_TYPE, team, 3)["tournament"]
	assert t["players"][0]["formation"] == 3
	for p in t["players"][1:]:
		play(client, player, t, p["user_id"], False, 0)
	t = info(client, player)["tournament"]
	assert t["date_finished"] is not None
	board = client_scoreboard(t)
	position = [r[0] for r in board].index(player) + 1
	assert position != 1
	assert save["maps"][0]["coins"] == coins - types()[GOLD_TYPE]["cost"]
	assert save["playerInfo"]["honor_points"] == honor + json.loads(types()[GOLD_TYPE]["honor_points"])[position - 1]
	# the bots' matches against the user were fought by the server: real points from the simulation
	for p in t["players"][1:]:
		vs_user = next(m for m in p["matches"] if m["victim_id"] == player)
		assert vs_user["finished"] and vs_user["attacker_won"] and float(vs_user["attacker_points"]) >= 50
	assert svc(client, player, "clean_tournament", {"user_id": player})["result"] == "OK"
	assert_save_ok(player)


def test_tournament_survives_a_server_restart(client, player):
	team = strong_team()
	set_team(client, player, team)
	t = join(client, player, GOLD_TYPE, team)["tournament"]
	play(client, player, t, t["players"][1]["user_id"], True, 87)
	before = info(client, player)["tournament"]

	sessions.load_saved_villages()		# fresh server start: saves read back from disk
	save = sessions.session(player)
	stored = save["privateState"]["_tournament"]["current"]
	assert stored["id"] == t["tournament_id"]
	assert info(client, player)["tournament"] == before
	# the rivals are the tournament seed's: made again from it, they are the same
	assert stored["players"][1:] == tournament.make_rivals(team, save["maps"][0]["level"], GOLD_TYPE, stored["seed"],
		taken_names=[save["playerInfo"]["name"]])
	# the profile of a rival (for server.py, not wired in yet): the rival, not the bot empire whose picture it shows
	rival = stored["players"][1]
	profile = tournament.rival_profile(player, rival["user_id"])
	assert profile["name"] == rival["user_name"] and profile["pid"] == rival["user_id"]
	assert profile["teams"]["tournament"] == rival["team"] and profile["country"] == rival["country"]
	assert tournament.rival_profile(player, player) is None and tournament.rival_profile("nobody", rival["user_id"]) is None

	for p in t["players"][2:]:
		play(client, player, t, p["user_id"], True, 90)
	t = info(client, player)["tournament"]
	assert t["date_finished"] is not None
	assert sum(float(m["attacker_points"]) for m in t["players"][0]["matches"]) == 87 + 90 + 90


def test_duration_ends_the_tournament(client, player, monkeypatch):
	team = strong_team()
	set_team(client, player, team)
	t = join(client, player, GOLD_TYPE, team)["tournament"]
	play(client, player, t, t["players"][1]["user_id"], True, 70)
	later = time.time() + types()[GOLD_TYPE]["duration"] * 3600 + 5
	monkeypatch.setattr(time, "time", lambda: later)
	t = info(client, player)["tournament"]
	assert t["date_finished"] == t["date_ready"] + types()[GOLD_TYPE]["duration"] * 3600
	assert all(m["finished"] for p in t["players"][1:] for m in p["matches"])
	assert [m["finished"] for m in t["players"][0]["matches"]].count(False) == 2	# not played: no points
	assert svc(client, player, "finish_tournament_match", {"user_id": player, "victim_id": t["players"][2]["user_id"],
		"attacker_won": True, "attacker_points": "100.00", "victim_points": 0, "tournament_id": t["tournament_id"]})["result"] == "OK"
	assert info(client, player)["tournament"] == t	# too late: ignored


def test_leave_before_playing_refunds_once(client, player):
	save = sessions.session(player)
	team = strong_team()
	set_team(client, player, team)
	coins = save["maps"][0]["coins"]
	t = join(client, player, GOLD_TYPE, team)["tournament"]
	left = svc(client, player, "leave_tournament", {"user_id": player, "tournament_id": t["tournament_id"]})
	assert left == {"result": "OK", "resources": {"refund": 1, "tournament_type_id": GOLD_TYPE}}
	assert info(client, player)["tournament"] is None
	cost = types()[GOLD_TYPE]["cost"]
	send(client, player, ("tournament_refund_resources", ["g", cost]))
	assert save["maps"][0]["coins"] == coins
	send(client, player, ("tournament_refund_resources", ["g", cost]), ok=False)	# not announced: refused
	assert save["maps"][0]["coins"] == coins


def test_leave_after_a_match_keeps_the_fee(client, player):
	save = sessions.session(player)
	team = strong_team()
	set_team(client, player, team)
	t = join(client, player, GOLD_TYPE, team)["tournament"]
	play(client, player, t, t["players"][1]["user_id"], True, 100)
	left = svc(client, player, "leave_tournament", {"user_id": player, "tournament_id": t["tournament_id"]})
	assert left["resources"]["refund"] == 0
	assert save["privateState"]["_tournament"]["pending_refunds"] == []
	assert info(client, player)["tournament"] is None


def test_create_private_and_cancel_refunds_cash(client, player):
	save = sessions.session(player)
	team = strong_team()
	set_team(client, player, team, 1)
	cash = save["playerInfo"]["cash"]
	pay(client, player, CASH_TYPE, 1)
	data = svc(client, player, "create_tournament", {"user_id": player, "tournament_type_id": CASH_TYPE, "team": team,
		"usersFriends": [], "flashSubResources": 1})
	assert_client_shape(data, player)
	t = data["tournament"]
	assert t["private"] == "1" and t["owner_id"] == player and t["owner"] == save["playerInfo"]["name"]
	assert t["players"][0]["formation"] == 1	# create sends no formation: the saved one
	assert save["playerInfo"]["cash"] == cash - types()[CASH_TYPE]["cost"]
	left = svc(client, player, "cancel_tournament", {"user_id": player, "tournament_id": t["tournament_id"]})
	assert left["resources"] == {"refund": 1, "tournament_type_id": CASH_TYPE}
	send(client, player, ("tournament_refund_resources", ["c", types()[CASH_TYPE]["cost"]]))
	assert save["playerInfo"]["cash"] == cash


def test_refused_joins_tell_the_client_to_refund(client, player):
	save = sessions.session(player)
	coins = save["maps"][0]["coins"]
	cost = types()[GOLD_TYPE]["cost"]

	r = join(client, player, GOLD_TYPE, [0] * 20)
	assert r == {"result": "NOTEAM", "resources": {"refund": 1, "tournament_type_id": GOLD_TYPE}}
	send(client, player, ("tournament_refund_resources", ["g", cost]))
	assert save["maps"][0]["coins"] == coins

	dragons = [int(i["id"]) for i in cfg()["items"] if i["type"] == "u" and i["groups"] == "dragon" and tournament.unit_allowed(int(i["id"]))]
	assert join(client, player, GOLD_TYPE, dragons[:11] + [0] * 9)["result"] == "NOTEAM"	# 11 complex units
	banned = cfg()["globals"]["TOURNAMENT_UNITS_NOT_ALLOWED"][0]
	assert join(client, player, GOLD_TYPE, [banned] + [WEAK_UNIT] * 19)["result"] == "NOTEAM"
	send(client, player, ("tournament_refund_resources", ["g", cost]), ("tournament_refund_resources", ["g", cost]))

	assert join(client, player, GOLD_TYPE, strong_team())["tournament"] is not None
	again = join(client, player, GOLD_TYPE, strong_team())		# already in one
	assert again == {"result": "NOK", "resources": {"refund": 1, "tournament_type_id": GOLD_TYPE}}
	send(client, player, ("tournament_refund_resources", ["g", cost]))
	assert save["maps"][0]["coins"] == coins - cost

	unknown = svc(client, player, "join_tournament", {"user_id": player, "tournament_type_id": "99", "team": strong_team()})
	assert unknown == {"result": "NOK", "resources": {"refund": 0, "tournament_type_id": "99"}}


def test_low_level_and_wrong_fee_are_refused(client, player):
	save = sessions.session(player)
	coins = save["maps"][0]["coins"]
	send(client, player, ("tournament_substract_resources", ["g", 1, GOLD_TYPE, 0]), ok=False)	# not the config cost
	send(client, player, ("tournament_substract_resources", ["c", types()[GOLD_TYPE]["cost"], GOLD_TYPE, 0]), ok=False)
	assert save["maps"][0]["coins"] == coins
	save["maps"][0]["level"] = tournament.MIN_LEVEL_TOURNAMENT - 1
	r = join(client, player, GOLD_TYPE, strong_team())
	assert r["result"] == "NOK" and r["resources"]["refund"] == 1


def test_bad_requests_do_not_crash(client, player):
	url = SRV + "tournaments/get_tournament_info.php"
	qs = {"USERID": player, "user_key": "", "language": "en"}
	body = json.dumps({"user_id": player})
	assert client.post(url, query_string=qs, data={"data": "0" * 64 + ";" + body}).status_code == 403	# wrong hash
	assert client.post(url, query_string=qs, data={"data": "garbage"}).status_code == 403
	assert client.post(url, query_string=qs, data={"data": construct_hash_and_payload("x")[:-3] + "{{{"}).status_code == 403
	assert client.post(url, query_string=qs).status_code == 403
	svc(client, "no-such-player", "get_tournament_info", {"user_id": "x"}, status=403)
	assert svc(client, player, "get_tournament_info", [1, 2])["tournament"] is None		# not an object
	assert svc(client, player, "start_tournament_match", {"victim_id": "x", "tournament_id": "1"})["result"] == "NOK"
	assert svc(client, player, "finish_tournament_match", {})["result"] == "OK"			# never leave the arena paused
	assert svc(client, player, "leave_tournament", {})["result"] == "OK"
	assert svc(client, player, "clean_tournament", {})["result"] == "OK"
	assert svc(client, player, "join_tournament", {"tournament_type_id": GOLD_TYPE, "team": "nope"})["result"] == "NOTEAM"
	assert svc(client, player, "join_tournament", {"tournament_type_id": GOLD_TYPE, "team": [{"a": 1}]})["result"] == "NOTEAM"
	assert svc(client, player, "join_tournament", {"tournament_type_id": None, "team": None})["result"] == "NOK"

	t = svc(client, player, "join_tournament", {"tournament_type_id": GOLD_TYPE, "team": strong_team(), "formation": 99})["tournament"]
	assert t["players"][0]["formation"] == sessions.session(player)["privateState"]["tournamentFormation"]
	victim = t["players"][1]["user_id"]
	assert svc(client, player, "finish_tournament_match", {"victim_id": victim, "tournament_id": t["tournament_id"],
		"attacker_won": "true", "attacker_points": "abc"})["result"] == "OK"
	m = next(m for m in info(client, player)["tournament"]["players"][0]["matches"] if m["victim_id"] == victim)
	assert m["finished"] and m["attacker_won"] is True and m["attacker_points"] == "0.00"
	assert tournament._client_points(1e9) == "100.00" and tournament._client_points(-5) == "0.00"
	assert tournament._client_points("33.456") == "33.46" and tournament._client_points(float("nan")) == "0.00"
	assert_save_ok(player)


def test_weekly_tournament_ranking_and_week_prize(client, player, monkeypatch):
	save = sessions.session(player)
	d = types()[WEEKLY_TYPE]
	team = strong_team()
	set_team(client, player, team)
	data = join(client, player, WEEKLY_TYPE, team)
	assert_client_shape(data, player)
	t = data["tournament"]
	assert [p["user_id"] for p in t["players"][1:]] == sorted(d["weekly_opponent"])
	assert [p["team"] for p in t["players"][1:]] == [d["weekly_opponent"][i]["team"] for i in sorted(d["weekly_opponent"])]
	assert len(t["players"][0]["matches"]) == 3 and all(p["matches"] == [] for p in t["players"][1:])
	ranking = t["ranking"]
	assert sorted(ranking["top"], key=int) == [str(i) for i in range(1, 11)]
	assert ranking["total_user"] == len(tournament.load_bots()) + 1
	assert ranking["user"]["user_id"] == player and ranking["user"]["points"] == 0

	for p in t["players"][1:]:
		play(client, player, t, p["user_id"], True, 100)
	t = info(client, player)["tournament"]
	assert t["date_finished"] is not None and t["ranking"]["user"]["points"] == 300
	rank = t["ranking"]["user"]["rank"]
	top_points = [r["points"] for r in t["ranking"]["top"].values()]
	assert top_points == sorted(top_points, reverse=True)
	coins = save["maps"][0]["coins"]
	assert svc(client, player, "clean_tournament", {"user_id": player})["result"] == "OK"
	assert save["maps"][0]["coins"] == coins	# weekly prize: after the week closes

	week_end = save["privateState"]["_tournament"]["weekly"][WEEKLY_TYPE]["end"]
	monkeypatch.setattr(time, "time", lambda: week_end + 60)
	data = info(client, player)
	assert data["tournament_weekly"][WEEKLY_TYPE]["timeLeft"] > 0
	result = save["privateState"]["_tournament"]["weekly"][WEEKLY_TYPE]["result"]
	assert result["rank"] == rank
	gold = d["prize"][rank - 1]["g"] if rank <= 10 else 0
	assert save["maps"][0]["coins"] == coins + gold
	info(client, player)
	assert save["maps"][0]["coins"] == coins + gold		# once
	assert_save_ok(player)
