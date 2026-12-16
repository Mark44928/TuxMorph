#!/usr/bin/env python3
"""TuxMorph — a living ASCII Tux whose mood reacts to your system.

Cross-platform (Termux + Linux). Python 3 standard library only.

Moods (checked in this order):
  party    — it's Linus Torvalds' birthday (Dec 28)
  sleepy   — night time (22:00–06:00)
  worried  — battery low (<= 15%)
  stressed — load average high (> 4.0, hysteresis on the way out)
  cramped  — disk nearly full (>= 92%)
  offline  — no network connectivity
  happy    — everything's fine

Sensor-driven moods are debounced (a new mood must persist for several
updates before Tux switches) so he doesn't flicker when a reading wobbles.
Sensors that cannot be read are simply left out — no stats, no mood change.

Usage:
    python3 tuxmorph.py                # live, updates every 2s
    python3 tuxmorph.py --once         # print once and exit
    python3 tuxmorph.py --mood party   # force a mood (demo)
    python3 tuxmorph.py --interval 5   # live, updates every 5s
    python3 tuxmorph.py --log          # log mood changes under your state dir
    python3 tuxmorph.py --list-moods   # show moods and triggers
    python3 tuxmorph.py --no-color     # disable ANSI colors
"""

import argparse
import datetime
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Optional

__version__ = "0.2.0"

# --- tunables ---------------------------------------------------------------

LOW_BATTERY = 15          # percent; at or below this Tux gets worried
LOAD_HIGH = 4.0           # 1-minute load above this means stressed
LOAD_RELEASE = 3.5        # ...and Tux only relaxes at or below this (hysteresis)
DISK_FULL = 0.92          # used fraction at or above this means cramped
NIGHT_START_HOUR = 22
NIGHT_END_HOUR = 6
LINUS_BIRTHDAY = (12, 28)

DEFAULT_INTERVAL = 2.0    # seconds between live refreshes
MAX_INTERVAL = 86400.0    # cap on --interval so time.sleep() cannot overflow
DEFAULT_HOLD = 2          # consecutive differing samples before a switch
BATTERY_TTL = 15.0        # seconds to cache battery readings
LOAD_TTL = 5.0            # seconds to cache load readings
NETWORK_TTL = 30.0        # seconds between connectivity probes
BATTERY_TIMEOUT = 2.0     # seconds to wait for termux-battery-status
NET_PROBE_TARGETS = (("1.1.1.1", 53), ("8.8.8.8", 53))
NET_PROBE_TIMEOUT = 0.35  # seconds per connectivity probe

# --- art --------------------------------------------------------------------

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
    "cramped": r"""
      .--.
     |o_o |
     |:_/ |
    //   \ \
   (| ### | )
  /'\_   _/`\
  \___)=(___/
""",
    "offline": r"""
      .--.
     |T_T |
     |:_/ |
    //   \ \
   (|  ?  | )
  /'\_   _/`\
  \___)=(___/  no net
""",
}

COLORS = {
    "happy": "\033[92m",
    "party": "\033[95m",
    "sleepy": "\033[94m",
    "worried": "\033[93m",
    "stressed": "\033[91m",
    "cramped": "\033[38;5;208m",
    "offline": "\033[90m",
    "dim": "\033[2m",
    "reset": "\033[0m",
}

MOOD_LABEL = {
    "happy": "happy",
    "party": "PARTY TIME",
    "sleepy": "sleepy",
    "worried": "worried",
    "stressed": "stressed",
    "cramped": "cramped",
    "offline": "offline",
}

MOOD_TRIGGERS = {
    "party": "Linus Torvalds' birthday (Dec 28)",
    "sleepy": "night time (22:00-06:00)",
    "worried": "battery <= %d%%" % LOW_BATTERY,
    "stressed": "load average > %.1f" % LOAD_HIGH,
    "cramped": "disk usage >= %d%%" % round(DISK_FULL * 100),
    "offline": "no network connectivity",
    "happy": "everything's fine",
}

# Priority order, highest first — also used by --list-moods.
MOOD_ORDER = ("party", "sleepy", "worried", "stressed", "cramped", "offline", "happy")

# --- sensors ----------------------------------------------------------------
# Every reader returns a value or None when the sensor is unavailable;
# callers must treat None as "unknown", never as zero.

_CACHE = {}  # key -> (monotonic timestamp, value); keeps slow probes cheap


def _cached(key, ttl, reader):
    now = time.monotonic()
    entry = _CACHE.get(key)
    if entry is not None and now - entry[0] < ttl:
        return entry[1]
    value = reader()
    _CACHE[key] = (now, value)
    return value


def parse_meminfo(text):
    """Return the used-memory fraction (0..1) from /proc/meminfo content."""
    info = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        info[key.strip()] = rest.strip()
    try:
        total = int(info["MemTotal"].split()[0])
        avail_key = "MemAvailable" if "MemAvailable" in info else "MemFree"
        avail = int(info[avail_key].split()[0])
    except (KeyError, ValueError, IndexError):
        return None
    if total <= 0:
        return None
    return max(0.0, min(1.0, 1.0 - avail / total))


def read_meminfo():
    try:
        with open("/proc/meminfo") as fh:
            return parse_meminfo(fh.read())
    except OSError:
        return None


def battery_from_sysfs():
    base = "/sys/class/power_supply"
    try:
        for name in sorted(os.listdir(base)):
            path = os.path.join(base, name, "capacity")
            if os.path.isfile(path):
                with open(path) as fh:
                    return max(0, min(100, int(fh.read().strip())))
    except (OSError, ValueError):
        pass
    return None


def battery_from_termux_api(timeout=BATTERY_TIMEOUT):
    try:
        out = subprocess.run(
            ["termux-battery-status"], capture_output=True, text=True, timeout=timeout
        ).stdout
        pct = json.loads(out).get("percentage")
        if pct is None:
            return None
        return max(0, min(100, int(pct)))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def read_battery():
    value = battery_from_sysfs()
    if value is None:
        # The Termux:API helper can be slow when the app is missing or
        # unauthorized, so cache its result for a while.
        value = _cached("battery", BATTERY_TTL, battery_from_termux_api)
    return value


def load_from_uptime():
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


def _read_load():
    try:
        return os.getloadavg()[0]
    except (OSError, AttributeError):  # AttributeError: Android builds lack it
        pass
    try:
        with open("/proc/loadavg") as fh:
            return float(fh.read().split()[0])
    except (OSError, ValueError, IndexError):
        pass
    return load_from_uptime()


def get_load():
    # On Termux /proc/loadavg is often SELinux-blocked, so the fallback can
    # spawn a subprocess; cache the reading like battery and network.
    return _cached("load", LOAD_TTL, _read_load)


def parse_uptime(text):
    """Return seconds since boot from /proc/uptime-style content, or None."""
    try:
        return float(text.split()[0])
    except (ValueError, IndexError):
        return None


def read_uptime():
    try:
        with open("/proc/uptime") as fh:
            return parse_uptime(fh.read())
    except OSError:
        return None


def read_disk():
    """Return the used fraction (0..1) of the filesystem holding $HOME."""
    for path in (os.path.expanduser("~"), "/"):
        try:
            usage = shutil.disk_usage(path)
        except OSError:
            continue
        if usage.total > 0:
            return usage.used / usage.total
    return None


def probe_network(targets=NET_PROBE_TARGETS, timeout=NET_PROBE_TIMEOUT):
    """True if any target accepts a TCP connection, False if none do.

    A short, silent connectivity check; it sends no data and opens no
    sockets that outlive the probe.
    """
    for host, port in targets:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except (OSError, socket.timeout):
            continue
    return False


def get_network():
    return _cached("network", NETWORK_TTL, probe_network)


@dataclass
class Snapshot:
    """One reading of every sensor; None means 'could not read'."""

    load: Optional[float] = None
    mem: Optional[float] = None        # used fraction 0..1
    battery: Optional[int] = None      # percent 0..100
    disk: Optional[float] = None       # used fraction 0..1
    network: Optional[bool] = None     # True online, False offline
    uptime: Optional[float] = None     # seconds since boot


def take_snapshot():
    return Snapshot(
        load=get_load(),
        mem=read_meminfo(),
        battery=read_battery(),
        disk=read_disk(),
        network=get_network(),
        uptime=read_uptime(),
    )


# --- mood logic -------------------------------------------------------------


def is_night(now):
    return now.hour >= NIGHT_START_HOUR or now.hour < NIGHT_END_HOUR


def linus_birthday(now):
    return (now.month, now.day) == LINUS_BIRTHDAY


def raw_mood(now, snap, prev=None):
    """The mood the current readings call for, before debouncing.

    ``prev`` is the currently displayed mood; it enables hysteresis so a
    stressed Tux does not flip back and forth while load hovers near the
    threshold.
    """
    if linus_birthday(now):
        return "party"
    if is_night(now):
        return "sleepy"
    if snap.battery is not None and snap.battery <= LOW_BATTERY:
        return "worried"
    if snap.load is not None:
        limit = LOAD_RELEASE if prev == "stressed" else LOAD_HIGH
        if snap.load > limit:
            return "stressed"
    if snap.disk is not None and snap.disk >= DISK_FULL:
        return "cramped"
    if snap.network is False:
        return "offline"
    return "happy"


class MoodTracker:
    """Smooths mood changes so Tux doesn't flicker.

    Calendar moods (party, sleepy) switch at once — they are facts, not
    noisy sensors. Sensor-driven moods only switch after differing for
    ``hold`` consecutive updates.
    """

    CALENDAR_MOODS = frozenset({"party", "sleepy"})

    def __init__(self, hold=DEFAULT_HOLD):
        self.hold = max(1, int(hold))
        self.current = None
        self._pending = None
        self._pending_count = 0

    def update(self, candidate):
        if self.current is None:
            self.current = candidate
            self._reset_pending()
            return self.current
        if candidate == self.current:
            self._reset_pending()
            return self.current
        if candidate in self.CALENDAR_MOODS:
            self.current = candidate
            self._reset_pending()
            return self.current
        if candidate == self._pending:
            self._pending_count += 1
        else:
            self._pending = candidate
            self._pending_count = 1
        if self._pending_count >= self.hold:
            self.current = candidate
            self._reset_pending()
        return self.current

    def _reset_pending(self):
        self._pending = None
        self._pending_count = 0


def mood_reason(mood, snap=None):
    """Short human explanation for a mood, with live values when known."""
    if mood == "party":
        return "Linus Torvalds' birthday"
    if mood == "sleepy":
        return "it's late at night"
    if mood == "worried":
        if snap is not None and snap.battery is not None:
            return "battery %d%%" % snap.battery
        return "battery low"
    if mood == "stressed":
        if snap is not None and snap.load is not None:
            return "load %.1f" % snap.load
        return "load high"
    if mood == "cramped":
        if snap is not None and snap.disk is not None:
            return "disk %d%% full" % round(snap.disk * 100)
        return "disk almost full"
    if mood == "offline":
        return "no network"
    return "everything's fine"


def mood_label(mood, snap=None, forced=False):
    label = MOOD_LABEL[mood]
    if snap is not None and mood in ("worried", "stressed", "cramped", "offline"):
        label = "%s (%s)" % (label, mood_reason(mood, snap))
    if forced:
        label += " [forced]"
    return label


# --- rendering --------------------------------------------------------------


def tux_art(mood, frame=0):
    """ASCII art for a mood, with a light per-frame animation."""
    art = TUX[mood]
    if mood == "happy" and frame % 4 == 3:
        art = art.replace("o_o", "-_-")  # blink
    elif mood == "party" and frame % 2 == 1:
        art = art.replace("\U0001F389", "\U0001F38A")  # alternate confetti
    elif mood == "sleepy":
        art = art.replace("zZ", ("zZ", "z", "Z")[frame % 3])
    return art


def format_uptime(seconds):
    """Compact 'up for' string, e.g. '2d 5h' or '1m 5s'; None passthrough."""
    if seconds is None:
        return None
    seconds = int(seconds)
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    if days:
        return "%dd %dh" % (days, hours)
    if hours:
        return "%dh %dm" % (hours, mins)
    if mins:
        return "%dm %ds" % (mins, secs)
    return "%ds" % secs


def format_stats(snap):
    parts = []
    if snap.load is not None:
        parts.append("load %.2f" % snap.load)
    if snap.mem is not None:
        parts.append("mem %d%%" % round(snap.mem * 100))
    if snap.battery is not None:
        parts.append("bat %d%%" % snap.battery)
    if snap.disk is not None:
        parts.append("disk %d%%" % round(snap.disk * 100))
    if snap.network is not None:
        parts.append("net %s" % ("on" if snap.network else "off"))
    up = format_uptime(snap.uptime)
    if up is not None:
        parts.append("up %s" % up)
    return "  ".join(parts) if parts else "no stats available"


def format_frame(mood, snap, use_color=False, frame=0, forced=False):
    label = mood_label(mood, None if forced else snap, forced)
    stats = format_stats(snap)
    art = tux_art(mood, frame)
    if use_color:
        label = COLORS[mood] + label + COLORS["reset"]
        stats = COLORS["dim"] + stats + COLORS["reset"]
        art = COLORS[mood] + art + COLORS["reset"]
    return "%s\n%s\n%s" % (label, stats, art)


# --- mood history log -------------------------------------------------------


def default_log_path():
    state = os.environ.get("XDG_STATE_HOME")
    if state:
        state = os.path.expanduser(state)
    else:
        state = os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(state, "tuxmorph", "moods.log")


def format_log_line(now, mood, snap):
    def fmt(value, template):
        return template % value if value is not None else "-"

    fields = [
        "load=%s" % fmt(snap.load, "%.2f"),
        "mem=%s" % fmt(None if snap.mem is None else round(snap.mem * 100), "%d%%"),
        "bat=%s" % fmt(snap.battery, "%d%%"),
        "disk=%s" % fmt(None if snap.disk is None else round(snap.disk * 100), "%d%%"),
        "net=%s" % ("-" if snap.network is None else ("on" if snap.network else "off")),
        "up=%s" % (format_uptime(snap.uptime) or "-"),
    ]
    return "%s %s %s" % (now.isoformat(timespec="seconds"), mood, " ".join(fields))


def append_log(path, now, mood, snap):
    """Append one line to the history log; True on success."""
    try:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(format_log_line(now, mood, snap) + "\n")
        return True
    except OSError:
        return False


# --- CLI --------------------------------------------------------------------


EPILOG = """\
examples:
  tuxmorph                  live view, refreshed every 2s
  tuxmorph --once           print a single frame and exit
  tuxmorph --mood party     force a mood (demo mode)
  tuxmorph --interval 5     live view refreshed every 5s
  tuxmorph --hold 3         require 3 agreeing samples before a mood switch
  tuxmorph --log            log mood changes under your state directory
  tuxmorph --list-moods     show all moods and their triggers

Sensors that cannot be read (SELinux-blocked /proc on Android, missing
termux-api, ...) are silently left out of the stats line.
"""


def _positive_float(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a number, got %r" % text)
    if not math.isfinite(value):  # nan/inf slip past plain comparisons
        raise argparse.ArgumentTypeError("must be a finite number, got %r" % text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    if value > MAX_INTERVAL:
        raise argparse.ArgumentTypeError("must be at most %d seconds" % MAX_INTERVAL)
    return value


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a whole number, got %r" % text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def build_parser():
    parser = argparse.ArgumentParser(
        prog="tuxmorph",
        description="A living ASCII Tux that reacts to your system.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--once", action="store_true", help="print one frame and exit"
    )
    parser.add_argument(
        "--mood",
        choices=sorted(TUX),
        metavar="NAME",
        help="force a specific mood instead of reading sensors (demo mode)",
    )
    parser.add_argument(
        "--interval",
        type=_positive_float,
        default=DEFAULT_INTERVAL,
        metavar="SECONDS",
        help="live refresh interval (default: %(default)s)",
    )
    parser.add_argument(
        "--hold",
        type=_positive_int,
        default=DEFAULT_HOLD,
        metavar="N",
        help="consecutive differing samples before a mood switches (default: %(default)s)",
    )
    parser.add_argument(
        "--log",
        nargs="?",
        const=default_log_path(),
        metavar="PATH",
        help="append mood changes to PATH (default: %(const)s)",
    )
    color = parser.add_mutually_exclusive_group()
    color.add_argument(
        "--no-color", action="store_true", help="disable ANSI colors"
    )
    color.add_argument(
        "--color",
        action="store_true",
        help="force ANSI colors even when output is piped",
    )
    parser.add_argument(
        "--list-moods",
        action="store_true",
        help="list moods and their triggers, then exit",
    )
    parser.add_argument(
        "--version", action="version", version="tuxmorph " + __version__
    )
    return parser


def decide_color(args):
    if args.color:
        return True
    if args.no_color:
        return False
    return sys.stdout.isatty()


def print_mood_list():
    width = max(len(mood) for mood in MOOD_ORDER)
    for mood in MOOD_ORDER:
        print("%-*s  %s" % (width, mood, MOOD_TRIGGERS[mood]))


def run_once(args, use_color):
    try:
        snap = take_snapshot()
        now = datetime.datetime.now()
        mood = args.mood if args.mood else raw_mood(now, snap)
        if args.log is not None and not append_log(args.log, now, mood, snap):
            sys.stderr.write("tuxmorph: could not write log %s\n" % args.log)
        print(format_frame(mood, snap, use_color, frame=0, forced=bool(args.mood)))
        return 0
    except KeyboardInterrupt:
        return 130


def run_live(args, use_color):
    tracker = MoodTracker(args.hold)
    tty = sys.stdout.isatty()
    last_logged = None
    frame = 0
    try:
        if tty:
            sys.stdout.write("\033[?25l")  # hide cursor while animating
        while True:
            snap = take_snapshot()
            now = datetime.datetime.now()
            mood = args.mood or tracker.update(raw_mood(now, snap, prev=tracker.current))
            if args.log is not None and mood != last_logged:
                if not append_log(args.log, now, mood, snap):
                    sys.stderr.write("tuxmorph: could not write log %s\n" % args.log)
                last_logged = mood
            text = format_frame(mood, snap, use_color, frame=frame, forced=bool(args.mood))
            if tty:
                # Home, draw, erase below: no full clear, so no flicker.
                sys.stdout.write("\033[H")
                sys.stdout.write(text)
                sys.stdout.write("\033[0J")
                sys.stdout.flush()
            else:
                print(text)
            frame += 1
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        if tty:
            sys.stdout.write("\033[?25h\n")  # show cursor, end on a clean line
            sys.stdout.flush()
    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.list_moods:
        print_mood_list()
        return 0
    use_color = decide_color(args)
    if args.once or not sys.stdout.isatty():
        return run_once(args, use_color)
    return run_live(args, use_color)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        # Output vanished (e.g. `tuxmorph | head`): point stdout at devnull
        # so the interpreter's shutdown flush does not raise again.
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except OSError:
            pass
        sys.exit(0)