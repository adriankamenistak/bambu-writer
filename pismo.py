"""Text -> G-code v Adrianove pismu pro P1S s perem.
Pouziti: python pismo.py "Ahoj svete"   nebo   python pismo.py dopis.txt
Vystup: text-perem.gcode a nahled.svg ve slozce Stazene."""
import cmath, json, math, random, statistics, sys, unicodedata
from pathlib import Path

HERE = Path(__file__).parent
OUT = Path.home() / "Downloads"
CALIB = HERE / "kalibrace.json"  # written by kalibruj.py
Z_DRAW = json.loads(CALIB.read_text())["z"] if CALIB.exists() else 13.3
LIFT = 3
OX, OY = -35, -27               # pen tip minus nozzle
# A4 portrait, flush with the left and back edge of the plate, hanging 41 mm over the front.
# Margins: left 20, right 20, top 37, bottom 71 mm (the pen cannot reach closer).
LEFT, TOP, WIDTH = 20, 219.2, 170 # writing area on the bed, pen position in mm; this TOP puts the text on printed lines
BOTTOM = 30
SCALE, SPACING, SPACE, LINE = 1, 0.2, 3, 8  # mm per glyph unit; the gaps are in glyph units. 8 mm lines, as lined paper
GAP = 1.5                       # biggest extra space between two lines, added every 3 to 5 lines; 0 = never
NARROW = 0.8                    # letter width compared to its height; measured from real notes
MESSY = 0.2                     # how untidy the letters are; 0 = neat, 1.5 = very messy
TIRED = 0.5                     # how much looser the writing gets towards the end of a full page; 0 = never
SLANT = 0.35                    # every letter leans right by this much per unit of height (NARROW makes it a little steeper)
TAIL = 2.5                      # longest tail after an a, glyph units
JOIN = 2.2                      # letters whose end and start are closer than this are written in one go; 0 = never
MARGIN = 2.5                    # how far the start of a line wanders to the right, glyph units
CARON = 2.6, 1.3                # smallest width and height of a small letter's caron, glyph units
QUOTE = 1.9, 1.5                # smallest distance and height of the two strokes of a quote mark, glyph units
CROOKED = 2.5                   # most a full line sinks by its right end, glyph units; 0 = straight
SAFE_X, SAFE_Y = (55, 230), (55, 250)  # allowed nozzle area, keeps the holder off the walls


def body(c, strokes):
    """Top and bottom of a letter without its accent or dot."""
    box = [(min(p["y"] for p in s), max(p["y"] for p in s)) for s in strokes]
    if c in "ij" or len(unicodedata.normalize("NFD", c)) > 1:
        low = max(b[1] for b in box) - 1  # an accent can be longer than the letter, but never reaches the foot
        top, bottom = max((b for b in box if b[1] >= low), key=lambda b: b[1] - b[0])
        box = [b for b in box if b[1] > top + .3 * (bottom - top)]
    return min(b[0] for b in box), max(b[1] for b in box)


def stem_a(strokes):
    """Shorten the tail of an a, which otherwise reads as "av". Returns the strokes and the lean of its right leg."""
    main = max(strokes, key=lambda s: max(p["y"] for p in s))  # not the accent

    def turn(i, way):
        """Follow the pen down (way 1) or up (-1) from point i to where it turns back."""
        best = i
        for k in range(i, len(main)):
            gone = way * (main[k]["y"] - main[best]["y"])
            if gone >= 0:
                best = k
            elif gone < -.4:
                break
        return best

    high = turn(turn(turn(0, -1), 1), -1)  # start, bottom of the loop, top of the leg
    low = turn(high, 1)
    low = next(i for i in range(high, low + 1) if main[i]["y"] >= main[low]["y"] - .2)  # the foot, not the flat tail
    foot, top = main[low], main[high]
    if foot["y"] - top["y"] < 1:
        return strokes, -9  # no leg
    short = main[:low + 1] + [p for p in main[low + 1:] if p["x"] <= foot["x"] + TAIL]
    return [short if s is main else s for s in strokes], (top["x"] - foot["x"]) / (foot["y"] - top["y"])


def upright(c, strokes):
    """Shear a drawn letter to the common SLANT, the drawings themselves lean anywhere from 0 to 33 degrees."""
    top = body(c, strokes)[0]
    lean = tall = 0
    for s in strokes:
        if max(p["y"] for p in s) < top + .5:
            continue  # an accent says nothing about the slant
        for a, b in zip(s, s[1:]):
            dx, dy = b["x"] - a["x"], a["y"] - b["y"]
            if abs(dy) > .8 * abs(dx):
                lean += math.copysign(dx, dx * dy)
                tall += abs(dy)
    if unicodedata.normalize("NFD", c)[0] == "a":  # its loop lies flat, the eye follows the leg
        strokes, leg = stem_a(strokes)
        if leg < -.3:
            return None  # leans the other way, unusable
        lean, tall = leg * 9, 9
    if not c.isalpha() or tall < 1 or unicodedata.normalize("NFD", c)[0] in "zZ":
        return strokes  # the only steep line of a z is its diagonal
    k = min(.3, max(-.3, SLANT - lean / tall))
    left = min(p["x"] for s in strokes for p in s)
    out = [[{"x": p["x"] + k * (7 - p["y"]), "y": p["y"]} for p in s] for s in strokes]
    move = left - min(p["x"] for s in out for p in s)
    return [[{"x": p["x"] + move, "y": p["y"]} for p in s] for s in out]


def straighten(stroke):
    """Lines drawn on the tablet bend a little and end in tiny hooks, real pen lines do not. Cut the hooks and
    flatten every piece between two corners that is nearly straight; real curves stay."""
    pts = [complex(p["x"], p["y"]) for p in stroke]
    pts = [p for i, p in enumerate(pts) if not i or abs(p - pts[i - 1]) > .02]

    def turn(i):  # how sharply the line turns here, seen from .4 units away on both sides
        a = next((p for p in pts[i::-1] if abs(p - pts[i]) > .4), pts[0])
        b = next((p for p in pts[i:] if abs(p - pts[i]) > .4), pts[-1])
        return abs(cmath.phase((b - pts[i]) / (pts[i] - a))) if a != pts[i] != b else 0

    def length(a, b):
        return sum(abs(q - p) for p, q in zip(pts[a:b], pts[a + 1:b + 1]))

    turns = [turn(i) for i in range(len(pts))]
    cuts = [0]
    for i in range(1, len(pts) - 1):
        if turns[i] > .9 and turns[i] == max(t for t, p in zip(turns, pts) if abs(p - pts[i]) < .4) and i > cuts[-1]:
            cuts.append(i)
    cuts.append(len(pts) - 1)
    if length(0, len(pts) - 1) > 2:
        while len(cuts) > 2 and length(*cuts[:2]) < .5:
            del cuts[0]
        while len(cuts) > 2 and length(*cuts[-2:]) < .5:
            del cuts[-1]
    out = [pts[cuts[0]]]
    for a, b in zip(cuts, cuts[1:]):
        line = pts[b] - pts[a]
        piece = [(p - pts[a]) / line for p in pts[a + 1:b + 1]] if abs(line) > 1.5 else []
        if piece and max(abs(p.imag) for p in piece) < (.12 if abs(line) > 5 else .07):
            out += [pts[a] + complex(p.real, p.imag * .2) * line for p in piece]
        else:
            out += pts[a + 1:b + 1]
    return [{"x": p.real, "y": p.imag} for p in out]


def ring(stroke, bottom):
    """The ring of a ů, one turn of it and big enough that a thick pen leaves its middle open."""
    xs, ys = [p["x"] for p in stroke], [p["y"] for p in stroke]
    mid = complex((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    pts = [complex(p["x"], p["y"]) - mid for p in stroke]
    turned, one = 0, pts[:1]
    for a, b in zip(pts, pts[1:]):
        if abs(turned) >= 6.28:
            break
        turned += cmath.phase(b / a) if a and b else 0
        one.append(b)
    # sized on a photo: the pen has 0.8 mm of play and a 0.75 mm line, a smaller ring fills up
    kx, ky = 1.3 / max(abs(p.real) for p in one), 1.1 / max(abs(p.imag) for p in one)
    return [{"x": mid.real + p.real * kx, "y": bottom - 1.1 + p.imag * ky} for p in one]


def stretch(stroke, width, height, bottom):
    """A small mark made at least this big; anything smaller disappears in the play of the pen."""
    (x0, x1), (y0, y1) = ((min(p[k] for p in stroke), max(p[k] for p in stroke)) for k in "xy")
    kx, ky = max(1, width / max(.1, x1 - x0)), max(1, height / max(.1, y1 - y0))
    mid = (x0 + x1) / 2
    return [{"x": mid + (p["x"] - mid) * kx, "y": bottom - (y1 - p["y"]) * ky} for p in stroke]


def align(font):
    """Give every drawn version the same slant, size and lines."""
    out = {}
    for c, versions in font.items():
        straight = [upright(c, g["strokes"]) for g in versions]
        versions = [{"strokes": s} for s in straight if s] or versions
        base = unicodedata.normalize("NFD", c)[0]
        boxes = [body(c, g["strokes"]) for g in versions]
        mid = statistics.median((a + b) / 2 for a, b in boxes)
        out[c] = []
        for g, (top, bottom) in zip(versions, boxes):
            if base in "gjpqy":
                line_top, line_bottom = 3.8, 9
            elif base in "bdfhklt!?" or base.isupper() or base.isdigit():
                line_top, line_bottom = .8, 7
            elif base.isalpha():
                line_top, line_bottom = 3.8, 7
            else:  # punctuation keeps its size and only moves
                move = 7 - bottom if c == "." else .8 - top if c in "“\"'" else mid - (top + bottom) / 2
                line_top, line_bottom = top + move, bottom + move
            k = (line_bottom - line_top) / (bottom - top) if bottom > top else 1
            strokes = [[{"x": p["x"] * min(1.15, max(.85, k)), "y": line_bottom - (bottom - max(p["y"], top)) * k - max(0, top - p["y"]) * min(1, k)} for p in s] for s in g["strokes"]]
            if c.isalnum() and base not in "uvy":  # a straight u reads as n, a straight v as r
                strokes = [straighten(s) for s in strokes]
            if c in "ůŮ":
                strokes = [ring(s, line_top - .6) if max(p["y"] for p in s) < line_top + .5 else s for s in strokes]
            if c in "čěňřšž":  # capitals have big ones already, and no room above
                strokes = [stretch(s, *CARON, min(line_top - 1, max(p["y"] for p in s))) if max(p["y"] for p in s) < line_top + .5 else s for s in strokes]
            if c in "„“”\"" and len(strokes) == 2:
                strokes = [stretch(s, 0, QUOTE[1], max(line_top + QUOTE[1], *(p["y"] for p in s))) for s in strokes]
                left, right = (statistics.mean(p["x"] for p in s) for s in strokes)
                strokes[1] = [{**p, "x": p["x"] + max(0, QUOTE[0] - right + left)} for p in strokes[1]]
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
    return min(3, min(gaps)) if gaps else 0  # negative = messy letters would touch, keep them apart


def tuck(a):
    """How much closer a full stop or comma can move to letter a: it follows the foot, not the slanted top or accent."""
    return a["w"] - .8 - max(x for k, x in edges(a, max).items() if k >= 7.6) + .3


def smooth(stroke):
    """Round a stroke made of straight bits (centripetal Catmull-Rom), but keep its sharp corners."""
    pts = [complex(*p) for i, p in enumerate(stroke) if not i or math.dist(p, stroke[i - 1]) > .01]
    if len(pts) < 3:
        return stroke
    corner = [True] + [abs(cmath.phase((c - b) / (b - a))) > 1.2 for a, b, c in zip(pts, pts[1:], pts[2:])] + [True]
    out = [pts[0]]
    for i in range(len(pts) - 1):
        b, c = pts[i], pts[i + 1]
        if not (corner[i] and corner[i + 1]):  # between two corners the line is straight
            # past a corner there is no neighbour, so mirror one
            a = 2 * b - c if corner[i] else pts[i - 1]
            d = 2 * c - b if corner[i + 1] else pts[i + 2]
            t1 = abs(b - a) ** .5
            t2 = t1 + abs(c - b) ** .5
            t3 = t2 + abs(d - c) ** .5
            n = max(1, round(abs(c - b) / .4))  # a point every 0.4 mm
            for t in (t1 + (t2 - t1) * j / n for j in range(1, n)):
                ab = ((t1 - t) * a + t * b) / t1
                bc = ((t2 - t) * b + (t - t1) * c) / (t2 - t1)
                cd = ((t3 - t) * c + (t - t2) * d) / (t3 - t2)
                left = ((t2 - t) * ab + t * bc) / t2
                right = ((t3 - t) * bc + (t - t1) * cd) / (t3 - t1)
                out.append(((t2 - t) * left + (t - t1) * right) / (t2 - t1))
        out.append(c)
    return [(p.real, p.imag) for p in out]


def joins(a, b, end, start, foot):
    """True when the pen would rather slide on from letter a to b than lift.
    Not around r (ri would read as n), before s, or before i j n m (ci would read as u, en as em), z,
    and not flat along the foot line."""
    return (a.islower() and b.islower() and a not in "rř" and b not in "rřsšiíjnňmzž" and start[0] > end[0] - .2
            and max(end[1], start[1]) > foot + .8
            and math.dist(end, start) < JOIN * SCALE and random.random() < .8)


def crooked():
    """Yield (tilt, sag) of each written line in glyph units: 3 to 6 nearly straight lines, then either a few that
    run downhill or one that hangs in the middle. Never uphill, and small steps keep the line gaps even."""
    tilt = sag = hold = 0
    straight = random.randint(1, 4)
    while True:
        if hold:
            hold -= 1
        elif straight:
            straight -= 1
            to_tilt, to_sag = random.uniform(0, .1), random.uniform(0, .05)
        else:
            straight = random.randint(3, 6)
            if random.random() < .5:
                to_tilt, hold = random.uniform(.6, 1), random.randint(1, 2)
            else:
                to_sag = random.uniform(.25, .35)
        tilt += min(2, max(-2, to_tilt * CROOKED - tilt))
        sag += min(2, max(-2, to_sag * CROOKED - sag))
        yield tilt, sag


def line_steps(gap):
    """Yield the distance to the next line: mostly LINE, every 3 to 5 lines a bit more."""
    while True:
        for _ in range(random.randint(2, 4)):
            yield LINE
        yield LINE + random.uniform(.5, 1) * gap


def bend(line, tilt, sag):
    """Let one finished line of strokes sink and sag. Short lines sag less."""
    if not line:
        return []
    width = max(.1, max(p[0] for s in line for p in s) - LEFT)  # a lone l can have no width
    return [[(x, y - SCALE * (tilt * (x - LEFT) + sag * width * math.sin(math.pi * (x - LEFT) / width)) / WIDTH)
             for x, y in s] for s in line]


def tired(y):
    """How far the hand is tired at height y of the page: 0 on the first line, TIRED on line 22, the last that fits."""
    return TIRED * min(1, y / (21 * LINE))


def messy(c, g, t=0):
    """One letter written in a hurry: own size and wobble, accent not quite in place. A tired hand (t) is
    untidier and writes a little wider."""
    m = MESSY * (1 + t)
    kx, ky = 1 + .1 * t + random.uniform(-.1, .1) * m, 1 + random.uniform(-.1, .1) * m
    wave = [(random.uniform(-.12, .12) * m, random.uniform(.5, .9), random.uniform(0, 6.28)) for _ in "xy"]
    accented = c in "ij" or len(unicodedata.normalize("NFD", c)) > 1
    top = body(c, g["strokes"])[0]
    strokes, marks = [], []
    for s in g["strokes"]:
        ax = ay = 0
        mark = accented and max(p["y"] for p in s) < top + .5
        if mark:
            ax, ay = random.uniform(-.2, .8) * m, random.uniform(-.3, .2) * m
        new = []
        for p in s:
            x, y = p["x"] * kx, 7 + (p["y"] - 7) * ky
            (a, f, q), (b, h, r) = wave  # slow waves, noise per point would look like shaking; never slant single letters
            new.append({"x": x + a * math.sin(f * y + q) + ax, "y": y + b * math.sin(h * x + r) + ay})
        (marks if mark else strokes).append(new)
    return {"w": max(p["x"] for s in strokes + marks for p in s) + .8, "strokes": strokes + marks, "marks": len(marks)}


def layout(text, font, gap=None):
    gap = GAP if gap is None else gap
    missing = sorted({c for c in text if not c.isspace() and c not in font})
    if missing:
        sys.exit("V pismu chybi znaky: " + " ".join(missing))
    strokes, row, y, limit, last = [], [], 0, WIDTH / (SCALE * NARROW), {}
    steps, slopes, margin = line_steps(gap), crooked(), random.uniform(0, MARGIN)
    for line in text.splitlines():
        x = margin
        for word in line.split():
            t = tired(y)
            m, glyphs = MESSY * (1 + t), []
            for c in word:  # never the same drawing of a letter twice in a row
                last[c] = random.choice([g for g in font[c] if g is not last.get(c)] or font[c])
                glyphs.append(messy(c, last[c], t))
            adv = [g["w"] + SPACING + random.uniform(-.3, .3) * m - (kern(g, n) if (b + c).isalpha() else tuck(g) if b.isalpha() and c in ".," else 0)
                   for g, n, b, c in zip(glyphs, glyphs[1:], word, word[1:])] + [glyphs[-1]["w"] + SPACING]
            w = sum(adv)
            if w > limit:
                sys.exit("Slovo je delsi nez radek: " + word)
            if row and x + w > limit:
                strokes += bend(row, *next(slopes))
                margin = min(MARGIN, max(0, margin + random.uniform(-.4, .4) * MARGIN))
                x, y, row = margin, y + next(steps), []
            drift = random.uniform(-.25, .25) * m
            letters, marks, before = [], [], ""
            for c, g, a in zip(word, glyphs, adv):
                # the hand wanders off the line and comes back, instead of jumping at every letter
                drift = .8 * drift + random.uniform(-.25, .25) * m
                new = [[(LEFT + (x + p["x"]) * SCALE * NARROW, TOP - (y + drift + p["y"]) * SCALE) for p in s] for s in g["strokes"]]
                n = len(new) - g["marks"]
                if n and letters and joins(before, c, letters[-1][-1], new[0][0], TOP - (y + drift + 7) * SCALE):
                    letters[-1] += new.pop(0)
                    n -= 1
                letters += new[:n]
                marks += new[n:]
                x, before = x + a, c
            row += letters + marks  # dots and accents come after the word, as by hand
            x += SPACE + random.uniform(-.5, .5) * m
        strokes += bend(row, *next(slopes))
        margin = min(MARGIN, max(0, margin + random.uniform(-.4, .4) * MARGIN))
        y, row = y + next(steps), []
    if not strokes:
        sys.exit("Text je prazdny.")
    strokes = [smooth(s) for s in strokes]
    # messy letters can stick out on the left or at the top, where the holder has no room: move the whole page
    dx = max(0, LEFT - min(p[0] for s in strokes for p in s))
    dy = min(0, SAFE_Y[1] + OY - max(p[1] for s in strokes for p in s))
    strokes = [[(x + dx, y + dy) for x, y in s] for s in strokes]
    if min(p[1] for s in strokes for p in s) < BOTTOM:
        if gap:
            return layout(text, font, 0)  # a full page has no room for bigger gaps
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
