# Faster 3D LUT and grain

The pixel loops of the card's agent (`KPHB/AGENT.KPH`), which put the 3D LUT and the film grain on a still. `build.py`
adds them to `AGENT-base.KPH`; the result is in `web/kp-card.zip`. Nothing is flashed.

    python3 agent-fast/build.py            # needs LLVM (clang, lld); writes agent-fast/AGENT.KPH
    python3 agent-fast/check.py            # needs: pip install unicorn numpy

`AGENT-base.KPH` is the agent of KPx 0.95 with `looks.patch`: it knows the look sets *films 2* (`KPHB/FILMS2`) and *custom*
(`KPHB/CUSTOM.CFG`: a look of any set for each preset). For *custom* it puts the look's colour matrix on the preset's own, and
fits the look's tone table to the preset's tone curve (`KPHB/FILMS/CURVES.BIN`, written by `tools/build_looks.py`). With 3D LUTs
off, a look that is a 3D LUT alone is the camera's own look. `card-src/agent.c` is the source with the patch already in it;
`card-src/build.py` builds it. `build.py` works with that one build of the agent only
and checks its SHA-256.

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
switch between the sizes, the setting file, a still without memory for the table, and the tone tables of *custom* (against
`tools/kpfilms.py`). `check.py fast` runs one part (`none`, `balanced`, `fast`, `precise`, `custom`, `other`).

GPL-2.0, like the agent.

Created and maintained with the help of agentic ai coding tools.
