# utilauto

Downloads the newest **Toronto Hydro** and **Distributel** bills for 23 Alcester Court once a month and saves them to Google Drive:

```
My Drive/23 Alcester Court/Utilities/2026-12/2026-11-24 Toronto Hydro.pdf
My Drive/23 Alcester Court/Utilities/2026-12/2026-11-28 Distributel.pdf
```

- The month folder is the month the script ran. The date in the file name is the bill date.
- Passwords are kept in the macOS Keychain. They are never in this repo, `config.toml`, or the logs.
- Runs at 9:00 AM on the 1st, with a quiet catch-up on the 8th for bills posted late.
- A Mac notification tells you what happened.

## What you need

- A Mac that is on and logged in on the 1st (if it is asleep at 9:00, it runs when it wakes; if it is shut down, the 8th catches up).
- [Google Drive for Desktop](https://www.google.com/drive/download/), signed in to the Google account that should hold the bills.
- Python 3.9 or newer (`python3 --version`; if missing, run `xcode-select --install`).

## Setup (once)

```bash
git clone https://github.com/kdr0588/utilauto.git ~/utilauto
cd ~/utilauto
./scripts/install.sh
```

The installer:
1. Creates `.venv` and installs Playwright with its Chromium browser.
2. Asks for your two logins and writes `config.toml`.
3. Asks for each password at a hidden prompt and stores it in the Keychain as `utilauto.torontohydro` and `utilauto.distributel`.
4. Installs the schedule in `~/Library/LaunchAgents/com.utilauto.fetchbills.plist`.

## First run: check it on the real sites

These portals don't publish their page layouts, so the script finds the login box, the bills page, and the newest bill the way a person would. Watch it once to be sure:

```bash
cd ~/utilauto
.venv/bin/python -m utilauto.fetch_bills --headed --dry-run
```

`--dry-run` logs in, finds the newest bill, and downloads it in memory, but saves nothing. If that works, do a real run:

```bash
.venv/bin/python -m utilauto.fetch_bills
```

Then run the scheduled job itself to test the background path:

```bash
launchctl kickstart gui/$(id -u)/com.utilauto.fetchbills
```

If macOS shows a Keychain dialog asking to allow access, click **Always Allow**.

### If a site step fails

The log and a screenshot of the page where it stopped are in `~/Library/Logs/utilauto/`. Common fixes in `config.toml`:

| Problem | Fix |
|---|---|
| It can't find the bills page | Log in yourself, open the bill history page, copy its address into `bills_url` |
| It picks the wrong button | Set `[<site>.selectors] download = "..."` to text on the right button |
| It can't find the login box | Set `username` / `password` CSS selectors under `[<site>.selectors]` |
| Wrong Hydro account | Check `address_match` matches how the portal shows the address |

`--headed --inspect` stops on the bills page with the Playwright Inspector open so you can see what is clickable.

## Everyday commands

```bash
.venv/bin/python -m utilauto.fetch_bills --only hydro          # just one site
.venv/bin/python -m utilauto.fetch_bills --force               # fetch again even if this month is saved
tail -50 ~/Library/Logs/utilauto/fetch_bills.log               # what happened last time
```

Change a password (for example after you update it on the website):

```bash
security add-generic-password -U -s utilauto.torontohydro -a "<your Hydro login>" -w
security add-generic-password -U -s utilauto.distributel -a "<your Distributel login>" -w
```

## How it avoids duplicates

- If this month's folder already has a bill from a site, that site is skipped without logging in.
- If the newest bill on the site has a date that is already saved in any month folder, nothing is saved and the notification says "nothing new".
- Files are written to a temporary name and renamed, so Drive never syncs half a file.

## Remove

```bash
./scripts/uninstall.sh          # removes the schedule
./scripts/uninstall.sh --all    # also removes Keychain passwords and saved browser sessions
```

## Development

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest
```

`tests/test_portal_e2e.py` runs the full flow against a fake local portal in headless Chromium. It proves the logic, not the real sites.
