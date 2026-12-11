# TuxMorph

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**A living ASCII Tux in your terminal whose mood reacts to load, RAM, battery, time of day, and Linus Torvalds' birthday.**

Zero dependencies. Python standard library only. Works on Termux and Linux.

**→ Live gallery:** https://mark44928.github.io/TuxMorph/

<p align="center">
  <img src="https://img.shields.io/badge/python-3.8%2B-blue" alt="Python">
  <img src="https://img.shields.io/badge/deps-zero-brightgreen" alt="Zero deps">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License">
  <img src="https://img.shields.io/badge/platform-Termux%20%7C%20Linux-4EAA25" alt="Platform">
</p>

<img src="docs/screenshot-cli.png" width="520" alt="TuxMorph CLI screenshot">

<!-- screenshots -->

## Screenshots

![TuxMorph site (live)](docs/screenshot-web.png)

![TuxMorph CLI](docs/screenshot-term.png)

## Quick start

```bash
python3 tuxmorph.py            # live, updates every 2s
python3 tuxmorph.py --once     # print once and exit
python3 tuxmorph.py --no-color # no ANSI colors
```

That's it. No install step required beyond having Python 3.

## Moods

| Mood | Trigger |
|------|---------|
| 🎉 party | Linus Torvalds' birthday (Dec 28) |
| 😴 sleepy | night time (22:00–06:00) |
| 😟 worried | battery ≤ 15% |
| 😰 stressed | load average > 4.0 |
| 😊 happy | everything's fine |

## How it works

Reads `/proc/meminfo`, load from `os.getloadavg()` / `/proc/loadavg` / `/system/bin/uptime`, and battery from `/sys/class/power_supply` or `termux-battery-status` (Termux:API).

On Android, load/battery need `termux-api` (`pkg install termux-api`) because `/proc/loadavg` and `/sys` are SELinux-blocked.

## Related Mark44928 projects

- [LinuBirth](https://github.com/Mark44928/LinuBirth) — countdown to Linus' birthday with drifting Tuxes
- [SnakTUI](https://github.com/Mark44928/SnakTUI) — neon terminal Snake
- [Solvamath](https://github.com/Mark44928/Solvamath) — terminal math puzzle game
- [Greenit](https://github.com/Mark44928/Greenit) · [Bluney](https://github.com/Mark44928/Bluney) · [Yellen](https://github.com/Mark44928/Yellen) — theme families
- [plusafetch](https://github.com/Mark44928/plusafetch) — fast C++23 system fetch
- Full hub: [Mark44928](https://mark44928.github.io/Mark44928/)

## License

MIT. Tux SVG by Larry Ewing & The GIMP (attribution only).

---

<div align="center">
<img width="100%" src="https://api.star-history.com/svg?repos=Mark44928/TuxMorph&type=Date" alt="Star history" />
</div>
