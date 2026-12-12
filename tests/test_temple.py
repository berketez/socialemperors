"""Bahamut temple, step 11 (offer the Bahamut Heart, collection 23).

The client offers the step when the heart is in the inventory (PopupBahamutSupremeInvocationTemple.canDoStep:
Base.Main.numGifts(reward) >= 1). The server used to accept it only when collection 23 was completed, so a heart
from the shop, a gift or the cheat panel made the client send the step again on every load, each time ending in
"connection with the server was lost".

Run from the src folder:  ../venv/bin/python -m pytest tests/test_temple.py -q
"""

import uuid

import pytest

import server	# noqa: E402  (conftest.py sets SE_DATA_DIR / SE_APP_MODE first)
import sessions
import op
from engine import add_store_item, get_sb_temple
from get_game_config import get_collection_reward

CLIENT_SWF = "SocialEmpires1.4.07sec_fixed.swf"
HEART_COLLECTION = 23
STEP_HEART = 11


@pytest.fixture()
def client():
	server.app.config["TESTING"] = True
	with server.app.test_client() as c:
		yield c


@pytest.fixture()
def save(client):
	resp = client.post("/reg/new", data={
		"playername": "Temple" + uuid.uuid4().hex[:8], "AVATAR": "", "GAMEVERSION": CLIENT_SWF, "RUNNER": "RUFFLE",
	})
	assert resp.status_code == 302
	with client.session_transaction() as sess:
		pid = sess["USERID"]
	s = sessions.session(pid)
	sb = get_sb_temple()
	s["privateState"][sb["step"]] = list(range(STEP_HEART))
	s["privateState"]["collectionsCompleted"] = [c for c in s["privateState"]["collectionsCompleted"] if c != HEART_COLLECTION]
	return s


def _offer_heart(s):
	return op.cmd_sb_next_step(s, "next_temple_step", ['{"collection":%d}' % HEART_COLLECTION, STEP_HEART], CLIENT_SWF, 0)


def test_heart_reward_is_item_1410():
	assert get_collection_reward(HEART_COLLECTION) == 1410


def test_heart_in_inventory_without_collection_is_accepted(save):
	add_store_item(save["maps"][0], get_collection_reward(HEART_COLLECTION))
	assert _offer_heart(save) is True
	assert save["privateState"][get_sb_temple()["step"]][-1] == STEP_HEART


def test_completed_collection_without_heart_is_accepted(save):
	save["privateState"]["collectionsCompleted"].append(HEART_COLLECTION)
	assert _offer_heart(save) is True


def test_no_heart_and_no_collection_is_refused(save):
	save["maps"][0]["store"].pop(str(get_collection_reward(HEART_COLLECTION)), None)
	save["privateState"]["gifts"].pop(str(get_collection_reward(HEART_COLLECTION)), None)
	assert _offer_heart(save) is False
	assert STEP_HEART not in save["privateState"][get_sb_temple()["step"]]
