#!/usr/bin/env node
const dataset = [
  {
    "name": "Alta",
    "kp": 5.6
  },
  {
    "name": "Tromsø",
    "kp": 4.1
  },
  {
    "name": "Svalbard",
    "kp": 7.2
  }
];

function highlightEntries() {
  return dataset
    .filter(entry => entry['kp'] >= 4.5)
    .map(entry => ({ name: entry.name, score: entry['kp'] }));
}

console.log('
Arctic Aurora Notifier');
console.log('Sonifies northern lights forecasts for remote workers.');
console.log('
Top signals:');
highlightEntries().forEach((entry, idx) => {
  const rank = String(idx + 1).padStart(2, ' ');
  console.log(' ' + rank + '. ' + entry.name + ' (' + entry.score + ')');
});
