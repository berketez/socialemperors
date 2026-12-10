"""App's empire list (SE_APP_MODE=1): one name per empire, "Sil" with "Geri al", sound sliders on the game page.

Run from the src folder:  ../venv/bin/python -m pytest tests/test_empire_list.py -q
"""

import os
import urllib.parse
import uuid

import pytest

import server	# noqa: F401  (conftest.py sets SE_DATA_DIR / SE_APP_MODE first)
import sessions

CLIENT_SWF = "SocialEmpires1.4.07sec_fixed.swf"


@pytest.fixture()
def client():
	server.app.config["TESTING"] = True
	with server.app.test_client() as c:
		yield c


def register(client, name):
	form = {"playername": name, "AVATAR": "", "GAMEVERSION": CLIENT_SWF, "RUNNER": "RUFFLE"}
	return client.post("/reg/new", data=form)


def new_empire(client, name=None):
	name = name or "El" + uuid.uuid4().hex[:8]
	resp = register(client, name)
	assert resp.status_code == 302 and resp.headers["Location"].endswith("/play/ruffle")
	with client.session_transaction() as sess:
		return sess["USERID"], name


def save_path(userid):
	return os.path.join(sessions.SAVES_DIR, f"{userid}.save.json")


def test_same_name_is_refused(client):
	tag = uuid.uuid4().hex[:6]
	userid, _ = new_empire(client, "Dup " + tag)
	count = len(sessions.all_saves_userid())
	# case and repeated spaces don't make another name
	resp = register(client, "dUP  " + tag.upper())
	assert resp.status_code == 302
	loc = urllib.parse.urlparse(resp.headers["Location"])
	assert loc.path == "/reg"
	query = urllib.parse.parse_qs(loc.query)
	assert query["hata"] == ["ayni"] and query["ad"] == ["dUP  " + tag.upper()]
	assert len(sessions.all_saves_userid()) == count
	assert sessions.player_name_taken("dup " + tag) and not sessions.player_name_taken("dup " + tag + "x")
	# the page explains it, fills the name in again and knows the taken names for the warning while typing
	page = client.get(resp.headers["Location"]).get_data(as_text=True)
	assert "Bu isimde bir imparatorluğun zaten var" in page
	assert 'value="dUP  ' + tag.upper() + '"' in page
	assert '"dup ' + tag + '"' in page


def test_delete_then_restore(client):
	userid, name = new_empire(client)
	sessions.save_session(userid)
	assert os.path.isfile(save_path(userid))
	assert os.path.isdir(os.path.join(sessions.BACKUPS_DIR, userid))
	assert sessions.get_pvp_data(userid) is not None

	resp = client.post("/empire/delete", data={"USERID": userid})
	assert resp.status_code == 302 and "silindi=" + userid in resp.headers["Location"]
	# off the list, out of memory and the PvP pool; the files are kept in saves/deleted/<USERID>__<time>/
	assert sessions.session(userid) is None and sessions.get_pvp_data(userid) is None
	assert not os.path.exists(save_path(userid))
	assert not os.path.exists(os.path.join(sessions.BACKUPS_DIR, userid))
	folders = [d for d in os.listdir(sessions.DELETED_DIR) if d.startswith(userid + "__")]
	assert len(folders) == 1
	kept = os.listdir(os.path.join(sessions.DELETED_DIR, folders[0]))
	assert f"{userid}.save.json" in kept and "backups" in kept

	home = client.get(resp.headers["Location"]).get_data(as_text=True)
	assert f"<b>{name}</b> silindi." in home and 'action="/empire/restore"' in home
	assert f'data-userid="{userid}"' not in home.split('class="undo"')[1].split("</form>")[1]

	resp = client.post("/empire/restore", data={"USERID": userid})
	assert resp.status_code == 302
	assert sessions.session(userid)["playerInfo"]["name"] == name
	assert sessions.get_pvp_data(userid) is not None
	assert os.path.isfile(save_path(userid))
	assert os.path.isdir(os.path.join(sessions.BACKUPS_DIR, userid))
	assert not [d for d in os.listdir(sessions.DELETED_DIR) if d.startswith(userid + "__")]
	home = client.get("/").get_data(as_text=True)
	assert "silindi." not in home and f'data-userid="{userid}"' in home


def test_delete_refuses_unknown_and_unsafe_ids(client):
	new_empire(client)
	before = sorted(sessions.all_saves_userid())
	for bad in ("", "nobody", "../saves", "..", "a/b"):
		resp = client.post("/empire/delete", data={"USERID": bad})
		assert resp.status_code == 302 and urllib.parse.urlparse(resp.headers["Location"]).path == "/"
		assert "silindi" not in resp.headers["Location"]
		assert client.post("/empire/restore", data={"USERID": bad}).status_code == 302
	assert sorted(sessions.all_saves_userid()) == before


def test_home_page_has_delete_buttons(client):
	userid, name = new_empire(client)
	home = client.get("/").get_data(as_text=True)
	assert f'class="del" title="{name} imparatorluğunu sil"' in home
	assert 'id="del-dialog"' in home and 'action="/empire/delete"' in home


def test_game_page_has_sound_sliders(client):
	new_empire(client)
	page = client.get("/play/ruffle").get_data(as_text=True)
	for marker in ('id="se-vol-music"', 'id="se-vol-sfx"', 'id="se-vol-all"', "volume: volume", 'seSetVolume("volume"'):
		assert marker in page, marker


def test_delete_takes_the_revenge_button_off_other_empires(client):
	"""An attack log entry, or an assist, of another empire that names the deleted one: the game would ask the server
	for its village (revenge / attack button) and get a 500 that locks it. The entry stays, without the button."""
	victim, _ = new_empire(client)
	attacker, _ = new_empire(client)
	vsave = sessions.session(victim)
	vsave["privateState"]["PVPattacksReceived"]["0"] = {"name": "x", "level": 10, "id": attacker, "attackWinner": attacker,
		"reply": 0, "attackResourcesLost": {"g": 0, "w": 0, "f": 0, "s": 0}, "attackTime": 1}
	vsave["privateState"]["neighborAssists"][attacker] = 1
	vsave["maps"][0]["receivedAssists"][attacker] = [1]
	assert client.post("/empire/delete", data={"USERID": attacker}).status_code == 302
	entry = vsave["privateState"]["PVPattacksReceived"]["0"]
	assert entry["reply"] == 1 and entry["name"] == "x"
	assert attacker not in vsave["privateState"]["neighborAssists"]
	assert attacker not in vsave["maps"][0]["receivedAssists"]
	import json
	with open(save_path(victim), encoding="utf-8") as f:	# written, not only in memory
		assert json.load(f)["privateState"]["PVPattacksReceived"]["0"]["reply"] == 1
