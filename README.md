# utilauto

Downloads the newest **Toronto Hydro**, **Distributel**, **Enbridge** and **City of Toronto** (water) bills for 23 Alcester Court once a month, saves them to Google Drive, and adds each one as a row in the **Alcester Utilities Log** sheet:

```
My Drive/23 Alcester Court/Utilities/2026-12/2026-11-24 Toronto Hydro.pdf
My Drive/23 Alcester Court/Utilities/2026-12/2026-11-06 Distributel.pdf
My Drive/23 Alcester Court/Utilities/2026-12/2026-11-06 Enbridge.pdf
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
2. Asks for your logins and writes `config.toml`. Run again after a `git pull`: it adds new sections (like Enbridge) to your existing file without touching what is there.
3. Asks for each password at a hidden prompt and stores it in the Keychain as `utilauto.torontohydro`, `utilauto.distributel`, `utilauto.enbridge` and `utilauto.citytoronto`.
4. Optionally sets up Google Sheet logging (below).
5. Installs the schedule in `~/Library/LaunchAgents/com.utilauto.fetchbills.plist`.

Enbridge sometimes asks to "Enable multi-factor authentication" after login. The script clicks **Skip MFA**.

The City of Toronto bill comes about every 4 months, so most months it reports "nothing new". The script starts at MyToronto Pay (`https://mytorontopay.toronto.ca/`). If you sign in somewhere else to see your water bill, put that page's address in `login_url` under `[city_toronto]`.

## Google Sheet logging

Each new bill becomes a row in the `Log` tab of **Alcester Utilities Log**, in the same layout as the existing rows:

| Column | Filled with |
|---|---|
| Year | `=YEAR(D)` |
| Utility | Electricity (Toronto Hydro) / Internet (Distributel) / Natural gas (Enbridge) / Water and sewer (City of Toronto) |
| Period start, Period end | billing period read from the PDF |
| Bill amount | total current charges read from the PDF |
| Adjustment | 0 (you edit this for prorating) |
| Adjustment note | "Fixed monthly" for Distributel, blank otherwise |
| House amount, Jacob share | `=E+F`, `=H*I` |
| Split % | 35% |
| Statement | e.g. "Dec 2026 (draft, not sent)" for the month it ran |
| Source | the PDF file name + "(auto)" |
| Notes | "Auto-added", or "Auto-added: check amount and period" if the PDF couldn't be read |

A bill already in the sheet (same utility and period end, or same file) is never added twice.

Setup, once (about 5 minutes):
1. Run `./scripts/install.sh` and answer **y** at "Set up sheet logging now?". It creates a secret token, saves it in the Keychain, and prints it.
2. Open the sheet, then **Extensions > Apps Script**. Delete what is there, paste the contents of `apps_script/Code.gs`, and save.
3. Click the gear (**Project Settings**) > **Script Properties** > **Add script property**: name `UTILAUTO_TOKEN`, value = the token from step 1.
4. **Deploy > New deployment**, choose type **Web app**. Execute as: **Me**. Who has access: **Anyone**. Click Deploy and allow access when Google asks.
5. Copy the **Web app URL** (ends in `/exec`) and paste it into the installer prompt.

"Anyone" means anyone with the URL can reach the script, but it rejects every request without the secret token, and it can only add rows.

If a run says "sheet not updated", the PDF was still saved. Fix the cause, then run that site again with `--force`, for example `--only gas --force`. The sheet skips a bill it already has.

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
| Sheet row has the wrong amount or period | The log shows the start of the PDF text. Add `amount_labels = ["..."]` or `period_labels = ["..."]` under that site's section |

`--headed --inspect` stops on the bills page with the Playwright Inspector open so you can see what is clickable.

## Browser window

Runs use a hidden browser. If a site's login fails or no bill PDF arrives, the script retries that site once in a visible browser window, which some sites need. The notification then says "(needed a visible browser window)". Turn this off with `headed_retry = false` under `[general]` in `config.toml`, or `--no-headed-retry` for one run. For a scheduled run to open the window, you must be logged in to the Mac.

## Everyday commands

```bash
.venv/bin/python -m utilauto.fetch_bills --only hydro          # just one site (hydro, distributel, gas, water)
.venv/bin/python -m utilauto.fetch_bills --force               # fetch again even if this month is saved
tail -50 ~/Library/Logs/utilauto/fetch_bills.log               # what happened last time
```

Change a password (for example after you update it on the website):

```bash
security add-generic-password -U -s utilauto.torontohydro -a "<your Hydro login>" -w
security add-generic-password -U -s utilauto.distributel -a "<your Distributel login>" -w
security add-generic-password -U -s utilauto.enbridge -a "<your Enbridge login>" -w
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
