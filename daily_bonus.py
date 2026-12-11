import logging
import random
import time

from get_game_config import get_daily_bonus, get_game_config, get_item_from_id
from engine import timestamp_now, give_resource_type, DAILY_BONUS_REPEATABLE
log = logging.getLogger('__main__')

log.info(f" * Daily login bonus repeatable: {DAILY_BONUS_REPEATABLE}")

# Daily login bonus, 5 days a round. With server_config misc.daily_bonus_repeatable the rounds repeat:
# - The first round is the config's own table (resources, Fire T-Rex, cash, potions, Two-Headed Dragon). It is
#   the start bonus: each of its days is given once, also when a missed day starts the round over.
# - Later rounds (and the days of the first round that were already given): resources on days 1 and 2, cash on
#   day 3, potions on day 4 (the amounts the config's day pictures show), and on day 5 a low/mid strength monster,
#   a different one every round until all of them were given (then a new order).
# - A missed day starts the round again at day 1.
# The client shows and partly gives the rewards from the daily_bonus table of get_game_config, so that table is
# built per player (daily_bonus_table) from the same state the claim uses.
LATER_DAYS = {
	1: ({"g": 250, "w": 250, "f": 250, "s": 250}, "day1.png"),
	2: ({"g": 250, "w": 250, "f": 250, "s": 250}, "day1.png"),
	3: ({"c": 10}, "day3.png"),
	4: ({"p": 25}, "day4.png"),
}
# day 5 of the later rounds: monsters weaker than the start bonus units (Fire T-Rex 34/1600, Two-Headed Dragon
# 48/1700); every one has a sprite and a thumbnail. Draggy, Lightning Draggy, Green Draggy, Elf Tiger,
# Dark Punky Draggy, Vulcano Draggy, Bahamut Draggy, Black Elephant, Scorpion, Minotaur, Ent, Harpy, Giant Viper
LATER_MONSTERS = [638, 651, 698, 629, 769, 849, 850, 643, 753, 752, 635, 780, 653]
MONSTER_IMG = "unit_{}.jpg"	# served from the unit's thumbnail (server.static_assets_loader)
DAYS = 5

def daily_bonus_process(player, ts_now):
	privateState = player["privateState"]

	days_passed = _check_login_ts(privateState["_tsNewDailyBonus"], ts_now)
	#log.info(f"{days_passed} days passed since last daily login")

	if not DAILY_BONUS_REPEATABLE:
		if days_passed > 0:
			days_passed = 1

	if days_passed > 0:
		advance_daily_bonus(privateState, days_passed)
	else:
		# same day and today's reward already given: no popup (saves from before the fix kept the flag on)
		if privateState.get("lastDayRewarded") == privateState.get("numDayLogged"):
			privateState["showDailyBonus"] = 0
		return

	#log.info("Daily login bonus should be shown soon")
	return

def advance_daily_bonus(privateState, days_passed):
	if days_passed == 1:
		#log.info("Consecutive login!")
		privateState["numDayLogged"] = privateState["lastDayRewarded"] + 1
		privateState["showDailyBonus"] = 1
	if DAILY_BONUS_REPEATABLE:
		if days_passed >= 2 or privateState["numDayLogged"] > DAYS:
			privateState["numDayLogged"] = 1
			privateState["lastDayRewarded"] = 0
			privateState["nextDayReward"] = 1
			privateState["showDailyBonus"] = 1
			privateState["_tsNewDailyBonus"] = 0
			#log.info("Reset daily login bonus as the streak was broken or all rewards were claimed")
	elif privateState["numDayLogged"] > DAYS:
		privateState["showDailyBonus"] = 0
		#log.info("Turned off daily login bonus as all days were claimed")

def _round_state(privateState):
	"(finished rounds, last day of the start round already given). Saves from before 1.5 have neither key."
	last = int(privateState.get("lastDayRewarded") or 0)
	rounds = privateState.get("_dailyBonusRounds")
	if rounds is None:
		rounds = 1 if last >= DAYS else 0
	start_given = privateState.get("_dailyBonusStartGiven")
	if start_given is None:
		start_given = DAYS if rounds >= 1 else min(last, DAYS)
	return int(rounds), int(start_given)

def _round_monster(pid, index):
	"Monster of the index-th later round: every pass over LATER_MONSTERS is a new order, seeded by player."
	n = len(LATER_MONSTERS)
	order = list(LATER_MONSTERS)
	random.Random(f"{pid}-daily-{index // n}").shuffle(order)
	return order[index % n]

def daily_bonus_table(player):
	"The daily_bonus rows (id, reward_day, reward, img) this player gets now, the client's popup reads them."
	config_rows = get_game_config()["daily_bonus"]
	if not DAILY_BONUS_REPEATABLE:
		return config_rows
	privateState = player["privateState"]
	rounds, start_given = _round_state(privateState)
	rows = []
	for day in range(1, DAYS + 1):
		if rounds == 0 and day > start_given:
			row = get_daily_bonus(day)
			if row:
				rows.append(row)
				continue
		if day in LATER_DAYS:
			reward, img = LATER_DAYS[day]
			rows.append({"id": day, "reward_day": day, "reward": dict(reward), "img": img})
		else:
			unit = _round_monster(player["playerInfo"]["pid"], max(rounds - 1, 0))
			rows.append({"id": day, "reward_day": day, "reward": {"u": unit}, "img": MONSTER_IMG.format(unit)})
	return rows

def monster_thumbnail(unit_id):
	"Thumbnail path (under assets/) for a daily bonus monster picture, None for anything else."
	if int(unit_id) not in LATER_MONSTERS:
		return None
	item = get_item_from_id(int(unit_id))
	return f"buildingthumbs/{item['img_name']}.jpg" if item else None

def claim_daily_bonus(player, ts_now):
	privateState = player["privateState"]
	if not privateState["showDailyBonus"]:
		#log.info("Daily login bonus already given")
		return True
	if privateState["numDayLogged"] == privateState["lastDayRewarded"]:
		#log.info("Daily login bonus already given")
		return True

	day = privateState["numDayLogged"]
	rows = [r for r in daily_bonus_table(player) if r["reward_day"] == day]
	if not rows:
		log.info(f"Invalid daily login bonus day {day}")
		return False

	#log.info(f"Giving reward for daily login bonus day {day}")
	_give_daily_reward(player, ts_now, rows[0]["reward"])
	if DAILY_BONUS_REPEATABLE:
		rounds, start_given = _round_state(privateState)
		if rounds == 0:
			start_given = max(start_given, day)
		if day == DAYS:
			rounds += 1
		privateState["_dailyBonusRounds"] = rounds
		privateState["_dailyBonusStartGiven"] = start_given
	_advance_next_day(player, ts_now)
	return True

def _local_day(ts):
	"Day number counted from local midnight on this Mac (UTC days changed at 03:00 in Türkiye)."
	return (int(ts) + time.localtime(int(ts)).tm_gmtoff) // 86400

def _check_login_ts(last, now):
	return _local_day(now) - _local_day(last)

def _advance_next_day(player, ts_now):
	privateState = player["privateState"]
	privateState["lastDayRewarded"] = privateState["numDayLogged"]
	privateState["nextDayReward"] = privateState["lastDayRewarded"] + 1
	privateState["_tsNewDailyBonus"] = ts_now
	# today's reward is given: don't show the popup again on every reload today
	# (daily_bonus_process -> advance_daily_bonus turns it back on the next day)
	privateState["showDailyBonus"] = 0
	if privateState["nextDayReward"] > DAYS:
		privateState["nextDayReward"] = DAYS

def _give_daily_reward(player, ts_now, reward):
	# no other town_ids are allowed
	town_id = 0
	_map = player["maps"][town_id]

	for res in reward:
		if res != "u": # game calls a command for units
			give_resource_type(player, _map, res, reward[res])

	return True
