#!/usr/bin/env python3
"""TuxMorph — a living ASCII Tux whose mood reacts to your system.

Cross-platform (Termux + Linux). Python 3 standard library only.

Moods:
  party    — it's Linus Torvalds' birthday (Dec 28)
  sleepy   — night time (22:00–06:00)
  worried  — battery low (<= 15%)
  stressed — load average high
  happy    — everything's fine

Usage:
    python3 tuxmorph.py            # live, updates every 2s
    python3 tuxmorph.py --once     # print once and exit
    python3 tuxmorph.py --no-color # disable ANSI colors
"""

import argparse
import datetime
import os
import sys
import time

TUX = {
    "happy": r"""
      .--.
     |o_o |
     |:_/ |
    //   \ \
   (|     | )
  /'\_   _/`\
  \___)=(___/
""",
    "party": r"""
      .--.
     |★_★|
     |:_/ |
    //   \ \
   (|     | )
  /'\_   _/`\
  \___)=(___/  🎉
""",
    "sleepy": r"""
      .--.
     |-_ -|
     |:_/ |
    //   \ \
   (|     | )
  /'\_   _/`\
  \___)=(___/  zZ
""",
    "worried": r"""
      .--.
     |o_o |
     |:_/ |
    //   \ \
   (|  !  | )
  /'\_   _/`\
  \___)=(___/
""",
    "stressed": r"""
      .--.
     |x_x|
     |:_/ |
    //   \ \
   (| >>> | )
  /'\_   _/`\
  \___)=(___/
""",
}

COLORS = {
    "happy": "\033[92m",
    "party": "\033[95m",
    "sleepy": "\033[94m",
    "worried": "\033[93m",
    "stressed": "\033[91m",
    "dim": "\033[2m",
    "reset": "\033[0m",
}

MOOD_LABEL = {
    "happy": "happy",
    "party": "PARTY TIME",
    "sleepy": "sleepy",
    "worried": "worried (low battery)",
    "stressed": "stressed (high load)",
}


def read_meminfo():
    try:
        with open("/proc/meminfo") as fh:
            info = {}
            for line in fh:
                key, _, rest = line.partition(":")
                info[key.strip()] = rest.strip()
        total = int(info.get("MemTotal", "0").split()[0])
        avail = int(info.get("MemAvailable", info.get("MemFree", "0")).split()[0])
        if total:
            return 1.0 - (avail / total)
    except (OSError, ValueError, IndexError):
        pass
    return None


def read_battery():
    base = "/sys/class/power_supply"
    try:
        for name in os.listdir(base):
            path = os.path.join(base, name, "capacity")
            if os.path.isfile(path):
                with open(path) as fh:
                    return int(fh.read().strip())
    except OSError:
        pass
    try:
        import json
        import subprocess
        out = subprocess.run(
            ["termux-battery-status"], capture_output=True, text=True, timeout=5
        ).stdout
        pct = json.loads(out).get("percentage")
        if pct is None:
            return None
        return int(pct)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _load_from_uptime():
    import subprocess
    for cmd in ("/system/bin/uptime", "uptime"):
        try:
            out = subprocess.run(
                [cmd], capture_output=True, text=True, timeout=5
            ).stdout
            if "load average:" in out:
                return float(out.split("load average:", 1)[1].split(",")[0].strip())
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            continue
    return None


def get_load():
    try:
        return os.getloadavg()[0]
    except (OSError, AttributeError):
        pass
    try:
        with open("/proc/loadavg") as fh:
            return float(fh.read().split()[0])
    except (OSError, ValueError, IndexError):
        pass
    return _load_from_uptime()


def pick_mood(now):
    if now.month == 12 and now.day == 28:
        return "party"
    if now.hour >= 22 or now.hour < 6:
        return "sleepy"
    battery = read_battery()
    if battery is not None and battery <= 15:
        return "worried"
    load = get_load()
    if load is not None and load > 4.0:
        return "stressed"
    return "happy"


def render(use_color):
    now = datetime.datetime.now()
    mood = pick_mood(now)
    art = TUX[mood]
    if use_color:
        art = COLORS[mood] + art + COLORS["reset"]
    mem = read_meminfo()
    load = get_load()
    bat = read_battery()
    stats = []
    if load is not None:
        stats.append("load %.2f" % load)
    if mem is not None:
        stats.append("mem %d%%" % round(mem * 100))
    if bat is not None:
        stats.append("bat %d%%" % bat)
    stat_line = "  ".join(stats) if stats else "no stats available"
    label = COLORS[mood] + MOOD_LABEL[mood] + COLORS["reset"] if use_color else MOOD_LABEL[mood]
    return "%s  %s\n%s" % (label, COLORS["dim"] + stat_line + COLORS["reset"] if use_color else stat_line, art)


def main():
    parser = argparse.ArgumentParser(description="A living ASCII Tux that reacts to your system.")
    parser.add_argument("--once", action="store_true", help="print once and exit")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    args = parser.parse_args()

    use_color = not args.no_color and sys.stdout.isatty()

    if args.once or not sys.stdout.isatty():
        print(render(use_color))
        return

    try:
        while True:
            sys.stdout.write("\033[H\033[J")
            print(render(use_color))
            time.sleep(2)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()