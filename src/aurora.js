#!/usr/bin/env node

/**
 * Arctic Aurora Notifier (Node.js)
 *
 * Fetches real-time KP-index data from NOAA Space Weather Prediction Center
 * and displays aurora visibility information for Nordic locations.
 */

const KP_CURRENT_URL =
  "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json";
const KP_FORECAST_URL =
  "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json";

const LOCATIONS = {
  Svalbard:  { lat: 78.2, minKp: 1 },
  "Tromsø":  { lat: 69.6, minKp: 2 },
  Alta:      { lat: 69.9, minKp: 2 },
  "Bodø":    { lat: 67.3, minKp: 3 },
  Trondheim: { lat: 63.4, minKp: 5 },
  Oslo:      { lat: 59.9, minKp: 7 },
};

const KP_LABELS = {
  0: "Quiet",       1: "Quiet",
  2: "Unsettled",   3: "Unsettled",
  4: "Active",      5: "Minor storm",
  6: "Moderate storm", 7: "Strong storm",
  8: "Severe storm",   9: "Extreme storm",
};

async function fetchJSON(url) {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`HTTP ${resp.status} from ${url}`);
  return resp.json();
}

function kpBar(kp, width = 20) {
  const filled = Math.round((kp / 9) * width);
  return "█".repeat(filled) + "░".repeat(width - filled);
}

function visibleLocations(kp) {
  return Object.entries(LOCATIONS)
    .filter(([, info]) => kp >= info.minKp)
    .map(([name]) => name);
}

async function showCurrent() {
  const raw = await fetchJSON(KP_CURRENT_URL);
  const entries = raw
    .filter((e) => typeof e === "object" && e !== null && "time_tag" in e)
    .map((e) => ({ time: e.time_tag, kp: parseFloat(e.Kp ?? e.kp ?? 0) }))
    .filter((e) => !isNaN(e.kp));

  if (entries.length === 0) {
    console.log("No current KP data available.");
    return;
  }

  const latest = entries[entries.length - 1];
  const label = KP_LABELS[Math.floor(latest.kp)] || "Unknown";
  const visible = visibleLocations(latest.kp);

  console.log(`\n  ⚡ Current KP Index: ${latest.kp.toFixed(1)}  (${label})`);
  console.log(`  ${kpBar(latest.kp)}`);
  console.log(`  Time: ${latest.time}`);

  if (visible.length > 0) {
    console.log(`\n  🌌 Aurora may be visible at:`);
    for (const loc of visible) {
      const info = LOCATIONS[loc];
      console.log(`     • ${loc} (lat ${info.lat}°N, needs KP ≥ ${info.minKp})`);
    }
  } else {
    console.log(`\n  😴 KP too low for aurora at tracked locations.`);
  }
  console.log();
}

async function showForecast(periods = 12) {
  const raw = await fetchJSON(KP_FORECAST_URL);
  const entries = raw
    .filter((e) => typeof e === "object" && e !== null && "time_tag" in e)
    .map((e) => ({ time: e.time_tag, kp: parseFloat(e.kp ?? e.Kp ?? 0) }))
    .filter((e) => !isNaN(e.kp));

  const now = new Date();
  const future = entries.filter((e) => {
    try { return new Date(e.time) >= now; } catch { return true; }
  });
  const display = (future.length > 0 ? future : entries).slice(0, periods);

  console.log(`\n  📡 KP Index Forecast (next ${display.length} periods)`);
  console.log(`  ${"Time".padEnd(22)} ${"KP".padStart(4)}  ${"Level".padEnd(16)} Bar`);
  console.log(`  ${"─".repeat(22)} ${"─".repeat(4)}  ${"─".repeat(16)} ${"─".repeat(15)}`);

  let peak = 0;
  for (const entry of display) {
    const label = KP_LABELS[Math.floor(entry.kp)] || "Unknown";
    const marker = entry.kp >= 5 ? " 🔴" : "";
    console.log(
      `  ${entry.time.padEnd(22)} ${entry.kp.toFixed(1).padStart(4)}  ${label.padEnd(16)} ${kpBar(entry.kp, 15)}${marker}`
    );
    if (entry.kp > peak) peak = entry.kp;
  }

  const visible = visibleLocations(peak);
  console.log(`\n  Peak forecast: KP ${peak.toFixed(1)}`);
  if (visible.length > 0) {
    console.log(`  🌌 At peak, aurora visible at: ${visible.join(", ")}`);
  }
  console.log();
}

function usage() {
  console.log(`
Arctic Aurora Notifier (Node.js)

Usage: aurora-node <command> [options]

Commands:
  current              Show current KP index and aurora visibility
  forecast [--hours N] Show KP forecast (default: 12 periods)
  help                 Show this help message
`);
}

async function main() {
  const args = process.argv.slice(2);
  const command = args[0];

  try {
    switch (command) {
      case "current":
        await showCurrent();
        break;
      case "forecast": {
        const hIdx = args.indexOf("--hours");
        const periods = hIdx >= 0 ? parseInt(args[hIdx + 1], 10) || 12 : 12;
        await showForecast(periods);
        break;
      }
      case "help":
      case "--help":
      case "-h":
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
