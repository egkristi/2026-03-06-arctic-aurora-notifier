# Arctic Aurora Notifier

Multi-source aurora borealis monitoring tool that fuses real-time data from four space weather and meteorology APIs to provide accurate aurora viewing predictions for high-latitude locations worldwide.

Available as both a Python CLI and a Node.js CLI — **zero external dependencies**.

## Data Sources

| Source | Data | API |
|--------|------|-----|
| **NOAA SWPC** | KP index (current + 3-day forecast) | `services.swpc.noaa.gov` |
| **NOAA DSCOVR** | Solar wind Bz, speed, density | `services.swpc.noaa.gov/products/solar-wind/` |
| **NOAA OVATION** | Aurora probability at coordinates | `services.swpc.noaa.gov/json/ovation_aurora_latest.json` |
| **MET Norway** | Cloud cover for viewing conditions | `api.met.no/weatherapi/locationforecast/` |

All APIs are free and require no API keys.

## Quick Start

### Python (requires 3.10+)

```bash
# Current aurora conditions (KP + solar wind)
python aurora.py current

# Full report for a specific location (all 4 data sources)
python aurora.py report Tromsø

# Current with location-specific data
python aurora.py current -l Alta

# KP forecast
python aurora.py forecast -n 24

# Alert mode for cron/scripts (exit 0 if conditions met)
python aurora.py alert -t 5
python aurora.py alert -t 40 -l Tromsø    # composite score threshold

# Continuous monitoring with webhook alerts
python aurora.py watch -l Tromsø -i 5 --webhook https://hooks.example.com/aurora

# List all locations
python aurora.py locations

# JSON output (for integration)
python aurora.py current --json
python aurora.py report Tromsø --json
```

### Node.js (requires 18+)

```bash
node src/aurora.js current
node src/aurora.js current -l Tromsø
node src/aurora.js report Fairbanks
node src/aurora.js forecast --hours 24
node src/aurora.js locations
node src/aurora.js current --json
```

### Install as CLI tool

```bash
# Python
pip install -e .
aurora current

# Node.js
npm link
aurora-node current
```

## Commands

| Command | Description |
|---------|-------------|
| `current` | Show current KP index, solar wind data, and aurora score |
| `current -l <location>` | Add OVATION probability and cloud cover for location |
| `forecast` | Show upcoming KP forecast with visual bars |
| `report <location>` | Full multi-source report for a location |
| `alert` | Machine-friendly: exits 0 if conditions meet threshold |
| `watch` | Continuous monitoring with configurable interval and webhook alerts |
| `locations` | List all 17 tracked locations |

## Aurora Scoring

The tool computes a **composite aurora score (0–100)** by weighting multiple data sources:

| Factor | Weight | Source |
|--------|--------|--------|
| KP index | 30% | NOAA SWPC |
| Bz magnetic field | 25% | DSCOVR (negative Bz = favorable) |
| Solar wind speed | 15% | DSCOVR (>500 km/s = elevated) |
| OVATION model | 30% | NOAA OVATION aurora probability |

The **viewing score** further adjusts for cloud cover from MET Norway:

```
viewing_score = aurora_score × (1 - cloud_fraction)
```

Score categories: None (0–14), Low (15–29), Moderate (30–49), High (50–69), Very High (70–84), Extreme (85–100)

## Tracked Locations

| Location | Lat | Lon | Min KP | Country |
|----------|-----|-----|--------|---------|
| Svalbard | 78.2°N | 15.6°E | 1 | 🇳🇴 |
| Alta | 69.9°N | 23.3°E | 2 | 🇳🇴 |
| Tromsø | 69.6°N | 19.0°E | 2 | 🇳🇴 |
| Abisko | 68.3°N | 18.8°E | 2 | 🇸🇪 |
| Lofoten | 68.2°N | 14.6°E | 2 | 🇳🇴 |
| Kiruna | 67.9°N | 20.2°E | 2 | 🇸🇪 |
| Sodankylä | 67.4°N | 26.6°E | 2 | 🇫🇮 |
| Bodø | 67.3°N | 14.4°E | 3 | 🇳🇴 |
| Rovaniemi | 66.5°N | 25.7°E | 3 | 🇫🇮 |
| Fairbanks | 64.8°N | 147.7°W | 3 | 🇺🇸 |
| Reykjavik | 64.1°N | 21.9°W | 3 | 🇮🇸 |
| Trondheim | 63.4°N | 10.4°E | 5 | 🇳🇴 |
| Yellowknife | 62.5°N | 114.4°W | 3 | 🇨🇦 |
| Whitehorse | 60.7°N | 135.0°W | 4 | 🇨🇦 |
| Bergen | 60.4°N | 5.3°E | 6 | 🇳🇴 |
| Oslo | 59.9°N | 10.7°E | 7 | 🇳🇴 |
| Inverness | 57.5°N | 4.2°W | 7 | 🇬🇧 |

## Automation Examples

### Cron job with alert

```bash
# Check every 30 min, notify if composite score >= 50 for Tromsø
*/30 * * * * python aurora.py alert -t 50 -l Tromsø -q && notify-send "Aurora alert! 🌌"
```

### Webhook integration (Slack, Discord, etc.)

```bash
# Watch mode sends POST with JSON payload when threshold is met
python aurora.py watch -l Tromsø -i 5 -t 40 --webhook https://hooks.slack.com/services/...
```

Webhook payload:
```json
{
  "alert": true,
  "score": 52.3,
  "kp": 4.0,
  "location": "Tromsø",
  "aurora": { "composite": 52.3, "label": "High" },
  "viewing": { "viewingScore": 41.8, "sky": "Partly cloudy", "label": "High" }
}
```

### JSON piping

```bash
# Pipe to jq for custom processing
python aurora.py current --json | jq '.aurora_score.composite'
python aurora.py report Tromsø --json | jq '{score: .aurora_score.composite, clouds: .cloud_cover.cloud_fraction}'
```
