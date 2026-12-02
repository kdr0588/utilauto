import shutil
import subprocess
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib

REPO = Path(__file__).resolve().parent.parent

OLD_CONFIG = """[drive]
my_drive_path = ""
folder = "23 Alcester Court/Utilities"

[toronto_hydro]
enabled = true
username = "hydro@example.com"
keychain_service = "utilauto.torontohydro"
file_label = "Toronto Hydro"
login_url = "https://www.torontohydro.com/login"

[toronto_hydro.selectors]
# download = "download"

[distributel]
enabled = true
username = "net@example.com"
keychain_service = "utilauto.distributel"
file_label = "Distributel"
login_url = "https://myaccount.distributel.ca/"
"""


def run(tmp, *args, stdin=""):
    return subprocess.run(["python3", str(tmp / "scripts/configure.py"), *args], input=stdin,
                          text=True, capture_output=True, check=True)


def test_upgrade_old_config_keeps_values(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy(REPO / "scripts/configure.py", tmp_path / "scripts/configure.py")
    shutil.copy(REPO / "config.example.toml", tmp_path / "config.example.toml")
    (tmp_path / "config.toml").write_text(OLD_CONFIG)

    out = run(tmp_path, stdin="gas@example.com\ncity@example.com\n").stdout
    assert "[enbridge]" in out and "[city_toronto]" in out and "[sheets]" in out
    cfg = tomllib.loads((tmp_path / "config.toml").read_text())
    assert cfg["toronto_hydro"]["username"] == "hydro@example.com"
    assert cfg["enbridge"]["username"] == "gas@example.com"
    assert cfg["city_toronto"]["username"] == "city@example.com"
    assert cfg["sheets"]["enabled"] is False

    assert "up to date" in run(tmp_path).stdout  # second run adds nothing

    run(tmp_path, "--sheets-url", "https://script.google.com/macros/s/AKfy_x-1/exec")
    cfg = tomllib.loads((tmp_path / "config.toml").read_text())
    assert cfg["sheets"]["enabled"] is True
    assert cfg["sheets"]["web_app_url"].endswith("/exec")


def test_example_config_loads():
    from utilauto.config import load_config
    cfg = load_config(REPO / "config.example.toml")
    assert set(cfg.providers) == {"toronto_hydro", "distributel", "enbridge", "city_toronto"}
    assert cfg.providers["enbridge"].username == ""  # placeholder treated as empty
    assert cfg.sheets.utility_names["enbridge"] == "Natural gas (Enbridge)"
    assert cfg.sheets.utility_names["city_toronto"] == "Water and sewer (City of Toronto)"
