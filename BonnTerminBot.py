"""Bonn Ausländeramt Termin checker.

Checks the Bonn booking calendar and publishes the result as a small JSON
file (status.json) inside the website's web root. The Ashianeh site reads
that file and shows a live "Termin status" box. No Telegram needed.
"""

import asyncio
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from playwright.async_api import async_playwright

# --- Settings (override with environment variables) -------------------------
CHECK_INTERVAL = int(os.getenv("TERMIN_CHECK_INTERVAL", "180"))  # seconds
STATUS_PATH = Path(os.getenv("TERMIN_STATUS_PATH", "/var/www/ashianeh/termin/status.json"))
POSTCODE = os.getenv("TERMIN_POSTCODE", "53119")
SERVICE_GROUP = os.getenv("TERMIN_SERVICE_GROUP", "Aufenthaltstitel zum Zweck der Bildung")
SERVICE_LABEL = os.getenv("TERMIN_SERVICE_LABEL", "Aufenthaltstitel zum Zwecke")
BOOKING_URL = "https://termine.bonn.de/m/auslaenderamt/extern/calendar/?uid=163e5a5b-3edb-4de1-97c7-b4922526085f&lang=de"
START_URL = "https://termine.bonn.de/m/auslaenderamt/extern/calendar/session_expired?uid=163e5a5b-3edb-4de1-97c7-b4922526085f&lang=de"
DEBUG_DIR = Path(os.getenv("TERMIN_DEBUG_DIR", "artifacts"))  # kept private, never in the web root
HISTORY_LEN = 40


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_status():
    try:
        return json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_status(data):
    """Write status.json atomically so the site never reads a half-written file."""
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATUS_PATH.parent, prefix=".status-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATUS_PATH)


def record(state, note=""):
    """state: 'none' (no slots), 'slots' (slots seen), 'unknown', 'error'."""
    data = load_status()
    stamp = now_iso()
    today = datetime.now().strftime("%Y-%m-%d")
    day = data.get("today", {})
    if day.get("date") != today:
        day = {"date": today, "checks": 0, "none": 0, "slots": 0, "unknown": 0, "error": 0}
    day["checks"] += 1
    day[state] += 1

    history = data.get("history", [])
    # Only log changes of state, so the history stays short and useful.
    if not history or history[-1]["state"] != state:
        history.append({"at": stamp, "state": state})
    history = history[-HISTORY_LEN:]

    data.update({
        "service": SERVICE_GROUP,
        "booking_url": BOOKING_URL,
        "interval_seconds": CHECK_INTERVAL,
        "state": state,
        "note": note[:200],
        "last_check": stamp,
        "today": day,
        "history": history,
    })
    if state == "slots":
        data["last_slots_at"] = stamp
    if state in ("none", "slots"):
        data["last_success"] = stamp
    write_status(data)


async def save_debug(page, kind):
    """Keep a screenshot + HTML locally (not public) for unknown states."""
    try:
        DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        await page.screenshot(path=str(DEBUG_DIR / f"termin_{kind}_{stamp}.png"), full_page=True)
        (DEBUG_DIR / f"termin_{kind}_{stamp}.html").write_text(await page.content(), encoding="utf-8")
    except Exception as exc:
        print("Could not save debug files:", exc)


async def check_once(page):
    await page.goto(START_URL, wait_until="domcontentloaded", timeout=30000)
    await page.get_by_role("link", name="Neuen Termin buchen").click(timeout=20000)
    postcode_input = page.get_by_test_id("popup_input_field-f5d4648e-30f4-4825-a5ed-72b1803548cc")
    await postcode_input.click(timeout=20000)
    await postcode_input.fill(POSTCODE, timeout=20000)
    await page.get_by_test_id("next_popup").click(timeout=20000)
    await page.get_by_role("group", name=SERVICE_GROUP).locator("i").click(timeout=20000)
    await page.get_by_label(SERVICE_LABEL).select_option("1")
    await page.get_by_test_id("button_next").click(timeout=20000)
    await page.wait_for_timeout(1500)

    text = " ".join((await page.locator("body").inner_text()).split())
    low = text.lower()
    if "keine freien termine" in low:
        return "none", ""
    if ("auswahl des termins" in low or "suchen sie sich bitte ein datum" in low
            or "termin auswählen" in low or "kalender" in low):
        return "slots", ""
    await save_debug(page, "unknown")
    return "unknown", text[:200]


async def main():
    async with async_playwright() as p:
        try:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
            )
        except Exception as e:
            print("Chromium failed to start. Run: python3 -m playwright install --with-deps chromium")
            raise RuntimeError(f"Failed to launch Chromium: {e}") from e

        page = await browser.new_page()
        loop = 0
        while True:
            loop += 1
            try:
                state, note = await check_once(page)
                print(f"[{now_iso()}] check {loop}: {state}")
                record(state, note)
            except Exception as e:
                print(f"[{now_iso()}] check {loop}: error: {e}")
                record("error", str(e))
                try:
                    await page.close()
                except Exception:
                    pass
                page = await browser.new_page()
            await asyncio.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
