"""Fetch and decode METAR weather reports into plain English.

METAR is a terse, standardized aviation weather format. This module pulls the
raw report from the NOAA Aviation Weather Center API and translates the cryptic
groups (wind, visibility, sky cover, weather phenomena, temperature, pressure)
into sentences a non-pilot can read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import requests

API_URL = "https://aviationweather.gov/api/data/metar"
REQUEST_TIMEOUT = 10  # seconds


class MetarError(Exception):
    """Raised when a METAR cannot be fetched or no report exists."""


@dataclass
class Metar:
    """The decoded result handed to the template."""

    station: str
    station_name: str | None
    raw: str
    observed: str | None = None
    lines: list[str] = field(default_factory=list)


# --- Lookup tables -------------------------------------------------------

_COMPASS_16 = [
    "north", "north-northeast", "northeast", "east-northeast",
    "east", "east-southeast", "southeast", "south-southeast",
    "south", "south-southwest", "southwest", "west-southwest",
    "west", "west-northwest", "northwest", "north-northwest",
]

_SKY_COVER = {
    "SKC": "sky clear",
    "CLR": "sky clear",
    "NSC": "no significant clouds",
    "NCD": "no clouds detected",
    "FEW": "a few clouds",
    "SCT": "scattered clouds",
    "BKN": "broken clouds",
    "OVC": "overcast",
}

_CLOUD_TYPE = {
    "CB": "cumulonimbus (thunderstorm) clouds",
    "TCU": "towering cumulus clouds",
}

_WX_INTENSITY = {"-": "light", "+": "heavy"}

_WX_DESCRIPTOR = {
    "MI": "shallow", "PR": "partial", "BC": "patchy", "DR": "low drifting",
    "BL": "blowing", "SH": "showers of", "TS": "thunderstorm with",
    "FZ": "freezing",
}

_WX_PHENOMENA = {
    "DZ": "drizzle", "RA": "rain", "SN": "snow", "SG": "snow grains",
    "IC": "ice crystals", "PL": "ice pellets", "GR": "hail",
    "GS": "small hail", "UP": "unknown precipitation",
    "BR": "mist", "FG": "fog", "FU": "smoke", "VA": "volcanic ash",
    "DU": "widespread dust", "SA": "sand", "HZ": "haze", "PY": "spray",
    "PO": "dust/sand whirls", "SQ": "squalls", "FC": "funnel cloud",
    "SS": "sandstorm", "DS": "duststorm",
}


# --- Fetching ------------------------------------------------------------

def fetch_metar(code: str) -> dict:
    """Return the raw API record for an airport code, or raise MetarError."""
    code = code.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3,4}", code):
        raise MetarError(
            f"'{code}' doesn't look like an airport code. "
            "Try a 4-letter ICAO code such as KSFO, EGLL, or RJTT."
        )
    try:
        resp = requests.get(
            API_URL,
            params={"ids": code, "format": "json"},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as exc:
        raise MetarError(f"Couldn't reach the weather service: {exc}") from exc
    except ValueError as exc:
        raise MetarError("The weather service returned an unreadable response.") from exc

    if not data:
        raise MetarError(
            f"No current weather report found for '{code}'. "
            "Double-check the airport code (most US airports start with K)."
        )
    return data[0]


# --- Small helpers -------------------------------------------------------

def _compass(degrees: float) -> str:
    idx = int((degrees % 360) / 22.5 + 0.5) % 16
    return _COMPASS_16[idx]


def _kt_to_mph(knots: float) -> int:
    return round(knots * 1.15078)


def _c_to_f(celsius: float) -> int:
    return round(celsius * 9 / 5 + 32)


# --- Decoding individual groups -----------------------------------------

def _decode_time(token: str) -> str | None:
    m = re.fullmatch(r"(\d{2})(\d{2})(\d{2})Z", token)
    if not m:
        return None
    day, hour, minute = m.groups()
    return f"Observed on the {_ordinal(int(day))} at {hour}:{minute} UTC."


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _decode_wind(token: str) -> str | None:
    if token == "00000KT":
        return "The air is calm (no wind)."
    m = re.fullmatch(r"(\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?KT", token)
    if not m:
        return None
    direction, speed, gust = m.groups()
    speed_mph = _kt_to_mph(int(speed))
    if direction == "VRB":
        text = f"Wind is variable in direction at {speed_mph} mph"
    else:
        text = f"Wind is from the {_compass(int(direction))} at {speed_mph} mph"
    if gust:
        text += f", gusting to {_kt_to_mph(int(gust))} mph"
    return text + "."


def _decode_wind_variation(token: str) -> str | None:
    m = re.fullmatch(r"(\d{3})V(\d{3})", token)
    if not m:
        return None
    lo, hi = m.groups()
    return f"Wind direction is varying between the {_compass(int(lo))} and the {_compass(int(hi))}."


def _decode_visibility(token: str) -> str | None:
    # e.g. 10SM, 1/2SM, M1/4SM, 2 1/2SM handled by caller-joined token
    m = re.fullmatch(r"(M)?(\d+(?:\s\d+)?(?:/\d+)?)SM", token)
    if not m:
        return None
    less_than, value = m.groups()
    prefix = "less than " if less_than else ""
    miles = value.replace(" ", " and ")
    unit = "mile" if _miles_value(value) <= 1 else "miles"
    return f"Visibility is {prefix}{miles} statute {unit}."


def _miles_value(value: str) -> float:
    """Evaluate a visibility string like '2 1/2' or '1/4' to a number."""
    total = 0.0
    for part in value.split():
        if "/" in part:
            num, den = part.split("/")
            total += int(num) / int(den)
        else:
            total += int(part)
    return total


def _decode_visibility_meters(token: str) -> str | None:
    if token == "CAVOK":
        return "Visibility and conditions are excellent (CAVOK: 6+ miles, no significant clouds or weather)."
    m = re.fullmatch(r"(\d{4})", token)
    if not m:
        return None
    meters = int(token)
    if meters >= 9999:
        return "Visibility is 6 miles or more."
    return f"Visibility is about {round(meters * 0.000621371, 1)} miles ({meters} meters)."


def _decode_weather(token: str) -> str | None:
    intensity = ""
    if token.startswith(("+", "-")):
        intensity = _WX_INTENSITY[token[0]]
        token = token[1:]
    vicinity = False
    if token.startswith("VC"):
        vicinity = True
        token = token[2:]

    parts: list[str] = []
    # Descriptors and phenomena come in 2-letter chunks.
    while len(token) >= 2:
        chunk = token[:2]
        if chunk in _WX_DESCRIPTOR:
            parts.append(_WX_DESCRIPTOR[chunk])
        elif chunk in _WX_PHENOMENA:
            parts.append(_WX_PHENOMENA[chunk])
        else:
            return None  # not a weather group; let other decoders try
        token = token[2:]
    if token or not parts:
        return None

    phrase = " ".join(parts)
    if intensity:
        phrase = f"{intensity} {phrase}"
    if vicinity:
        phrase += " in the vicinity"
    return f"Current weather: {phrase}."


def _decode_sky(token: str) -> str | None:
    if token in _SKY_COVER and token in ("SKC", "CLR", "NSC", "NCD"):
        return f"Sky condition: {_SKY_COVER[token]}."
    m = re.fullmatch(r"(FEW|SCT|BKN|OVC)(\d{3})(CB|TCU)?", token)
    if m:
        cover, height, ctype = m.groups()
        feet = int(height) * 100
        text = f"{_SKY_COVER[cover].capitalize()} at {feet:,} feet"
        if ctype:
            text += f", including {_CLOUD_TYPE[ctype]}"
        return text + "."
    m = re.fullmatch(r"VV(\d{3})", token)
    if m:
        feet = int(m.group(1)) * 100
        return f"Sky is obscured; vertical visibility is {feet:,} feet."
    return None


def _decode_temp(token: str) -> str | None:
    m = re.fullmatch(r"(M)?(\d{2})/(M)?(\d{2})", token)
    if not m:
        return None
    t_neg, t_val, d_neg, d_val = m.groups()
    temp_c = -int(t_val) if t_neg else int(t_val)
    dew_c = -int(d_val) if d_neg else int(d_val)
    return (
        f"Temperature is {_c_to_f(temp_c)}°F ({temp_c}°C), "
        f"dew point {_c_to_f(dew_c)}°F ({dew_c}°C)."
    )


def _decode_altimeter(token: str) -> str | None:
    m = re.fullmatch(r"A(\d{4})", token)
    if m:
        inhg = int(m.group(1)) / 100
        return f"Barometric pressure is {inhg:.2f} inHg."
    m = re.fullmatch(r"Q(\d{4})", token)
    if m:
        return f"Barometric pressure is {int(m.group(1))} hPa."
    return None


# --- Orchestration -------------------------------------------------------

# Decoders that operate on a single token, tried in order.
_TOKEN_DECODERS = (
    _decode_time,
    _decode_wind,
    _decode_wind_variation,
    _decode_visibility_meters,  # CAVOK / 4-digit meters
    _decode_weather,
    _decode_sky,
    _decode_temp,
    _decode_altimeter,
)


def decode(record: dict) -> Metar:
    """Turn an API record into a Metar with friendly, ordered sentences."""
    raw = record.get("rawOb", "").strip()
    station = record.get("icaoId", "")
    result = Metar(
        station=station,
        station_name=record.get("name"),
        raw=raw,
        observed=record.get("reportTime"),
    )

    body, _, _ = raw.partition(" RMK ")
    tokens = body.split()
    # Strip leading "METAR"/"SPECI" report-type keyword and station id.
    tokens = [t for t in tokens if t not in ("METAR", "SPECI")]
    if tokens and tokens[0] == station:
        tokens = tokens[1:]

    lines: list[str] = []
    i = 0
    while i < len(tokens):
        token = tokens[i]

        if token in ("AUTO", "COR"):
            lines.append(
                "This is an automated station report."
                if token == "AUTO"
                else "This is a corrected report."
            )
            i += 1
            continue

        # Visibility may span two tokens, e.g. "2 1/2SM".
        if re.fullmatch(r"\d+", token) and i + 1 < len(tokens) and tokens[i + 1].endswith("SM"):
            vis = _decode_visibility(f"{token} {tokens[i + 1]}")
            if vis:
                lines.append(vis)
                i += 2
                continue
        if token.endswith("SM"):
            vis = _decode_visibility(token)
            if vis:
                lines.append(vis)
                i += 1
                continue

        decoded = None
        for decoder in _TOKEN_DECODERS:
            decoded = decoder(token)
            if decoded:
                lines.append(decoded)
                break
        i += 1

    if not lines:
        lines.append("This report couldn't be decoded into plain English, but the raw text is shown below.")
    result.lines = lines
    return result


def report_for(code: str) -> Metar:
    """Top-level convenience: fetch + decode for an airport code."""
    return decode(fetch_metar(code))
