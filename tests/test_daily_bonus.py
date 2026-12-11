"""Daily login bonus rounds (daily_bonus.py): the start round once, later rounds with resources and a monster."""

import datetime
import os
import uuid

import pytest

import sessions
import daily_bonus
from bundle import ASSETS_DIR
from get_game_config import get_game_config


def _noon(days_from_today):
	"A local noon timestamp, days_from_today days away (days are counted from local midnight)."
	d = datetime.datetime.now().replace(hour=12, minute=0, second=0, microsecond=0) + datetime.timedelta(days=days_from_today)
	return int(d.timestamp())


@pytest.fixture()
def save():
	userid = sessions.new_village("Daily" + uuid.uuid4().hex[:8], False, None, "")
	s = sessions.session(userid)
	ps = s["privateState"]
	ps.update(numDayLogged=1, lastDayRewarded=0, nextDayReward=1, showDailyBonus=1, _tsNewDailyBonus=_noon(-1))
	ps.pop("_dailyBonusRounds", None)
	ps.pop("_dailyBonusStartGiven", None)
	return s


def _login_and_claim(s, day_offset):
	daily_bonus.daily_bonus_process(s, _noon(day_offset))
	day = s["privateState"]["numDayLogged"]
	row = [r for r in daily_bonus.daily_bonus_table(s) if r["reward_day"] == day][0]
	assert daily_bonus.claim_daily_bonus(s, _noon(day_offset))
	return day, row["reward"]


def test_repeat_is_on():
	assert daily_bonus.DAILY_BONUS_REPEATABLE


def test_start_round_is_the_config_table(save):
	assert daily_bonus.daily_bonus_table(save) == get_game_config()["daily_bonus"]


def test_rounds_repeat_with_later_rewards(save):
	start = [_login_and_claim(save, d) for d in range(0, 5)]
	assert [day for day, _ in start] == [1, 2, 3, 4, 5]
	assert start[1][1] == {"u": 722} and start[4][1] == {"u": 714}	# Fire T-Rex, Two-Headed Dragon: start only
	assert save["privateState"]["_dailyBonusRounds"] == 1
	_map = save["maps"][0]
	coins, cash, potions = _map["coins"], save["playerInfo"]["cash"], save["privateState"]["potion"]
	later = [_login_and_claim(save, d) for d in range(5, 10)]
	assert [day for day, _ in later] == [1, 2, 3, 4, 5]
	assert later[0][1] == later[1][1] == {"g": 250, "w": 250, "f": 250, "s": 250}
	assert later[2][1] == {"c": 10} and later[3][1] == {"p": 25}
	assert later[4][1]["u"] in daily_bonus.LATER_MONSTERS
	assert _map["coins"] == coins + 500
	assert save["playerInfo"]["cash"] == cash + 10
	assert save["privateState"]["potion"] == potions + 25
	assert save["privateState"]["_dailyBonusRounds"] == 2
	# the next round has another monster
	third = [_login_and_claim(save, d) for d in range(10, 15)]
	assert third[4][1]["u"] in daily_bonus.LATER_MONSTERS and third[4][1]["u"] != later[4][1]["u"]


def test_missed_day_restarts_round_without_repeating_start_units(save):
	assert _login_and_claim(save, 0)[0] == 1
	assert _login_and_claim(save, 1) == (2, {"u": 722})
	daily_bonus.daily_bonus_process(save, _noon(3))	# day +2 skipped
	ps = save["privateState"]
	assert ps["numDayLogged"] == 1 and ps["lastDayRewarded"] == 0 and ps["showDailyBonus"] == 1
	rows = {r["reward_day"]: r["reward"] for r in daily_bonus.daily_bonus_table(save)}
	assert rows[1] == rows[2] == {"g": 250, "w": 250, "f": 250, "s": 250}	# the T-Rex day was given already
	assert rows[3] == {"c": 10} and rows[4] == {"p": 25} and rows[5] == {"u": 714}	# start days not given yet


def test_monsters_do_not_repeat_within_a_pass():
	n = len(daily_bonus.LATER_MONSTERS)
	got = [daily_bonus._round_monster("some-pid", i) for i in range(n)]
	assert sorted(got) == sorted(daily_bonus.LATER_MONSTERS)


def test_save_from_before_finished_start_round(save):
	save["privateState"].update(numDayLogged=5, lastDayRewarded=5, nextDayReward=5, showDailyBonus=0)
	rows = {r["reward_day"]: r["reward"] for r in daily_bonus.daily_bonus_table(save)}
	assert rows[2] != {"u": 722} and rows[5]["u"] in daily_bonus.LATER_MONSTERS
	daily_bonus.daily_bonus_process(save, _noon(0))	# next day: the round starts again at day 1
	assert save["privateState"]["numDayLogged"] == 1 and save["privateState"]["showDailyBonus"] == 1


def test_every_monster_has_a_picture_and_is_a_unit():
	for unit in daily_bonus.LATER_MONSTERS:
		thumb = daily_bonus.monster_thumbnail(unit)
		assert thumb and os.path.exists(os.path.join(ASSETS_DIR, thumb)), unit
	assert daily_bonus.monster_thumbnail(722) is None	# only the pool
