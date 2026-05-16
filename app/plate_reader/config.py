import os
from pathlib import Path
import re
import sys


if getattr(sys, "frozen", False):
    local_appdata = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    APP_DIR = local_appdata / "LectorPlacas"
else:
    APP_DIR = Path(__file__).resolve().parents[2]

BASE_DIR = APP_DIR
DATA_DIR = BASE_DIR / "data"
IMAGES_DIR = DATA_DIR / "images"
EXPORTS_DIR = BASE_DIR / "exports"
DOWNLOADS_DIR = Path.home() / "Downloads"
DB_PATH = DATA_DIR / "plate_reader.db"

APP_TITLE = "Control de Ingreso Vehicular"
APP_SUBTITLE = "Lector de placas para centros empresariales e industriales"

DATE_FORMAT = "%Y-%m-%d"
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"

PLATE_PATTERNS = {
    "Vehículo": re.compile(r"[A-Z]{3}\d{3}"),
    "Motocicleta": re.compile(r"[A-Z]{3}\d{2}[A-Z]"),
}

VALID_SERVICE_TYPES = ("Particular", "Público", "Desconocido")
VALID_VEHICLE_TYPES = (
    "Vehículo",
    "Camioneta",
    "Campero",
    "Van",
    "Furgón",
    "Camión",
    "Volqueta",
    "Bus",
    "Buseta",
    "Taxi",
    "Mula",
    "Tractomula",
    "Remolque",
    "Maquinaria",
    "Motocicleta",
    "Desconocido",
)

HEAVY_VEHICLE_TYPES = (
    "Camión",
    "Volqueta",
    "Bus",
    "Buseta",
    "Mula",
    "Tractomula",
    "Remolque",
    "Maquinaria",
)
