#!/usr/bin/env node

/**
 * Arctic Aurora Notifier v2.0 (Node.js)
 *
 * Multi-source aurora monitoring tool. Fetches real-time data from:
 *   - NOAA SWPC KP Index (current + forecast)
 *   - NOAA DSCOVR Solar Wind (Bz, speed, density)
 *   - NOAA OVATION Aurora Model (probability at coordinates)
 *   - MET Norway Locationforecast (cloud cover)
 *
 * Zero external dependencies — Node.js 18+ native fetch only.
 */

const VERSION = "2.0.0";

// ── API endpoints ──────────────────────────────────────────────────────────
const KP_CURRENT_URL =
  "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json";
const KP_FORECAST_URL =
  "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json";
const SOLAR_WIND_MAG_URL =
  "https://services.swpc.noaa.gov/products/solar-wind/mag-2-hour.json";
const SOLAR_WIND_PLASMA_URL =
  "https://services.swpc.noaa.gov/products/solar-wind/plasma-2-hour.json";
const OVATION_URL =
  "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json";
const MET_FORECAST_URL =
  "https://api.met.no/weatherapi/locationforecast/2.0/compact";

const USER_AGENT =
  "arctic-aurora-notifier/2.0 github.com/egkristi/arctic-aurora-notifier";

// ── Locations ──────────────────────────────────────────────────────────────
const LOCATIONS = {
  Svalbard:    { lat: 78.2, lon: 15.6,   minKp: 1, country: "NO" },
  "Tromsø":    { lat: 69.6, lon: 19.0,   minKp: 2, country: "NO" },
  Alta:        { lat: 69.9, lon: 23.3,   minKp: 2, country: "NO" },
  Lofoten:     { lat: 68.2, lon: 14.6,   minKp: 2, country: "NO" },
  "Bodø":      { lat: 67.3, lon: 14.4,   minKp: 3, country: "NO" },
  Trondheim:   { lat: 63.4, lon: 10.4,   minKp: 5, country: "NO" },
  Bergen:      { lat: 60.4, lon: 5.3,    minKp: 6, country: "NO" },
  Oslo:        { lat: 59.9, lon: 10.7,   minKp: 7, country: "NO" },
  Abisko:      { lat: 68.3, lon: 18.8,   minKp: 2, country: "SE" },
  Kiruna:      { lat: 67.9, lon: 20.2,   minKp: 2, country: "SE" },
  "Sodankylä": { lat: 67.4, lon: 26.6,   minKp: 2, country: "FI" },
  Rovaniemi:   { lat: 66.5, lon: 25.7,   minKp: 3, country: "FI" },
  Reykjavik:   { lat: 64.1, lon: -21.9,  minKp: 3, country: "IS" },
  Inverness:   { lat: 57.5, lon: -4.2,   minKp: 7, country: "GB" },
  Yellowknife: { lat: 62.5, lon: -114.4, minKp: 3, country: "CA" },
  Whitehorse:  { lat: 60.7, lon: -135.0, minKp: 4, country: "CA" },
  Fairbanks:   { lat: 64.8, lon: -147.7, minKp: 3, country: "US" },
};

const KP_LABELS = {
  0: "Quiet",       1: "Quiet",
  2: "Unsettled",   3: "Unsettled",
  4: "Active",      5: "Minor storm",
  6: "Moderate storm", 7: "Strong storm",
  8: "Severe storm",   9: "Extreme storm",
};

// ── Helpers ────────────────────────────────────────────────────────────────

async function fetchJSON(url) {
  const resp = await fetch(url, {
    headers: { "User-Agent": USER_AGENT },
    signal: AbortSignal.timeout(15000),
  });
  if (!resp.ok) throw new Error(`HTTP ${resp.status} from ${url}`);
  return resp.json();
}

async function fetchSafe(url, fallback = null) {
  try {
    return await fetchJSON(url);
  } catch (e) {
    const name = url.split("/").pop();
    process.stderr.write(`  ⚠ Could not fetch ${name}: ${e.message}\n`);
    return fallback;
  }
}

function kpBar(kp, width = 20) {
  const filled = Math.max(0, Math.min(width, Math.round((kp / 9) * width)));
  return "█".repeat(filled) + "░".repeat(width - filled);
}

function bar(val, max, width = 20) {
  const filled = max > 0 ? Math.max(0, Math.min(width, Math.round((val / max) * width))) : 0;
  return "█".repeat(filled) + "░".repeat(width - filled);
}

function scoreLabel(s) {
  if (s >= 85) return "Extreme";
  if (s >= 70) return "Very high";
  if (s >= 50) return "High";
  if (s >= 30) return "Moderate";
  if (s >= 15) return "Low";
  return "None";
}

function scoreIndicator(s) {
  if (s >= 70) return "🔴";
  if (s >= 50) return "🟠";
  if (s >= 30) return "🟡";
  if (s >= 15) return "🟢";
  return "⚪";
}

function visibleLocations(kp) {
  return Object.entries(LOCATIONS)
    .filter(([, info]) => kp >= info.minKp)
    .map(([name]) => name);
}

function resolveLocation(name) {
  const lower = name.toLowerCase();
  for (const [locName, info] of Object.entries(LOCATIONS)) {
    if (locName.toLowerCase() === lower || locName.toLowerCase().startsWith(lower))
      return { ...info, name: locName };
  }
  process.stderr.write(`  ⚠ Unknown location: ${name}. Available: ${Object.keys(LOCATIONS).join(", ")}\n`);
  return null;
}

// ── Data sources ───────────────────────────────────────────────────────────

async function getCurrentKp() {
  const raw = await fetchSafe(KP_CURRENT_URL, []);
  return raw
    .filter((e) => typeof e === "object" && e !== null && "time_tag" in e)
    .map((e) => ({ time: e.time_tag, kp: parseFloat(e.Kp ?? e.kp ?? 0) }))
    .filter((e) => !isNaN(e.kp));
}

async function getForecastKp() {
  const raw = await fetchSafe(KP_FORECAST_URL, []);
  return raw
    .filter((e) => typeof e === "object" && e !== null && "time_tag" in e)
    .map((e) => ({ time: e.time_tag, kp: parseFloat(e.kp ?? e.Kp ?? 0) }))
    .filter((e) => !isNaN(e.kp));
}

async function getSolarWind() {
  const [mag, plasma] = await Promise.all([
    fetchSafe(SOLAR_WIND_MAG_URL),
    fetchSafe(SOLAR_WIND_PLASMA_URL),
  ]);

  const result = { bz: null, bt: null, speed: null, density: null };

  if (mag?.length > 1) {
    const recent = mag.slice(-6).filter((r) => Array.isArray(r) && r.length >= 7);
    const bzVals = [], btVals = [];
    for (const r of recent) {
      const bz = parseFloat(r[3]), bt = parseFloat(r[6]);
      if (!isNaN(bz)) bzVals.push(bz);
      if (!isNaN(bt)) btVals.push(bt);
    }
    if (bzVals.length) result.bz = bzVals.reduce((a, b) => a + b) / bzVals.length;
    if (btVals.length) result.bt = btVals.reduce((a, b) => a + b) / btVals.length;
  }

  if (plasma?.length > 1) {
    const recent = plasma.slice(-6).filter((r) => Array.isArray(r) && r.length >= 3);
    const speedVals = [], densityVals = [];
    for (const r of recent) {
      const s = parseFloat(r[2]), d = parseFloat(r[1]);
      if (!isNaN(s)) speedVals.push(s);
      if (!isNaN(d)) densityVals.push(d);
    }
    if (speedVals.length) result.speed = speedVals.reduce((a, b) => a + b) / speedVals.length;
    if (densityVals.length) result.density = densityVals.reduce((a, b) => a + b) / densityVals.length;
  }

  return result.bz !== null || result.speed !== null ? result : null;
}

async function getOvationProbability(lat, lon) {
  const data = await fetchSafe(OVATION_URL);
  if (!data?.coordinates) return null;

  const targetLon = ((lon % 360) + 360) % 360;
  let bestDist = Infinity, bestVal = 0;
  for (const coord of data.coordinates) {
    if (!Array.isArray(coord) || coord.length < 3) continue;
    const d = Math.abs(coord[1] - lat) + Math.abs(coord[0] - targetLon) * 0.5;
    if (d < bestDist) { bestDist = d; bestVal = coord[2]; }
  }
  return { probability: bestVal, forecastTime: data["Forecast Time"] || "" };
}

async function getCloudCover(lat, lon) {
  const url = `${MET_FORECAST_URL}?lat=${lat.toFixed(2)}&lon=${lon.toFixed(2)}`;
  const data = await fetchSafe(url);
  if (!data) return null;
  try {
    const ts = data.properties.timeseries[0];
    return {
      cloudFraction: ts.data.instant.details.cloud_area_fraction ?? null,
      time: ts.time || "",
    };
  } catch { return null; }
}

// ── Scoring ────────────────────────────────────────────────────────────────

function computeAuroraScore(kp, solarWind, ovationProb) {
  const kpScore = Math.min((kp / 9) * 100, 100);
  let bzScore = 0, speedScore = 0, ovationScore = 0;

  if (solarWind?.bz != null)
    bzScore = Math.min(Math.max(-solarWind.bz, 0) / 15 * 100, 100);
  if (solarWind?.speed != null)
    speedScore = Math.min(Math.max(solarWind.speed - 350, 0) / 450 * 100, 100);
  if (ovationProb != null)
    ovationScore = Math.min((ovationProb / 15) * 100, 100);

  const hasSolar = solarWind?.bz != null;
  const hasOvation = ovationProb != null;

  let composite;
  if (hasSolar && hasOvation)
    composite = kpScore * 0.30 + bzScore * 0.25 + speedScore * 0.15 + ovationScore * 0.30;
  else if (hasSolar)
    composite = kpScore * 0.45 + bzScore * 0.35 + speedScore * 0.20;
  else if (hasOvation)
    composite = kpScore * 0.50 + ovationScore * 0.50;
  else
    composite = kpScore;

  return { composite: Math.round(composite * 10) / 10, label: scoreLabel(composite) };
}

function computeViewingScore(auroraScore, cloudFraction) {
  if (cloudFraction != null) {
    const factor = 1 - cloudFraction / 100;
    const viewing = auroraScore * factor;
    const sky = cloudFraction < 20 ? "Clear" :
                cloudFraction < 50 ? "Partly cloudy" :
                cloudFraction < 80 ? "Mostly cloudy" : "Overcast";
    return { viewingScore: Math.round(viewing * 10) / 10, sky, label: scoreLabel(viewing) };
  }
  return { viewingScore: auroraScore, sky: "Unknown", label: scoreLabel(auroraScore) };
}

// ── Commands ───────────────────────────────────────────────────────────────

async function showCurrent(opts = {}) {
  const [entries, solarWind] = await Promise.all([getCurrentKp(), getSolarWind()]);
  if (!entries.length) { console.log("No current KP data available."); return; }

  const latest = entries[entries.length - 1];
  const kp = latest.kp;
  const label = KP_LABELS[Math.floor(kp)] || "Unknown";
  const aurora = computeAuroraScore(kp, solarWind);
  const ind = scoreIndicator(aurora.composite);

  if (opts.json) {
    const output = { time: latest.time, kp, kpLabel: label, solarWind, auroraScore: aurora };
    if (opts.location) {
      const loc = resolveLocation(opts.location);
      if (loc) {
        const [ov, cc] = await Promise.all([
          getOvationProbability(loc.lat, loc.lon),
          getCloudCover(loc.lat, loc.lon),
        ]);
        output.ovation = ov;
        output.cloudCover = cc;
        if (ov) output.auroraScore = computeAuroraScore(kp, solarWind, ov.probability);
        if (cc?.cloudFraction != null)
          output.viewing = computeViewingScore(output.auroraScore.composite, cc.cloudFraction);
      }
    }
    console.log(JSON.stringify(output, null, 2));
    return;
  }

  console.log();
  console.log(`  ╔══════════════════════════════════════════════════╗`);
  console.log(`  ║        🌌 ARCTIC AURORA NOTIFIER v${VERSION}        ║`);
  console.log(`  ╚══════════════════════════════════════════════════╝`);
  console.log();
  console.log(`  ⚡ KP Index:    ${kp.toFixed(1)}  (${label})`);
  console.log(`    ${kpBar(kp)}`);

  if (solarWind) {
    console.log();
    console.log(`  🛰  Solar Wind (DSCOVR):`);
    if (solarWind.bz != null) {
      const dir = solarWind.bz < 0 ? "↓ south" : "↑ north";
      const note = solarWind.bz < -5 ? " (favorable!)" : "";
      console.log(`    Bz:      ${solarWind.bz >= 0 ? "+" : ""}${solarWind.bz.toFixed(1)} nT  ${dir}${note}`);
    }
    if (solarWind.speed != null)
      console.log(`    Speed:   ${solarWind.speed.toFixed(0)} km/s  ${bar(solarWind.speed, 800, 15)}`);
    if (solarWind.density != null)
      console.log(`    Density: ${solarWind.density.toFixed(1)} p/cm³`);
  }

  console.log();
  console.log(`  ${ind} Aurora Score: ${aurora.composite.toFixed(0)}/100  (${aurora.label})`);

  if (opts.location) {
    const loc = resolveLocation(opts.location);
    if (loc) {
      console.log(`\n  📍 Location: ${loc.name} (${loc.lat.toFixed(1)}°N, ${loc.lon.toFixed(1)}°E)`);
      const [ov, cc] = await Promise.all([
        getOvationProbability(loc.lat, loc.lon),
        getCloudCover(loc.lat, loc.lon),
      ]);
      if (ov) {
        console.log(`    OVATION probability: ${ov.probability}  ${bar(ov.probability, 20, 15)}`);
        const combined = computeAuroraScore(kp, solarWind, ov.probability);
        console.log(`    ${scoreIndicator(combined.composite)} Combined score: ${combined.composite.toFixed(0)}/100  (${combined.label})`);
        if (cc?.cloudFraction != null) {
          const viewing = computeViewingScore(combined.composite, cc.cloudFraction);
          console.log(`    ☁ Cloud cover: ${cc.cloudFraction.toFixed(0)}%  (${viewing.sky})`);
          console.log(`    ${scoreIndicator(viewing.viewingScore)} Viewing score: ${viewing.viewingScore.toFixed(0)}/100  (${viewing.label})`);
        }
      }
    }
  }

  const visible = visibleLocations(kp);
  if (visible.length && !opts.location) {
    console.log(`\n  🌌 Aurora may be visible at:`);
    for (const loc of visible) {
      const info = LOCATIONS[loc];
      console.log(`     • ${loc} (${info.lat.toFixed(1)}°N, needs KP ≥ ${info.minKp})`);
    }
  }
  console.log();
}

async function showForecast(periods = 12, opts = {}) {
  const entries = await getForecastKp();
  if (!entries.length) { console.log("No forecast data available."); return; }

  const now = new Date();
  const future = entries.filter((e) => {
    try { return new Date(e.time) >= now; } catch { return true; }
  });
  const display = (future.length > 0 ? future : entries).slice(0, periods);

  if (opts.json) {
    console.log(JSON.stringify({ forecast: display }, null, 2));
    return;
  }

  console.log(`\n  📡 KP Index Forecast (next ${display.length} periods)`);
  console.log(`  ${"Time".padEnd(22)} ${"KP".padStart(4)}  ${"Level".padEnd(16)} Bar`);
  console.log(`  ${"─".repeat(22)} ${"─".repeat(4)}  ${"─".repeat(16)} ${"─".repeat(15)}`);

  let peak = 0;
  for (const entry of display) {
    const label = KP_LABELS[Math.floor(entry.kp)] || "Unknown";
    const marker = entry.kp >= 5 ? " 🔴" : "";
    console.log(
      `  ${entry.time.padEnd(22)} ${entry.kp.toFixed(1).padStart(4)}  ${label.padEnd(16)} ${bar(entry.kp, 9, 15)}${marker}`
    );
    peak = Math.max(peak, entry.kp);
  }

  const visible = visibleLocations(peak);
  console.log(`\n  Peak forecast: KP ${peak.toFixed(1)}`);
  if (visible.length) console.log(`  🌌 At peak, aurora visible at: ${visible.join(", ")}`);
  console.log();
}

async function showReport(locationName, opts = {}) {
  const loc = resolveLocation(locationName);
  if (!loc) process.exit(1);

  const [kpData, solarWind, ov, cc, forecast] = await Promise.all([
    getCurrentKp(),
    getSolarWind(),
    getOvationProbability(loc.lat, loc.lon),
    getCloudCover(loc.lat, loc.lon),
    getForecastKp(),
  ]);

  const kp = kpData.length ? kpData[kpData.length - 1].kp : 0;
  const ovProb = ov?.probability ?? null;
  const aurora = computeAuroraScore(kp, solarWind, ovProb);
  const cloudFrac = cc?.cloudFraction ?? null;
  const viewing = computeViewingScore(aurora.composite, cloudFrac);

  if (opts.json) {
    console.log(JSON.stringify({ location: loc, kp, solarWind, ovation: ov, cloudCover: cc, aurora, viewing }, null, 2));
    return;
  }

  const kpLabel = KP_LABELS[Math.floor(kp)] || "Unknown";
  console.log();
  console.log(`  ╔══════════════════════════════════════════════════╗`);
  console.log(`  ║  📍 AURORA REPORT: ${loc.name.padEnd(30)}║`);
  console.log(`  ╚══════════════════════════════════════════════════╝`);
  console.log(`    Coordinates: ${loc.lat.toFixed(1)}°N, ${loc.lon.toFixed(1)}°E`);
  console.log(`    Min KP for aurora: ${loc.minKp}`);
  console.log();
  console.log(`  ── Geomagnetic Activity ──────────────────────────`);
  console.log(`    KP Index:  ${kp.toFixed(1)}  (${kpLabel})`);
  console.log(`    ${kpBar(kp)}`);

  if (solarWind) {
    console.log();
    console.log(`  ── Solar Wind (DSCOVR real-time) ─────────────────`);
    if (solarWind.bz != null) {
      const dir = solarWind.bz < -2 ? "↓ south (favorable)" : "↑ north";
      console.log(`    Bz:        ${solarWind.bz >= 0 ? "+" : ""}${solarWind.bz.toFixed(1)} nT  ${dir}`);
      console.log(`    ${bar(Math.max(-solarWind.bz, 0), 20)}`);
    }
    if (solarWind.speed != null) {
      console.log(`    Speed:     ${solarWind.speed.toFixed(0)} km/s`);
      console.log(`    ${bar(solarWind.speed, 800)}`);
    }
    if (solarWind.density != null) console.log(`    Density:   ${solarWind.density.toFixed(1)} p/cm³`);
  }

  if (ov) {
    console.log();
    console.log(`  ── OVATION Aurora Model ──────────────────────────`);
    console.log(`    Probability: ${ov.probability}  ${bar(ov.probability, 20)}`);
  }

  if (cc?.cloudFraction != null) {
    console.log();
    console.log(`  ── Weather (MET Norway) ──────────────────────────`);
    console.log(`    Cloud cover: ${cc.cloudFraction.toFixed(0)}%  (${viewing.sky})`);
    console.log(`    ${bar(100 - cc.cloudFraction, 100)}  ← clear sky`);
  }

  console.log();
  console.log(`  ── Composite Scores ─────────────────────────────`);
  console.log(`    ${scoreIndicator(aurora.composite)} Aurora activity: ${aurora.composite.toFixed(0)}/100  (${aurora.label})`);
  console.log(`    ${scoreIndicator(viewing.viewingScore)} Viewing chance:  ${viewing.viewingScore.toFixed(0)}/100  (${viewing.label})`);

  if (forecast.length) {
    const now = new Date();
    const fut = forecast.filter((e) => {
      try { return new Date(e.time) >= now; } catch { return true; }
    }).slice(0, 6);
    if (fut.length) {
      console.log();
      console.log(`  ── KP Forecast ──────────────────────────────────`);
      for (const e of fut) {
        const fl = KP_LABELS[Math.floor(e.kp)] || "";
        const m = e.kp >= 5 ? " 🔴" : "";
        console.log(`    ${e.time.padEnd(22)} KP ${e.kp.toFixed(1)}  ${fl}${m}`);
      }
    }
  }
  console.log();
}

async function showLocations(opts = {}) {
  if (opts.json) {
    console.log(JSON.stringify(LOCATIONS, null, 2));
    return;
  }
  const sorted = Object.entries(LOCATIONS).sort((a, b) => b[1].lat - a[1].lat);
  console.log(`\n  📍 Tracked Locations (${sorted.length} total)`);
  console.log(`  ${"Location".padEnd(14)} ${"Lat".padStart(6)} ${"Lon".padStart(7)} ${"Min KP".padStart(6)}  Country`);
  console.log(`  ${"─".repeat(14)} ${"─".repeat(6)} ${"─".repeat(7)} ${"─".repeat(6)}  ${"─".repeat(7)}`);
  for (const [name, info] of sorted) {
    console.log(`  ${name.padEnd(14)} ${info.lat.toFixed(1).padStart(6)} ${info.lon.toFixed(1).padStart(7)} ${String(info.minKp).padStart(6)}  ${info.country}`);
  }
  console.log();
}

// ── CLI ────────────────────────────────────────────────────────────────────

function usage() {
  console.log(`
Arctic Aurora Notifier v${VERSION} (Node.js)

Usage: aurora-node <command> [options]

Commands:
  current [--location NAME]   Show current aurora conditions
  forecast [--hours N]        Show KP forecast (default: 12)
  report <location>           Full report for a location
  locations                   List all tracked locations
  help                        Show this help

Options:
  --json                      Output JSON format
  --location, -l NAME         Location for detailed data

Examples:
  aurora-node current
  aurora-node current -l Tromsø
  aurora-node report Fairbanks
  aurora-node forecast --hours 24 --json
`);
}

async function main() {
  const args = process.argv.slice(2);
  const command = args[0];
  const isJson = args.includes("--json");
  const locIdx = args.findIndex((a) => a === "--location" || a === "-l");
  const location = locIdx >= 0 ? args[locIdx + 1] : null;
  const hoursIdx = args.indexOf("--hours");
  const hours = hoursIdx >= 0 ? parseInt(args[hoursIdx + 1], 10) || 12 : 12;

  try {
    switch (command) {
      case "current":
        await showCurrent({ json: isJson, location });
        break;
      case "forecast":
        await showForecast(hours, { json: isJson });
        break;
      case "report":
        await showReport(args[1] || location || "Tromsø", { json: isJson });
        break;
      case "locations":
        await showLocations({ json: isJson });
        break;
      case "help": case "--help": case "-h":
        usage();
        break;
      default:
        usage();
        break;
    }
  } catch (err) {
    console.error(`Error: ${err.message}`);
    process.exit(1);
  }
}

main();
