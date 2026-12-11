"""Tournaments ("Tourney", the arena mode) for the 1.4.07 client, single player: the 3 other seats are bot empires.

=====================================================================================================================
PROTOCOL - the contract, read from the decompiled 1.4.07 client (managers/TournamentManager.as, ServiceManager.as,
popups/PopupLoadingTournament.as, popups/tournament/*.as, battle/TournamentIA.as, core/MapInitializer.as, core/Config.as)
=====================================================================================================================

Transport (ServiceManager.callService / serviceHandler, Crypto.as)
  POST <srvempires>/tournaments/<service>.php?USERID=<uid>[&user_key=..]&language=..
  form field  data = "<hex hmac-sha256>;<json request>"
  answer           = "<hex hmac-sha256>;<json>"  The client checks the hash, decodes the JSON and calls the handler with
                     json["data"], so every answer is {"data": {...}}. A wrong hash or an HTTP error never reaches the
                     handler (the popup just never opens), so a valid request always gets a 200 answer.

Services: request -> answer["data"]
  get_tournament_info      {user_id}                                                    -> INFO
  join_tournament          {user_id, tournament_type_id, category, team, tournament_id ("" = public),
                            flashSubResources: 1, formation}                            -> INFO | JOIN_ERROR
  create_tournament        {user_id, tournament_type_id, team, usersFriends, flashSubResources: 1}
                           (no formation: privateState.tournamentFormation)             -> INFO | JOIN_ERROR
  start_tournament_match   {user_id, victim_id, tournament_id}                          -> {result: "OK" | "NOK"}
                           (NOK is only traced; the battle starts anyway)
  finish_tournament_match  {user_id, victim_id, attacker_won: bool, attacker_points: "57.00", victim_points: 0,
                            tournament_id}                                              -> {result: "OK"}
                           (anything but OK leaves the game paused in the arena: always OK)
  leave_tournament         {user_id, tournament_id}  -> {result: "OK", resources: {refund: 0|1, tournament_type_id}}
  cancel_tournament        {user_id, tournament_id}  -> same (owner of a private tournament, waiting room only)
  clean_tournament         {user_id}                 -> {result: "OK"}  (after the rewards popup of a finished tournament)
  After leave/cancel the client calls get_tournament_info again; clean is not followed by anything.

INFO = {result: "OK",
  tournament:           null | TOURNAMENT   null -> tournament list; ready -> results popup; else waiting room
  tournament_reward_id: {<type id>: "<index into tournament_type[id].prize>"}  every type (getRewardData crashes
                        on a missing one: prize[""] is undefined)
  tournament_friends:   [ {tournament_id, tournament_type_id, owner, owner_id, reward_id} ]  friends' tournaments
  tournament_weekly:    {<weekly type id>: {open: "0"|"1", full: "0"|"1", timeLeft: <seconds>}}  every weekly type}
TOURNAMENT = {tournament_id, tournament_type_id, reward_id, private: "0"|"1", owner, owner_id,
  point_type: "0" (TournamentIA.end: 0 = unit count score, else damage score), date_ready: <ts>|null,
  date_finished: <ts>|null, match_playing: bool,
  players: [PLAYER x tournament_type.num_players]  players[0] must be the user (battle header, weekly match tab)
  ranking: {top: {"1".."10": ROW}, user: ROW + rank, total_user}   weekly types only; ROW = {user_id, user_name,
           points, time, matches}}
  ready    = date_ready != null and len(players) >= num_players
  finished = date_finished != null and match_playing == false
  results countdown = date_ready + duration * 3600 - now (<= 0 -> 120 s), then get_tournament_info again
PLAYER = {user_id, user_name, level, country, team: [20 unit ids, 0 = empty slot], formation: 0..3,
  abandonned: "0"|"1", matches: [MATCH]  only the matches this player attacks in}
  user_ids 10000001..10000003 are the config's weekly bots (picture from tournament_type.weekly_opponent): never
  use them in other types. Other ids get getUserPhoto(id) (graph.facebook.com reroute) and a profile button.
MATCH = {attacker_id, victim_id, finished: bool, attacker_won: bool, attacker_points: "57.00", victim_points: "0.00",
  date_started: <ts>|null, date_finished: <ts>|null}
  An unfinished match of the user shows the Start button (enemyData = victim name/id/formation, armies = teams).
JOIN_ERROR = {result: "NOK"|"NOTEAM"|"NOFRIENDS", resources: {refund: 0|1, tournament_type_id}}
  NOK -> "room full" alert, NOTEAM -> back to the list, NOFRIENDS -> invite alert. refund: 1 makes the client give
  the entry cost back locally and send tournament_refund_resources.

Scoring and prizes as the client computes them
  score = sum(attacker_points of the player's finished matches), time = sum(date_finished - date_started);
  order: score desc, time asc; winner = first player with >= 1 match and abandonned != "1".
  Match points, point_type 0 (TournamentIA.end): round(50*won + 25*alive_own/len(own team)
  + 25*(len(enemy team) - alive_enemy)/len(enemy team)), 0..100; withdraw/flee = 0.
  Regular types: only the winner gets prize[reward_id] ({g|c: n, u: {id: n}}); weekly types: prize[rank - 1] for a
  weekly rank <= 10. The client only shows the prize and reloads the map: the server must already have given it.

Commands (command.php) the client sends around tournaments
  set_attack_team [team name, team json, formation]                SelectionTeamWindow.saveTeamOnServer
  tournament_substract_resources [res "g"|"c", amount, type id, 0|1]  right before create/join
  tournament_refund_resources [res, amount]                        after an answer with resources.refund == 1
  end_tournament_match [1|0]                                       together with finish_tournament_match
  win_reward_tournament                                            defined in Constants.as, never sent by 1.4.07

Config the client needs (config/patch/3-tournament.json): globals.TOURNAMENT_ACTIVATED == 1 (parseInt); per type:
  picture = JSON string {"thumb", "icon"}, goldmember = 0 (else "gold members only"), display_order, honor_points =
  JSON string [one per position] (non-weekly results tab decodes it); tournament_formations[i].formation = JSON
  string [[team slot index per row/column]] (MapInitializer.spawnTournament decodes it for both armies).

=====================================================================================================================
SINGLE PLAYER RULES (this server)
=====================================================================================================================
- Join/create fills the other seats at once (bots are always ready): the answer is a ready tournament.
- Regular types: 3 rivals generated for the tournament (make_rivals, seeded by the tournament, stored in the save):
  a made-up name, a country, a level near the player's and a team of config units the client would accept
  (TOURNAMENT_UNITS_NOT_ALLOWED, no peasants/animals, units_limit, at most TOURNAMENT_MAX_NUMBER_COMPLEX_UNITS
  dragons/gods/colossi, sprite and thumbnail present) in one of several styles (archers, cavalry raid, balanced,
  monsters, ...). A rival's strength is the user's team strength times a random multiplier: a truncated normal
  distribution in log scale whose mean rises with the type's tier (the 7 regular types ordered by resource then entry
  cost: NEWBIES ... THE BEST), so most rivals are close and now and then one is very easy or very hard. Pictures: the
  rival's user_id is the pid of a bot empire of villages/enemy_static (read only), whose avatar the client shows.
- Everybody attacks everybody once: 12 matches. The user plays his 3 in the arena. The 9 bot matches are fought by
  simulate_battle() (Lanchester square law on the teams' config stats, random noise seeded per tournament and match):
  a third of them after each finished match of the user, all of them at the end of the duration.
- The tournament ends when all 12 matches are finished, or after `duration` hours (unplayed matches score nothing).
  The prize (winner only) and the honor of the user's position are given at that moment.
- Weekly types: the user against the config's weekly_opponent bots (3 matches). The week starts on Monday 00:00 local
  time and the tournament is open for weekly_tournaments days of it. Ranking of the week: the user's best tournament
  of the week, other local players, and the 60 bot empires (each one plays the 3 weekly bots in simulate_battle,
  seeded by week). The prize of the final rank is given once, after the week closes ("your reward will appear soon").
- Refund: leave/cancel before the user started any match gives the entry cost back (resources.refund = 1); a
  refused join/create (NOK/NOTEAM) too. The server keeps the expected refund and the refund command must match it.

State: privateState["_tournament"] (server only key, plain JSON; migrate_loaded_save keeps unknown keys).
"""

import datetime
import hashlib
import json
import logging
import math
import os
import random
from collections import Counter

from bundle import ASSETS_DIR, VILLAGES_DIR
from engine import timestamp_now, add_store_item, register_bought_unit, add_map_currency, pay_map_currency, add_cash, pay_cash
from get_game_config import get_game_config, get_item_from_id
from sessions import session, save_session, save_lock, all_saves_userid

log = logging.getLogger('__main__')

# --- values of the 1.4.07 client ----------------------------------------------------------------------------------
TEAM_SIZE = 20							# SelectionTeamWindow._totalThumbsSelected
MIN_LEVEL_TOURNAMENT = 15				# Config.MIN_LEVEL_TOURNAMENT
COMPLEX_GROUPS = ("dragon", "god", "colossus")	# TournamentManager.groupsNotAllowed
EXCLUDED_SUBCAT_FUNCTIONAL = (71, 73, 74, 75, 76, 88, 90)	# peasant, settler, cow, sheep, cart, horse, boar
WEEKLY_PRIZED_RANKS = 10				# TournamentManager.MAX_PLAYERS_WEEKLY_WINNERS
POINT_TYPE = 0							# TournamentIA.end: 0 = unit count score
CLIENT_FPS = 30							# Base.as [SWF frameRate]; attack_interval is in frames
ARENA_PLAYER_X = 10						# MapInitializer.spawnTournament: armies start at x = 10 and x = 90
ARENA_ENEMY_X = 90
TILE_STEP_PX = 54						# one tile step on screen (Config.EI_TILE_HEIGHT_PIXELS); units move uiSpeed px/frame
WEEKLY_AI_WAIT_SECONDS = 10				# TournamentIA.waitingTime (10000 ms): the weekly bots wait before attacking

# --- server rules -------------------------------------------------------------------------------------------------
STATE_KEY = "_tournament"
BATTLE_NOISE_SIGMA = 0.35				# lognormal noise on each army's strength (2:1 armies: ~8% upsets)
MAX_TANH = 0.995						# caps the fight time of even battles
WEEKLY_BOT_FORMATION = 0				# weekly_opponent teams: melee/dragons in slots 0-9, ranged in 10-19

# --- generated rivals of the regular types (make_rivals) ------------------------------------------------------------
# Difficulty. Strength of a team = F * H, the Lanchester strength simulate_battle uses (total attack per second x total
# life). A rival's target strength is the user's team strength times m, log2(m) ~ normal(mean, RIVAL_SIGMA) truncated
# at mean +- RIVAL_CLIP_SIGMAS * RIVAL_SIGMA, mean = RIVAL_TIER_STEP * (tier - middle tier). Why these values:
#   log2 scale          "twice as strong" and "half as strong" are equally far from an even fight.
#   RIVAL_SIGMA 0.6     half of the rivals are within 0.76x..1.32x of the tier mean (the bell's body). At MID-LEVEL a
#                       rival is "very hard" (m >= 2: in simulate_battle the stronger army keeps ~70% of its units) with
#                       p ~4.2% and "very easy" (m <= 0.5) with p ~4.2%: about one tournament in eight has a very hard
#                       rival and one in eight a very easy one.
#   RIVAL_TIER_STEP 0.1 mean m: NEWBIES 0.81, BEGINNERS 0.87, AMATEURS 0.93, MID-LEVEL 1.0, ADVANCED 1.07,
#                       PROFESSIONAL 1.15, THE BEST 1.23: a dearer tournament is a little harder on average, and every
#                       type keeps both tails (NEWBIES: very easy ~12%, very hard ~1%; THE BEST the other way round).
#   RIVAL_CLIP_SIGMAS 2.5  m stays within 0.35x..2.83x of the tier mean: never a hopeless fight, never an empty one.
RIVAL_SIGMA = 0.6
RIVAL_TIER_STEP = 0.1
RIVAL_CLIP_SIGMAS = 2.5
RIVAL_VERY = 1.0						# |log2(m)| >= 1 is "very easy" / "very hard" (tests, log)
RIVAL_COUNT = 3							# the other seats of a 4 player tournament
RIVAL_TOLERANCE = 0.03					# the team is tuned until its strength is within ~3% (ln) of the target
RIVAL_TUNE_STEPS = 400					# at most that many one-unit swaps while tuning
RIVAL_WINDOW = 4.0						# a role joins the team if it has a unit within 4x of the per-unit power target
RIVAL_KERNEL = 0.7						# sd of ln(unit power / target) when choosing unit kinds (~2x at 1 sd)
RIVAL_NEW_KIND_COST = 0.03				# tuning prefers kinds already in the team unless a new one is 3% (ln) closer
RIVAL_LEVEL_STEP_PER_TIER = 1			# rival level = user level + step * (tier - middle tier) + jitter
RIVAL_LEVEL_JITTER = 3
RIVAL_MAX_LEVEL = 99					# tools/make_bots.py MAX_BOT_LEVEL
# Units a rival may field besides what the client allows: race "h" (the player's side), attack > 0, sprite + thumbnail,
# not a healer/engineer, boss, boss helper, kamikaze or limit adder, no quest-only units (same name filter as
# tools/make_bots.py).
RIVAL_EXCLUDED_SUBCATS = (72, 84, 85, 89, 91)
RIVAL_EXCLUDED_NAME_PARTS = ("Boss", "Egg", "Hunter")
# Styles: (weight, share of the team per role). Roles: see _unit_role. A style is drawn only if its main role (largest
# share) has a unit near the per-unit power target; its other roles without such a unit are left out. If the style's
# units cannot reach the target strength, dragons/gods/colossi are added (up to the client's cap).
RIVAL_STYLES = {
	"archers":  (3, {"archer": 0.60, "infantry": 0.20, "siege": 0.10, "hero": 0.10}),
	"cavalry":  (3, {"cavalry": 0.65, "archer": 0.15, "infantry": 0.10, "hero": 0.10}),
	"balanced": (4, {"infantry": 0.30, "archer": 0.30, "cavalry": 0.25, "siege": 0.05, "hero": 0.10}),
	"monsters": (2, {"monster": 0.40, "draggy": 0.20, "complex": 0.20, "infantry": 0.10, "archer": 0.10}),
	"infantry": (2, {"infantry": 0.60, "archer": 0.25, "hero": 0.15}),
	"dragons":  (2, {"draggy": 0.50, "complex": 0.30, "archer": 0.20}),
	"siege":    (1, {"siege": 0.40, "archer": 0.30, "infantry": 0.30}),
}
# Made-up names (letters, digits and spaces, 3-16 characters like sessions.check_player_name): syllables, sometimes a
# title or a number. Countries: those with a flag in the config (tools/make_bots.py COUNTRY_FLAG).
RIVAL_NAME_HEADS = ("Kor", "Zar", "Vel", "Drak", "Thal", "Mor", "Gul", "Ysk", "Brak", "Xen", "Rhun", "Vor", "Skal",
	"Grim", "Hrod", "Kael", "Nyx", "Ozr", "Quor", "Tzar", "Ulv", "Wrak", "Zeph", "Aegr", "Bryn", "Fenr", "Grath", "Jorv")
RIVAL_NAME_MIDS = ("a", "e", "i", "o", "u", "y", "ae", "ia", "or", "ul", "ar", "ek", "")
RIVAL_NAME_TAILS = ("thas", "gor", "vex", "drim", "kesh", "zul", "rath", "vorn", "dax", "goth", "mok", "zar", "thrax",
	"brand", "skar", "dun", "vyr", "nox", "grul", "kath")
RIVAL_NAME_TITLES = ("Dark", "Iron", "Red", "Storm", "Grim", "Wild", "Old", "Black", "Lord", "Sir", "Lady", "Frost")
RIVAL_COUNTRIES = ("Argentina", "Australia", "Belgium", "Bulgaria", "Canada", "Switzerland", "Chile", "Colombia",
	"Germany", "Spain", "France", "United Kingdom", "Italy", "Mexico", "Netherlands", "Philippines", "Portugal", "Sweden",
	"Turkey", "United States")

_bots = None							# bot empires (villages/enemy_static), loaded once
_unit_cache = {}
_weekly_bot_entries = {}				# (type id, week) -> ranking rows of the bot empires


class _Refused(Exception):
	"A join/create the client must be told about: JOIN_ERROR answer."
	def __init__(self, result, refund):
		super().__init__(result)
		self.result = result
		self.refund = refund


# --- small helpers ------------------------------------------------------------------------------------------------

def _as_int(value):
	"int from an int, an integral float or a digit string; None otherwise (bools too)."
	if isinstance(value, bool):
		return None
	if isinstance(value, int):
		return value
	if isinstance(value, float) and value.is_integer():
		return int(value)
	if isinstance(value, str) and value.strip().lstrip("-").isdigit():
		return int(value.strip())
	return None

def _as_bool(value):
	return value is True or value in (1, "1", "true", "True")

def _points_str(value):
	return f"{value:.2f}"

def _client_points(value):
	"attacker_points of the client (score.value.toFixed(2)) -> '57.00', clamped to 0..100."
	try:
		p = float(value)
	except (TypeError, ValueError):
		return _points_str(0)
	if not math.isfinite(p):
		p = 0.0
	return _points_str(min(100.0, max(0.0, round(p, 2))))

def _round_half_up(x):
	"Math.round of AS3."
	return int(math.floor(x + 0.5))

def _cfg():
	return get_game_config()

def _types():
	return _cfg().get("tournament_type") or {}

def _type_def(type_id):
	return _types().get(str(type_id))

def _is_weekly(defn):
	return (_as_int(defn.get("weekly_tournaments")) or 0) >= 1

def _complex_limit():
	return _as_int(_cfg()["globals"].get("TOURNAMENT_MAX_NUMBER_COMPLEX_UNITS")) or 0

def _num_formations():
	return len(_cfg().get("tournament_formations") or [])

def _town(save, town_id):
	town_id = _as_int(town_id)
	if town_id is None or not 0 <= town_id < len(save["maps"]):
		return 0
	return town_id


# --- units and teams ----------------------------------------------------------------------------------------------

def _unit_item(unit_id):
	item = get_item_from_id(unit_id) if unit_id and unit_id > 0 else None
	return item if item and item.get("type") == "u" else None

def unit_allowed(unit_id):
	"What the client lets you put in a tournament team (SelectionTeamWindow.parseUnits)."
	item = _unit_item(unit_id)
	if not item:
		return False
	if unit_id in (_cfg()["globals"].get("TOURNAMENT_UNITS_NOT_ALLOWED") or []):
		return False
	return (_as_int(item.get("subcat_functional")) or 0) not in EXCLUDED_SUBCAT_FUNCTIONAL

def _is_complex(unit_id):
	item = _unit_item(unit_id)
	return bool(item) and item.get("groups") in COMPLEX_GROUPS

def _units_limit(unit_id):
	item = _unit_item(unit_id)
	return (_as_int(item.get("units_limit")) or 0) if item else 0

def _unit_stats(unit_id):
	"(damage per second, life, velocity) from the config."
	if unit_id not in _unit_cache:
		item = _unit_item(unit_id) or {}
		attack = _as_int(item.get("attack")) or 0
		interval = max(1, _as_int(item.get("attack_interval")) or 1)
		_unit_cache[unit_id] = (attack * CLIENT_FPS / interval, _as_int(item.get("life")) or 0, _as_int(item.get("velocity")) or 0)
	return _unit_cache[unit_id]

def _power(unit_id):
	dps, life, _ = _unit_stats(unit_id)
	return dps * life

def validate_team(team):
	"The team a player sends -> 20 slots (0 = empty), or None if the client would not have allowed it."
	if not isinstance(team, list) or len(team) > TEAM_SIZE:
		return None
	slots = []
	for value in team:
		unit_id = _as_int(value)
		if unit_id is None or unit_id < 0 or (unit_id and not unit_allowed(unit_id)):
			return None
		slots.append(unit_id)
	slots += [0] * (TEAM_SIZE - len(slots))
	counts = Counter(u for u in slots if u)
	if not counts:
		return None
	if sum(n for u, n in counts.items() if _is_complex(u)) > _complex_limit():
		return None
	for unit_id, n in counts.items():
		limit = _units_limit(unit_id)
		if limit > 0 and n > limit:
			return None
	return slots

def build_team(army):
	"Strongest TEAM_SIZE units of an army ({unit id: count}) the client accepts, strongest first."
	units = []
	for unit_id, count in army.items():
		if not unit_allowed(unit_id):
			continue
		limit = _units_limit(unit_id)
		units += [unit_id] * (min(count, limit) if limit > 0 else count)
	units.sort(key=lambda u: (-_power(u), u))
	team, complex_used = [], 0
	for unit_id in units:
		if len(team) == TEAM_SIZE:
			break
		if _is_complex(unit_id):
			if complex_used >= _complex_limit():
				continue
			complex_used += 1
		team.append(unit_id)
	return team + [0] * (TEAM_SIZE - len(team))

def formation_for(value, save):
	"Formation index 0..len(tournament_formations)-1: the request's, else the saved one, else 0."
	n = _num_formations()
	for candidate in (value, save["privateState"].get("tournamentFormation")):
		f = _as_int(candidate)
		if f is not None and 0 <= f < n:
			return f
	return 0


# --- bot empires --------------------------------------------------------------------------------------------------

def load_bots():
	"Bot empires of villages/enemy_static (made by tools/make_bots.py): name, level, country and tournament team."
	global _bots
	if _bots is not None:
		return _bots
	bots = []
	folder = os.path.join(VILLAGES_DIR, "enemy_static")
	files = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
	for file in files:
		if not file.endswith(".json"):
			continue
		try:
			with open(os.path.join(folder, file), encoding="utf-8") as f:
				village = json.load(f)
			info = village["playerInfo"]
			_map = village["maps"][0]
		except (OSError, ValueError, KeyError, IndexError, TypeError):
			log.warning(f"[T] Bot file {file} unreadable, not used in tournaments")
			continue
		army = Counter()
		for item in _map.get("items") or []:
			unit_id = _as_int(item[0]) if isinstance(item, list) and item else None
			if unit_id:
				army[unit_id] += 1
		team = build_team(army)
		pid = str(info.get("pid") or "")
		if not pid or not any(team):
			continue
		bots.append({
			"pid": pid,
			"name": str(info.get("name") or pid),
			"level": _as_int(_map.get("level")) or 1,
			"country": str(info.get("country") or ""),
			"pic": str(info.get("pic") or ""),
			"team": team,
		})
	_bots = bots
	return bots

def _type_tier(type_id):
	"(tier, number of tiers): regular types ordered by resource (gold first) then entry cost."
	types = _types()
	regular = [tid for tid, d in types.items() if not _is_weekly(d)]
	regular.sort(key=lambda tid: (types[tid].get("resource_type") == "c", _as_int(types[tid].get("cost")) or 0, tid))
	return (regular.index(type_id) if type_id in regular else 0), max(1, len(regular))

def _tier_offset(type_id):
	"Type tier minus the middle tier: -3 (NEWBIES) .. +3 (THE BEST) with 7 regular types."
	tier, tiers = _type_tier(type_id)
	return tier - (tiers - 1) / 2


# --- generated rivals (regular types) -----------------------------------------------------------------------------

_rival_catalog_cache = None

def team_strength(team):
	"Lanchester strength F * H of a team (what simulate_battle compares, without the noise)."
	army = _army(team)
	return army["F"] * army["H"]

def _unit_role(item):
	"Role of a unit in a rival style, from its config entry."
	groups = str(item.get("groups") or "")
	sub = _as_int(item.get("subcat_functional")) or 0
	if groups in COMPLEX_GROUPS:
		return "complex"
	if groups == "draggy":
		return "draggy"
	if " big " in f" {groups} " or groups == "snake":
		return "monster"
	reach = _as_int(item.get("attack_range")) or 0
	if sub == 81 and reach >= 5:		# catapults, cannons, ballistas; rams fight up close: infantry
		return "siege"
	if sub == 77:
		return "hero"
	if reach >= 5:
		return "archer"
	if sub == 79:
		return "cavalry"
	return "infantry"

def rival_catalog():
	"{role: [(power, unit id), ...] weakest first}: the units a generated rival may field."
	global _rival_catalog_cache
	if _rival_catalog_cache is not None:
		return _rival_catalog_cache
	try:
		sprites = set(os.listdir(os.path.join(ASSETS_DIR, "buildingsprites")))
		thumbs = set(os.listdir(os.path.join(ASSETS_DIR, "buildingthumbs")))
	except OSError:
		sprites = thumbs = set()
	catalog = {}
	seen = set()
	for raw in _cfg().get("items") or []:
		unit_id = _as_int(raw.get("id"))
		if unit_id is None or unit_id in seen:
			continue
		seen.add(unit_id)
		item = _unit_item(unit_id)		# the entry the client uses (later duplicates win)
		if not item or not unit_allowed(unit_id) or item.get("race") != "h":
			continue
		if (_as_int(item.get("subcat_functional")) or 0) in RIVAL_EXCLUDED_SUBCATS:
			continue
		name = str(item.get("name") or "")
		if any(part in name for part in RIVAL_EXCLUDED_NAME_PARTS):
			continue
		img = item.get("img_name")
		if f"{img}.swf" not in sprites or f"{img}.jpg" not in thumbs:
			continue
		dps, life, _ = _unit_stats(unit_id)
		if dps <= 0 or life <= 0:
			continue
		catalog.setdefault(_unit_role(item), []).append((dps * life, unit_id))
	for units in catalog.values():
		units.sort()
	_rival_catalog_cache = catalog
	return catalog

def draw_difficulty(type_id, rng):
	"log2 of a rival's strength multiplier: truncated normal around the type's tier mean (see RIVAL_SIGMA)."
	mean = RIVAL_TIER_STEP * _tier_offset(type_id)
	while True:
		z = rng.gauss(0.0, 1.0)
		if abs(z) <= RIVAL_CLIP_SIGMAS:
			return mean + RIVAL_SIGMA * z

def rival_name(rng):
	"A made-up player name: syllables, sometimes a title in front or a number behind."
	for _ in range(20):
		base = rng.choice(RIVAL_NAME_HEADS) + rng.choice(RIVAL_NAME_MIDS) + rng.choice(RIVAL_NAME_TAILS)
		r = rng.random()
		if r < 0.2:
			name = f"{rng.choice(RIVAL_NAME_TITLES)} {base}"
		elif r < 0.4:
			name = f"{base}{rng.randint(1, 99)}"
		else:
			name = base
		if 3 <= len(name) <= 16:
			return name
	return base[:16]

def _near(units, per_unit, k, rng):
	"k distinct unit kinds of a role ladder, drawn around per_unit power (kernel RIVAL_KERNEL in ln power)."
	ranked = sorted(units, key=lambda pu: (abs(math.log(pu[0] / per_unit)), pu[1]))[:max(6, 3 * k)]
	weights = [math.exp(-math.log(p / per_unit) ** 2 / (2 * RIVAL_KERNEL ** 2)) for p, _ in ranked]
	top = max(weights)
	if top > 0:
		weights = [max(w, top * 1e-3) for w in weights]
	else:		# every kind far from the target (underflow): the nearest first
		weights = [1.0 / (i + 1) for i in range(len(ranked))]
	out = []
	while ranked and len(out) < k:
		i = _weighted_index(weights, rng)
		out.append(ranked.pop(i)[1])
		weights.pop(i)
	return out

def _weighted_index(weights, rng):
	r = rng.random() * sum(weights)
	acc = 0.0
	for i, w in enumerate(weights):
		acc += w
		if r < acc:
			return i
	return len(weights) - 1

def _split(n, shares, rng):
	"n slots over the keys of `shares` by largest remainder (ties broken at random)."
	total = sum(shares.values())
	raw = {key: n * s / total for key, s in shares.items()}
	out = {key: int(v) for key, v in raw.items()}
	order = sorted(raw, key=lambda key: (-(raw[key] - out[key]), rng.random()))
	for key in order[:n - sum(out.values())]:
		out[key] += 1
	return out

def _rival_style(catalog, per_unit, rng):
	"(style name, {role: share}) among the styles that have units near the per-unit power target."
	def usable(role):
		return any(per_unit / RIVAL_WINDOW <= p <= per_unit * RIVAL_WINDOW for p, _ in catalog.get(role, ()))
	styles = []
	for name, (weight, roles) in RIVAL_STYLES.items():
		main = max(roles, key=lambda role: roles[role])
		if not usable(main):
			continue
		shares = {role: s * rng.uniform(0.7, 1.3) for role, s in roles.items() if usable(role)}
		styles.append((name, weight, shares))
	if not styles:		# far below or above every unit: the nearest units of any role
		nearest = min((abs(math.log(p / per_unit)), role) for role, units in catalog.items() for p, _ in units)[1]
		return "mixed", {nearest: 1.0}
	name, _, shares = styles[_weighted_index([w for _, w, _ in styles], rng)]
	return name, shares

def _tune(slots, target, catalog):
	"""Greedy one-unit moves until the team strength is within RIVAL_TOLERANCE of the target: a slot becomes the next
	weaker/stronger unit of its role or another kind of its role already in the team (a new kind costs
	RIVAL_NEW_KIND_COST: keeps the team readable). Only when no such move helps: a kind of another role of the team,
	then (too strong) dropping the weakest unit (very easy rivals of weak teams). units_limit and the complex cap hold
	after every move."""
	ladders = {role: [u for _, u in units] for role, units in catalog.items()}
	stats = {}
	def st(u):
		if u not in stats:
			stats[u] = _unit_stats(u)
		return stats[u]
	F = sum(st(u)[0] for _, u in slots)
	H = sum(st(u)[1] for _, u in slots)
	counts = Counter(u for _, u in slots)
	for _ in range(RIVAL_TUNE_STEPS):
		err = math.log(F * H / target)
		if abs(err) <= RIVAL_TOLERANCE:
			break
		best = None
		for i, (role, u) in enumerate(slots):
			du, lu, _ = st(u)
			cands = {c for r, c in slots if r == role and c != u}		# the style stays: moves inside the role
			ladder = ladders[role]
			k = ladder.index(u)
			for step in (-1, 1):		# nearest weaker / stronger kind of the role (skipping equal power)
				j = k + step
				while 0 <= j < len(ladder):
					c = ladder[j]
					if st(c)[0] * st(c)[1] != du * lu:
						cands.add(c)
						break
					j += step
			for c in cands:
				limit = _units_limit(c)
				if limit > 0 and counts[c] >= limit:
					continue
				dc, lc, _ = st(c)
				new_err = abs(math.log((F - du + dc) * (H - lu + lc) / target))
				if new_err >= abs(err) - 1e-12:
					continue
				score = new_err + (RIVAL_NEW_KIND_COST if counts[c] <= 0 else 0.0)
				if best is None or score < best[0]:
					best = (score, i, c)
		if best is None:		# stuck at the end of a ladder: a kind of another role already in the team
			role_of = {c: r for r, c in slots}
			n_complex = sum(1 for r, _ in slots if r == "complex")
			for i, (role, u) in enumerate(slots):
				du, lu, _ = st(u)
				for c, rc in role_of.items():
					if rc == role:
						continue
					limit = _units_limit(c)
					if (limit > 0 and counts[c] >= limit) or (rc == "complex" and n_complex >= _complex_limit()):
						continue
					dc, lc, _ = st(c)
					new_err = abs(math.log((F - du + dc) * (H - lu + lc) / target))
					if new_err < abs(err) - 1e-12 and (best is None or new_err < best[0]):
						best = (new_err, i, c, rc)
		if best is None and err > 0 and len(slots) > 1:		# no weaker kind left: drop the weakest unit
			i = min(range(len(slots)), key=lambda i: (_power(slots[i][1]), i))
			du, lu, _ = st(slots[i][1])
			if (F - du) > 0 and (H - lu) > 0 and abs(math.log((F - du) * (H - lu) / target)) < abs(err):
				best = (0.0, i, None)
		if best is None:
			break
		i, c = best[1], best[2]
		role, u = slots[i]
		new_role = best[3] if len(best) > 3 else role
		F -= st(u)[0]
		H -= st(u)[1]
		counts[u] -= 1
		if c is None:
			slots.pop(i)
			continue
		F += st(c)[0]
		H += st(c)[1]
		counts[c] += 1
		slots[i] = (new_role, c)
	return slots

def _escalate(slots, target, per_unit, catalog, rng):
	"""The style's units are too weak for the target (very strong user teams): the weakest slots become
	dragons/gods/colossi (up to TOURNAMENT_MAX_NUMBER_COMPLEX_UNITS), then the team is tuned again."""
	def err(team_slots):
		return math.log(team_strength([u for _, u in team_slots]) / target)
	complex_units = catalog.get("complex") or []
	if not complex_units or err(slots) >= -RIVAL_TOLERANCE:
		return slots
	kinds = _near([pu for pu in complex_units if pu[0] >= per_unit] or complex_units[-2:], per_unit, 2, rng)
	k = 0
	while err(slots) < -RIVAL_TOLERANCE and sum(1 for r, _ in slots if r == "complex") < _complex_limit():
		weakest = min((i for i, (r, _) in enumerate(slots) if r != "complex"), key=lambda i: (_power(slots[i][1]), i), default=None)
		if weakest is None:
			break
		u = kinds[k % len(kinds)]
		limit = _units_limit(u)
		if limit > 0 and sum(1 for _, c in slots if c == u) >= limit:
			u = next((c for _, c in reversed(complex_units) if _units_limit(c) <= 0), u)
		trial = list(slots)
		trial[weakest] = ("complex", u)
		trial = _tune(trial, target, catalog)
		if abs(err(trial)) >= abs(err(slots)):		# a ladder step short, not a weak style: keep the team
			break
		slots = trial
		k += 1
	return slots

def _front_slots(formation):
	"Team slot indices, front first, for the side the rival stands on (x = 90 + 2 * column: column 0 is the front)."
	try:
		grid = json.loads(_cfg()["tournament_formations"][formation]["formation"])
		order = sorted((c, r, slot) for r, row in enumerate(grid) for c, slot in enumerate(row))
		slots = [slot for _, _, slot in order]
		if sorted(slots) == list(range(TEAM_SIZE)):
			return slots
	except (KeyError, IndexError, TypeError, ValueError):
		pass
	return list(range(TEAM_SIZE))

def _arrange(units, formation):
	"20 team slots: melee in the front columns (sturdiest first), ranged behind them (longest range last)."
	def key(u):
		item = _unit_item(u) or {}
		rng_ = _as_int(item.get("attack_range")) or 0
		return (rng_ >= 5, rng_, -_unit_stats(u)[1], u)
	team = [0] * TEAM_SIZE
	for slot, u in zip(_front_slots(formation), sorted(units, key=key)):
		team[slot] = u
	return team

def make_rival_team(target, rng):
	"(team, style, formation): a team of about `target` strength (F * H) in one style, valid for validate_team."
	catalog = rival_catalog()
	floor = min(p for units in catalog.values() for p, _ in units)
	target = max(target, floor)
	n = TEAM_SIZE
	if target < n * n * floor:
		n = max(1, int(math.sqrt(target / floor)))
	per_unit = target / (n * n)
	style, shares = _rival_style(catalog, per_unit, rng)
	allot = _split(n, shares, rng)
	if allot.get("complex", 0) > _complex_limit():		# dragons, gods, colossi: the client's cap
		extra = allot["complex"] - _complex_limit()
		allot["complex"] -= extra
		others = [r for r in allot if r != "complex"] or [r for r in ("draggy", "archer", "infantry") if r in catalog][:1]
		for r in others[:1]:
			allot[r] = allot.get(r, 0) + extra
	slots = []
	counts = Counter()
	for role in sorted(allot):
		need = allot[role]
		if need <= 0 or role not in catalog:
			continue
		kinds = _near(catalog[role], per_unit, 1 if need <= 5 else 2 if need <= 12 else 3, rng)
		split = _split(need, {u: rng.uniform(0.5, 1.5) for u in kinds}, rng)
		spare = [u for _, u in sorted(catalog[role], key=lambda pu: abs(math.log(pu[0] / per_unit)))]
		for u in kinds:
			for _ in range(split[u]):
				pick = u
				limit = _units_limit(pick)
				if limit > 0 and counts[pick] >= limit:		# units_limit: the nearest kind with room
					pick = next((c for c in spare if _units_limit(c) <= 0 or counts[c] < _units_limit(c)), None)
				if pick is None:
					break
				counts[pick] += 1
				slots.append((role, pick))
	if not slots:		# cannot happen (every role has units without a limit); a team is never empty
		slots = [min((p, role, u) for role, units in catalog.items() for p, u in units)[1:]]
	slots = _tune(slots, target, catalog)
	slots = _escalate(slots, target, per_unit, catalog, rng)
	formation = rng.randrange(max(1, _num_formations()))
	team = _arrange([u for _, u in slots], formation)
	if validate_team(team) != team:		# cannot happen with the rules above; never send the client a bad team
		log.warning(f"[T] generated team {team} not valid, rebuilt")
		team = build_team(Counter(u for u in team if u))
	return team, style, formation

def make_rivals(user_team, player_level, type_id, seed, taken_names=()):
	"""The RIVAL_COUNT rivals of a regular tournament: same seed -> same rivals. Each one: a made-up name, a country,
	a level near the player's (shifted by the type's tier), a strength multiplier drawn by draw_difficulty and a team of
	that strength. user_id: the pid of a bot empire of villages/enemy_static with an avatar no other rival has (the
	client shows getUserPhoto(user_id), that save's picture; the bot itself does not take part)."""
	if not rival_catalog():		# no unit sprites/thumbnails found (assets missing): no tournament
		log.warning("[T] no unit for generated rivals (assets/buildingsprites, buildingthumbs?)")
		return None
	rng = random.Random(f"rivals:{seed}")
	strength = max(team_strength(user_team), 1.0)
	by_pic = {}
	for b in load_bots():
		by_pic.setdefault(b["pic"], []).append(b["pid"])
	pics = sorted(by_pic)
	rng.shuffle(pics)
	carriers = [rng.choice(sorted(by_pic[p])) for p in pics]
	if len(carriers) < RIVAL_COUNT:		# fewer avatars than rivals: any distinct bot ids
		carriers += [b["pid"] for b in load_bots() if b["pid"] not in carriers]
	if len(carriers) < RIVAL_COUNT:
		return None
	offset = _tier_offset(type_id)
	names = {str(n).lower() for n in taken_names}
	rivals = []
	for k in range(RIVAL_COUNT):
		r = random.Random(f"rivals:{seed}:{k}")
		name = rival_name(r)
		while name.lower() in names:
			name = rival_name(r)
		names.add(name.lower())
		x = draw_difficulty(type_id, r)
		team, style, formation = make_rival_team(strength * 2 ** x, r)
		level = player_level + _round_half_up(offset * RIVAL_LEVEL_STEP_PER_TIER) + r.randint(-RIVAL_LEVEL_JITTER, RIVAL_LEVEL_JITTER)
		rivals.append({
			"user_id": carriers[k],
			"user_name": name,
			"level": min(RIVAL_MAX_LEVEL, max(MIN_LEVEL_TOURNAMENT, level)),
			"country": r.choice(RIVAL_COUNTRIES),
			"team": team,
			"formation": formation,
			"abandonned": "0",
			# server only (not in the client's view): how the rival was made
			"style": style,
			"difficulty": round(2 ** x, 3),
			"strength_ratio": round(team_strength(team) / strength, 3),
		})
	return rivals

def rival_profile(viewer_id, uid):
	"""get_public_player_info.php answer for a generated rival of viewer_id's current tournament, None otherwise.
	A rival's user_id is a bot empire's pid (its picture), so without this the profile button of the tournament room
	shows that bot empire. NOT wired in: server.py get_public_player_info_response would return this first."""
	save = session(str(viewer_id)) if viewer_id else None
	st = ((save or {}).get("privateState") or {}).get(STATE_KEY)
	t = st.get("current") if isinstance(st, dict) else None
	if not isinstance(t, dict):
		return None
	p = next((p for p in (t.get("players") or [])[1:] if p.get("user_id") == str(uid) and "style" in p), None)
	if p is None:
		return None
	return {
		"name": p["user_name"], "level": p["level"], "map_names": [], "honor_points": 0, "country": p["country"],
		"last_logged_in": t.get("date_created"), "attacks_won": 0, "attacks_lost": 0, "pid": p["user_id"],
		"teams": {"tournament": list(p["team"])},
	}

def _weekly_bots(defn):
	bots = []
	for uid, b in sorted((defn.get("weekly_opponent") or {}).items()):
		team = [(_as_int(u) or 0) for u in (b.get("team") or [])][:TEAM_SIZE]
		bots.append({
			"user_id": str(uid),
			"user_name": str(b.get("user_name") or uid),
			"level": _as_int(b.get("level")) or 1,
			"country": str(b.get("country") or ""),
			"team": team + [0] * (TEAM_SIZE - len(team)),
		})
	return bots


# --- battle simulation (bot matches) ------------------------------------------------------------------------------

def _army(team):
	units = [u for u in team if u]
	firepower = life = velocity = 0
	for unit_id in units:
		dps, hp, vel = _unit_stats(unit_id)
		firepower += dps
		life += hp
		velocity += vel
	return {"n": len(units), "slots": len(team), "F": firepower, "H": life, "V": velocity / len(units) if units else 0}

def simulate_battle(att_team, def_team, rng):
	"""A tournament match fought by the server. Lanchester square law on the armies' total firepower F (config
	attack per second) and life H: strength S = F * H, each S times a lognormal noise. The stronger army wins with
	sqrt(1 - S_loser / S_winner) of its units, the fight lasts atanh(sqrt(S_loser / S_winner)) / sqrt(aF/aH * dF/dH)
	seconds after both armies walked half the arena. Points use the client's formula (point_type 0)."""
	att, dfn = _army(att_team), _army(def_team)
	s_att = att["F"] * att["H"] * math.exp(rng.gauss(0, BATTLE_NOISE_SIGMA))
	s_def = dfn["F"] * dfn["H"] * math.exp(rng.gauss(0, BATTLE_NOISE_SIGMA))
	won = s_att > s_def
	win, lose, s_win, s_lose = (att, dfn, s_att, s_def) if won else (dfn, att, s_def, s_att)
	ratio = min(1.0, s_lose / s_win) if s_win > 0 else 1.0
	alive = min(win["n"], max(1, _round_half_up(win["n"] * math.sqrt(1 - ratio)))) if win["n"] else 0

	if att["F"] > 0 and dfn["F"] > 0 and att["H"] > 0 and dfn["H"] > 0:
		rate = math.sqrt((att["F"] / att["H"]) * (dfn["F"] / dfn["H"]))
		fight = math.atanh(min(math.sqrt(ratio), MAX_TANH)) / rate
	else:
		fight = lose["H"] / win["F"] if win["F"] > 0 else 0
	speeds = [v for v in (att["V"], dfn["V"]) if v > 0]
	tiles_per_second = (sum(speeds) / len(speeds)) * CLIENT_FPS / TILE_STEP_PX if speeds else 0
	approach = ((ARENA_ENEMY_X - ARENA_PLAYER_X) / 2) / tiles_per_second if tiles_per_second else 0
	duration = max(1, _round_half_up(approach + fight))

	att_alive = alive if won else 0
	def_alive = 0 if won else alive
	points = (50 if won else 0) + 25 * att_alive / max(1, att["slots"]) + 25 * (dfn["slots"] - def_alive) / max(1, dfn["slots"])
	points = min(100, max(0, _round_half_up(points)))
	return {"attacker_won": won, "attacker_points": points, "duration": duration, "attacker_alive": att_alive, "defender_alive": def_alive}


# --- state --------------------------------------------------------------------------------------------------------

def _state(save):
	privateState = save["privateState"]
	st = privateState.get(STATE_KEY)
	if not isinstance(st, dict):
		st = {}
		privateState[STATE_KEY] = st
	if not isinstance(st.get("next_id"), int):
		st["next_id"] = 1
	if not isinstance(st.get("pending_refunds"), list):
		st["pending_refunds"] = []
	if not isinstance(st.get("weekly"), dict):
		st["weekly"] = {}
	if not isinstance(st.get("current"), dict):
		st["current"] = None
	return st

def _player_id(t):
	return t["players"][0]["user_id"]

def _seat(t, user_id):
	for p in t["players"]:
		if p["user_id"] == user_id:
			return p
	return None

def _user_matches(t):
	uid = _player_id(t)
	return [m for m in t["matches"] if m["attacker_id"] == uid]

def _match_playing(t):
	if t["date_finished"] is not None:
		return False
	return any(m["date_started"] is not None and not m["finished"] for m in _user_matches(t))

def _expiry(t):
	defn = _type_def(t["type"])
	hours = _as_int(defn.get("duration")) if defn else None
	return t["date_ready"] + hours * 3600 if hours else None

def standings(t):
	"Scoreboard like the client: players with matches and not abandoned, score desc, time asc."
	rows = []
	for idx, p in enumerate(t["players"]):
		matches = [m for m in t["matches"] if m["attacker_id"] == p["user_id"]]
		if not matches or p.get("abandonned") == "1":
			continue
		done = [m for m in matches if m["finished"]]
		rows.append({
			"user_id": p["user_id"],
			"score": round(sum(float(m["attacker_points"]) for m in done), 2),
			"time": sum(int(m["date_finished"]) - int(m["date_started"]) for m in done),
			"played": len(done),
			"idx": idx,
		})
	rows.sort(key=lambda r: (-r["score"], r["time"], r["idx"]))
	return rows

def _give_prize(save, prize, town_id):
	"A config prize {g|c: n, u: {unit id: n}} -> coins of the town, cash, units in the town's storage."
	town_id = _town(save, town_id)
	_map = save["maps"][town_id]
	given = {}
	gold = _as_int(prize.get("g")) or 0
	cash = _as_int(prize.get("c")) or 0
	if gold > 0:
		add_map_currency(_map, "coins", gold)
		given["g"] = gold
	if cash > 0:
		add_cash(save, cash)
		given["c"] = cash
	units = {}
	for unit_id, n in (prize.get("u") or {}).items():
		unit_id, n = _as_int(unit_id), _as_int(n) or 1
		if unit_id and get_item_from_id(unit_id):
			add_store_item(_map, unit_id, n)
			register_bought_unit(save, unit_id, town_id)
			units[str(unit_id)] = n
	if units:
		given["u"] = units
	return given

def _honor_for(defn, position):
	try:
		honor = json.loads(defn.get("honor_points") or "[]")
	except (TypeError, ValueError):
		return 0
	if not position or position > len(honor):
		return 0
	return max(0, _as_int(honor[position - 1]) or 0)

def _finalize(save, st, t, now):
	"The tournament just ended: give the prize/honor (regular) or record the weekly score."
	if t.get("finalized"):
		return
	t["finalized"] = True
	defn = _type_def(t["type"]) or {}
	uid = _player_id(t)
	rows = standings(t)
	position = next((i + 1 for i, r in enumerate(rows) if r["user_id"] == uid), None)
	result = {"position": position, "honor": 0, "prize": None}
	name = save["playerInfo"]["name"]
	if _is_weekly(defn):
		row = next((r for r in rows if r["user_id"] == uid), None)
		if row:
			_weekly_record(save, st, t, {"points": row["score"], "time": row["time"], "matches": row["played"]}, now)
	else:
		honor = _honor_for(defn, position)
		if honor:
			save["playerInfo"]["honor_points"] += honor
			result["honor"] = honor
		prizes = defn.get("prize") or []
		reward = _as_int(t["reward_id"])
		if position == 1 and reward is not None and 0 <= reward < len(prizes):
			result["prize"] = _give_prize(save, prizes[reward], t["town_id"])
	t["result"] = result
	log.info(f"[T] [{name}] tournament {t['id']} (type {t['type']}) finished: position {position}, honor {result['honor']}, prize {result['prize']}")

def _resolve_bot_match(t, m, ts):
	att, vic = _seat(t, m["attacker_id"]), _seat(t, m["victim_id"])
	rng = random.Random(f"{t['seed']}:{m['attacker_id']}:{m['victim_id']}")
	r = simulate_battle(att["team"], vic["team"], rng)
	m["finished"] = True
	m["attacker_won"] = r["attacker_won"]
	m["attacker_points"] = _points_str(r["attacker_points"])
	m["date_started"] = ts - r["duration"]
	m["date_finished"] = ts

def _advance(save, st, t, now):
	"Bot matches due by the user's progress (or all of them at the end of the duration); ends the tournament."
	if t["date_finished"] is not None:
		return False
	changed = False
	expiry = _expiry(t)
	expired = expiry is not None and now >= expiry
	user = _user_matches(t)
	done = sum(1 for m in user if m["finished"])
	order = t["bot_order"]
	due = len(order) if (expired or not user) else (len(order) * done + len(user) - 1) // len(user)
	ts = min(now, expiry) if expiry is not None else now
	for i in order[:due]:
		m = t["matches"][i]
		if not m["finished"]:
			_resolve_bot_match(t, m, ts)
			changed = True
	if expired or all(m["finished"] for m in t["matches"]):
		t["date_finished"] = ts
		_finalize(save, st, t, now)
		changed = True
	return changed


# --- weekly tournaments ---------------------------------------------------------------------------------------------

def _week(defn, now):
	"Week of `now` (Monday 00:00 local time): key, open period end, next week start."
	day = datetime.datetime.fromtimestamp(now)
	monday = datetime.datetime(day.year, day.month, day.day) - datetime.timedelta(days=day.weekday())
	open_days = min(7, _as_int(defn.get("weekly_tournaments")) or 0)
	end = int((monday + datetime.timedelta(days=open_days)).timestamp())
	return {
		"key": monday.strftime("%Y-%m-%d"),
		"end": end,
		"next": int((monday + datetime.timedelta(days=7)).timestamp()),
		"open": now < end,
	}

def _weekly_status(now):
	out = {}
	for tid, defn in _types().items():
		if _is_weekly(defn):
			w = _week(defn, now)
			out[tid] = {"open": "1" if w["open"] else "0", "full": "0", "timeLeft": max(0, (w["end"] if w["open"] else w["next"]) - now)}
	return out

def _better(a, b):
	"Is ranking row a above b (points desc, time asc)?"
	return (-a["points"], a["time"]) < (-b["points"], b["time"])

def _weekly_record(save, st, t, row, now):
	tid = t["type"]
	w = st["weekly"].get(tid)
	if isinstance(w, dict) and w.get("week") != t["week"]:
		_weekly_payout(save, st, tid, now, force=True)
		w = None
	if not isinstance(w, dict):
		w = {"week": t["week"], "end": t["week_end"], "best": None, "paid": False, "town_id": t["town_id"]}
		st["weekly"][tid] = w
	if w.get("best") is None or _better(row, w["best"]):
		w["best"] = row
		w["town_id"] = t["town_id"]

def bot_weekly_rows(type_id, week_key):
	"The bot empires' week: each one plays the weekly bots once (simulate_battle, seeded by week)."
	cache_key = (type_id, week_key)
	if cache_key not in _weekly_bot_entries:
		defn = _type_def(type_id) or {}
		opponents = _weekly_bots(defn)
		rows = []
		for b in load_bots():
			points = duration = 0
			for o in opponents:
				r = simulate_battle(b["team"], o["team"], random.Random(f"weekly:{type_id}:{week_key}:{b['pid']}:{o['user_id']}"))
				points += r["attacker_points"]
				duration += r["duration"] + WEEKLY_AI_WAIT_SECONDS
			rows.append({"user_id": b["pid"], "user_name": b["name"], "points": round(points, 2), "time": duration, "matches": len(opponents)})
		_weekly_bot_entries[cache_key] = rows
	return [dict(r) for r in _weekly_bot_entries[cache_key]]

def _weekly_rows(save, st, type_id, week_key, now):
	"Ranking of a week, best first; the user's row is the best of his week (with the running tournament)."
	uid = str(save["playerInfo"]["pid"])
	rows = bot_weekly_rows(type_id, week_key)
	for other in all_saves_userid():
		if other == uid:
			continue
		osave = session(other)
		w = ((osave or {}).get("privateState", {}).get(STATE_KEY) or {}).get("weekly", {}).get(type_id) if osave else None
		if isinstance(w, dict) and w.get("week") == week_key and w.get("best"):
			rows.append(dict(w["best"], user_id=other, user_name=osave["playerInfo"]["name"]))
	own = None
	w = st["weekly"].get(type_id)
	if isinstance(w, dict) and w.get("week") == week_key and w.get("best"):
		own = dict(w["best"])
	t = st["current"]
	if t and t["type"] == type_id and t.get("week") == week_key and not t.get("finalized"):
		running = next((r for r in standings(t) if r["user_id"] == uid), None)
		if running:
			running = {"points": running["score"], "time": running["time"], "matches": running["played"]}
			if own is None or _better(running, own):
				own = running
	if own is None:
		own = {"points": 0, "time": 0, "matches": 0}
	rows.append(dict(own, user_id=uid, user_name=save["playerInfo"]["name"]))
	rows.sort(key=lambda r: (-r["points"], r["time"], r["user_id"] != uid, r["user_id"]))
	return rows

def _weekly_payout(save, st, type_id, now, force=False):
	"After the week closed: the prize of the user's final rank, once."
	w = st["weekly"].get(type_id)
	defn = _type_def(type_id)
	if not isinstance(w, dict) or w.get("paid") or not w.get("best") or not defn:
		return False
	if not force and now < w["end"]:
		return False
	t = st["current"]
	if not force and t and t["type"] == type_id and t.get("week") == w["week"] and not t.get("finalized"):
		return False	# a tournament of that week is still running
	uid = str(save["playerInfo"]["pid"])
	rows = _weekly_rows(save, st, type_id, w["week"], now)
	rank = next(i + 1 for i, r in enumerate(rows) if r["user_id"] == uid)
	prizes = defn.get("prize") or []
	given = None
	if rank <= min(WEEKLY_PRIZED_RANKS, len(prizes)):
		given = _give_prize(save, prizes[rank - 1], w.get("town_id", 0))
	w["paid"] = True
	w["result"] = {"rank": rank, "total": len(rows), "prize": given}
	log.info(f"[T] [{save['playerInfo']['name']}] weekly tournament {type_id} week {w['week']}: rank {rank}/{len(rows)}, prize {given}")
	return True

def _ranking_view(save, st, t, now):
	uid = _player_id(t)
	rows = _weekly_rows(save, st, t["type"], t["week"], now)
	top = {}
	for i, r in enumerate(rows[:WEEKLY_PRIZED_RANKS]):
		top[str(i + 1)] = {"user_id": r["user_id"], "user_name": r["user_name"], "points": r["points"], "time": r["time"], "matches": r["matches"]}
	rank = next(i + 1 for i, r in enumerate(rows) if r["user_id"] == uid)
	user = dict(rows[rank - 1])
	user["rank"] = rank
	return {"top": top, "user": user, "total_user": len(rows)}


# --- answers ------------------------------------------------------------------------------------------------------

def reward_ids(now):
	"Which of the type's prizes a new tournament plays for: rotates every day (local date), weekly types use 0."
	day = datetime.date.fromtimestamp(now).toordinal()
	out = {}
	for tid, defn in _types().items():
		prizes = defn.get("prize") or []
		if _is_weekly(defn) or not prizes:
			out[tid] = "0"
		else:
			out[tid] = str((day + (_as_int(tid) or 0)) % len(prizes))
	return out

def _match_view(m):
	return {
		"attacker_id": m["attacker_id"],
		"victim_id": m["victim_id"],
		"finished": m["finished"],
		"attacker_won": m["attacker_won"],
		"attacker_points": m["attacker_points"],
		"victim_points": _points_str(0),
		"date_started": m["date_started"],
		"date_finished": m["date_finished"],
	}

def _tournament_view(save, st, t, now):
	players = []
	for p in t["players"]:
		players.append({
			"user_id": p["user_id"],
			"user_name": p["user_name"],
			"level": p["level"],
			"country": p["country"],
			"team": list(p["team"]),
			"formation": p["formation"],
			"abandonned": p.get("abandonned", "0"),
			"matches": [_match_view(m) for m in t["matches"] if m["attacker_id"] == p["user_id"]],
		})
	view = {
		"tournament_id": t["id"],
		"tournament_type_id": t["type"],
		"reward_id": t["reward_id"],
		"private": t["private"],
		"owner": t["owner"],
		"owner_id": t["owner_id"],
		"point_type": str(POINT_TYPE),
		"date_created": t["date_created"],
		"date_ready": t["date_ready"],
		"date_finished": t["date_finished"],
		"match_playing": _match_playing(t),
		"players": players,
	}
	if t.get("week"):
		view["ranking"] = _ranking_view(save, st, t, now)
	return view

def _info(save, st, now):
	t = st["current"]
	return {
		"result": "OK",
		"tournament": _tournament_view(save, st, t, now) if t else None,
		"tournament_reward_id": reward_ids(now),
		"tournament_friends": [],
		"tournament_weekly": _weekly_status(now),
	}

def _refund_entry(st, type_id):
	"The client will give the entry cost back: remember it for tournament_refund_resources."
	defn = _type_def(type_id)
	cost = _as_int(defn.get("cost")) if defn else None
	if not defn or not cost or defn.get("resource_type") not in ("g", "c"):
		return {"refund": 0, "tournament_type_id": str(type_id)}
	st["pending_refunds"].append({"type": str(type_id), "res": defn["resource_type"], "amount": cost})
	return {"refund": 1, "tournament_type_id": str(type_id)}

def _tick(save, st, now):
	"Time based changes before every answer: end of the duration, weekly payouts."
	changed = False
	if st["current"]:
		changed = _advance(save, st, st["current"], now)
	for tid in list(st["weekly"].keys()):
		changed = _weekly_payout(save, st, tid, now) or changed
	return changed


# --- services -----------------------------------------------------------------------------------------------------

def _new_tournament(save, st, type_id, defn, private, team, formation, town_id, now):
	uid = str(save["playerInfo"]["pid"])
	tid = str(st["next_id"])
	st["next_id"] += 1
	seed = int(hashlib.sha256(f"{uid}:{tid}:{type_id}:{now}".encode("utf-8")).hexdigest()[:12], 16)
	rng = random.Random(seed)
	level = save["maps"][_town(save, town_id)]["level"]
	user = {
		"user_id": uid,
		"user_name": str(save["playerInfo"]["name"]),
		"level": level,
		"country": str(save["playerInfo"].get("country") or ""),
		"team": team,
		"formation": formation,
		"abandonned": "0",
	}
	if _is_weekly(defn):
		week = _week(defn, now)
		if not week["open"]:
			raise _Refused("NOK", True)
		bots = _weekly_bots(defn)
		for b in bots:
			b["formation"] = WEEKLY_BOT_FORMATION
			b["abandonned"] = "0"
		pairs = [(uid, b["user_id"]) for b in bots]	# the weekly bots don't play each other
	else:
		week = None
		bots = make_rivals(team, level, type_id, seed, taken_names=[user["user_name"]])
		if not bots:
			raise _Refused("NOK", True)
		seats = [uid] + [b["user_id"] for b in bots]
		pairs = [(a, v) for a in seats for v in seats if a != v]
	players = [user] + bots
	need = _as_int(defn.get("num_players")) or len(players)
	if len(players) < need:
		raise _Refused("NOK", True)
	matches = [{
		"attacker_id": a, "victim_id": v, "finished": False, "attacker_won": False,
		"attacker_points": _points_str(0), "date_started": None, "date_finished": None,
	} for a, v in pairs]
	bot_order = [i for i, m in enumerate(matches) if m["attacker_id"] != uid]
	rng.shuffle(bot_order)
	name = str(save["playerInfo"]["name"])
	t = {
		"id": tid,
		"type": type_id,
		"private": "1" if private else "0",
		"owner": name if private else "",
		"owner_id": uid if private else "",
		"seed": seed,
		"reward_id": reward_ids(now).get(type_id, "0"),
		"town_id": _town(save, town_id),
		"week": week["key"] if week else None,
		"week_end": week["end"] if week else None,
		"date_created": now,
		"date_ready": now,		# the bots are always ready
		"date_finished": None,
		"players": players,
		"matches": matches,
		"bot_order": bot_order,
		"finalized": False,
		"result": None,
	}
	log.info(f"[T] [{name}] {'created' if private else 'joined'} tournament {tid} (type {type_id} {defn.get('name')}) vs "
		+ ", ".join(f"{b['user_name']} L{b['level']}" + (f" {b['style']} x{b['difficulty']}" if "style" in b else "") for b in bots))
	return t

def _svc_join(save, st, data, town_id, now, private=False):
	type_id = str(data.get("tournament_type_id", ""))
	defn = _type_def(type_id)
	try:
		if defn is None:
			raise _Refused("NOK", False)
		if st["current"] is not None:
			raise _Refused("NOK", True)	# already playing one: the client paid again
		if private and _is_weekly(defn):
			raise _Refused("NOK", True)
		if not private and str(data.get("tournament_id") or ""):
			raise _Refused("NOK", True)	# a friend's tournament: there are none in single player
		if save["maps"][_town(save, town_id)]["level"] < MIN_LEVEL_TOURNAMENT:
			raise _Refused("NOK", True)
		team = validate_team(data.get("team"))
		if team is None:
			raise _Refused("NOTEAM", True)
		formation = formation_for(None if private else data.get("formation"), save)
		st["current"] = _new_tournament(save, st, type_id, defn, private, team, formation, town_id, now)
	except _Refused as refused:
		log.info(f"[T] [{save['playerInfo']['name']}] {'create' if private else 'join'} tournament type {type_id!r} refused: {refused.result}")
		resources = _refund_entry(st, type_id) if refused.refund else {"refund": 0, "tournament_type_id": type_id}
		return {"result": refused.result, "resources": resources}, refused.refund
	_advance(save, st, st["current"], now)
	return _info(save, st, now), True

def _svc_create(save, st, data, town_id, now):
	return _svc_join(save, st, data, town_id, now, private=True)

def _svc_get_info(save, st, data, town_id, now):
	return _info(save, st, now), False

def _find_user_match(st, data):
	t = st["current"]
	if not t or str(data.get("tournament_id", "")) != t["id"]:
		return t, None
	victim = str(data.get("victim_id", ""))
	uid = _player_id(t)
	m = next((m for m in t["matches"] if m["attacker_id"] == uid and m["victim_id"] == victim), None)
	return t, m

def _svc_start_match(save, st, data, town_id, now):
	t, m = _find_user_match(st, data)
	if not t or not m or m["finished"] or t["date_finished"] is not None:
		return {"result": "NOK"}, False
	m["date_started"] = now		# starting it again (game closed during the battle) restarts it
	return {"result": "OK"}, True

def _svc_finish_match(save, st, data, town_id, now):
	t, m = _find_user_match(st, data)
	if not t or not m or m["finished"] or t["date_finished"] is not None:
		log.warning(f"[T] [{save['playerInfo']['name']}] finish of an unknown/finished tournament match ignored: {data}")
		return {"result": "OK"}, False
	m["finished"] = True
	m["attacker_won"] = _as_bool(data.get("attacker_won"))
	m["attacker_points"] = _client_points(data.get("attacker_points"))
	m["date_finished"] = now
	if m["date_started"] is None or m["date_started"] > now:
		m["date_started"] = now
	log.info(f"[T] [{save['playerInfo']['name']}] tournament {t['id']}: vs {m['victim_id']} "
		+ f"{'won' if m['attacker_won'] else 'lost'} {m['attacker_points']} pts in {now - m['date_started']} s")
	_advance(save, st, t, now)
	return {"result": "OK"}, True

def _svc_leave(save, st, data, town_id, now):
	t = st["current"]
	if not t or str(data.get("tournament_id", "")) != t["id"]:
		return {"result": "OK", "resources": {"refund": 0, "tournament_type_id": t["type"] if t else ""}}, False
	started = any(m["date_started"] is not None for m in _user_matches(t))
	if t["date_finished"] is None and not started:
		resources = _refund_entry(st, t["type"])
	else:
		resources = {"refund": 0, "tournament_type_id": t["type"]}
	st["current"] = None
	log.info(f"[T] [{save['playerInfo']['name']}] left tournament {t['id']} (refund {resources['refund']})")
	return {"result": "OK", "resources": resources}, True

def _svc_cancel(save, st, data, town_id, now):
	return _svc_leave(save, st, data, town_id, now)

def _svc_clean(save, st, data, town_id, now):
	t = st["current"]
	if not t or t["date_finished"] is None:
		return {"result": "OK"}, False
	st["current"] = None
	return {"result": "OK"}, True

SERVICES = {
	"get_tournament_info": _svc_get_info,
	"create_tournament": _svc_create,
	"join_tournament": _svc_join,
	"start_tournament_match": _svc_start_match,
	"finish_tournament_match": _svc_finish_match,
	"leave_tournament": _svc_leave,
	"cancel_tournament": _svc_cancel,
	"clean_tournament": _svc_clean,
}

def handle(service, userid, data, town_id=0):
	"""A tournaments/<service>.php call -> the answer's "data" dict, or None for an unknown player/service.
	Holds save_lock (the answer is built from the live save) and writes the save if it changed."""
	if service not in SERVICES:
		return None
	with save_lock:
		save = session(str(userid))
		if save is None:
			return None
		if not isinstance(data, dict):
			data = {}
		now = timestamp_now()
		st = _state(save)
		changed = _tick(save, st, now)
		response, svc_changed = SERVICES[service](save, st, data, town_id, now)
		if changed or svc_changed:
			save_session(str(userid))
		return response


# --- commands (op.py) ---------------------------------------------------------------------------------------------

def pay_entry_fee(player, args, town_id):
	"tournament_substract_resources [res, amount, type id, private]: the type's entry cost, nothing else."
	if not isinstance(args, list) or len(args) < 3:
		return False
	res, amount, defn = args[0], _as_int(args[1]), _type_def(args[2])
	if defn is None or res != defn.get("resource_type") or amount is None or amount != _as_int(defn.get("cost")) or amount <= 0:
		log.warning(f"[T] entry fee {args} does not match the config")
		return False
	if res == "g":
		return pay_map_currency(player["maps"][_town(player, town_id)], "coins", amount)
	if res == "c":
		return pay_cash(player, amount)
	return False

def refund_entry_fee(player, args, town_id):
	"tournament_refund_resources [res, amount]: only a refund the server announced (resources.refund = 1)."
	if not isinstance(args, list) or len(args) < 2:
		return False
	res, amount = args[0], _as_int(args[1])
	st = _state(player)
	for i, pending in enumerate(st["pending_refunds"]):
		if pending["res"] == res and pending["amount"] == amount:
			del st["pending_refunds"][i]
			if res == "g":
				add_map_currency(player["maps"][_town(player, town_id)], "coins", amount)
			else:
				add_cash(player, amount)
			return True
	log.warning(f"[T] refund {args} was not announced by the server, refused")
	return False

def claim_reward(player, now=None):
	"win_reward_tournament: makes sure a finished tournament's prize was given (it normally is when it ends)."
	st = _state(player)
	t = st["current"]
	if t:
		_advance(player, st, t, timestamp_now() if now is None else now)
	return True
