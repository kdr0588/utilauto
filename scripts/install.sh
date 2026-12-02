#!/bin/bash
# One-time setup on the Mac. Safe to run again (e.g. after a git pull).
#   1. Python virtual environment + Playwright's Chromium
#   2. config.toml with your two usernames
#   3. Passwords into the macOS Keychain (typed at a hidden prompt, never saved to disk)
#   4. Monthly schedule (launchd agent)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="com.utilauto.fetchbills"
PLIST_DST="$HOME/Library/LaunchAgents/$LABEL.plist"
cd "$REPO_DIR"

if [[ "$(uname)" != "Darwin" ]]; then
  echo "This installer is for macOS." >&2
  exit 1
fi

PY="$(command -v python3 || true)"
if [[ -z "$PY" ]]; then
  echo "python3 not found. Install it with: xcode-select --install   (or: brew install python)" >&2
  exit 1
fi
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || {
  echo "Python 3.9 or newer is needed (found $("$PY" --version))." >&2; exit 1; }

echo "==> 1/4  Python environment and browser"
[[ -d .venv ]] || "$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
.venv/bin/python -m playwright install chromium

echo "==> 2/4  Config"
if [[ ! -f config.toml ]]; then
  read -r -p "Toronto Hydro login (email or username): " TH_USER
  read -r -p "Distributel MyAccount login (email or username): " DI_USER
  .venv/bin/python - "$TH_USER" "$DI_USER" <<'PY'
import sys
th, di = sys.argv[1], sys.argv[2]
for v in (th, di):
    if '"' in v or "\\" in v:
        sys.exit("Usernames cannot contain quotes or backslashes.")
s = open("config.example.toml", encoding="utf-8").read()
s = s.replace("__TORONTO_HYDRO_USERNAME__", th).replace("__DISTRIBUTEL_USERNAME__", di)
open("config.toml", "w", encoding="utf-8").write(s)
PY
  chmod 600 config.toml
  echo "    Wrote config.toml"
else
  echo "    config.toml already exists, leaving it alone"
fi

read_username() {  # read_username <section>
  .venv/bin/python - "$1" <<'PY'
import sys
from utilauto.config import load_config
print(load_config().providers[sys.argv[1]].username)
PY
}

store_password() {  # store_password <service> <account> <display name>
  local service="$1" account="$2" name="$3"
  if [[ -z "$account" ]]; then
    echo "    Skipping $name: no username in config.toml"
    return
  fi
  if security find-generic-password -s "$service" -a "$account" >/dev/null 2>&1; then
    read -r -p "    $name password is already in Keychain. Replace it? [y/N] " ans
    [[ "$ans" =~ ^[Yy] ]] || return 0
  fi
  echo "    Enter the $name password (typed twice, hidden):"
  # -w as the last option makes 'security' prompt for the password itself.
  security add-generic-password -U -s "$service" -a "$account" -l "utilauto: $name" -w
}

echo "==> 3/4  Keychain passwords"
store_password utilauto.torontohydro "$(read_username toronto_hydro)" "Toronto Hydro"
store_password utilauto.distributel "$(read_username distributel)" "Distributel"

echo "==> 4/4  Monthly schedule"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs/utilauto"
sed -e "s|__REPO_DIR__|$REPO_DIR|g" -e "s|__HOME__|$HOME|g" \
  launchd/$LABEL.plist.template > "$PLIST_DST"
plutil -lint "$PLIST_DST" >/dev/null
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST_DST"
echo "    Scheduled: 9:00 AM on the 1st (catch-up on the 8th)."

if ls -d "$HOME"/Library/CloudStorage/GoogleDrive-*/"My Drive" >/dev/null 2>&1; then
  echo "    Google Drive folder found."
else
  echo "    WARNING: Google Drive for Desktop folder not found. Install and sign in to it,"
  echo "    or set drive.my_drive_path in config.toml."
fi

cat <<EOF

Done. Next, test it while watching the browser (saves nothing):
  cd "$REPO_DIR" && .venv/bin/python -m utilauto.fetch_bills --headed --dry-run

Then a real run:
  .venv/bin/python -m utilauto.fetch_bills

Run the scheduled job right now (same as the 1st of the month):
  launchctl kickstart gui/\$(id -u)/$LABEL

Logs: ~/Library/Logs/utilauto/
EOF
