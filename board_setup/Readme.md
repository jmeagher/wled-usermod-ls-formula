# ESP32-C6 board setup

How to put WLED plus the LS Formula usermod on an ESP32-C6 board, repeatably. Written from a real install on 2026-11-12.

**Short version** (board plugged in over USB, macOS or Linux):

```sh
cp .wled.secrets.example .wled.secrets && chmod 600 .wled.secrets   # once; then put your WiFi in it
board_setup/c6-install.sh all --name "Desk" --mdns desk \
    --strip type=ws2812,order=grb,pin=7,len=50
```

That builds the firmware, flashes it, writes the WiFi/name/LED-strip configuration and waits for the board to answer at `http://desk.local`.

The rest of this file explains what that does and the C6-specific traps.

## What was installed

| | |
|---|---|
| Board | ESP32-C6FH4 (QFN32), revision v0.2, **4 MB flash** (embedded in the package), no PSRAM, native USB (USB-Serial/JTAG) |
| WLED | `main` at commit `fffa05a` (2026-11-06), the commit this usermod is tested against. `main` is required: no WLED release supports the C6 yet |
| PlatformIO env | `lsf_esp32c6_4MB` (defined in [`platformio_override.sample.ini`](../platformio_override.sample.ini)), which extends WLED's `esp32c6dev_4MB` |
| Result | 88% of the app partition, 28.7% of RAM; effects **LS Formula 1** to **4** appear in the effect list |

## C6-specific notes

1. **Check the flash size first; it picks the environment.** The repo's older `lsf_esp32c6` env extends `esp32c6dev_8MB`, whose partition table does not fit a 4 MB chip. Find out what you have:

   ```sh
   ~/.platformio/penv/bin/python ~/.platformio/packages/tool-esptoolpy/esptool.py \
     --port /dev/cu.usbmodem1101 flash_id        # look for "Detected flash size"
   ```

   | Flash | Environment |
   |---|---|
   | 4 MB | `lsf_esp32c6_4MB` (this guide) |
   | 8 MB | `lsf_esp32c6` |

   Use PlatformIO's own Python for esptool (`~/.platformio/penv/bin/python`): a system `python3` will fail with `No module named 'rich_click'`.

2. **Keep the WLED checkout outside this repository.** `scripts/dev-setup.sh` clones WLED into `./.wled`, inside the usermod tree. PlatformIO treats the usermod (`symlink://`) as a library and scans everything below it, which hides WLED's own `lib/wled_ADCmanager` and `lib/wled_espnow`. The build then dies with:

   ```
   wled00/wled.h:119:12: fatal error: wled_ADCmanager.h: No such file or directory
   ```

   `c6-install.sh` clones WLED to `~/.cache/wled-ls-formula/WLED` instead (override with `WLED_DIR`) and refuses a `WLED_DIR` inside the repo. Stock WLED builds and CI are unaffected because they check the two repositories out side by side.

3. **Native USB means the port is `/dev/cu.usbmodemXXXX`** (macOS) or `/dev/ttyACM0` (Linux), and it re-enumerates on reset. If upload cannot connect, hold **BOOT**, tap **RESET**, release **BOOT**, then retry.

4. **The default LED data pin is GPIO 7** (`-D DATA_PINS=7`). Change the pin and LED count in the WLED UI (*Config > LED Preferences*) to match your wiring; no rebuild needed.

5. **WLED writes to serial only a little** (`Ada` at boot), so a quiet console is normal. Do not use it as a health check; use the web UI.

## Steps in detail

Requirements: `git`, `node`/`npm`, `python3` and [PlatformIO](https://platformio.org/) (`pio`) on `PATH`.

The installer has four actions. `all` is the other three in order, and it checks your provisioning options first, so a typo fails in a second rather than after the build.

```sh
board_setup/c6-install.sh build                       # fetch the pinned WLED, build the web UI, compile
board_setup/c6-install.sh flash                       # bootloader + partition table + app
board_setup/c6-install.sh provision OPTIONS...        # WiFi, names, LED strips (see below)
board_setup/c6-install.sh all OPTIONS...              # build + flash + provision
PORT=/dev/cu.usbmodem1101 board_setup/c6-install.sh flash   # name the port instead of auto-detecting
```

Variables: `PORT`, `WLED_REF` (commit or tag), `WLED_DIR`, `ENV_NAME` (e.g. `lsf_esp32c6` for an 8 MB board).

For a completely clean install (wipes saved WLED settings and presets, and any leftover filesystem from a previous firmware), erase first:

```sh
cd ~/.cache/wled-ls-formula/WLED && pio run -e lsf_esp32c6_4MB -t erase
```

Then run `flash` and `provision` (an erase removes the configuration too). The board may need the BOOT/RESET sequence from note 3 after an erase.

## Provisioning: WiFi, names and LED strips

`provision` writes the device's configuration straight into its filesystem partition (WLED's `cfg.json`, `wsec.json` and `presets.json`), so there is no access-point step and no rebuild. It only touches the filesystem partition, so it takes a few seconds and can be repeated at will. **Each run replaces the whole configuration, including saved presets and any formulas stored on the board.**

### Secrets: `.wled.secrets`

Local, gitignored, never passed on the command line or printed:

```ini
WIFI_SSID=my-home-network       # the network the board should join
WIFI_PASSWORD=...               # 8-63 characters, or empty for an open network
AP_PASSWORD=...                 # the board's own access point; 8-63 characters
```

Format: one `KEY=VALUE` per line. A `#` at the start of a line, or after whitespace following an unquoted value, begins a comment. Put a value in single or double quotes if it contains ` #` or leading/trailing spaces (`WIFI_PASSWORD="a #b"`); a value that starts with `#` must be quoted. If a password is silently cut at a `#`, that is why.

The file must not be readable by group or others (`chmod 600 .wled.secrets`): `provision` refuses to use it otherwise, unless you pass `--allow-insecure-secrets`.

Without `AP_PASSWORD` the access point keeps WLED's default password (`wled1234`) and you get a warning. Use `--secrets PATH` for another file or `--no-wifi` to skip the home WiFi.

**Security notes.** WLED's JSON API and the scripts here (`apply.sh`, `tools/lsfx.py`) talk plain, unauthenticated HTTP on your LAN: anyone on the network can change the lights or upload formulas. `provision` sets no settings PIN and no OTA lock; if you need them, configure them in WLED's Security settings afterwards. `--out DIR` writes the generated files, passwords included, with mode 0600 (and creates `DIR` with 0700).

### Safety checks before flashing

Before `provision` replaces the filesystem it (1) checks that the application on the board looks like WLED (it searches the app image for WLED's default access-point name and password strings) and refuses otherwise, unless you pass `--force`; and (2) copies the board's current filesystem partition to `~/.cache/wled-ls-formula/backups/littlefs-<MAC>-<timestamp>.bin` (`--backup-dir` changes the directory). The backup is private (0600) because it holds the old WiFi password; to restore it, `esptool.py write_flash <fs offset> <file>`. A failed backup stops the run before anything is written. After flashing, `provision` also checks that the board reports the configured WiFi network. (WLED's API does not report which network it actually joined; answering at `HOST.local` is the evidence that it joined one.)

### Options

| Option | Meaning |
|---|---|
| `--name NAME` | WLED server name shown in the UI and apps (1-32 characters) |
| `--mdns HOST` | local DNS name; the board answers at `HOST.local` (lowercase letters, digits, hyphens) |
| `--ap-ssid SSID` | the board's own access-point name (default `WLED-AP`) |
| `--strip SPEC` | one LED strip; repeat for more strips on the same board |
| `--dry-run` | validate and print the result (passwords hidden); touch nothing |
| `--out DIR` | also save the generated files to `DIR` (they contain passwords); implies `--dry-run` |
| `--force` | flash even if the application on the board is not recognised as WLED |
| `--backup-dir DIR` | where the old filesystem is saved before it is replaced |
| `--allow-insecure-secrets` | use a secrets file that other users can read (only warns) |
| `--no-verify` | do not wait for the board on the network afterwards |

A strip is `pin=N,len=N` plus optional `type=` (default `ws2812`) and `order=` (default `grb`), and `reversed=yes`:

| Key | Values |
|---|---|
| `type` | `ws2812` (also WS2813/WS2815 clones), `ws2813`, `ws2811`, `ws2811_400`, `apa106`, `sk6812` (RGBW) |
| `order` | `grb`, `rgb`, `brg`, `rbg`, `bgr`, `gbr` |
| `pin` | GPIO 0 to 23. GPIO 12 and 13 are refused (they are the USB port); 4, 5, 8, 9 and 15 are strapping pins and give a warning |
| `len` | number of LEDs. At most 4096 in total and 8 strips on a C6 |

A 2D panel is a strip with `matrix=WxH` instead of `len=` (the LED count is W×H):

| Key | Meaning |
|---|---|
| `matrix` | panel size, e.g. `32x8`. It must be the first `--strip` (WLED puts the panel at LED 0 and plain strips after it); only one per board |
| `vertical` | `yes` (default): LED numbers run down the columns; `no`: along the rows |
| `serpentine` | `yes` (default): the data line zig-zags; `no`: every column or row runs the same way |
| `bottom`, `right` | `yes` if LED 0 is at the bottom, or at the right (both default `no`: top-left) |

To find the right flags, light the logical corners (`i` array on segment 0: LEDs 0, W-1, W*(H-1), W*H-1 in red, green, blue, white). They must show up top-left, top-right, bottom-left, bottom-right.

```sh
# One strip: 50 WS2812 in GRB order on GPIO 7
board_setup/c6-install.sh provision --name "Desk" --mdns desk --strip type=ws2812,order=grb,pin=7,len=50

# Two strips on one board
board_setup/c6-install.sh provision --name "Shelf" --mdns shelf \
    --strip type=ws2812,order=grb,pin=7,len=50 --strip type=sk6812,order=grb,pin=6,len=30

# Look before you flash
python3 board_setup/provision.py --name Desk --mdns desk --strip pin=7,len=50 --dry-run
```

Each strip becomes one WLED output (LEDs numbered consecutively, strip 1 first) **and** one segment, named `Strip N (GPIO pin)`, in a boot preset (preset 1, applied at power-up). So every strip can be given its own effect and colours from the start.

Before writing anything, `provision` reads the chip and prints its MAC address (`board: ESP32 MAC ... firmware present`), so you can see which physical board it is about to change. If the bootloader or the application is missing (a blank board), it stops and tells you to run `flash` first, or to use `all`. `provision` on its own is for boards that already have the firmware.

When it finishes, `provision` waits up to 90 s for `http://<mdns>.local` and checks that the name, LED count and strip settings the board reports match what you asked for, and that the answering device's MAC is the chip it just wrote (so a different WLED device with the same name or address is caught). If it cannot reach the board it says so and exits non-zero. The files were still written; look for the board in your router's client list.

Adding a chip type or another board is a one-line change to the `LED_TYPES` or `BOARDS` table at the top of `board_setup/provision.py`. `python3 -I -m unittest discover -s tests` covers the validation and the generated files.

## Per-device setup

**`bar`**: a 32×8 WS2812 panel on GPIO 18 plus a 50-LED strip on GPIO 19. Its panel starts at the bottom-right (checked with the corner test above):

The Bar needs the **`lsf_esp32c6_4MB_longtext`** firmware environment: WLED limits a segment name to 64 characters, the Scrolling Text effect shows the segment name, and the Happy Hour message is 84 characters. That environment raises the limit to 96 (`-D WLED_MAX_SEGNAME_LEN=96`). WLED's web UI still limits a name field to 64 characters, so change these texts through `apply.sh` (or the JSON API), not by retyping the name in the UI.

```sh
ENV_NAME=lsf_esp32c6_4MB_longtext board_setup/c6-install.sh all --name Bar --mdns wled-bar --ap-ssid wled-bar \
    --strip pin=18,matrix=32x8,bottom=yes,right=yes --strip pin=19,len=50
board_setup/devices/bar/apply.sh                            # then the presets below (defaults to wled-bar.local)
```

`apply.sh` saves three presets. None of them stores the brightness, so the slider stays manual:

| Preset | |
|---|---|
| 1 **"Birdie's Bar"** | the boot preset: what the board shows after power-up, and after Happy Hour ends. Has quick-load label `BB`, which makes it a "scene" in the touch controller's preset list |
| 2 "Happy Hour sign" | the same display with the message "Birdie's Bar, Happy Hour specials available now. Ask your server about our specials.", and **red and green added to the sparkles** on both the panel and the strand |
| 3 **"Happy Hour"** | a playlist: runs preset 2 for **4 hours** (`HAPPY_HOUR_SECONDS`, default 14400), then switches to preset 1 |

Start Happy Hour by choosing preset 3 in WLED (or `curl -X POST http://wled-bar.local/json/state -H 'Content-Type: application/json' -d '{"ps":3}'`). If the board loses power during Happy Hour it starts in preset 1 again, and the 4 hours are not resumed. The playlist's timer does not advance while the display is switched off.

All the text scrolls at twice the original speed (Scrolling Text speed 214 for the main text and 235 for the long message: one column every 83 ms and 66 ms).

Each display preset has three segments:

| Segment | What it shows |
|---|---|
| 0, the 32×8 panel (named after its text: "Birdie's Bar") | Scrolling Text in light blue. The text is the segment's name |
| 1, "Sparkles", the same panel | [`bar_sparkles.lsf`](../examples/bar_sparkles.lsf), blended over the text with mode *Add*: about 8 yellow, white or pink sparkles at once. In Happy Hour, custom slider 1 is 255, which adds red and green |
| 2, the strand on GPIO 19 | built-in *Colortwinkles*: many more sparkles than the panel. Normally the palette "Colors Only" (yellow, white, pink). In Happy Hour it uses the custom palette [`happy_hour_palette.json`](devices/bar/happy_hour_palette.json) (yellow, white, pink, red, green), uploaded by `apply.sh` as `/palette0.json` (palette id 200), and spawns sparkles more often |

After a reboot the brightness is the board's default (128) until you move the slider.

**`backyard`**: two 100-LED WS2812 strands, "Star" on GPIO 18 and "Tree" on GPIO 19 (plugged in at the top of each shape). `board_setup/devices/backyard/segments.py` (defaults to `wled-backyard.local`; give the IP address if mDNS is slow) defines 28 segments, saves test presets and playlists, and makes the boot preset (1) keep the layout across reboots. Re-runnable; run it after `provision`. `--dry-run` prints everything, `--step-seconds N` sets the time per test step (default 4).

| Segments | LEDs | Notes |
|---|---|---|
| 0 `Star`, 1 `Tree` | 0-99, 100-199 | the whole strands |
| `Star Top-Left`, `Lower-Left`, `Upper-Right`, `Upper-Left`, `Lower-Right`, `Top-Right` | 6 to 16 each | the star's **outline**: the outer legs of the five lines. A point is the two legs that meet at a corner; the top point wraps round the strand's ends, so it is two segments |
| `Star Inner 1`-`5` | 4 to 6 each | the inner pentagon: the middle of each line (the interior crossing pieces) |
| `Star Line 1`-`5` | about 20 each | the five lines in hanging order (1 = top to lower left) |
| `Tree Body` / `Tree Ornament` | 100-181 / 182-199 | the tree shape and the 18 spare LEDs bundled at the top |
| `Tree Tier 1 L`, `Tier 1 R`, `Tier 2 L`, `Tier 2 R` | 8-13 each | a tier's two halves are not contiguous on the strand, so each is two segments: switch both on |
| `Tree Tier 3`, `Tree Base` | 38 and 17 | tier 3 includes the base; the base is the bottom edge only |
| `Tree Left`, `Tree Right` | 33 and 31 | `Left` is the strand's first side (from the plug) down to the base, `Right` the way back up; `Left` + `Base` + `Right` cover the body |

The boundaries are the `STAR_SEGMENTS` and `TREE_SEGMENTS` tables at the top of the script. They were fetched from the live board (2026-11-26) after being tuned by hand, so they leave a few gaps and touch by an LED in places. Edit a number, run it again, watch the test playlist. Colours show where each piece is: the outline test gives each point its own colour, `outline+inner` lights every LED in two colours (a dark LED is a gap).

Test presets 10-14 (star), 20-27 (tree) and 29 (both strands), and playlists **40** `Backyard test: star`, **41** `Backyard test: tree` and **42** `Backyard test: all`, which the script leaves running. Start one with `curl -X POST http://HOST/json/state -H 'Content-Type: application/json' -d '{"ps":41}'`.

**Holiday playlists** (presets 50-63 for the star, 64-67 for UCLA, 70-81 for the tree, defined in `board_setup/devices/backyard/holiday.json`): Christmas (red, green, white, gold) and Thanksgiving (orange, amber, burgundy, brown) patterns made only of WLED's built-in effects and palettes, all soft: slow Colortwinkles (the same fading twinkle the bar uses), Twinklefox, Twinkleup, Fairytwinkle, Candle, and slow Breathe, Fade and colour drifts. No blinking, strobing, heartbeat or chases. Each preset names all 28 segments and turns off the ones it does not use, so only one strand is lit at a time. Between them they use every segment: both whole strands, the outline as a whole and point by point, the inner pentagon, the lines singly and in groups, the tree body, ornament, left/base/right, and each tier.

| Playlist | Plays |
|---|---|
| **43** `Backyard holiday` | every Christmas, Thanksgiving and UCLA pattern, mixed, with the UCLA ones spaced through it. **This is the boot playlist** |
| **44** `Backyard christmas` | the Christmas patterns only |
| **45** `Backyard thanksgiving` | the Thanksgiving patterns only |
| **46** `Backyard UCLA colors` | the four UCLA patterns, star only (the tree stays dark) |

**UCLA patterns** (presets 64-67, star only): UCLA Blue `#2774AE` and UCLA Gold `#FFD100`, the university's official colours from [brand.ucla.edu](https://www.brand.ucla.edu/identity/colors), in the same soft effects as the others. UCLA Athletics' own "True Blue" is published only in sources that disagree (`#2D68C4`, `#0072CE`, `#0073CF`), so the brand-site values are used. To change them edit the `ucla` entries in `holiday.json`.

Playlists 43-45 alternate a star pattern with a tree pattern, 30 seconds each with a 2 second crossfade, and repeats forever. Pick one on the board's Presets page or with `curl -X POST http://HOST/json/state -H 'Content-Type: application/json' -d '{"ps":44}'`. Edit `holiday.json` and re-run `segments.py` to change the patterns.

**Boot.** The board starts playlist 43 at power-up (`def.ps` in its config). WLED keeps segments only in a preset saved from the live state, and a preset cannot hold both segments and a playlist or start a playlist, so the script saves preset 2 `Boot layout` from the live state while the first pattern shows: it looks like that pattern and carries the whole layout. Playlist 43 plays preset 2 in the place of that first pattern, so after a power cut the segments come back as the playlist starts. The board's preset 1 `Boot` is also a layout preset. If you change the layout, re-run the script so presets 1 and 2 follow.

**Overlapping segments.** WLED draws every segment in id order and an *off* segment still paints black, which would blank an overlapping segment that is on. So every segment except the two whole strands uses blend mode Add (`"bm":2`; black adds nothing). Keep that when you add segments. Presets for these segments should be saved as API calls (`"o":true`, as the test presets are) so that loading one never rewrites the layout: a preset saved from the live state with `"sb":true` stores the whole layout and deletes any segment it does not list. Only the boot preset is saved that way. Segment limit on a C6 is 64.

**`porch`**: two 100-LED WS2812 strands, each spiral-wrapped round a small Christmas tree beside the front door: "Left" on GPIO 18 (LEDs 0-99) is the tree left of the door, "Right" on GPIO 19 (LEDs 100-199) the tree right of it. Each strand starts at the **bottom** of its tree and spirals **up**, so the LED index is the height. The last 12 LEDs of each strand are extras draped down the back and are never lit.

```sh
board_setup/c6-install.sh all --name Porch --mdns wled-porch --ap-ssid wled-porch \
  --strip type=ws2812,order=grb,pin=18,len=100 --strip type=ws2812,order=grb,pin=19,len=100
board_setup/devices/porch/segments.py        # defaults to wled-porch.local; --host IP, --dry-run
```

`segments.py` reuses the backyard script's mechanisms (boot presets 1 and 2 keep the layout, Add blend on every sub-segment, API-call presets that name every segment, each write checked on the board so weak Wi-Fi is survived, the boot playlist set through `def.ps`) and is re-runnable. Set `USED_LEDS` (88) at its top to move the boundary between the tree and the extras.

| Segments | LEDs | Notes |
|---|---|---|
| 0 `Left`, 1 `Right` | 0-87, 100-187 | the whole used strands (normal blend) |
| `Left Bottom`, `Left Middle`, `Left Top` | 0-28, 29-58, 59-87 | height bands (thirds) of the left tree |
| `Right Bottom`, `Right Middle`, `Right Top` | 100-128, 129-158, 159-187 | the same for the right tree |
| `Left Back`, `Right Back` | 88-99, 188-199 | the extras: every preset sets them to solid black and no other segment covers them |

Patterns are presets 100-109 in `board_setup/devices/porch/holiday.json`, in red, green, warm white and gold. They use only two kinds of motion: a slow, sparse fading twinkle (Colortwinkles, the effect the bar's "Birdie's Bar" strand uses, at a lower speed and density) and gradual colour shifts (Fade, Palette with *Animate Shift*, Aurora, Noise 2). No Twinklefox, Twinkleup, Fairytwinkle, Candle, Colorwaves or Breathe: they pulse, flicker or flash. Both trees show the same pattern, often with mirrored colours. Playlists, 30 seconds a pattern with a 2 second crossfade: **120** `Porch christmas` (every pattern; **the boot playlist**, its first step is preset 2 `Boot layout`), **121** `Porch calm` (warm white and gold, and the aurora), **122** `Porch red & green`.

**Schedule**: lit from 4 PM until 6 AM US Central. `segments.py` turns on NTP (timezone index 5, US Central, daylight saving included) and sets two daily WLED timers: 16:00 starts playlist 120, 06:00 runs preset 130 `Lights off (night timer)` (`{"on":false}`). WLED timers fire only at their minute and are not checked at boot, and the boot playlist still powers the lights on, so a reboot or power cut between 6 AM and 4 PM leaves them lit until the next 6 AM. The board needs Wi-Fi/internet once after boot to get the time (a reboot is needed the first time NTP is enabled). Change `ON_HOUR`/`OFF_HOUR` in `segments.py` to move the window.

## Per-device effects

A device can carry its own LS Formula effects and start in them. These live in `board_setup/devices/<name>/`: an `apply.sh` that uploads the formulas, saves presets and playlists, and sets the boot preset where the device has one.

**Fall and Christmas are both installed on the mantle and on the MBR door, at the same time.** The usermod has only 4 formula slots, so a season does not get slots of its own. Instead the formulas take their colours from the segment's palette (`pal()`), and a preset picks the palette:

| Palette | Colours | Used by |
|---|---|---|
| `christmas` (palette id 200) | red and green, alternating over the 16 palette slots | the Christmas presets |
| `fall` (palette id 199) | rust, orange, amber, gold and brown | the Fall presets |

`apply.sh` uploads both ([`devices/palettes/`](devices/palettes/)) as `/palette0.json` and `/palette1.json`, and refuses to replace a different palette that is already there. The shared logic (uploads, saving presets, playlists, waiting until WLED has really written them) is in [`devices/lib.sh`](devices/lib.sh). The formulas are in [`examples/`](../examples/README.md#the-palette-set-fall-and-christmas).

**`mbr-door`** (`board_setup/devices/mbr-door/apply.sh`, defaults to `mbr-door.local`). The boot preset (2) is the **Fall** playlist; the Christmas playlist (8) is started by choosing it in WLED. Slots: 0 `palette_drops.lsf`, 1 `palette_twinkle.lsf`, 2 `end_flames.lsf`, 3 `palette_fill.lsf`.

| Preset | Look | Formula, palette, P1 |
|---|---|---|
| 3 **Falling Leaves** | about 10% of the LEDs are green dots that slowly wander a few pixels; 2-3 pixel autumn leaves spawn at the middle about once a second and fall to either end in about 4 s, passing behind the green dots | drops, fall, 128 |
| 4 **Autumn Twinkle** | every LED swells and fades on its own 6-12 s cycle in a fall colour | twinkle, fall, 255 |
| 5 **End Flames** | a crackling fire. The main fire starts at both ends and drifts toward the centre (about 3 px/s); thin wisps peel off it and drift all the way to the centre (the top); a few small bright pops near the ends | `end_flames.lsf` (no palette) |
| 9 **Autumn Fill** | rust rises from both ends to the middle, drains, then amber does the same | fill, fall |
| 2 **"Fall patterns"** | playlist of 3, 4, 5 and 9, 2 minutes each. The boot preset | |
| 6 **Christmas Fall** | red and green drops fall from the middle to both ends over a faint red/green glow | drops, christmas, 0 |
| 7 **Christmas Twinkle** | every LED swells and fades on its own 4-9 s cycle in red or green | twinkle, christmas, 0 |
| 10 **Christmas Fill** | red rises from both ends to the middle, drains, then green does the same | fill, christmas |
| 8 **"Christmas"** | playlist of 6, 7 and 10, 2 minutes each | |

```sh
board_setup/devices/mbr-door/apply.sh                       # defaults to mbr-door.local
board_setup/devices/mbr-door/apply.sh 192.0.2.50          # or give an address
SECONDS_PER_PATTERN=5 board_setup/devices/mbr-door/apply.sh    # a fast rotation, to see every pattern
```

To settle on one pattern, make its preset the boot preset (for example 3 for the leaves) in the WLED UI under *Config > LED Preferences > Boot preset*, or with `curl -X POST http://HOST/json/cfg -d '{"def":{"ps":3}}'`.

**`mantle`** (`board_setup/devices/mantle/apply.sh`, defaults to `wled-mantle.local`; or give an address). It works on a strand of any length and refuses to overwrite a preset it does not own (the ids below, with another name). The boot preset is **not** changed. Slots: 0 `palette_twinkle.lsf`, 1 `palette_chase.lsf`, 2 `palette_garland.lsf`, 3 `palette_fill.lsf`.

| Christmas | Fall | Look |
|---|---|---|
| 20 Christmas Twinkle | 30 Autumn Twinkle | every LED swells and fades, in red or green / a fall colour |
| 21 Christmas Chase | 31 Autumn Chase | 6 px bands of two colours marching along the strand |
| 23 Garland Sway | 33 Autumn Garland | slow waves of two colours, like a swag of lights |
| 24 Christmas Fill | 34 Autumn Fill | the first colour rises from both ends to the middle, drains, then the second colour |
| 22 **"Christmas"** | 32 **"Fall"** | a playlist of the four, 2 minutes each (`SECONDS_PER_PATTERN`) |

Preset 1 **"Fall Colors"** is also installed: WLED's built-in Plasma effect (speed 70, intensity 177) in the built-in Orangery palette, on the mantle's boot preset. It is not a formula and not in a playlist. It carries the quick-load label `FC`, which lists it as a "scene" in the touch controller's preset picker (playlists count as scenes on their own; a plain preset needs the label). It replaces provision's default "Boot" preset in that slot, but not a preset someone else made there.

The script leaves the Fall playlist running. Start either with `curl -X POST http://HOST/json/state -H 'Content-Type: application/json' -d '{"ps":22}'` (22 Christmas, 32 Fall on the mantle; 8 Christmas on the door).

**Why not WLED's built-in effects?** Some of these could be built-ins with a palette (Twinklefox for the twinkle, *Palette* or *Colorwaves* for the garland, *Fire 2012* with Mirror for the flames), and that would free slots. They were left as formulas: the formulas keep the exact look the boards already had, and the slot budget is no longer a limit because the seasons share slots. A built-in can be added as one more preset with no change to the scripts.

**Run `apply.sh` after `provision`**: provisioning replaces the whole filesystem, which removes formulas and presets. Preview a formula with no hardware first (`build/lsf_cli FILE -n 50 -t 5000 -f 1`; `-t` is the time in ms). The drops (989 bytes) and flames (1009 bytes) formulas are close to the 1024-byte source limit, and comments count.

**Saving a playlist through the API.** WLED only writes a playlist to `presets.json` when the request is shaped exactly like the one its own web UI sends: `{"playlist":{...,"r":false,...},"on":true,"o":true,"psave":N,"n":"name"}`. Leaving out `on` and `r` made WLED start the playlist but never save it, with no error.

## First boot without provisioning

If you flashed only the firmware, WLED has no WiFi credentials and starts its own access point:

1. Join the WiFi network **`WLED-AP`**, password **`wled1234`**.
2. Open `http://4.3.2.1`. Under *Config > WiFi Setup*, enter your home network's name and password and save; the board reboots and joins it. (Find its new address from your router, or try `http://wled-<last digits of the MAC>.local`.)
3. In *Config > LED Preferences*, set the LED type, data pin (default 7) and LED count.
4. Open the effect list: **LS Formula 1** to **LS Formula 4** are the usermod's slots.

## Verify the usermod

```sh
python3 tools/lsfx.py <board-address> info
python3 tools/lsfx.py <board-address> push 0 examples/rainbow_wave.lsf --name "Rainbow Wave" --activate
```

`info` lists the slots, their cost and the speed estimate. See the top-level [README](../README.md#use) for the rest of the tool.

## Updating

- **New usermod code only:** `board_setup/c6-install.sh build` then `flash`. The build picks up this working tree directly, and a firmware flash leaves the configuration alone.
- **Changed WiFi, names or strips:** just rerun `provision`; no rebuild.
- **New WLED:** set `WLED_REF` to the commit or tag. This usermod is only tested against the pinned commit; CI's nightly `main` job is the early warning for API changes.
- Formulas and presets stored on the board survive a firmware flash, but not `provision` or the erase step, which replace the filesystem.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `No module named 'rich_click'` | Ran esptool with the system Python; use `~/.platformio/penv/bin/python` |
| `fatal error: wled_ADCmanager.h` | WLED checkout is inside the usermod tree; see note 2 |
| `Couldn't locate module` | In `custom_usermods`, a URL or `symlink://` entry must be on its own line |
| Upload cannot connect | BOOT/RESET sequence (note 3); try another USB cable (some are charge-only) |
| Boots but no `WLED-AP` network | Wait ~30 s; if still missing, run the erase step and reflash |
