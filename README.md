# METAR Reader

A small Flask web app that turns cryptic aviation weather reports (METARs) into
plain English. Type an airport code, get a friendly weather report.

> Example: `METAR KSFO 150656Z 31009KT 10SM FEW007 15/13 A2999` becomes
> "Wind is from the northwest at 10 mph. Visibility is 10 statute miles.
> A few clouds at 700 feet. Temperature is 59°F (15°C)…"

## How it works

- Raw METARs are fetched from the free
  [NOAA Aviation Weather Center API](https://aviationweather.gov/data/api/)
  (`aviationweather.gov/api/data/metar`).
- `metar.py` parses each METAR group (wind, visibility, sky cover, weather
  phenomena, temperature/dew point, pressure) and renders it as a sentence.
- `app.py` is a single-page Flask app with a search form and results.

## Running locally

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000 and try a code like `KSFO`, `EGLL`, or `RJTT`.

## Airport codes

Use 4-letter ICAO codes. Most US airports start with **K** (KSFO, KJFK, KORD);
elsewhere the first letter(s) denote the region (EGLL = London Heathrow,
RJTT = Tokyo Haneda, CYYZ = Toronto).

## Project layout

```
app.py              Flask routes
metar.py            Fetch + decode logic (no Flask dependency)
templates/index.html  Page markup
static/style.css    Styling
requirements.txt    Flask, requests
```
