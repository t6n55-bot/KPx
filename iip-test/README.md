# IIP test

A small app for the card that sends test pictures through the curves of the KP's image unit (IIP), checks the result and takes the
time. It answers whether a KAN on that unit is worth building: [KAN-IIP.md](../agent-fast/KAN-IIP.md).

**Never tried on a camera.** Checked in an ARM emulator with the firmware's own code around the job; the unit itself was a model
there. Not part of the card zip.

- Firmware 1.31 only; with another one it does nothing.
- No flashing, no registers written by the app: it sends the job the factory test `shell_CAP_Lut` sends, to the firmware's own service.
- It writes `KPHB/IIPTEST.TXT` and `KPHB/IIPTEST.BIN` on the card, nothing else.
- If the unit does not answer within 4 seconds, the app stops and says so. Then take the battery out.

## Use

1. Build it: `python3 iip-test/build.py` (needs LLVM). Copy `IIPTEST.KPH` to `KPHB/APPS/` on a card with KPx.
2. Add this to the end of `KPHB/APPS.INI` (`.KPHB` is right):

       [IIP test]
       bin=C:\KPHB\APPS\IIPTEST.KPHB
       cat=tools
       warn=1
       desc=for developers: times the image unit. may freeze the camera

3. Leave live view, wait until the card light is off, open the KPx menu, mods, tools, IIP test, OK.
4. Send back `IIPTEST.TXT` and `IIPTEST.BIN`.

## What it reports

| Line | Question |
|---|---|
| 1 curves | Does the job work at all? Three different curves, 8 bit, every byte compared |
| 2 speed, 8 bit | Time for 6 megapixels, mean of 5, and that times 4 for a whole picture |
| 3 steps | Does the unit draw a line between two of the 1024 entries (INTERPOLATED) or drop the low bits (CUT)? Tried with the values in the lower and in the upper bits: one of the two says "no match" |
| 4, 5 speed | The same time with 12 and 16 bit, as a KAN needs between its steps |

The time runs from sending the job to the app noticing its end, so it can be a few milliseconds too long.

A whole KAN needs several such runs; its matrices are not timed here.

## Check

    python3 iip-test/check.py MAIN.BIN      # main.bin of firmware 1.31, not part of KPx; needs unicorn and numpy

GPL-2.0, like the launcher.
