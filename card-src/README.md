# Source of the programs on the card

The loader, the agent, the patcher and the apps of `web/kp-card.zip` (`2-install/KPHB`). Nothing here is flashed.

**Licence: GPL-2.0** (`LICENSE` at the top level). The files are from [sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw),
changed for KPx in December 2026: film looks, 3D LUTs, grain, print papers and the look in EXIF in the agent, the themes and
keys of the apps, the loader and the patcher. `usbconn.c` and `font8x16.h` are unchanged. `kplut.h` is based on
[shaunsingh/sigma-dp2m-cfw](https://github.com/shaunsingh/sigma-dp2m-cfw), MIT License; the notice is in the file.
`font8x16.h` is DejaVu Sans Mono Bold (Bitstream Vera licence).

    python3 card-src/build.py            # needs LLVM (clang, lld); writes card-src/out/
    python3 card-src/build.py --check    # also compares the result with web/kp-card.zip

With Homebrew clang 23.1.7 every program comes out byte for byte as on the card; another version can give other bytes.

| File | On the card |
|---|---|
| `loader.c` | `LOADER.BIN`: starts at power-on, loads the others |
| `agent.c`, `kplut.h`, `kpgrain.h`, `kpx_exif.h` | `AGENT.KPH`: looks, 3D LUTs, grain, USB; `../agent-fast/` adds its faster pixel loops |
| `patcher.c` | `PATCHER.KPH`: the mods |
| `lvtime.c`, `check_lvtime.py` | a test, not on the card: see below |
| the other `.c` files | the apps in `APPS/` |
| `kphb_api.h`, `kpx_theme.h`, `font8x16.h` | shared by all |

## Live view timing (`lvtime.c`, a test, not on the card)

Can the image unit put a film look on the live view? This app measures how long 1 to 4 runs per frame take, how long the
camera itself needs the unit in each frame, and whether the live view keeps its rate meanwhile. It works on a
picture of its own; the live view does not change, but may stutter during the test. Nothing is flashed.

**Result (one KP, firmware 1.31, 31 December 2026): no.** The 3D LUT part of a look cannot run on the image unit in live view this way.
The Custom Image part works there.

- **Measured:** the unit's busy bit was set in all 200 looks at the start and never seen clear in 120 frames, so this second version did not
  start the unit, and there are no times of a run in live view. For about half of each frame other tasks had the processor and the app could not
  look. The first version made the firmware's run call, in two tries, and it never came back; the live view went on. The live view had about
  35 new pictures per second in two measurements, 23 and 20 in the two others.
- **Why, from the firmware's code (read, not tried):** the bit (register +0xD4, bit 0) means "in use", not "working": set at the first start, cleared when
  the last user leaves. The live view's resizing (`FrontResizePipeService`) takes the unit when the stream starts and keeps it between frames.
- **Sharing does not help:** the unit has two slots with one user each. The run call (`0x40723F9C`) always asks for slot 1, which is the one the
  live view keeps, together with an output block that our run needs too. A shared run (context +0xB4 = 2) would wait there without a limit.
- **Not tried:** slot 2, which the firmware uses for plain resizing only, and making the live view let go after each frame, which means patching it.

To run the test again:

    python3 card-src/build.py lvtime                     # card-src/out/APPS/LVTIME.KPH
    python3 card-src/check_lvtime.py main.bin            # the app with the firmware's code in an emulator (about 1 min)

1. Copy `LVTIME.KPH` to `KPHB/APPS/` on the card and add to `KPHB/APPS.INI`:

       [Live view timing]
       bin=C:\KPHB\APPS\LVTIME.KPHB
       bg=1
       cat=live
       warn=1
       desc=image unit speed, about 1 min in live view, see LVTIME.TXT

2. Start it in the launcher (in the red box RIGHT, then OK: *cancel* is chosen at first), close the launcher, switch still live view on (not movie) and leave the camera alone for 90 seconds:
   no other app, no photo. A photo interrupts the test, which then starts again.
3. Read `KPHB/LVTIME.TXT`. It ends with `done`. The launcher goes on showing the app as running, although it has ended.

If the unit is hardly ever free, the file says so and ends with `done` after a few seconds of measuring: that is a result too. If it ends with
`starting`, the firmware's run call did not come back: take no photo, switch the camera off.

If the picture freezes, or the file says that the unit did not answer, switch the camera off and take the battery out for a moment. The
file then ends with the test that was running.

The launcher (`MENU.KPH`) is in `../launcher/src/`.

Created and maintained with the help of agentic ai coding tools.
