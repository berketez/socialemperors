"""Generated tournament rivals (tournament.make_rivals): the difficulty distribution, the teams the client must accept,
variety and reproducibility.

Run from the src folder:  ../venv/bin/python -m pytest tests/test_tournament_rivals.py -q
"""

import math
import os
import random
import re
import statistics
from collections import Counter

import server	# noqa: F401  (conftest.py sets SE_DATA_DIR / SE_APP_MODE first)
import tournament
from bundle import ASSETS_DIR
from get_game_config import get_game_config, get_item_from_id

DRAWS = 2000
MIDDLE_TYPE = "7"	# MID-LEVEL: the middle of the 7 regular types (tier offset 0)
EASIEST_TYPE = "1"	# NEWBIES
HARDEST_TYPE = "6"	# THE BEST


def user_teams():
	"Realistic user teams: the bot empires' teams (levels 8-99), level 15 and up for the tournament level."
	return [(max(tournament.MIN_LEVEL_TOURNAMENT, b["level"]), b["team"]) for b in sorted(tournament.load_bots(), key=lambda b: b["level"])]


def draws(type_id, seed):
	rng = random.Random(seed)
	return [tournament.draw_difficulty(type_id, rng) for _ in range(DRAWS)]


def test_difficulty_is_a_truncated_bell_curve():
	"""2000 draws at the middle tier: median ~0 (m = 1), sd a little under RIVAL_SIGMA (truncation), all inside the
	clip, and both tails present: very hard (m >= 2) and very easy (m <= 0.5) about 4.2% each in theory."""
	xs = draws(MIDDLE_TYPE, "middle")
	assert tournament._tier_offset(MIDDLE_TYPE) == 0
	clip = tournament.RIVAL_CLIP_SIGMAS * tournament.RIVAL_SIGMA
	assert all(-clip <= x <= clip for x in xs)
	assert abs(statistics.median(xs)) < 0.06
	assert 0.50 < statistics.pstdev(xs) < 0.62
	hard = sum(x >= tournament.RIVAL_VERY for x in xs) / DRAWS
	easy = sum(x <= -tournament.RIVAL_VERY for x in xs) / DRAWS
	assert 0.02 <= hard <= 0.07 and 0.02 <= easy <= 0.07, (hard, easy)
	body = sum(abs(x) <= 0.4 for x in xs) / DRAWS		# half of the rivals within 0.76x..1.32x
	assert 0.44 <= body <= 0.56, body
	# the bell's shape: the central band is far denser than the same width in the tails
	assert sum(0 <= x < 0.5 for x in xs) > 3 * sum(1.0 <= x < 1.5 for x in xs)


def test_difficulty_rises_with_the_tier():
	medians = []
	for tid in sorted((t for t, d in tournament._types().items() if not tournament._is_weekly(d)), key=tournament._tier_offset):
		xs = draws(tid, f"tier:{tid}")
		mean = tournament.RIVAL_TIER_STEP * tournament._tier_offset(tid)
		assert abs(statistics.median(xs) - mean) < 0.08, tid
		medians.append(statistics.median(xs))
	assert medians == sorted(medians) and len(medians) == 7
	# NEWBIES: very easy rivals ~12%, very hard ones still possible but rare (~1%); THE BEST the other way round
	easy = draws(EASIEST_TYPE, "easy")
	hard = draws(HARDEST_TYPE, "hard")
	assert 0.08 < sum(x <= -1 for x in easy) / DRAWS < 0.16 and sum(x >= 1 for x in easy) / DRAWS < 0.03
	assert 0.08 < sum(x >= 1 for x in hard) / DRAWS < 0.16 and sum(x <= -1 for x in hard) / DRAWS < 0.03


def test_rival_teams_follow_the_client_rules():
	cfg = get_game_config()
	banned = set(cfg["globals"]["TOURNAMENT_UNITS_NOT_ALLOWED"])
	sprites = set(os.listdir(os.path.join(ASSETS_DIR, "buildingsprites")))
	thumbs = set(os.listdir(os.path.join(ASSETS_DIR, "buildingthumbs")))
	n_formations = len(cfg["tournament_formations"])
	for level, team in user_teams()[::3]:
		for seed in range(5):
			for tid in (EASIEST_TYPE, MIDDLE_TYPE, HARDEST_TYPE):
				for r in tournament.make_rivals(team, level, tid, seed):
					assert len(r["team"]) == tournament.TEAM_SIZE
					assert tournament.validate_team(r["team"]) == r["team"]
					units = [u for u in r["team"] if u]
					assert units
					assert sum(tournament._is_complex(u) for u in units) <= tournament._complex_limit()
					for u, n in Counter(units).items():
						item = get_item_from_id(u)
						assert item["type"] == "u" and item["race"] == "h" and u not in banned
						assert int(item["subcat_functional"]) not in tournament.EXCLUDED_SUBCAT_FUNCTIONAL
						assert f"{item['img_name']}.swf" in sprites and f"{item['img_name']}.jpg" in thumbs
						limit = int(item["units_limit"] or 0)
						assert limit <= 0 or n <= limit
					assert 0 <= r["formation"] < n_formations
					assert tournament.MIN_LEVEL_TOURNAMENT <= r["level"] <= tournament.RIVAL_MAX_LEVEL
					assert abs(r["level"] - level) <= 1 + tournament.RIVAL_LEVEL_STEP_PER_TIER * 3 + tournament.RIVAL_LEVEL_JITTER


def test_rival_strength_is_the_drawn_multiple_of_the_user_team():
	errors = []
	for level, team in user_teams():
		user = tournament.team_strength(team)
		for seed in range(4):
			for r in tournament.make_rivals(team, level, MIDDLE_TYPE, seed):
				errors.append(abs(math.log(tournament.team_strength(r["team"]) / user / r["difficulty"])))
	errors.sort()
	# within the tuning tolerance (+ the rounding of the stored multiplier) for nearly every rival
	assert errors[int(0.98 * len(errors))] <= tournament.RIVAL_TOLERANCE + 0.005
	assert statistics.median(errors) < tournament.RIVAL_TOLERANCE
	# a stronger user team -> stronger rivals, same seed
	weak, strong = user_teams()[5][1], user_teams()[-5][1]
	assert tournament.team_strength(strong) > 10 * tournament.team_strength(weak)
	for seed in range(10):
		a = tournament.make_rivals(weak, 30, MIDDLE_TYPE, seed)
		b = tournament.make_rivals(strong, 30, MIDDLE_TYPE, seed)
		assert [r["difficulty"] for r in a] == [r["difficulty"] for r in b]
		assert all(tournament.team_strength(y["team"]) > tournament.team_strength(x["team"]) for x, y in zip(a, b))


def test_rivals_are_varied():
	styles, names, countries, teams, pictures = Counter(), Counter(), Counter(), set(), Counter()
	pic_of = {b["pid"]: b["pic"] for b in tournament.load_bots()}
	bot_names = {b["name"].lower() for b in tournament.load_bots()}
	user_level, user_team = user_teams()[25]
	for seed in range(200):
		rivals = tournament.make_rivals(user_team, user_level, MIDDLE_TYPE, seed, taken_names=["Berke"])
		assert len(rivals) == tournament.RIVAL_COUNT
		ids = [r["user_id"] for r in rivals]
		assert len(set(ids)) == 3 and all(i in pic_of for i in ids)
		assert len({pic_of[i] for i in ids}) == 3		# three different pictures
		assert len({r["user_name"].lower() for r in rivals}) == 3
		for r in rivals:
			assert re.fullmatch(r"[A-Za-z0-9 ]{3,16}", r["user_name"]) and r["user_name"].strip() == r["user_name"]
			assert r["user_name"].lower() not in bot_names and r["user_name"] != "Berke"
			styles[r["style"]] += 1
			names[r["user_name"]] += 1
			countries[r["country"]] += 1
			teams.add(tuple(sorted(u for u in r["team"] if u)))
			pictures[pic_of[r["user_id"]]] += 1
	assert set(styles) >= set(tournament.RIVAL_STYLES)		# every style shows up
	assert max(styles.values()) < 0.4 * 600
	assert len(names) > 500 and len(countries) >= 15 and len(teams) > 550 and len(pictures) >= 25


def test_rivals_are_reproducible_and_seeded():
	level, team = user_teams()[30]
	a = tournament.make_rivals(team, level, MIDDLE_TYPE, 123456)
	assert a == tournament.make_rivals(team, level, MIDDLE_TYPE, 123456)
	assert a != tournament.make_rivals(team, level, MIDDLE_TYPE, 123457)
