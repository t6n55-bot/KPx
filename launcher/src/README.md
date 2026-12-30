# Launcher source

The source of the KPx launcher menu, the one `launcher/menu.wasm` and the card's `MENU.KPH` are built from.

**Licence: GPL-2.0** (`LICENSE` here). The launcher and its headers are from
[sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw), changed for KPx in December 2026 (the looks, mods and
settings tabs, the themes, the logo). `font8x16.h` is DejaVu Sans Mono Bold (Bitstream Vera licence).

Build the preview (needs clang with the WebAssembly target, and lld):

    python3 launcher/src/sim/build_sim.py launcher/menu.wasm

Then bring the addresses and the checksum in `launcher/editor-data.mjs` up to date, run it, and compare with
`node launcher/editor-check.mjs`; `node launcher/nav-check.mjs` checks the moves (UP/DOWN in a ring, the wheels).
`node launcher/paper-check.mjs` compares the print papers with looks built from your own firmware file.
The card's `MENU.KPH`: `python3 launcher/src/build.py`, then into `2-install/KPHB/` of `web/kp-card.zip`.
