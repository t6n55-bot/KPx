# Pictures for a manual

## Which kind

| To show | Use |
|---|---|
| Where a part or button is | photo or line drawing with numbers, and a table that explains them |
| What a screen looks like | a real screenshot, cropped to what matters |
| The order of things | a row of three to five small drawings with arrows |
| A decision | a small yes/no diagram |
| What a setting changes | the same subject before and after, side by side |
| How things connect | boxes and lines, with the names printed on the connections |

Use what the project already has first: screenshots, product photos, icons, CAD views, simulator output. Ask the user for
photos you cannot take, and say exactly which ones ("the back with the cable plugged in, from above, on a plain surface").
Do not present a generated or drawn picture as a photo or a real screenshot; a redrawn screen is captioned as a diagram.

## Screenshots

Use an example account and example data, one window size and one theme for the whole manual, at double resolution if you can. Then
crop and mark them:

```bash
.venv/bin/python <skill>/scripts/annotate_image.py raw/settings.png images/settings.png \
    --crop 0,0,1200,800 --mark 120,80 --mark 400,220 --box 300,180,520,260 --cover 900,20,1180,60
```

Positions are pixels of the original. Look at the result: markers belong beside a control, not on its label. `--cover`
hides private details with a solid block. In the text, refer to the numbers: "Press **Save** (2)".

## Drawings in SVG

Start from the four in the starter's `images/`: `parts.svg` (numbered parts), `steps.svg` (a sequence), `screen.svg`
(a screen), `decision.svg` (yes or no). Keep one style in the whole manual:

- `viewBox` 620 wide for full width, 300 for a picture beside steps. In a 620 drawing, text needs `font-size` 17 or more
  to be readable at A5 (118 mm); in a 300 drawing beside steps, 17 as well.
- Line widths 2 to 3, one accent colour (that of `manual.json`), otherwise black, white and light grey.
- Set colours and fonts as attributes on the elements, not with CSS classes: the page's styles do not reach into the file.
  Use `font-family="Helvetica, Arial, 'Liberation Sans', sans-serif"`.
- Leave room around text: another computer's font may be a little wider.
- Never tell things apart by colour alone. Many readers print in black and white.
- The background is transparent. Drawings are shown on white, the cover picture on the cover colour, so draw that one in light
  lines for a dark cover.

If the project has CAD files, a simulator or an interface that can be scripted, make the pictures from it with a small script kept
with the manual: after a change they can be made again in one go.

## Alt text and captions

Alt text says what the picture shows to someone who cannot see it: "The settings screen with Brightness selected". The caption adds
what to notice: "Turn the dial to change the highlighted value." They should not repeat each other.

## Privacy

The builder removes all metadata (camera data, location, comments) from the pictures it publishes, but the originals in
`images/` keep theirs. If that folder is published too, clean the originals as well: `exiftool -all= -overwrite_original
images/*.jpg` (turn sideways photos upright first, as this also removes the note about their rotation).
