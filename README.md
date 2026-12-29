# TuxMorph

> **Discontinued.** This project is archived and no longer maintained.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**A living ASCII Tux in your terminal whose mood reacts to load, RAM, battery, disk, network, time of day, and Linus Torvalds' birthday.**

Zero dependencies. Python standard library only. Works on Termux and Linux.

**→ Live gallery:** https://mark44928.github.io/TuxMorph/

<p align="center">
  <img src="https://img.shields.io/badge/python-3.9%2B-blue" alt="Python">
  <img src="https://img.shields.io/badge/deps-zero-brightgreen" alt="Zero deps">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License">
  <img src="https://img.shields.io/badge/platform-Termux%20%7C%20Linux-4EAA25" alt="Platform">
</p>

<img src="docs/screenshot-cli.png" width="520" alt="TuxMorph CLI screenshot">

<!-- screenshots -->

## Screenshots

![TuxMorph CLI](docs/screenshot-term.png)

## Quick start

```bash
python3 tuxmorph.py                 # live, updates every 2s
python3 tuxmorph.py --once          # print once and exit
python3 tuxmorph.py --mood party    # force a mood (demo mode)
python3 tuxmorph.py --interval 5    # live, updates every 5s
python3 tuxmorph.py --log           # log mood changes to your state dir
python3 tuxmorph.py --no-color      # no ANSI colors
```

That's it. No install step required beyond having Python 3.

## CLI reference

| Flag | Meaning |
|------|---------|
| `--once` | print a single frame and exit |
| `--mood NAME` | force a mood instead of reading sensors (demo mode) |
| `--interval SECONDS` | live refresh interval (default: 2) |
| `--hold N` | consecutive differing samples before a mood switches (default: 2) |
| `--log [PATH]` | append mood changes to a history file (default: `$XDG_STATE_HOME/tuxmorph/moods.log`) |
| `--no-color` / `--color` | disable / force ANSI colors (default: colors only on a TTY) |
| `--list-moods` | print all moods and their triggers |
| `--version` | print the version |

## Moods

Checked in priority order:

| Mood | Trigger |
|------|---------|
| 🎉 party | Linus Torvalds' birthday (Dec 28) |
| 😴 sleepy | night time (22:00–06:00) |
| 😟 worried | battery ≤ 15% |
| 😰 stressed | load average > 4.0 |
| 🫙 cramped | disk usage ≥ 92% |
| 📴 offline | no network connectivity |
| 😊 happy | everything's fine |

Mood changes are **debounced**: a sensor-driven mood must persist for
`--hold` consecutive updates (default 2) before Tux switches, and load
uses hysteresis (enters *stressed* above 4.0, relaxes at or below 3.5), so he
doesn't flicker when a reading wobbles. Calendar moods (party, sleepy)
switch immediately, because they're facts and not noisy sensors.

He also animates: happy Tux blinks, party swaps confetti, sleepy cycles
his z's.

## Sensors

Each frame Tux takes one reading of every sensor. Whatever can't be read
is silently left out of the stats line, so there is no stat and no mood change:

| Sensor | Source | Notes |
|--------|--------|-------|
| load | `os.getloadavg()` → `/proc/loadavg` → `uptime` binary | last-resort `uptime` parse works on Termux; result cached 5s |
| RAM | `/proc/meminfo` | |
| battery | `/sys/class/power_supply` → `termux-battery-status` | Termux:API result cached 15s |
| disk | `shutil.disk_usage($HOME)` | |
| network | silent TCP probe to 1.1.1.1/8.8.8.8:53 | re-probed at most every 30s, sends no data |
| uptime | `/proc/uptime` | |

On Android, `/proc/loadavg`, `/sys` and friends are SELinux-blocked, so
load/battery need `termux-api` (`pkg install termux-api`); everything
else degrades gracefully. The network probe is the only outbound traffic
Tux ever makes: one short TCP connection, at most every 30 seconds.

## Mood history log

With `--log`, every mood *change* is appended to
`$XDG_STATE_HOME/tuxmorph/moods.log` (or `$HOME/.local/state/...`):

```
2025-12-16T10:30:15 happy load=0.52 mem=43% bat=88% disk=59% net=on up=2d 5h
2025-12-16T10:32:17 stressed load=5.10 mem=61% bat=87% disk=59% net=on up=2d 5h
```

Pass your own path with `--log /some/path.log`.

## How it works

One self-contained Python file, standard library only. Sensors are read
once per frame into a `Snapshot`; a pure `raw_mood()` function turns the
snapshot plus the clock into a mood; a `MoodTracker` debounces it; a
renderer draws the matching ASCII Tux with a stats line. Every piece is
testable on its own; see `tests/`.

## Tests

```bash
make check                                        # full gate
python3 -m unittest discover -s tests -t . -v     # just the tests
```

## Related Mark44928 projects

- [LinuBirth](https://github.com/Mark44928/LinuBirth): countdown to Linus' birthday with drifting Tuxes
- [SnakTUI](https://github.com/Mark44928/SnakTUI): neon terminal Snake
- [Solvamath](https://github.com/Mark44928/Solvamath): terminal math puzzle game
- [Greenit](https://github.com/Mark44928/Greenit) · [Bluney](https://github.com/Mark44928/Bluney) · [Yellen](https://github.com/Mark44928/Yellen): theme families
- [plusafetch](https://github.com/Mark44928/plusafetch): fast C++23 system fetch
- Full hub: [Mark44928](https://mark44928.github.io/Mark44928/)

## License

MIT. Tux SVG by Larry Ewing & The GIMP (attribution only).

---

<div align="center">
<img width="100%" src="https://api.star-history.com/svg?repos=Mark44928/TuxMorph&type=Date" alt="Star history" />
</div>