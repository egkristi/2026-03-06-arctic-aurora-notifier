#!/usr/bin/env python3
"""Arctic Aurora Notifier

Fetches real-time aurora / KP-index data from NOAA Space Weather Prediction
Center and alerts when conditions are favorable for northern lights viewing
at high-latitude locations.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from urllib.request import urlopen, Request
from urllib.error import URLError

# NOAA SWPC public endpoints (no API key required)
KP_FORECAST_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
KP_CURRENT_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"

# Approximate KP thresholds for aurora visibility at different latitudes
LOCATIONS = {
    "Svalbard":  {"lat": 78.2, "min_kp": 1},
    "Tromsø":    {"lat": 69.6, "min_kp": 2},
    "Alta":      {"lat": 69.9, "min_kp": 2},
    "Bodø":      {"lat": 67.3, "min_kp": 3},
    "Trondheim": {"lat": 63.4, "min_kp": 5},
    "Oslo":      {"lat": 59.9, "min_kp": 7},
}

KP_LABELS = {
    0: "Quiet",
    1: "Quiet",
    2: "Unsettled",
    3: "Unsettled",
    4: "Active",
    5: "Minor storm",
    6: "Moderate storm",
    7: "Strong storm",
    8: "Severe storm",
    9: "Extreme storm",
}


def fetch_json(url: str) -> list:
    """Fetch JSON from a URL."""
    req = Request(url, headers={"User-Agent": "arctic-aurora-notifier/1.0"})
    try:
        with urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())
    except URLError as exc:
        print(f"Error fetching {url}: {exc}", file=sys.stderr)
        sys.exit(1)


def get_current_kp() -> list[dict]:
    """Fetch current KP index observations from NOAA."""
    raw = fetch_json(KP_CURRENT_URL)
    results = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            kp = float(entry.get("Kp", entry.get("kp", 0)))
        except (ValueError, TypeError):
            continue
        results.append({
            "time": entry.get("time_tag", ""),
            "kp": kp,
        })
    return results


def get_forecast_kp() -> list[dict]:
    """Fetch KP forecast from NOAA."""
    raw = fetch_json(KP_FORECAST_URL)
    results = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            kp = float(entry.get("kp", entry.get("Kp", 0)))
        except (ValueError, TypeError):
            continue
        results.append({
            "time": entry.get("time_tag", ""),
            "kp": kp,
        })
    return results


def kp_bar(kp: float, width: int = 20) -> str:
    """Create a simple text bar for a KP value (0-9 scale)."""
    filled = int(round(kp / 9 * width))
    return "█" * filled + "░" * (width - filled)


def check_visibility(kp: float) -> list[str]:
    """Return locations where aurora may be visible at the given KP."""
    return [name for name, info in LOCATIONS.items() if kp >= info["min_kp"]]


def cmd_current(args):
    """Show current KP index."""
    data = get_current_kp()
    if not data:
        print("No current KP data available.")
        return

    latest = data[-1]
    kp = latest["kp"]
    label = KP_LABELS.get(int(kp), "Unknown")
    visible = check_visibility(kp)

    print(f"\n  ⚡ Current KP Index: {kp:.1f}  ({label})")
    print(f"  {kp_bar(kp)}")
    print(f"  Time: {latest['time']}")

    if visible:
        print(f"\n  🌌 Aurora may be visible at:")
        for loc in visible:
            print(f"     • {loc} (lat {LOCATIONS[loc]['lat']}°N, needs KP ≥ {LOCATIONS[loc]['min_kp']})")
    else:
        print(f"\n  😴 KP too low for aurora at tracked locations.")

    print()


def cmd_forecast(args):
    """Show KP forecast."""
    data = get_forecast_kp()
    if not data:
        print("No forecast data available.")
        return

    # Filter to future entries if possible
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

    print(f"\n  📡 KP Index Forecast (next {len(display)} periods)")
    print(f"  {'Time':<22} {'KP':>4}  {'Level':<16} {'Bar'}")
    print(f"  {'─' * 22} {'─' * 4}  {'─' * 16} {'─' * 20}")

    peak_kp = 0
    for entry in display:
        kp = entry["kp"]
        label = KP_LABELS.get(int(kp), "Unknown")
        marker = " 🔴" if kp >= 5 else ""
        print(f"  {entry['time']:<22} {kp:4.1f}  {label:<16} {kp_bar(kp, 15)}{marker}")
        if kp > peak_kp:
            peak_kp = kp

    visible = check_visibility(peak_kp)
    print(f"\n  Peak forecast: KP {peak_kp:.1f}")
    if visible:
        print(f"  🌌 At peak, aurora visible at: {', '.join(visible)}")
    print()


def cmd_alert(args):
    """Check if KP exceeds threshold and exit with appropriate code."""
    data = get_current_kp()
    if not data:
        print("No data available.", file=sys.stderr)
        sys.exit(2)

    latest = data[-1]
    kp = latest["kp"]

    if kp >= args.threshold:
        visible = check_visibility(kp)
        print(f"ALERT: KP {kp:.1f} >= {args.threshold} — {KP_LABELS.get(int(kp), 'Unknown')}")
        if visible:
            print(f"Aurora visible at: {', '.join(visible)}")
        sys.exit(0)
    else:
        if not args.quiet:
            print(f"OK: KP {kp:.1f} < {args.threshold}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        prog="aurora",
        description="Arctic Aurora Notifier — real-time KP index from NOAA SWPC",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("current", help="Show current KP index and aurora visibility")

    fc = sub.add_parser("forecast", help="Show KP forecast")
    fc.add_argument("-n", "--hours", type=int, default=12,
                    help="Forecast periods to show (default: 12)")

    al = sub.add_parser("alert", help="Exit 0 if KP >= threshold, 1 otherwise (for cron/scripts)")
    al.add_argument("-t", "--threshold", type=float, default=4.0,
                    help="KP threshold (default: 4.0)")
    al.add_argument("-q", "--quiet", action="store_true",
                    help="Suppress output when below threshold")

    args = parser.parse_args()

    if args.command == "current":
        cmd_current(args)
    elif args.command == "forecast":
        cmd_forecast(args)
    elif args.command == "alert":
        cmd_alert(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
