"""CSV-Import für Konferenzpläne (reine Python-Logik)."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo

DEFAULT_ROOM = "Raum 1"
MAX_OVERNIGHT = timedelta(hours=12)

_ALIASES: dict[str, set[str]] = {
    "start": {"start", "startzeit", "startzeitpunkt", "beginn", "von", "start_time", "begin"},
    "end": {"stop", "stopp", "stoppzeit", "stoppzeitpunkt", "ende", "endzeit", "bis", "end", "end_time"},
    "name": {"name", "konferenz", "konferenzname", "titel", "title", "thema", "veranstaltung"},
    "room": {"raum", "room", "saal", "raumname", "ort", "location", "standort"},
    "teacher": {
        "klassenlehrer",
        "klassenlehrerin",
        "klassenlehrkraft",
        "klassenleitung",
        "klassenlehrerinnen",
        "klassleiter",
    },
    "date": {"datum", "date", "tag"},
}

_DT_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d.%m.%y %H:%M",
)
_TIME_FORMATS = ("%H:%M:%S", "%H:%M", "%H.%M")
_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y")


@dataclass
class ParsedRow:
    """Eine Zeile aus der CSV-Datei."""

    room: str
    name: str
    start: datetime
    end: datetime
    extra: dict[str, str] = field(default_factory=dict)
    teacher: str = ""


def decode_csv_bytes(raw: bytes) -> str:
    """Excel-CSV (cp1252) und UTF-8 gleichermaßen lesen."""
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _squash(text: str | None) -> str:
    """Nur Buchstaben und Ziffern, klein: "Klassenlehrer/in", "klassenlehrer_in" und "Klassenlehrerin" sind gleich."""
    return re.sub(r"[\W_]+", "", (text or "").casefold())


_ALIAS_LOOKUP = {_squash(alias): key for key, names in _ALIASES.items() for alias in names}


def _canonical(header: str | None) -> str | None:
    return _ALIAS_LOOKUP.get(_squash(header))


def _detect_delimiter(text: str) -> str:
    first = text.lstrip().splitlines()[0]
    counts = {d: first.count(d) for d in (";", ",", "\t")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ";"


def _parse_date(value: str) -> date:
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Datum nicht lesbar: '{value}'")


def _parse_dt(value: str, base_date: date) -> tuple[datetime, bool]:
    """Liefert (naive Zeit, enthielt_datum)."""
    v = value.strip()
    if v.casefold().endswith("uhr"):
        v = v[:-3].strip()
    for fmt in _DT_FORMATS:
        try:
            return datetime.strptime(v, fmt), True
        except ValueError:
            continue
    for fmt in _TIME_FORMATS:
        try:
            return datetime.combine(base_date, datetime.strptime(v, fmt).time()), False
        except ValueError:
            continue
    raise ValueError(f"Zeit nicht lesbar: '{value}'")


def parse_csv(text: str, default_date: date, tz: tzinfo) -> tuple[list[ParsedRow], list[str]]:
    """CSV parsen. Gibt (Zeilen, Fehlermeldungen) zurück."""
    text = text.lstrip("﻿")
    if not text.strip():
        return [], ["Die CSV-Datei ist leer."]

    reader = csv.DictReader(io.StringIO(text), delimiter=_detect_delimiter(text))
    colmap = {h: _canonical(h) for h in (reader.fieldnames or [])}
    found = set(colmap.values())
    missing = [label for key, label in (("start", "Start"), ("end", "Stopp"), ("name", "Konferenzname")) if key not in found]
    if missing:
        return [], [f"Pflichtspalte fehlt: {', '.join(missing)} (gefunden: {', '.join(reader.fieldnames or [])})"]

    rows: list[ParsedRow] = []
    errors: list[str] = []
    for line_no, raw in enumerate(reader, start=2):
        values: dict[str, str] = {}
        extra: dict[str, str] = {}
        for header, value in raw.items():
            if header is None:
                continue
            val = (value or "").strip() if isinstance(value, str) else ""
            canon = colmap.get(header)
            if canon:
                values[canon] = val
            elif val:
                extra[header.strip()] = val
        if not any(values.values()) and not extra:
            continue  # Leerzeile
        try:
            if not values.get("name"):
                raise ValueError("Konferenzname fehlt")
            if not values.get("start") or not values.get("end"):
                raise ValueError("Start oder Stopp fehlt")
            base = _parse_date(values["date"]) if values.get("date") else default_date
            start, _ = _parse_dt(values["start"], base)
            end, end_has_date = _parse_dt(values["end"], base)
            if not end_has_date and end <= start:
                end += timedelta(days=1)  # über Mitternacht
                if end - start > MAX_OVERNIGHT:  # eher ein Tippfehler als eine Nachtsitzung
                    raise ValueError("Stopp liegt vor dem Start")
            if end <= start:
                raise ValueError("Stopp liegt nicht nach dem Start")
            rows.append(
                ParsedRow(
                    room=values.get("room") or DEFAULT_ROOM,
                    name=values["name"],
                    start=start.replace(tzinfo=tz),
                    end=end.replace(tzinfo=tz),
                    extra=extra,
                    teacher=values.get("teacher", ""),
                )
            )
        except ValueError as err:
            errors.append(f"Zeile {line_no}: {err}")
    return rows, errors
