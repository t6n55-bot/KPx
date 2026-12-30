# KPx version history

What changed in each version, newest first. All versions are for Pentax KP firmware **1.31** only. The card files of the
newest version are on the [KPx web page](https://t6n55-bot.github.io/KPx/). To update a card, build the looks again and copy the whole
`2-install` folder to it.

## 1.00 (30 December 2026)

**Looks**

- New look set **films 2**: twelve more films, from Kodak UltraMax 400 to Double-X. It needs only the KP firmware zip.
- New look set **custom**: a look from any set for each Custom Image preset, chosen in *settings › custom look set*.
- *film*: Natural, Vibrant and Cross Processing have their Photoshop LUTs again. The three films that 0.96 had put there are now in
  *films 2*.
- Print papers work in *films 2* too. Each film set keeps its own choice.

**Launcher**

- A new look set, strength or print paper is loaded when the launcher closes. You no longer select the Custom Image again by hand.
- Tabs in the order looks, settings, mods; the settings are in groups.
- The front wheel works as UP/DOWN, the rear wheel as LEFT/RIGHT (the other way round in 0.96).
- OK is only for check boxes and for opening or starting something. Values change with LEFT/RIGHT.
- The launcher opens where it was closed.

**Manual**

- Every look on one example photo, and a new chapter, *All Looks at a Glance*.
- The side tabs of the PDF are links.

**Updates since the release, same version number (30 December 2026)**

- With 3D LUTs off, a look that is a 3D LUT alone now shows the camera's own look in every set. Before, *luts* showed a neutral picture.
  Switching 3D LUTs on or off loads the look in use again when the launcher closes.
- The USB texts in the launcher now say that KPx opens its own PTP connection with both settings, *debug* and *stock*.
- The README and the manual name the modern looks that come from the Sigma Merrill Custom Firmware.
- The Film Guide in the manual is now called Looks Guide.
- The source of all programs on the card is in `card-src/`, and the GPL-2.0 licence is in the repository.
- Corrected free space on the card: about 16 MB on cards up to 32 GB, about 40 MB on larger ones.

**Not tried on a camera yet:** *films 2* and its print papers, Natural in *film* with 3D LUTs on, *custom* with another print paper, LUT
quality *fast*, and the 3D LUTs off change above. Reports are welcome as an [issue](https://github.com/t6n55-bot/KPx/issues).

0.97 and 0.99 were test versions on the way to 1.00. They were never on the web page.

## 0.96 (28 December 2026)

- **3D LUTs are faster**: about 2.5 s per shot instead of more than 4 s. The new setting **LUT quality** offers *fast*, *balanced* (the
  start) and *precise*.
- **Print paper**: each colour negative of the *film* set on eight papers, chosen per preset.
- Three more films: Vision3 250D, Ektachrome 100 and Ektachrome cross-processed.
- UP and DOWN go round in the menu, and the two control wheels work in it.

## 0.95 (25 December 2026)

- The film grain setting stands at the right edge of each preset's entry.
- New texts in the launcher. The looks are described without repeating the preset's name.
- Long film names are shortened in EXIF so that the grain is always named.

## 0.9 (25 December 2026)

- **Film grain** for each Custom Image preset: off, weak or strong, small or large. JPEGs only.
- **Look in EXIF**: each JPEG names its film, strength and set. It can be switched off in the settings.
- The launcher opens with **AF mode + +/-** by default. GREEN with another button can still be chosen.
- The look set with Photoshop's LUTs is now called *luts*. Looks of this set built for an older version have
  to be built again.
- Menu text editor for the launcher, and the launcher's source code.

## 0.8 (21 December 2026)

- **Hotkey** setting: choose which buttons open the launcher.
- A red *Untested! Proceed with caution!* box asks before apps and mods that drive the focus motor, the stabiliser or the movie encoder.
- OK on a preset selects it, and the camera switches once, when the launcher closes.
- The USB settings are one entry.
- Live view no longer shows through the launcher.
- The card folders are named after the steps: `1-unlock`, `2-install`, `uninstall`.

## 0.7 (20 December 2026)

- The Custom Image presets, with the look each one has, are in the looks tab. The info tab is gone.
- A star in the theme's accent colour marks the 3D LUT looks.
- New chapter in the manual: every app and camera mod, with its values and limits.

## 0.6 (20 December 2026)

- **Launcher preview**: try the menu in the browser.
- **Auto launch**: the launcher can open by itself after power-on. Off by default.
- OK on a preset selects that Custom Image in the camera.
- Each special look has its own tone curve instead of the one of Bright.
- Doom can be started from the launcher. Its files are not included.
- Uninstall steps in the README and the manuals.

## 0.5 (19 December 2026)

- The loader **checks for firmware 1.31** and stops on anything else.
- One mods tab for all apps and camera mods, by topic. All 15 apps of [pentax-kp-fw](https://github.com/sinu0/pentax-kp-fw) are in it.
- New menu themes: signal yellow and mixed.
- The KPx manual: on the web, as PDF and as EPUB.
- The card no longer has to be empty or formatted.

## 0.33 (15 December 2026)

The first public version:

- The launcher, loaded from the SD card. Nothing is flashed.
- The look sets *film*, *modern*, the special looks and the 3D LUTs, built from your own files on the web page or with one command. Strength
  from 0 to 100 %.
- 3D LUTs on JPEGs, about 4.4 s per shot.
