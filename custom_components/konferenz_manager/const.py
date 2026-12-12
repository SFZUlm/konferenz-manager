"""Konstanten für den Konferenz-Manager."""
from __future__ import annotations

DOMAIN = "konferenz_manager"
CARD_VERSION = "1.3.2"
STORAGE_VERSION = 1
TICK_SECONDS = 15

FRONTEND_URL = f"/{DOMAIN}/konferenz-manager-card.js"
LOGO_URL = f"/{DOMAIN}/dispektrum-logo.png"
UPLOAD_URL = f"/api/{DOMAIN}/upload"

STATUS_IDLE = "idle"
STATUS_RUNNING = "running"
STATUS_PAUSED = "paused"
STATUS_FINISHED = "finished"
STATUS_SKIPPED = "skipped"  # nur im Zeitverlauf

CONF_PASSWORD_HASH = "password_hash"
DEFAULT_PASSWORD = "kmdispektrum"  # Startkennwort, änderbar unter "Konfigurieren"
HEADER_PASSWORD = "X-KM-Password"
MAX_ROOMS = 2  # nur die ersten zwei Räume der CSV werden übernommen
MAX_TIMELINE_AHEAD = 10  # so viele kommende Konferenzen liefert der Sensor im Zeitverlauf mit

# Warnung, wenn die Prognose ein Ende so viele Sekunden vor dem Plan ergibt
EARLY_WARN_S = 600
