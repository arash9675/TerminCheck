# Termin Checker — Bonn Ausländeramt

Watches the [Bonn Ausländeramt](https://termine.bonn.de/m/auslaenderamt/extern/calendar/) appointment calendar and publishes the result on the **Ashianeh** website instead of Telegram.

## How it works

1. Opens the booking flow in headless Chromium (Playwright).
2. Picks the service **"Aufenthaltstitel zum Zweck der Bildung"** for a Bonn postcode (default **53119**).
3. Reads the page and decides: `none` (no free slots), `slots` (calendar with dates), `unknown`, or `error`.
4. Writes the result to **`status.json`** in the website's web root (atomically, so the site never reads a half-written file).
5. The Ashianeh site fetches `/termin/status.json` every minute and shows a live **Termin status** box with a link to the booking page.

Screenshots and HTML of unexpected pages are kept **locally** in `artifacts/` for debugging and are never published.

### status.json

```json
{
 "service": "Aufenthaltstitel zum Zweck der Bildung",
 "booking_url": "https://termine.bonn.de/...",
 "interval_seconds": 180,
 "state": "none",
 "last_check": "2026-12-09T00:30:00+01:00",
 "last_success": "2026-12-09T00:30:00+01:00",
 "last_slots_at": "2026-12-08T09:12:00+01:00",
 "today": {"date": "2026-12-09", "checks": 10, "none": 10, "slots": 0, "unknown": 0, "error": 0},
 "history": [{"at": "...", "state": "slots"}, {"at": "...", "state": "none"}]
}
```

If `last_check` is older than about 15 minutes, the site shows the checker as offline.

## Install on the VPS

```bash
sudo useradd --system --create-home termincheck
sudo mkdir -p /opt/termincheck /var/www/ashianeh/termin
sudo chown termincheck /var/www/ashianeh/termin
sudo cp BonnTerminBot.py /opt/termincheck/
cd /opt/termincheck
sudo python3 -m venv .venv
sudo .venv/bin/pip install playwright
sudo .venv/bin/python -m playwright install --with-deps chromium
sudo chown -R termincheck /opt/termincheck

sudo cp deploy/termincheck.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now termincheck
journalctl -u termincheck -f      # watch the log
```

Website: copy the Ashianeh files (`index.html`, `img/`) to `/var/www/ashianeh/` and use `deploy/nginx-ashianeh.conf` as the nginx site config.

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `TERMIN_STATUS_PATH` | `/var/www/ashianeh/termin/status.json` | Where the site reads the status |
| `TERMIN_CHECK_INTERVAL` | `180` | Seconds between checks |
| `TERMIN_POSTCODE` | `53119` | Bonn postcode used in the booking form |
| `TERMIN_SERVICE_GROUP` | `Aufenthaltstitel zum Zweck der Bildung` | Service group on the booking page |
| `TERMIN_SERVICE_LABEL` | `Aufenthaltstitel zum Zwecke` | Label of the service drop-down |
| `TERMIN_DEBUG_DIR` | `artifacts` | Local folder for debug screenshots (keep outside the web root) |

## Notes

- The booking flow relies on brittle selectors (test IDs and labels). If the city changes the page, the checker reports `unknown` or `error` and needs selector fixes.
- Keep `CHECK_INTERVAL` reasonable (3 minutes or more) so the city's server isn't hammered.
- The checker only reads availability; it never books.
