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
| the other `.c` files | the apps in `APPS/` |
| `kphb_api.h`, `kpx_theme.h`, `font8x16.h` | shared by all |

## No camera firmware in this repository

Ricoh's firmware is not ours to publish, not even in pieces. `tools/no_firmware.py` looks for it in the whole history, also inside zip files.
Switch its check before every push on, once per clone:

    git config core.hooksPath .githooks

GitHub runs the same check after each push, as a second net. Small pieces are found only with the real firmware at hand:
`python3 tools/no_firmware.py --firmware main.bin`.

The launcher (`MENU.KPH`) is in `../launcher/src/`.

Created and maintained with the help of agentic ai coding tools.
