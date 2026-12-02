"""Create or upgrade config.toml from config.example.toml. Run by scripts/install.sh.

    python scripts/configure.py                 # create config.toml, or add new sections to it
    python scripts/configure.py --sheets-url U  # turn on sheet logging with web app URL U

An existing config.toml is never overwritten: sections that are new in
config.example.toml (e.g. [enbridge], [sheets]) are appended, and only
unfilled usernames are asked for.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]

REPO = Path(__file__).resolve().parent.parent
EXAMPLE = REPO / "config.example.toml"
CONFIG = REPO / "config.toml"

PROMPTS = {
    "__TORONTO_HYDRO_USERNAME__": "Toronto Hydro login (email or username): ",
    "__DISTRIBUTEL_USERNAME__": "Distributel MyAccount login (email or username): ",
    "__ENBRIDGE_USERNAME__": "Enbridge My Account login (email or username): ",
    "__CITY_TORONTO_USERNAME__": "City of Toronto (MyToronto Pay) login (email or username): ",
}
_HEADER = re.compile(r"^\[([A-Za-z0-9_]+)(\.[A-Za-z0-9_.]+)?\]\s*$", re.M)


def top_level_blocks(text: str) -> dict:
    """Map each top-level table name (e.g. "enbridge") to its text, including its
    sub-tables (e.g. [enbridge.selectors]) and the comment lines just above it."""
    lines = text.split("\n")
    starts = []  # (line index, name) for each top-level header, moved up over its comments
    for i, line in enumerate(lines):
        m = _HEADER.match(line)
        if m and not m.group(2):
            j = i
            while j > 0 and lines[j - 1].startswith("#"):
                j -= 1
            starts.append((j, m.group(1)))
    blocks = {}
    for k, (j, name) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        blocks[name] = "\n".join(lines[j:end]).rstrip() + "\n"
    return blocks


def fill_usernames(text: str) -> str:
    for placeholder, prompt in PROMPTS.items():
        if placeholder in text:
            value = input(prompt).strip()
            if '"' in value or "\\" in value:
                sys.exit("Usernames cannot contain quotes or backslashes.")
            text = text.replace(placeholder, value or placeholder)
    return text


def upgrade() -> None:
    example = EXAMPLE.read_text(encoding="utf-8")
    if not CONFIG.exists():
        CONFIG.write_text(fill_usernames(example), encoding="utf-8")
        CONFIG.chmod(0o600)
        print("    Wrote config.toml")
        return

    current = CONFIG.read_text(encoding="utf-8")
    have = set(tomllib.loads(current))
    added = []
    for name, block in top_level_blocks(example).items():
        if name not in have:
            current = current.rstrip() + "\n\n" + block
            added.append(name)
    current = fill_usernames(current)
    tomllib.loads(current)  # refuse to write a broken file
    CONFIG.write_text(current, encoding="utf-8")
    print("    Added to config.toml: " + ", ".join(f"[{a}]" for a in added) if added else "    config.toml is up to date")


def set_sheets_url(url: str) -> None:
    text = CONFIG.read_text(encoding="utf-8")
    m = re.search(r"^\[sheets\]\s*$(.*?)(?=^\[|\Z)", text, re.M | re.S)
    if not m:
        sys.exit("No [sheets] section in config.toml; run without arguments first.")
    body = m.group(1)
    body = re.sub(r"^enabled\s*=.*$", "enabled = true", body, flags=re.M)
    body = re.sub(r"^web_app_url\s*=.*$", f'web_app_url = "{url}"', body, flags=re.M)
    text = text[: m.start(1)] + body + text[m.end(1):]
    tomllib.loads(text)
    CONFIG.write_text(text, encoding="utf-8")
    print("    Sheet logging turned on.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheets-url")
    args = ap.parse_args()
    if args.sheets_url:
        if not re.match(r"^https://script\.google\.com/macros/s/[\w-]+/exec$", args.sheets_url):
            sys.exit("That doesn't look like an Apps Script web app URL (https://script.google.com/macros/s/.../exec).")
        set_sheets_url(args.sheets_url)
    else:
        upgrade()


if __name__ == "__main__":
    main()
