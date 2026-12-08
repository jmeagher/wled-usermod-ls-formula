"""board_setup/devices/porch/segments.py: the spiral-wrapped trees' segments, presets and playlists.

Run: python3 -I -m unittest discover -s tests
"""
import importlib.util
import json
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
spec = importlib.util.spec_from_file_location("porch_segments", os.path.join(ROOT, "board_setup", "devices", "porch", "segments.py"))
seg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seg)

# Built-in WLED effects that are soft: 2 Breathe, 12 Fade, 38 Aurora, 46 Gradient, 51 Fairytwinkle, 65 Palette,
# 67 Colorwaves, 70-73 Noise 1-4, 74 Colortwinkles, 80 Twinklefox, 88 Candle, 104 Sunrise, 106 Twinkleup.
# Only gradual colour shifts (12 Fade, 38 Aurora, 65 Palette, 71 Noise 2) and the fading Colortwinkles (74) as on the bar.
# Twinklefox, Twinkleup, Fairytwinkle, Candle, Colorwaves, Breathe and Noise 1 were removed for blinking/flicker/pulsing.
SOFT_EFFECTS = {12, 38, 65, 71, 74}
MAX_SPEED = 60
BLACK = [[0, 0, 0]] * 3


def leds(segs, *names):
    by = {s["n"]: s for s in segs}
    out = []
    for n in names:
        out += range(by[n]["start"], by[n]["stop"])
    assert len(out) == len(set(out)), "overlap in %s" % (names,)
    return sorted(out)


class Layout(unittest.TestCase):
    def setUp(self):
        self.segs = seg.layout()
        self.by = {s["n"]: s for s in self.segs}

    def test_ids_names_and_limits(self):
        self.assertEqual([s["id"] for s in self.segs], list(range(len(self.segs))))
        self.assertEqual(len({s["n"] for s in self.segs}), len(self.segs))
        self.assertLessEqual(len(self.segs), 64)
        for s in self.segs:
            self.assertTrue(0 <= s["start"] < s["stop"] <= 200, s)
            self.assertLessEqual(len(s["n"]), 32)
        self.assertEqual([s["n"] for s in self.segs[:2]], ["Left", "Right"])

    def test_whole_strands_cover_only_the_used_leds(self):
        u = seg.USED_LEDS
        self.assertEqual((self.by["Left"]["start"], self.by["Left"]["stop"]), (0, u))
        self.assertEqual((self.by["Right"]["start"], self.by["Right"]["stop"]), (100, 100 + u))
        self.assertEqual(seg.EXTRA_LEDS, 100 - u)
        self.assertTrue(0 < seg.EXTRA_LEDS < 100)

    def test_only_the_whole_strands_replace_pixels(self):
        self.assertEqual([s["bm"] for s in self.segs], [0, 0] + [seg.BLEND_ADD] * (len(self.segs) - 2))

    def test_bands_tile_each_used_strand_bottom_to_top(self):
        for name, first in (("Left", 0), ("Right", 100)):
            bands = ["%s %s" % (name, b) for b in seg.BANDS]
            self.assertEqual(leds(self.segs, *bands), list(range(first, first + seg.USED_LEDS)))
            starts = [self.by[b]["start"] for b in bands]
            self.assertEqual(starts, sorted(starts))                      # bottom has the lowest LEDs (strand starts at the bottom)
            self.assertLessEqual(max(len(leds(self.segs, b)) for b in bands) - min(len(leds(self.segs, b)) for b in bands), 1)

    def test_extras_are_their_own_dark_segments(self):
        self.assertEqual(leds(self.segs, "Left Back"), list(range(seg.USED_LEDS, 100)))
        self.assertEqual(leds(self.segs, "Right Back"), list(range(100 + seg.USED_LEDS, 200)))
        extras = set(leds(self.segs, "Left Back", "Right Back"))
        for s in self.segs:
            if not s["n"].endswith(" Back"):
                self.assertFalse(extras & set(range(s["start"], s["stop"])), s["n"])      # no other segment reaches the extras


class Presets(unittest.TestCase):
    def setUp(self):
        self.segs = seg.layout()
        self.names = {s["n"] for s in self.segs}
        self.presets = seg.holiday_presets()
        self.tags = seg.holiday_tags()
        self.lists = seg.holiday_playlists(self.presets, self.tags)

    def test_ids_and_names(self):
        ids = [p[0] for p in self.presets] + [p[0] for p in self.lists]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & {seg.BOOT_PRESET, seg.BOOT_LAYOUT_PRESET})
        self.assertTrue(all(1 < i < 251 for i in ids))
        self.assertTrue(8 <= len(self.presets) <= 20)
        names = [p[1] for p in self.presets] + [p[1] for p in self.lists]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(len(n) <= 32 for n in names))

    def test_extras_are_black_in_every_preset(self):
        for pid, name, spec in self.presets:
            self.assertTrue(set(spec) <= self.names, (pid, set(spec) - self.names))
            for n in seg.back_names():
                self.assertEqual(spec[n]["col"], BLACK, (name, n))
                self.assertEqual(spec[n]["fx"], 0)
            lit = set(spec) - set(seg.back_names())
            self.assertFalse(any(n.endswith(" Back") for n in lit))
            # only soft segments reach the extras' LEDs: none of the lit segments overlap them
            extras = set(leds(self.segs, *seg.back_names()))
            for n in lit:
                s = next(x for x in self.segs if x["n"] == n)
                self.assertFalse(extras & set(range(s["start"], s["stop"])), (name, n))

    def test_payload_names_every_segment_and_is_an_api_call(self):
        for pid, name, spec in self.presets:
            p = seg.by.holiday_payload(pid, name, spec, self.segs)
            self.assertTrue(p["o"] and p["psave"] == pid)
            self.assertEqual([g["id"] for g in p["seg"]], [s["id"] for s in self.segs])
            self.assertEqual(sorted(self.segs[g["id"]]["n"] for g in p["seg"] if g["on"]), sorted(spec))
            self.assertNotIn("start", p["seg"][0])

    def test_only_soft_slow_built_in_effects(self):
        for pid, name, spec in self.presets:
            for n, g in spec.items():
                self.assertTrue(g["fx"] == 0 or g["fx"] in SOFT_EFFECTS, (name, n, g["fx"]))
                self.assertLessEqual(g["sx"], MAX_SPEED, (name, n))
                self.assertTrue(0 <= g["sx"] <= 255 and 0 <= g["ix"] <= 255 and 0 <= g["pal"] < 255)
                self.assertEqual(len(g["col"]), 3)
                self.assertTrue(all(len(c) == 3 and all(0 <= v <= 255 for v in c) for c in g["col"]))

    def test_twinkles_are_sparse_and_palette_moves(self):
        for pid, name, spec in self.presets:
            for n, g in spec.items():
                if g["fx"] == 74:
                    self.assertLessEqual(g["ix"], 110, (name, n))        # density: sparse sparkles, not a flickering wash
                if g["fx"] == 65:
                    self.assertTrue(g.get("o1"), (name, n))              # Palette stands still without "Animate Shift"
                    self.assertTrue(seg.with_extras(seg.by.holiday_payload(pid, name, spec, self.segs), spec, self.segs)
                                    ["seg"][self.by_name(n)]["o1"])

    def by_name(self, n):
        return next(s["id"] for s in self.segs if s["n"] == n)

    def test_every_lit_segment_is_used_and_trees_match(self):
        used = {n for _, _, spec in self.presets for n in spec}
        for n in self.names:
            self.assertIn(n, used, n)
        for pid, name, spec in self.presets:                        # a matched pair: whatever one tree shows, so does the other
            left = {n.replace("Left", "") for n in spec if n.startswith("Left")}
            right = {n.replace("Right", "") for n in spec if n.startswith("Right")}
            self.assertEqual(left, right, name)

    def test_playlists(self):
        self.assertEqual([p[1] for p in self.lists], ["Porch christmas", "Porch calm", "Porch red & green"])
        saved = [p[0] for p in self.presets]
        self.assertEqual(self.lists[0][2], saved)                    # the boot playlist has every pattern
        for pid, name, members in self.lists:
            self.assertTrue(members and set(members) <= set(saved), name)
        self.assertTrue(2 <= len(self.lists[1][2]) < len(saved))
        p = seg.by.playlist_payload(*self.lists[0], seg.SECONDS, seg.FADE)
        self.assertEqual(p["playlist"]["dur"], [300] * len(saved))
        self.assertEqual(p["playlist"]["transition"], [20] * len(saved))
        self.assertEqual(p["playlist"]["repeat"], 0)

    def test_boot_playlist_starts_with_the_layout_preset(self):
        m = seg.by.boot_members(self.lists[0][2])
        self.assertEqual(m[0], seg.BOOT_LAYOUT_PRESET)
        self.assertEqual(m[1:], self.lists[0][2][1:])

    def test_calm_playlist_has_only_gentle_effects(self):
        for pid in self.lists[1][2]:
            spec = next(p[2] for p in self.presets if p[0] == pid)
            for g in spec.values():
                self.assertLessEqual(g["sx"], 60)

    def test_night_schedule(self):
        c = seg.schedule_cfg(self.lists[0][0])
        self.assertEqual(c["if"]["ntp"], {"en": True, "tz": 5})
        on, off = c["timers"]["ins"]
        self.assertEqual((on["hour"], on["min"], on["macro"]), (16, 0, self.lists[0][0]))
        self.assertEqual((off["hour"], off["min"], off["macro"]), (6, 0, seg.OFF_PRESET))
        for t in (on, off):
            self.assertEqual((t["en"], t["dow"]), (1, 127))
        ids = [p[0] for p in self.presets] + [p[0] for p in self.lists]
        self.assertNotIn(seg.OFF_PRESET, ids)

    def test_json_is_well_formed(self):
        with open(seg.HOLIDAY_FILE) as f:
            data = json.load(f)["porch"]
        for p in data:
            self.assertEqual(set(p) - {"tags"}, {"name", "theme", "seg"})


if __name__ == "__main__":
    unittest.main()
