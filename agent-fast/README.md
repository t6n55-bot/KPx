# Faster 3D LUT and grain

A test build of the card's agent (`KPHB/AGENT.KPH`) with new pixel loops. **Not tried on a camera yet**, and not in the
card zip or on the web page. Nothing is flashed: without this file on the card the camera is as before.

    python3 agent-fast/build.py            # needs LLVM (clang, lld); writes agent-fast/AGENT.KPH
    python3 agent-fast/check.py            # needs: pip install unicorn numpy

Keep the old `KPHB/AGENT.KPH`, copy the new one in its place, restart the camera. To go back, copy the old one back.

## What was slow, what is new

| | Before | Now |
|---|---|---|
| 3D LUT | Every pixel pair whose colour differs from the one before is interpolated | Each colour is interpolated once, then read from a table (64 MB of RAM, filled as colours come up) |
| Grain | Table read, multiplication and clamp per pixel | One table read per pixel, four pixels at a time |
| Instructions per pixel, LUT | 56 | 12 (57 for a colour seen for the first time) |
| Instructions per pixel, grain | 11 | 7 |

`check.py` runs the old and the new code in an ARM emulator, with the agent moved in memory as the loader does it. The
pictures are the same, byte for byte, for the loops and for the agent's whole function for a still.

**The time on the camera is not measured.** Instructions are not seconds: the table is large and its reads often miss the
cache, more so in noisy high-ISO pictures. The first picture after a change of LUT also has to empty the table. The
agent's own `lut bench` uses random colours, the worst case for the table; time real photos instead.

If the 64 MB cannot be had, every pair is interpolated as before. On the KP, 316 MB in one piece were free in live view
and a still needs about 57 MB (notes of [sinu0/pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw)).

`build.py` works with one build of the agent only and checks its SHA-256. With the agent's source at hand, move
`fast_lut` and `fast_grain` in there instead.

## Kolmogorov-Arnold network (KAN) instead of the 3D LUT?

As software: no. Four branches need 32 table reads and 128 multiplications per pixel, more than the interpolation.

As hardware: open. The method was drawn up for the K10D's RESCON unit, whose addresses do not exist on the KP. But firmware 1.31
names the registers of an image unit (IIP) with loaders, colour matrices (`CSC`), six tables (`LUT` A to F), a blender and stores
to SDRAM: the parts a KAN needs. Not known: the size and form of the tables, the speed, whether the unit is free during a still,
and how to start it safely.

Fit to three KPx LUTs, RMSE of 255 over random RGB colours (floating point, short training, no rounding to the hardware's formats):

| LUT | None | 1 pass | KAN, 1 branch | KAN, 4 branches |
|---|---|---|---|---|
| film, P02 | 15.9 | 11.9 | 9.2 | 2.8 |
| film, P03 | 10.6 | 7.9 | 6.6 | 2.4 |
| modern, P00 | 9.0 | 7.6 | 4.5 | 2.8 |

GPL-2.0, like the agent.
