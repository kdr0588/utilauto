"""Read passwords from the macOS login Keychain.

Passwords are stored by scripts/install.sh with:
    security add-generic-password -U -s <service> -a <username> -w
and never appear in this repo, the config file, or the logs.
"""
from __future__ import annotations

import subprocess


class KeychainError(RuntimeError):
    pass


def get_password(service: str, account: str) -> str:
    try:
        result = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-a", account, "-w"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:  # not on macOS
        raise KeychainError("The 'security' command was not found. This script needs macOS.") from exc

    if result.returncode != 0:
        raise KeychainError(
            f"No Keychain password found for service '{service}', account '{account}'. "
            f"Add it with: security add-generic-password -U -s {service} -a {account} -w"
        )
    password = result.stdout.rstrip("\n")
    if not password:
        raise KeychainError(f"Keychain entry '{service}' for '{account}' is empty.")
    return password
