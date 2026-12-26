# The KP's image unit (IIP) and a KAN in place of the 3D LUT

Read from firmware 1.31 by disassembly. Nothing here has run on a camera.

- **code**: read in the firmware
- **emulator**: seen when that piece of firmware runs in an ARM emulator (the unit itself is not emulated)
- **guess**: fits the rest, not shown

## Short answer

The KP has the parts: three-channel curves and matrices in hardware, from memory to memory, with a ready-made firmware call.
A KAN of four branches comes within about 1 level (RMSE, of 255) of the KPx LUTs on photo colours. Open: the speed, and whether
the curves can be used twice in one run. Both need a test on a camera.

## The unit

| What | Where | Source |
|---|---|---|
| Registers | `0x20080000` | code |
| Curve tables | `0x24100000`, 0x6000 bytes: A +0, B +0x2000, C +0x4000, D +0x1000, E +0x3000, F +0x5000 | code, emulator |
| Curves | 6 tables of 1024 entries, one 16-bit value per 32-bit word; the limits in the set-up are 15 bit signed | code, emulator |
| Curve input | 8, 10 or 12 bit. How 12 bits map to 1024 entries (interpolated or cut) | code; mapping unknown |
| Matrices (`CSC`) | 4 units, each 4 x 4, 15 bit signed, 0x1000 = 1.0; the fourth input is a constant (offset) | code |
| Picture formats | YCbCr and RGB, 8 bit, 12 bit packed (3 bytes for 2 pixels) or 16 bit. `FrameLut` takes 8 to 8, 8 to 12, 12 to 8, 12 to 12, 12 to 16 and 16 to 12 | code |
| Other parts | 3 loaders, spatial filter, affine, blender, `GPC` (small arithmetic unit), stores | code |

The parts are wired by port numbers, chosen per run: `0`-`2` loaders, `0x0E` store to memory, `0x20` matrix 0, `0x22` curves (three
channels), `0x23` curves (one channel), `0x26` GPC, `0x28`/`0x29` blender.

## Firmware calls

| Address | Name | Path | Used by |
|---|---|---|---|
| `0x403C00E0` | `FrameLut` | loader, curves, store | the message `0x10E0002` of `FrameOperationPipeService`; the only sender found is the factory test `shell_CAP_Lut` (`0x409EE8C0`) |
| `0x403C1310` | `ColorSpaceConvert` | loader, matrix 0, curves, store | no caller found |
| `0x403C1A80` | `ConvertYCbCrToRgb` | loader, matrix 0, store | two callers, one of them for the DNG thumbnail |

No entry in the debug shell was found for `shell_CAP_Lut`, so a script cannot start it. An app from the card can call these functions.

## A KAN on it

One branch is: matrix, three curves, matrix, three curves, matrix. The branches are added up.

- **One run per branch** if the curves work as two sets of three (A C E and B D F) on ports `0x22` and `0x23`. **Guess**: the
  firmware uses A, C, E for three channels and B for one, and never both ports in one run.
- **Otherwise two or three runs per branch**, with 12 or 16 bit pictures in between, in strips to save memory. This needs only the path of
  `ColorSpaceConvert`.

### How close it gets

Fit to three KPx LUTs with 12-bit steps, 129 knots per curve, matrices rounded to 1/4096, result rounded to 8 bit.
RMSE of 255; in brackets the error that 95 % of the colours stay below (worst channel). Photo colours: four sample pictures, held out
from the fit. The LUT was interpolated trilinearly, the camera does it tetrahedrally.

| LUT | Colours | No LUT | 1 x (matrix, curves) | 2 branches | 4 branches |
|---|---|---|---|---|---|
| films P02 | photos | 5.4 (15) | 3.9 (11) | 1.9 (5) | 0.9 (3) |
| films P02 | all RGB | 15.9 (47) | 7.7 (21) | 4.6 (13) | 2.3 (6) |
| films P03 | photos | 4.8 (14) | 2.4 (6) | 1.5 (4) | 1.0 (3) |
| films P03 | all RGB | 10.7 (31) | 5.3 (14) | 3.3 (9) | 2.3 (6) |
| modern P00 | photos | 2.0 (6) | 1.8 (5) | 1.3 (4) | 0.9 (2) |
| modern P00 | all RGB | 9.0 (25) | 5.4 (16) | 3.5 (10) | 3.0 (8) |

Longer chains without branches (3 or 4 stages) were worse than four branches; 6 stages did not converge. The fits ran 22 seconds each, so
longer ones may do better. Each LUT needs its own fit, on a computer, stored on the card.

## Before it is worth building

1. **Speed.** [iip-test](../iip-test/README.md) is an app for this: `FrameLut` on its own buffers with known curves, checked and timed. The unit has to beat
   the [colour table](README.md), which gives exactly the LUT's colours.
2. **Both curve sets in one run.** Not in that app: it needs a chain the firmware never builds, ports `0x22` and `0x23` chained through a matrix.
3. **Sharing.** The firmware uses the unit for resizing and colour conversion. Its own calls wait for each other; a direct access
   to the registers would not.
