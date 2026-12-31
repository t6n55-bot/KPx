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

The launcher's **LUT quality** says how the LUT is put on. The launcher writes the choice to `KPHB/LUTSIZE.CFG`; the agent reads it
at the start and when the setting changes. No file, or anything else in it, means *balanced*, also `fast` of KPx 1.00.

| Value | How | Off by |
|---|---|---|
| balanced | the camera's image unit (below); for a LUT without an `.IIP` file a 16 MB table, blue and red difference 7 bits each | about 1 level of 255 on average on pale colours; the table: 2 levels at most |
| precise | a 64 MB table of graded colours, 8 bits each | exact |

If the memory for the table cannot be had, every pair is interpolated as before.

The smaller grain table changes brightness by 1 level of 255 at most. Strength and size of the grain stay the same.

## The camera's image unit (`unit.h`)

With LUT quality *balanced* the camera's image unit puts the LUT on the main picture instead of the processor. The unit
has no 3D LUT; four runs, each matrix, 3 curves, matrix, 3 curves, matrix, are added up and imitate one.

Measured on one KP with firmware 1.31, 24 MP, 31 December 2026 (32 photos of one evening, no freeze, 4 of 4 self-checks exact):

| | Without grain | With grain |
|---|---|---|
| 16 MB table (*balanced* of KPx 1.00) | about 1.2 s | 2.4 to 2.6 s |
| image unit | 0.57 and 0.58 s | 1.5 to 1.7 s |

How long the table takes should depend on the number of different colours in the photo; the unit's time should not. Live view and
bursts were tried on the same camera, without problems.

Each LUT needs a file of numbers, `Pnn.IIP`. `tools/film-units.zip` has those of the film looks, the papers and *modern*, made from the film
pack of sigma-dp2m-cfw (MIT). For Photoshop's LUTs the web page works them out in the browser (`tools/kpunit_fit.wasm`) and `tools/build_looks.py`
on the computer (about 12 seconds of one processor core per LUT, needs a C compiler). For other LUTs:

    python3 tools/kpunit.py card /Volumes/CARD/KPHB      # Pnn.LUT -> Pnn.IIP where it is missing, also for the print papers
    python3 tools/kpunit.py check /Volumes/CARD/KPHB     # how close they are (needs numpy)

After a change of `kpunit_fit.c`, `python3 tools/kpunit.py wasm` builds the browser's version.

It is close to the LUT, not equal: on pale colours, the most common in photos, about 1 level of 255 off on average, where
the 16 MB table is about 0.6 off; strong colours are further off (99 % below 4 to 9 levels, depending on the look). When a file is missing or belongs to another `.LUT`, the agent
uses the 16 MB table. `KPHB/UNIT.TXT` gets a line per photo: which way, the time, and the result of the self-check. If the camera ever
freezes, take the battery out; LUT quality *precise* switches the unit off.

`python3 agent-fast/check_unit.py main.bin P06.LUT` (`main.bin`: from your own firmware file) runs the unit's code in the emulator, with
the unit itself imitated, also with a unit that does not answer or gives wrong values.

## The check

`check.py` runs the old and the new code in an ARM emulator, with the agent moved in memory as the loader does it. *precise*
must equal the old loop byte for byte; the 16 MB and 4 MB (*fast*, no longer offered) tables must equal the same rounding done in numpy. It also covers the
switch between the sizes, the setting file, a still without memory for the table, and the tone tables of *custom* (against
`tools/kpfilms.py`). `check.py fast` runs one part (`none`, `balanced`, `fast`, `precise`, `custom`, `other`).

GPL-2.0, like the agent.

Created and maintained with the help of agentic ai coding tools.
