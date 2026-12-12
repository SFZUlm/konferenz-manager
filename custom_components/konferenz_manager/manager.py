"""Kernlogik: Pläne, manuell gestartete Timer, Verzug und Prognose."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import (
    DOMAIN,
    MAX_ROOMS,
    EARLY_WARN_S,
    MAX_TIMELINE_AHEAD,
    STATUS_FINISHED,
    STATUS_IDLE,
    STATUS_PAUSED,
    STATUS_RUNNING,
    STATUS_SKIPPED,
    STORAGE_VERSION,
    TICK_SECONDS,
)
from .csv_import import parse_csv


@dataclass
class Session:
    """Ein Eintrag im Konferenzplan."""

    id: str
    name: str
    start: datetime
    end: datetime
    extra: dict[str, str] = field(default_factory=dict)
    teacher: str = ""

    @property
    def duration(self) -> timedelta:
        return self.end - self.start


@dataclass
class Record:
    """Ist-Daten einer Konferenz (manueller Start, Pausen, Ende)."""

    actual_start: datetime | None = None
    paused_at: datetime | None = None
    paused_total: timedelta = timedelta(0)
    actual_end: datetime | None = None


@dataclass
class Room:
    key: str
    name: str
    sessions: list[Session] = field(default_factory=list)
    records: dict[str, Record] = field(default_factory=dict)
    index: int = 0

    @property
    def current(self) -> Session:
        return self.sessions[min(self.index, len(self.sessions) - 1)]


def _ident(name: str) -> str:
    """Identität eines Raums: Name ohne überzählige Leerzeichen, Groß-/Kleinschreibung egal."""
    return " ".join(name.split()).casefold()


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _status(rec: Record) -> str:
    if rec.actual_end:
        return STATUS_FINISHED
    if rec.paused_at:
        return STATUS_PAUSED
    if rec.actual_start:
        return STATUS_RUNNING
    return STATUS_IDLE


def _elapsed(rec: Record, now: datetime) -> timedelta:
    """Aktive Laufzeit ohne Pausen."""
    if not rec.actual_start:
        return timedelta(0)
    end = rec.actual_end or now
    paused = rec.paused_total
    if rec.paused_at and not rec.actual_end:
        paused += end - rec.paused_at
    return max(end - rec.actual_start - paused, timedelta(0))


class ConferenceManager:
    """Verwaltet alle Räume, Timer und die Zeitprognose."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self.hass = hass
        self.rooms: dict[str, Room] = {}
        self.signal_update = f"{DOMAIN}_update_{entry_id}"
        self.signal_new_room = f"{DOMAIN}_new_room_{entry_id}"
        self._store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")
        self._unsub_tick = None
        self.gate: Any = None  # PasswordGate, wird beim Einrichten gesetzt

    # ------------------------------------------------------------------ Lebenszyklus
    async def async_load(self) -> None:
        data = await self._store.async_load()
        if not data:
            return
        for r in data.get("rooms", []):
            room = Room(key=r["key"], name=r["name"], index=r.get("index", 0))
            for s in r["sessions"]:
                room.sessions.append(
                    Session(
                        id=s["id"],
                        name=s["name"],
                        start=dt_util.parse_datetime(s["start"]),
                        end=dt_util.parse_datetime(s["end"]),
                        extra=s.get("extra", {}),
                        teacher=s.get("teacher", ""),
                    )
                )
            for sid, rec in r.get("records", {}).items():
                room.records[sid] = Record(
                    actual_start=dt_util.parse_datetime(rec["actual_start"]) if rec.get("actual_start") else None,
                    paused_at=dt_util.parse_datetime(rec["paused_at"]) if rec.get("paused_at") else None,
                    paused_total=timedelta(seconds=rec.get("paused_total_s", 0)),
                    actual_end=dt_util.parse_datetime(rec["actual_end"]) if rec.get("actual_end") else None,
                )
            for s in room.sessions:
                room.records.setdefault(s.id, Record())
            if room.sessions:
                self.rooms[room.key] = room

    @callback
    def async_start(self) -> None:
        self._unsub_tick = async_track_time_interval(
            self.hass, self._tick, timedelta(seconds=TICK_SECONDS)
        )

    @callback
    def async_stop(self) -> None:
        if self._unsub_tick:
            self._unsub_tick()
            self._unsub_tick = None

    @callback
    def _tick(self, _now: datetime) -> None:
        if self.rooms:
            async_dispatcher_send(self.hass, self.signal_update)

    def _dump(self) -> dict[str, Any]:
        return {
            "rooms": [
                {
                    "key": r.key,
                    "name": r.name,
                    "index": r.index,
                    "sessions": [
                        {
                            "id": s.id,
                            "name": s.name,
                            "start": s.start.isoformat(),
                            "end": s.end.isoformat(),
                            "extra": s.extra,
                            "teacher": s.teacher,
                        }
                        for s in r.sessions
                    ],
                    "records": {
                        sid: {
                            "actual_start": _iso(rec.actual_start),
                            "paused_at": _iso(rec.paused_at),
                            "paused_total_s": rec.paused_total.total_seconds(),
                            "actual_end": _iso(rec.actual_end),
                        }
                        for sid, rec in r.records.items()
                    },
                }
                for r in self.rooms.values()
            ]
        }

    @callback
    def _changed(self) -> None:
        self._store.async_delay_save(self._dump, 1)
        async_dispatcher_send(self.hass, self.signal_update)

    # ------------------------------------------------------------------ Import
    def import_csv(self, content: str, *, mode: str = "replace", default_date: date | None = None) -> dict[str, Any]:
        tz = dt_util.get_default_time_zone()
        rows, errors = parse_csv(content, default_date or dt_util.now().date(), tz)
        if not rows:
            raise ServiceValidationError("; ".join(errors) or "Keine Konferenzen gefunden")

        old_keys = set(self.rooms)
        if mode == "replace":
            self.rooms = {}
        current_ids = {k: r.current.id for k, r in self.rooms.items() if r.sessions}

        # Nur die ersten MAX_ROOMS Räume (in Reihenfolge der CSV) werden übernommen. Zeilen mit identischem
        # Raumnamen (Groß-/Kleinschreibung und Leerzeichen am Rand spielen keine Rolle) gehören zum selben Raum.
        allowed: list[str] = [_ident(r.name) for r in self.rooms.values()]  # bei "append" bleiben sie erhalten
        for row in rows:
            ident = _ident(row.room)
            if ident not in allowed and len(allowed) < MAX_ROOMS:
                allowed.append(ident)
        ignored: dict[str, int] = {}

        for row in rows:
            if _ident(row.room) not in allowed:
                ignored[row.room] = ignored.get(row.room, 0) + 1
                continue
            key = self._key_for(row.room)
            room = self.rooms.setdefault(key, Room(key=key, name=row.room))
            start_utc = dt_util.as_utc(row.start)
            end_utc = dt_util.as_utc(row.end)
            if any(s.start == start_utc and s.end == end_utc and s.name.casefold() == row.name.casefold() for s in room.sessions):
                continue
            base_id = f"{key}-{start_utc:%Y%m%d%H%M}"
            sid, n = base_id, 1
            while sid in room.records:
                n += 1
                sid = f"{base_id}-{n}"
            room.sessions.append(Session(sid, row.name, start_utc, end_utc, row.extra, row.teacher))
            room.records[sid] = Record()

        for key, room in self.rooms.items():
            room.sessions.sort(key=lambda s: (s.start, s.end))
            cur = current_ids.get(key)
            room.index = next((i for i, s in enumerate(room.sessions) if s.id == cur), 0)

        if ignored:
            errors.append(
                f"Nur die ersten {MAX_ROOMS} Räume werden verwendet. Ignoriert: "
                + ", ".join(f"{name} ({n} Zeilen)" for name, n in ignored.items())
            )
        imported = len(rows) - sum(ignored.values())
        if imported == 0:
            raise ServiceValidationError("; ".join(errors) or "Keine Konferenzen übernommen")

        if set(self.rooms) - old_keys:
            async_dispatcher_send(self.hass, self.signal_new_room)
        self._changed()
        return {
            "imported": imported,
            "rooms": [r.name for r in self.rooms.values()],
            "ignored_rooms": list(ignored),
            "errors": errors,
        }

    def _key_for(self, name: str) -> str:
        """Technischer Schlüssel (Entitäts-IDs): vorhandener Raum mit gleichem Namen oder ein neuer, eindeutiger."""
        ident = _ident(name)
        for room in self.rooms.values():
            if _ident(room.name) == ident:
                return room.key
        base = slugify(name)
        if not base or base == "unknown":  # nur Sonderzeichen im Namen
            base = "raum"
        key, n = base, 2
        while key in self.rooms:
            key = f"{base}_{n}"
            n += 1
        return key

    @callback
    def clear(self) -> None:
        self.rooms = {}
        self._changed()

    # ------------------------------------------------------------------ Steuerung
    def _room(self, name: str | None) -> Room:
        if not self.rooms:
            raise ServiceValidationError("Es ist noch kein Konferenzplan geladen.")
        if not name:
            if len(self.rooms) == 1:
                return next(iter(self.rooms.values()))
            raise ServiceValidationError("Bitte einen Raum angeben.")
        ident = _ident(name)
        for room in self.rooms.values():  # zuerst der exakte Name
            if _ident(room.name) == ident:
                return room
        for candidate in (name, slugify(name)):  # dann der technische Schlüssel (z. B. "raum_a")
            if candidate in self.rooms:
                return self.rooms[candidate]
        raise ServiceValidationError(f"Unbekannter Raum: {name}")

    @staticmethod
    def _close_pause(rec: Record, now: datetime) -> None:
        if rec.paused_at:
            rec.paused_total += now - rec.paused_at
            rec.paused_at = None

    @callback
    def start(self, room: str | None = None) -> None:
        """Manueller Start der gewählten Konferenz (auch früher als geplant)."""
        r = self._room(room)
        now = dt_util.utcnow()
        s = r.current
        status = _status(r.records[s.id])
        if status == STATUS_RUNNING:
            return
        if status == STATUS_PAUSED:
            self._close_pause(r.records[s.id], now)
            self._changed()
            return
        for other in r.sessions:  # laufende andere Konferenz im Raum beenden
            orec = r.records[other.id]
            if other.id != s.id and _status(orec) in (STATUS_RUNNING, STATUS_PAUSED):
                self._close_pause(orec, now)
                orec.actual_end = now
        r.records[s.id] = Record(actual_start=now)
        self._changed()

    @callback
    def pause(self, room: str | None = None) -> None:
        r = self._room(room)
        rec = r.records[r.current.id]
        if _status(rec) != STATUS_RUNNING:
            raise ServiceValidationError("Die Konferenz läuft nicht.")
        rec.paused_at = dt_util.utcnow()
        self._changed()

    @callback
    def resume(self, room: str | None = None) -> None:
        r = self._room(room)
        rec = r.records[r.current.id]
        if _status(rec) != STATUS_PAUSED:
            raise ServiceValidationError("Die Konferenz ist nicht pausiert.")
        self._close_pause(rec, dt_util.utcnow())
        self._changed()

    @callback
    def toggle(self, room: str | None = None) -> None:
        r = self._room(room)
        status = _status(r.records[r.current.id])
        if status == STATUS_RUNNING:
            self.pause(room)
        else:
            self.start(room)

    @callback
    def finish(self, room: str | None = None) -> None:
        """Konferenz beenden (Ist-Ende) und zur nächsten springen."""
        r = self._room(room)
        rec = r.records[r.current.id]
        if _status(rec) not in (STATUS_RUNNING, STATUS_PAUSED):
            raise ServiceValidationError("Die Konferenz läuft nicht.")
        now = dt_util.utcnow()
        self._close_pause(rec, now)
        rec.actual_end = now
        if r.index + 1 < len(r.sessions):
            r.index += 1
        self._changed()

    @callback
    def reset(self, room: str | None = None) -> None:
        r = self._room(room)
        r.records[r.current.id] = Record()
        self._changed()

    @callback
    def restart(self, room: str | None = None) -> None:
        r = self._room(room)
        r.records[r.current.id] = Record()
        self.start(room)

    @callback
    def next_session(self, room: str | None = None) -> None:
        r = self._room(room)
        if r.index + 1 < len(r.sessions):
            r.index += 1
            self._changed()

    @callback
    def previous_session(self, room: str | None = None) -> None:
        r = self._room(room)
        if r.index > 0:
            r.index -= 1
            self._changed()

    # ------------------------------------------------------------------ Zeitabgleich
    def _timeline(self, room: Room, now: datetime) -> list[dict[str, Any]]:
        """Soll/Ist/Prognose je Konferenz inkl. Verzug (Sekunden, + = Verzug, - = früher)."""
        out: list[dict[str, Any]] = []
        prev_end: datetime | None = None
        for i, s in enumerate(room.sessions):
            rec = room.records.get(s.id) or Record()
            status = _status(rec)
            ps: datetime | None
            pe: datetime | None
            if status == STATUS_FINISHED:
                ps, pe = rec.actual_start, rec.actual_end
            elif status in (STATUS_RUNNING, STATUS_PAUSED):
                ps = rec.actual_start
                pe = now + max(s.duration - _elapsed(rec, now), timedelta(0))
            elif i < room.index:
                status, ps, pe = STATUS_SKIPPED, None, None
            else:
                # Prognose: nicht vor Plan, nicht in der Vergangenheit, nicht vor Ende der Vorgängerin
                ps = max(s.start, now, prev_end or s.start)
                pe = ps + s.duration
            if pe:
                prev_end = pe
            out.append(
                {
                    "id": s.id,
                    "index": i,
                    "name": s.name,
                    "status": status,
                    "planned_start": _iso(s.start),
                    "planned_end": _iso(s.end),
                    "actual_start": _iso(rec.actual_start),
                    "actual_end": _iso(rec.actual_end),
                    "projected_start": _iso(ps),
                    "projected_end": _iso(pe),
                    "delay_start_s": round((ps - s.start).total_seconds()) if ps else None,
                    "delay_end_s": round((pe - s.end).total_seconds()) if pe else None,
                    "teacher": s.teacher,
                    "extra": s.extra,
                }
            )
        return out

    def snapshot(self, room: Room, now: datetime | None = None) -> dict[str, Any]:
        """Alle Werte einer Raum-Entität (werden als Attribute veröffentlicht)."""
        now = now or dt_util.utcnow()
        timeline = self._timeline(room, now)
        s = room.current
        rec = room.records[s.id]
        entry = timeline[room.index]
        dur = s.duration.total_seconds()
        remaining = s.duration - _elapsed(rec, now)
        status = _status(rec)
        plan_progress = min(max((now - s.start).total_seconds() / dur, 0.0), 1.0) if dur > 0 else 1.0
        nxt = timeline[room.index + 1] if room.index + 1 < len(timeline) else None
        return {
            "konferenz_manager_room": True,
            "room": room.name,
            "room_order": list(self.rooms).index(room.key) if room.key in self.rooms else 0,
            "snapshot_at": now.isoformat(),
            "status": status,
            "index": room.index,
            "count": len(room.sessions),
            "session": {
                "id": s.id,
                "name": s.name,
                "planned_start": _iso(s.start),
                "planned_end": _iso(s.end),
                "duration_s": dur,
                "teacher": s.teacher,
                "extra": s.extra,
            },
            "remaining_s": round(remaining.total_seconds(), 1),
            "elapsed_s": round(_elapsed(rec, now).total_seconds(), 1),
            "plan_progress": round(plan_progress, 4),
            "overrun": status in (STATUS_RUNNING, STATUS_PAUSED) and remaining < timedelta(0),
            "start_delay_s": round((rec.actual_start - s.start).total_seconds()) if rec.actual_start else None,
            "delay_s": entry["delay_end_s"],
            # Prognose: endet mehr als EARLY_WARN_S vor Plan -> Folge-Konferenz könnte deutlich früher beginnen
            "early_warning": bool(
                status in (STATUS_RUNNING, STATUS_PAUSED)
                and entry["delay_end_s"] is not None
                and entry["delay_end_s"] <= -EARLY_WARN_S
            ),
            "early_warn_s": EARLY_WARN_S,
            "projected_start": entry["projected_start"],
            "projected_end": entry["projected_end"],
            "starts_in_s": round((s.start - now).total_seconds()) if status == STATUS_IDLE else None,
            "next_session": nxt,
            # nur ein Fenster (vorherige + kommende Konferenzen) – hält Attribute bei langen Plänen klein
            "timeline": timeline[max(0, room.index - 1) : room.index + 1 + MAX_TIMELINE_AHEAD],
        }
