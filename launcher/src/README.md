# Launcher source

The source of the KPx launcher menu, the one `launcher/menu.wasm` and the card's `MENU.KPH` are built from.

**Licence: GPL-2.0** (`LICENSE` here). The launcher and its headers are from
[sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw), changed for KPx in December 2026 (the looks, mods and
settings tabs, the themes, the logo). `font8x16.h` is DejaVu Sans Mono Bold (Bitstream Vera licence).

Build the preview (needs clang with the WebAssembly target, and lld):

    python3 launcher/src/sim/build_sim.py launcher/menu.wasm

Then bring the addresses and the checksum in `launcher/editor-data.mjs` up to date, run it, and compare with
`node launcher/editor-check.mjs`.

Build the card's launcher (needs clang, lld and the LLVM tools):

    python3 launcher/src/build.py

This writes `launcher/src/MENU.KPH`; it goes into `web/kp-card.zip` as `2-install/KPHB/MENU.KPH`. Replace it there after
every change to the source. The one in the zip is built with Ubuntu clang and LLD 18.1.3; another version gives other
bytes from the same source. Its SHA-256:

    7850aec53670452698a802759d37dc1c55996422b49da2938d1effad5d94f2ff
