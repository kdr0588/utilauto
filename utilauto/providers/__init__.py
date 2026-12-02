from .distributel import Distributel
from .toronto_hydro import TorontoHydro

PROVIDERS = {
    "toronto_hydro": TorontoHydro,
    "distributel": Distributel,
}

# Short names accepted by --only
ALIASES = {
    "hydro": "toronto_hydro",
    "toronto_hydro": "toronto_hydro",
    "torontohydro": "toronto_hydro",
    "distributel": "distributel",
    "internet": "distributel",
}
