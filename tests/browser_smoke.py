import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright


def run():
    with tempfile.TemporaryDirectory() as d:
        proc = subprocess.Popen(
            [
                os.getenv("PULSE_PYTHON", sys.executable),
                "-m",
                "uvicorn",
                "pulse.api:app",
                "--port",
                "8718",
            ],
            env=dict(os.environ, PULSE_STATE=d, PULSE_DEMO="1"),
        )
        try:
            url = "http://127.0.0.1:8718"
            for _ in range(70):
                if proc.poll() is not None:
                    raise RuntimeError("Server exited")
                try:
                    urllib.request.urlopen(url + "/health", timeout=1)
                    break
                except OSError:
                    time.sleep(0.3)
            with sync_playwright() as pw:
                b = pw.chromium.launch(executable_path=os.getenv("PULSE_BROWSER"))
                p = b.new_page(
                    viewport={"width": 1440, "height": 1020}, accept_downloads=True
                )
                errors = []
                p.on("pageerror", lambda e: errors.append(str(e)))
                p.set_default_timeout(10000)

                def click(action):
                    p.locator('[data-act="' + action + '"]').first.click()

                def snap(name):
                    if "--capture" in sys.argv:
                        p.screenshot(path="docs/" + name + ".png")

                for mode in ["server", "preview"]:
                    p.set_viewport_size({"width": 1440, "height": 1020})
                    p.goto(
                        url
                        if mode == "server"
                        else Path("docs/index.html").resolve().as_uri()
                    )
                    p.wait_for_selector(".inspector")
                    if mode == "server":
                        snap("monitor")
                    click("stress")
                    p.wait_for_function(
                        "document.querySelector('.eventid').innerText.includes('stress')"
                    )
                    click("confirmed")
                    p.wait_for_selector(".inspector .confirmed")
                    click("queue")
                    p.select_option("#scope", "confirmed")
                    assert p.locator("tbody tr").count() >= 1
                    with p.expect_download() as download:
                        click("export")
                    assert "confirmed" in Path(download.value.path()).read_text()
                    click("lab")
                    p.locator("#cut").press("Home")
                    assert "1.00%" in p.locator("#experiment strong").inner_text()
                    click("reset")
                    if mode == "server":
                        snap("benchmark")
                    click("drift")
                    p.wait_for_selector("table tr")
                    if mode == "server":
                        click("live")
                        p.get_by_text(
                            "Recent local events", exact=False
                        ).first.wait_for()
                    click("monitor")
                    if mode == "server":
                        click("custom")
                        click("flag")
                        p.locator("form button").click()
                        p.wait_for_function(
                            "document.querySelector('.eventid').innerText.includes('api')"
                        )
                    click("play")
                    p.get_by_text("Pause", exact=True).wait_for()
                    click("play")
                    p.set_viewport_size({"width": 390, "height": 850})
                    p.wait_for_selector(".inspector")
                    if mode == "server":
                        p.locator("#toast").wait_for(state="hidden")
                        snap("mobile")
                    assert p.evaluate("document.documentElement.scrollWidth") <= 390
                    print(mode, "passed", flush=True)
                assert not errors, errors
                b.close()
        finally:
            proc.terminate()
            proc.wait()


if __name__ == "__main__":
    run()
