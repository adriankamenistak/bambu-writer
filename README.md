# Bambu writer

Turns a Bambu Lab P1S into a pen plotter that writes text on A4 paper in your own handwriting.

Each letter is picked at random from several drawn versions, and now and then a few lines run slightly downhill or one sags. Letters also vary a little in size and position, so the page doesn't look like a font.

## What you need

- Bambu Lab P1S with a microSD card
- A pen holder (I use the KEV_3DP P1/X1 Pen Plotter Module)
- Python 3, plus Pillow for the calibration script: `pip install pillow`
- Your handwriting saved as `moje-pismo.json` next to the scripts

My own handwriting is not in this repo. The file looks like this, with one or more versions of each character:

```json
{"customGlyphs": {"l": [{"strokes": [[{"x": 0, "y": 0.2}, {"x": 0, "y": 7}]]}]}}
```

`y` points down: capitals start near 0, the baseline is 7, and tails reach 9.

## Writing a page

1. Home the printer **without** the pen holder.
2. Lay the A4 sheet flush with the left and back edge of the plate, then mount the holder.
3. Make the G-code: `python pismo.py "Ahoj svete"` or `python pismo.py letter.txt`
4. Check the preview `nahled.svg` in your Downloads folder.
5. Send it with `python posli.py`, then start it from the printer screen. For a short line you can run `python posli.py --spust` instead, which starts it from the computer (needs LAN Only and Developer Mode). It stops after every stroke and takes about twice as long, so start whole pages from the screen.

`posli.py` asks for the printer's IP address and access code the first time and saves them in `tiskarna.json`. Git ignores that file.

> [!WARNING]
> Never home the printer with the pen mounted. The pen can crash into the plate, and the height will be wrong. The generated G-code never homes.

## Settings for your pen

The numbers at the top of `pismo.py` match my holder and pen. Measure yours before the first page:

| Setting | Meaning |
|---|---|
| `OX`, `OY` | Pen tip position relative to the nozzle, in mm |
| `Z_DRAW` | Writing height; 13.3 unless `kalibrace.json` exists |
| `SAFE_X`, `SAFE_Y` | Where the nozzle may go without the holder hitting the walls |
| `TOP` | Height of the first line. On lined paper, change it until the text sits on the printed lines |

## Look of the writing

Also at the top of `pismo.py`:

| Setting | Meaning |
|---|---|
| `MESSY` | How untidy the letters are: 0 is neat, 1.5 is very messy |
| `TIRED` | How much looser the writing gets towards the end of a full page; 0 = never |
| `SPACING`, `SPACE`, `LINE` | Gap between letters, words and lines; with `SCALE` 1, `LINE` 8 is 8 mm, as on lined paper |
| `GAP` | Biggest extra space between two lines, added at random every 3 to 5 lines; 0 = never. With it the text leaves the lines of lined paper |
| `CARON`, `QUOTE` | Smallest size of carons and quote marks. Smaller ones turn into dots, because the pen is a little loose in the holder |
| `SCALE`, `NARROW` | Letter size in mm per unit (small letters are 3.2 units tall), and letter width compared to height |
| `SLANT` | How far every letter leans right; the drawn letters are all straightened to it |
| `TAIL` | Longest tail after an `a` |
| `JOIN` | Letters closer than this are written without lifting the pen; 0 = never |
| `MARGIN` | How far the start of a line wanders to the right |
| `CROOKED` | How much a line may sink; it happens every few lines, and lines never climb |

After changing them, run `python test_pismo.py`. It checks that messy pages stay where the pen holder can reach.

## Automatic height calibration (experimental)

`kalibruj.py` lowers the pen in small steps and watches the printer's camera for the first ink. It has finished two full runs on my printer, so stay next to it. The camera window `BOX` fits my holder and spots. It needs LAN Only and Developer Mode.

Run `python kalibruj.py pohled` first. It takes two photos without touching the paper, so you can check that the camera sees the spot.
