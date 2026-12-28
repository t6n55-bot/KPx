# Faster 3D LUT and grain

The pixel loops of the card's agent (`KPHB/AGENT.KPH`), which put the 3D LUT and the film grain on a still. `build.py`
adds them to the agent of KPx 0.95; the result is in `web/kp-card.zip`. Nothing is flashed.

    git show d84cbf9:web/kp-card.zip > old.zip                                          # KPx 0.95
    unzip -p old.zip 2-install/KPHB/AGENT.KPH > agent-fast/AGENT-base.KPH
    python3 agent-fast/build.py            # needs LLVM (clang, lld); writes agent-fast/AGENT.KPH
    python3 agent-fast/check.py            # needs: pip install unicorn numpy

`build.py` works with that one build of the agent only and checks its SHA-256.

## What it does

| | KPx 0.95 | Now |
|---|---|---|
| 3D LUT | Every pixel pair whose colour differs from the one before is interpolated | Each colour is interpolated once, then read from a table that fills up as colours come |
| Grain | 256 noise steps; table read, multiplication and clamp per pixel | 64 noise steps in a 16 KB table; one table read per pixel |
| Order | The whole picture gets the LUT, then the grain | Eight rows at a time get both |

## LUT quality

The launcher's **LUT quality** is the size of the colour table. Brightness is always kept in full; the blue and red
differences are rounded in the two smaller tables. The launcher writes the choice to `KPHB/LUTSIZE.CFG`; the agent reads it
at the start and when the setting changes. No file, or anything else in it, means *balanced*.

| Value | Table | Blue and red difference | Off by at most |
|---|---|---|---|
| fast | 4 MB | 6 bits each | 4 levels of 255 |
| balanced | 16 MB | 7 bits each | 2 levels |
| precise | 64 MB | 8 bits each | exact |

*fast* has not been tried on a camera yet. If the memory for the table cannot be had, every pair is interpolated as before.

The smaller grain table changes brightness by 1 level of 255 at most. Strength and size of the grain stay the same.

## The check

`check.py` runs the old and the new code in an ARM emulator, with the agent moved in memory as the loader does it. *precise*
must equal the old loop byte for byte; *balanced* and *fast* must equal the same rounding done in numpy. It also covers the
switch between the sizes, the setting file, and a still without memory for the table. `check.py fast` runs one part
(`none`, `balanced`, `fast`, `precise`, `other`).

GPL-2.0, like the agent.

Created and maintained with the help of agentic ai coding tools.
