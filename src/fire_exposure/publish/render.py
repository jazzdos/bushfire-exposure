"""Render a Snapshot to the published file contents.

Every function is pure and deterministic: no clock, no randomness, fixed key
order and fixed number formatting.
"""

import csv
import html
import io
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Final
from zoneinfo import ZoneInfo

from fire_exposure.publish.queries import Row, Snapshot

TEMPLATE_DIR: Final = Path(__file__).parent / "templates"
PERTH: Final = ZoneInfo("Australia/Perth")

# Adapted from Bushfire/src/bushfire/warning/webmap.py at 4fcbdce
# (the pinned MapLibre GL JS release and the OpenStreetMap raster basemap).
MAPLIBRE_VERSION: Final = "4.7.1"
MAPLIBRE_JS_URL: Final = (
    f"https://unpkg.com/maplibre-gl@{MAPLIBRE_VERSION}/dist/maplibre-gl.js"
)
MAPLIBRE_CSS_URL: Final = (
    f"https://unpkg.com/maplibre-gl@{MAPLIBRE_VERSION}/dist/maplibre-gl.css"
)

CSV_COLUMNS: Final = (
    "utc_date",
    "poa_code_2021",
    "radius_m",
    "buildings_exposed",
    "hotspots",
    "abs_dwellings_exposed",
    "osm_buildings_per_dwelling",
    "filter_profile",
    "building_version_id",
)


def _cell(value: Any) -> str | int:
    if value is None:
        return ""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, int):
        return value
    return str(value)


def exposure_csv(rows: list[Row]) -> bytes:
    """Return the CSV: a header line, then one line per row."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow([_cell(v) for v in row])
    return out.getvalue().encode("utf-8")


def dump_json(obj: Any) -> bytes:
    """Serialise with sorted keys, compact separators, ASCII and a final newline."""
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return (text + "\n").encode("ascii")


def _geometry(text: str | None) -> Any:
    return None if text is None else json.loads(text)


def _properties(row: Row) -> dict[str, Any]:
    props: dict[str, Any] = {}
    for name, value in zip(CSV_COLUMNS, row, strict=True):
        props[name] = value.isoformat() if isinstance(value, date) else value
    return props


def exposure_geojson(snapshot: Snapshot) -> bytes:
    """One feature per latest-date row, with the Postal Area outline."""
    features = [
        {
            "type": "Feature",
            "properties": _properties(row),
            "geometry": _geometry(geometry),
        }
        for row, geometry in snapshot.poa_features
    ]
    return dump_json({"type": "FeatureCollection", "features": features})


def buffers_geojson(snapshot: Snapshot) -> bytes:
    """One feature per radius: the union of the passing hotspots' buffers."""
    features = [
        {
            "type": "Feature",
            "properties": {"radius_m": radius, "hotspots": hotspots},
            "geometry": _geometry(geometry),
        }
        for radius, hotspots, geometry in snapshot.buffers
    ]
    return dump_json({"type": "FeatureCollection", "features": features})


def postal_areas_geojson(snapshot: Snapshot) -> bytes:
    """One feature per Postal Area outline, in the snapshot's order."""
    features = [
        {
            "type": "Feature",
            "properties": {"poa_code_2021": code},
            "geometry": _geometry(geometry),
        }
        for code, geometry in snapshot.postal_areas
    ]
    return dump_json({"type": "FeatureCollection", "features": features})


def hotspots_geojson(snapshot: Snapshot) -> bytes:
    """The passing hotspots of the latest date as points."""
    features = [
        {
            "type": "Feature",
            "properties": {
                "acquired_at": acquired_at.astimezone(UTC).isoformat(),
                "sensor": sensor,
                "confidence": confidence,
                "frp": frp,
            },
            "geometry": _geometry(geometry),
        }
        for _id, acquired_at, sensor, confidence, frp, geometry in snapshot.hotspots
    ]
    return dump_json({"type": "FeatureCollection", "features": features})


def escape_script(text: str) -> str:
    """Replace every '<' in JSON text with the escape `\\u003c`."""
    return text.replace("<", "\\u003c")


def script_json(obj: Any) -> str:
    """Serialise for an inline `<script type="application/json">` block.

    Every '<' becomes the escape `\\u003c`, so no value can close the script
    element or open a comment. `json.loads` reads the escape back unchanged.
    """
    return escape_script(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    )


def _utc_iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


def _iso(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def awst(value: datetime) -> str:
    """Format an instant in Perth time, such as `2026-01-15 13:30 AWST`."""
    return value.astimezone(PERTH).strftime("%Y-%m-%d %H:%M AWST")


def awst_window(day: date) -> tuple[str, str]:
    """The AWST start and end of the UTC day `day`: 08:00 on `day` to 08:00 after."""
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    return awst(start), awst(start + timedelta(days=1))


_VERIFY_KEYS: Final = (
    "window_start",
    "window_end",
    "sensor",
    "firms_count",
    "dea_count",
    "matched",
    "match_rate",
    "outcome",
)


def _verify_rows(snapshot: Snapshot) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in snapshot.verify_rows:
        item = dict(zip(_VERIFY_KEYS, row, strict=True))
        item["window_start"] = _iso(item["window_start"])
        item["window_end"] = _iso(item["window_end"])
        out.append(item)
    return out


def _status(snapshot: Snapshot) -> dict[str, Any]:
    run = snapshot.last_daily_run
    last_daily_run: dict[str, Any] | None = None
    if run is not None:
        last_daily_run = {
            "partition_date": _iso(run[0]),
            "status": run[1],
            "failed_step": run[2],
            "started_at": _utc_iso(run[3]),
            "finished_at": _utc_iso(run[4]),
        }
    dea_verify: dict[str, Any] | None = None
    if snapshot.verify_rows:
        rows = _verify_rows(snapshot)
        dea_verify = {
            "window_start": rows[0]["window_start"],
            "window_end": rows[0]["window_end"],
            "rows": rows,
        }
    return {
        "latest_date": _iso(snapshot.latest_date),
        "last_daily_run": last_daily_run,
        "freshness": {
            "newest_hotspot_at": _utc_iso(snapshot.newest_hotspot),
            "limit_hours": snapshot.freshness_limit_hours,
        },
        "dea_verify": dea_verify,
    }


def status_json(snapshot: Snapshot) -> bytes:
    """The pipeline status: latest date, last daily run, freshness, DEA check."""
    return dump_json(_status(snapshot))


def _fill(template: str, values: dict[str, str]) -> str:
    """Replace each `__NAME__` placeholder in one pass.

    The templates hold CSS and JS braces, so they are not format strings. One
    pass means a replacement value is never itself scanned for placeholders.
    """
    return re.sub(r"__([A-Z][A-Z_]*)__", lambda m: values[m.group(1)], template)


def _template(name: str) -> str:
    return (TEMPLATE_DIR / name).read_text(encoding="utf-8")


def _text(value: Any) -> str:
    return "" if value is None else html.escape(str(value))


def _status_run_html(snapshot: Snapshot) -> str:
    run = snapshot.last_daily_run
    if run is None:
        return "<p>No daily run has been recorded yet.</p>"
    partition, state, failed_step, started, finished = run
    items = [
        ("Partition date", _text(_iso(partition))),
        ("Status", _text(state)),
        ("Started", _text(None if started is None else awst(started))),
        ("Finished", _text(None if finished is None else awst(finished))),
    ]
    if failed_step is not None:
        items.append(("Failed step", _text(failed_step)))
    rows = "".join(f"<dt>{k}</dt><dd>{v or '-'}</dd>" for k, v in items)
    return f"<dl>{rows}</dl>"


def _status_freshness_html(snapshot: Snapshot) -> str:
    newest = snapshot.newest_hotspot
    limit = snapshot.freshness_limit_hours
    if newest is None:
        return (
            f'<p id="freshness">No hotspots are loaded yet. Limit: {limit} hours.</p>'
        )
    return (
        f'<p id="freshness" data-newest="{_text(_utc_iso(newest))}" '
        f'data-limit-hours="{limit}">Newest hotspot: {_text(awst(newest))}. '
        f'Limit: {limit} hours. <span id="age"></span></p>'
    )


def _count(value: Any) -> str:
    return "-" if value is None else _text(value)


def _status_verify_html(snapshot: Snapshot) -> str:
    rows = _verify_rows(snapshot)
    if not rows:
        return "<p>No DEA comparison has been recorded yet.</p>"
    head = (
        f"<p>Window {_text(rows[0]['window_start'])} to "
        f"{_text(rows[0]['window_end'])} (UTC dates, end not included).</p>"
    )
    body = "".join(
        "<tr>"
        f"<td>{_text(r['sensor'])}</td>"
        f"<td>{_count(r['firms_count'])}</td>"
        f"<td>{_count(r['dea_count'])}</td>"
        f"<td>{_count(r['matched'])}</td>"
        f"<td>{_count(r['match_rate'])}</td>"
        f"<td>{_text(r['outcome'])}</td>"
        "</tr>"
        for r in rows
    )
    return (
        f"{head}<table><thead><tr><th>Sensor</th><th>FIRMS</th><th>DEA</th>"
        "<th>Matched</th><th>Match rate</th><th>Outcome</th></tr></thead>"
        f"<tbody>{body}</tbody></table>"
    )


EMERGENCY_WA_URL: Final = "https://www.emergency.wa.gov.au/"


def emergency_notice_html() -> str:
    """The notice shown on every page: hotspots are not warnings."""
    return (
        '<p class="emergency" id="emergency-wa-notice">'
        "These are satellite hotspots from NASA FIRMS, loaded once a day, "
        "so the newest data is about a day old. They are not fire warnings. "
        "For current incidents and warnings, see "
        f'<a href="{EMERGENCY_WA_URL}">Emergency WA</a>.</p>'
    )


def status_html(snapshot: Snapshot) -> str:
    """The human-readable status page, with times in Perth time."""
    latest = snapshot.latest_date
    return _fill(
        _template("status.html"),
        {
            "EMERGENCY_NOTICE": emergency_notice_html(),
            "LATEST": _text(_iso(latest)) if latest else "no data yet",
            "RUN": _status_run_html(snapshot),
            "FRESHNESS": _status_freshness_html(snapshot),
            "VERIFY": _status_verify_html(snapshot),
        },
    )


def index_html(snapshot: Snapshot) -> str:
    """The map page: the hotspots are embedded, the other layers are fetched."""
    # Adapted from Bushfire/src/bushfire/warning/webmap.py at 4fcbdce
    # (page layout, inline style JSON, raster basemap and a MapLibre page that
    # reads its layers from GeoJSON).
    latest = snapshot.latest_date
    if latest is None:
        header = "No data yet"
        notice = (
            '<p class="notice" id="no-data">There is no data yet. '
            "The map loads once the first daily run has finished.</p>"
        )
    else:
        start, end = awst_window(latest)
        header = f"UTC day {latest.isoformat()}"
        notice = f'<p id="window">The day runs from {start} to {end} (Perth time).</p>'
    config = {"latest_date": _iso(latest), "radii": list(snapshot.radii)}
    return _fill(
        _template("index.html"),
        {
            "MAPLIBRE_CSS": MAPLIBRE_CSS_URL,
            "MAPLIBRE_JS": MAPLIBRE_JS_URL,
            "HEADER": header,
            "NOTICE": notice,
            "EMERGENCY_NOTICE": emergency_notice_html(),
            "CONFIG_JSON": script_json(config),
            "HOTSPOTS_JSON": escape_script(
                hotspots_geojson(snapshot).decode("ascii").rstrip("\n")
            ),
        },
    )
