"""Install the small runtime in a local virtual environment and serve on loopback."""

import hashlib
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
PORT = int(os.getenv("PULSE_PORT", "8766"))
URL = f"http://127.0.0.1:{PORT}"


def setup():
    if sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
        raise SystemExit("Install 64-bit Python 3.12.")
    if not PY.is_file():
        print("Creating the local environment...", flush=True)
        venv.create(ENV, with_pip=True)
    marker = ENV / "pulse-ready"
    fingerprint = hashlib.sha256((ROOT / "requirements.txt").read_bytes()).hexdigest()
    if not marker.exists() or marker.read_text() != fingerprint:
        subprocess.run(
            [
                str(PY),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "-r",
                "requirements.txt",
            ],
            check=True,
        )
        subprocess.run([str(PY), "-m", "pip", "check"], check=True)
        marker.write_text(fingerprint)


def open_dashboard():
    for _ in range(90):
        try:
            with urllib.request.urlopen(URL + "/health", timeout=1) as r:
                if r.status == 200:
                    webbrowser.open(URL)
                    return
        except OSError:
            time.sleep(0.5)


if __name__ == "__main__":
    os.chdir(ROOT)
    if "--serve" in sys.argv:
        import uvicorn

        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", PORT))
            except OSError:
                raise SystemExit(
                    "Port occupied. Stop the earlier instance or set PULSE_PORT."
                )
        print(
            "Open " + URL + " and keep this window open. Press Ctrl+C to stop.",
            flush=True,
        )
        if not os.getenv("PULSE_NO_BROWSER"):
            threading.Thread(target=open_dashboard, daemon=True).start()
        uvicorn.run("pulse.api:app", host="127.0.0.1", port=PORT, access_log=False)
    else:
        setup()
        if "--install-only" not in sys.argv:
            try:
                sys.exit(subprocess.call([str(PY), "launch.py", "--serve"]))
            except KeyboardInterrupt:
                pass
