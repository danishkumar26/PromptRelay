"""Capture the simulated console with Playwright and Microsoft Edge."""
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    process = subprocess.Popen([sys.executable, str(ROOT / "tools/demo_console.py")], cwd=ROOT)
    try:
        with httpx.Client(trust_env=False, timeout=2) as client:
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError("Demo server exited")
                try:
                    if client.get("http://127.0.0.1:8765/console/summary").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.5)
            else:
                raise RuntimeError("Demo server did not start")
        target = ROOT / "docs/console.png"
        target.parent.mkdir(exist_ok=True)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
            page.goto("http://127.0.0.1:8765/ui/", wait_until="networkidle")
            page.get_by_text("Gateway ready", exact=True).wait_for()
            page.locator("#activity-rows tr").first.wait_for()
            page.screenshot(path=str(target))
            browser.close()
        print(target)
    finally:
        process.terminate()
        process.wait(timeout=10)


if __name__ == "__main__":
    main()
