# PyInstaller runtime hook for the frozen Social Empires server (used only by app/server.spec).
# Runs before server.py, in the main thread. It does not change game logic; it only adds two
# process-lifecycle helpers that the macOS launcher relies on:
#
# 1) SIGTERM -> clean interpreter exit. Before exiting it waits (max 3 s) for sessions.save_lock,
#    so a save that is being written at that moment can finish. (Saves are written atomically
#    anyway: tmp file + os.replace.)
# 2) Parent watchdog: the launcher passes its pid in SE_PARENT_PID. If the launcher disappears
#    (even via SIGKILL or a crash) the server is re-parented to launchd and os.getppid() changes;
#    the server then terminates itself (SIGTERM path, hard exit after 5 s as a fallback).
#    Without SE_PARENT_PID (e.g. running the frozen server by hand) the watchdog is off.

import os
import signal
import sys
import threading
import time


def _se_graceful_exit(signum, frame):
	lock = getattr(sys.modules.get("sessions"), "save_lock", None)
	if lock is not None:
		try:
			lock.acquire(timeout=3)
		except Exception:
			pass
	raise SystemExit(0)


def _se_watch_parent(expected_ppid):
	while True:
		if os.getppid() != expected_ppid:
			sys.stderr.write(" [!] Launcher (pid %d) is gone, stopping the server\n" % expected_ppid)
			try:
				os.kill(os.getpid(), signal.SIGTERM)
			except Exception:
				pass
			time.sleep(5)
			os._exit(1)
		time.sleep(0.5)


signal.signal(signal.SIGTERM, _se_graceful_exit)

_se_ppid = os.environ.get("SE_PARENT_PID", "")
if _se_ppid.isdigit() and int(_se_ppid) > 1:
	threading.Thread(target=_se_watch_parent, args=(int(_se_ppid),), name="se-parent-watch", daemon=True).start()
