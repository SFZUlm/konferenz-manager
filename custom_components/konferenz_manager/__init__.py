"""Konferenz-Manager: Timer, Verzug und Zeitprognose für parallele Konferenzräume."""
from __future__ import annotations

import logging
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import voluptuous as vol
from aiohttp import web

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .auth import PasswordError, PasswordGate, hash_password
from .const import (
    CARD_VERSION,
    CONF_PASSWORD_HASH,
    DEFAULT_PASSWORD,
    DOMAIN,
    FRONTEND_URL,
    HEADER_PASSWORD,
    LOGO_URL,
    UPLOAD_URL,
)
from .csv_import import decode_csv_bytes
from .manager import ConferenceManager

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]
type KonferenzConfigEntry = ConfigEntry[ConferenceManager]

ROOM_SCHEMA = vol.Schema({vol.Optional("room"): cv.string, vol.Optional("password"): cv.string})
# Service-Name -> Methode des Managers
ROOM_SERVICES = {
    "start": "start",
    "pause": "pause",
    "resume": "resume",
    "toggle": "toggle",
    "finish": "finish",
    "reset": "reset",
    "restart": "restart",
    "next": "next_session",
    "previous": "previous_session",
}
IMPORT_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Optional("path"): cv.string,
            vol.Optional("content"): cv.string,
            vol.Optional("mode", default="replace"): vol.In(["replace", "append"]),
            vol.Optional("date"): cv.date,
            vol.Optional("password"): cv.string,
        }
    ),
    cv.has_at_least_one_key("path", "content"),
)
CLEAR_SCHEMA = vol.Schema({vol.Optional("password"): cv.string})


def _get_manager(hass: HomeAssistant) -> ConferenceManager:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("Der Konferenz-Manager ist nicht eingerichtet.")
    return entries[0].runtime_data


async def _authorize_call(manager: ConferenceManager, call: ServiceCall) -> None:
    """Aufrufe von Personen brauchen das Kennwort, Automationen/Skripte ohne Benutzerkontext nicht."""
    if call.context.user_id is None:
        return
    try:
        await manager.gate.async_check(call.data.get("password"), call.context.user_id)
    except PasswordError as err:
        raise ServiceValidationError(str(err)) from err


class KonferenzUploadView(HomeAssistantView):
    """Nimmt die CSV-Datei der Dashboard-Karte entgegen (Kennwort im Header)."""

    url = UPLOAD_URL
    name = f"api:{DOMAIN}:upload"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        hass = request.app[KEY_HASS]
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return self.json({"error": "Konferenz-Manager nicht eingerichtet."}, HTTPStatus.SERVICE_UNAVAILABLE)
        manager: ConferenceManager = entries[0].runtime_data
        try:
            await manager.gate.async_check(
                unquote(request.headers.get(HEADER_PASSWORD, "")), request["hass_user"].id
            )
        except PasswordError as err:
            return self.json({"error": str(err)}, HTTPStatus.FORBIDDEN)
        mode = request.query.get("mode", "replace")
        if mode not in ("replace", "append"):
            return self.json({"error": "Ungültiger Modus."}, HTTPStatus.BAD_REQUEST)
        default_date = dt_util.parse_date(request.query["date"]) if "date" in request.query else None
        try:
            result = manager.import_csv(decode_csv_bytes(await request.read()), mode=mode, default_date=default_date)
        except ServiceValidationError as err:
            return self.json({"error": str(err)}, HTTPStatus.BAD_REQUEST)
        return self.json(result)


# ---------------------------------------------------------------- WebSocket (Karte)
# Das Kennwort wandert über die angemeldete WebSocket-Verbindung und nicht über Service-Aufrufe,
# denn Service-Daten sind auf dem Event-Bus für andere Nutzer sichtbar.
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/unlock", vol.Required("password"): str})
@websocket_api.async_response
async def ws_unlock(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        manager = _get_manager(hass)
        await manager.gate.async_check(msg["password"], connection.user.id)
    except PasswordError as err:
        connection.send_error(msg["id"], "invalid_password", str(err))
        return
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "not_ready", str(err))
        return
    connection.send_result(msg["id"], {"ok": True})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/control",
        vol.Required("password"): str,
        vol.Required("action"): vol.In(list(ROOM_SERVICES)),
        vol.Optional("room"): str,
    }
)
@websocket_api.async_response
async def ws_control(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        manager = _get_manager(hass)
        await manager.gate.async_check(msg["password"], connection.user.id)
        getattr(manager, ROOM_SERVICES[msg["action"]])(msg.get("room"))
    except PasswordError as err:
        connection.send_error(msg["id"], "invalid_password", str(err))
        return
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "failed", str(err))
        return
    connection.send_result(msg["id"], {"ok": True})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Frontend-Karte, Upload-Endpoint, WebSocket-Befehle und Services einmalig registrieren."""
    frontend = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(FRONTEND_URL, str(frontend / "konferenz-manager-card.js"), False),
            StaticPathConfig(LOGO_URL, str(frontend / "dispektrum-logo.png"), False),
        ]
    )
    add_extra_js_url(hass, f"{FRONTEND_URL}?v={CARD_VERSION}")
    hass.http.register_view(KonferenzUploadView())
    websocket_api.async_register_command(hass, ws_unlock)
    websocket_api.async_register_command(hass, ws_control)

    def _make_handler(method: str):
        async def _handler(call: ServiceCall) -> None:
            manager = _get_manager(hass)
            await _authorize_call(manager, call)
            getattr(manager, method)(call.data.get("room"))

        return _handler

    for service, method in ROOM_SERVICES.items():
        hass.services.async_register(DOMAIN, service, _make_handler(method), schema=ROOM_SCHEMA)

    async def _import(call: ServiceCall) -> dict[str, Any]:
        manager = _get_manager(hass)
        await _authorize_call(manager, call)
        content = call.data.get("content")
        if content is None:
            path = call.data["path"]
            if not hass.config.is_allowed_path(path):
                raise ServiceValidationError(
                    f"Pfad nicht erlaubt: {path}. Erlaubte Ordner in 'allowlist_external_dirs' eintragen "
                    "oder die Datei unter /config ablegen."
                )
            content = decode_csv_bytes(await hass.async_add_executor_job(Path(path).read_bytes))
        return manager.import_csv(content, mode=call.data["mode"], default_date=call.data.get("date"))

    hass.services.async_register(
        DOMAIN, "import_csv", _import, schema=IMPORT_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )

    async def _clear(call: ServiceCall) -> None:
        manager = _get_manager(hass)
        await _authorize_call(manager, call)
        manager.clear()

    hass.services.async_register(DOMAIN, "clear_plan", _clear, schema=CLEAR_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: KonferenzConfigEntry) -> bool:
    if not entry.options.get(CONF_PASSWORD_HASH):  # Erstinstallation oder Update von 1.0.x
        pw_hash = await hass.async_add_executor_job(hash_password, DEFAULT_PASSWORD)
        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_PASSWORD_HASH: pw_hash})
    manager = ConferenceManager(hass, entry.entry_id)
    manager.gate = PasswordGate(hass, lambda: entry.options.get(CONF_PASSWORD_HASH, ""))
    await manager.async_load()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager.async_start()
    entry.async_on_unload(manager.async_stop)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: KonferenzConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
