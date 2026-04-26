"""Arctic Aurora Notifier
Sonifies northern lights forecasts for remote workers."""
from rich import print
from statistics import mean

data = [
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
]

def summarize():
    avg = mean(entry['kp'] for entry in data)
    print(f"[bold cyan]Avg kp[/bold cyan]: {avg:.2f}")
    print("
[bold]Highlights[/bold]")
    for entry in sorted(data, key=lambda e: e['kp'], reverse=True)[:3]:
        print(f" • {entry['name']} -> {entry['kp']}")

if __name__ == '__main__':
    summarize()
