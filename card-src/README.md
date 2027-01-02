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
| the other `.c` files | the apps in `APPS/` (`afread.c` is a test, not on the card) |
| `kphb_api.h`, `kpx_theme.h`, `font8x16.h` | shared by all |

## AFREAD: what the AF sensor measures (a test, not on the card yet)

`afread.c` reads the results of the viewfinder AF while the camera works, and suggests a value for AF Fine Adjustment (C4, 23).
The idea is from [savoche/pentax-k1-mod](https://github.com/savoche/pentax-k1-mod) (MIT License) for the K-1; the code is new, as the KP's
addresses, screen and keys are different. It only reads: no motor moves, no setting changes, nothing is flashed.

Build it with `python3 card-src/build.py afread`, copy `card-src/out/APPS/AFREAD.KPH` to `KPHB/APPS/` on the card, next to the other apps,
and add to `KPHB/APPS.INI` (with the B, as the entries there):

    [AF read]
    bin=C:\KPHB\APPS\AFREAD.KPHB
    bg=1
    cat=focus
    warn=1
    desc=AF sensor readings and fine adjustment, test, see AFREAD.TXT

1. Tripod, a flat target with fine detail, the centre AF point, widest aperture. Start the app, close the launcher.
2. Live view: focus with its contrast AF, then turn the lever to MF, so that the lens stays there. Leave live view.
3. Half press the shutter for 1 to 2 seconds, three times. The result stands on the rear screen for 6 s.
4. Steps 2 and 3 again: at least three rounds. Then enter the value in the camera's menu and measure once more; it should now be near 0.

**Not tried on a real camera yet.** `card-src/check_afread.py main.bin` runs the app in an emulator together with the firmware's own AF code:
the objects are made by the AF processor's start-up code, and readings, lens, correction and sensor lines agree with its own functions.
Open until somebody tries it: whether the readings are always fresh (the caches of two CPUs) and the sign of the value.

Files: `AFREAD.TXT` (each half press, and the readings of all 85 fields), `AFLINES.BIN` (the sensor's lines of the last half press: two exposures of
2020 16-bit values; lines of 2 x 96, 2 x 32, 2 x 70 and 2 x 42, one half per half of the lens).

What the K-1 mod does with these readings, and where it is in the KP 1.31:

| K-1 mod | KP |
|---|---|
| reading of the chosen point, 1/256 mm | `*(*(0x402058B4) + 0x178) + 0xB8`; here also each of the 85 fields: `+ 0x24 + 4 * i` |
| 2.45 units a step (measured) | 2.5 units (code: 0x400981F0) |
| value in use | `*(0x40205858)`: +0x31 on, +0x32 value |
| stores a value for the lens ("Apply One") | 0x40731C28; not used yet |
| gives a value to the AF processor at once (zoom points) | 0x406D3C94; not used yet |
| focal length | `*(*(0x40205878) + 0x1C) + 0xC`, 1/8 mm |

The next steps, once the readings are confirmed on a camera: store the value from the app, rounds by itself, values by focal length for zooms.
For moving subjects KPx already has a setting: "AF.C Sensitivity" in the launcher.

## No camera firmware in this repository

Ricoh's firmware is not ours to publish, not even in pieces. `tools/no_firmware.py` looks for it in the whole history, also inside zip files.
Switch its check before every push on, once per clone:

    git config core.hooksPath .githooks

GitHub runs the same check after each push, as a second net. Small pieces are found only with the real firmware at hand:
`python3 tools/no_firmware.py --firmware main.bin`.

The launcher (`MENU.KPH`) is in `../launcher/src/`.

Created and maintained with the help of agentic ai coding tools.
