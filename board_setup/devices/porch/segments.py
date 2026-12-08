#!/usr/bin/env python3
"""Define the porch board's segments, save the Christmas presets and playlists, and make one the boot playlist.

    board_setup/devices/porch/segments.py [--host HOST] [--dry-run]

HOST defaults to wled-porch.local. Re-runnable. Run it after `provision` (which replaces the filesystem).
Standard library only. --dry-run prints the segments, presets and playlists and touches nothing.

The board has two 100-LED strands, each spiral-wrapped round a small Christmas tree beside the front door: "Left" on GPIO 18
(LEDs 0-99) is the tree left of the door, "Right" on GPIO 19 (LEDs 100-199) the tree right of it. Each strand starts at the
BOTTOM of its tree and spirals UP, so the LED index is the height along the spiral. The last EXTRA_LEDS of each strand are
spare LEDs draped down the back; they are never lit. Change USED_LEDS to move that boundary.

Everything else is shared with the backyard board (../backyard/segments.py): the same WLED mechanisms are used, see its
docstring. In short: the boot preset (1) and the boot layout preset (2) are saved from the live state and so keep the segments;
all other presets are API-call presets ("o":true) that name every segment; every segment except the two whole strands blends
with Add so an off segment's black cannot blank an overlapping one; the boot playlist is saved last and set as def.ps.

Preset ids: 100-.. patterns (holiday.json), playlists 120 (all, the boot playlist), 121 (calm), 122 (red & green),
130 (lights off, run by the night timer).

Schedule: the lights run from ON_HOUR (4 PM) until OFF_HOUR (6 AM) US Central time. The board gets NTP time (tz index 5 =
US Central, daylight saving included) and two daily WLED timers: ON_HOUR starts playlist 120, OFF_HOUR runs preset 130.
WLED timers fire only at their minute, so a reboot outside the window still powers up into the boot playlist.
"""
import argparse
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("backyard_segments", os.path.join(HERE, "..", "backyard", "segments.py"))
by = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(by)

STRAND_LEDS = 100
USED_LEDS = 88                 # the first LEDs of each strand that wrap the tree; the rest are the extras draped at the back
EXTRA_LEDS = STRAND_LEDS - USED_LEDS
RIGHT_START = 100
EXPECTED_LEDS = 2 * STRAND_LEDS
BLEND_ADD = by.BLEND_ADD
BOOT_PRESET = by.BOOT_PRESET
BOOT_LAYOUT_PRESET = by.BOOT_LAYOUT_PRESET
HOLIDAY_FILE = os.path.join(HERE, "holiday.json")
PRESET_BASE = 100              # the patterns are 100.., at most PRESET_LIMIT - 1
PRESET_LIMIT = 120
PLAYLISTS = [                  # (id, name, tag or None for every pattern); the first is the boot playlist
    (120, "Porch christmas", None),
    (121, "Porch calm", "calm"),
    (122, "Porch red & green", "redgreen"),
]
OFF_PRESET = 130               # {"on": false}, run by the night timer
ON_HOUR = 16                   # lights on 4 PM ...
OFF_HOUR = 6                   # ... until 6 AM
TZ_US_CENTRAL = 5              # WLED's timezone table index for CST/CDT
SECONDS = 30                   # each pattern shows this long
FADE = 2                       # seconds the crossfade between two patterns takes
BANDS = ("Bottom", "Middle", "Top")
BLACK = {"fx": 0, "sx": 0, "ix": 0, "pal": 0, "col": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]}


def thirds(start, used):
    """Three height bands (bottom, middle, top) tiling start .. start+used exactly, as (first LED, one past the last)."""
    cuts = [start + round(used * k / 3) for k in range(4)]
    return list(zip(cuts, cuts[1:]))


def layout():
    """The segments, in id order: [{"id", "n", "start", "stop", "bm"}]. Ids are the position in the list."""
    segs, extras = [], []
    for name, first in (("Left", 0), ("Right", RIGHT_START)):
        segs.append((name, first, first + USED_LEDS, 0))
        extras.append((name + " Back", first + USED_LEDS, first + STRAND_LEDS, BLEND_ADD))
    for name, first in (("Left", 0), ("Right", RIGHT_START)):
        for band, (a, b) in zip(BANDS, thirds(first, USED_LEDS)):
            segs.append(("%s %s" % (name, band), a, b, BLEND_ADD))
    segs += extras
    return [{"id": i, "n": n, "start": s, "stop": e, "bm": bm} for i, (n, s, e, bm) in enumerate(segs)]


def back_names():
    return [s["n"] for s in layout() if s["n"].endswith(" Back")]


def load(path=HOLIDAY_FILE):
    with open(path) as f:
        return json.load(f)["porch"]


def holiday_presets(path=HOLIDAY_FILE):
    """[(id, name, {segment name: {fx, sx, ix, pal, col}})]. The extras ('Left Back', 'Right Back') are added to every
    preset as solid black, so they are on, dark and harmless whatever the pattern does."""
    data = load(path)
    if PRESET_BASE + len(data) > PRESET_LIMIT:
        raise ValueError("holiday.json has too many presets: ids %d-%d are for them" % (PRESET_BASE, PRESET_LIMIT - 1))
    return [(PRESET_BASE + i, p["name"], {**p["seg"], **{n: BLACK for n in back_names()}}) for i, p in enumerate(data)]


def holiday_tags(path=HOLIDAY_FILE):
    """{preset id: set of tags}"""
    return {PRESET_BASE + i: set(p.get("tags", [])) for i, p in enumerate(load(path))}


def holiday_playlists(presets, tags):
    """[(id, name, [preset ids])]: all patterns in file order, then the themed subsets."""
    return [(pid, name, [p[0] for p in presets if tag is None or tag in tags[p[0]]]) for pid, name, tag in PLAYLISTS]


def with_extras(payload, spec, segs):
    """holiday_payload sends only fx, sx, ix, pal and col. Add the effect options a pattern asks for: "o1" (Palette needs
    "Animate Shift" on to move at all; the API does not load an effect's defaults)."""
    names = {s["id"]: s["n"] for s in segs}
    for g in payload["seg"]:
        if g["on"] and spec[names[g["id"]]].get("o1") is not None:
            g["o1"] = bool(spec[names[g["id"]]]["o1"])
    return payload


def schedule_cfg(on_preset):
    """The /json/cfg fragment for the night schedule: NTP in US Central, and the on and off timers (every day, all year)."""
    daily = {"en": 1, "min": 0, "dow": 127, "start": {"mon": 1, "day": 1}, "end": {"mon": 12, "day": 31}}
    return {"if": {"ntp": {"en": True, "tz": TZ_US_CENTRAL}},
            "timers": {"ins": [{**daily, "hour": ON_HOUR, "macro": on_preset}, {**daily, "hour": OFF_HOUR, "macro": OFF_PRESET}]}}


def apply(host, segs, presets, lists):
    """Push the layout, the boot presets, the patterns and the playlists. Same steps as the backyard board."""
    b = by.Board(host)
    info = b.req("/json/info")
    if info["leds"]["count"] != EXPECTED_LEDS:
        raise SystemExit("%s has %d LEDs, this layout is for %d (2 x 100)" % (host, info["leds"]["count"], EXPECTED_LEDS))
    mine = {BOOT_PRESET: {"Boot"}, BOOT_LAYOUT_PRESET: {"Boot layout"}}
    mine.update({pid: {n} for pid, n, _ in presets})
    mine.update({pid: {n} for pid, n, _ in lists})
    mine[OFF_PRESET] = {"Lights off (night timer)"}
    have = b.presets()
    for pid, names in mine.items():
        got = have.get(str(pid), {}).get("n")
        if got is not None and got not in names and not (pid >= PRESET_BASE and got.startswith("Porch")):   # renamed patterns are ours
            raise SystemExit('preset %d on the board is "%s", not "%s"; not overwriting it' % (pid, got, sorted(names)[0]))

    # 1. The layout (segments are created in id order; any extra old segments are deleted).
    current = len(b.req("/json/state")["seg"])
    state = [{"id": s["id"], "n": s["n"], "start": s["start"], "stop": s["stop"], "bm": s["bm"], "on": s["bm"] == 0,
              "sel": s["id"] == 0, "grp": 1, "spc": 0, "of": 0} for s in segs]
    state += [{"id": i, "stop": 0} for i in range(len(segs), current)]
    b.req("/json/state", {"on": True, "seg": state})
    live = [g for g in b.req("/json/state")["seg"] if g.get("len", 0) > 0 or g["stop"] > g["start"]]
    got = [(g["id"], g["n"], g["start"], g["stop"], g["bm"]) for g in live]
    want = [(s["id"], s["n"], s["start"], s["stop"], s["bm"]) for s in segs]
    if got != want:
        raise SystemExit("the board's segments are not what was sent:\n  got  %s\n  want %s" % (got, want))

    # 2. Boot preset 1 keeps the layout over a reboot.
    b.req("/json/state", {"on": True, "psave": BOOT_PRESET, "n": "Boot", "ib": True, "sb": True})
    b.wait("the boot preset", lambda p: [(g.get("id"), g.get("n")) for g in p.get(str(BOOT_PRESET), {}).get("seg", [])
                                            if g.get("stop", 0) > 0] == [(s["id"], s["n"]) for s in segs])

    # 3. The patterns and the non-boot playlists (API-call presets), written only where they differ.
    items = [(pid, with_extras(by.holiday_payload(pid, name, spec, segs), spec, segs)) for pid, name, spec in presets]
    items += [(pid, by.playlist_payload(pid, name, members, SECONDS, FADE)) for pid, name, members in lists[1:]]
    items.append((OFF_PRESET, {"on": False, "o": True, "psave": OFF_PRESET, "n": "Lights off (night timer)"}))
    b.save_all(items, b.presets())

    # 4. The boot playlist: show its first pattern, save the live state (layout included) as preset 2, then the playlist
    #    that starts with preset 2, and make it the board's power-up preset.
    pid, name, members = lists[0]
    b.req("/json/state", {"on": True, "ps": members[0], "transition": FADE * 10})
    for _ in range(10):
        time.sleep(1)
        if b.req("/json/state").get("ps") == members[0]:
            break
    else:
        raise SystemExit("preset %d did not load" % members[0])
    b.req("/json/state", {"on": True, "psave": BOOT_LAYOUT_PRESET, "n": "Boot layout", "ib": True, "sb": True})
    b.wait("the boot layout preset", lambda p: [(g.get("id"), g.get("n"), g.get("start"), g.get("stop")) for g in
                                                 p.get(str(BOOT_LAYOUT_PRESET), {}).get("seg", []) if g.get("stop", 0) > 0]
           == [(s["id"], s["n"], s["start"], s["stop"]) for s in segs])
    boot = by.boot_members(members)
    b.req("/json/state", by.playlist_payload(pid, name, boot, SECONDS, FADE))
    b.wait("playlist %d (%s)" % (pid, name), lambda p: p.get(str(pid), {}).get("playlist", {}).get("ps") == boot)
    b.req("/json/cfg", {"def": {"ps": pid, "on": True}})
    if b.req("/json/cfg")["def"]["ps"] != pid:
        raise SystemExit("the board did not take playlist %d as its boot preset" % pid)
    b.req("/json/cfg", schedule_cfg(pid))
    cfg = b.req("/json/cfg")
    want = schedule_cfg(pid)
    if [(t["hour"], t["macro"], t["en"]) for t in cfg["timers"]["ins"][:2]] != [(t["hour"], t["macro"], t["en"]) for t in want["timers"]["ins"]] \
            or not cfg["if"]["ntp"]["en"] or cfg["if"]["ntp"]["tz"] != TZ_US_CENTRAL:
        raise SystemExit("the board did not take the night schedule")
    return pid


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--host", default="wled-porch.local")
    ap.add_argument("--dry-run", action="store_true", help="print the segments and presets; touch nothing")
    a = ap.parse_args(argv)
    segs = layout()
    presets = holiday_presets()
    lists = holiday_playlists(presets, holiday_tags())
    if a.dry_run:
        for s in segs:
            print("%2d  %-14s LEDs %3d-%-3d (%d)%s" % (s["id"], s["n"], s["start"], s["stop"] - 1, s["stop"] - s["start"],
                                                       "" if s["bm"] == 0 else "  blend Add"))
        for pid, name, spec in presets:
            print("preset %3d %-30s %s" % (pid, name, ", ".join("%s=fx%d/sx%d" % (n, g["fx"], g["sx"])
                                                               for n, g in spec.items() if n not in back_names())))
        for pid, name, members in lists:
            print("playlist %3d %-22s presets %s (%d s each, %d s fade)" % (pid, name, members, SECONDS, FADE))
        print("schedule: playlist %d at %02d:00, preset %d (off) at %02d:00, US Central" % (lists[0][0], ON_HOUR, OFF_PRESET, OFF_HOUR))
        print("boot: playlist %d, starting with preset %d (the layout) in place of %d" % (lists[0][0], BOOT_LAYOUT_PRESET,
                                                                                   lists[0][2][0]))
        return 0
    start = apply(a.host, segs, presets, lists)
    by.Board(a.host).req("/json/state", {"on": True, "ps": start})
    print("done on %s: %d segments, presets %s, playlists %s; running playlist %d (the boot playlist)" % (
        a.host, len(segs), ", ".join(str(p[0]) for p in presets), ", ".join(str(p[0]) for p in lists), start))
    return 0


if __name__ == "__main__":
    sys.exit(main())
