#!/usr/bin/env python3
"""Tests for TuxMorph. Stdlib unittest only.

Run from the repo root with:  python3 -m unittest discover -s tests -t .
"""

import contextlib
import datetime
import io
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tuxmorph  # noqa: E402


def at(hour, month=6, day=15):
    return datetime.datetime(2025, month, day, hour, 30)


SAMPLE_MEMINFO = """MemTotal:        3904552 kB
MemFree:          102400 kB
MemAvailable:    1952276 kB
Buffers:          123456 kB
"""

SAMPLE_MEMINFO_NO_AVAIL = """MemTotal:        1000000 kB
MemFree:          250000 kB
"""


class TestMeminfo(unittest.TestCase):
    def test_used_fraction(self):
        frac = tuxmorph.parse_meminfo(SAMPLE_MEMINFO)
        self.assertIsNotNone(frac)
        expected = 1.0 - 1952276 / 3904552
        self.assertAlmostEqual(frac, expected, places=6)

    def test_falls_back_to_mem_free(self):
        frac = tuxmorph.parse_meminfo(SAMPLE_MEMINFO_NO_AVAIL)
        self.assertAlmostEqual(frac, 0.75, places=6)

    def test_garbage_returns_none(self):
        self.assertIsNone(tuxmorph.parse_meminfo("nonsense"))
        self.assertIsNone(tuxmorph.parse_meminfo("MemTotal: 0 kB\nMemAvailable: 0 kB"))


class TestUptime(unittest.TestCase):
    def test_parse(self):
        self.assertAlmostEqual(tuxmorph.parse_uptime("5912.34 1234.56"), 5912.34)

    def test_parse_garbage(self):
        self.assertIsNone(tuxmorph.parse_uptime(""))
        self.assertIsNone(tuxmorph.parse_uptime("abc"))

    def test_format(self):
        self.assertIsNone(tuxmorph.format_uptime(None))
        self.assertEqual(tuxmorph.format_uptime(0), "0s")
        self.assertEqual(tuxmorph.format_uptime(45), "45s")
        self.assertEqual(tuxmorph.format_uptime(65), "1m 5s")
        self.assertEqual(tuxmorph.format_uptime(3700), "1h 1m")
        self.assertEqual(tuxmorph.format_uptime(90061), "1d 1h")


class TestLoadCache(unittest.TestCase):
    def test_get_load_uses_cache(self):
        # On Termux the fallback spawns an `uptime` subprocess every time;
        # get_load must cache readings like battery/network do.
        saved_cache = tuxmorph._CACHE.get("load")
        saved_reader = tuxmorph._read_load

        def exploding_reader():
            raise AssertionError("_read_load must not run when cached")

        try:
            tuxmorph._CACHE["load"] = (time.monotonic(), 9.87)
            tuxmorph._read_load = exploding_reader
            self.assertEqual(tuxmorph.get_load(), 9.87)
        finally:
            tuxmorph._read_load = saved_reader
            if saved_cache is None:
                tuxmorph._CACHE.pop("load", None)
            else:
                tuxmorph._CACHE["load"] = saved_cache


class TestDiskAndNetwork(unittest.TestCase):
    def test_read_disk_returns_fraction(self):
        frac = tuxmorph.read_disk()
        self.assertIsNotNone(frac, "disk should be readable on any sane system")
        self.assertGreaterEqual(frac, 0.0)
        self.assertLessEqual(frac, 1.0)

    def test_probe_network_signature(self):
        # A real probe may or may not succeed; it must never raise.
        result = tuxmorph.probe_network((("127.0.0.1", 1),), timeout=0.05)
        self.assertIn(result, (True, False))


class TestRawMood(unittest.TestCase):
    def test_birthday_beats_night(self):
        snap = tuxmorph.Snapshot()
        self.assertEqual(tuxmorph.raw_mood(at(23, month=12, day=28), snap), "party")

    def test_night(self):
        snap = tuxmorph.Snapshot()
        self.assertEqual(tuxmorph.raw_mood(at(23), snap), "sleepy")
        self.assertEqual(tuxmorph.raw_mood(at(3), snap), "sleepy")
        self.assertEqual(tuxmorph.raw_mood(at(12), snap), "happy")

    def test_night_boundaries(self):
        snap = tuxmorph.Snapshot()
        self.assertEqual(tuxmorph.raw_mood(at(22), snap), "sleepy")  # 22:00 starts night
        self.assertEqual(tuxmorph.raw_mood(at(21), snap), "happy")
        self.assertEqual(tuxmorph.raw_mood(at(6), snap), "happy")    # 06:00 ends night
        self.assertEqual(tuxmorph.raw_mood(at(5), snap), "sleepy")

    def test_battery_threshold(self):
        self.assertEqual(
            tuxmorph.raw_mood(at(12), tuxmorph.Snapshot(battery=15)), "worried"
        )
        self.assertEqual(
            tuxmorph.raw_mood(at(12), tuxmorph.Snapshot(battery=16)), "happy"
        )

    def test_load_threshold(self):
        self.assertEqual(
            tuxmorph.raw_mood(at(12), tuxmorph.Snapshot(load=4.1)), "stressed"
        )
        self.assertEqual(
            tuxmorph.raw_mood(at(12), tuxmorph.Snapshot(load=3.9)), "happy"
        )

    def test_load_threshold_boundaries(self):
        # Entry is strict: exactly LOAD_HIGH does not trigger.
        snap = tuxmorph.Snapshot(load=tuxmorph.LOAD_HIGH)
        self.assertEqual(tuxmorph.raw_mood(at(12), snap), "happy")
        # Release is 'at or below': exactly LOAD_RELEASE already relaxes.
        snap = tuxmorph.Snapshot(load=tuxmorph.LOAD_RELEASE)
        self.assertEqual(
            tuxmorph.raw_mood(at(12), snap, prev="stressed"), "happy"
        )
        snap = tuxmorph.Snapshot(load=tuxmorph.LOAD_RELEASE + 0.1)
        self.assertEqual(
            tuxmorph.raw_mood(at(12), snap, prev="stressed"), "stressed"
        )

    def test_load_hysteresis(self):
        # Once stressed, Tux only relaxes below LOAD_RELEASE.
        snap = tuxmorph.Snapshot(load=3.8)
        self.assertEqual(tuxmorph.raw_mood(at(12), snap, prev="stressed"), "stressed")
        snap = tuxmorph.Snapshot(load=3.4)
        self.assertEqual(tuxmorph.raw_mood(at(12), snap, prev="stressed"), "happy")
        # ...and re-entering still needs the full threshold.
        snap = tuxmorph.Snapshot(load=3.8)
        self.assertEqual(tuxmorph.raw_mood(at(12), snap, prev="happy"), "happy")

    def test_disk_threshold(self):
        self.assertEqual(
            tuxmorph.raw_mood(at(12), tuxmorph.Snapshot(disk=0.92)), "cramped"
        )
        self.assertEqual(
            tuxmorph.raw_mood(at(12), tuxmorph.Snapshot(disk=0.91)), "happy"
        )

    def test_network(self):
        self.assertEqual(
            tuxmorph.raw_mood(at(12), tuxmorph.Snapshot(network=False)), "offline"
        )
        self.assertEqual(
            tuxmorph.raw_mood(at(12), tuxmorph.Snapshot(network=True)), "happy"
        )
        self.assertEqual(
            tuxmorph.raw_mood(at(12), tuxmorph.Snapshot(network=None)), "happy"
        )

    def test_priority_order(self):
        # battery beats load, load beats disk, disk beats offline
        snap = tuxmorph.Snapshot(battery=5, load=9.0, disk=0.99, network=False)
        self.assertEqual(tuxmorph.raw_mood(at(12), snap), "worried")
        snap = tuxmorph.Snapshot(load=9.0, disk=0.99, network=False)
        self.assertEqual(tuxmorph.raw_mood(at(12), snap), "stressed")
        snap = tuxmorph.Snapshot(disk=0.99, network=False)
        self.assertEqual(tuxmorph.raw_mood(at(12), snap), "cramped")


class TestMoodTracker(unittest.TestCase):
    def test_first_update_is_immediate(self):
        tracker = tuxmorph.MoodTracker(hold=3)
        self.assertEqual(tracker.update("happy"), "happy")

    def test_sensor_mood_is_debounced(self):
        tracker = tuxmorph.MoodTracker(hold=2)
        self.assertEqual(tracker.update("happy"), "happy")
        self.assertEqual(tracker.update("stressed"), "happy")  # pending
        self.assertEqual(tracker.update("stressed"), "stressed")  # held long enough

    def test_interrupted_candidate_resets(self):
        tracker = tuxmorph.MoodTracker(hold=2)
        self.assertEqual(tracker.update("happy"), "happy")
        self.assertEqual(tracker.update("stressed"), "happy")  # pending 1
        self.assertEqual(tracker.update("worried"), "happy")   # interrupted -> pending 1
        self.assertEqual(tracker.update("worried"), "worried")  # held -> switches
        # After switching back, the same rule applies again.
        self.assertEqual(tracker.update("stressed"), "worried")
        self.assertEqual(tracker.update("stressed"), "stressed")

    def test_calendar_moods_switch_immediately(self):
        tracker = tuxmorph.MoodTracker(hold=5)
        self.assertEqual(tracker.update("happy"), "happy")
        self.assertEqual(tracker.update("sleepy"), "sleepy")
        self.assertEqual(tracker.update("party"), "party")

    def test_hold_one_switches_at_once(self):
        tracker = tuxmorph.MoodTracker(hold=1)
        self.assertEqual(tracker.update("happy"), "happy")
        self.assertEqual(tracker.update("stressed"), "stressed")

    def test_returning_to_current_clears_pending(self):
        tracker = tuxmorph.MoodTracker(hold=2)
        self.assertEqual(tracker.update("happy"), "happy")
        self.assertEqual(tracker.update("stressed"), "happy")
        self.assertEqual(tracker.update("happy"), "happy")
        self.assertEqual(tracker.update("stressed"), "happy")  # pending again
        self.assertEqual(tracker.update("stressed"), "stressed")


class TestArt(unittest.TestCase):
    def test_worried_trigger_matches_constant(self):
        self.assertEqual(
            tuxmorph.MOOD_TRIGGERS["worried"],
            "battery <= %d%%" % tuxmorph.LOW_BATTERY,
        )

    def test_all_moods_have_art_label_color_trigger(self):
        for mood in tuxmorph.TUX:
            self.assertIn(mood, tuxmorph.COLORS)
            self.assertIn(mood, tuxmorph.MOOD_LABEL)
            self.assertIn(mood, tuxmorph.MOOD_TRIGGERS)
        self.assertEqual(set(tuxmorph.MOOD_ORDER), set(tuxmorph.TUX))

    def test_all_arts_same_shape(self):
        shapes = {len(art.splitlines()) for art in tuxmorph.TUX.values()}
        self.assertEqual(len(shapes), 1, "every Tux should have the same silhouette")

    def test_happy_blinks(self):
        self.assertIn("o_o", tuxmorph.tux_art("happy", frame=0))
        self.assertIn("-_-", tuxmorph.tux_art("happy", frame=3))
        self.assertIn("o_o", tuxmorph.tux_art("happy", frame=4))

    def test_party_confetti_alternates(self):
        self.assertIn("\U0001F389", tuxmorph.tux_art("party", frame=0))
        self.assertIn("\U0001F38A", tuxmorph.tux_art("party", frame=1))

    def test_sleepy_z_cycle(self):
        self.assertIn("zZ", tuxmorph.tux_art("sleepy", frame=0))
        self.assertTrue(tuxmorph.tux_art("sleepy", frame=1).rstrip().endswith(" z"))
        self.assertTrue(tuxmorph.tux_art("sleepy", frame=2).rstrip().endswith(" Z"))

    def test_other_moods_unanimated(self):
        for mood in ("worried", "stressed", "cramped", "offline"):
            self.assertEqual(
                tuxmorph.tux_art(mood, frame=0),
                tuxmorph.tux_art(mood, frame=7),
                mood,
            )


class TestStatsAndFrame(unittest.TestCase):
    def test_format_stats_full(self):
        snap = tuxmorph.Snapshot(
            load=1.5, mem=0.43, battery=88, disk=0.59, network=True, uptime=90000
        )
        line = tuxmorph.format_stats(snap)
        self.assertIn("load 1.50", line)
        self.assertIn("mem 43%", line)
        self.assertIn("bat 88%", line)
        self.assertIn("disk 59%", line)
        self.assertIn("net on", line)
        self.assertIn("up 1d 1h", line)

    def test_format_stats_partial(self):
        snap = tuxmorph.Snapshot(mem=0.5)
        self.assertEqual(tuxmorph.format_stats(snap), "mem 50%")

    def test_format_stats_empty(self):
        self.assertEqual(tuxmorph.format_stats(tuxmorph.Snapshot()), "no stats available")

    def test_offline_network_shown(self):
        self.assertIn("net off", tuxmorph.format_stats(tuxmorph.Snapshot(network=False)))

    def test_frame_contains_art_and_label(self):
        snap = tuxmorph.Snapshot(battery=8)
        frame = tuxmorph.format_frame("worried", snap)
        self.assertIn("worried (battery 8%)", frame)
        self.assertIn("bat 8%", frame)
        self.assertIn("!", frame)  # the worried belly mark
        self.assertNotIn("\033", frame)

    def test_frame_forced_label(self):
        frame = tuxmorph.format_frame("party", tuxmorph.Snapshot(), forced=True)
        self.assertIn("[forced]", frame)
        self.assertNotIn("birthday", frame)  # no sensor detail when forced

    def test_color_wraps_output(self):
        frame = tuxmorph.format_frame("happy", tuxmorph.Snapshot(), use_color=True)
        self.assertIn("\033[92m", frame)
        self.assertIn("\033[0m", frame)

    def test_mood_reason_values(self):
        self.assertEqual(
            tuxmorph.mood_reason("stressed", tuxmorph.Snapshot(load=5.25)), "load 5.2"
        )
        self.assertEqual(
            tuxmorph.mood_reason("cramped", tuxmorph.Snapshot(disk=0.95)), "disk 95% full"
        )
        self.assertEqual(tuxmorph.mood_reason("happy"), "everything's fine")
        self.assertEqual(tuxmorph.mood_reason("worried"), "battery low")


class TestLog(unittest.TestCase):
    def test_format_log_line(self):
        now = datetime.datetime(2025, 12, 16, 10, 30, 15)
        snap = tuxmorph.Snapshot(load=1.5, mem=0.43, battery=88, disk=0.59,
                                 network=True, uptime=90000)
        line = tuxmorph.format_log_line(now, "happy", snap)
        self.assertTrue(line.startswith("2025-12-16T10:30:15 happy "))
        for field in ("load=1.50", "mem=43%", "bat=88%", "disk=59%", "net=on", "up=1d 1h"):
            self.assertIn(field, line)

    def test_format_log_line_missing_sensors(self):
        now = datetime.datetime(2025, 1, 1, 0, 0, 0)
        line = tuxmorph.format_log_line(now, "happy", tuxmorph.Snapshot())
        fields = line.split(" ", 2)[2]  # drop timestamp + mood (dates have dashes)
        self.assertEqual(fields.count("-"), 6)  # one dash per unknown sensor

    def test_append_log_creates_dirs_and_appends(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "nested", "dirs", "moods.log")
            now = datetime.datetime(2025, 1, 1, 12, 0, 0)
            self.assertTrue(tuxmorph.append_log(path, now, "happy", tuxmorph.Snapshot()))
            self.assertTrue(tuxmorph.append_log(path, now, "stressed", tuxmorph.Snapshot(load=5.0)))
            with open(path) as fh:
                lines = fh.read().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn("stressed", lines[1])

    def test_append_log_failure_is_graceful(self):
        # A regular file where a directory is needed -> makedirs fails, no raise.
        with tempfile.TemporaryDirectory() as tmp:
            blocker = os.path.join(tmp, "blocker")
            with open(blocker, "w") as fh:
                fh.write("not a directory")
            self.assertFalse(
                tuxmorph.append_log(os.path.join(blocker, "moods.log"),
                                    datetime.datetime.now(), "happy",
                                    tuxmorph.Snapshot())
            )

    def test_default_log_path_under_home(self):
        path = tuxmorph.default_log_path()
        self.assertIn("tuxmorph", path)
        self.assertTrue(path.endswith(os.path.join("tuxmorph", "moods.log")))

    def test_default_log_path_expands_xdg_state_home(self):
        old = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = "~/fake-state"
        try:
            path = tuxmorph.default_log_path()
            self.assertTrue(path.startswith(os.path.expanduser("~")), path)
            self.assertNotIn("~", path)
        finally:
            if old is None:
                del os.environ["XDG_STATE_HOME"]
            else:
                os.environ["XDG_STATE_HOME"] = old


class TestCli(unittest.TestCase):
    def test_defaults(self):
        args = tuxmorph.build_parser().parse_args([])
        self.assertFalse(args.once)
        self.assertIsNone(args.mood)
        self.assertEqual(args.interval, tuxmorph.DEFAULT_INTERVAL)
        self.assertEqual(args.hold, tuxmorph.DEFAULT_HOLD)
        self.assertIsNone(args.log)

    def test_valid_mood(self):
        args = tuxmorph.build_parser().parse_args(["--mood", "party"])
        self.assertEqual(args.mood, "party")

    def test_invalid_mood_rejected(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit):
                tuxmorph.build_parser().parse_args(["--mood", "grumpy"])

    def test_interval_validation(self):
        for bad in ("0", "-1", "abc"):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                with self.assertRaises(SystemExit):
                    tuxmorph.build_parser().parse_args(["--interval", bad])
        args = tuxmorph.build_parser().parse_args(["--interval", "0.5"])
        self.assertEqual(args.interval, 0.5)

    def test_interval_rejects_nonfinite_and_huge(self):
        # nan/inf slip past 'value <= 0' comparisons; huge values overflow
        # time.sleep(). All must be rejected at parse time.
        for bad in ("nan", "inf", "-inf", "1e300", "1e9"):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                with self.assertRaises(SystemExit, msg=bad):
                    tuxmorph.build_parser().parse_args(["--interval", bad])
        args = tuxmorph.build_parser().parse_args(
            ["--interval", str(tuxmorph.MAX_INTERVAL)]
        )
        self.assertEqual(args.interval, tuxmorph.MAX_INTERVAL)

    def test_hold_validation(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit):
                tuxmorph.build_parser().parse_args(["--hold", "0"])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit):
                tuxmorph.build_parser().parse_args(["--hold", "abc"])

    def test_color_flags_are_exclusive(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit):
                tuxmorph.build_parser().parse_args(["--color", "--no-color"])

    def test_log_default_path(self):
        args = tuxmorph.build_parser().parse_args(["--log"])
        self.assertEqual(args.log, tuxmorph.default_log_path())
        args = tuxmorph.build_parser().parse_args(["--log", "/somewhere.log"])
        self.assertEqual(args.log, "/somewhere.log")

    def test_list_moods(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(tuxmorph.main(["--list-moods"]), 0)
        text = out.getvalue()
        for mood in tuxmorph.MOOD_ORDER:
            self.assertIn(mood, text)

    def test_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                tuxmorph.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(tuxmorph.__version__, out.getvalue())

    def test_decide_color(self):
        parser = tuxmorph.build_parser()
        self.assertFalse(tuxmorph.decide_color(parser.parse_args(["--no-color"])))
        self.assertTrue(tuxmorph.decide_color(parser.parse_args(["--color"])))

    def test_once_end_to_end(self):
        # Runs the real sensor stack; must never raise, always print a frame.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(tuxmorph.main(["--once", "--no-color"]), 0)
        text = out.getvalue()
        self.assertTrue(any(mood in text for mood in tuxmorph.MOOD_ORDER))

    def test_once_with_forced_mood_and_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "moods.log")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(
                    tuxmorph.main(["--once", "--no-color", "--mood", "cramped",
                                   "--log", log]),
                    0,
                )
            self.assertIn("cramped", out.getvalue())
            self.assertIn("[forced]", out.getvalue())
            with open(log) as fh:
                self.assertIn(" cramped ", fh.read())

    def test_once_warns_on_unwritable_log(self):
        # An unwritable state/log dir must degrade gracefully: frame still
        # prints, exit code stays 0, and a warning goes to stderr.
        with tempfile.TemporaryDirectory() as tmp:
            blocker = os.path.join(tmp, "blocker")
            with open(blocker, "w") as fh:
                fh.write("not a directory")
            bad_log = os.path.join(blocker, "moods.log")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = tuxmorph.main(["--once", "--no-color", "--log", bad_log])
            self.assertEqual(code, 0)
            self.assertIn("could not write log", err.getvalue())
            self.assertTrue(out.getvalue().strip())  # frame still printed

    def test_once_keyboard_interrupt_is_graceful(self):
        # Ctrl-C during a slow sensor probe must not dump a traceback.
        saved = tuxmorph.take_snapshot

        def interrupting_snapshot():
            raise KeyboardInterrupt

        try:
            tuxmorph.take_snapshot = interrupting_snapshot
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(tuxmorph.main(["--once", "--no-color"]), 130)
        finally:
            tuxmorph.take_snapshot = saved


class TestSnapshot(unittest.TestCase):
    def test_snapshot_types(self):
        snap = tuxmorph.take_snapshot()
        self.assertIsInstance(snap, tuxmorph.Snapshot)
        for value in (snap.load, snap.mem, snap.battery, snap.disk, snap.uptime):
            self.assertTrue(value is None or isinstance(value, float)
                            or isinstance(value, int))
        self.assertTrue(snap.network is None or isinstance(snap.network, bool))


if __name__ == "__main__":
    unittest.main()