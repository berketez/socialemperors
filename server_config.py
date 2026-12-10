import os
import json
import logging

from bundle import TMP_BUNDLED_DIR, BASE_DIR

log = logging.getLogger('__main__')

__SERVER_CONFIG = {}

def _deep_merge(base, override):
	"Values in override win; dictionaries are merged key by key so new default keys are kept."
	for key, value in override.items():
		if isinstance(value, dict) and isinstance(base.get(key), dict):
			_deep_merge(base[key], value)
		else:
			base[key] = value
	return base

def initialize(config_path, user_config_path = None):
	try:
		global __SERVER_CONFIG
		__SERVER_CONFIG = json.load(open(config_path, 'r', encoding='utf-8'))
		# optional user overrides (e.g. ~/Library/Application Support/SocialEmpires/server_config.json)
		if user_config_path and os.path.abspath(user_config_path) != os.path.abspath(config_path) and os.path.exists(user_config_path):
			_deep_merge(__SERVER_CONFIG, json.load(open(user_config_path, 'r', encoding='utf-8')))
			log.info(f" * User server config applied: {user_config_path}")
		# environment overrides (used by the macOS app)
		if os.environ.get("SE_PORT"):
			__SERVER_CONFIG["server"]["port"] = int(os.environ["SE_PORT"])
		if os.environ.get("SE_IP"):
			__SERVER_CONFIG["server"]["ip"] = os.environ["SE_IP"]
		log.info(f" * Server configured successfully")
	except Exception as e:
		log.info(f" * Server configuration file is corrupted ({e})")
		log.info("   the server cannot start!")
		raise SystemExit(1)

def get_server_config():
	return __SERVER_CONFIG

log.info(" [+] Loading Server configuration")
initialize(os.path.join(TMP_BUNDLED_DIR, "server_config.json"), os.path.join(BASE_DIR, "server_config.json"))
