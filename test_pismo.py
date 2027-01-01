"""python test_pismo.py: messy pages must stay inside the area the pen holder can reach."""
import math
import random
import pismo

box = [[{"x": 0, "y": 0}, {"x": 4, "y": 0}, {"x": 4, "y": 7}, {"x": 0, "y": 7}, {"x": 0, "y": 0}]]
hook = [[{"x": 3, "y": -2}, {"x": 1, "y": -1}]]
font = pismo.align({"H": [{"strokes": box}] * 3, "Á": [{"strokes": box + hook}] * 3})
for pismo.MESSY in (0, 1.5, 3):
    for seed in range(200):
        random.seed(seed)
        pismo.gcode(pismo.layout("\n".join(["ÁHHÁ " * 12] * 2), font))  # gcode() asserts the safe area
pismo.MESSY = 0
pismo.layout("l", pismo.align({"l": [{"strokes": [[{"x": 0, "y": 0}, {"x": 0, "y": 7}]]}]}))  # no width, must not divide by zero
last = (0, 0)
for _, now in zip(range(5000), pismo.crooked()):
    assert min(now) >= 0, "a line runs uphill"
    assert all(abs(a - b) <= 2.001 for a, b in zip(now, last)), "uneven line gap"
    last = now
arc = [(0, 0), (3, 1), (5, 4), (5, 8), (0, 8)]
curve = pismo.smooth(arc)
assert all(min(abs(complex(*p) - complex(*q)) for q in curve) < 1e-6 for p in arc), "smoothing must keep the drawn points"
assert max(p[0] for p in curve) < 5.6 and max(p[1] for p in curve) < 8.01, "smoothing must not swing out"
i = [[{"x": 0, "y": 5}, {"x": 0, "y": 7}], [{"x": 0, "y": 2}, {"x": 3, "y": -1}]]
assert pismo.body("í", i) == (5, 7), "a long accent is not the letter"
a = [[{"x": x, "y": y} for x, y in ((3, 4), (1, 4), (0, 6), (.5, 7), (3, 4), (3, 6.9), (4, 7), (9, 6.5))]]
short, lean = pismo.stem_a(a)
assert lean == 0 and short[0][-1]["x"] == 4, "the leg of an a is upright and its long tail goes"
assert pismo.upright("a", [a[0][:4] + [{"x": 9, "y": 5}]]) is None, "an a without a leg is left out"
assert pismo.tired(0) == 0 and pismo.tired(1e9) == pismo.TIRED > pismo.tired(100) > 0, "the hand gets tired down the page"
steps = [d for d, _ in zip(pismo.line_steps(2), range(1000))]
big = [i for i, d in enumerate(steps) if d > pismo.LINE]
assert min(steps) == pismo.LINE and max(steps) <= pismo.LINE + 2 and {b - a for a, b in zip(big, big[1:])} == {3, 4, 5}, "a bigger gap every 3 to 5 lines"
el = pismo.align({"l": [{"strokes": [[{"x": 0, "y": 0}, {"x": 0, "y": 7}]]}]})
assert len(pismo.layout("\n".join("l" * 22), el)) == 22, "a full page still fits, without the bigger gaps"
loop = [{"x": 2 + .5 * math.cos(k / 2), "y": 3 + .4 * math.sin(k / 2)} for k in range(40)]  # drawn three times round
o = pismo.ring(loop, 3.2)
assert len(o) < 16 and max(p["x"] for p in o) - min(p["x"] for p in o) > 2.3 and max(p["y"] for p in o) < 3.3, "one big open ring"
tall = {"w": 3.8, "strokes": [[{"x": 3, "y": .8}, {"x": 0, "y": 7}]]}
assert 1 < pismo.tuck(tall) < 3.3, "a full stop follows the foot of a slanted letter"
assert not pismo.joins("e", "z", (0, 0), (0, 0), -9), "e and z stay apart"
flat = [{"x": 1, "y": 2.5}, {"x": 1.7, "y": 2.8}, {"x": 2.4, "y": 2.5}]
z = pismo.align({"ž": [{"strokes": [[{"x": 0, "y": 3.8}, {"x": 3, "y": 7}], flat]}]})["ž"][0]["strokes"][1]
assert max(p["x"] for p in z) - min(p["x"] for p in z) > 2.5 and 1.2 < max(p["y"] for p in z) - min(p["y"] for p in z) < 1.4, "a caron a loose pen can draw"
a, b = pismo.align({"“": [{"strokes": [[{"x": 0, "y": 1}, {"x": .2, "y": 2}], [{"x": .6, "y": 1}, {"x": .8, "y": 2}]]}]})["“"][0]["strokes"]
assert b[0]["x"] - a[0]["x"] > 1.8 and min(p["y"] for p in a) >= .79, "two separate strokes, not one dot"
bent = [{"x": x, "y": y} for x, y in ((1.8, 1), (2.1, 2), (2, 3), (1.6, 4.5), (.9, 6), (.3, 7), (0, 6.8))]  # the stem of a T with a hook
o = pismo.straighten(bent)
off = [abs((p["x"] - o[0]["x"]) * (o[-1]["y"] - o[0]["y"]) - (p["y"] - o[0]["y"]) * (o[-1]["x"] - o[0]["x"])) / math.dist(o[0].values(), o[-1].values()) for p in o]
assert max(off) < .15 and o[-1]["y"] == 7, "a nearly straight line comes out straight, without its hook"
bow = [{"x": 2 * math.sin(k / 5), "y": 4 - 2 * math.cos(k / 5)} for k in range(16)]
assert all(math.dist(a.values(), b.values()) < .01 for a, b in zip(bow, pismo.straighten(bow))), "a real curve stays"
print("OK")
