#!/bin/bash
# Removes the schedule. Keeps config.toml, logs, and saved bills.
# Pass --all to also delete the Keychain passwords and saved browser sessions.
set -euo pipefail
LABEL="com.utilauto.fetchbills"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo "Schedule removed."

if [[ "${1:-}" == "--all" ]]; then
  for svc in utilauto.torontohydro utilauto.distributel utilauto.enbridge utilauto.citytoronto utilauto.sheets; do
    while security delete-generic-password -s "$svc" >/dev/null 2>&1; do :; done
  done
  rm -rf "$HOME/Library/Application Support/utilauto"
  echo "Keychain entries and browser sessions removed."
fi
