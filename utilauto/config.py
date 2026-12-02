"""Load config.toml. No secrets live here; passwords come from the Keychain."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

REPO_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_DIR / "config.toml"
PROVIDER_KEYS = ("toronto_hydro", "distributel", "enbridge", "city_toronto")
# Match the Utility names already used in the "Alcester Utilities Log" sheet.
DEFAULT_UTILITY_NAMES = {
    "toronto_hydro": "Electricity (Toronto Hydro)",
    "distributel": "Internet (Distributel)",
    "enbridge": "Natural gas (Enbridge)",
    "city_toronto": "Water and sewer (City of Toronto)",
}
DEFAULT_ADJ_NOTES = {"distributel": "Fixed monthly"}


@dataclass
class ProviderConfig:
    key: str
    enabled: bool
    username: str
    keychain_service: str
    file_label: str
    login_url: str
    bills_url: str = ""
    address_match: str = ""
    # Optional overrides, used when a site's page layout needs tuning.
    selectors: Dict[str, str] = field(default_factory=dict)
    # Optional regexes for reading the bill PDF (see utilauto/pdftext.py for defaults).
    amount_labels: List[str] = field(default_factory=list)
    period_labels: List[str] = field(default_factory=list)


@dataclass
class SheetsConfig:
    enabled: bool = False
    web_app_url: str = ""
    keychain_service: str = "utilauto.sheets"
    keychain_account: str = "web-app-token"
    split: float = 0.35
    utility_names: Dict[str, str] = field(default_factory=dict)
    adjustment_notes: Dict[str, str] = field(default_factory=dict)


@dataclass
class Config:
    my_drive_path: str
    folder: str
    browser_profile_dir: Path
    log_dir: Path
    slash_date_order: str
    providers: Dict[str, ProviderConfig]
    headed_retry: bool = True
    sheets: SheetsConfig = field(default_factory=SheetsConfig)


def _username(value: object) -> str:
    v = str(value or "").strip()
    return "" if v.startswith("__") and v.endswith("__") else v  # unfilled placeholder


def _expand(p: str) -> Path:
    return Path(p).expanduser()


def load_config(path: Optional[Path] = None) -> Config:
    path = path or DEFAULT_CONFIG_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"Config file not found: {path}. Run scripts/install.sh or copy config.example.toml to config.toml."
        )
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)

    drive = raw.get("drive", {})
    general = raw.get("general", {})

    providers: Dict[str, ProviderConfig] = {}
    for key in PROVIDER_KEYS:
        section = raw.get(key)
        if not section:
            continue
        providers[key] = ProviderConfig(
            key=key,
            enabled=bool(section.get("enabled", True)),
            username=_username(section.get("username", "")),
            keychain_service=str(section["keychain_service"]),
            file_label=str(section["file_label"]),
            login_url=str(section["login_url"]),
            bills_url=str(section.get("bills_url", "")),
            address_match=str(section.get("address_match", "")),
            selectors={k: str(v) for k, v in section.get("selectors", {}).items() if v},
            amount_labels=[str(x) for x in section.get("amount_labels", [])],
            period_labels=[str(x) for x in section.get("period_labels", [])],
        )

    order = str(general.get("slash_date_order", "MDY")).upper()
    if order not in ("MDY", "DMY"):
        raise ValueError("general.slash_date_order must be 'MDY' or 'DMY'")

    sh = raw.get("sheets", {})
    sheets = SheetsConfig(
        enabled=bool(sh.get("enabled", False)),
        web_app_url=str(sh.get("web_app_url", "")).strip(),
        keychain_service=str(sh.get("keychain_service", "utilauto.sheets")),
        keychain_account=str(sh.get("keychain_account", "web-app-token")),
        split=float(sh.get("split", 0.35)),
        utility_names={**DEFAULT_UTILITY_NAMES, **{k: str(v) for k, v in sh.get("utility_names", {}).items()}},
        adjustment_notes={**DEFAULT_ADJ_NOTES, **{k: str(v) for k, v in sh.get("adjustment_notes", {}).items()}},
    )

    return Config(
        sheets=sheets,
        my_drive_path=str(drive.get("my_drive_path", "")),
        folder=str(drive.get("folder", "23 Alcester Court/Utilities")),
        browser_profile_dir=_expand(
            general.get("browser_profile_dir", "~/Library/Application Support/utilauto/browser")
        ),
        log_dir=_expand(general.get("log_dir", "~/Library/Logs/utilauto")),
        slash_date_order=order,
        headed_retry=bool(general.get("headed_retry", True)),
        providers=providers,
    )
