# Arctic Aurora Notifier

Real-time aurora borealis notifier that fetches KP-index data from [NOAA Space Weather Prediction Center](https://www.swpc.noaa.gov/) and shows when/where northern lights may be visible across Nordic locations.

Available as both a Python CLI and a Node.js CLI — zero external dependencies.

## Quick Start

### Python (requires 3.10+)

```bash
# Current KP index + visibility
python aurora.py current

# 3-day forecast
python aurora.py forecast

# Alert mode (exit 0 if KP >= threshold, for cron jobs)
python aurora.py alert -t 4
```

### Node.js (requires 18+)

```bash
node src/aurora.js current
node src/aurora.js forecast
node src/aurora.js forecast --hours 24
```

## Commands

| Command | Description |
|---------|-------------|
| `current` | Show current KP index and aurora visibility for tracked locations |
| `forecast` | Show upcoming KP forecast with visual bars |
| `alert` | Machine-friendly mode: exits 0 if KP ≥ threshold (Python only) |

## Tracked Locations

| Location | Latitude | Min KP for Aurora |
|----------|----------|-------------------|
| Svalbard | 78.2°N | 1 |
| Alta | 69.9°N | 2 |
| Tromsø | 69.6°N | 2 |
| Bodø | 67.3°N | 3 |
| Trondheim | 63.4°N | 5 |
| Oslo | 59.9°N | 7 |

## Cron Example

Send a notification when KP reaches storm level:

```bash
# Check every 30 minutes, notify if KP >= 5
*/30 * * * * python /path/to/aurora.py alert -t 5 -q && notify-send "Aurora alert!"
```

## Data Source

All data comes from NOAA SWPC's free public API — no API key needed:
- Current KP: `services.swpc.noaa.gov/products/noaa-planetary-k-index.json`
- Forecast: `services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json`
