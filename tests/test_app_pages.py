"""App pages (SE_APP_MODE=1): title page, new empire page with "Öğreticiyi atla", game page with the cash shop.

Run from the src folder:  ../venv/bin/python -m pytest tests/test_app_pages.py -q
"""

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


def register(client, skip):
	name = "Pg" + uuid.uuid4().hex[:8]
	form = {"playername": name, "AVATAR": "", "GAMEVERSION": CLIENT_SWF, "RUNNER": "RUFFLE"}
	if skip:
		form["skiptutorial"] = "1"
	resp = client.post("/reg/new", data=form)
	assert resp.status_code == 302 and resp.headers["Location"].endswith("/play/ruffle")
	with client.session_transaction() as sess:
		return sess["USERID"]


def test_new_empire_with_tutorial(client):
	save = sessions.session(register(client, skip=False))
	assert str(save["playerInfo"]["completed_tutorial"]) == "0"


def test_new_empire_skipping_tutorial(client):
	save = sessions.session(register(client, skip=True))
	assert str(save["playerInfo"]["completed_tutorial"]) == "1"
	assert len(save["maps"][0]["items"]) > 100		# the ready-made post-tutorial village
	assert save["privateState"]["completedMissions"]	# first goals already done


def test_title_and_new_empire_pages_render(client):
	register(client, skip=False)
	home = client.get("/").get_data(as_text=True)
	assert "İmparatorluğunu Seç" in home and "Berke Tezgöçen" in home
	reg = client.get("/reg").get_data(as_text=True)
	assert 'name="skiptutorial"' in reg and "Öğreticiyi atla" in reg
	bad = client.get("/reg?hata=isim").get_data(as_text=True)
	assert "İsim kabul edilmedi" in bad


def test_game_page_has_cash_shop_and_saving_screen(client):
	register(client, skip=False)
	page = client.get("/play/ruffle").get_data(as_text=True)
	assert 'id="se-shop"' in page and "gerçek ödeme sistemi yok" in page
	assert 'id="se-saving"' in page and "beginSaving" in page
	js = client.get("/js/external_interface.js").get_data(as_text=True)
	assert "function gotoBuy" in js and "SE_SHOP" in js


def test_no_placeholder_texts_left():
	"Every game literal has a real text (no '[id]-KEY' placeholders shown in popups)."
	import re
	from get_game_config import get_game_config
	left = [s["id"] for s in get_game_config()["localization_strings"] if re.match(r"^\[\d+\]-", str(s.get("text", "")))]
	assert left == []
