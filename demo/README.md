# Demo

The whole system on the demo videos in `videos/demo`, kept here so a restart of the Mac
does not lose it.

## Start and stop

```
./demo/start.sh     # the web page on port 8000, and the 4 checks
./demo/stop.sh      # stops them all
```

Then open http://127.0.0.1:8000/. On the first visit the page asks you to make a sign-in.

## What is in this folder

| File | What it is |
|---|---|
| `web.toml`, `fire.toml`, `ppe.toml`, `forklift.toml`, `exit.toml` | Settings, the same as `config/` but pointing here |
| `cameras.json` | The 24 demo cameras |
| `zones.json`, `exit_zones.json`, `clear_photos/` | Restricted areas, exit zones and exit clear photos |
| `events/` | Alerts and their photos |
| `logs/` | What each program printed, and its process id |

## Different from the real settings

- Videos play again at their end, so the checks never stop.
- Blocked exits alert after about 10 seconds blocked, not 10 minutes, so the 30-second
  test clip can alert. Use `config/exit_check.toml` in the plant.
- No camera has a floor map yet, so near-misses stay at 0 until one is marked.
