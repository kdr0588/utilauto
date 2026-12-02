from .distributel import Distributel
from .enbridge import Enbridge
from .toronto_hydro import TorontoHydro

PROVIDERS = {
    "toronto_hydro": TorontoHydro,
    "distributel": Distributel,
    "enbridge": Enbridge,
}

# Short names accepted by --only
ALIASES = {
    "hydro": "toronto_hydro",
    "toronto_hydro": "toronto_hydro",
    "torontohydro": "toronto_hydro",
    "distributel": "distributel",
    "internet": "distributel",
    "enbridge": "enbridge",
    "gas": "enbridge",
}
