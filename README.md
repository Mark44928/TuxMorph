# TuxMorph

A living ASCII Tux in your terminal whose mood reacts to your system. Cross-platform (Termux + Linux), Python 3 standard library only, zero dependencies.

**→ Live gallery: https://mark44928.github.io/TuxMorph/**

## Moods

| Mood | Trigger |
|---|---|
| 🎉 party | Linus Torvalds' birthday (Dec 28) |
| 😴 sleepy | night time (22:00–06:00) |
| 😟 worried | battery ≤ 15% |
| 😰 stressed | load average > 4.0 |
| 😊 happy | everything's fine |

## Run it

```
python3 tuxmorph.py            # live, updates every 2s
python3 tuxmorph.py --once     # print once and exit
python3 tuxmorph.py --no-color # no ANSI colors
```

Works on Termux and Linux — reads `/proc/meminfo`, `/proc/loadavg`, `/sys/class/power_supply`, and the clock.

## License

MIT. Tux SVG by Larry Ewing & The GIMP (attribution only).