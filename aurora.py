#!/usr/bin/env python3
"""Arctic Aurora Notifier v2.0

Multi-source aurora borealis monitoring tool. Fetches real-time data from:
  - NOAA SWPC KP Index (current + 3-day forecast)
  - NOAA DSCOVR Solar Wind (Bz magnetic field, speed, density)
  - NOAA OVATION Aurora Model (probability at specific coordinates)
  - MET Norway Locationforecast (cloud cover for viewing conditions)

Provides composite aurora scoring, continuous watch mode, and webhook alerts.
Zero external dependencies — Python 3.10+ stdlib only.
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from urllib.request import urlopen, Request
from urllib.error import URLError

__version__ = "2.0.0"

# ── NOAA SWPC endpoints (no API key required) ──────────────────────────────
KP_CURRENT_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
KP_FORECAST_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
SOLAR_WIND_MAG_URL = "https://services.swpc.noaa.gov/products/solar-wind/mag-2-hour.json"
SOLAR_WIND_PLASMA_URL = "https://services.swpc.noaa.gov/products/solar-wind/plasma-2-hour.json"
OVATION_URL = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"

# ── MET Norway endpoint (free, requires User-Agent) ────────────────────────
MET_FORECAST_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"

USER_AGENT = "arctic-aurora-notifier/2.0 github.com/egkristi/arctic-aurora-notifier"

# ── Locations database ──────────────────────────────────────────────────────
LOCATIONS = {
    # Norway
    "Svalbard":    {"lat": 78.2, "lon": 15.6,   "min_kp": 1, "country": "NO"},
    "Tromsø":      {"lat": 69.6, "lon": 19.0,   "min_kp": 2, "country": "NO"},
    "Alta":        {"lat": 69.9, "lon": 23.3,   "min_kp": 2, "country": "NO"},
    "Lofoten":     {"lat": 68.2, "lon": 14.6,   "min_kp": 2, "country": "NO"},
    "Bodø":        {"lat": 67.3, "lon": 14.4,   "min_kp": 3, "country": "NO"},
    "Trondheim":   {"lat": 63.4, "lon": 10.4,   "min_kp": 5, "country": "NO"},
    "Bergen":      {"lat": 60.4, "lon": 5.3,    "min_kp": 6, "country": "NO"},
    "Oslo":        {"lat": 59.9, "lon": 10.7,   "min_kp": 7, "country": "NO"},
    # Sweden
    "Abisko":      {"lat": 68.3, "lon": 18.8,   "min_kp": 2, "country": "SE"},
    "Kiruna":      {"lat": 67.9, "lon": 20.2,   "min_kp": 2, "country": "SE"},
    # Finland
    "Sodankylä":   {"lat": 67.4, "lon": 26.6,   "min_kp": 2, "country": "FI"},
    "Rovaniemi":   {"lat": 66.5, "lon": 25.7,   "min_kp": 3, "country": "FI"},
    # Iceland
    "Reykjavik":   {"lat": 64.1, "lon": -21.9,  "min_kp": 3, "country": "IS"},
    # Scotland
    "Inverness":   {"lat": 57.5, "lon": -4.2,   "min_kp": 7, "country": "GB"},
    # Canada
    "Yellowknife": {"lat": 62.5, "lon": -114.4, "min_kp": 3, "country": "CA"},
    "Whitehorse":  {"lat": 60.7, "lon": -135.0, "min_kp": 4, "country": "CA"},
    # Alaska
    "Fairbanks":   {"lat": 64.8, "lon": -147.7, "min_kp": 3, "country": "US"},
}

KP_LABELS = {
    0: "Quiet",        1: "Quiet",
    2: "Unsettled",    3: "Unsettled",
    4: "Active",       5: "Minor storm",
    6: "Moderate storm", 7: "Strong storm",
    8: "Severe storm",  9: "Extreme storm",
}

SCORE_LABELS = [
    (0,  "None"),
    (15, "Low"),
    (30, "Moderate"),
    (50, "High"),
    (70, "Very high"),
    (85, "Extreme"),
]


def score_label(score: float) -> str:
    label = "None"
    for threshold, name in SCORE_LABELS:
        if score >= threshold:
            label = name
    return label


# ── HTTP helper ─────────────────────────────────────────────────────────────

def fetch_json(url: str, timeout: int = 15):
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def fetch_json_safe(url: str, timeout: int = 15, default=None):
    try:
        return fetch_json(url, timeout)
    except (URLError, OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"  ⚠ Could not fetch {url.split('/')[-1]}: {exc}", file=sys.stderr)
        return default


# ── Data source: KP Index ───────────────────────────────────────────────────

def get_current_kp() -> list[dict]:
    raw = fetch_json_safe(KP_CURRENT_URL, default=[])
    results = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            kp = float(entry.get("Kp", entry.get("kp", 0)))
        except (ValueError, TypeError):
            continue
        results.append({"time": entry.get("time_tag", ""), "kp": kp})
    return results


def get_forecast_kp() -> list[dict]:
    raw = fetch_json_safe(KP_FORECAST_URL, default=[])
    results = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            kp = float(entry.get("kp", entry.get("Kp", 0)))
        except (ValueError, TypeError):
            continue
        results.append({"time": entry.get("time_tag", ""), "kp": kp})
    return results


# ── Data source: DSCOVR Solar Wind ──────────────────────────────────────────

def get_solar_wind() -> dict | None:
    """Fetch latest solar wind data from DSCOVR (Bz, speed, density)."""
    mag = fetch_json_safe(SOLAR_WIND_MAG_URL, default=None)
    plasma = fetch_json_safe(SOLAR_WIND_PLASMA_URL, default=None)

    result = {"bz": None, "bt": None, "speed": None, "density": None, "time": None}

    if mag and len(mag) > 1:
        # Average last 5 valid readings for stability
        bz_vals, bt_vals = [], []
        latest_time = None
        for row in mag[-6:]:
            if isinstance(row, list) and len(row) >= 7:
                try:
                    bz = float(row[3])
                    bt = float(row[6])
                    bz_vals.append(bz)
                    bt_vals.append(bt)
                    latest_time = row[0]
                except (ValueError, TypeError, IndexError):
                    continue
        if bz_vals:
            result["bz"] = sum(bz_vals) / len(bz_vals)
            result["bt"] = sum(bt_vals) / len(bt_vals)
            result["time"] = latest_time

    if plasma and len(plasma) > 1:
        speed_vals, density_vals = [], []
        for row in plasma[-6:]:
            if isinstance(row, list) and len(row) >= 3:
                try:
                    d = float(row[1]) if row[1] is not None else None
                    s = float(row[2]) if row[2] is not None else None
                    if d is not None:
                        density_vals.append(d)
                    if s is not None:
                        speed_vals.append(s)
                except (ValueError, TypeError, IndexError):
                    continue
        if speed_vals:
            result["speed"] = sum(speed_vals) / len(speed_vals)
        if density_vals:
            result["density"] = sum(density_vals) / len(density_vals)

    if result["bz"] is None and result["speed"] is None:
        return None
    return result


# ── Data source: OVATION Aurora Model ───────────────────────────────────────

def get_ovation_probability(lat: float, lon: float) -> dict | None:
    """Fetch OVATION aurora probability at given coordinates.

    OVATION provides a 1-degree grid: [longitude(0-359), latitude(-90..90), aurora_value].
    """
    data = fetch_json_safe(OVATION_URL, timeout=20, default=None)
    if not data or "coordinates" not in data:
        return None

    # Normalize longitude to 0-359 range
    target_lon = lon % 360
    target_lat = lat

    # Find nearest grid point
    best_dist = float("inf")
    best_val = 0
    for coord in data["coordinates"]:
        if not isinstance(coord, list) or len(coord) < 3:
            continue
        c_lon, c_lat, c_val = coord[0], coord[1], coord[2]
        # Simple distance (weighted since longitude degrees are shorter at high latitudes)
        d = abs(c_lat - target_lat) + abs(c_lon - target_lon) * 0.5
        if d < best_dist:
            best_dist = d
            best_val = c_val

    return {
        "probability": best_val,
        "observation_time": data.get("Observation Time", ""),
        "forecast_time": data.get("Forecast Time", ""),
    }


# ── Data source: MET Norway Cloud Cover ─────────────────────────────────────

def get_cloud_cover(lat: float, lon: float) -> dict | None:
    """Fetch current cloud cover from MET Norway Locationforecast API."""
    url = f"{MET_FORECAST_URL}?lat={lat:.2f}&lon={lon:.2f}"
    data = fetch_json_safe(url, timeout=10, default=None)
    if not data:
        return None

    try:
        ts = data["properties"]["timeseries"][0]
        details = ts["data"]["instant"]["details"]
        return {
            "cloud_fraction": details.get("cloud_area_fraction", None),
            "time": ts.get("time", ""),
        }
    except (KeyError, IndexError, TypeError):
        return None


# ── Scoring engine ──────────────────────────────────────────────────────────

def compute_aurora_score(kp: float, solar_wind: dict | None = None,
                         ovation_prob: float | None = None) -> dict:
    """Compute composite aurora score (0-100) from multiple data sources.

    Weights: KP 30%, Bz 25%, Solar wind speed 15%, OVATION 30%
    """
    # KP contribution (0-100)
    kp_score = min(kp / 9.0 * 100, 100)

    # Solar wind Bz contribution (negative Bz = good for aurora)
    bz_score = 0
    speed_score = 0
    if solar_wind:
        bz = solar_wind.get("bz")
        if bz is not None:
            # Bz < 0 is good; -10 nT is very strong; -20 nT is extreme
            bz_score = min(max(-bz, 0) / 15.0 * 100, 100)

        speed = solar_wind.get("speed")
        if speed is not None:
            # 400 km/s = baseline; 600+ = elevated; 800+ = extreme
            speed_score = min(max(speed - 350, 0) / 450.0 * 100, 100)

    # OVATION model contribution
    ovation_score = 0
    if ovation_prob is not None:
        # OVATION values range ~0-20+ (higher = more aurora)
        ovation_score = min(ovation_prob / 15.0 * 100, 100)

    # Weighted composite
    has_solar = solar_wind is not None and solar_wind.get("bz") is not None
    has_ovation = ovation_prob is not None

    if has_solar and has_ovation:
        composite = (kp_score * 0.30 + bz_score * 0.25 +
                     speed_score * 0.15 + ovation_score * 0.30)
    elif has_solar:
        composite = kp_score * 0.45 + bz_score * 0.35 + speed_score * 0.20
    elif has_ovation:
        composite = kp_score * 0.50 + ovation_score * 0.50
    else:
        composite = kp_score

    return {
        "composite": round(composite, 1),
        "kp_score": round(kp_score, 1),
        "bz_score": round(bz_score, 1),
        "speed_score": round(speed_score, 1),
        "ovation_score": round(ovation_score, 1),
        "label": score_label(composite),
    }


def compute_viewing_score(aurora_score: float, cloud_fraction: float | None) -> dict:
    """Adjust aurora score for cloud cover to get actual viewing probability."""
    if cloud_fraction is not None:
        factor = 1.0 - (cloud_fraction / 100.0)
        viewing = aurora_score * factor
        sky = "Clear" if cloud_fraction < 20 else (
              "Partly cloudy" if cloud_fraction < 50 else
              "Mostly cloudy" if cloud_fraction < 80 else "Overcast")
    else:
        viewing = aurora_score
        factor = None
        sky = "Unknown"

    return {
        "viewing_score": round(viewing, 1),
        "cloud_fraction": cloud_fraction,
        "sky_condition": sky,
        "label": score_label(viewing),
    }


# ── Display helpers ─────────────────────────────────────────────────────────

def bar(value: float, max_val: float, width: int = 20) -> str:
    filled = int(round(value / max_val * width)) if max_val > 0 else 0
    filled = max(0, min(filled, width))
    return "█" * filled + "░" * (width - filled)


def score_color_indicator(score: float) -> str:
    if score >= 70:
        return "🔴"
    if score >= 50:
        return "🟠"
    if score >= 30:
        return "🟡"
    if score >= 15:
        return "🟢"
    return "⚪"


def check_visibility(kp: float) -> list[str]:
    return [name for name, info in LOCATIONS.items() if kp >= info["min_kp"]]


# ── Commands ────────────────────────────────────────────────────────────────

def cmd_current(args):
    """Show current aurora conditions from all sources."""
    # Fetch all data sources in sequence (stdlib has no async)
    kp_data = get_current_kp()
    solar_wind = get_solar_wind()

    if not kp_data:
        print("No current KP data available.", file=sys.stderr)
        sys.exit(1)

    latest = kp_data[-1]
    kp = latest["kp"]
    kp_label = KP_LABELS.get(int(kp), "Unknown")

    # Compute aurora score
    aurora = compute_aurora_score(kp, solar_wind)
    indicator = score_color_indicator(aurora["composite"])

    if args.json:
        output = {
            "time": latest["time"],
            "kp": kp,
            "kp_label": kp_label,
            "solar_wind": solar_wind,
            "aurora_score": aurora,
        }
        if args.location:
            loc = _resolve_location(args.location)
            if loc:
                ov = get_ovation_probability(loc["lat"], loc["lon"])
                cc = get_cloud_cover(loc["lat"], loc["lon"])
                output["ovation"] = ov
                output["cloud_cover"] = cc
                if ov:
                    aurora = compute_aurora_score(kp, solar_wind, ov["probability"])
                    output["aurora_score"] = aurora
                if cc and cc["cloud_fraction"] is not None:
                    viewing = compute_viewing_score(aurora["composite"], cc["cloud_fraction"])
                    output["viewing"] = viewing
        print(json.dumps(output, indent=2))
        return

    print()
    print(f"  ╔══════════════════════════════════════════════════╗")
    print(f"  ║        🌌 ARCTIC AURORA NOTIFIER v{__version__}        ║")
    print(f"  ╚══════════════════════════════════════════════════╝")
    print()
    print(f"  ⚡ KP Index:    {kp:.1f}  ({kp_label})")
    print(f"    {bar(kp, 9)}")

    if solar_wind:
        bz = solar_wind.get("bz")
        speed = solar_wind.get("speed")
        density = solar_wind.get("density")
        print()
        print(f"  🛰  Solar Wind (DSCOVR):")
        if bz is not None:
            bz_dir = "↓ south" if bz < 0 else "↑ north"
            bz_note = " (favorable!)" if bz < -5 else ""
            print(f"    Bz:      {bz:+.1f} nT  {bz_dir}{bz_note}")
        if speed is not None:
            print(f"    Speed:   {speed:.0f} km/s  {bar(speed, 800, 15)}")
        if density is not None:
            print(f"    Density: {density:.1f} p/cm³")

    print()
    print(f"  {indicator} Aurora Score: {aurora['composite']:.0f}/100  ({aurora['label']})")

    # Location-specific data
    if args.location:
        loc = _resolve_location(args.location)
        if loc:
            _print_location_details(loc, args.location, kp, solar_wind, aurora)

    # General visibility
    visible = check_visibility(kp)
    if visible and not args.location:
        print(f"\n  🌌 Aurora may be visible at:")
        for name in visible:
            info = LOCATIONS[name]
            print(f"     • {name} ({info['lat']:.1f}°N, needs KP ≥ {info['min_kp']})")

    print()


def _resolve_location(name: str) -> dict | None:
    """Find a location by name (case-insensitive, partial match)."""
    name_lower = name.lower()
    for loc_name, info in LOCATIONS.items():
        if loc_name.lower() == name_lower or loc_name.lower().startswith(name_lower):
            return {**info, "name": loc_name}
    # Try country code
    for loc_name, info in LOCATIONS.items():
        if info.get("country", "").lower() == name_lower:
            return {**info, "name": loc_name}
    print(f"  ⚠ Unknown location: {name}. Available: {', '.join(LOCATIONS.keys())}", file=sys.stderr)
    return None


def _print_location_details(loc: dict, name: str, kp: float,
                            solar_wind: dict | None, aurora: dict):
    """Print OVATION + cloud cover for a specific location."""
    print(f"\n  📍 Location: {loc['name']} ({loc['lat']:.1f}°N, {loc['lon']:.1f}°E)")

    ov = get_ovation_probability(loc["lat"], loc["lon"])
    if ov:
        print(f"    OVATION aurora probability: {ov['probability']}  {bar(ov['probability'], 20, 15)}")
        # Recompute with OVATION
        aurora = compute_aurora_score(kp, solar_wind, ov["probability"])
        indicator = score_color_indicator(aurora["composite"])
        print(f"    {indicator} Combined score: {aurora['composite']:.0f}/100  ({aurora['label']})")

    cc = get_cloud_cover(loc["lat"], loc["lon"])
    if cc and cc["cloud_fraction"] is not None:
        viewing = compute_viewing_score(aurora["composite"], cc["cloud_fraction"])
        cloud_bar = bar(cc["cloud_fraction"], 100, 15)
        print(f"    ☁ Cloud cover: {cc['cloud_fraction']:.0f}%  {cloud_bar}  ({viewing['sky_condition']})")
        v_indicator = score_color_indicator(viewing["viewing_score"])
        print(f"    {v_indicator} Viewing score: {viewing['viewing_score']:.0f}/100  ({viewing['label']})")


def cmd_forecast(args):
    """Show KP forecast."""
    data = get_forecast_kp()
    if not data:
        print("No forecast data available.", file=sys.stderr)
        sys.exit(1)

    now = datetime.now(timezone.utc)
    future = []
    for entry in data:
        try:
            ts = datetime.fromisoformat(entry["time"].replace("Z", "+00:00"))
            if ts >= now:
                future.append(entry)
        except (ValueError, TypeError):
            future.append(entry)

    display = future[:args.hours] if future else data[-args.hours:]

    if args.json:
        print(json.dumps({"forecast": display}, indent=2))
        return

    print(f"\n  📡 KP Index Forecast (next {len(display)} periods)")
    print(f"  {'Time':<22} {'KP':>4}  {'Level':<16} {'Bar'}")
    print(f"  {'─' * 22} {'─' * 4}  {'─' * 16} {'─' * 20}")

    peak_kp = 0
    for entry in display:
        kp = entry["kp"]
        label = KP_LABELS.get(int(kp), "Unknown")
        marker = " 🔴" if kp >= 5 else ""
        print(f"  {entry['time']:<22} {kp:4.1f}  {label:<16} {bar(kp, 9, 15)}{marker}")
        peak_kp = max(peak_kp, kp)

    visible = check_visibility(peak_kp)
    print(f"\n  Peak forecast: KP {peak_kp:.1f}")
    if visible:
        print(f"  🌌 At peak, aurora visible at: {', '.join(visible)}")
    print()


def cmd_report(args):
    """Full aurora report for a specific location."""
    loc = _resolve_location(args.location)
    if not loc:
        sys.exit(1)

    kp_data = get_current_kp()
    solar_wind = get_solar_wind()
    ov = get_ovation_probability(loc["lat"], loc["lon"])
    cc = get_cloud_cover(loc["lat"], loc["lon"])
    forecast = get_forecast_kp()

    kp = kp_data[-1]["kp"] if kp_data else 0
    ov_prob = ov["probability"] if ov else None
    aurora = compute_aurora_score(kp, solar_wind, ov_prob)
    cloud_frac = cc["cloud_fraction"] if cc else None
    viewing = compute_viewing_score(aurora["composite"], cloud_frac)

    if args.json:
        output = {
            "location": loc,
            "kp": {"current": kp, "label": KP_LABELS.get(int(kp), "")},
            "solar_wind": solar_wind,
            "ovation": ov,
            "cloud_cover": cc,
            "aurora_score": aurora,
            "viewing": viewing,
        }
        if forecast:
            now = datetime.now(timezone.utc)
            future = []
            for e in forecast:
                try:
                    ts = datetime.fromisoformat(e["time"].replace("Z", "+00:00"))
                    if ts >= now:
                        future.append(e)
                except (ValueError, TypeError):
                    pass
            output["forecast"] = future[:12]
        print(json.dumps(output, indent=2))
        return

    kp_label = KP_LABELS.get(int(kp), "Unknown")
    print()
    print(f"  ╔══════════════════════════════════════════════════╗")
    print(f"  ║  📍 AURORA REPORT: {loc['name']:<30} ║")
    print(f"  ╚══════════════════════════════════════════════════╝")
    print(f"    Coordinates: {loc['lat']:.1f}°N, {loc['lon']:.1f}°E")
    print(f"    Min KP for aurora: {loc['min_kp']}")
    print()
    print(f"  ── Geomagnetic Activity ──────────────────────────")
    print(f"    KP Index:  {kp:.1f}  ({kp_label})")
    print(f"    {bar(kp, 9)}")

    if solar_wind:
        print()
        print(f"  ── Solar Wind (DSCOVR real-time) ─────────────────")
        bz = solar_wind.get("bz")
        if bz is not None:
            bz_dir = "↓ south (favorable)" if bz < -2 else "↑ north"
            print(f"    Bz:        {bz:+.1f} nT  {bz_dir}")
            print(f"    {bar(max(-bz, 0), 20)}")
        speed = solar_wind.get("speed")
        if speed is not None:
            print(f"    Speed:     {speed:.0f} km/s")
            print(f"    {bar(speed, 800)}")
        density = solar_wind.get("density")
        if density is not None:
            print(f"    Density:   {density:.1f} p/cm³")

    if ov:
        print()
        print(f"  ── OVATION Aurora Model ──────────────────────────")
        print(f"    Probability: {ov['probability']}  {bar(ov['probability'], 20)}")
        print(f"    Forecast:    {ov.get('forecast_time', 'N/A')}")

    if cc and cc["cloud_fraction"] is not None:
        print()
        print(f"  ── Weather (MET Norway) ──────────────────────────")
        print(f"    Cloud cover: {cc['cloud_fraction']:.0f}%  ({viewing['sky_condition']})")
        print(f"    {bar(100 - cc['cloud_fraction'], 100)}  ← clear sky")

    indicator = score_color_indicator(aurora["composite"])
    v_indicator = score_color_indicator(viewing["viewing_score"])
    print()
    print(f"  ── Composite Scores ─────────────────────────────")
    print(f"    {indicator} Aurora activity: {aurora['composite']:.0f}/100  ({aurora['label']})")
    print(f"    {v_indicator} Viewing chance:  {viewing['viewing_score']:.0f}/100  ({viewing['label']})")

    # Mini forecast
    if forecast:
        now = datetime.now(timezone.utc)
        future = [e for e in forecast
                  if _parse_time(e["time"]) and _parse_time(e["time"]) >= now][:6]
        if future:
            print()
            print(f"  ── KP Forecast ──────────────────────────────────")
            for e in future:
                flabel = KP_LABELS.get(int(e["kp"]), "")
                marker = " 🔴" if e["kp"] >= 5 else ""
                print(f"    {e['time']:<22} KP {e['kp']:.1f}  {flabel}{marker}")

    print()


def _parse_time(time_str: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(time_str.replace("Z", "+00:00"))
        # Ensure timezone-aware
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None


def cmd_alert(args):
    """Check conditions and exit with code for scripting."""
    kp_data = get_current_kp()
    if not kp_data:
        print("No data available.", file=sys.stderr)
        sys.exit(2)

    latest = kp_data[-1]
    kp = latest["kp"]

    # If location specified, use composite score
    if args.location:
        loc = _resolve_location(args.location)
        if not loc:
            sys.exit(2)
        solar_wind = get_solar_wind()
        ov = get_ovation_probability(loc["lat"], loc["lon"])
        ov_prob = ov["probability"] if ov else None
        aurora = compute_aurora_score(kp, solar_wind, ov_prob)
        score = aurora["composite"]

        if score >= args.threshold:
            msg = f"ALERT: Aurora score {score:.0f} >= {args.threshold} at {loc['name']} ({aurora['label']})"
            if not args.quiet:
                print(msg)
            if args.json:
                print(json.dumps({"alert": True, "location": loc["name"],
                                  "score": score, "kp": kp, "aurora": aurora}))
            if args.webhook:
                _send_webhook(args.webhook, {
                    "alert": True, "location": loc["name"],
                    "score": score, "kp": kp, "aurora": aurora,
                })
            sys.exit(0)
        else:
            if not args.quiet:
                print(f"OK: Aurora score {score:.0f} < {args.threshold} at {loc['name']}")
            sys.exit(1)

    # Simple KP-based alert
    if kp >= args.threshold:
        visible = check_visibility(kp)
        msg = f"ALERT: KP {kp:.1f} >= {args.threshold} — {KP_LABELS.get(int(kp), 'Unknown')}"
        if not args.quiet:
            print(msg)
            if visible:
                print(f"Aurora visible at: {', '.join(visible)}")
        if args.json:
            print(json.dumps({"alert": True, "kp": kp, "visible": visible}))
        if args.webhook:
            _send_webhook(args.webhook, {"alert": True, "kp": kp, "visible": visible})
        sys.exit(0)
    else:
        if not args.quiet:
            print(f"OK: KP {kp:.1f} < {args.threshold}")
        sys.exit(1)


def cmd_watch(args):
    """Continuous monitoring with alerts."""
    loc = None
    if args.location:
        loc = _resolve_location(args.location)
        if not loc:
            sys.exit(1)

    interval = args.interval * 60  # minutes to seconds
    last_score = 0
    alert_sent = False

    print(f"\n  👁  Watch mode — checking every {args.interval} min", end="")
    if loc:
        print(f" for {loc['name']}", end="")
    print(f" (threshold: {args.threshold})")
    print(f"  Press Ctrl+C to stop.\n")

    try:
        while True:
            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            kp_data = get_current_kp()
            if not kp_data:
                print(f"  [{now_str}] No KP data available.")
                time.sleep(interval)
                continue

            kp = kp_data[-1]["kp"]
            solar_wind = get_solar_wind()

            ov_prob = None
            cloud_frac = None
            if loc:
                ov = get_ovation_probability(loc["lat"], loc["lon"])
                ov_prob = ov["probability"] if ov else None
                cc = get_cloud_cover(loc["lat"], loc["lon"])
                cloud_frac = cc["cloud_fraction"] if cc else None

            aurora = compute_aurora_score(kp, solar_wind, ov_prob)
            viewing = compute_viewing_score(aurora["composite"], cloud_frac)
            score = viewing["viewing_score"] if loc else aurora["composite"]
            indicator = score_color_indicator(score)

            bz_str = ""
            if solar_wind and solar_wind.get("bz") is not None:
                bz_str = f"  Bz: {solar_wind['bz']:+.1f}"

            cloud_str = ""
            if cloud_frac is not None:
                cloud_str = f"  ☁ {cloud_frac:.0f}%"

            print(f"  [{now_str}] {indicator} KP {kp:.1f}{bz_str}  Score: {score:.0f}/100 ({score_label(score)}){cloud_str}")

            # Check alert threshold
            if score >= args.threshold and not alert_sent:
                alert_sent = True
                print(f"  🚨 ALERT: Score {score:.0f} reached threshold {args.threshold}!")
                if args.webhook:
                    payload = {
                        "alert": True, "score": score, "kp": kp,
                        "aurora": aurora, "viewing": viewing,
                    }
                    if loc:
                        payload["location"] = loc["name"]
                    _send_webhook(args.webhook, payload)
            elif score < args.threshold * 0.8:
                alert_sent = False  # Reset when score drops significantly

            last_score = score
            time.sleep(interval)

    except KeyboardInterrupt:
        print(f"\n  Watch stopped.")


def cmd_locations(args):
    """List all tracked locations."""
    if args.json:
        print(json.dumps(LOCATIONS, indent=2))
        return

    print(f"\n  📍 Tracked Locations ({len(LOCATIONS)} total)")
    print(f"  {'Location':<14} {'Lat':>6} {'Lon':>7} {'Min KP':>6}  {'Country'}")
    print(f"  {'─' * 14} {'─' * 6} {'─' * 7} {'─' * 6}  {'─' * 7}")

    # Sort by latitude (north to south)
    sorted_locs = sorted(LOCATIONS.items(), key=lambda x: -x[1]["lat"])
    for name, info in sorted_locs:
        print(f"  {name:<14} {info['lat']:6.1f} {info['lon']:7.1f} {info['min_kp']:>6}  {info.get('country', '')}")
    print()


# ── Webhook support ─────────────────────────────────────────────────────────

def _send_webhook(url: str, payload: dict):
    """Send JSON payload to a webhook URL via POST."""
    data = json.dumps(payload).encode("utf-8")
    req = Request(url, data=data, headers={
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    })
    try:
        with urlopen(req, timeout=10) as resp:
            if resp.status < 300:
                print(f"  ✓ Webhook sent to {url}")
            else:
                print(f"  ⚠ Webhook returned HTTP {resp.status}", file=sys.stderr)
    except (URLError, OSError) as exc:
        print(f"  ⚠ Webhook failed: {exc}", file=sys.stderr)


# ── CLI ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="aurora",
        description="Arctic Aurora Notifier v2.0 — multi-source aurora monitoring",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Data sources:
  • NOAA SWPC KP Index (current + forecast)
  • NOAA DSCOVR Solar Wind (Bz, speed, density)
  • NOAA OVATION Aurora Model (coordinate-level probability)
  • MET Norway Locationforecast (cloud cover)

Examples:
  aurora current                      Show current conditions
  aurora current -l Tromsø            Include local weather + OVATION
  aurora report Tromsø                Full report for Tromsø
  aurora forecast -n 24               24-period forecast
  aurora alert -t 40 -l Tromsø       Alert if aurora score >= 40
  aurora watch -l Tromsø -i 5        Watch every 5 min
  aurora watch -l Alta --webhook URL  Watch with webhook alerts
  aurora locations                    List all tracked locations
""",
    )
    parser.add_argument("--json", action="store_true", help="Output JSON")
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command")

    # current
    cur = sub.add_parser("current", help="Show current aurora conditions")
    cur.add_argument("-l", "--location", help="Location for OVATION + cloud cover")

    # forecast
    fc = sub.add_parser("forecast", help="Show KP forecast")
    fc.add_argument("-n", "--hours", type=int, default=12, help="Periods to show (default: 12)")

    # report
    rep = sub.add_parser("report", help="Full aurora report for a location")
    rep.add_argument("location", help="Location name (e.g., Tromsø, Fairbanks)")

    # alert
    al = sub.add_parser("alert", help="Check conditions for scripting (exit 0 = alert)")
    al.add_argument("-t", "--threshold", type=float, default=4.0,
                    help="Threshold: KP value (no -l) or aurora score 0-100 (with -l)")
    al.add_argument("-q", "--quiet", action="store_true")
    al.add_argument("-l", "--location", help="Use composite score for location")
    al.add_argument("--webhook", help="POST alert to this URL")

    # watch
    wa = sub.add_parser("watch", help="Continuous monitoring with alerts")
    wa.add_argument("-l", "--location", help="Location to monitor")
    wa.add_argument("-i", "--interval", type=int, default=10, help="Check interval in minutes (default: 10)")
    wa.add_argument("-t", "--threshold", type=float, default=40.0,
                    help="Alert threshold: aurora score 0-100 (default: 40)")
    wa.add_argument("--webhook", help="POST alerts to this URL")

    # locations
    sub.add_parser("locations", help="List all tracked locations")

    args = parser.parse_args()

    commands = {
        "current": cmd_current,
        "forecast": cmd_forecast,
        "report": cmd_report,
        "alert": cmd_alert,
        "watch": cmd_watch,
        "locations": cmd_locations,
    }

    handler = commands.get(args.command)
    if handler:
        handler(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
