"""Text -> G-code v Adrianove pismu pro P1S s perem.
Pouziti: python pismo.py "Ahoj svete"   nebo   python pismo.py dopis.txt
Vystup: text-perem.gcode a nahled.svg ve slozce Stazene."""
import json, math, random, statistics, sys, unicodedata
from pathlib import Path

HERE = Path(__file__).parent
OUT = Path.home() / "Downloads"
CALIB = HERE / "kalibrace.json"  # written by kalibruj.py
Z_DRAW = json.loads(CALIB.read_text())["z"] if CALIB.exists() else 13.3
LIFT = 3
OX, OY = -35, -27               # pen tip minus nozzle
# A4 portrait, flush with the left and back edge of the plate, hanging 41 mm over the front.
# Margins: left 20, right 20, top 36, bottom 71 mm (the pen cannot reach closer).
LEFT, TOP, WIDTH = 20, 220, 170 # writing area on the bed, pen position in mm
BOTTOM = 30
SCALE, SPACING, SPACE, LINE = 0.8, 0.6, 3.5, 11  # LINE etc. in glyph units (cap height = 7)
CROOKED = 4                     # most a full line climbs or sinks by its right end, glyph units; 1.5 = least
UNEVEN = .9                     # how far a line starts above or below its even spacing, glyph units
SAFE_X, SAFE_Y = (55, 230), (55, 250)  # allowed nozzle area, keeps the holder off the walls


def body(c, strokes):
    """Top and bottom of a letter without its accent or dot."""
    box = [(min(p["y"] for p in s), max(p["y"] for p in s)) for s in strokes]
    if c in "ij" or len(unicodedata.normalize("NFD", c)) > 1:
        top, bottom = max(box, key=lambda b: b[1] - b[0])
        box = [b for b in box if b[1] > top + .3 * (bottom - top)]
    return min(b[0] for b in box), max(b[1] for b in box)


def align(font):
    """Resize and move every drawn version so all letters share the same lines."""
    out = {}
    for c, versions in font.items():
        base = unicodedata.normalize("NFD", c)[0]
        boxes = [body(c, g["strokes"]) for g in versions]
        mid = statistics.median((a + b) / 2 for a, b in boxes)
        out[c] = []
        for g, (top, bottom) in zip(versions, boxes):
            if base in "gjpqy":
                line_top, line_bottom = 3.8, 9
            elif base in "bdfhklt!?" or base.isupper() or base.isdigit():
                line_top, line_bottom = .2, 7
            elif base.isalpha():
                line_top, line_bottom = 3.8, 7
            else:  # punctuation keeps its size and only moves
                move = 7 - bottom if c == "." else mid - (top + bottom) / 2
                line_top, line_bottom = top + move, bottom + move
            k = (line_bottom - line_top) / (bottom - top) if bottom > top else 1
            strokes = [[{"x": p["x"] * min(1.15, max(.85, k)), "y": line_bottom - (bottom - max(p["y"], top)) * k - max(0, top - p["y"]) * min(1, k)} for p in s] for s in g["strokes"]]
            out[c].append({"w": max(p["x"] for s in strokes for p in s) + .8, "strokes": strokes})
    return out


def edges(g, side):
    """Outermost x (side=max or min) of a glyph in each half-unit row, widened by one row."""
    rows = {}
    for s in g["strokes"]:
        for a, b in zip(s, s[1:]):
            n = max(1, int(max(abs(a["x"] - b["x"]), abs(a["y"] - b["y"])) / .2))
            for i in range(n + 1):
                x, y = (a[k] + (b[k] - a[k]) * i / n for k in "xy")
                for q in (-1, 0, 1):
                    k = round(y * 2) + q
                    rows[k] = side(rows.get(k, x), x)
    return rows


def kern(a, b):
    """How much closer b can move to a: closes the gap under accents such as after t or d with a caron."""
    right, left = edges(a, max), edges(b, min)
    gaps = [a["w"] - .8 - right[k] + left[k] for k in right.keys() & left.keys()]
    return min(2, max(0, min(gaps))) if gaps else 0


def crooked(prev=None):
    """(start, tilt, bow) of one written line in glyph units, positive = down. About 60 % lean, the rest are straight."""
    start, bow = random.uniform(-UNEVEN, UNEVEN), random.uniform(-.4, .4)
    tilt = random.choice((-1, 1)) * random.uniform(1.5, CROOKED) if random.random() < .6 else random.uniform(-.3, .3)
    if prev is None:  # the first line only sinks, above it the holder has no room
        return abs(start), abs(tilt), abs(bow)
    # either end may come at most 2.2 closer to the line above, more would write over it
    start = max(start, prev[0] - 2.2)
    return start, max(tilt, prev[0] + prev[1] - 2.2 - start), bow


def layout(text, font):
    missing = sorted({c for c in text if not c.isspace() and c not in font})
    if missing:
        sys.exit("V pismu chybi znaky: " + " ".join(missing))
    strokes, y, limit = [], 0, WIDTH / SCALE
    start, tilt, bow = crooked()
    for line in text.splitlines():
        x = 0
        for word in line.split():
            glyphs = [random.choice(font[c]) for c in word]
            adv = [g["w"] + SPACING - (kern(g, n) if c.isalpha() else 0)
                   for g, n, c in zip(glyphs, glyphs[1:], word[1:])] + [glyphs[-1]["w"] + SPACING]
            w = sum(adv)
            if w > limit:
                sys.exit("Slovo je delsi nez radek: " + word)
            if x and x + w > limit:
                x, y = 0, y + LINE
                start, tilt, bow = crooked((start, tilt, bow))
            for g, a in zip(glyphs, adv):
                k, dy = random.uniform(.98, 1.02), random.uniform(-.08, .08)
                t = x / limit
                dy += start + tilt * t + bow * math.sin(math.pi * t)
                for s in g["strokes"]:
                    strokes.append([(LEFT + (x + p["x"] * k) * SCALE,
                                     TOP - (y + dy + 7 + (p["y"] - 7) * k) * SCALE) for p in s])
                x += a
            x += SPACE
        y += LINE
        start, tilt, bow = crooked((start, tilt, bow))
    if not strokes:
        sys.exit("Text je prazdny.")
    if min(p[1] for s in strokes for p in s) < BOTTOM:
        sys.exit("Text se nevejde na stranku, zkrat ho.")
    return strokes


def gcode(strokes):
    for s in strokes:
        for x, y in s:
            assert SAFE_X[0] <= x - OX <= SAFE_X[1] and SAFE_Y[0] <= y - OY <= SAFE_Y[1], "mimo bezpecnou oblast"
    up = Z_DRAW + LIFT
    out = ["; Bez homingu! Nejdriv mereni-pera.gcode bez drzaku, pak papir a drzak.",
           "G90", "G21", "G1 Z100 F600"]
    # the pen skips on its first strokes, so the first four are traced twice
    for i, s in enumerate(strokes[:4] + strokes):
        pts = [f"X{x - OX:.2f} Y{y - OY:.2f}" for x, y in s]
        out.append(f"G0 {pts[0]} F6000")
        if i == 0:
            out.append(f"G1 Z{up} F600")
        out += [f"G1 Z{Z_DRAW} F1200", "G4 P30"]  # 100 ms left dots, 0 ms left gaps
        out += [f"G1 {p} F1200" for p in pts[1:]]
        out += [f"G1 Z{up} F1200", "G4 P100"]
    return "\n".join(out + ["G1 Z100 F600", "M400"]) + "\n"


def svg(strokes):
    d = "".join("M" + "L".join(f"{x:.2f} {256 - y:.2f}" for x, y in s) for s in strokes)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 210 297" width="840">'
            '<rect width="210" height="297" fill="#fff"/>'
            f'<path d="{d}" fill="none" stroke="#1b3fc4" stroke-width=".4" stroke-linecap="round" stroke-linejoin="round"/></svg>')


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    arg = sys.argv[1]
    text = Path(arg).read_text(encoding="utf-8-sig") if arg.endswith(".txt") else arg
    font = align(json.loads((HERE / "moje-pismo.json").read_text(encoding="utf-8"))["customGlyphs"])
    strokes = layout(text, font)
    (OUT / "text-perem.gcode").write_text(gcode(strokes), encoding="ascii", newline="\n")
    (OUT / "nahled.svg").write_text(svg(strokes), encoding="utf-8")
    print(f"Hotovo: {len(strokes)} tahu -> {OUT / 'text-perem.gcode'}")
